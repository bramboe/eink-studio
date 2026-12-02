import { $$, $, state } from "./state.js";
import { api } from "./api.js";
import { renderScreens } from "./screens.js";
import { renderPanel } from "./on-screen.js";
import { renderGallery, renderTiles } from "./library.js";
import { renderPlaylists } from "./playlists.js";
import { renderRules } from "./rules.js";

/* ---------- navigation ---------- */
function setPage(page) {
  $$("nav button").forEach(b => { const on = b.dataset.page === page; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  $("#page-home").hidden = page !== "home"; $("#page-rules").hidden = page !== "rules"; $("#new-rule").hidden = page !== "rules" || !$("#rule-editor").hidden;
  $(".search").style.visibility = page === "home" ? "" : "hidden";
}
$$("nav button").forEach(b => b.addEventListener("click", () => {state.ruleScreen=null; renderRules(); setPage(b.dataset.page); }));
function setView(view) {
  state.view = view;
  $$(".content-head .seg button").forEach(b => { const on = b.dataset.view === view; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); });
  $("#view-items").hidden = view !== "items"; $("#view-playlists").hidden = view !== "playlists";
}
$$(".content-head .seg button").forEach(b => b.addEventListener("click", () => setView(b.dataset.view)));
$("#search").addEventListener("input", () => { renderGallery(); renderPlaylists(); });

async function loadAll() {
  try {
    [state.info, state.devices, state.designs, state.playlists, state.rules, state.templates, state.fonts] = await Promise.all([
      api("info"), api("devices"), api("designs"), api("playlists"), api("rules"), api("templates"), api("fonts").catch(() => ({ families: [], aliases: {} })),
    ]);
    $("#app-status").textContent = `${state.info.mode === "ha_app" ? "Home Assistant" : "Standalone"} · v${state.info.version}`;
    if (["installed","updated"].includes(state.info.integration?.status)) $("#app-status").textContent += " · Restart Home Assistant to finish the update";
    renderTiles(); renderAll();
  } catch (error) { $("#app-status").textContent = `Could not connect · ${error.message}`; }
}
async function refresh(...keys) {
  const values = await Promise.all(keys.map(k => api(k)));
  keys.forEach((k, i) => { state[k] = values[i]; });
  renderAll();
}
function renderAll() { renderScreens(); renderPanel(); renderGallery(); renderPlaylists(); renderRules(); $("#pl-count").textContent = state.playlists.length ? `(${state.playlists.length})` : ""; }

export { setPage, renderAll, refresh, setView, loadAll };
