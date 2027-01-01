import { $, state, setField, ago, enc, esc, icon, HOUSINGS, panelOf, isPortrait, ORIENTATIONS, itemPreview, CONNECTIONS, INK_HEX, isFrame, isWifi, connectionOf, plural, base } from "./state.js";
import { clock as time, dayTime, later } from "./times.js";
import { mayLeavePage } from "./unsaved.js";
import { checkinChoices, api, json, toast, designById, playlistById, intervalLabel } from "./api.js";
import { settingsLabel } from "./playlist-times.js";
import { renderAll, refresh, setPage } from "./navigation.js";
import { renderRules } from "./rules.js";
import { writeRoute } from "./routes.js";
import { screenView, showIdentify } from "./screens.js";
import { showMenu } from "./menu.js";
import { screenStatus, picker, command, goneText, backLabel } from "./on-screen.js";
import { openManage, pressScreen, checkinLine, impactOf, connectionChoices, actionPairs, actionLabels, pressLabels, gestureLabels, options } from "./screen-settings.js";
import { haMode } from "./library.js";
import { loadEntities } from "./editor.js";
import { openRestore } from "./add-screen.js";
import { isUpdating } from "./updates.js";

/* One screen on its own page: Overview (what it shows, what comes next, details), Content (its playlist
   or item), Display (how and when it updates), Button (what a press does) and Activity (what happened). Opened from Home and
   from the Screens panel; "Screens" in the breadcrumb goes back with this screen still selected. */

const TABS = [["overview", "Overview"], ["content", "Content"], ["display", "Display"], ["button", "Button"], ["activity", "Activity"]];
const tabsFor = d => TABS.filter(([id]) => id !== "button" || panelOf(d).button);
const inksOf = d => panelOf(d).colours.map(c => [c[0].toUpperCase() + c.slice(1), INK_HEX[c]]);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const current = () => state.devices.find(d => d.id === state.screenId);
const minutesLabel = n => n >= 60 ? (n === 60 ? "Every hour" : `Every ${n / 60} hours`) : `Every ${n} minutes`;
const modelOf = d => isWifi(d) ? "PicPak 4.2″" : d.ble_address ? (d.firmware?.mode === "stock" ? "PicPak 4.2″" : "PicPak 4.2″ (C6 test board)") : "Simulated " + panelOf(d).name;
const statusChip = s => /Rule|Temporary/.test(s) ? "chip bad" : /Out of reach|Battery|Waiting|Removing/.test(s) ? "chip warn" : /^▶|Linked/.test(s) ? "chip ok" : "chip";

export function openScreenPage(d, tab = "overview", options) {
  state.screenId = d.id; state.screenTab = tab; state.sel = new Set([d.id]); state.preview = null;
  setPage("screen", options);
}

export function renderScreenPage() {
  const box = $("#screen-detail"); if (!box || state.page !== "screen") return;
  const d = current();
  if (!d) { box.replaceChildren(); setPage("home", { replace: true }); return; }
  if (!tabsFor(d).some(([id]) => id === state.screenTab)) state.screenTab = "overview";
  const keep = box.dataset.for === d.id + "/" + state.screenTab && box.querySelector("form[data-dirty='true']");
  if (keep) { renderHead(d); return; }
  box.dataset.for = d.id + "/" + state.screenTab; box.replaceChildren(); box.classList.toggle("is-portrait", isPortrait(d));
  box.append(el("div", "sdp-head-wrap"), el("div", "sdp-tabs"), el("div", "sdp-body"));
  renderHead(d);
  const body = $(".sdp-body", box);
  ({ overview, content, display, button: buttonTab, activity: activityTab })[state.screenTab](d, body);
}

/* After a check-in. A form stays as it is, and so does the line about Identify until the frame has been here. */
let seen = null;
export function syncScreenPage() {
  const box = $("#screen-detail"), d = current(), note = $(".sdp-ident", box), before = seen;
  if (state.page === "screen" && d && $("form", box)) renderHead(d); else renderScreenPage();
  if (note && !note.hidden && d?.last_seen === before) $(".sdp-ident", box)?.replaceWith(note);
}

