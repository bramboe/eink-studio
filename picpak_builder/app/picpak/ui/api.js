import { $, state, plural } from "./state.js";

/* ---------- helpers ---------- */
const toast = message => { const el = $("#toast"); el.textContent = message; el.classList.add("show"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("show"), 3200); };
async function api(path, options = {}) {
  const response = await fetch(`api/${path}`, options);
  if (!response.ok) { let detail = response.statusText; try { detail = (await response.json()).detail || detail; } catch (_) { /* not JSON */ } throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail)); }
  if (response.status === 204) return null;
  return response.headers.get("content-type")?.includes("application/json") ? response.json() : response;
}
const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const designById = id => state.designs.find(d => d.id === id);
const playlistById = id => state.playlists.find(p => p.id === id);
const intervalLabel = s => s >= 86400 ? (s === 86400 ? "daily" : `every ${Math.round(s / 86400)} days`) : s >= 3600 ? `every ${plural(Math.round(s / 3600), "hour", "hours")}` : `every ${plural(Math.max(1, Math.round(s / 60)), "minute", "minutes")}`;

export { api, playlistById, toast, designById, json, intervalLabel };
