import { $, enc, setField, $$, HOUSINGS, state, esc, panelById, itemPreview } from "./state.js";
import { api, playlistById, json, toast } from "./api.js";
import { refresh } from "./navigation.js";
import { haMode } from "./library.js";
import { assignmentFor, contentChoices, options } from "./screen-settings.js";

/* Add screen, the way Home Assistant adds devices: a centred dialog that lists what it discovered,
   a progress step while it connects, then one setup step (name, case, first content) and Finish. */
let chosen = null, scanGeneration = 0, scanTimer;
// Identity read from each discovered frame, once per dialog: address -> {state: "reading"|"done"|"failed", id}
let identities = new Map(), reading = false;
// A serial of only zeros is a placeholder (the C6 test board sends SN000000000000): leave it out.
const serialText = sn => !sn || /^(SN)?0+$/i.test(sn.trim()) ? "" : /^SN/i.test(sn) ? sn : "SN " + sn;
const details = id => id.kind === "wifi" ? `Wi-Fi firmware ${id.sw_version || ""}` : [
  id.device_info?.model || (id.kind === "frame" ? id.hw_version && "hardware " + id.hw_version : id.hw_version),
  id.device_info?.firmware || id.sw_version ? "firmware " + (id.device_info?.firmware || id.sw_version) : "",
  id.battery_percent != null ? id.battery_percent + "% battery" : "",
  serialText(id.device_info?.serial || id.serial),
].filter(Boolean).join(" · ");
// picpak-red-FE:3A: the server makes it, from the colour it knows and the end of the address.
const names = new Map();
function learnNames(rows) { for (const row of rows || []) if (row?.address && row.name) names.set(row.address.replace("wifi:", ""), row.name); }
export const frameName = address => names.get(address) || `picpak-${address.slice(-5)}`;
function learnColour(row, id) { if (id.suggested_name) { row.name = id.suggested_name; learnNames([row]); } }
// Read frames one at a time in the background (read-only: device version and Device Information).
async function readNext(rows) {
  if (reading) return;
  const row = rows.find(r => !["wifi", "studio"].includes(r.kind) && !r.already_added && !identities.has(r.address) && !installing.has(r.address));
  if (!row) return;
  reading = true;
  const promise = api("devices/discovered/" + enc(row.address) + "/identify", { method: "POST" });
  identities.set(row.address, { state: "reading", promise }); drawRows(rows);
  try { const id = await promise; identities.set(row.address, { state: "done", id }); learnColour(row, id); }
  catch (error) { identities.set(row.address, { state: "failed", error: error.message }); }
  reading = false;
  if (!$("#screen-dialog").open) return;
  if (flowStep === "pick") { drawRows(rows); readNext(rows); }
  else if (several) { drawSeveral(); readNext(several.rows); }
}
// Frames being installed, or waiting for it: they are not read or offered meanwhile.
let installing = new Set();
function busyFrames(jobs) { installing = new Set(jobs.filter(bluetoothRunning).map(job => job.address)); }
let lastRows = [], openIdentify = null, identifyBusy = null;
const proxyName = row => row.proxy_name || row.proxy;
/* Identify (stock firmware too): the frame shows a big number, its colour name and the four panel colours.
   It replaces what the frame shows and takes about a minute, so it asks first. */
