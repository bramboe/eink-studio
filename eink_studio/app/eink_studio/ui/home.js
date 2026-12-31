import { readyToUpdate, updateAll } from "./updates.js";
import { startImage, panelImage, itemTrouble, upToDate, $, $$, state, esc, enc, plural, icon, HOUSINGS, panelOf, isPortrait, itemOriginal, previewV, isFrame, isWifi } from "./state.js";
import { api, toast, designById } from "./api.js";
import { clock, dayTime } from "./times.js";
import { openSources, setPage, refresh, renderAll } from "./navigation.js";
import { screenStatus, picker, goneText } from "./on-screen.js";
import { openScreenDialog } from "./add-screen.js";
import { openScreenPage } from "./screen-page.js";
import { openItemEditor } from "./editor.js";
import { haMode } from "./library.js";

/* ---------- Home: a calm overview ----------
   Greeting, four stat tiles from real data, the screens as small cards, and one list of things that need
   you. Every row in "Needs attention" carries the action that fixes it. */

const minutesUntil = iso => Math.round((Date.parse(iso) - Date.now()) / 60000);
function untilText(iso) {
  const m = minutesUntil(iso);
  if (!Number.isFinite(m)) return "";
  if (m <= 0) return "any moment";
  if (m < 60) return `in ${plural(m, "minute", "minutes")}`;
  return `at ${clock(iso)}`;
}