function renderHead(d) {
  seen = d.last_seen;
  const box = $("#screen-detail"), wrap = $(".sdp-head-wrap", box), status = screenStatus(d);
  const pl = playlistById(base(d)?.playlist_id);
  wrap.innerHTML = `<nav class="sdp-crumb" aria-label="Breadcrumb"><button type="button" class="link-btn" data-crumb>Screens</button><span aria-hidden="true">/</span><span>${esc(d.name)}</span></nav>
    <div class="sdp-head"><div class="grow sdp-title"><div class="sdp-name"><h1>${esc(d.name)}</h1><span class="${statusChip(status)}">${esc(status)}</span><span class="chip">${esc(panelOf(d).colour_label)}</span></div>
    <p class="sdp-meta">${esc([modelOf(d), connectionOf(d), d.last_seen ? (d.available === false ? "last seen " : "checked in at ") + dayTime(d.last_seen) : "no check-in yet", !isUpdating(d.update) && d.available !== false && later(d.next_checkin) ? "next at " + dayTime(d.next_checkin) : ""].filter(Boolean).join(" · "))}</p>
    <p class="sdp-ident" hidden></p></div>
    <div class="sdp-actions"><button type="button" class="btn more" aria-label="More for ${esc(d.name)}" aria-haspopup="menu">⋯</button><button type="button" class="btn outline" data-identify>Identify</button><button type="button" class="btn pri" data-now>${d.override ? backLabel(d) : "Show something now"}</button></div></div>`;
  $("[data-crumb]", wrap).onclick = () => setPage("home");
  const more = $(".more", wrap);
  more.onclick = () => showMenu(more, [
    // Only a simulated screen comes when the app calls. A frame sleeps until its next check-in, or a tap on its button.
    ...(isFrame(d) ? [] : [{ label: "Check in now", icon: "refresh", run: () => api("devices/" + enc(d.id) + "/refresh", { method: "POST" }).then(() => refresh("devices")).then(() => toast("Checked in.")).catch(e => toast(e.message)) }]),
    { label: "Name, area and more…", icon: "gear", run: () => openManage(d) },
    ...(state.rules.some(r => r.target_device_ids?.includes(d.id)) ? [{ label: "Rules for this screen", icon: "bolt", run: () => { state.ruleScreen = d.id; setPage("rules"); renderRules(); } }] : []),
  ]);
  $("[data-identify]", wrap).onclick = () => identify(d);
  $("[data-now]", wrap).onclick = () => d.override ? command(d, { action: "return" }).catch(e => toast(e.message)) : picker([d], "temporary");
  const tabs = $(".sdp-tabs", box); tabs.replaceChildren(); tabs.setAttribute("role", "tablist");
  const count = pl ? pl.design_ids.length : base(d)?.item_id ? 1 : 0;
  for (const [id, label] of tabsFor(d)) {
    const b = el("button", "sdp-tab"); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(id === state.screenTab));
    const n = id === "content" ? count : id === "activity" ? d.activity_today || 0 : 0;
    b.innerHTML = esc(label) + (n ? ` <span class="n"${id === "activity" ? ' title="Today"' : ""}>${n}</span>` : "");
    b.onclick = () => {
      if (id === state.screenTab || !mayLeavePage()) return;
      state.screenTab = id; renderScreenPage(); writeRoute(true);
    };
    tabs.append(b);
  }
}

async function identify(d) {
  const note = $(".sdp-ident");
  if (d.ble_address && !confirm("Show the identify image on this frame? It replaces what the frame shows until its next change and takes about a minute.")) return;
  try {
    const r = await api("devices/" + enc(d.id) + "/identify", { method: "POST" });
    note.hidden = false;
    if (r.queued) note.textContent = `The frame shows a big ${r.number} at its next check-in, and its own content again at the one after. Tap its button to wake it now.`;
    else if (r.sent) note.textContent = `The frame shows a big ${r.number} once its refresh is done, then goes back to what it showed.`;
    else { showIdentify(d.id, r.number, r.colour); note.textContent = `Showing a big ${r.number} on this screen for a moment.`; renderOverviewImage(d);
      setTimeout(() => { note.hidden = true; if (current()) renderOverviewImage(current()); }, 15100); }
  } catch (e) { toast(e.message); }
}

// A frame with its own firmware only listens in pairing mode, so new content waits for a send.
async function sendToFrame(d, note, button) {
  button.disabled = true; note.textContent = "Sending over Bluetooth. This takes about half a minute; keep the frame close.";
  try {
    await api("devices/" + enc(d.id) + "/send-frame", { method: "POST" });
    toast(`${d.name} has its new image. The panel needs about 20 seconds to draw it.`); await refresh("devices");
  } catch (e) { note.textContent = e.message; button.disabled = false; }
}

/* ---------- Firmware over Wi-Fi ---------- */
function updateNote(d) {
  const u = d.update; if (!u || d.removing) return null;
  const box = el("div", "banner sdp-send sdp-update"), text = el("p"), say = (lead, rest) => { text.replaceChildren(el("b", "", lead), " " + rest); };
  text.setAttribute("role", "status"); box.append(text);
  const act = (label, method, done) => {
    const b = el("button", method === "POST" ? "btn tint" : "btn text", label); b.type = "button";
    b.onclick = async () => { b.disabled = true; try { await api(`devices/${enc(d.id)}/firmware-update`, { method }); await refresh("devices"); toast(done); } catch (e) { toast(e.message); b.disabled = false; } };
    box.append(b);
  };
  const start = label => act(label, "POST", "The frame updates at its next check-in.");
  if (u.how === "again") say(`Firmware ${u.version} is available.`, "The version on this frame cannot take it over Wi-Fi. Install it once more by hand; after that, updates arrive over Wi-Fi again. Do not remove this screen, so it keeps its name and content. Installed over Bluetooth? Hold the button for 20 seconds until the original firmware is back, open Add screen and install the firmware. Then choose Change Wi-Fi there. Installed over USB? The app cannot replace that version; it has to be installed from a computer.");
  else if (isUpdating(u)) {
    say(`Installing firmware ${u.version}.`, u.progress === 100 ? "The frame has all of it and restarts by itself." : "This takes a few minutes. The frame keeps showing its image and restarts by itself.");
    const bar = el("progress"); bar.max = 100; bar.value = u.progress; bar.setAttribute("aria-label", "Firmware on the frame");
    box.append(bar, el("span", "hint", u.progress + "%"));
  } else if (u.state === "waiting" || u.state === "installing") {
    const halfway = u.state === "installing";
    say(halfway ? "The update stopped halfway." : `Firmware ${u.version} is ready.`, u.charge_first ? "The frame waits until its battery is at 40% or more. Charge it." : `The frame ${halfway ? "starts again" : "fetches it"} at its next check-in. Tap its button to start now.`);
    act("Cancel", "DELETE", "The update is cancelled.");
  } else if (u.state === "failed") { say("The frame was not updated.", u.problem); start("Try again"); }
  else {
    say(`Firmware ${u.version} is available.`, u.charge_first ? "Charge the frame to at least 40% first." : `This frame has ${d.firmware.version}. Your screen settings and content stay.`);
    if (!u.charge_first) start("Update firmware");
  }
  return box;
}

