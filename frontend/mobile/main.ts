/**
 * Mobile shell wiring — tab switching and the Android back button.
 *
 * Deliberately thin. Every page this shell shows is the SAME file the desktop
 * build serves, loaded in a same-origin iframe, so none of the app's behaviour
 * lives here and the two targets cannot drift. What belongs here is only what
 * the browser tab bar used to do for you: which page is showing, and what the
 * hardware back button means.
 */

/**
 * Where the Authored page lives.
 *
 * Capacitor always loads `index.html` from the web directory, and in this
 * project `index.html` IS the Authored page. Both cannot sit at that path, so
 * the mobile build swaps them after bundling: the shell becomes index.html and
 * Authored moves to authored.html (see scripts/finalize-mobile-dist.mjs).
 *
 * The dev server does no such swap, so it still serves Authored at its source
 * name. Vite inlines `import.meta.env.DEV` at build time, leaving a constant.
 */
const AUTHORED_PAGE = import.meta.env.DEV ? '/index.html' : '/authored.html';

/** Tab id → the page it shows. Order matches the markup and demo.html. */
const PAGES: Record<string, string> = {
  signer: '/signer.html',
  lecture: '/lecture.html',
  authored: AUTHORED_PAGE,
};

const frame = document.getElementById('page') as HTMLIFrameElement;
const tabs = [...document.querySelectorAll<HTMLButtonElement>('.tab')];

/** The tab showing right now, as a key of PAGES. Starts where the markup does. */
let current = 'signer';

/**
 * Point the iframe at a page.
 *
 * `location.replace` rather than assigning `src`: assigning src is a navigation
 * and pushes an entry onto the joint session history, so the hardware back
 * button would walk backwards through every tab the user had ever opened before
 * it ever reached this shell's own history. replace() swaps the document
 * without recording it, which leaves back-button behaviour entirely to the
 * pushState below — one entry per tab change, which is what a phone expects.
 */
function load(page: string): void {
  const win = frame.contentWindow;
  if (win) win.location.replace(page);
  else frame.setAttribute('src', page);
}

function paint(id: string): void {
  for (const tab of tabs) {
    tab.setAttribute('aria-selected', String(tab.dataset.page === id));
  }
}

/**
 * Switch tabs.
 *
 * `record` is false when we are responding to the back button — the entry we
 * are returning to is already in the history, and pushing a new one would trap
 * the user in a loop that never exits the app.
 */
function show(id: string, record = true): void {
  const page = PAGES[id];
  if (!page || id === current) return;
  current = id;
  paint(id);
  load(page);
  if (record) history.pushState({ tab: id }, '');
}

for (const tab of tabs) {
  tab.addEventListener('click', () => {
    const id = tab.dataset.page;
    if (id) show(id);
  });
}

/**
 * Hardware back.
 *
 * Android's back button pops this history, so a tab change becomes a step back
 * rather than an immediate exit. Once the stack is down to the entry the app
 * started on there is nothing left to pop and the system closes the app, which
 * is the behaviour a phone user expects from the first tab.
 */
addEventListener('popstate', (event) => {
  const id = (event.state as { tab?: string } | null)?.tab ?? 'signer';
  show(id, false);
});

// Seed the first entry so the initial tab is a real history position rather
// than an implicit one; without it the first back press leaves no state to
// read and the shell cannot tell "go to Signer" from "leave the app".
history.replaceState({ tab: current }, '');
