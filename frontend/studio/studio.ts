/**
 * Sign Training Studio — build signs from video clips and put them on the avatar.
 *
 * A sign moves through three visible stages: clips collected, motion processed
 * (extracted, trimmed and screened), live (averaged, baked and merged into the
 * page's sign library via liveSigns.ts). The page shows one next action at a
 * time and keeps everything else out of the way.
 *
 * Every string from the server or the user is set with textContent; nothing
 * here builds HTML from data.
 */

import { SIGN_LIBRARY } from '../signer/SignLibrary';
import { syncStudioSigns } from './liveSigns';

interface Clip {
  id: string; original_name: string; label: string; status: string; reason: string | null;
  seconds: number; fps: number; width: number; height: number; size: number;
  screens: { dropout: number; unsolved_fraction: number; reasons: string[] } | null;
  also_in?: string[];
}
type Mode = 'new' | 'replace' | 'extend';
interface Combined { with: 'original_takes' | 'existing_average'; count: number; note: string }
interface SignState {
  stage: string; usable: boolean; blockers: string[]; clip_counts: Record<string, number>; mode: Mode;
  canonical: { method: string; takes: string[]; built_at: string; frames: number; caveat: string;
    combined_with?: Combined | null; warnings?: string[] } | null;
}
interface Shipped { gloss: string; label: string; words: string[]; studio_sign: string | null }
interface Meta {
  signer: string; handedness: string; category: string; notes: string; source: string; consent_confirmed: boolean;
}
interface SignView {
  slug: string; name: string; gloss: string; words: string[]; metadata: Meta;
  state: SignState; clips: Clip[]; busy: boolean;
}
interface SignRow { slug: string; name: string; gloss: string; state: SignState; clip_count: number }
interface Job { id: string; state: 'running' | 'done' | 'failed'; step: string; error: string | null; kind: string }
interface Health { api?: number; extractor_available: boolean; limits: { max_mb: number; max_seconds: number; suffixes: string[]; min_takes_for_average: number } }

class ApiError extends Error {
  readonly reasons: string[];
  /** Set when the server answers "already in the Studio": the sign to open instead. */
  readonly slug: string | null;
  readonly status: number;
  constructor(message: string, reasons: string[], slug: string | null = null, status = 0) {
    super(message);
    this.reasons = reasons;
    this.slug = slug;
    this.status = status;
  }
}

/** The server API this page expects; see API_VERSION in offline/studio/server.py. */
const API_VERSION = 3;

const KINDS: ReadonlyArray<{ mode: Mode; title: string; line: string }> = [
  { mode: 'new', title: 'New sign', line: 'A sign the app doesn’t have yet' },
  { mode: 'extend', title: 'Add clips to a sign', line: 'Average new clips with an existing sign' },
  { mode: 'replace', title: 'Replace a sign', line: 'Rebuild an existing sign from your clips only' },
];
const MODE_CHIP: Record<Mode, string> = { new: 'New', extend: 'Adds to existing', replace: 'Replaces existing' };

const CLIP_STATUS: Record<string, { text: string; tone: string }> = {
  collected: { text: 'Not processed', tone: 'idle' },
  processing: { text: 'Processing', tone: 'busy' },
  processed: { text: 'Passed', tone: 'ok' },
  screened_out: { text: 'Rejected', tone: 'bad' },
  failed: { text: 'Failed', tone: 'bad' },
};

/** replaceChildren() refuses null; optional parts are written as `cond ? el : null`. */
const present = (xs: Array<Node | string | null | undefined | false>): Array<Node | string> =>
  xs.filter((x): x is Node | string => x != null && x !== false);

type Kids = Array<Node | string | null | undefined | false>;
function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Record<string, string | boolean> = {}, kids: Kids = []): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false) continue;
    if (k === 'class') el.className = String(v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids) if (kid) el.append(kid);
  return el;
}

function button(label: string, opts: { kind?: 'primary' | 'ghost' | 'danger'; disabled?: boolean; title?: string } = {}, onClick?: () => void): HTMLButtonElement {
  const b = h('button', { type: 'button', class: `sx-btn${opts.kind ? ` sx-${opts.kind}` : ''}`, disabled: !!opts.disabled, title: opts.title ?? false }, [label]);
  if (onClick) b.addEventListener('click', onClick);
  return b;
}

