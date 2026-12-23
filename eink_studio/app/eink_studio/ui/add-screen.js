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
const details = id => id.kind === "wifi" ? `Tesserae client ${id.sw_version || ""} · on Wi-Fi` : [
  id.device_info?.model || (id.kind === "frame" ? id.hw_version && "hardware " + id.hw_version : id.hw_version),
  id.device_info?.firmware || id.sw_version ? "firmware " + (id.device_info?.firmware || id.sw_version) : "",
  id.battery_percent != null ? id.battery_percent + "% battery" : "",
  serialText(id.device_info?.serial || id.serial),
].filter(Boolean).join(" · ");
// Read frames one at a time in the background (read-only: device version and Device Information).
async function readNext(rows) {
  if (reading) return;
  const row = rows.find(r => r.kind !== "wifi" && !r.already_added && !identities.has(r.address));
  if (!row) return;
  reading = true;
  const promise = api("devices/discovered/" + enc(row.address) + "/identify", { method: "POST" });
  identities.set(row.address, { state: "reading", promise }); drawRows(rows);
  try { identities.set(row.address, { state: "done", id: await promise }); }
  catch (error) { identities.set(row.address, { state: "failed", error: error.message }); }
  reading = false;
  if ($("#screen-dialog").open && !$('[data-flow="pick"]').hidden) { drawRows(rows); readNext(rows); }
}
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
// A frame with the Tesserae client firmware calls in by itself, once it knows where this app is.
const wifiHelp = `<p class="flow-empty">Frame with the Tesserae client firmware? In its setup, choose Local REST and enter this server: <b>http://${esc(location.hostname)}:8766</b>, or the local address of this computer if you opened the app another way. Leave the pairing code empty.</p>`;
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
function drawRows(rows) {
  lastRows = rows;
  const results = $("#nearby-results");
  results.replaceChildren();
  if (!rows.length) { results.innerHTML = !haMode() ? '<p class="flow-empty">No frames have called in yet.</p>' + wifiHelp : '<p class="flow-empty">No frames found yet. Hold the round button for about 3 seconds until the light is on, and keep the frame within a few metres of a Bluetooth proxy.</p>' + wifiHelp + ''; return; }
  for (const row of rows) {
    if (row.kind === "wifi") { results.append(wifiRow(row)); continue; }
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
const signal = rssi => rssi >= -60 ? "Excellent signal" : rssi >= -70 ? "Good signal" : rssi >= -80 ? "Fair signal" : "Weak signal";
function stopScan() { scanGeneration++; clearTimeout(scanTimer); }
function show(step) {
  $$("[data-flow]").forEach(s => { s.hidden = s.dataset.flow !== step; });
  $("#screen-back").hidden = step !== "setup";
  $("#screen-next").hidden = step !== "setup";
  $("#screen-status").textContent = "";
  if (step !== "pick") stopScan();
}
async function scanNearby() {
  stopScan();
  const generation = scanGeneration, results = $("#nearby-results");
  $("#nearby-searching").hidden = false;
  try {
    const rows = await api("devices/discovered");
    if (generation !== scanGeneration) return;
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
    identities.set(row.address, { state: "done", id });
    chosen = { kind: "c6", row }; found(row, id);
  } catch (error) {
    if (token !== scanGeneration) return;
    $("#connect-title").textContent = "Could not connect";
    $("#connect-msg").innerHTML = `${esc(error.message)}<br><button type="button" class="btn text">Back to the list</button>`;
    $("#connect-msg button").onclick = pick;
    $(".flow-progress .spin").hidden = true;
  }
}
function uniqueName(name) {
  if (!state.devices.some(d => d.name === name)) return name;
  let n = 2; while (state.devices.some(d => d.name === `${name} ${n}`)) n++; return `${name} ${n}`;
}
function firmwarePanel(id) {
  const box = $("#setup-firmware"), sw = id.device_info?.firmware || id.sw_version || "";
  box.hidden = false;
  if (id.kind === "wifi") {
    box.innerHTML = `<strong>Tesserae client ${esc(sw)}</strong><small>This frame fetches its images over Wi-Fi by itself, so playlists and its button work without you. After Finish it connects within a minute or so.</small>`;
    return;
  }
  if (id.hw_version === "C6-SIM") {
    box.innerHTML = `<strong>Test board</strong><small>Simulator firmware ${esc(sw)}. Images go over Bluetooth like on a stock frame.</small>`;
    return;
  }
  box.innerHTML = `<strong>Stock firmware ${esc(sw)}</strong>
    <small>Works with images over Bluetooth. To receive a new one, the frame has to be in pairing mode: hold the round button for about 3 seconds. The photos already on it stay. E-Ink Studio firmware will add updates by itself, the button settings and playlists.</small>
    <div class="fw-row"><button type="button" class="btn outline" disabled>Install firmware…</button><span class="chip">Coming soon</span></div>
    <small>A full backup of the frame is made first, so it can always go back to how it came.</small>`;
}
function found(row, id) {
  const extra = [id.device_info?.manufacturer, id.device_info?.hardware && id.device_info.hardware !== id.hw_version ? "hardware " + id.device_info.hardware : ""].filter(Boolean).join(" · ");
  // Name: the area of the proxy that hears the frame best, else PicPak + the unit id from the serial.
  setup(uniqueName(row.proxy_area_name || id.suggested_name || nextName()), `<strong>${esc(row.name)}</strong><small>${esc(details(id))}</small>${extra ? `<small>${esc(extra)}</small>` : ""}`);
  firmwarePanel(id);
  if (row.proxy_area) setArea(row.proxy_area);
  if (id.case_color && HOUSINGS[id.case_color]) {
    const input = $(`#screen-colors input[value="${id.case_color}"]`); if (input) { input.checked = true; updateFirstPreview(); }
  }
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
function setup(name, found) {
  $(".flow-progress .spin").hidden = false;
  $("#screen-colors-field").hidden = !panelById(chosen?.panel).case_colours;
  const landscape = $("#screen-orientation input[value=landscape]"); if (landscape) landscape.checked = true;
  $("#setup-firmware").hidden = true; setField($("#screen-area"), ""); loadAreas();
  setField($("#screen-name"), name);
  $("#setup-found").innerHTML = `<span class="ok-ic"><svg class="i"><use href="#i-check"/></svg></span><div class="fr-text">${found}</div>`;
  show("setup"); updateFirstPreview(); $("#screen-name").focus(); $("#screen-name").select();
}
function nextName(prefix = "PicPak") { let n = 1; while (state.devices.some(d => d.name === prefix + " " + n)) n++; return prefix + " " + n; }
function pick() {
  chosen = null; $(".flow-progress .spin").hidden = false;
  show("pick");
  $("#nearby-group").hidden = false;
  $("#pick-lead").textContent = haMode()
    ? "Hold the round button of your PicPak for about 3 seconds until the light is on. It then appears here by itself."
    : "A frame on Wi-Fi appears here once it calls in. Bluetooth needs E-Ink Studio inside Home Assistant. A simulated screen works everywhere.";
  $("#nearby-results").innerHTML = ""; if (lastRows.length) drawRows(lastRows); scanNearby();
}
function updateFirstPreview() {
  const assignment = assignmentFor($("#first-content").value);
  const id = assignment?.item_id || playlistById(assignment?.playlist_id)?.design_ids[0];
  const preview = $("#first-preview"); preview.hidden = !id;
  const orientation = $("#screen-orientation input:checked")?.value || "landscape";
  if (id) preview.src = itemPreview(id, { panel: chosen?.panel || "picpak_42", settings: { orientation } });
  preview.classList.toggle("portrait", orientation === "portrait");
  preview.style.borderColor = panelById(chosen?.panel).case_colours ? HOUSINGS[$("#screen-colors input:checked").value].h : HOUSINGS.black.h;
}
$("#first-content").onchange = updateFirstPreview;
$("#screen-colors").addEventListener("change", updateFirstPreview);
$("#screen-orientation").addEventListener("change", updateFirstPreview);
$("#screen-back").onclick = pick;
$("#add-simulated").onclick = () => { chosen = { kind: "simulator", panel: "picpak_42" }; setup(nextName(), "<strong>Simulated PicPak 4.2″</strong><small>Lives in the browser. Use it to try content and the round button.</small>"); };
$("#add-simulated-large").onclick = () => { chosen = { kind: "simulator", panel: "spectra6_133" }; setup(nextName("XIAO"), "<strong>Simulated XIAO 13.3″</strong><small>Spectra 6, 1600 × 1200, six colours. Lives in the browser: your items are drawn again at this size.</small>"); };
$("#screen-dialog").addEventListener("close", stopScan);
function openScreenDialog() {
  identities = new Map(); lastRows = []; openIdentify = null;
  const choices = contentChoices(), examples = state.playlists.find(p => p.name === "Examples");
  $("#first-content").innerHTML = options(choices, examples ? "playlist:" + examples.id : choices[0][0]);
  const box = $("#screen-colors"); box.replaceChildren();
  Object.entries(HOUSINGS).forEach(([id, hs], i) => { const l = document.createElement("label"); l.className = "tg"; l.style.setProperty("--h", hs.h); l.innerHTML = `<input type="radio" name="case" value="${id}"${i === 0 ? " checked" : ""}><i></i>${hs.name}`; box.append(l); });
  pick(); $("#screen-dialog").showModal();
}
$$(".close-screen").forEach(el => el.addEventListener("click", () => $("#screen-dialog").close()));
$("#screen-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (!chosen || $("#screen-next").disabled) return;
  $("#screen-next").disabled = true;
  try {
    const linked = chosen.kind === "c6", first = assignmentFor($("#first-content").value);
    if (linked) $("#screen-status").textContent = "Adding the frame…";
    const device = await api("devices", json("POST", { kind: chosen.kind, discovery_token: chosen.row?.address, name: $("#screen-name").value.trim(), case_color: $("#screen-colors input:checked").value, panel: chosen.panel || "picpak_42", orientation: $("#screen-orientation input:checked")?.value || "landscape", area_id: haMode() ? $("#screen-area").value || null : null, assignment: first }));
    state.sel = new Set([device.id]); state.preview = null;
    await refresh("devices", "playlists"); $("#screen-dialog").close();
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

export { openScreenDialog };