function identifyRow(r, row, number, reopen = false) {
  r.parentElement?.querySelector(`.fr-ident[data-for="${CSS.escape(row.address)}"]`)?.remove();
  if (!reopen && openIdentify === row.address) { openIdentify = null; return; }
  openIdentify = row.address;
  const colour = identities.get(row.address)?.id?.case_color || "";
  const box = document.createElement("div"); box.className = "fr-ident"; box.dataset.for = row.address;
  box.innerHTML = `<img alt="Identify image ${number}" src="api/identify-image?number=${number}&colour=${enc(colour)}">
    <div class="fr-text"><strong>Show ${number} on this frame?</strong><small>It replaces what the frame shows and takes about a minute (sending ~30 s, refresh ~20 s). After adding, your chosen content goes on it.</small>
    <div class="fr-ident-actions"><span class="hint fr-ident-msg" role="status"></span><button type="button" class="btn text">Cancel</button><button type="button" class="btn tint">Show ${number}</button></div></div>`;
  r.after(box);
  const [cancel, go] = box.querySelectorAll("button"), msg = box.querySelector(".fr-ident-msg");
  if (identifyBusy === row.address) { go.disabled = true; msg.textContent = "Sending… keep the frame close."; }
  cancel.onclick = () => { openIdentify = null; box.remove(); };
  go.onclick = async () => {
    go.disabled = true; identifyBusy = row.address; msg.textContent = "Sending… keep the frame close.";
    try {
      await api("devices/discovered/" + enc(row.address) + "/identify-image", json("POST", { number, colour: colour || null }));
      identifyBusy = null; openIdentify = null; toast(`The frame shows ${number} once its refresh is done.`);
      if (box.isConnected) box.remove();
    } catch (error) { identifyBusy = null; if (box.isConnected) { msg.textContent = error.message; go.disabled = false; } }
  };
}
// A frame with E-Ink Studio firmware: it shows a code, and gets its Wi-Fi from here over encrypted Bluetooth.
function studioRow(row) {
  const r = document.createElement("div"); r.className = "flow-row";
  r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${esc(row.name)}</strong><small>${row.already_added ? "Already added · ready for another network" : "Ready to connect to Wi-Fi"} · ${esc(signal(row.rssi))}</small></div>
    <button type="button" class="btn tint fr-add">${row.already_added ? "Change Wi-Fi" : "Set up"}</button>`;
  const go = r.querySelector("button"); go.setAttribute("aria-label", go.textContent + " " + row.name);
  go.onclick = () => askCode(row);
  return r;
}
let joining = null; // the frame being connected to Wi-Fi: {row, code}
const wifiFields = { code: "#wifi-code", ssid: "#wifi-ssid", password: "#wifi-password", server: "#wifi-server" };
const OTHER = "\u0000other"; // no network can be called this
function clearWifi() {
  joining = null;
  for (const id of ["code", "password", "other", "server"]) $("#wifi-" + id).value = "";
  $("#wifi-ssid").replaceChildren(); $("#wifi-reveal").checked = false; $("#wifi-password").type = "password";
  $("#wifi-advanced").open = false; wifiProblem("");
}
function wifiProblem(message, field) {
  $("#screen-status").textContent = message;
  for (const [name, id] of Object.entries(wifiFields)) name === field ? $(id).setAttribute("aria-invalid", "true") : $(id).removeAttribute("aria-invalid");
  if (field === "server") $("#wifi-advanced").open = true;
  if (field) $(wifiFields[field]).focus();
}
function askCode(row, installed = false) {
  clearWifi(); joining = { row };
  route = row.already_added ? null : route === "own" ? "own" : "wifi";
  $("#wifi-found").innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${esc(row.name)}</strong><small>${installed ? "The new firmware is on it. Now connect it to your Wi-Fi." : "Connect it to your Wi-Fi. This takes about a minute."}</small></div>`;
  $("#wifi-code-field").hidden = false; $("#wifi-network").hidden = true;
  show("wifi"); $("#wifi-code").focus();
}
function networkChanged() {
  const option = $("#wifi-ssid").selectedOptions[0], other = option?.value === OTHER, open = option?.dataset.open === "yes";
  $("#wifi-other-field").hidden = !other;
  $("#wifi-password-field").hidden = $("#wifi-reveal-field").hidden = open;
}
function askNetwork(answer) {
  $("#wifi-ssid").replaceChildren(...answer.networks.map(n => {
    const o = new Option(`${n.ssid} · ${signal(n.rssi).toLowerCase()}${n.secure ? "" : " · open"}`, n.ssid);
    o.dataset.open = n.secure ? "no" : "yes"; return o;
  }), new Option("Other network…", OTHER));
  $("#wifi-server").value = answer.server || "";
  $("#wifi-code-field").hidden = true; $("#wifi-network").hidden = false; $("#screen-next").textContent = "Connect";
  const line = $("#wifi-found small"); if (line) line.textContent = "Code accepted. The frame shows this too, in about half a minute. Now choose its Wi-Fi.";
  networkChanged(); wifiProblem(""); (answer.networks.length ? $("#wifi-password") : $("#wifi-other")).focus();
}
async function wifiNext() {
  const step = joining, asking = !step.code, body = { code: step.code || $("#wifi-code").value.replace(/\D/g, "") };
  if (body.code.length !== 6) { wifiProblem("Enter the six digits on the frame.", "code"); return; }
  if (!asking) {
    const other = $("#wifi-ssid").value === OTHER;
    body.ssid = other ? $("#wifi-other").value : $("#wifi-ssid").value;
    body.password = $("#wifi-password-field").hidden ? "" : $("#wifi-password").value;
    body.server = $("#wifi-server").value.trim().replace(/\/+$/, "");
    if (!body.ssid) { wifiProblem("Enter the name of the network."); $("#wifi-other").focus(); return; }
    if (body.password && body.password.length < 8) { wifiProblem("A Wi-Fi password has at least 8 characters.", "password"); return; }
  }
  $("#screen-next").disabled = true;
  wifiProblem(asking ? "Checking the code and looking for networks…" : "Connecting the frame… This can take a minute or two.");
  let answer;
  try { answer = await api("devices/discovered/" + enc(step.row.address) + "/wifi", json("POST", body)); }
  catch (error) { answer = { error: error.message }; }
  finally { $("#screen-next").disabled = false; }
  if (joining !== step) return; // closed or went back in the meantime
  if (answer.error) {
    if (answer.field === "code") { // the frame made a new one: back to the first question
      step.code = null; $("#wifi-code").value = "";
      $("#wifi-code-field").hidden = false; $("#wifi-network").hidden = true; $("#screen-next").textContent = "Continue";
    }
    wifiProblem(answer.error, answer.field); return;
  }
  if (asking) { step.code = body.code; askNetwork(answer); return; }
  clearWifi();
  if (step.row.already_added) { if (together) openSeveral(true); else $("#screen-dialog").close(); toast(step.row.name + " is on Wi-Fi. It shows its content again within a minute or so."); return; }
  waitForFrame(step.row);
}
// It restarts and then calls in over Wi-Fi, usually within ten seconds.
async function waitForFrame(row) {
  show("connect"); $(".flow-progress .spin").hidden = false;
  $("#connect-title").textContent = `${row.name} is on Wi-Fi`;
  $("#connect-msg").textContent = "Waiting for it to call in…";
  const token = scanGeneration;
  for (let left = 45; left; left--) {
    await new Promise(done => setTimeout(done, 2000));
    if (token !== scanGeneration) return;
    const rows = await api("devices/discovered").catch(() => []);
    if (token !== scanGeneration) return;
    const seen = rows.find(r => r.address === "wifi:" + row.address);
    if (seen) { chosen = { kind: "wifi", row: seen }; found({ ...seen, proxy_area: row.proxy_area, proxy_area_name: row.proxy_area_name }, seen.identity); return; }
  }
  $(".flow-progress .spin").hidden = true;
  $("#connect-title").textContent = "The frame has not called in yet";
  $("#connect-msg").innerHTML = 'Press its button once. It then appears in the list.<br><button type="button" class="btn text">Back to the list</button>';
  $("#connect-msg button").onclick = toList;
}
function wifiRow(row) {
  const r = document.createElement("div"); r.className = "flow-row";
  r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${esc(row.name)}</strong><small>${esc(details(row.identity))}${row.already_added ? " · asks to connect again" : ""}</small></div>
    <button type="button" class="btn tint fr-add">${row.already_added ? "Reconnect" : "Add"}</button>`;
  const go = r.querySelector("button"); go.setAttribute("aria-label", go.textContent + " " + row.name);
  go.onclick = async () => {
    if (!row.already_added) { chosen = { kind: "wifi", row }; found(row, row.identity); return; }
    go.disabled = true;
    try { await api("devices/" + enc(row.device_id) + "/reconnect", { method: "POST" }); toast("The frame connects again at its next call."); }
    catch (error) { toast(error.message); go.disabled = false; }
  };
  return r;
}
function drawRows(all) {
  learnNames(all);
  lastRows = all;
  const rows = all.filter(row => !installing.has(row.address));
  $("#several-open").hidden = rows.filter(row => !row.already_added).length < 2;
  const results = $("#nearby-results");
  results.replaceChildren();
  if (!rows.length && installing.size) return;
  if (!rows.length) { results.innerHTML = !haMode() ? '<p class="flow-empty">No frames have called in yet.</p>' : '<p class="flow-empty">No frames found yet. Hold the round button for about 3 seconds until the light is on, and keep the frame within a few metres of a Bluetooth proxy.</p>'; return; }
  for (const row of rows) {
    if (row.kind === "wifi") { results.append(wifiRow(row)); continue; }
    if (row.kind === "studio") { results.append(studioRow(row)); continue; }
    const known = identities.get(row.address), id = known?.id;
    const colour = id?.case_color && HOUSINGS[id.case_color];
    const sub = row.already_added ? `${signal(row.rssi)} · already added`
      : known?.state === "done" ? details(id)
      : known?.state === "reading" ? "Reading device info…"
      : known?.state === "failed" ? `${signal(row.rssi)} · could not read device info`
      : `${signal(row.rssi)} · via ${proxyName(row)}`;
    const r = document.createElement("div"); r.className = "flow-row";
    r.innerHTML = `<span class="fr-ic"${colour ? ` style="--h:${colour.h}"` : ""}>${colour ? '<i class="case-dot"></i>' : '<svg class="i"><use href="#i-show"/></svg>'}</span>
      <div class="fr-text"><strong>${esc(id?.device_info?.model && id.device_info.model !== row.name ? `${row.name} · ${id.device_info.model}` : row.name)}</strong><small>${esc(sub)}</small>
      ${known?.state === "done" ? `<small class="fr-meta">${esc(signal(row.rssi))} · via ${esc(proxyName(row))}${colour ? ` · ${esc(colour.name)} case` : ""}</small>` : ""}</div>
      ${row.already_added ? '<span class="chip">Added</span>' : `<button type="button" class="btn text fr-identify" aria-label="Identify ${esc(row.name)}">Identify</button><button type="button" class="btn tint fr-add" aria-label="Add ${esc(row.name)}">Add</button>`}`;
    r.querySelector(".fr-add")?.addEventListener("click", () => connect(row));
    r.querySelector(".fr-identify")?.addEventListener("click", () => identifyRow(r, row, rows.indexOf(row) + 1));
    results.append(r);
    if (openIdentify === row.address) identifyRow(r, row, rows.indexOf(row) + 1, true);
  }
}
export const signal = rssi => rssi >= -60 ? "Excellent signal" : rssi >= -70 ? "Good signal" : rssi >= -80 ? "Fair signal" : "Weak signal";
/* The way to a new screen, one question per step. Only a frame with its original firmware has something to choose. */
const ROUTES = {
  own: ["choice", "firmware", "wifi", "setup", "content"], original: ["choice", "setup", "content"],
  wifi: ["wifi", "setup", "content"], ready: ["setup", "content"],
};
const STEP_NAMES = { choice: "Firmware", firmware: "Install", wifi: "Wi-Fi", setup: "Name and place", content: "First content" };
let route = null, flowStep = "pick", offered = null; // offered: the frame that can still choose its firmware
function drawStep() {
  const steps = ROUTES[route] || (flowStep === "choice" ? ROUTES.original : []), at = steps.indexOf(flowStep), box = $("#flow-step");
  if (flowStep === "connect" && route) return; // between two steps
  box.hidden = at < 0;
  // How many steps there are depends on the first answer.
  box.textContent = at < 0 ? "" : `Step ${at + 1}${route ? " of " + steps.length : ""} · ${STEP_NAMES[flowStep]}`;
}
function back() {
  if (flowStep === "content") { show("setup"); return; }
  if (offered && (flowStep === "firmware" || (flowStep === "setup" && route === "original"))) { chosen = offered; show("choice"); return; }
  flowStep === "several" ? pick(false) : toList();
}
function toList() { together ? openSeveral() : pick(false); }
function stopScan() { scanGeneration++; clearTimeout(scanTimer); }
function show(step) {
  $$("[data-flow]").forEach(s => { s.hidden = s.dataset.flow !== step; });
  flowStep = step; drawStep();
  $("#screen-next").hidden = !["choice", "setup", "content", "wifi", "several"].includes(step); $("#screen-back").hidden = ["pick", "connect"].includes(step);
  if (step !== "firmware") stopFirmware();
  if (step !== "several") stopSeveral();
  $("#screen-next").disabled = false;
  $("#screen-next").textContent = step === "content" ? "Finish" : "Continue";
  $("#screen-form").noValidate = step !== "setup"; // the name is asked there
  $("#screen-status").textContent = "";
  if (step !== "pick") stopScan();
}
async function scanNearby() {
  stopScan();
  const generation = scanGeneration, results = $("#nearby-results");
  $("#nearby-searching").hidden = false;
  try {
    const [rows, sending] = await Promise.all([api("devices/discovered"), haMode() ? api("firmware/bluetooth").catch(() => null) : null]);
    if (generation !== scanGeneration) return;
    if (sending) busyFrames(jobsOf(sending));
    drawRows(rows); readNext(rows);
    scanTimer = setTimeout(scanNearby, 5000);
  } catch (error) {
    if (generation !== scanGeneration) return;
    $("#nearby-searching").hidden = true;
    results.innerHTML = `<p class="flow-empty">Could not search. Check that the E-Ink Studio integration is loaded in Home Assistant. ${esc(error.message)}</p>
      <button type="button" class="btn text">Try again</button>`;
    results.querySelector("button").onclick = scanNearby;
  }
}
async function connect(row) {
  const known = identities.get(row.address);
  if (known?.state === "done") { chosen = { kind: "c6", row }; found(row, known.id); return; }
  show("connect");
  $("#connect-title").textContent = `Connecting to ${row.name}…`;
  $("#connect-msg").textContent = "Reading the frame over Bluetooth. Keep it close to the proxy.";
  const token = scanGeneration;
  try {
    // Never open a second Bluetooth connection while the background read of this frame is running.
    const id = await (known?.state === "reading" ? known.promise : api("devices/discovered/" + enc(row.address) + "/identify", { method: "POST" }));
    if (token !== scanGeneration) return;
    identities.set(row.address, { state: "done", id }); learnColour(row, id);
    chosen = { kind: "c6", row }; found(row, id);
  } catch (error) {
    if (token !== scanGeneration) return;
    $("#connect-title").textContent = "Could not connect";
    $("#connect-msg").innerHTML = `${esc(error.message)}<br><button type="button" class="btn text">Back to the list</button>`;
    $("#connect-msg button").onclick = toList;
    $(".flow-progress .spin").hidden = true;
  }
}
function uniqueName(name) {
  if (!state.devices.some(d => d.name === name)) return name;
  let n = 2; while (state.devices.some(d => d.name === `${name} ${n}`)) n++; return `${name} ${n}`;
}
function found(row, id) {
  const extra = [id.device_info?.manufacturer, id.device_info?.hardware && id.device_info.hardware !== id.hw_version ? "hardware " + id.device_info.hardware : ""].filter(Boolean).join(" · ");
  const colour = HOUSINGS[id.case_color];
  // The C6 test board has nothing to install.
  const choose = id.kind !== "wifi" && id.hw_version !== "C6-SIM";
  if (choose) { offered = chosen; route = null; $$("input[name=firmware]").forEach(i => { i.checked = false; }); }
  else if (!["own", "wifi"].includes(route)) route = "ready";
  setup(uniqueName(id.suggested_name || nextName()), `<strong>${esc(row.name)}</strong><small>${esc(details(id))}</small>${extra ? `<small>${esc(extra)}</small>` : ""}${colour ? `<small class="found-colour"><i class="case-dot" style="--h:${colour.h}"></i>${esc(colour.name)} case</small>` : ""}`, choose ? "choice" : "setup");
  if (row.proxy_area) setArea(row.proxy_area);
  if (colour) {
    // The frame says it, so there is nothing to choose.
    $(`#screen-colors input[value="${id.case_color}"]`).checked = true; $("#screen-colors-field").hidden = true;
  } else {
    // Never guess: a wrong colour is easily missed.
    $$("#screen-colors input").forEach(i => { i.checked = false; }); $("#screen-colors-hint").hidden = false;
  }
  updateFirstPreview();
}
/* Firmware over USB: the server does the work, this only starts it and shows how far it is. */
const FW_STEPS = { check: "Checking the frame", backup: "Making a backup", compare: "Comparing the backup with the frame", install: "Installing the firmware", restore: "Putting the original firmware back", verify: "Checking the result" };
let working = null, workTimer; // {address, action}
function openFirmware(address, action) {
  working = { address, action }; chosen = null; route = action === "install" ? "own" : null;
  $("#fw-how-usb").hidden = false; $("#fw-how-ble").hidden = $("#fw-usb").hidden = true;
  $("#fw-keep").textContent = "This can take half an hour. Leave the frame connected. You can close this window; the work goes on.";
  show("firmware"); drawFirmware({ connected: [], job: null, backups: [] }, true); watchFirmware();
}
function stopFirmware() { working = null; clearTimeout(workTimer); }
async function watchFirmware() {
  clearTimeout(workTimer);
  const mine = working; if (!mine) return;
  try { const status = await api("firmware"); if (working !== mine) return; drawFirmware(status); }
  catch (error) { if (working !== mine) return; $("#fw-message").textContent = error.message; }
  workTimer = setTimeout(watchFirmware, 2000);
}
function drawFirmware(status, first = false) {
  learnNames([status.job, ...status.backups]);
  const { address, action } = working, install = action === "install", name = frameName(address);
  const job = status.job?.address === address && (status.job.state === "running" || working.started) ? status.job : null;
  if (job) working.started = true;
  if (install && job?.state === "done") { toWifi(address); return; }
  const backup = status.backups.find(b => b.address === address), usb = status.connected.includes(address);
  const running = job?.state === "running", done = job?.state === "done", failed = job?.state === "failed";
  const go = $("#fw-go"), message = $("#fw-message"), bar = $("#fw-progress");
  $("#fw-title").textContent = done ? `${name} has its original firmware` : install ? `Install firmware on ${name}` : `Original firmware on ${name}`;
  $("#fw-about").hidden = running || done;
  $("#fw-about-text").textContent = install
    ? (backup?.unfinished ? "The last attempt did not finish. The backup is safe, so this continues with the installation." : `E-Ink Studio firmware${status.version ? " " + status.version : ""} lets the frame fetch its images over Wi-Fi by itself, so playlists and its button work. The photos on the frame are removed; they stay in the backup.`)
    : backup ? `This writes the backup of ${dayOf(backup.made_at)} back, with the photos that were on the frame then. Its Wi-Fi settings are removed.` : "The app has no backup of this frame, so it cannot put the original firmware back.";
  bar.hidden = !running; $("#fw-spin").hidden = !running;
  if (running) { bar.value = job.percent; bar.setAttribute("aria-label", FW_STEPS[job.step]); }
  $("#fw-percent").textContent = running && job.percent ? job.percent + "%" : "";
  const text = first ? "Looking for the frame…"
    : running ? FW_STEPS[job.step] + "…"
    : done ? "Remove this screen and add it again to use it over Bluetooth."
    : failed ? job.message : usb ? "The frame is connected." : "Waiting for the frame on USB…";
  if (message.textContent !== text) message.textContent = text; // read out once per step
  $("#fw-keep").hidden = !running; $("#screen-back").hidden = running;
  go.hidden = running || done; go.disabled = first || !usb || (!install && !backup);
  go.textContent = failed ? "Try again" : install ? (backup?.unfinished ? "Continue installing" : "Back up and install") : "Put original firmware back";
  go.onclick = startFirmware;
}
const dayOf = value => value ? new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "this frame";
async function startFirmware() {
  const mine = working; $("#fw-go").disabled = true;
  try { await api(`firmware/${enc(mine.address)}/${mine.action}`, { method: "POST" }); mine.started = true; }
  catch (error) { toast(error.message); }
  watchFirmware();
}
/* Firmware over Bluetooth: Home Assistant sends it, next to the original program on the frame. */
const BLE_STATES = { waiting: "Waiting for its turn…", button: "Hold its round button for about 3 seconds, until the light is on.", connecting: "Connecting to the frame…", preparing: "Showing on the frame that it is being installed…", sending: "Sending the firmware…", checking: "The frame is checking the firmware…", starting: "The frame is starting. Its screen flashes for a while…" };
const MIN_BATTERY = 40; // the integration checks this again, on the frame itself (stock_install.py)
const batteryOf = address => identities.get(address)?.id?.battery_percent ?? null;
const batteryText = percent => percent === null ? `The frame needs at least ${MIN_BATTERY}% battery.`
  : percent < MIN_BATTERY ? `Charge this frame first. It has ${percent}% battery and needs at least ${MIN_BATTERY}%.`
  : `Battery ${percent}%, enough to install.`;
