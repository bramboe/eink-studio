import { $, state, plural } from "./state.js";

/* ---------- helpers ---------- */
/* A short message at the bottom. As a popover it is drawn over a window that is open, so what went wrong there shows. */
const toast = (message, stays = 3200) => {
  const el = $("#toast");
  if (el.showPopover) { el.popover = "manual"; if (el.matches(":popover-open")) el.hidePopover(); el.showPopover(); }
  el.textContent = message; el.classList.add("show"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("show"), stays);
};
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

/* A photo from the phone's picker can arrive at the server empty (WebKit sends some picked files lazily,
   and the Home Assistant app can drop them). Make an in-memory copy first, scaled to at most 2400 px:
   that always uploads, and is much smaller than a 12-megapixel original. */
async function photoFile(file) {
  const base = (file.name || "photo").replace(/\.[^.]+$/, "");
  try {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 2400 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas"); c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height); bmp.close?.();
    const png = file.type === "image/png";
    const blob = await new Promise(r => c.toBlob(r, png ? "image/png" : "image/jpeg", 0.92));
    if (blob && blob.size) return new File([blob], base + (png ? ".png" : ".jpg"), { type: blob.type });
  } catch (_) { /* fall back to a plain copy */ }
  const bytes = await file.arrayBuffer();
  if (!bytes.byteLength) throw new Error("This photo could not be read. Save it to your device first, then try again.");
  return new File([bytes], file.name || "photo.jpg", { type: file.type || "image/jpeg" });
}

// How often a screen can check in: every 5 minutes up to an hour, or 3 hours. The same as CHECKIN_MINUTES in devices.py.
const checkinChoices = [...Array.from({ length: 12 }, (_, i) => (i + 1) * 5), 180].map(n => [String(n), n === 60 ? "1 hour" : n > 60 ? n / 60 + " hours" : n + " minutes"]);
export { checkinChoices, photoFile, api, playlistById, toast, designById, json, intervalLabel };
