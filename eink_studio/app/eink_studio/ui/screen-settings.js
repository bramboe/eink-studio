import { esc, state, enc, $, $$, setField, panelOf, ORIENTATIONS, CONNECTIONS, isWifi } from "./state.js";
import { api, json, toast } from "./api.js";
import { refresh, renderAll } from "./navigation.js";
import { stopDemo, showIdentify } from "./screens.js";
import { haMode } from "./library.js";
import { loadEntities } from "./editor.js";

/* ---------- screens dialog, theme, settings ---------- */
const gestureLabels = {single: "Single press", double: "Double press", long: "Long press"};
const actionLabels = {next_item: "Next item", previous_item: "Previous item", show_item: "Show a specific item",
  switch_playlist: "Switch to playlist", toggle_pause: "Pause or resume playlist", show_status: "Show status",
  refresh_now: "Refresh from Builder now", send_to_ha: "Send to Home Assistant", run_script: "Run a script", none: "Do nothing"};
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
  toast(`${gestureLabels[press]} · ${actionLabels[event.action]}`);
}
async function moveScreen(id, target) {
  const ids = state.devices.map(d => d.id);
  ids.splice(ids.indexOf(id), 1);
  ids.splice(target, 0, id);
  state.devices = await api("devices/order", json("PUT", ids));
  renderAll();
}
function openManage(device) {
  const dialog = $("#manage-dialog"), form = $("#manage-form"), body = $(".sheet-body", dialog);
  const cfg = structuredClone(device.settings), endpoint = `devices/${enc(device.id)}`;
  const panel = panelOf(device);
  const group = (title, html) => `<section class="manage-group"${title === "Button" && !panel.button ? " hidden" : ""}><h3>${title}</h3>${html}</section>`;
  const hint = text => `<small class="hint">${esc(text)}</small>`;
  const windowFields = (key, title) => `<fieldset><legend>${title}</legend><div class="form-grid">${field("From",input(key+"From",cfg[key]?.from,"time"))}${field("To",input(key+"To",cfg[key]?.to,"time"))}</div></fieldset>`;
  $("#manage-title").textContent = "Screen settings · "+device.name;
  $("#manage-message").textContent = "";
  const pairs = Object.entries(actionLabels).filter(([a]) => haMode() || !["send_to_ha","run_script"].includes(a));
  const gestures = Object.entries(gestureLabels).map(([g,label]) =>
    `<div>${field(label,screenSelect(g,actionPairs(g,pairs),cfg.button[g].action))}<div data-target="${g}"></div><button type="button" class="btn text" data-try="${g}">Try</button></div>`).join("");
  body.innerHTML = group("Name and area", field("Name",input("screenName",device.name)) + (field("Area",haMode() ? screenSelect("area", [["","No area"], ...(device.area_id ? [[device.area_id,device.area_id]] : [])],device.area_id) : input("area",device.area_id))) +
    hint(`${isWifi(device) ? "PicPak on Wi-Fi · firmware " + (device.firmware.version || "unknown") : device.ble_address ? (device.firmware?.mode === "stock" ? "PicPak · firmware " : "C6 test board · ")+(device.firmware?.version || "unknown") : "Simulated " + panel.name} · ${device.current_item?.name || "Nothing showing"} · ${device.last_seen ? "Last seen "+new Date(device.last_seen).toLocaleString() : "No check-in yet"}`)) +
    group("Button", gestures + hint(isWifi(device) ? "Hold about a second for single, about 5 seconds for long. Double is not available. Hold 20 seconds · Wi-Fi setup (always)" : "Hold 10 seconds · Setup mode (always)") + (haMode() ? hint("Every press is also sent to Home Assistant.") : "")) +
    group("Behaviour", field("Check in every",screenSelect("minutes",[5,15,30,60,180].map(n=>[String(n),n>=60?(n===60?"1 hour":n/60+" hours"):n+" minutes"]),String(cfg.checkin_minutes))) +
      '<small class="hint" id="wake-estimate"></small>' + windowFields("night","Night mode") +
      field("Status light",screenSelect("led",[["on_press","On press"],["off","Off"]],cfg.led)) +
      field("Orientation",screenSelect("orientation",ORIENTATIONS,cfg.orientation || "landscape")) +
      ["wake_on_motion","rotate_180"].map((k,i)=>k==="wake_on_motion"&&isWifi(device)?"":`<label class="check"><input type="checkbox" class="sw" name="${k}" ${cfg[k]?"checked":""}> ${["Wake on motion","Mounted upside down"][i]}</label>`).join("")) +
    group("Connection",field("Connect over",screenSelect("connection",connectionChoices(device).pairs,cfg.connection)) +
      '<small class="hint" id="connection-impact"></small>' + hint(connectionChoices(device).hint)) +
    (device.ble_address ? group("Device info", (() => {
      const di = device.device_info || {};
      const rows = [["Model", di.model], ["Manufacturer", di.manufacturer], ["Serial number", /^(SN)?0+$/i.test(String(di.serial || device.serial || "").trim()) ? "" : di.serial || device.serial], ["Hardware", di.hardware || device.hardware], ["Firmware", di.firmware || device.firmware?.version], ["Bluetooth address", device.ble_address]].filter(([, v]) => v);
      return `<dl class="device-info">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` + hint("Read from the frame when it was added.");
    })()) : "") +
    group("Maintenance",'<button type="button" class="btn" id="manage-identify">Identify</button><button type="button" class="btn tint" id="manage-refresh">Check in now</button><button type="button" class="btn text" id="manage-remove">Remove screen…</button>' +
      hint(device.pending?.length ? "Waiting for screen · next check-in "+new Date(device.next_checkin).toLocaleTimeString() : "Settings are up to date"));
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
  {
    const reset=document.createElement("button"); reset.type="button"; reset.className="btn text"; reset.textContent="Use defaults";
    $$(".manage-group",body)[1].append(reset);
    reset.onclick=async()=>{try {
      const defaults=await api("settings/new-screens"); cfg.button=defaults.button;
      for(const g of Object.keys(gestureLabels)){setField(controls[g], cfg.button[g].action); controls[g].dispatchEvent(new Event("change",{bubbles:true}));}
    } catch(err){report(err);} };
  }
  const controls = form.elements;
  controls.screenName.required = true; controls.screenName.maxLength = 60;
  const report = err => { $("#manage-message").textContent = err.message; };
  if (haMode()) {
    const area = controls.area;
    area.disabled = true;
    api("home-assistant/areas").then(areas => {
      if (!area.isConnected) return;
      area.innerHTML = options([["","No area"], ...areas.map(a=>[a.id,a.name])],device.area_id || "");
      area.disabled = false;
    }).catch(() => { if(area.isConnected) report(new Error("Could not load Home Assistant areas.")); });
  }
  const wakeEstimate = () => {
    const impact = impactOf(device, controls.minutes.value, controls.connection.value);
    $("#wake-estimate").textContent = `${impact.line} ${1440/Number(controls.minutes.value)} check-ins a day before night mode.`;
    $("#connection-impact").textContent = impact.why;
  };
  wakeEstimate(); controls.minutes.onchange = wakeEstimate; controls.connection.onchange = wakeEstimate;
  async function renderTarget(g) {
    const action = controls[g].value, saved = cfg.button[g], box = $(`[data-target="${g}"]`,body);
    box.replaceChildren();
    let values, key;
    if (action === "show_item") { values = state.designs.map(d=>[d.id,d.name]); key = "item_id"; }
    if (action === "switch_playlist") { values = state.playlists.map(p=>[p.id,p.name]); key = "playlist_id"; }
    if (action === "run_script") { values = (await loadEntities("script")).map(e=>[e.entity_id,e.name]); key = "entity_id"; }
    if (key && controls[g].value === action) {
      box.innerHTML = field("Target",screenSelect(g+"Target",values,saved[key]));
      controls[g+"Target"].dataset.key = key; controls[g+"Target"].required = true;
    }
  }
  for (const g of Object.keys(gestureLabels)) {
    controls[g].onchange = () => renderTarget(g).catch(report);
    renderTarget(g).catch(report);
    $(`[data-try="${g}"]`,body).onclick = () => {
      const t=controls[g+"Target"], choice={action:controls[g].value};
      if(t) choice[t.dataset.key]=t.value;
      pressScreen(device.id,g,choice).catch(report);
    };
  }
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
  $("#manage-refresh").onclick = async () => { try { await api(endpoint+"/refresh",{method:"POST"}); await refresh("devices"); dialog.close(); openManage(state.devices.find(d=>d.id===device.id)); } catch(err){report(err);} };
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
      for (const g of Object.keys(gestureLabels)) {
        const target = controls[g+"Target"];
        cfg.button[g] = {action:controls[g].value};
        if (target) cfg.button[g][target.dataset.key] = target.value;
      }
      cfg.checkin_minutes = Number(controls.minutes.value); cfg.connection = controls.connection.value;
      cfg.led = controls.led.value; cfg.orientation = controls.orientation.value;
      for (const k of ["wake_on_motion","rotate_180"]) if (controls[k]) cfg[k]=controls[k].checked;
      for (const k of ["night"]) {
        const from=controls[k+"From"].value || null, to=controls[k+"To"].value || null;
        cfg[k]=k==="night" && !from && !to ? null : {from,to};
      }
      const updated=await api(endpoint+"/settings",json("PUT",cfg)); cfg.version=updated.settings.version;
      await api(endpoint,json("PATCH",{name:controls.screenName.value,...(controls.area?.disabled ? {} : {area_id:controls.area?.value || null})}));
      await refresh("devices","playlists"); dialog.close(); toast("Screen saved.");
    } catch(err){report(err);}
  };
  form.dataset.dirty="false";
  const save=form.querySelector('button[type="submit"], .sheet-foot .pri');
  save.textContent="Save";
  form.oninput=form.onchange=()=>{form.dataset.dirty="true";save.textContent="Save changes";};
  const canClose=()=>form.dataset.dirty!=="true" || confirm("Discard unsaved changes?");
  dialog.oncancel=e=>{if(!canClose())e.preventDefault();};
  for(const btn of dialog.querySelectorAll('[data-dismiss]'))btn.onclick=()=>{if(canClose())dialog.close();};
  dialog.onclick=e=>{if(e.target===dialog && canClose())dialog.close();};
  dialog.showModal();
}

export { batteryImpact, impactOf, connectionChoices, actionPairs, actionLabels,gestureLabels,pressScreen,options, openManage, moveScreen, assignmentFor, contentChoices };