export const bluetoothRunning = job => !!job && job.state in BLE_STATES;
export function openBluetooth(address, job = null) {
  const mine = working = { address, action: "bluetooth", started: !!job }; chosen = null; route = "own";
  $("#fw-how-usb").hidden = true; $("#fw-how-ble").hidden = false;
  $("#fw-keep").textContent = "This can take 10 to 30 minutes. Keep the frame near the proxy. You can close this window; the work goes on.";
  $("#fw-about-text").textContent = "The original firmware and the photos stay on the frame. To go back, hold its button for 20 seconds until the light stays on, then let go.";
  $("#fw-usb").onclick = () => openFirmware(address, "install");
  show("firmware"); drawBluetooth(job);
  if (job) workTimer = setTimeout(() => watchBluetooth(mine), 2000);
}
async function watchBluetooth(mine) {
  if (working !== mine) return;
  try {
    const job = jobsOf(await api("firmware/bluetooth")).find(j => j.address === mine.address); if (working !== mine) return;
    // Nothing known any more: Home Assistant was restarted halfway.
    const now = job || { state: "failed", message: "The installation was stopped. Try again." };
    if (now.state === "done") { toWifi(mine.address); return; }
    drawBluetooth(now); if (!bluetoothRunning(now)) return;
  } catch (error) { if (working !== mine) return; $("#fw-message").textContent = error.message; }
  workTimer = setTimeout(() => watchBluetooth(mine), 2000);
}
function drawBluetooth(job) {
  const name = frameName(working.address), running = bluetoothRunning(job), failed = job?.state === "failed";
  const go = $("#fw-go"), bar = $("#fw-progress"), message = $("#fw-message");
  const battery = batteryOf(working.address), empty = !job && battery !== null && battery < MIN_BATTERY;
  $("#fw-title").textContent = `Install firmware on ${name}`;
  $("#fw-about").hidden = running; $("#fw-spin").hidden = $("#fw-keep").hidden = !running;
  bar.hidden = job?.state !== "sending"; bar.value = job?.percent || 0; bar.setAttribute("aria-label", "Sending the firmware");
  $("#fw-percent").textContent = bar.hidden ? "" : job.percent + "%";
  const text = running ? BLE_STATES[job.state] : failed ? job.message : batteryText(battery);
  if (message.textContent !== text) message.textContent = text;
  $("#screen-back").hidden = running; $("#fw-usb").hidden = running;
  go.hidden = running; go.disabled = false; go.textContent = failed ? "Try again" : empty ? "Check battery again" : "Install over Bluetooth";
  go.onclick = empty ? checkBattery : startBluetooth;
}
async function checkBattery() {
  const mine = working, go = $("#fw-go"), message = $("#fw-message");
  go.disabled = true; message.textContent = "Reading the battery…";
  try {
    const id = await api("devices/discovered/" + enc(mine.address) + "/identify", { method: "POST" });
    if (working !== mine) return;
    identities.set(mine.address, { state: "done", id }); drawBluetooth(null);
  } catch (error) { if (working === mine) { message.textContent = error.message; go.disabled = false; } }
}
async function startBluetooth() {
  const mine = working; $("#fw-go").disabled = true;
  try {
    const { job } = await api(`firmware/${enc(mine.address)}/bluetooth`, { method: "POST" });
    if (working !== mine) return;
    drawBluetooth(job); workTimer = setTimeout(() => watchBluetooth(mine), 2000);
  } catch (error) { if (working === mine) drawBluetooth({ state: "failed", message: error.message }); }
}
/* Several frames at once: one overview that every step returns to, until all of them are added.
   Frames with their original firmware can be ticked to install ours; Home Assistant sends two at a time. */