/** Plain-language status of a sign, used by the list dot and the header chip. */
function status(s: SignState): { text: string; tone: string } {
  if (s.usable) return { text: 'Live', tone: 'ok' };
  if (s.stage === 'stale') return { text: 'Out of date', tone: 'warn' };
  if (s.stage === 'built') return { text: 'Needs details', tone: 'warn' };
  if (s.stage === 'processed') return { text: 'Ready to build', tone: 'busy' };
  if (s.stage === 'collected') return { text: 'Not processed', tone: 'idle' };
  return { text: 'No clips', tone: 'idle' };
}

export function mountStudio(root: HTMLElement, api: string): void {
  let signs: SignRow[] = [];
  let shipped: Shipped[] = [];
  let current: SignView | null = null;
  let creating = false;
  let health: Health | null = null;
  let job: Job | null = null;
  let pollTimer: number | undefined;
  const players = new Map<string, HTMLVideoElement>();

  async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    let r: Response;
    try {
      r = await fetch(`${api}${path}`, init);
    } catch {
      throw new ApiError('Can’t reach the Studio server.', ['Start it with: python -m offline.studio.server']);
    }
    const body = await r.json().catch(() => ({}));
    if (!r.ok) {
      const reasons = Array.isArray(body.reasons) ? body.reasons as string[] : [];
      const detail = typeof body.detail === 'string' ? body.detail : `Request failed (${r.status})`;
      throw new ApiError(detail, reasons, typeof body.slug === 'string' ? body.slug : null, r.status);
    }
    return body as T;
  }
  const json = (method: string, data: unknown): RequestInit => ({
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  });

  // --- frame --------------------------------------------------------------------
  // One column. Signs already in the Studio are not listed; they are reached by
  // typing their name on the New sign page, which opens them.
  const mainEl = h('div', { class: 'sx-main' });
  const toasts = h('div', { class: 'sx-toasts', role: 'status', 'aria-live': 'polite' });
  root.replaceChildren(h('div', { class: 'sx-shell sx-single' }, [mainEl, toasts]));

  // --- notifications ----------------------------------------------------------------
  function toast(text: string, tone: 'ok' | 'bad' = 'ok', reasons: string[] = []): void {
    const close = h('button', { type: 'button', class: 'sx-toast-x', 'aria-label': 'Dismiss' }, ['×']);
    const t = h('div', { class: `sx-toast sx-toast-${tone}` }, present([
      h('div', {}, present([h('b', {}, [text]), reasons.length ? h('ul', {}, reasons.map((r) => h('li', {}, [r]))) : null])),
      close,
    ]));
    close.addEventListener('click', () => t.remove());
    toasts.append(t);
    if (tone === 'ok') setTimeout(() => t.remove(), 4500);
  }
  function fail(err: unknown, prefix = ''): void {
    const e = err instanceof ApiError ? err : new ApiError(String(err), []);
    toast(prefix + e.message, 'bad', e.reasons.filter((r) => r !== e.message));
  }

  // --- signs already in the Studio (not shown; used to find and open them) ----------
  async function refreshList(): Promise<void> {
    signs = (await call<{ signs: SignRow[] }>('/studio/signs')).signs;
  }

  // --- navigation ---------------------------------------------------------------------
  async function open(slug: string): Promise<void> {
    try {
      current = await call<SignView>(`/studio/signs/${slug}`);
      creating = false;
      render();
      mainEl.scrollTop = 0;
    } catch (err) { fail(err); }
  }
  async function reload(): Promise<void> {
    if (current) {
      current = await call<SignView>(`/studio/signs/${current.slug}`);
      render();
      void refreshList();
    }
  }

  /** Back to a clean page with the New sign form; nothing about any sign changes. */
  function startNew(): void {
    clearTimeout(pollTimer);
    job = null;
    current = null;
    creating = true;
    render();
    mainEl.scrollTop = 0;
  }

  function render(): void {
    if (creating || !current) {
      mainEl.replaceChildren(createView());
      return;
    }
    mainEl.replaceChildren(signView(current));
  }

  // --- create -----------------------------------------------------------------------------
  function createView(): HTMLElement {
    let mode: Mode = 'new';
    const name = h('input', { required: true, maxlength: '120', placeholder: 'e.g. Water bottle', autocomplete: 'off' });
    // A typing bar, not a dropdown: type the sign's name or any of its words and
    // the browser suggests matches as you go.
    const listId = 'sx-shipped-signs';
    const existing = h('input', { list: listId, placeholder: 'Type a sign, e.g. Pleased', autocomplete: 'off',
      spellcheck: 'false' });
    const findable = (): Shipped[] => [
      ...shipped,
      // Signs created in the Studio that the app does not ship: adding clips to
      // one, or rebuilding it, is done by opening it.
      ...signs.filter((x) => !shipped.some((y) => y.gloss === x.gloss)).map((x) => ({
        gloss: x.gloss, label: x.name, words: [x.name.toLowerCase()], studio_sign: x.slug,
      })),
    ];
    const suggestions = h('datalist', { id: listId }, findable().map((s) => h('option', { value: s.label })));
    const matchLine = h('small', { class: 'sx-match' }, []);
    const consent = h('input', { type: 'checkbox' });
    const showMatch = (): void => {
      const typed = existing.value.trim();
      const s = typed ? findShipped(findable(), typed) : null;
      // While a name is still being typed, list what it could become rather
      // than calling it wrong.
      const q = typed.toLowerCase();
      const partial = s ? [] : findable().filter((x) => x.label.toLowerCase().startsWith(q)
        || x.words.some((w) => w.startsWith(q))).slice(0, 4).map((x) => x.label);
      matchLine.dataset.tone = !typed ? '' : s ? 'ok' : partial.length ? '' : 'bad';
      matchLine.textContent = !typed ? 'Start typing to find the sign.'
        : s ? `${s.label}${s.studio_sign ? ' · already in the Studio, it will be opened' : ''}`
          : partial.length ? `Keep typing: ${partial.join(', ')}` : 'No sign by that name in the app.';
    };
    existing.addEventListener('input', showMatch);
    showMatch();

    const existingField = h('label', { class: 'sx-field' }, [h('span', {}, ['Sign']), existing, suggestions, matchLine]);
    const nameField = field('Name', name, 'Typing this on the Signs tab plays the sign.');
    existingField.hidden = true;

    const cards = KINDS.map((k) => {
      const input = h('input', { type: 'radio', name: 'sx-kind', value: k.mode, checked: k.mode === mode });
      input.addEventListener('change', () => {
        mode = k.mode;
        existingField.hidden = mode === 'new';
        nameField.hidden = mode !== 'new';
        // A hidden required field would silently block the form.
        name.required = mode === 'new';
        // Hidden fields must not block the form either way.
        existing.required = mode !== 'new';
        (mode === 'new' ? name : existing).focus();
      });
      return h('label', { class: 'sx-kind' }, [input, h('b', {}, [k.title]), h('span', {}, [k.line])]);
    });

    /** A sign that is already in the Studio is opened, set to what was asked for. */
    async function openExisting(slug: string): Promise<void> {
      const v = await call<SignView>(`/studio/signs/${slug}`);
      // A sign the app does not ship has no kind to switch; it is simply opened.
      if (v.state.mode !== 'new' && v.state.mode !== mode && mode !== 'new') {
        await call<SignView>(`/studio/signs/${slug}`, json('PUT', { mode }));
      }
      toast(`${v.name} is already in the Studio — opened it.` +
        (mode === 'extend' ? ' New clips will be averaged with the existing sign.' : ''));
      await refreshList();
      await open(slug);
    }

    const submit = h('button', { type: 'submit', class: 'sx-btn sx-primary' }, ['Continue']);
    const form = h('form', { class: 'sx-create' }, present([
      h('div', { class: 'sx-head' }, [h('div', {}, [h('h1', {}, ['New sign'])])]),
      h('fieldset', { class: 'sx-kinds' }, [h('legend', {}, ['What are you adding?']), ...cards]),
      h('div', { class: 'sx-panel sx-form' }, [
        existingField,
        nameField,
        h('label', { class: 'sx-check' }, [consent, h('span', {}, ['I have permission to use these recordings'])]),
      ]),
      h('div', { class: 'sx-actions' }, present([
        submit,
      ])),
    ]));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      submit.disabled = true;
      try {
        const chosen = mode === 'new' ? undefined : findShipped(findable(), existing.value);
        if (mode !== 'new' && !chosen) {
          throw new ApiError(`There is no sign called “${existing.value.trim()}” in the app.`,
            ['Type its name, or one of the words that play it.']);
        }
        const inStudio = chosen?.studio_sign ?? signs.find((x) => x.gloss === chosen?.gloss)?.slug;
        if (mode !== 'new' && inStudio) {
          await openExisting(inStudio);
          return;
        }
        const v = await call<SignView>('/studio/signs', json('POST', mode === 'new'
          ? { name: name.value, gloss: name.value.toUpperCase().replace(/[^A-Z0-9]+/g, '_').replace(/^_+|_+$/g, ''),
            mode, metadata: { consent_confirmed: consent.checked } }
          : { name: chosen!.label, gloss: chosen!.gloss, mode, metadata: { consent_confirmed: consent.checked } }));
        void loadShipped();
        toast(`${v.name} created. Add clips to continue.`);
        await refreshList();
        await open(v.slug);
      } catch (err) {
        if (err instanceof ApiError && err.slug) {
          await openExisting(err.slug).catch((e2) => fail(e2));
          return;
        }
        fail(err, 'Couldn’t create the sign: ');
        submit.disabled = false;
      }
    });
    setTimeout(() => name.focus(), 0);
    return form;
  }

  // --- a sign ---------------------------------------------------------------------------
  function signView(v: SignView): HTMLElement {
    const busy = v.busy || job?.state === 'running';
    const st = status(v.state);
    return h('div', { class: 'sx-sign' }, present([
      h('div', { class: 'sx-head' }, [
        h('div', {}, [
          h('h1', {}, [v.name]),
          h('div', { class: 'sx-sub' }, present([
            h('span', { class: 'sx-mono' }, [v.gloss]),
            h('span', { class: `sx-chip sx-${st.tone}` }, [st.text]),
            v.state.mode !== 'new' ? h('span', { class: 'sx-chip sx-outline' }, [MODE_CHIP[v.state.mode]]) : null,
          ])),
        ]),
        h('div', { class: 'sx-head-actions' }, present([
          primaryAction(v, busy),
          button('New sign', {}, () => startNew()),
        ])),
      ]),
      progress(v),
      nextStep(v, busy),
      notes(v),
      clipsSection(v, busy),
      details(v, busy),
    ]));
  }

  /** The single action that moves this sign forward. */
  function primaryAction(v: SignView, busy: boolean): HTMLElement | null {
    if (busy) return button('Working…', { kind: 'primary', disabled: true });
    // Normally nothing to press: adding clips starts the update. This is the
    // retry, for after a failure or when a sign was left out of date.
    const pending = v.clips.some((c) => c.status === 'collected' || c.status === 'failed');
    const passed = v.state.clip_counts.processed ?? 0;
    if (pending || (passed && (!v.state.canonical || v.state.stage === 'stale')))
      return button('Update sign', { kind: 'primary', title: 'Process the clips and put the sign on the avatar' },
        () => void startJob(`/studio/signs/${v.slug}/update`));
    return null;
  }

  function progress(v: SignView): HTMLElement {
    const c = v.state.clip_counts;
    const total = Object.values(c).reduce((a, b) => a + b, 0);
    const passed = c.processed ?? 0;
    const rejected = (c.screened_out ?? 0) + (c.failed ?? 0);
    const steps: Array<[string, string, boolean]> = [
      ['Clips', total ? `${total} added` : 'None yet', total > 0],
      ['Motion', passed || rejected ? `${passed} passed${rejected ? ` · ${rejected} rejected` : ''}` : 'Not processed', passed > 0],
      ['Live', v.state.usable ? 'On the avatar' : v.state.stage === 'stale' ? 'Out of date' : 'Not yet', v.state.usable],
    ];
    return h('ol', { class: 'sx-progress', 'aria-label': 'Progress' }, steps.map(([label, text, done], i) =>
      h('li', { 'data-done': String(done) }, [h('span', { class: 'sx-step-n' }, [done ? '✓' : String(i + 1)]),
        h('div', {}, [h('b', {}, [label]), h('small', {}, [text])])])));
  }

  /** One line: what happens next, or that the sign is live. */
  function nextStep(v: SignView, busy: boolean): HTMLElement | null {
    if (busy && job) {
      return h('div', { class: 'sx-callout sx-busy' }, [h('span', { class: 'sx-spinner', 'aria-hidden': 'true' }),
        h('span', {}, [job.step === 'starting' ? 'Starting…' : `${job.step}…`])]);
    }
    if (v.state.usable) {
      return h('div', { class: 'sx-callout sx-ok' }, [
        h('span', {}, ['Live on the avatar. Type ', h('b', {}, [`“${v.words[0]}”`]), ' on the Signs tab to see it.']),
        button('Start a new sign', {}, () => startNew()),
      ]);
    }
    const c = v.state.clip_counts;
    const needsConsent = !v.metadata.consent_confirmed;
    const min = health?.limits.min_takes_for_average ?? 3;
    let text: string;
    if (!v.clips.length) text = `Add clips to begin — they are processed and put on the avatar automatically. Use ${min} or more for the best result.`;
    else if ((c.collected ?? 0) + (c.failed ?? 0) > 0) text = 'Some clips haven’t been processed. Press Update sign.';
    else if (!(c.processed ?? 0)) text = 'No clip passed. Add clearer clips with both hands in view, or replace the rejected ones.';
    else if (needsConsent) text = 'Tick “I have permission to use these recordings” in Details to finish.';
    else if (v.state.stage === 'stale') text = 'The avatar is showing an older version. Press Update sign.';
    else text = 'Press Update sign to put this sign on the avatar.';
    return h('div', { class: 'sx-callout' }, [h('span', {}, [text])]);
  }

  /** How the build combined things, and the builder's quality signals, folded away. */
  function notes(v: SignView): HTMLElement | null {
    const can = v.state.canonical;
    if (!can) return null;
    const warnings = can.warnings ?? [];
    const combined = can.combined_with
      ? (can.combined_with.with === 'original_takes'
        ? `Averaged with the ${can.combined_with.count} original recordings of the existing sign.`
        : 'Averaged with the existing sign, which counts as one clip (its original recordings could not be used).')
      : null;
    const built = `Built from ${can.takes.length} clip${can.takes.length === 1 ? '' : 's'}${can.method === 'dba' ? '' : ' (best single clip, not averaged)'}.`;
    const items = present([combined ? h('li', {}, [combined]) : null, h('li', {}, [built]),
      ...warnings.map((w) => h('li', { class: 'sx-warn-item' }, [w]))]);
    const box = h('details', { class: `sx-notes${warnings.length ? ' sx-has-warn' : ''}` }, [
      h('summary', {}, [warnings.length ? `${warnings.length} quality note${warnings.length === 1 ? '' : 's'}` : 'Build details']),
      h('ul', {}, items),
    ]);
    return box;
  }

  // --- clips ------------------------------------------------------------------------------
  function clipsSection(v: SignView, busy: boolean): HTMLElement {
    const input = h('input', { type: 'file', accept: health?.limits.suffixes.join(',') ?? 'video/*', multiple: true, hidden: true });
    input.addEventListener('change', () => { if (input.files?.length) void upload(v.slug, [...input.files]); input.value = ''; });
    const drop = h('li', { class: 'sx-drop', tabindex: busy ? '-1' : '0', role: 'button', 'aria-disabled': busy ? 'true' : 'false',
      'aria-label': 'Add clips' }, [
      h('span', { class: 'sx-plus', 'aria-hidden': 'true' }, ['+']),
      h('b', {}, ['Add clips']),
      h('small', {}, [`Drop videos or browse · up to ${health?.limits.max_seconds ?? 30} s`]),
    ]);
    const pick = () => { if (!busy) input.click(); };
    drop.addEventListener('click', pick);
    drop.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.dataset.over = '1'; });
    drop.addEventListener('dragleave', () => { delete drop.dataset.over; });
    drop.addEventListener('drop', (e) => {
      e.preventDefault();
      delete drop.dataset.over;
      if (!busy && e.dataTransfer?.files.length) void upload(v.slug, [...e.dataTransfer.files]);
    });
    const reprocess = v.clips.some((c) => c.status !== 'collected') && !busy
      ? button('Reprocess all', { kind: 'ghost', title: 'Extract every clip’s motion again' },
        () => void startJob(`/studio/signs/${v.slug}/process?retry_all=true`)) : null;
    return h('section', { class: 'sx-section' }, [
      h('div', { class: 'sx-section-head' }, present([h('h2', {}, ['Clips ', h('span', { class: 'sx-count' }, [String(v.clips.length)])]), reprocess])),
      h('ul', { class: 'sx-clips' }, [drop, ...v.clips.map((c) => clipCard(v, c, busy))]),
      input,
    ]);
  }

  function clipCard(v: SignView, c: Clip, busy: boolean): HTMLElement {
    // Players are reused across re-renders (the page refreshes while a job runs),
    // so a video is not downloaded again or reset every time.
    const key = `${v.slug}/${c.id}`;
    let video = players.get(key);
    if (!video) {
      video = h('video', { controls: true, preload: 'metadata', muted: true, playsinline: true });
      video.src = `${api}/studio/signs/${v.slug}/clips/${c.id}/video`;
      players.set(key, video);
    }
    const replaceInput = h('input', { type: 'file', accept: 'video/*', hidden: true });
    replaceInput.addEventListener('change', async () => {
      const f = replaceInput.files?.[0];
      if (!f) return;
      const fd = new FormData();
      fd.append('file', f);
      try {
        await call(`/studio/signs/${v.slug}/clips/${c.id}/replace`, { method: 'POST', body: fd });
        toast(`Replaced with ${f.name}.`);
        await reload();
      } catch (err) { fail(err, `${f.name} wasn’t accepted: `); }
    });
    const st = CLIP_STATUS[c.status] ?? { text: c.status, tone: 'idle' };
    const res = Math.min(c.width, c.height);
    return h('li', { class: 'sx-clip', 'data-tone': st.tone }, [
      video,
      h('div', { class: 'sx-clip-body' }, present([
        h('div', { class: 'sx-clip-top' }, [
          h('b', { title: c.original_name }, [c.original_name]),
          h('span', { class: `sx-chip sx-${st.tone}` }, [st.text]),
        ]),
        h('small', {}, [`${c.seconds.toFixed(1)} s · ${res}p · ${Math.round(c.fps)} fps`]),
        c.reason && (c.status === 'screened_out' || c.status === 'failed') ? h('small', { class: 'sx-reason' }, [shortReason(c.reason)]) : null,
        c.also_in?.length ? h('small', { class: 'sx-dupe' }, [`Same video as a clip of ${c.also_in.join(', ')}`]) : null,
        h('div', { class: 'sx-clip-actions' }, [
          button('Replace', { kind: 'ghost', disabled: busy }, () => replaceInput.click()),
          button('Remove', { kind: 'ghost', disabled: busy }, async () => {
            if (!confirm(`Remove ${c.original_name}?`)) return;
            try {
              await call(`/studio/signs/${v.slug}/clips/${c.id}`, { method: 'DELETE' });
              toast(`${c.original_name} removed.`);
              await reload();
            } catch (err) { fail(err); }
          }),
          replaceInput,
        ]),
      ])),
    ]);
  }

  async function upload(slug: string, files: File[]): Promise<void> {
    let ok = 0;
    const refused: string[] = [];
    for (const f of files) {
      const fd = new FormData();
      fd.append('file', f);
      try {
        await call(`/studio/signs/${slug}/clips`, { method: 'POST', body: fd });
        ok += 1;
      } catch (err) {
        const e = err instanceof ApiError ? err : new ApiError(String(err), []);
        refused.push(`${f.name}: ${e.message.replace(/^this clip cannot be added: /, '')}`);
      }
    }
    await reload();
    if (refused.length) toast(`${ok} added, ${refused.length} not added`, 'bad', refused);
    // No buttons to press: new clips are processed, averaged and put on the
    // avatar straight away.
    if (ok) void startJob(`/studio/signs/${slug}/update`);
  }

  // --- jobs ---------------------------------------------------------------------------------
  /** Set when an older server is doing /update as two jobs: build after processing. */
  let buildAfter: string | null = null;

  async function startJob(path: string): Promise<void> {
    try {
      job = await call<Job>(path, { method: 'POST' });
      render();
      poll();
    } catch (err) {
      const m = path.match(/^\/studio\/signs\/([^/]+)\/update/);
      if (m && err instanceof ApiError && err.status === 404) {
        // An older server: same result in two steps, process then build.
        buildAfter = m[1];
        return startJob(path.replace('/update', '/process'));
      }
      fail(err);
    }
  }

  function poll(): void {
    clearTimeout(pollTimer);
    if (!job || job.state !== 'running') return;
    pollTimer = window.setTimeout(async () => {
      if (!job) return;
      try {
        job = await call<Job>(`/studio/jobs/${job.id}`);
      } catch (err) { fail(err); return; }
      if (job.state === 'running') {
        // Refresh the clips too, so each one turns Passed or Rejected as it is done.
        if (current) current = await call<SignView>(`/studio/signs/${current.slug}`).catch(() => current);
        render();
        poll();
        return;
      }
      const finished: Job = job;
      job = null;
      if (finished.kind === 'process' && buildAfter && finished.state === 'done') {
        const slug = buildAfter;
        buildAfter = null;
        await reload();
        if ((current?.state.clip_counts.processed ?? 0) > 0 && current?.metadata.consent_confirmed) {
          void startJob(`/studio/signs/${slug}/build`);
          return;
        }
      }
      buildAfter = null;
      if (finished.state === 'failed') fail(new ApiError(finished.error ?? 'Something went wrong', []), 'Couldn’t finish: ');
      await reload();
      if (finished.kind === 'update' && finished.state === 'done') {
        const r = (finished as Job & { result?: { built: boolean; why: string | null; already_live?: boolean } }).result;
        await syncStudioSigns(api);
        if (r?.built && current?.state.usable) toast(`${current.name} is live on the avatar.`);
        else if (r?.why) toast(r.why, 'bad');
      } else if (finished.kind === 'build' && finished.state === 'done') {
        await syncStudioSigns(api);
        if (current?.state.usable) toast(`${current.name} is live on the avatar.`);
      } else if (finished.state === 'done' && current) {
        const c = current.state.clip_counts;
        toast(`Processing done: ${c.processed ?? 0} passed${(c.screened_out ?? 0) ? `, ${c.screened_out} rejected` : ''}.`);
      }
    }, 800);
  }

  // --- details -------------------------------------------------------------------------------
  function details(v: SignView, busy: boolean): HTMLElement {
    const m = v.metadata;
    const name = h('input', { maxlength: '120' }); name.value = v.name;
    const gloss = h('input', { maxlength: '64', spellcheck: 'false', class: 'sx-mono' }); gloss.value = v.gloss;
    const signer = h('input', { maxlength: '120' }); signer.value = m.signer;
    const hand = h('select', {}, ['', 'right', 'left', 'both'].map((o) => {
      const opt = h('option', { value: o }, [o ? o[0].toUpperCase() + o.slice(1) : '—']);
      opt.selected = o === m.handedness;
      return opt;
    }));
    const category = h('input', { maxlength: '80' }); category.value = m.category;
    const source = h('input', { maxlength: '200' }); source.value = m.source;
    const notesEl = h('textarea', { rows: '2', maxlength: '2000' }); notesEl.value = m.notes;
    const consent = h('input', { type: 'checkbox' }); consent.checked = m.consent_confirmed;
    const kind = v.state.mode === 'new' ? null : h('select', {}, (['extend', 'replace'] as const).map((k) => {
      const o = h('option', { value: k }, [k === 'extend' ? 'Add to the existing sign' : 'Replace the existing sign']);
      o.selected = k === v.state.mode;
      return o;
    }));
    const form = h('form', { class: 'sx-form sx-details-form' }, present([
      h('div', { class: 'sx-grid' }, present([
        field('Name', name),
        kind ? field('Use clips to', kind) : field('Gloss', gloss),
        field('Signer', signer), field('Handedness', hand), field('Category', category), field('Source', source),
      ])),
      field('Notes', notesEl),
      h('label', { class: 'sx-check' }, [consent, h('span', {}, ['I have permission to use these recordings'])]),
      h('div', { class: 'sx-actions' }, [
        h('button', { type: 'submit', class: 'sx-btn sx-primary', disabled: busy }, ['Save']),
        h('span', { class: 'sx-spacer' }),
        button('Delete sign', { kind: 'danger', disabled: busy }, () => void deleteSign(v)),
      ]),
    ]));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        current = await call<SignView>(`/studio/signs/${v.slug}`, json('PUT', {
          name: name.value, mode: kind?.value,
          // A new sign is selected by its name; an existing sign keeps its own words.
          words: v.state.mode === 'new' ? [name.value] : undefined,
          gloss: kind ? undefined : gloss.value,
          metadata: { signer: signer.value, handedness: hand.value, category: category.value, source: source.value,
            notes: notesEl.value, consent_confirmed: consent.checked },
        }));
        toast('Saved.');
        void syncStudioSigns(api);
        render();
        const st = current?.state;
        if (st && !st.usable && (st.clip_counts.processed ?? 0) > 0 && current?.metadata.consent_confirmed
            && (!st.canonical || st.stage === 'stale')) {
          void startJob(`/studio/signs/${v.slug}/update`);
        }
        void refreshList();
      } catch (err) { fail(err, 'Not saved: '); }
    });
    const missing = !m.consent_confirmed;
    return h('details', { class: 'sx-section sx-details', open: missing }, [
      h('summary', {}, [h('h2', {}, ['Details']), missing ? h('span', { class: 'sx-chip sx-warn' }, ['Permission needed']) : null]),
      form,
    ].filter(Boolean) as Node[]);
  }

  async function deleteSign(v: SignView): Promise<void> {
    if (!confirm(`Delete ${v.name}${v.clips.length ? ` and its ${v.clips.length} clip${v.clips.length === 1 ? '' : 's'}` : ''}?`)) return;
    try {
      await call(`/studio/signs/${v.slug}`, { method: 'DELETE' });
      toast(`${v.name} deleted.`);
      void syncStudioSigns(api);
      void loadShipped();
      await refreshList();
      startNew();
    } catch (err) { fail(err); }
  }

  /**
   * The signs the app already has. Asked of the server first; if the server is
   * older or unreachable, read from the app's own sign library, so finding a
   * sign by name never depends on the server version.
   */
  async function loadShipped(): Promise<void> {
    try {
      const r = await call<{ signs: Shipped[] }>('/studio/shipped');
      if (r.signs?.length) {
        shipped = r.signs;
        return;
      }
    } catch { /* fall back below */ }
    const inStudio = new Map(signs.map((s) => [s.gloss, s.slug]));
    shipped = SIGN_LIBRARY.map((e) => ({
      gloss: e.gloss,
      label: e.label ?? e.words[0].replace(/\b\w/g, (c) => c.toUpperCase()),
      words: [...e.words],
      studio_sign: inStudio.get(e.gloss) ?? null,
    }));
  }

  // --- start -----------------------------------------------------------------------------------
  void (async () => {
    try {
      [health] = await Promise.all([call<Health>('/studio/health'), refreshList().catch(() => undefined)]);
      if ((health?.api ?? 0) < API_VERSION) {
        toast('The Studio server is out of date. Close it and start it again to use every feature.', 'bad',
          ['python -m offline.studio.server']);
      }
      creating = true;
      render();
    } catch (err) { fail(err); } finally {
      // Always: finding an existing sign by name must not depend on startup succeeding.
      await loadShipped();
    }
  })();
}

function field(label: string, control: HTMLElement, hint?: string): HTMLElement {
  return h('label', { class: 'sx-field' }, [h('span', {}, [label]), control, hint ? h('small', {}, [hint]) : null]);
}

/**
 * The shipped sign a typed name refers to: its name, its gloss, or any of the
 * words that play it, ignoring case and punctuation.
 */
function findShipped(shipped: readonly Shipped[], typed: string): Shipped | undefined {
  const norm = (t: string) => t.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const q = norm(typed);
  if (!q) return undefined;
  return shipped.find((s) => norm(s.label) === q)
    ?? shipped.find((s) => norm(s.gloss) === q)
    ?? shipped.find((s) => s.words.some((w) => norm(w) === q));
}

/** The screen's reason, shortened to what a person acts on. */
function shortReason(reason: string): string {
  if (/wrist was not tracked/.test(reason)) return 'Hands leave the frame too often';
  if (/could not be solved/.test(reason)) return 'Hand shape not clear enough';
  if (/Error|error/.test(reason)) return 'Couldn’t read the motion from this video';
  return reason;
}
