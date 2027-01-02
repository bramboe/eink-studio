import { sameGroup, esc, state, enc, $, $$, setField, panelOf, CONNECTIONS, isWifi, isFrame } from "./state.js";
import { api, json, toast } from "./api.js";
import { dayTime, later } from "./times.js";
import { askToClose, mayDrop } from "./unsaved.js";
import { refresh, renderAll } from "./navigation.js";
import { stopDemo, showIdentify } from "./screens.js";
import { haMode } from "./library.js";
import { openScreenPage } from "./screen-page.js";

/* ---------- screens dialog, theme, settings ---------- */
const gestureLabels = {single: "Single press", double: "Double press", long: "Long press"};
const actionLabels = {next_item: "Next item", previous_item: "Previous item", show_item: "Show a specific item",
  switch_playlist: "Switch to playlist", toggle_pause: "Pause or resume playlist", show_status: "Show status",
  refresh_now: "Refresh the content now", send_to_ha: "Send to Home Assistant", run_script: "Run a script", none: "Do nothing"};
/* What a press did. You do not choose these: the app gives that press another meaning. */
const pressLabels = {...actionLabels, pair: "Chose this frame for a group", dismiss: "Took a message away",
  ask_to_add: "Asked whether to add a new frame", add_frame: "Added the new frame", not_added: "Did not add the new frame"};
/* What "Connect over" offers for this screen, and what to know about it. */
function connectionChoices(d) {
  const now = d.settings.connection, both = ["ble_wifi", "ble"].map(c => [c, CONNECTIONS[c]]);
  if (d.ble_address) return { pairs: [[now, "Bluetooth"]], hint: "The original firmware only knows Bluetooth." };
  if (!isWifi(d)) return { pairs: panelOf(d).connections.length > 1 ? both : panelOf(d).connections.map(c => [c, CONNECTIONS[c]]), hint: "This screen is simulated, so this only changes the estimate." };
  if (!haMode()) return { pairs: [[now, "Wi-Fi"]], hint: "Bluetooth needs E-Ink Studio inside Home Assistant." };
  if (!d.bluetooth) return { pairs: [[now, "Wi-Fi"]], hint: "Bluetooth as a backup needs newer firmware on this frame." };
  return { pairs: both, hint: "Bluetooth needs a Home Assistant Bluetooth proxy near the frame, and a new image takes longer. Firmware updates always go over Wi-Fi." };
}
/* Battery impact of the check-in interval and connection, relative to the default (every 30 minutes over
   Bluetooth). A simple model until a frame is measured: a fixed sleep cost per day plus a cost per check-in,
   higher for Wi-Fi (associating draws far more current than a Bluetooth exchange). */
// Our firmware: only the interval counts, because its two ways have not been compared on a frame yet.
const impactOf = (d, minutes, connection) => batteryImpact(minutes, isWifi(d) ? "own" : connection);
function batteryImpact(minutes, connection) {
  const cost = (m, c) => 20 + (1440 / m) * (c === "ble" ? 1 : 2.5);
  const wifiOnly = connection === "wifi", own = connection === "own", base = wifiOnly || own ? connection : "ble";
  const over = own ? "" : ` over ${wifiOnly ? "Wi-Fi" : "Bluetooth"}`;
  const ratio = cost(30, base) / cost(Number(minutes), connection);
  const rel = Math.abs(ratio - 1) < 0.08 ? "about the same battery life as the default"
    : ratio > 1 ? `about ${ratio.toFixed(1).replace(/\.0$/, "")}× the battery life of the default`
    : `about ${ratio >= 0.45 ? "half" : ratio >= 0.3 ? "a third" : ratio >= 0.22 ? "a quarter" : "a fifth"} of the battery life of the default`;
  const isDefault = Number(minutes) === 30 && connection === base;
  return {
    line: isDefault ? "Battery: this is the default, a balance between fresh content and battery life. Estimate, not yet measured on your frame."
      : `Battery: ${rel} (every 30 minutes${over}). Estimate, not yet measured on your frame.`,
    why: "Every check-in wakes the radio, so shorter intervals mean fresher content but more wake-ups; a new image costs far more than a check-in. Wi-Fi sends an image in about a second. Bluetooth goes through a proxy and takes longer, but works where Wi-Fi is weak. Which of the two is easier on the battery has not been measured yet.",
  };
}
// The double-press row says plainly what "Do nothing" means there: no wait before a single press.
const actionLabel = (gesture, action) => gesture === "double" && action === "none" ? "No double press (single press acts at once)" : actionLabels[action];
const actionPairs = (gesture, pairs) => pairs.map(([a]) => [a, actionLabel(gesture, a)]);
const options = (pairs, selected) => pairs.map(([key, label]) =>
  `<option value="${esc(key)}"${key === selected ? " selected" : ""}>${esc(label)}</option>`).join("");
