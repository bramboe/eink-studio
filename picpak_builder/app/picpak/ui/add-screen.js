import { $, enc, setField, $$, HOUSINGS, state, esc } from "./state.js";
import { api, playlistById, json, toast } from "./api.js";
import { refresh } from "./navigation.js";
import { haMode } from "./library.js";
import { assignmentFor, contentChoices, options } from "./screen-settings.js";

/* Add screen, the way Home Assistant adds devices: a centred dialog that lists what it discovered,
   a progress step while it connects, then one setup step (name, case, first content) and Finish. */
let chosen = null, scanGeneration = 0, scanTimer;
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
    results.replaceChildren();
    if (!rows.length) results.innerHTML = '<p class="flow-empty">No frames found yet. Turn the frame on and keep it within a few metres of a Bluetooth proxy.</p>';
    for (const row of rows) {
      const r = document.createElement("div"); r.className = "flow-row";
      r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span>
        <div class="fr-text"><strong>${esc(row.name)}</strong><small>${esc(signal(row.rssi))} · via ${esc(row.proxy)}</small></div>
        ${row.already_added ? '<span class="chip">Added</span>' : `<button type="button" class="btn tint" aria-label="Add ${esc(row.name)}">Add</button>`}`;
      r.querySelector("button")?.addEventListener("click", () => connect(row));
      results.append(r);
    }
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
  show("connect");
  $("#connect-title").textContent = `Connecting to ${row.name}…`;
  $("#connect-msg").textContent = "Reading the frame over Bluetooth. Keep it close to the proxy.";
  const token = scanGeneration;
  try {
    const id = await api("devices/discovered/" + enc(row.address) + "/identify", { method: "POST" });
    if (token !== scanGeneration) return;
    chosen = { kind: "c6", row };
    setup(nextName(), `<strong>${esc(row.name)}</strong><small>${esc(id.hw_version)} · firmware ${esc(id.sw_version)}${id.battery != null ? ` · battery ${esc(String(id.battery))}%` : ""}</small>`);
  } catch (error) {
    if (token !== scanGeneration) return;
    $("#connect-title").textContent = "Could not connect";
    $("#connect-msg").innerHTML = `${esc(error.message)}<br><button type="button" class="btn text">Back to the list</button>`;
    $("#connect-msg button").onclick = pick;
    $(".flow-progress .spin").hidden = true;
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
  if (haMode()) { $("#nearby-results").innerHTML = ""; scanNearby(); }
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
