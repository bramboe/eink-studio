import { $, enc, setField, $$, HOUSINGS, state, esc } from "./state.js";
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
const details = id => [
  id.device_info?.model || id.hw_version,
  id.device_info?.firmware || id.sw_version ? "firmware " + (id.device_info?.firmware || id.sw_version) : "",
  id.battery_percent != null ? id.battery_percent + "% battery" : "",
  serialText(id.device_info?.serial || id.serial),
].filter(Boolean).join(" · ");
// Read frames one at a time in the background (read-only: device version and Device Information).
async function readNext(rows) {
  if (reading) return;
  const row = rows.find(r => !r.already_added && !identities.has(r.address));
  if (!row) return;
  reading = true;
  const promise = api("devices/discovered/" + enc(row.address) + "/identify", { method: "POST" });
  identities.set(row.address, { state: "reading", promise }); drawRows(rows);
  try { identities.set(row.address, { state: "done", id: await promise }); }
  catch (error) { identities.set(row.address, { state: "failed", error: error.message }); }
  reading = false;
  if ($("#screen-dialog").open && !$('[data-flow="pick"]').hidden) { drawRows(rows); readNext(rows); }
}
let lastRows = [];
function drawRows(rows) {
  lastRows = rows;
  const results = $("#nearby-results");
  results.replaceChildren();
  if (!rows.length) { results.innerHTML = '<p class="flow-empty">No frames found yet. Turn the frame on and keep it within a few metres of a Bluetooth proxy.</p>'; return; }
  for (const row of rows) {
    const known = identities.get(row.address), id = known?.id;
    const colour = id?.case_color && HOUSINGS[id.case_color];
    const sub = row.already_added ? `${signal(row.rssi)} · already added`
      : known?.state === "done" ? details(id)
      : known?.state === "reading" ? "Reading device info…"
      : known?.state === "failed" ? `${signal(row.rssi)} · could not read device info`
      : `${signal(row.rssi)} · via ${row.proxy}`;
    const r = document.createElement("div"); r.className = "flow-row";
    r.innerHTML = `<span class="fr-ic"${colour ? ` style="--h:${colour.h}"` : ""}>${colour ? '<i class="case-dot"></i>' : '<svg class="i"><use href="#i-show"/></svg>'}</span>
      <div class="fr-text"><strong>${esc(id?.device_info?.model && id.device_info.model !== row.name ? `${row.name} · ${id.device_info.model}` : row.name)}</strong><small>${esc(sub)}</small>
      ${known?.state === "done" ? `<small class="fr-meta">${esc(signal(row.rssi))} · via ${esc(row.proxy)}${colour ? ` · ${esc(colour.name)} case` : ""}</small>` : ""}</div>
      ${row.already_added ? '<span class="chip">Added</span>' : `<button type="button" class="btn tint" aria-label="Add ${esc(row.name)}">Add</button>`}`;
    r.querySelector("button")?.addEventListener("click", () => connect(row));
    results.append(r);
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
    results.innerHTML = `<p class="flow-empty">Could not search. Check that the PicPak integration is loaded in Home Assistant. ${esc(error.message)}</p>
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
function found(row, id) {
  const extra = [id.device_info?.manufacturer, id.device_info?.hardware && id.device_info.hardware !== id.hw_version ? "hardware " + id.device_info.hardware : ""].filter(Boolean).join(" · ");
  setup(nextName(), `<strong>${esc(row.name)}</strong><small>${esc(details(id))}</small>${extra ? `<small>${esc(extra)}</small>` : ""}`);
  if (id.case_color && HOUSINGS[id.case_color]) {
    const input = $(`#screen-colors input[value="${id.case_color}"]`); if (input) { input.checked = true; updateFirstPreview(); }
  }
}
function setup(name, found) {
  $(".flow-progress .spin").hidden = false;
  setField($("#screen-name"), name);
  $("#setup-found").innerHTML = `<span class="ok-ic"><svg class="i"><use href="#i-check"/></svg></span><div class="fr-text">${found}</div>`;
  show("setup"); updateFirstPreview(); $("#screen-name").focus(); $("#screen-name").select();
}
function nextName() { let n = 1; while (state.devices.some(d => d.name === "PicPak " + n)) n++; return "PicPak " + n; }
function pick() {
  chosen = null; $(".flow-progress .spin").hidden = false;
  show("pick");
  $("#nearby-group").hidden = !haMode();
  $("#pick-lead").textContent = haMode()
    ? "Turn on the frame and keep it near a Bluetooth proxy. Frames Home Assistant finds appear here by themselves."
    : "Adding a real frame needs PicPak Builder inside Home Assistant. A simulated screen works everywhere.";
  if (haMode()) { $("#nearby-results").innerHTML = ""; lastRows.length ? drawRows(lastRows) : null; scanNearby(); }
}
function updateFirstPreview() {
  const assignment = assignmentFor($("#first-content").value);
  const id = assignment?.item_id || playlistById(assignment?.playlist_id)?.design_ids[0];
  const preview = $("#first-preview"); preview.hidden = !id;
  if (id) preview.src = `api/designs/${enc(id)}/preview`;
  preview.style.borderColor = HOUSINGS[$("#screen-colors input:checked").value].h;
}
$("#first-content").onchange = updateFirstPreview;
$("#screen-colors").addEventListener("change", updateFirstPreview);
$("#screen-back").onclick = pick;
$("#add-simulated").onclick = () => { chosen = { kind: "simulator" }; setup(nextName(), "<strong>Simulated screen</strong><small>Lives in the browser. Use it to try content and the round button.</small>"); };
$("#screen-dialog").addEventListener("close", stopScan);
function openScreenDialog() {
  identities = new Map(); lastRows = [];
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
    const device = await api("devices", json("POST", { kind: chosen.kind, discovery_token: chosen.row?.address, name: $("#screen-name").value.trim(), case_color: $("#screen-colors input:checked").value, assignment: first }));
    state.sel = new Set([device.id]); state.preview = null;
    await refresh("devices", "playlists"); $("#screen-dialog").close();
    $(`[data-screen-id="${CSS.escape(device.id)}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (linked && first) {
      toast("Screen added. Sending the first image…");
      try { await api("devices/" + enc(device.id) + "/send-frame", { method: "POST" }); toast("The frame shows its first image."); }
      catch (error) { toast("Screen added. Send the image again from Screen settings. " + error.message); }
    } else toast("Screen added.");
  } catch (error) { $("#screen-status").textContent = error.message; }
  finally { $("#screen-next").disabled = false; }
});

export { openScreenDialog };
