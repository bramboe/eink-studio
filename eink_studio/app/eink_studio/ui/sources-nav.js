import { $, state, esc } from "./state.js";
import { api } from "./api.js";

/* Sources in the sidebar: Home Assistant, Immich and a calendar feed, each with a status dot.
   Statuses are fetched once and again after Settings closes; a click opens the matching Settings card. */
let status = null, loading = false;
async function load() {
  loading = true;
  const get = id => api(`sources/${id}/status`).then(s => !!s.connected).catch(() => false);
  const [immich, ics] = await Promise.all([get("immich"), get("ics")]);
  status = { immich, ics }; loading = false; renderSideSources();
}
export function renderSideSources(force = false) {
  if (force || (!status && !loading && state.info)) { load(); if (!status) return; }
  const box = $("#side-sources"); if (!box || !status) return;
  const integration = state.info?.integration?.status;
  const ha = state.info?.mode === "ha_app"
    ? (integration === "active" ? ["on", "Connected"] : ["warn", "Restart Home Assistant to finish"])
    : ["off", "Not in Home Assistant"];
  const rows = [
    ["Home Assistant", ...ha, "#set-ha"],
    ["Immich", ...(status.immich ? ["on", "Connected"] : ["off", "Not connected"]), "#set-sources"],
    ["ICS feed", ...(status.ics ? ["on", "Connected"] : ["off", "Not connected"]), "#set-sources"],
  ];
  box.innerHTML = '<p class="side-label side-text">Sources</p>' + rows.map(([name, tone, note, target]) =>
    `<button type="button" class="side-src" data-target="${target}" title="${esc(name)}: ${esc(note)}"><i class="src-dot ${tone}" aria-hidden="true"></i><span class="side-text">${esc(name)}</span><span class="visually-hidden">: ${esc(note)}</span></button>`).join("");
  box.querySelectorAll(".side-src").forEach(b => b.onclick = () => { $("#settings-toggle").click(); requestAnimationFrame(() => $(b.dataset.target)?.scrollIntoView({ block: "start" })); });
}
$("#settings-dialog").addEventListener("close", () => renderSideSources(true));