/* The panel image, or the original photo when "Show originals" is on and the screen shows a photo. */
function screenSrc(d) {
  const item = d.current_item && designById(d.current_item.id);
  if (state.showOriginals && item?.has_original) return itemOriginal(item, d);
  if (!d.current_item && d.start_image) return startImage(d);
  if (!d.current_item && !d.updated_at) return "";
  return panelImage(d);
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

/* "Agenda · next at 14:30": what the screen shows and when it next checks in. Status wins when something is off. */
function miniLine(d) {
  const s = screenStatus(d);
  if (d.available === false && !d.removing) return d.last_seen ? `${s} · last seen ${dayTime(d.last_seen)}` : s;
  if (d.removing || d.pending?.length || d.override || d.assignment?.rule_id) return s;
  const what = d.current_item?.name || "Nothing yet";
  return d.next_checkin && Date.parse(d.next_checkin) > Date.now() ? `${what} · next ${untilText(d.next_checkin)}` : what;
}
function miniMeta(d) {
  const kind = isFrame(d) ? "PicPak 4.2″ · 4 colours" : `Simulated · ${panelOf(d).size} · ${panelOf(d).colour_label}`;
  const batt = d.battery_percent != null ? `<span class="${d.battery_percent <= 20 ? "low" : d.battery_percent <= 40 ? "mid" : ""}">Battery ${d.battery_percent}%</span> · ` : "";
  return batt + esc(kind);
}
function renderMiniScreens() {
  const box = $("#dash-screens"); box.replaceChildren();
  state.devices.forEach(d => {
    const hs = HOUSINGS[d.case_color] || HOUSINGS.black, src = screenSrc(d);
    const b = document.createElement("button"); b.type = "button"; b.className = "mini";
    b.setAttribute("aria-label", `${d.name}${d.current_item ? `, showing ${d.current_item.name}` : ""}. Open its page`);
    b.innerHTML = `<span class="mini-frame${d.case_color === "white" ? " light" : ""}" style="--h:${hs.h}"><span class="mini-panel${isPortrait(d) ? " portrait" : ""}">${src ? `<img alt="" loading="lazy" src="${src}">` : '<span class="empty">Nothing yet</span>'}</span></span>
      <span class="mini-name">${esc(d.name)}</span><span class="mini-sub">${esc(miniLine(d))}</span><span class="mini-meta">${miniMeta(d)}</span>`;
    b.onclick = () => openScreenPage(d);
    box.append(b);
  });
  const add = document.createElement("button"); add.type = "button"; add.className = "mini mini-add";
  add.innerHTML = `<span class="mini-frame">${icon("plus")}</span><span class="mini-name">Add a screen</span><span class="mini-sub">Nearby, new kit or simulated</span>`;
  add.onclick = () => openScreenDialog(); box.append(add);
}

/* "Later" hides a row for a day, remembered in this browser. */
const LATER = "eink-studio-later";
const laterMap = () => { try { return JSON.parse(localStorage.getItem(LATER) || "{}"); } catch (_) { return {}; } };
export const isLater = key => (laterMap()[key] || 0) > Date.now();
export function later(key) { const m = laterMap(); m[key] = Date.now() + 864e5; try { localStorage.setItem(LATER, JSON.stringify(m)); } catch (_) { /* private mode */ } }
/* Battery cost model shared with Screen settings: a fixed daily cost plus a cost per check-in. */
const checkinCost = (m, connection) => 20 + (1440 / m) * (connection === "ble" ? 1 : 2.5);
const putJson = (path, body) => api(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const exampleRule = () => state.rules.find(r => r.example && r.enabled === false);

function attentionItems() {
  const rows = [];
  if (!state.devices.length) rows.push({ tone: "info", text: "Add your first screen", sub: "A frame nearby, a new kit, or a simulated one to try things out.", label: "Add screen", run: () => openScreenDialog() });
  const ready = readyToUpdate();
  if (ready.length > 1) rows.push({ key: `update-all-${ready[0].update.version}`, tone: "info", text: `Firmware ${ready[0].update.version} for ${ready.length} frames`, sub: "They install it over Wi-Fi at their next check-in.", label: "Update all", run: updateAll });
  state.devices.forEach(d => {
    if (d.removing) rows.push({ tone: "warn", text: `${d.name} is being removed`, sub: "It goes at its next check-in. You can still keep it.", label: "Keep", run: async () => {
      await api(`devices/${enc(d.id)}/cancel-removal`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      await refresh("devices", "playlists", "rules"); toast("The screen stays, with its content back.");
    } });
    else if (d.available === false) rows.push({ tone: "warn", text: `${d.name} is out of reach`, sub: goneText(d), label: "Open", run: () => openScreen(d) });
    else if (d.update?.state === "failed") rows.push({ key: `update-${d.id}-${d.update.version}`, tone: "warn", text: `${d.name} was not updated`, sub: d.update.problem, label: "Open", run: () => openScreen(d) });
    else if (ready.length === 1 && ready[0] === d) rows.push({ key: `update-${d.id}-${d.update.version}`, tone: "info", text: `Firmware ${d.update.version} for ${d.name}`, sub: "It installs over Wi-Fi at the next check-in.", label: "Update", done: "The frame updates at its next check-in.",
      run: async () => { await api(`devices/${enc(d.id)}/firmware-update`, { method: "POST" }); await refresh("devices"); } });
    if (!d.removing && d.available !== false && d.battery_percent != null && d.battery_percent <= 40 && !d.charging) {
      const m = Number(d.settings?.checkin_minutes) || 30, conn = isWifi(d) ? "own" : d.settings?.connection;   // the same as in Screen settings
      const tone = d.battery_percent <= 20 ? "bad" : "warn", text = `${d.name} battery at ${d.battery_percent}%`;
      if (d.battery_percent <= 20) rows.push({ key: `battery-${d.id}`, tone, text, sub: "Charge it now. When the battery is empty, the frame stops updating.", label: "Open", run: () => openScreen(d) });
      else if (m < 60) {
        const gain = (checkinCost(m, conn) / checkinCost(60, conn)).toFixed(1).replace(/\.0$/, "");
        rows.push({ key: `battery-${d.id}`, tone, text, sub: `It checks in every ${m} minutes. Every hour gives about ${gain}× the battery life.`, label: "Check in hourly",
          done: `${d.name} now checks in every hour.`, run: async () => { await putJson(`devices/${enc(d.id)}/settings`, { ...d.settings, checkin_minutes: 60 }); await refresh("devices"); } });
      } else rows.push({ key: `battery-${d.id}`, tone, text, sub: "Charge it soon. It already checks in every hour or less often.", label: "Open", run: () => openScreen(d) });
    }
  });
  const ex = exampleRule();
  if (ex && !welcomeShown()) rows.push({ key: `example-${ex.id}`, tone: "info", text: "Try the example rule", sub: `“${ex.name}” is ready but off. Turn it on and it takes over a screen by itself, then hands it back.`,
    label: "Turn on", done: `“${ex.name}” is on.`, run: async () => { await putJson(`rules/${enc(ex.id)}`, { ...ex, enabled: true }); await refresh("rules"); } });
  state.designs.forEach(it => {
    const trouble = itemTrouble(it); if (!trouble) return;
    rows.push({ tone: "warn", text: `${it.name} is not being updated`, sub: trouble.reason,
      label: trouble.missing ? (trouble.vault ? "Connect vault" : trouble.place ? "Set location" : "Connect feed") : trouble.feed ? "Check feed" : "Open item", run: () => trouble.feed || trouble.missing ? openSources() : openItemEditor(it) });
  });
  // The first-run steps already ask for this.
  if (!welcomeShown()) state.devices.filter(d => !d.current_item && !d.pending?.length && !d.removing && d.available !== false).forEach(d =>
    rows.push({ key: `empty-${d.id}`, tone: "info", text: `${d.name} shows nothing yet`, sub: d.start_image ? "Scan the code on it with your phone, or choose here." : "Choose an item or a playlist for it.", label: "Choose content", run: () => picker([d]) }));
  const integration = state.info?.integration || {};
  if (haMode() && ["installed", "updated"].includes(integration.status)) rows.push({ tone: "info", text: "Restart Home Assistant", sub: "This finishes updating the E-Ink Studio integration.", label: "Settings", run: () => $("#settings-toggle").click() });
  return rows.filter(r => !r.key || !isLater(r.key));
}
const openScreen = d => openScreenPage(d);
function renderAttention() {
  const box = $("#dash-attention"), rows = attentionItems(); box.replaceChildren();
  if (!rows.length) {
    const behind = state.devices.filter(d => !upToDate(d)), waiting = behind.filter(d => d.pending?.length).length;
    const line = !behind.length ? "Every screen is up to date." : waiting === behind.length ? `${plural(waiting, "screen changes", "screens change")} at the next check-in.` : "Nothing needs you right now.";
    box.innerHTML = `<div class="att-ok">${icon("check")}<span><b>${behind.length ? "Nothing to do." : "All good."}</b> ${line}</span></div>`; return;
  }
  rows.forEach(r => {
    const row = document.createElement("div"); row.className = "att-row";
    row.innerHTML = `<span class="att-dot ${r.tone}" aria-hidden="true"></span><span class="grow"><b>${esc(r.text)}</b><small>${esc(r.sub)}</small></span>`;
    const acts = document.createElement("span"); acts.className = "att-acts";
    const b = document.createElement("button"); b.type = "button"; b.className = "btn pri"; b.textContent = r.label;
    b.onclick = async () => { b.disabled = true; try { await r.run(); if (r.done) toast(r.done); } catch (e) { toast(e.message); } finally { b.disabled = false; } };
    acts.append(b);
    if (r.key) { const l = document.createElement("button"); l.type = "button"; l.className = "btn text"; l.textContent = "Later"; l.onclick = () => { later(r.key); renderAttention(); }; acts.append(l); }
    row.append(acts); box.append(row);
  });
}

/* First run: three steps that tick themselves off from real data. Skip or hide it; it also goes once all
   three are done. */
const WELCOME = "eink-studio-welcome";
const welcomeState = () => { try { return JSON.parse(localStorage.getItem(WELCOME) || "{}"); } catch (_) { return {}; } };
function saveWelcome(patch) { try { localStorage.setItem(WELCOME, JSON.stringify({ ...welcomeState(), ...patch })); } catch (_) { /* private mode */ } }
function welcomeSteps() {
  const w = welcomeState(), ex = exampleRule();
  return [
    { done: state.devices.length > 0, title: "Add your first screen", sub: "A frame nearby, a new kit, or a simulated one.", label: "Add screen", run: () => openScreenDialog() },
    { done: state.devices.some(d => d.current_item), title: "Choose what it shows", sub: `Photos, your calendar, a sensor.${state.designs.length ? ` ${plural(state.designs.length, "item is", "items are")} ready.` : ""}`, label: "Browse", run: () => setPage("library") },
    { done: state.rules.some(r => r.enabled) || !!w.skipReact, title: "Let it react", sub: ex ? `Turn on “${ex.name}”, or make your own rule. Optional.` : "Show something when your home changes, like the front door opening. Optional.",
      label: ex ? "Turn on" : "New rule", run: async () => { if (ex) { await putJson(`rules/${enc(ex.id)}`, { ...ex, enabled: true }); await refresh("rules"); toast(`“${ex.name}” is on.`); } else setPage("rules"); },
      skip: () => saveWelcome({ skipReact: true }) },
  ];
}
/* Before the first screen: three frames showing real example items, so you see what you will get. */
function welcomeArt() {
  const order = ["agenda", "weekly_menu", "reminders", "sensor", "text", "drawing", "photo"], picked = [];
  for (const type of order) {
    const it = state.designs.find(x => (x.template || x.type) === type && !picked.includes(x));
    if (it) picked.push(it);
    if (picked.length === 3) break;
  }
  for (const it of state.designs) { if (picked.length >= 3) break; if (!picked.includes(it)) picked.push(it); }
  return picked.map((it, i) => [it, ["black", "white", "blue"][i]]);
}
function welcomeShown() { return !welcomeState().hidden && welcomeSteps().some(s => !s.done); }
function renderWelcome() {
  const box = $("#dash-welcome"), steps = welcomeSteps(), show = welcomeShown();
  box.hidden = !show; if (!show) return;
  const next = steps.findIndex(s => !s.done);
  const art = state.devices.length ? [] : welcomeArt();
  box.classList.toggle("has-art", art.length > 0);
  box.innerHTML = `<div class="wl-main"><div class="wl-head"><div class="grow"><h2 id="h-welcome">${state.devices.length ? "Almost there" : "Welcome. Let's put something on a screen."}</h2><p class="hint">Three steps. Everything starts filled in from your home, so you only change what you want.</p></div><button type="button" class="hbtn" aria-label="Hide these steps">${icon("x")}</button></div><ol class="wl-steps"></ol>${state.devices.length ? "" : '<button type="button" class="link-btn wl-sim">No frame yet? Start with a simulated screen →</button>'}</div>` +
    (art.length ? `<div class="wl-art" aria-hidden="true">${art.map(([it, colour], i) => `<span class="wl-frame f${i}${colour === "white" ? " light" : ""}" style="--h:${(HOUSINGS[colour] || HOUSINGS.black).h}"><img alt="" loading="lazy" src="api/designs/${enc(it.id)}/preview?v=${previewV(it)}"></span>`).join("")}</div>` : "");
  $(".wl-head .hbtn", box).onclick = () => { saveWelcome({ hidden: true }); renderDash(); };
  $(".wl-sim", box)?.addEventListener("click", () => openScreenDialog());
  steps.forEach((s, i) => {
    const li = document.createElement("li"); li.className = "wl-step" + (s.done ? " done" : i === next ? " next" : "");
    li.innerHTML = `<span class="wl-n" aria-hidden="true">${s.done ? icon("check") : i + 1}</span><span class="grow"><b>${esc(s.title)}</b><small>${esc(s.done ? "Done" : s.sub)}</small></span>`;
    if (!s.done) {
      const b = document.createElement("button"); b.type = "button"; b.className = "btn " + (i === next ? "pri" : "outline"); b.textContent = s.label;
      b.onclick = async () => { b.disabled = true; try { await s.run(); } catch (e) { toast(e.message); } finally { b.disabled = false; } };
      li.append(b);
      if (s.skip) { const k = document.createElement("button"); k.type = "button"; k.className = "btn text"; k.textContent = "Skip"; k.onclick = () => { s.skip(); renderDash(); }; li.append(k); }
    }
    $(".wl-steps", box).append(li);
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
  renderWelcome(); renderStats(); renderMiniScreens(); renderAttention();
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
