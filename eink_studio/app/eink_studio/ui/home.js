import { $, $$, state, esc, enc, plural, icon, HOUSINGS } from "./state.js";
import { api, toast, designById } from "./api.js";
import { setPage, refresh, renderAll } from "./navigation.js";
import { screenStatus } from "./on-screen.js";
import { openScreenDialog } from "./add-screen.js";
import { openItemEditor } from "./editor.js";
import { haMode } from "./library.js";

/* ---------- Home: a calm overview ----------
   Greeting, four stat tiles from real data, the screens as small cards, and one list of things that need
   you. Every row in "Needs attention" carries the action that fixes it. */

const clock = iso => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const minutesUntil = iso => Math.round((Date.parse(iso) - Date.now()) / 60000);
function untilText(iso) {
  const m = minutesUntil(iso);
  if (!Number.isFinite(m)) return "";
  if (m <= 0) return "any moment";
  if (m < 60) return `in ${plural(m, "minute", "minutes")}`;
  return `at ${clock(iso)}`;
}
const upToDate = d => d.available !== false && !d.removing && !d.pending?.length;

/* The panel image, or the original photo when "Show originals" is on and the screen shows a photo. */
function screenSrc(d) {
  const item = d.current_item && designById(d.current_item.id);
  if (state.showOriginals && item?.has_original) return `api/designs/${enc(item.id)}/original?v=${enc(item.updated_at || "")}`;
  if (!d.current_item && !d.updated_at) return "";
  return `api/devices/${enc(d.id)}/preview?updated=${enc(d.updated_at || "")}`;
}

function dots(n, filled, tone = "") {
  return `<span class="dots" aria-hidden="true">${Array.from({ length: n }, (_, i) => `<i class="${i < filled ? "on " + tone : ""}"></i>`).join("")}</span>`;
}
function stat(label, value, sub, chart) {
  return `<div class="card stat"><span class="stat-l">${esc(label)}</span><span class="stat-v">${esc(value)}</span>${chart}<span class="stat-s">${esc(sub)}</span></div>`;
}
function renderStats() {
  const ds = state.devices, ok = ds.filter(upToDate).length;
  const batteries = ds.filter(d => d.battery_percent != null), low = batteries.sort((a, b) => a.battery_percent - b.battery_percent)[0];
  const next = ds.filter(d => d.next_checkin && Date.parse(d.next_checkin) > Date.now() - 60000).sort((a, b) => Date.parse(a.next_checkin) - Date.parse(b.next_checkin))[0];
  const on = state.rules.filter(r => r.enabled).length;
  $("#dash-stats").innerHTML = [
    stat("Screens", ds.length ? `${ok} of ${ds.length}` : "None yet", ds.length ? "up to date" : "Add one to start", dots(Math.max(ds.length, 1), ok, "ok")),
    stat("Lowest battery", low ? `${low.battery_percent}%` : "—", low ? low.name : "No battery reported", dots(10, low ? Math.round(low.battery_percent / 10) : 0, low && low.battery_percent <= 20 ? "bad" : low && low.battery_percent <= 40 ? "yellow" : "ok")),
    stat("Next check-in", next ? clock(next.next_checkin) : "—", next ? `${next.name}, ${untilText(next.next_checkin)}` : "Waiting for a screen", dots(6, next ? Math.max(1, 6 - Math.min(5, Math.floor(minutesUntil(next.next_checkin) / 10))) : 0, "blue")),
    stat("Rules", state.rules.length ? `${on} on` : "None", state.rules.length ? `of ${plural(state.rules.length, "rule", "rules")}` : "React to your home", dots(Math.max(state.rules.length, 1), on, "yellow")),
  ].join("");
}

function renderMiniScreens() {
  const box = $("#dash-screens"); box.replaceChildren();
  state.devices.forEach(d => {
    const hs = HOUSINGS[d.case_color] || HOUSINGS.black, src = screenSrc(d);
    const b = document.createElement("button"); b.type = "button"; b.className = "mini";
    b.setAttribute("aria-label", `${d.name}${d.current_item ? `, showing ${d.current_item.name}` : ""}. Open on the Screens page`);
    b.innerHTML = `<span class="mini-frame${d.case_color === "white" ? " light" : ""}" style="--h:${hs.h}"><span class="mini-panel">${src ? `<img alt="" loading="lazy" src="${src}">` : '<span class="empty">Nothing yet</span>'}</span></span>
      <span class="mini-name">${esc(d.name)}</span><span class="mini-sub">${esc(screenStatus(d))}</span>`;
    b.onclick = () => { state.sel = new Set([d.id]); state.preview = null; setPage("home"); renderAll(); };
    box.append(b);
  });
  const add = document.createElement("button"); add.type = "button"; add.className = "mini mini-add";
  add.innerHTML = `<span class="mini-frame">${icon("plus")}</span><span class="mini-name">Add a screen</span><span class="mini-sub">Nearby, new kit or simulated</span>`;
  add.onclick = () => openScreenDialog(); box.append(add);
}