let together = false; // adding several, also while one of them is being set up
let several = null; // {picked, errors, started, rows, jobs, timer}
export const jobsOf = answer => { const jobs = answer?.jobs || (answer?.job ? [answer.job] : []); learnNames(jobs); return jobs; }; // before its restart Home Assistant knows one
export function openSeveral(added = false) {
  together = true; clearWifi();
  several = { added: added === true, picked: new Set(), errors: new Map(), started: new Set(), rows: lastRows, jobs: [], drawn: new Map() };
  chosen = offered = route = null; $("#several-list").replaceChildren(); $("#several-list").hidden = true;
  show("several"); $("#screen-next").hidden = true; watchSeveral(); // nothing to choose yet
}
function stopSeveral() { clearTimeout(several?.timer); several = null; }
async function watchSeveral() {
  const mine = several; if (!mine) return;
  clearTimeout(mine.timer);
  const [rows, answer] = await Promise.all([api("devices/discovered").catch(() => null), api("firmware/bluetooth").catch(() => null)]);
  if (several !== mine) return;
  if (rows) { mine.rows = lastRows = rows; learnNames(rows); }
  if (answer) { mine.jobs = jobsOf(answer); busyFrames(mine.jobs); }
  if (rows && mine.added && !severalFrames().length) { $("#screen-dialog").close(); return; } // that was the last one
  drawSeveral(); readNext(mine.rows);
  mine.timer = setTimeout(watchSeveral, 3000);
}
function severalFrames() {
  const frames = new Map();
  // A screen whose frame was just installed again only has to go back on Wi-Fi.
  const back = row => row.kind === "studio" && several.jobs.some(j => j.address === row.address && j.state === "done");
  for (const row of several.rows) if (!row.already_added || back(row)) frames.set(row.address, { address: row.address, name: row.name, row, ready: ["studio", "wifi"].includes(row.kind) ? row : null });
  for (const job of several.jobs) {
    const there = frames.get(job.address), ready = there?.ready;
    // A frame with our firmware asks for its code, whatever became of its installation.
    if (!bluetoothRunning(job) && ready) { ready.installed = job.state === "done"; continue; }
    if (job.state === "done" || (job.state === "failed" && !there && !several.started.has(job.address))) continue;
    frames.set(job.address, { ...frames.get(job.address), address: job.address, name: there?.name || frameName(job.address), job, ready: null });
  }
  return [...frames.values()].sort((a, b) => a.address.localeCompare(b.address)).map(frame => {
    const known = identities.get(frame.address), battery = batteryOf(frame.address), { job } = frame;
    const running = bluetoothRunning(job), problem = several.errors.get(frame.address) || (job?.state === "failed" ? job.message : "");
    // Reading and sending at the same time would be two connections to one frame.
    const reading = !known || known.state === "reading", low = battery !== null && battery < MIN_BATTERY;
    const text = running ? BLE_STATES[job.state] + (job.state === "sending" ? ` ${job.percent}%` : "")
      : frame.ready ? (frame.ready.kind === "wifi" ? "On your Wi-Fi, ready to add." : frame.ready.installed ? "Installed. Now connect it to your Wi-Fi." : "Ready to connect to Wi-Fi.") : problem || (reading ? "Reading the battery…" : low ? batteryText(battery) : battery === null ? "Battery unknown. The frame checks it first." : `Battery ${battery}%`);
    return { ...frame, running, text, bad: !running && !frame.ready && (!!problem || low), can: !running && !frame.ready && frame.row?.kind === "frame" && !reading && !low, add: !running && !!frame.row && (!!frame.ready || !reading) };
  });
}
function severalRow(frame) {
  const colour = HOUSINGS[identities.get(frame.address)?.id?.case_color], pick = !frame.running && !frame.ready && frame.row?.kind !== "simulator";
  const r = document.createElement("div"), label = frame.ready?.kind === "studio" ? "Set up" : "Add"; r.className = "flow-row";
  r.innerHTML = `${pick ? `<input type="checkbox" aria-label="Install firmware on ${esc(frame.name)}"${frame.can ? "" : " disabled"}>` : ""}<span class="fr-ic"${colour ? ` style="--h:${colour.h}"` : ""}>${colour ? '<i class="case-dot"></i>' : '<svg class="i"><use href="#i-show"/></svg>'}</span>
    <div class="fr-text"><strong>${esc(frame.name)}</strong><small${frame.bad ? ' class="bad"' : ""}>${esc(frame.text)}</small>${frame.job?.state === "sending" ? `<progress max="100" value="${frame.job.percent}" aria-label="Sending the firmware to ${esc(frame.name)}"></progress>` : ""}</div>
    ${frame.add ? `<button type="button" class="btn tint fr-add" aria-label="${label} ${esc(frame.name)}">${label}</button>` : ""}`;
  const box = r.querySelector("input");
  if (box) box.onchange = () => { several.picked[box.checked ? "add" : "delete"](frame.address); drawSeveral(); };
  if (frame.add) r.querySelector("button").onclick = () => start(frame.row);
  return r;
}
function drawSeveral() {
  const frames = severalFrames(), list = $("#several-list"), can = new Set(frames.filter(f => f.can).map(f => f.address)), go = $("#screen-next");
  for (const address of several.picked) if (!can.has(address)) several.picked.delete(address);
  const drawn = new Map();
  const rows = frames.map(frame => {
    // Only a row that says something new is made again, so the keyboard stays where it is.
    const old = several.drawn.get(frame.address), says = JSON.stringify([frame.name, frame.text, frame.can, frame.add, frame.ready?.kind, frame.bad, identities.get(frame.address)?.id?.case_color]);
    const element = old?.says === says ? old.element : severalRow(frame), box = element.querySelector("input");
    if (box) box.checked = several.picked.has(frame.address);
    drawn.set(frame.address, { says, element }); return element;
  });
  const same = rows.length === list.children.length && rows.every((r, i) => r === list.children[i]);
  if (!same) {
    const focused = [...several.drawn].find(([, d]) => d.element.contains(document.activeElement))?.[0];
    list.replaceChildren(...rows);
    if (focused) drawn.get(focused)?.element.querySelector("input:not(:disabled),button")?.focus();
  }
  several.drawn = drawn; list.hidden = !frames.length; $("#several-empty").hidden = !!frames.length;
  $("#several-keep").hidden = !frames.some(f => f.running);
  const count = several.picked.size;
  go.hidden = !frames.some(f => f.can) && !several.busy; go.disabled = !count || !!several.busy;
  go.textContent = count ? `Install on ${count} ${count === 1 ? "frame" : "frames"}` : "Install";
}
async function startSeveral() {
  const mine = several, addresses = [...mine.picked];
  mine.busy = true; clearTimeout(mine.timer); drawSeveral();
  for (const address of addresses) {
    mine.errors.delete(address); mine.started.add(address);
    try {
      const { job } = await api(`firmware/${enc(address)}/bluetooth`, { method: "POST" });
      mine.jobs = [...mine.jobs.filter(j => j.address !== address), job]; installing.add(address);
    } catch (error) { mine.errors.set(address, error.message); }
    if (several === mine) { mine.picked.delete(address); drawSeveral(); }
  }
  mine.busy = false;
  if (several === mine) watchSeveral(); // closed or not, every chosen frame was started
}
// With its new firmware the frame announces itself again, as one that wants to be connected to Wi-Fi.
async function toWifi(address) {
  offered = null; // the firmware is chosen now
  show("connect"); $(".flow-progress .spin").hidden = false;
  $("#connect-title").textContent = `${frameName(address)} has new firmware`;
  $("#connect-msg").textContent = "It is starting. When it is ready it shows a six-digit code.";
  const token = scanGeneration;
  for (let left = 20; left; left--) {
    const rows = await api("devices/discovered").catch(() => []);
    if (token !== scanGeneration) return;
    const row = rows.find(r => r.address === address && r.kind === "studio");
    if (row) { askCode(row, true); return; }
    await new Promise(done => setTimeout(done, 2000));
    if (token !== scanGeneration) return;
  }
  $(".flow-progress .spin").hidden = true;
  $("#connect-title").textContent = "The frame was not found yet";
  $("#connect-msg").innerHTML = 'Press its button once, so it shows its code. It then appears in the list.<br><button type="button" class="btn text">Back to the list</button>';
  $("#connect-msg button").onclick = toList;
}
// Back in this dialog: a frame that is being worked on, or one that was interrupted, comes first.
async function findUnfinished(jump) {
  const token = scanGeneration, status = await api("firmware").catch(() => null);
  const sending = haMode() ? await api("firmware/bluetooth").catch(() => null) : null;
  if (token !== scanGeneration || working) return;
  const jobs = jobsOf(sending), running = jobs.filter(bluetoothRunning);
  if (jump && running.length === 1 && jobs.length === 1) { openBluetooth(running[0].address, running[0]); return; }
  if (jump && running.length) { openSeveral(); return; }
  const box = $("#fw-unfinished"); box.replaceChildren();
  if (running.length) {
    const r = document.createElement("div"); r.className = "flow-row";
    r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>Installing firmware</strong><small>${running.length === 1 ? "On 1 frame" : `On ${running.length} frames`}</small></div><button type="button" class="btn tint fr-add">View</button>`;
    r.querySelector("button").onclick = () => openSeveral(); box.append(r);
  }
  if (!status) return;
  if (status.job?.state === "running") { openFirmware(status.job.address, status.job.action); return; }
  box.append(...status.backups.filter(b => b.unfinished).map(b => {
    const r = document.createElement("div"); r.className = "flow-row";
    r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${esc(b.name || frameName(b.address))}</strong><small>Its firmware is not complete yet. Connect it by USB.</small></div><button type="button" class="btn tint fr-add">Continue</button>`;
    r.querySelector("button").onclick = () => openFirmware(b.address, "install"); return r;
  }));
}
let areasLoaded = null;
function loadAreas() {
  if (!haMode()) return Promise.resolve();
  $("#screen-area-field").hidden = false;
  return areasLoaded ||= api("home-assistant/areas").then(list => {
    const select = $("#screen-area"), keep = select.value;
    select.innerHTML = options([["", "No area"], ...list.map(a => [a.id, a.name])], keep);
  }).catch(() => { areasLoaded = null; });
}
function setArea(id) { loadAreas().then(() => { if ([...$("#screen-area").options].some(o => o.value === id)) setField($("#screen-area"), id); }); }
function setup(name, found, step = "setup") {
  $(".flow-progress .spin").hidden = false;
  $("#screen-colors-hint").hidden = true; const first = $("#screen-colors input"); if (first) first.checked = true;
  $("#screen-colors-field").hidden = !panelById(chosen?.panel).case_colours;
  const landscape = $("#screen-orientation input[value=landscape]"); if (landscape) landscape.checked = true;
  setField($("#screen-area"), ""); loadAreas();
  setField($("#screen-name"), name);
  $("#setup-found").innerHTML = $("#choice-found").innerHTML = `<span class="ok-ic"><svg class="i"><use href="#i-check"/></svg></span><div class="fr-text">${found}</div>`;
  show(step); updateFirstPreview(); if (step === "setup") askName();
}
function askName() { $("#screen-name").focus(); $("#screen-name").select(); }
function nextName(prefix = "PicPak") { let n = 1; while (state.devices.some(d => d.name === prefix + " " + n)) n++; return prefix + " " + n; }
function pick(jump = true) { // jump: to an installation that is going on
  together = false;
  chosen = offered = route = null; clearWifi(); $(".flow-progress .spin").hidden = false;
  show("pick");
  $("#nearby-group").hidden = false;
  $("#pick-lead").textContent = haMode()
    ? "Hold the round button of your PicPak for about 3 seconds until the light is on. It then appears here by itself."
    : "A frame on Wi-Fi appears here once it calls in. Bluetooth needs E-Ink Studio inside Home Assistant. A simulated screen works everywhere.";
  $("#nearby-results").innerHTML = ""; if (lastRows.length) drawRows(lastRows); scanNearby(); $("#fw-unfinished").replaceChildren(); findUnfinished(jump === true);
}
function updateFirstPreview() {
  const assignment = assignmentFor($("#first-content").value);
  const id = assignment?.item_id || playlistById(assignment?.playlist_id)?.design_ids[0];
  const preview = $("#first-preview"); preview.hidden = !id;
  const orientation = $("#screen-orientation input:checked")?.value || "landscape";
  if (id) preview.src = itemPreview(id, { panel: chosen?.panel || "picpak_42", settings: { orientation } });
  preview.classList.toggle("portrait", orientation === "portrait");
  preview.style.borderColor = panelById(chosen?.panel).case_colours ? (HOUSINGS[$("#screen-colors input:checked")?.value]?.h || "") : HOUSINGS.black.h;
}
$("#first-content").onchange = updateFirstPreview;
$("#screen-colors").addEventListener("change", () => {
  // The name it starts with says the colour, unless you typed another.
  const name = $("#screen-name"), colour = $("#screen-colors input:checked")?.value;
  if (colour) name.value = name.value.replace(/^picpak-(?:(?:black|white|blue|red)-)?(?=[0-9A-F]{2}:[0-9A-F]{2}$)/, `picpak-${colour}-`);
  $("#screen-colors-hint").hidden = true; updateFirstPreview(); });
