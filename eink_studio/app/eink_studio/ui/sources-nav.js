import { $, state, esc, itemTrouble } from "./state.js";
import { api } from "./api.js";
import { openSources } from "./navigation.js";

/* Sources in the sidebar: Home Assistant, Immich, a calendar feed and an Obsidian vault, each with a status dot.
   Statuses are fetched once and again after Settings closes; a click opens the matching Settings card. */
let status = null, loading = false;
async function load() {
  loading = true;
  const get = id => api(`sources/${id}/status`).then(s => !!s.connected).catch(() => false);
  const [immich, ics, obsidian] = await Promise.all([get("immich"), get("ics"), api("sources/obsidian/status").catch(() => ({}))]);
  status = { immich, ics, obsidian }; loading = false; renderSideSources();
}
export function renderSideSources(force = false) {
  if (force || (!status && !loading && state.info)) { load(); if (!status) return; }
  const box = $("#side-sources"); if (!box || !status) return;
  const integration = state.info?.integration?.status;
  const ha = state.info?.mode === "ha_app"
    ? (integration === "active" ? ["on", "Connected"] : ["warn", "Restart Home Assistant to finish"])
    : ["off", "Not in Home Assistant"];
  // An item that reads the feed could not: say so here too.
  const feedTrouble = state.designs.some(it => itemTrouble(it)?.feed);
  const vaultTrouble = state.designs.some(it => itemTrouble(it)?.vault);
  const rows = [
    ["Home Assistant", ...ha, "#set-ha"],
    ["Immich", ...(status.immich ? ["on", "Connected"] : ["off", "Not connected"]), "#set-sources"],
    ["ICS feed", ...(feedTrouble ? ["warn", status.ics ? "Could not be read" : "Not connected, but an item needs it"] : status.ics ? ["on", "Connected"] : ["off", "Not connected"]), "#set-sources"],
    ["Obsidian", ...(vaultTrouble ? ["warn", status.obsidian.connected ? "A note could not be read" : "Not connected, but an item needs it"] : status.obsidian.error ? ["warn", "Not reachable, screens use the copy"] : status.obsidian.connected ? ["on", "Connected"] : ["off", "Not connected"]), "#set-sources"],
  ];
  box.innerHTML = '<p class="side-label side-text">Sources</p>' + rows.map(([name, tone, note, target]) =>
    `<button type="button" class="side-src" data-target="${target}" title="${esc(name)}: ${esc(note)}"><i class="src-dot ${tone}" aria-hidden="true"></i><span class="side-text">${esc(name)}</span><span class="visually-hidden">: ${esc(note)}</span></button>`).join("");
  box.querySelectorAll(".side-src").forEach(b => b.onclick = () => openSources(b.dataset.target));
}
$("#settings-dialog").addEventListener("close", () => renderSideSources(true));