const field = (label, control) => `<label class="fld"><span class="lbl">${esc(label)}</span>${control}</label>`;
const screenSelect = (name, pairs, selected) => `<select class="in" name="${name}">${options(pairs, selected)}</select>`;
const input = (name, value, type = "text") => `<input class="in" name="${name}" type="${type}" value="${esc(value)}">`;
const contentChoices = () => [...state.playlists.map(p => ["playlist:"+p.id, p.name]), ...state.designs.map(d => ["item:"+d.id, d.name]), ["", "Leave empty"]];
const contentKey = a => a?.type === "playlist" ? "playlist:"+a.playlist_id : a?.item_id ? "item:"+a.item_id : "";
function assignmentFor(value) {
  if (!value) return null;
  const [type, id] = value.split(":");
  return type === "item" ? {type, item_id:id} : {type, playlist_id:id};
}
async function pressScreen(id, press, choice) {
  const event = await api(`devices/${enc(id)}/press`, json("POST", {press,try_action:choice}));
  await refresh("devices", "playlists");
  const d = state.devices.find(x => x.id === id), done = `${gestureLabels[press]} · ${pressLabels[event.action]}`;
  // Pressed here, not on the frame: that one is asleep and only finds out when it checks in.
  toast(!isWifi(d) || event.action === "none" ? done : `${done}. The frame follows at its next check-in.`);
}
/* When this screen hears about a change. A frame sleeps in between, and only its own button wakes it. */
export function checkinLine(d) {
  const what = d.pending?.length ? "New settings wait for this screen. " : "";
  if (d.ble_address) return "With its original firmware this frame changes only when the app sends to it.";
  if (!isFrame(d)) return what || "Settings are up to date";
  if (d.available === false) return `${what}The app last heard from it ${d.last_seen ? dayTime(d.last_seen) : "a while ago"}.`;
  return `${what}The frame is asleep until its next check-in${later(d.next_checkin) ? `, around ${dayTime(d.next_checkin)}` : ""}. Tap its button to wake it now.`;
}
/* The list of screens, with those of a group as one: a group moves as a whole. */
function blocks() {
  const rows = [];
  for (const d of state.devices) if (sameGroup(d, rows.at(-1)?.[0])) rows.at(-1).push(d); else rows.push([d]);
  return rows;
}
const blockOf = id => blocks().findIndex(row => row.some(d => d.id === id));
async function moveScreen(id, target) {
  const rows = blocks(), from = blockOf(id);
  if (from === target) { if (rows[from].length > 1) toast("The order within a group is in its settings."); return; }
  rows.splice(target, 0, ...rows.splice(from, 1));
  state.devices = await api("devices/order", json("PUT", rows.flat().map(d => d.id)));
  renderAll();
}
/* The screen itself: its name, its place and looking after it. What it shows and how it updates is on its own page. */
function openManage(device) {
  const dialog = $("#manage-dialog"), form = $("#manage-form"), body = $(".sheet-body", dialog), endpoint = `devices/${enc(device.id)}`;
  const group = (title, html) => `<section class="manage-group"><h3>${title}</h3>${html}</section>`;
  const hint = text => `<small class="hint">${esc(text)}</small>`;
  const kind = isWifi(device) ? "PicPak on Wi-Fi · firmware " + (device.firmware.version || "unknown")
    : device.ble_address ? (device.firmware?.mode === "stock" ? "PicPak · firmware " : "C6 test board · ") + (device.firmware?.version || "unknown") : "Simulated " + panelOf(device).name;
  $("#manage-title").textContent = "Screen settings · " + device.name;
  $("#manage-message").textContent = "";
  const tabs = [["display", "Display", "Orientation, check-ins, quiet hours and night mode"], ...(panelOf(device).button ? [["button", "Button", "What a press does"]] : [])];
  const di = device.device_info || {}, serial = String(di.serial || device.serial || "").trim();
  const facts = [["Model", di.model], ["Manufacturer", di.manufacturer], ["Serial number", /^(SN)?0+$/i.test(serial) ? "" : serial], ["Hardware", di.hardware || device.hardware], ["Firmware", di.firmware || device.firmware?.version], ["Bluetooth address", device.ble_address]].filter(([, v]) => v);
  body.innerHTML = group("Name and area", field("Name", input("screenName", device.name)) + field("Area", haMode() ? screenSelect("area", [["", "No area"], ...(device.area_id ? [[device.area_id, device.area_id]] : [])], device.area_id) : input("area", device.area_id)) +
      hint(`${kind} · ${device.current_item?.name || "Nothing showing"} · ${device.last_seen ? "Last seen " + dayTime(device.last_seen) : "No check-in yet"}`)) +
    group("More settings", tabs.map(([id, name, sub]) => `<button type="button" class="manage-link" data-tab="${id}"><span class="grow"><b>${name}</b><small>${sub}</small></span><svg class="i"><use href="#i-chev"/></svg></button>`).join("")) +
    (device.ble_address ? group("Device info", `<dl class="device-info">${facts.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` + hint("Read from the frame when it was added.")) : "") +
    group("Maintenance", '<button type="button" class="btn" id="manage-identify">Identify</button>' + (isFrame(device) ? "" : '<button type="button" class="btn tint" id="manage-refresh">Check in now</button>') +
      '<button type="button" class="btn text" id="manage-remove">Remove screen…</button>' + hint(checkinLine(device)));
  if (device.ble_address) {
    const send = document.createElement("button");
    send.type = "button"; send.className = "btn tint"; send.textContent = "Send to frame";
    send.disabled = !device.current_item;
    send.onclick = async () => {
      send.disabled = true;
      $("#manage-message").textContent = "Transferring the frame over Bluetooth…";
      try {
        await api(endpoint+"/send-frame", {method:"POST"});
        $("#manage-message").textContent = "The frame has the image. The panel needs about 20 seconds to draw it.";
      } catch (error) { $("#manage-message").textContent = error.message; }
      finally { send.disabled = false; }
    };
    body.lastElementChild.prepend(send);
  }
  const controls = form.elements, report = err => { $("#manage-message").textContent = err.message; };
  controls.screenName.required = true; controls.screenName.maxLength = 60;
  if (haMode()) {
    const area = controls.area;
    area.disabled = true;
    api("home-assistant/areas").then(areas => {
      if (!area.isConnected) return;
      area.innerHTML = options([["","No area"], ...areas.map(a=>[a.id,a.name])],device.area_id || "");
      area.disabled = false;
    }).catch(() => { if(area.isConnected) report(new Error("Could not load Home Assistant areas.")); });
  }
  const canClose = () => mayDrop(form.dataset.dirty === "true");
  $$("[data-tab]", body).forEach(b => b.onclick = () => { if (canClose()) { dialog.close(); openScreenPage(device, b.dataset.tab); } });
  $("#manage-identify").onclick = async () => {
    const b = $("#manage-identify");
    if (device.ble_address && !confirm("Show the identify image on this frame? It replaces what the frame shows until its next change and takes about a minute.")) return;
    b.disabled = true; $("#manage-message").textContent = device.ble_address ? "Sending the identify image…" : "";
    try {
      const r = await api(endpoint + "/identify", { method: "POST" });
      if (r.queued) $("#manage-message").textContent = `The frame shows ${r.number} at its next check-in.`;
      else if (r.sent) $("#manage-message").textContent = `The frame shows ${r.number} once its refresh is done.`;
      else { dialog.close(); showIdentify(device.id, r.number, r.colour); }
    } catch (err) { report(err); } finally { b.disabled = false; }
  };
  $("#manage-refresh")?.addEventListener("click", async () => { try { await api(endpoint+"/refresh",{method:"POST"}); await refresh("devices"); $("#manage-message").textContent = "Checked in."; } catch(err){report(err);} });
  $("#manage-remove").onclick = () => {
    const remove = $("#remove-screen-dialog"); $("#remove-title").textContent = "Remove "+device.name+"?";
    setField($("#remove-choice"), "keep"); remove.showModal();
    $("#confirm-remove").onclick = async () => { try {
      await api(endpoint+"?clear="+($("#remove-choice").value==="clear"),{method:"DELETE"});
      state.sel.delete(device.id); if (!state.sel.size) state.preview=null;
      if (state.demo?.deviceId === device.id) stopDemo(false);
      remove.close(); dialog.close(); await refresh("devices","playlists","rules");
    } catch(err){remove.close();report(err);} };
  };
  form.onsubmit = async e => {
    e.preventDefault();
    try {
      await api(endpoint,json("PATCH",{name:controls.screenName.value,...(controls.area.disabled ? {} : {area_id:controls.area.value || null})}));
      await refresh("devices","playlists"); dialog.close(); toast("Screen saved.");
    } catch(err){report(err);}
  };
  form.dataset.dirty = "false";
  const save = form.querySelector('button[type="submit"], .sheet-foot .pri');
  save.textContent = "Save";
  form.oninput = form.onchange = () => { form.dataset.dirty = "true"; save.textContent = "Save changes"; };
  dialog.oncancel = e => { if (e.target === dialog && !canClose()) e.preventDefault(); };
  for (const btn of dialog.querySelectorAll("[data-dismiss]")) btn.onclick = () => askToClose(dialog);
  dialog.showModal();
}

export { blockOf, batteryImpact, impactOf, connectionChoices, actionPairs, actionLabels, pressLabels, gestureLabels,pressScreen,options, openManage, moveScreen, assignmentFor, contentChoices };
