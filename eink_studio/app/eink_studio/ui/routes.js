import { state, $, enc } from "./state.js";

/* ---------- a link per page ----------
   The part of the address after # says which page is open (#/library, #/screens/<id>/display), so the browser's
   back button, reloading and bookmarks work. A link from outside, such as the QR code on an empty screen, uses
   ?open=screens/<id>/choose instead: that also survives signing in to Home Assistant, where # can get lost. */
const PAGES = { dash: "", home: "screens", library: "library", playlists: "playlists", add: "add", rules: "rules", insights: "insights" };
const pageOf = path => Object.keys(PAGES).find(page => PAGES[page] === path);
const TITLES = { home: "Screens", library: "Library", playlists: "Playlists", add: "Add content", rules: "Rules", insights: "Insights" };

function currentPath() {
  if (state.page !== "screen") return PAGES[state.page] || "";
  return `screens/${enc(state.screenId)}${state.screenTab && state.screenTab !== "overview" ? `/${state.screenTab}` : ""}`;
}
/* "screens/<id>/display" -> { page: "screen", id, tab }; null for anything unknown. */
export function parsePath(path) {
  const [first = "", id, tab] = String(path || "").replace(/^#?\/?/, "").split("/");
  if (first === "screens" && id) {
    try { return { page: "screen", id: decodeURIComponent(id), tab: tab || "overview" }; } catch (_) { return null; }
  }
  const page = pageOf(first);
  return page ? { page } : null;
}

/* Inside Home Assistant the app is a frame: the address bar belongs to Home Assistant. Going back works there
   as everywhere; for a reload the last page is remembered in this tab. */
const embedded = window.top !== window;
const outer = () => { try { void window.top.location.href; return window.top; } catch (_) { return null; } };
const KEEP = "eink-studio-route", OPENED = "eink-studio-opened";
const stored = key => { try { return sessionStorage.getItem(key); } catch (_) { return null; } };
const store = (key, value) => { try { sessionStorage.setItem(key, value); } catch (_) { /* private mode */ } };

export function writeRoute(replace = false) {
  const path = currentPath(), name = state.page === "screen" ? state.devices.find(d => d.id === state.screenId)?.name : TITLES[state.page];
  document.title = name ? `${name} · E-Ink Studio` : "E-Ink Studio";
  if (embedded && outer()) store(KEEP, JSON.stringify({ path, loaded: outer().performance.timeOrigin }));
  if (location.hash.replace(/^#\/?/, "") === path && !location.search) return;
  history[replace ? "replaceState" : "pushState"](null, "", `${location.pathname}#/${path}`);
}

/* Where to start: the page in the address, a link from outside (once), or after a reload where you were. */
export function firstRoute() {
  const own = parsePath(location.hash);
  if (location.hash.length > 2 && own) return own;
  const top = outer();
  const link = new URLSearchParams(location.search).get("open") || (embedded && top ? new URLSearchParams(top.location.search).get("open") : null);
  if (link && stored(OPENED) !== link) {
    // In Home Assistant the link stays in the address bar; open it only once per tab.
    if (embedded) store(OPENED, link);
    const route = parsePath(link);
    if (route) return route;
  }
  if (embedded && top) {
    try {
      const kept = JSON.parse(stored(KEEP) || "null"), reloaded = top.performance.getEntriesByType("navigation")[0]?.type === "reload";
      if (kept && reloaded && kept.loaded !== top.performance.timeOrigin) return parsePath(kept.path) || { page: "dash" };
    } catch (_) { /* start at Home */ }
  }
  return { page: "dash" };
}

/* The back button. With a dialog open it closes that first, as on a phone you expect; unsaved settings of a
   screen are only left when you agree. */
export function onBack(go) {
  addEventListener("popstate", () => {
    const open = [...document.querySelectorAll("dialog[open]")].pop();
    if (open) {
      writeRoute();
      if (open.dispatchEvent(new Event("cancel", { cancelable: true }))) open.close();
      return;
    }
    if (state.page === "screen" && $("#screen-detail form[data-dirty='true']") && !confirm("Discard unsaved changes?")) { writeRoute(); return; }
    go(parsePath(location.hash) || { page: "dash" });
  });
}