/* A frame that restarts goes on by itself. It says so at its next check-in, with what it was doing. */
const RESTART_WHY = { panic: "something went wrong in the firmware", watchdog: "the firmware got stuck", stuck: "it stayed awake for too long", power: "the battery voltage dropped" };
const RESTART_DOING = { start: "starting", wifi: "connecting to Wi-Fi", app: "talking to the app", bluetooth: "checking in over Bluetooth", store: "saving an image", draw: "drawing", update: "updating", setup: "in setup", wait: "connected to a computer" };
const restartLine = r => [RESTART_WHY[r.why] || "for an unknown reason", RESTART_DOING[r.doing] ? "while " + RESTART_DOING[r.doing] : ""].filter(Boolean).join(", ");
function restartNote(d) {
  const week = (d.restarts || []).filter(r => Date.now() - Date.parse(r.at) < 7 * 864e5), times = week.reduce((n, r) => n + r.times, 0);
  if (times < 3) return null;
  const last = week.at(-1), box = el("div", "banner sdp-restarts");
  box.textContent = `This frame restarted by itself ${times} times in the past week. Last time ${restartLine(last)}. ${last.why === "power" ? "Charge it, and bring it closer to your Wi-Fi if it stays." : "It goes on by itself. If it keeps happening, report it on GitHub with the lines from Activity."}`;
  return box;
}

/* What is on the panel can differ from what the screen should show: a frame still has the image before it, or a screen of its own. */
const OWN_SCREENS = { setup: "Enter this code in the app", accepted: "Code accepted", ready: "Connected to Wi-Fi", battery: "Battery empty", computer: "Connected to a computer", charging: "Charging", charged: "Fully charged" };
function onPanel(d) {
  const p = d.on_panel;
  if (!isFrame(d)) return { saves: !!screenView(d).src, line: "" };
  if (!p) return { line: isWifi(d) ? "The app hears at the next check-in what is on the panel." : "The app knows what is on the panel once it has sent an image." };
  if (p.screen === "unknown") return { line: `The frame does not know what is on its panel (reported ${ago(p.at)}). Its last refresh may have been interrupted.` };
  const what = p.screen ? `the frame’s own screen “${OWN_SCREENS[p.screen]}”` : d.waiting_for_checkin || d.needs_send ? "another image" : "this image";
  const when = p.confirmed ? `reported ${ago(p.at)}` : `sent ${ago(p.at)}`;
  return { saves: true, line: `On the panel: ${what}, ${when}.${p.confirmed || !isWifi(d) ? "" : " The frame confirms it at its next check-in."}` };
}