$("#screen-orientation").addEventListener("change", updateFirstPreview);
$("#screen-back").onclick = back;
$("#several-open").onclick = () => openSeveral();
$("#add-simulated").onclick = () => { route = "ready"; chosen = { kind: "simulator", panel: "picpak_42" }; setup(nextName(), "<strong>Simulated PicPak 4.2″</strong><small>Lives in the browser. Use it to try content and the round button.</small>"); };
$("#add-simulated-large").onclick = () => { route = "ready"; chosen = { kind: "simulator", panel: "spectra6_133" }; setup(nextName("XIAO"), "<strong>Simulated XIAO 13.3″</strong><small>Spectra 6, 1600 × 1200, six colours. Lives in the browser: your items are drawn again at this size.</small>"); };
$("#screen-dialog").addEventListener("close", () => { together = false; stopScan(); clearWifi(); stopFirmware(); stopSeveral(); });
$("#wifi-ssid").onchange = networkChanged;
$("#wifi-reveal").onchange = e => { $("#wifi-password").type = e.target.checked ? "text" : "password"; };
/* With a row from the list of frames nearby it starts with that frame; Back leads to the whole list. */
function openScreenDialog(row = null) {
  identities = new Map(); lastRows = []; openIdentify = null;
  const choices = contentChoices(), examples = state.playlists.find(p => p.name === "Examples");
  $("#first-content").innerHTML = options(choices, examples ? "playlist:" + examples.id : choices[0][0]);
  const box = $("#screen-colors"); box.replaceChildren();
  Object.entries(HOUSINGS).forEach(([id, hs], i) => { const l = document.createElement("label"); l.className = "tg"; l.style.setProperty("--h", hs.h); l.innerHTML = `<input type="radio" name="case" value="${id}"${i === 0 ? " checked" : ""}><i></i>${hs.name}`; box.append(l); });
  pick(); $("#screen-dialog").showModal();
  if (!row) return;
  learnNames([row]);
  if (row.several) openSeveral();
  else if (row.job) openBluetooth(row.address, row.job);
  else start(row);
}
// The first step for a frame that was found, by how far it is.
function start(row) {
  if (row.kind === "studio") askCode(row, row.installed);
  else if (row.kind === "wifi") { chosen = { kind: "wifi", row }; found(row, row.identity); }
  else connect(row);
}
function openRestore(device) { openScreenDialog(); openFirmware(device.wifi.mac, "restore"); }
$$(".close-screen").forEach(el => el.addEventListener("click", () => $("#screen-dialog").close()));
$("#screen-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (joining) { if (!$("#screen-next").disabled) wifiNext(); return; }
  if (several) { if (several.picked.size && !several.busy) startSeveral(); return; }
  if (!chosen || $("#screen-next").disabled) return;
  if (flowStep === "choice") {
    const firmware = $("input[name=firmware]:checked")?.value;
    if (!firmware) { $("#screen-status").textContent = "Choose one of the two."; $("input[name=firmware]").focus(); return; }
    route = firmware;
    if (firmware === "own") openBluetooth(chosen.row.address); else { show("setup"); askName(); }
    return;
  }
  if (!$("#screen-colors-field").hidden && !$("#screen-colors input:checked")) {
    $("#screen-status").textContent = "Choose the colour of the case."; $("#screen-colors input").focus(); return;
  }
  if (flowStep === "setup") {
    if (!$("#screen-name").value.trim()) { $("#screen-status").textContent = "Give the screen a name."; $("#screen-name").focus(); return; }
    $("#content-hint").hidden = route !== "original"; show("content"); updateFirstPreview(); $("#first-content").focus(); return;
  }
  if (flowStep !== "content") return;
  $("#screen-next").disabled = true;
  try {
    const linked = chosen.kind === "c6", first = assignmentFor($("#first-content").value);
    if (linked) $("#screen-status").textContent = "Adding the frame…";
    const device = await api("devices", json("POST", { kind: chosen.kind, discovery_token: chosen.row?.address, name: $("#screen-name").value.trim(), case_color: $("#screen-colors input:checked")?.value || "black", panel: chosen.panel || "picpak_42", orientation: $("#screen-orientation input:checked")?.value || "landscape", area_id: haMode() ? $("#screen-area").value || null : null, assignment: first }));
    state.sel = new Set([device.id]); state.preview = null;
    await refresh("devices", "playlists"); if (together) openSeveral(true); else $("#screen-dialog").close();
    $(`[data-screen-id="${CSS.escape(device.id)}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (linked && first) {
      toast("Screen added. Sending the first image…");
      try { await api("devices/" + enc(device.id) + "/send-frame", { method: "POST" }); toast("The frame shows its first image."); }
      catch (error) { toast("Screen added. Send the image again from its page. " + error.message); }
    } else if (linked && state.devices.find(d => d.id === device.id)?.start_image) {
      toast("Screen added. Sending it a code to scan…");
      try { await api("devices/" + enc(device.id) + "/send-frame", { method: "POST" }); toast("Scan the code on the frame to choose what it shows."); }
      catch (error) { toast("Screen added. Choose its content here. " + error.message); }
    } else toast(chosen.kind === "wifi" ? "Screen added. The frame connects within a minute or so." : "Screen added.");
  } catch (error) { $("#screen-status").textContent = error.message; }
  finally { $("#screen-next").disabled = false; }
});

export { openScreenDialog, openRestore };
