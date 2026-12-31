import { $$, $, state } from "./state.js";
import { api, json, toast } from "./api.js";
import { renderScreens } from "./screens.js";
import { renderPanel } from "./on-screen.js";
import { renderBin, renderGallery, renderTiles, renderPhoneQr, phoneAddress } from "./library.js";
import { renderPlaylists } from "./playlists.js";
import { renderRules } from "./rules.js";
import { renderDash, syncViewToggles } from "./home.js";
import { renderSideSources } from "./sources-nav.js";
import { openScreenPage, renderScreenPage, syncScreenPage } from "./screen-page.js";
import { picker } from "./on-screen.js";
import { renderVaultCards } from "./add-content.js";
import { renderInsights } from "./insights.js";
import { openMenu } from "./menu.js";
import { firstRoute, onBack, writeRoute } from "./routes.js";
import { mayLeavePage } from "./unsaved.js";

/* ---------- navigation ----------
   Home is the dashboard; Screens and Library share the workspace (Library scrolls to the content);
   Add content and Rules are their own pages. The sidebar (desktop) and tab bar (phone) both use data-page. */
const PAGE_EL = { dash: "#page-dash", home: "#page-home", library: "#page-home", playlists: "#page-home", add: "#page-add", rules: "#page-rules", insights: "#page-insights", screen: "#page-screen" };
function setPage(page, { replace = false } = {}) {
  if (!PAGE_EL[page]) page = "dash";
  if (state.page === "screen" && page !== "screen" && !mayLeavePage()) return;
  if (page !== "add") state.returnTo = null;
  state.page = page;
  $$("[data-page]").forEach(b => { const on = b.dataset.page === (page === "screen" ? "home" : page); b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  $$(".page").forEach(el => { el.hidden = true; }); $(PAGE_EL[page]).hidden = false;
  $("#new-rule").hidden = page !== "rules" || !$("#rule-editor").hidden;
  document.body.dataset.page = page;
  if (page === "library" || page === "playlists") $("#h-content").textContent = page === "playlists" ? "Playlists" : "Library";
  if (page === "playlists") setView("playlists");
  if (page === "library") { setView("items"); requestAnimationFrame(() => $(".content-head").scrollIntoView({ block: "start" })); }
  else if (page === "home") { $(".col.right").scrollTop = 0; defaultSelection(); renderScreens(); renderPanel(); }
  if (page === "dash") renderDash();
  if (page === "add") renderVaultCards();
  if (page === "insights") { $("#page-insights").scrollTop = 0; renderInsights(); }
  if (page === "screen") { $("#page-screen").scrollTop = 0; renderScreenPage(); }
  if (page === "home" || page === "library" || page === "playlists") renderGallery();
  // A screen that is gone has sent us on to Screens by now; that page has its address already.
  if (state.page === page) writeRoute(replace);
}
/* Open the page an address stands for, without adding a step to the history. */
function openRoute(route) {
  if (route.page !== "screen") { setPage(route.page, { replace: true }); return; }
  const d = state.devices.find(x => x.id === route.id);
  if (!d) { setPage("home", { replace: true }); toast("This screen is no longer here."); return; }
  openScreenPage(d, route.tab === "choose" ? "overview" : route.tab, { replace: true });
  // From the code on an empty screen: straight to what it should show.
  if (route.tab === "choose" && !d.current_item && !d.removing) picker([d]);
}
onBack(openRoute);
/* Sidebar: collapse to icons only (desktop); remembered in this browser. */
export function setSideCollapsed(on) {
  document.body.classList.toggle("side-collapsed", on);
  const b = $("#side-collapse"), label = on ? "Expand sidebar" : "Collapse sidebar";
  b.setAttribute("aria-expanded", String(!on)); b.setAttribute("aria-label", label); b.title = label;
  $$("[data-side-choice]").forEach(c => { const sel = (c.dataset.sideChoice === "icons") === on; c.classList.toggle("on", sel); c.setAttribute("aria-checked", String(sel)); });
  $$(".side-nav button").forEach(n => { n.title = on ? n.querySelector(".side-text").textContent : ""; });
  try { localStorage.setItem("eink-studio-side", on ? "collapsed" : ""); } catch (_) { /* private mode */ }
}
$("#side-collapse").addEventListener("click", () => setSideCollapsed(!document.body.classList.contains("side-collapsed")));
try { setSideCollapsed(localStorage.getItem("eink-studio-side") === "collapsed"); } catch (_) { /* private mode */ }
$$("[data-page]").forEach(b => b.addEventListener("click", () => { state.ruleScreen = null; renderRules(); setPage(b.dataset.page); }));
document.addEventListener("click", e => {
  const go = e.target.closest("[data-go],[data-page-link]");
  if (go) setPage(go.dataset.go || go.dataset.pageLink);
});
function setView(view) {
  state.view = view;
  $$(".content-head .seg button").forEach(b => { const on = b.dataset.view === view; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); });
  $("#view-items").hidden = view !== "items"; $("#view-playlists").hidden = view !== "playlists";
}
$$(".content-head .seg button").forEach(b => b.addEventListener("click", () => setPage(b.dataset.view === "playlists" ? "playlists" : "library")));
$("#search").addEventListener("input", () => { renderGallery(); renderPlaylists(); });

/* The first address a phone can use is remembered for the codes on empty screens; Settings can change it. */
async function knowAddress() {
  const address = phoneAddress();
  if (!address || state.info.app_address) return;
  try {
    state.info.app_address = (await api("settings/app-address", json("PUT", { url: address }))).url;
    state.devices = await api("devices");
  } catch (_) { /* an address a phone cannot use: empty screens stay empty */ }
}
async function loadAll() {
  try {
    [state.info, state.devices, state.designs, state.playlists, state.rules, state.templates, state.bin, state.fonts] = await Promise.all([
      api("info"), api("devices"), api("designs"), api("playlists"), api("rules"), api("templates"), api("bin"), api("fonts").catch(() => ({ families: [], aliases: {} })),
    ]);
    $("#app-status").hidden = true;
    await knowAddress();
    renderTiles(); renderAll(); if (state.page) setPage(state.page, { replace: true }); else openRoute(firstRoute());
    return true;
  } catch (error) { $("#app-status").textContent = "Could not connect"; $("#dash-sub").textContent = error.message; return false; }
}
/* The app is back after it did not answer. Everything may have changed; what you were typing stays. */
async function catchUp() {
  if (!state.info) return loadAll();
  const before = state.info.version; state.info = await api("info");
  await refresh("devices", "designs", "playlists", "rules", "bin");
  return state.info.version === before || "updated";
}
async function refresh(...keys) {
  const values = await Promise.all(keys.map(k => api(k)));
  keys.forEach((k, i) => { state[k] = values[i]; });
  renderAll();
}
/* What the frames did since the last look. Home and the page of a screen show it too, once nobody is busy there. */
let drawnAt = 0, behind = false;
async function syncDevices() {
  const before = state.devices, now = await api("devices");
  if (state.devices !== before) return; // you did something in the meantime, and that is newer
  const changed = JSON.stringify(now) !== JSON.stringify(before);
  state.devices = now; behind ||= changed;
  if (changed || Date.now() - drawnAt >= 30000) { drawnAt = Date.now(); renderScreens(); renderPanel(); }
  if (!behind || openMenu || $("dialog[open], .att-row button:disabled, .wl-step button:disabled, .sdp-send button:disabled")) return;
  behind = false;
  keepFocus(() => { renderDash(); syncScreenPage(); });
}
/* Drawing again replaces the buttons. Whoever was on one with the keyboard stays on it. */
const nameOf = n => (n.closest(".att-row, .wl-step")?.querySelector("b")?.textContent || "") + (n.getAttribute("aria-label") || n.textContent.trim().replace(/\s*\d+$/, ""));
function keepFocus(draw) {
  const held = document.activeElement, box = held?.closest("#page-dash, #screen-detail"), name = box && nameOf(held);
  draw();
  if (box && !held.isConnected) [...box.querySelectorAll(held.tagName)].find(n => nameOf(n) === name)?.focus({ preventScroll: true });
}
/* Screens always has a screen selected: the first one, unless you picked another. */
function defaultSelection() {
  if (state.page === "home" && state.devices.length && !state.sel.size) state.sel = new Set([state.devices[0].id]);
}
function renderAll() {
  defaultSelection();
  renderScreens(); renderPanel(); renderGallery(); renderBin(); renderPlaylists(); renderRules(); renderDash(); renderScreenPage(); renderPhoneQr(); syncViewToggles();
  $("#pl-count").textContent = state.playlists.length ? `(${state.playlists.length})` : "";
  $("#nav-screens").textContent = state.devices.length || ""; $("#nav-library").textContent = state.designs.length || "";
  $("#nav-playlists").textContent = state.playlists.length || ""; renderSideSources();
}

/* Settings, opened at the sources (or another card). From the editor it opens on top, so nothing typed is lost. */
function openSources(card = "#set-sources") {
  $("#settings-toggle").click();
  requestAnimationFrame(() => $(card)?.scrollIntoView({ block: "start" }));
}

export { catchUp, openSources, setPage, renderAll, refresh, syncDevices, setView, loadAll };