/* ---------- Overview ---------- */
function overview(d, body) {
  const pl = playlistById(base(d)?.playlist_id), items = pl?.design_ids || [], idx = d.playback?.index ?? 0;
  const grid = el("div", "sdp-grid"), main = el("div", "sdp-main"), aside = el("aside", "sdp-aside");
  grid.append(main, aside); body.append(grid);

  if (d.removing) {
    const note = el("div", "banner"); note.textContent = "This screen gets a blank image at its next check-in and is then removed.";
    main.append(note);
  }
  if (d.needs_send && !d.removing) {
    const box = el("div", "banner sdp-send"), text = el("p", "", `The frame does not show this yet. ${d.firmware?.mode === "stock" ? "Hold its round button for about 3 seconds until the light is on, then send." : ""}`);
    text.setAttribute("role", "status");
    const send = el("button", "btn tint", "Send to frame"); send.type = "button"; send.onclick = () => sendToFrame(d, text, send);
    box.append(text, send); main.append(box);
  }
  if (d.available === false && !d.removing) main.append(el("p", "banner sdp-gone", goneText(d) + (d.waiting_for_checkin ? " It gets the newest image when it is back." : "")));
  else if (d.waiting_for_checkin && !d.removing) {
    const due = later(d.next_checkin) ? ", around " + dayTime(d.next_checkin) : "";
    main.append(el("p", "banner", isUpdating(d.update) ? "The frame gets this after its firmware update." : d.last_seen && d.next_checkin ? `The frame gets this at its next check-in${due}. Tap its button to wake it now.` : "Waiting for the frame to connect. It calls again within a minute or so; tap its button to wake it now."));
  }
  const update = updateNote(d); if (update) main.append(update);
  const restarts = restartNote(d); if (restarts) main.append(restarts);
  const show = el("section", "card sdp-show"); show.setAttribute("aria-label", "What it shows");
  show.innerHTML = `<div class="sdp-stage"><button type="button" class="hbtn view-toggle sdp-orig"></button><div class="sdp-frame"><div class="sdp-panel"></div></div><span class="hint sdp-cap"></span></div>
    <div class="sdp-now"><div class="sdp-facts3"></div><div class="sdp-next"></div></div>`;
  main.append(show);
  const orig = $(".sdp-orig", show);
  orig.innerHTML = icon("panel");
  orig.onclick = () => {
    state.showOriginals = !state.showOriginals;
    try { localStorage.setItem("eink-studio-originals", state.showOriginals ? "1" : ""); } catch (_) { /* private mode */ }
    renderAll();
  };
  renderOverviewImage(d);

  const facts = $(".sdp-facts3", show);
  const quiet = d.settings.quiet || {}, qs = quiet.from || pl?.quiet_start, qe = quiet.to || pl?.quiet_end;
  const fact = (label, value, sub) => { const f = el("div", "f3"); f.append(el("span", "l", label), el("strong", "", value), el("span", "s", sub || "")); facts.append(f); };
  fact("Showing", d.current_item?.name || "Nothing", d.override ? (d.assignment?.rule_id === "manual" ? "for now" : "by a rule") + (d.override.waits_until ? ", at the next check-in" : d.override.expires_at ? " until " + dayTime(d.override.expires_at) : d.override.until_press ? ", until someone presses the button" : "") : d.updated_at ? "since " + dayTime(d.updated_at) : "");
  const nextAt = pl && !d.paused && pl.enabled ? d.playback?.next_at : null;
  fact("Next change", nextAt ? dayTime(nextAt) : pl ? (d.paused || !pl.enabled ? "Paused" : "—") : "None", qs && qe ? `quiet ${qs}–${qe}` : "");
  if (pl) fact("Playlist", pl.name, `${items.length} ${items.length === 1 ? "item" : "items"} · ${intervalLabel(pl.interval_seconds)}`);
  else fact("Source", base(d)?.item_id ? "One item" : "Nothing", base(d)?.item_id ? "stays until you change it" : "");

  const next = $(".sdp-next", show);
  // Which item follows is known; after that only for a playlist that simply goes round.
  const plain = pl && pl.order !== "shuffled" && !Object.values(pl.item_settings || {}).some(own => own.when || own.skip_empty);
  const upcoming = items.length < 2 ? [] : plain ? [1, 2, 3].map(k => items[(idx + k) % items.length]).slice(0, Math.min(3, items.length - 1)) : d.playback?.next_id ? [d.playback.next_id] : [];
  if (upcoming.length) {
    next.append(el("span", "l", "Up next"));
    const row = el("div", "sdp-thumbs");
    for (const id of upcoming) {
      const it = designById(id), t = el("span", "sdp-thumb");
      t.title = it?.name || "Item"; t.innerHTML = `<img alt="${esc(it?.name || "Item")}" loading="lazy" src="${itemPreview(it || id, d)}">`;
      row.append(t);
    }
    if (plain && items.length - 1 > upcoming.length) row.append(el("span", "sdp-thumb more-n", "+" + (items.length - 1 - upcoming.length)));
    next.append(row);
  }
  const rules = state.rules.filter(r => r.enabled && r.target_device_ids?.includes(d.id));
  const ir = el("p", "sdp-rules");
  if (rules.length) { ir.append("Can be interrupted by: "); rules.forEach((r, i) => { if (i) ir.append(", "); ir.append(el("b", "", r.name)); }); }
  else ir.textContent = "No rules interrupt this screen.";
  next.append(ir);
  const acts = el("div", "sdp-row-actions");
  const change = el("button", "btn tint", "Change content"); change.type = "button"; change.onclick = () => picker([d]);
  acts.append(change);
  if (pl) { const p = el("button", "btn text", d.paused ? "Resume" : "Pause"); p.type = "button"; p.onclick = () => command(d, { action: d.paused ? "resume" : "pause" }).catch(e => toast(e.message)); acts.append(p); }
  const there = onPanel(d);
  if (there.saves) {
    const save = el("a", "btn text", "Save as PNG"), at = new Date(d.on_panel?.at || Date.now()), two = n => String(n).padStart(2, "0");
    save.href = `api/devices/${enc(d.id)}/panel-image`;
    save.download = `${d.name} ${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())} ${two(at.getHours())}.${two(at.getMinutes())}.png`;
    save.title = "Save what is on the panel as a picture"; acts.append(save);
  }
  if (there.line) next.append(el("p", "sdp-rules sdp-there", there.line));
  next.append(acts);

  // Details and check-in, beside it.
  const det = el("section", "card sdp-card"); det.innerHTML = '<h2>Details</h2><dl class="sdp-rows"></dl>';
  const dl = $("dl", det), row = (k, v) => { if (v) dl.append(el("dt", "", k), el("dd", "", v)); };
  const hs = HOUSINGS[d.case_color] || HOUSINGS.black, panel = panelOf(d);
  row("Model", modelOf(d)); row("Panel", `${panel.size} · ${panel.colour_label}`); row("Resolution", isPortrait(d) ? `${panel.height} × ${panel.width} · portrait` : `${panel.width} × ${panel.height}`);
  if (panel.case_colours) row("Case", hs.name);
  row("Connection", connectionOf(d));
  row("Firmware", isWifi(d) ? "E-Ink Studio " + (d.firmware.version || "") : d.firmware?.version || (d.ble_address ? "" : "Simulator"));
  row("Battery", d.battery_percent != null ? d.battery_percent + "%" + (d.battery_mv ? ` · ${(d.battery_mv / 1000).toFixed(2)} V` : "") + (d.charging ? " · charging" : "") : "Not reported");
  if (d.rssi != null) row("Signal", (d.rssi >= -60 ? "Excellent" : d.rssi >= -70 ? "Good" : d.rssi >= -80 ? "Fair" : "Weak") + ` · ${d.rssi} dBm` + (d.last_link === "bluetooth" ? " · Bluetooth" : ""));
  if (isWifi(d) && d.ahead && Date.parse(d.ahead.last) > Date.now()) row("Goes on by itself", `until ${new Date(d.ahead.last).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })} · ${plural(d.ahead.images, "image", "images")} on the frame`);
  if (isWifi(d) && d.awake_ms) row("Last visit", `${(d.awake_ms / 1000).toFixed(1)} s awake`);
  row("Area", d.area_id || "No area");
  if (isWifi(d) && d.wifi?.mac) {
    const back = el("button", "link-btn", "Put the original firmware back…"); back.type = "button"; back.onclick = () => openRestore(d); det.append(back);
  }
  aside.append(det);

  const m = d.settings.checkin_minutes, impact = impactOf(d, m, d.settings.connection);
  const ratio = (20 + 48) / (20 + (1440 / m) * (!isWifi(d) && d.settings.connection === "ble_wifi" ? 2.5 : 1));
  const ck = el("section", "card sdp-card");
  ck.innerHTML = `<h2>Check-in</h2><div class="sdp-big">${esc(minutesLabel(m))}</div>
    <div class="sdp-bar" role="img" aria-label="Battery life compared with the default"><i style="width:${Math.round(Math.min(1, ratio / 3) * 100)}%"></i></div>
    <p class="hint">${esc(impact.line)}</p>`;
  if (isWifi(d) && !d.removing && !isUpdating(d.update) && d.available !== false) ck.append(el("p", "hint sdp-asleep", [checkinLine({ ...d, pending: [] }), whyLater(d)].filter(Boolean).join(" ")));
  const edit = el("button", "link-btn", "Change in Display"); edit.type = "button"; edit.onclick = () => { state.screenTab = "display"; renderScreenPage(); writeRoute(true); };
  ck.append(edit);
  if (d.firmware?.mode !== "stock") aside.append(ck); // stock firmware never checks in by itself
}

