/**
 * Adds the Sign Training Studio tab to learn.html — but only on a machine where
 * the Studio server is running.
 *
 * The Studio writes video and motion data into the repository and runs pose
 * extraction, so it is a local authoring tool, not part of the student app. The
 * deployed page has no Studio server, the probe below fails, and nothing is
 * added: students see exactly the Signs and Lecture views they always did.
 *
 * Kept out of learn/main.ts on purpose. That module's tab switcher knows two
 * views and is not changed; this one hides those two panels while the Studio is
 * open and restores the clicked one when the user leaves it.
 */
import './studio.css';
import { syncStudioSigns } from './liveSigns';

export const STUDIO_API = (() => {
  const override = new URLSearchParams(window.location.search).get('studio');
  const configured = import.meta.env.VITE_STUDIO_URL as string | undefined;
  const fallback = import.meta.env.DEV ? 'http://127.0.0.1:8003' : '';
  return (override ?? configured ?? fallback).replace(/\/$/, '');
})();

async function studioAvailable(): Promise<boolean> {
  try {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 1500);
    const r = await fetch(`${STUDIO_API}/studio/health`, { signal: ctl.signal }).finally(() => clearTimeout(timer));
    if (!r.ok) return false;
    // A static host answers unknown paths with index.html and a 200; only the
    // real service says who it is.
    const body = (await r.json().catch(() => null)) as { service?: string } | null;
    return body?.service === 'sign-studio';
  } catch {
    return false;
  }
}

function mount(): void {
  const tabSigns = document.getElementById('tabSigns') as HTMLButtonElement | null;
  const tabLecture = document.getElementById('tabLecture') as HTMLButtonElement | null;
  const viewSigns = document.getElementById('viewSigns');
  const viewLecture = document.getElementById('viewLecture');
  const views = document.querySelector('.views');
  if (!tabSigns || !tabLecture || !viewSigns || !viewLecture || !views) return;

  const tab = document.createElement('button');
  tab.id = 'tabStudio';
  tab.type = 'button';
  tab.setAttribute('role', 'tab');
  tab.setAttribute('aria-selected', 'false');
  tab.setAttribute('aria-controls', 'viewStudio');
  tab.title = 'Sign Training Studio — collect and process clips (local only)';
  tab.textContent = 'Studio';
  tabLecture.after(tab);

  const panel = document.createElement('section');
  panel.id = 'viewStudio';
  panel.className = 'view studio';
  panel.setAttribute('role', 'tabpanel');
  panel.setAttribute('aria-labelledby', 'tabStudio');
  panel.hidden = true;
  views.append(panel);

  let open = false;
  let loaded = false;

  tab.addEventListener('click', async () => {
    if (open) return;
    open = true;
    for (const [t, v] of [[tabSigns, viewSigns], [tabLecture, viewLecture]] as const) {
      t.setAttribute('aria-selected', 'false');
      v.hidden = true;
    }
    tab.setAttribute('aria-selected', 'true');
    panel.hidden = false;
    if (!loaded) {
      loaded = true;
      const { mountStudio } = await import('./studio');
      mountStudio(panel, STUDIO_API);
    }
  });

  // Leaving the Studio. learn/main.ts's own listener has already run (it was
  // registered first) and may have done nothing, because from its point of view
  // the clicked view never stopped being current. So the clicked panel is
  // restored here explicitly; when its handler did act, this agrees with it.
  for (const [t, v, other, otherTab] of [
    [tabSigns, viewSigns, viewLecture, tabLecture],
    [tabLecture, viewLecture, viewSigns, tabSigns],
  ] as const) {
    t.addEventListener('click', () => {
      if (!open) return;
      open = false;
      tab.setAttribute('aria-selected', 'false');
      panel.hidden = true;
      v.hidden = false;
      other.hidden = true;
      t.setAttribute('aria-selected', 'true');
      otherTab.setAttribute('aria-selected', 'false');
      dispatchEvent(new Event('resize'));
    });
  }
}

void studioAvailable().then((ok) => {
  if (!ok) return;
  mount();
  // Signs built in the Studio play here straight away - see liveSigns.ts.
  void syncStudioSigns(STUDIO_API);
});