function attentionItems() {
  const rows = [];
  if (!state.devices.length) rows.push({ tone: "info", text: "Add your first screen", sub: "A frame nearby, a new kit, or a simulated one to try things out.", label: "Add screen", run: () => openScreenDialog() });
  state.devices.forEach(d => {
    if (d.removing) rows.push({ tone: "warn", text: `${d.name} is being removed`, sub: "It goes at its next check-in. You can still keep it.", label: "Keep", run: async () => {
      await api(`devices/${enc(d.id)}/cancel-removal`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      await refresh("devices", "playlists", "rules"); toast("The screen stays, with its content back.");
    } });
    else if (d.available === false) rows.push({ tone: "warn", text: `${d.name} is out of reach`, sub: "Move it closer to a Bluetooth proxy, or check its battery.", label: "Open", run: () => openScreen(d) });
    else if (d.battery_percent != null && d.battery_percent <= 20) rows.push({ tone: "bad", text: `${d.name} battery at ${d.battery_percent}%`, sub: "Charge it soon. Longer check-ins save battery.", label: "Open", run: () => openScreen(d) });
  });
  state.designs.filter(it => it.source_refresh_error).forEach(it => rows.push({ tone: "warn", text: `${it.name} could not refresh`, sub: it.source_refresh_error, label: "Edit", run: () => openItemEditor(it) }));
  const integration = state.info?.integration || {};
  if (haMode() && ["installed", "updated"].includes(integration.status)) rows.push({ tone: "info", text: "Restart Home Assistant", sub: "This finishes updating the E-Ink Studio integration.", label: "Settings", run: () => $("#settings-toggle").click() });
  return rows;
}
function openScreen(d) { state.sel = new Set([d.id]); state.preview = null; setPage("home"); renderAll(); }
function renderAttention() {
  const box = $("#dash-attention"), rows = attentionItems(); box.replaceChildren();
  if (!rows.length) { box.innerHTML = `<div class="att-ok">${icon("check")}<span><b>All good.</b> Every screen is up to date.</span></div>`; return; }
  rows.forEach(r => {
    const row = document.createElement("div"); row.className = "att-row";
    row.innerHTML = `<span class="att-dot ${r.tone}" aria-hidden="true"></span><span class="grow"><b>${esc(r.text)}</b><small>${esc(r.sub)}</small></span>`;
    const b = document.createElement("button"); b.type = "button"; b.className = "btn"; b.textContent = r.label;
    b.onclick = async () => { b.disabled = true; try { await r.run(); } catch (e) { toast(e.message); } finally { b.disabled = false; } };
    row.append(b); box.append(row);
  });
}

function greeting() {
  const h = new Date().getHours();
  return h < 6 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}
export function renderDash() {
  if (!state.info || $("#page-dash").hidden) return;
  $("#greeting").textContent = greeting();
  const n = state.devices.length, showing = state.devices.filter(d => d.current_item).length;
  $("#dash-sub").textContent = n ? `${plural(n, "screen", "screens")}, ${showing} showing something. ${plural(state.designs.length, "item", "items")} in your library.` : "Let's put something on a screen.";
  renderStats(); renderMiniScreens(); renderAttention();
  syncViewToggles();
}

/* One switch for the whole app: show photos as the original or as the screen will show them. */
export function syncViewToggles() {
  $$("[data-view-toggle]").forEach(b => {
    b.setAttribute("aria-pressed", String(!!state.showOriginals));
    const label = state.showOriginals ? "Show as on the screen" : "Show originals";
    b.title = label; b.setAttribute("aria-label", label);
  });
}
$$("[data-view-toggle]").forEach(b => b.addEventListener("click", () => {
  state.showOriginals = !state.showOriginals;
  try { localStorage.setItem("eink-studio-originals", state.showOriginals ? "1" : ""); } catch (_) { /* private mode */ }
  renderAll();
}));
try { state.showOriginals = localStorage.getItem("eink-studio-originals") === "1"; } catch (_) { /* private mode */ }