/* A frame can sleep longer than its interval: through the night, or because nothing changes before then. */
function whyLater(d) {
  if (!later(d.next_checkin) || !d.last_seen) return "";
  const minutes = (Date.parse(d.next_checkin) - Date.parse(d.last_seen)) / 60000;
  if (minutes <= d.settings.checkin_minutes * 1.1 + 2) return "";
  return time(d.next_checkin) === d.settings.night?.to ? "That is when night mode ends." : "Nothing changes before then, so it sleeps longer than usual to save its battery.";
}

function renderOverviewImage(d) {
  const panel = $("#screen-detail .sdp-panel"); if (!panel) return;
  const view = screenView(d);
  panel.replaceChildren();
  if (view.src) { const img = el("img"); img.alt = "What " + d.name + " shows now"; img.src = view.src; panel.append(img); }
  else panel.append(el("span", "hint", "Nothing on this screen yet"));
  const frame = $("#screen-detail .sdp-frame"), hs = HOUSINGS[d.case_color] || HOUSINGS.black;
  frame.style.setProperty("--h", hs.h); frame.classList.toggle("light", d.case_color === "white");
  frame.classList.toggle("portrait", isPortrait(d)); panel.classList.toggle("portrait", isPortrait(d));
  const shown = d.current_item && designById(d.current_item.id), orig = state.showOriginals && shown?.has_original;
  const later = isFrame(d) && (d.on_panel?.screen || d.waiting_for_checkin || d.needs_send);
  $("#screen-detail .sdp-cap").textContent = orig ? "Original" : `${later ? "Next on the panel" : "As on the panel"} · ${d.photo16_shown ? "16 shades" : panelOf(d).colour_label}, dithered`;
  const b = $("#screen-detail .sdp-orig"), label = state.showOriginals ? "Show as on the screen" : "Show originals";
  b.setAttribute("aria-pressed", String(!!state.showOriginals)); b.title = label; b.setAttribute("aria-label", label);
}

/* ---------- Content ---------- */
function content(d, body) {
  const pl = playlistById(base(d)?.playlist_id), idx = d.playback?.index ?? 0;
  const sec = el("section", "card sdp-card sdp-content");
  const head = el("div", "sdp-sec-head"), title = el("div", "grow");
  title.append(el("h2", "", pl ? pl.name : "Content"), el("p", "hint", pl ? `Playlist · changes ${intervalLabel(pl.interval_seconds)}${d.paused || !pl.enabled ? " · paused" : ""}` : base(d)?.item_id ? "One item. It stays until you change it." : "Nothing assigned yet."));
  head.append(title);
  const change = el("button", "btn pri", "Change content"); change.type = "button"; change.onclick = () => picker([d]); head.append(change);
  sec.append(head); body.append(sec);
  const list = el("ol", "sdp-items"); sec.append(list);
  const ids = pl ? pl.design_ids : base(d)?.item_id ? [base(d).item_id] : [];
  ids.forEach((id, i) => {
    const it = designById(id), li = el("li", pl && i === idx ? "now" : "");
    li.innerHTML = `<img alt="" loading="lazy" src="${itemPreview(it || id, d)}"><span class="grow"><b>${esc(it?.name || "Missing item")}</b><span class="hint">${pl ? (i === idx ? "On the screen now" : "Item " + (i + 1)) + (pl.item_settings?.[id] ? " · " + esc(settingsLabel(pl.item_settings[id])) : "") : "On the screen now"}</span></span>`;
    if (pl && i !== idx) {
      const j = el("button", "btn text", "Show now"); j.type = "button"; j.disabled = !!d.override;
      j.onclick = () => command(d, { action: "jump", index: i }).then(() => toast("Jumped to " + (it?.name || "item") + ".")).catch(e => toast(e.message));
      li.append(j);
    }
    list.append(li);
  });
  if (!ids.length) sec.append(el("p", "hint sdp-empty", "Pick an item or a playlist, or make something new from the picker."));
}

/* ---------- Display and Button: small forms that save to the screen's settings ---------- */
function settingsForm(d, body, title, sub, fill, collect) {
  const form = el("form", "card sdp-card sdp-form"); form.dataset.dirty = "false";
  form.innerHTML = `<div class="sdp-sec-head"><div class="grow"><h2>${esc(title)}</h2><p class="hint">${esc(sub)}</p></div></div><div class="sdp-fields"></div>
    <div class="sdp-form-foot"><span class="hint sdp-msg grow"></span><button type="button" class="btn text" data-reset disabled>Undo changes</button><button class="btn pri" disabled>Save</button></div>`;
  body.append(form); fill($(".sdp-fields", form), form);
  const save = $(".btn.pri", form), reset = $("[data-reset]", form);
  form.oninput = form.onchange = () => { form.dataset.dirty = "true"; save.disabled = false; reset.disabled = false; };
  reset.onclick = () => { form.dataset.dirty = "false"; renderScreenPage(); };
  form.onsubmit = async e => {
    e.preventDefault(); save.disabled = true;
    try {
      const cfg = collect(structuredClone(d.settings), form.elements);
      await api("devices/" + enc(d.id) + "/settings", json("PUT", cfg));
      form.dataset.dirty = "false"; await refresh("devices"); toast("Saved. The screen picks it up at its next check-in.");
    } catch (err) { $(".sdp-msg", form).textContent = err.message; save.disabled = false; }
  };
}
const fld = (label, control, hint = "") => `<label class="fld"><span class="lbl">${esc(label)}</span>${control}</label>${hint ? `<small class="hint">${hint}</small>` : ""}`;
const sel = (name, pairs, value) => `<select class="in" name="${name}">${options(pairs, value)}</select>`;
/* Only for a frame that says it can. */
const photosPart = d => !isWifi(d) || !d.photo16 ? "" : `<h3>Photos</h3><label class="check"><input type="checkbox" class="sw" name="photo16" ${d.settings.photo16 ? "checked" : ""}> Photos in 16 shades (experimental)</label>
      <small class="hint">${d.photo16_stopped ? "Drawing in 16 shades went wrong three times, so this frame uses four colours again. To try once more, turn this off and save, wait for the next check-in, and turn it on again."
    : "Adds greys, browns and softer reds. A photo takes a few seconds longer to draw and has to come over Wi-Fi. Everything else, and a photo split over screens, stays in four colours."}</small>`;
/* The frame does this by itself, so its firmware has to know it. One that is on can always be turned off. */
const lockPart = d => !isWifi(d) ? "" : `<h3>Child lock</h3><label class="check"><input type="checkbox" class="sw" name="child_lock" ${d.settings.child_lock ? "checked" : ""} ${d.child_lock || d.settings.child_lock ? "" : "disabled"}> Lock this button for children</label>
      <small class="hint">${d.child_lock ? "Holding the button does nothing, so nobody starts setup by accident. A short press works once a minute. A thin yellow border on the screen shows that the lock is on."
    : "Needs newer firmware on this frame."}</small>
      ${d.child_lock ? '<small class="hint">To get in without the app, connect the frame to a computer with a USB cable. The lock also opens after a day without the app.</small>' : ""}`;
const timeIn = (name, value) => `<input class="in" type="time" name="${name}" value="${esc(value || "")}">`;

function display(d, body) {
  const s = d.settings;
  const panel = panelOf(d);
  settingsForm(d, body, "Display", `How and when this screen updates. Images are made for this panel: ${isPortrait(d) ? `${panel.height} × ${panel.width} upright` : `${panel.width} × ${panel.height}`}, ${panel.colour_label.replace(/^\d+/, n => ["", "one", "two", "three", "four", "five", "six"][n] || n)}.`, (box, form) => {
    box.innerHTML = `<div class="sdp-split"><div><span class="lbl-plain">Colours</span><div class="sdp-inks">${inksOf(d).map(([n, h]) => `<span><i style="background:${h}"></i>${n}</span>`).join("")}</div></div>
      <div><span class="lbl-plain">Orientation</span><div class="toggles sdp-orient">${ORIENTATIONS.map(([v, l]) => `<label class="tg"><input type="radio" name="orientation" value="${v}" ${(s.orientation || "landscape") === v ? "checked" : ""}>${l}</label>`).join("")}</div><label class="check"><input type="checkbox" class="sw" name="rotate_180" ${s.rotate_180 ? "checked" : ""}> Mounted upside down</label></div></div>
      ${photosPart(d)}
      <h3>Updates</h3><div class="form-grid">${fld("Check in every", sel("minutes", checkinChoices, String(s.checkin_minutes)))}
      ${fld("Connect over", sel("connection", connectionChoices(d).pairs, s.connection))}</div><small class="hint">${esc(connectionChoices(d).hint)}</small><small class="hint" data-impact></small>
      <h3>Quiet hours</h3><p class="hint">No changes reach the screen between these times. Leave empty to use the playlist's.</p><div class="form-grid">${fld("From", timeIn("quietFrom", s.quiet?.from))}${fld("To", timeIn("quietTo", s.quiet?.to))}</div>
      <h3>Night mode</h3><p class="hint">The screen sleeps and skips check-ins.</p><div class="form-grid">${fld("From", timeIn("nightFrom", s.night?.from))}${fld("To", timeIn("nightTo", s.night?.to))}</div>
      ${isWifi(d) ? "" : `<label class="check"><input type="checkbox" class="sw" name="wake_on_motion" ${s.wake_on_motion ? "checked" : ""}> Wake on motion</label>`}`;
    const est = () => { const c = form.elements; $("[data-impact]", box).textContent = impactOf(d, c.minutes.value, c.connection.value).line; };
    est(); box.addEventListener("change", est);
  }, (cfg, c) => {
    cfg.orientation = c.orientation.value; cfg.rotate_180 = c.rotate_180.checked; if (c.wake_on_motion) cfg.wake_on_motion = c.wake_on_motion.checked;
    if (c.photo16) cfg.photo16 = c.photo16.checked;
    cfg.checkin_minutes = Number(c.minutes.value); cfg.connection = c.connection.value;
    cfg.quiet = { from: c.quietFrom.value || null, to: c.quietTo.value || null };
    const nf = c.nightFrom.value || null, nt = c.nightTo.value || null; cfg.night = nf || nt ? { from: nf, to: nt } : null;
    return cfg;
  });
}

function buttonTab(d, body) {
  const s = structuredClone(d.settings);
  const pairs = Object.entries(actionLabels).filter(([a]) => haMode() || !["send_to_ha", "run_script"].includes(a));
  settingsForm(d, body, "Button", isWifi(d) ? "What a press on the round button does. For a long press, hold it until the light stays on, after about 5 seconds, and let go." + (d.double_press ? " For a double press, press twice. If that counts as a single press, wait for the light to flash before you press again." : " A double press needs newer firmware on this frame.") : isFrame(d) ? "What a press on the round button does." : "What a press does. This screen is simulated, so Try presses it here.", (box, form) => {
    box.innerHTML = Object.entries(gestureLabels).map(([g, label]) => `<div class="sdp-gesture"${isWifi(d) && !d.double_press && g === "double" ? " hidden" : ""}><div class="grow">${fld(label, sel(g, actionPairs(g, pairs), s.button[g].action))}<div data-target="${g}"></div></div><button type="button" class="btn outline" data-try="${g}">Try</button></div>`).join("") +
      '<button type="button" class="btn text sdp-defaults">Use defaults</button>' + (isWifi(d) || haMode() ? `<small class="hint">${isWifi(d) ? `Always there${d.child_lock ? ", except with the child lock on" : ""}: hold 10 seconds to set up the Wi-Fi again. Hold 20 seconds, on a frame installed over Bluetooth, to put its original firmware back.` : ""}${haMode() ? " Every press is also sent to Home Assistant." : ""}</small>` : "") + lockPart(d);
    const target = async g => {
      const action = form.elements[g].value, t = $(`[data-target="${g}"]`, box); t.replaceChildren();
      let values, key;
      if (action === "show_item") { values = state.designs.map(x => [x.id, x.name]); key = "item_id"; }
      if (action === "switch_playlist") { values = state.playlists.map(x => [x.id, x.name]); key = "playlist_id"; }
      if (action === "run_script") { values = (await loadEntities("script")).map(e => [e.entity_id, e.name]); key = "entity_id"; }
      if (key && form.elements[g].value === action) { t.innerHTML = fld("Which one", sel(g + "Target", values, s.button[g][key])); form.elements[g + "Target"].dataset.key = key; }
    };
    for (const g of Object.keys(gestureLabels)) {
      form.elements[g].addEventListener("change", () => target(g).catch(e => toast(e.message)));
      target(g).catch(e => toast(e.message));
      $(`[data-try="${g}"]`, box).onclick = () => {
        const t = form.elements[g + "Target"], choice = { action: form.elements[g].value };
        if (t) choice[t.dataset.key] = t.value;
        pressScreen(d.id, g, choice).catch(e => toast(e.message));
      };
    }
    // The defaults for new screens, from Settings. They count once you save.
    $(".sdp-defaults", box).onclick = async () => {
      try {
        const { button } = await api("settings/new-screens"); s.button = structuredClone(button);
        for (const g of Object.keys(gestureLabels)) { const c = form.elements[g]; setField(c, button[g].action); c.dispatchEvent(new Event("change", { bubbles: true })); }
      } catch (e) { toast(e.message); }
    };
  }, (cfg, c) => {
    for (const g of Object.keys(gestureLabels)) {
      const t = c[g + "Target"]; cfg.button[g] = { action: c[g].value };
      if (t) cfg.button[g][t.dataset.key] = t.value;
    }
    if (c.child_lock) cfg.child_lock = c.child_lock.checked;
    return cfg;
  });
}

/* ---------- Activity ---------- */
const SETTING_LABELS = {
  orientation: v => v === "portrait" ? "Turned to portrait" : "Turned to landscape",
  checkin_minutes: v => "Checks in " + minutesLabel(v).toLowerCase(),
  connection: v => "Connects over " + (CONNECTIONS[v] || v),
  led: v => v === "off" ? "Status light off" : "Status light on press",
  wake_on_motion: v => v ? "Wakes on motion" : "No longer wakes on motion",
  rotate_180: v => v ? "Mounted upside down" : "Mounted the right way up",
  photo16: v => v ? "Photos in 16 shades" : "Photos in four colours",
  child_lock: v => v ? "Child lock on" : "Child lock off",
  quiet: v => v?.from ? `Quiet hours ${v.from}–${v.to}` : "No quiet hours",
  night: v => v?.from ? `Night mode ${v.from}–${v.to}` : "Night mode off",
  button: () => "Button actions changed",
};
const dayLabel = date => {
  const start = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((start(new Date()) - start(date)) / 864e5);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : date.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
};
function describe(entry) {
  const via = entry.via || {};
  switch (entry.kind) {
    case "added": return { ic: "plus", title: "Added" };
    case "shown": {
      const why = via.playlist_id ? "Playlist " + (playlistById(via.playlist_id)?.name || "(removed)")
        : via.rule_id ? "Rule " + (state.rules.find(r => r.id === via.rule_id)?.name || "(removed)")
        : via.press ? `After a ${via.press} press`
        : via.turned ? `Drawn again for ${via.turned}`
        : via.rule_ended ? "Back after a rule ended" : "Chosen by hand";
      const part = entry.slice ? ` · part ${entry.slice.index + 1} of ${entry.slice.count}` : "";
      return { ic: "show", title: "Showed " + (entry.item?.name || "an item"), sub: why + part, item: entry.item };
    }
    case "cleared": return { ic: "x", title: "Cleared" };
    case "checkin": return entry.count > 1
      ? { ic: "refresh", title: `Checked in ${entry.count} times`, sub: `${time(entry.first_at)}–${time(entry.at)}` }
      : { ic: "refresh", title: "Checked in" };
    case "press": return { ic: "bolt", title: gestureLabels[entry.press] || "Button press", sub: pressLabels[entry.action] || entry.action };
    case "settings": {
      const lines = Object.entries(entry.changes || {}).map(([k, v]) => SETTING_LABELS[k] ? SETTING_LABELS[k](v) : null).filter(Boolean);
      return { ic: "gear", title: lines.length === 1 ? lines[0] : "Settings changed", sub: lines.length > 1 ? lines.join(" · ") : "" };
    }
    case "renamed": return { ic: "edit", title: "Renamed to " + (entry.name || "") };
    case "restarted": return { ic: "bolt", title: entry.times > 1 ? `Restarted by itself ${entry.times} times` : "Restarted by itself", sub: restartLine(entry) };
    default: return { ic: "check", title: entry.kind };
  }
}
function activityTab(d, body) {
  const card = el("section", "card sdp-activity"); card.setAttribute("aria-label", "Activity");
  card.innerHTML = `<div class="act-head"><h2>Activity</h2><p class="hint">What happened on this screen, newest first. The last 300 events are kept.</p></div><div class="act-list"><p class="hint">Loading…</p></div>`;
  body.append(card);
  const list = $(".act-list", card);
  const draw = entries => {
    list.replaceChildren();
    if (!entries.length) {
      list.append(el("p", "hint", "Nothing has happened on this screen yet."));
      const now = el("button", "btn tint", "Show something now"); now.type = "button"; now.onclick = () => picker([d], "temporary");
      list.append(now); return;
    }
    let day = null, group = null;
    for (const entry of entries) {
      const when = new Date(entry.at), label = dayLabel(when);
      if (label !== day) { day = label; list.append(el("h3", "act-day", label)); group = el("ol", "act-day-list"); list.append(group); }
      const info = describe(entry), row = el("li", "act-row");
      if (entry.by === "ai") info.sub = info.sub && info.sub !== "Chosen by hand" ? info.sub + " · by AI" : "By AI";
      const thumb = info.item && designById(info.item.id) ? `<img class="act-thumb" alt="" loading="lazy" src="${itemPreview(designById(info.item.id), d)}">` : "";
      row.innerHTML = `<time class="act-time" datetime="${esc(entry.at)}">${esc(time(entry.at))}</time><span class="act-ic">${icon(info.ic)}</span>
        <div class="act-text"><strong>${esc(info.title)}</strong>${info.sub ? `<small>${esc(info.sub)}</small>` : ""}</div>${thumb}`;
      group.append(row);
    }
  };
  // The page is drawn again on every refresh: show what we had straight away, then what is new.
  const known = activityCache.get(d.id);
  if (known) draw(JSON.parse(known));
  api("devices/" + enc(d.id) + "/activity").then(entries => {
    const text = JSON.stringify(entries);
    if (text === activityCache.get(d.id) && known) return;
    activityCache.set(d.id, text);
    if (list.isConnected) draw(entries);
  }).catch(e => { if (!known) list.replaceChildren(el("p", "hint", "Could not load the activity: " + e.message)); });
}
const activityCache = new Map();
