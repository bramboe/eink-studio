import { esc, state, enc, $, $$, setField } from "./state.js";
import { api, json, toast } from "./api.js";
import { refresh, renderAll } from "./navigation.js";
import { stopDemo } from "./screens.js";
import { haMode } from "./library.js";
import { loadEntities } from "./editor.js";

/* ---------- screens dialog, theme, settings ---------- */
const gestureLabels = {single: "Single press", double: "Double press", long: "Long press"};
const actionLabels = {next_item: "Next item", previous_item: "Previous item", show_item: "Show a specific item",
  switch_playlist: "Switch to playlist", toggle_pause: "Pause or resume playlist", show_status: "Show status",
  refresh_now: "Refresh from Builder now", send_to_ha: "Send to Home Assistant", run_script: "Run a script", none: "Do nothing"};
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
function wireRoundButton(button, device) {
  let singleTimer, holdTimer, second=false, held=false;
  const run = gesture => pressScreen(device.id, gesture).catch(err=>toast(err.message));
  const start = () => {
    second = Boolean(singleTimer); clearTimeout(singleTimer); singleTimer=null; held=false;
    holdTimer=setTimeout(()=>{ held=true; run("long"); }, 1000);
  };
  const release = () => {
    clearTimeout(holdTimer);
    if (held) return;
    if (second) { run("double"); return; }
    if (device.settings.button.double.action==="none") { run("single"); return; }
    singleTimer=setTimeout(()=>{ singleTimer=null; run("single"); },400);
  };
  button.onpointerdown=e=>{ if(e.button!==0) return; button.setPointerCapture(e.pointerId); start(); };
  button.onpointerup=e=>{ if(e.button===0) release(); };
  button.onpointercancel=()=>{clearTimeout(holdTimer);clearTimeout(singleTimer);singleTimer=null;};
  button.onkeydown=e=>{if([" ","Enter"].includes(e.key)){e.preventDefault();if(!e.repeat) start();}};
  button.onkeyup=e=>{if([" ","Enter"].includes(e.key)){e.preventDefault();release();}};
  button.onclick=e=>{if(e.detail===0 && !held && !singleTimer && e.isTrusted===false) run("single");};
}
async function moveScreen(id, target) {
  const ids = state.devices.map(d => d.id);
  ids.splice(ids.indexOf(id), 1);
  ids.splice(target, 0, id);
  state.devices = await api("devices/order", json("PUT", ids));
  renderAll();
}
function openManage(device, defaultsOnly = false) {
  const dialog = $("#manage-dialog"), form = $("#manage-form"), body = $(".sheet-body", dialog);
  const cfg = structuredClone(device.settings), endpoint = `devices/${enc(device.id)}`;
  const group = (title, html) => `<section class="manage-group"><h3>${title}</h3>${html}</section>`;
  const hint = text => `<small class="hint">${esc(text)}</small>`;
  const windowFields = (key, title) => `<fieldset><legend>${title}</legend><div class="form-grid">${field("From",input(key+"From",cfg[key]?.from,"time"))}${field("To",input(key+"To",cfg[key]?.to,"time"))}</div></fieldset>`;
  $("#manage-title").textContent = defaultsOnly ? "New screens" : device.name;
  $("#manage-message").textContent = "";
  const pairs = Object.entries(actionLabels).filter(([a]) => haMode() || !["send_to_ha","run_script"].includes(a));
  const gestures = Object.entries(gestureLabels).map(([g,label]) =>
    `<div>${field(label,screenSelect(g,pairs,cfg.button[g].action))}<div data-target="${g}"></div><button type="button" class="btn text" data-try="${g}">Try</button></div>`).join("");
  body.innerHTML = group("Overview", field("Name",input("screenName",device.name)) + (defaultsOnly ? "" : field("Area",haMode() ? screenSelect("area", [["","No area"], ...(device.area_id ? [[device.area_id,device.area_id]] : [])],device.area_id) : input("area",device.area_id))) +
    hint(`${device.ble_address ? "C6 test board · "+device.firmware.version+" · Local preview" : "Simulated"} · ${device.current_item?.name || "Nothing showing"} · ${device.last_seen ? "Last seen "+new Date(device.last_seen).toLocaleString() : "No check-in yet"}`)) +
    group("Content",field("Showing",screenSelect("content",contentChoices(),contentKey(device.assignment))) + windowFields("quiet","Quiet hours")) +
    group("Button", gestures + hint("Hold 10 seconds · Setup mode (always)") + (haMode() ? hint("Every press is also sent to Home Assistant.") : "")) +
    group("Behaviour", field("Check in every",screenSelect("minutes",[5,15,30,60,180].map(n=>[String(n),n+" minutes"]),String(cfg.checkin_minutes))) +
      '<small class="hint" id="wake-estimate"></small>' + windowFields("night","Night mode") +
      field("Status light",screenSelect("led",[["on_press","On press"],["off","Off"]],cfg.led)) +
      ["wake_on_motion","rotate_180"].map((k,i)=>`<label class="check"><input type="checkbox" class="sw" name="${k}" ${cfg[k]?"checked":""}> ${["Wake on motion","Mounted upside down"][i]}</label>`).join("")) +
    group("Connection",field("Connect over",screenSelect("connection",[["ble","Bluetooth"],["ble_wifi","Bluetooth and Wi-Fi"]],cfg.connection)) +
      hint("Bluetooth uses less power. Wi-Fi can transfer images faster. Radio settings are simulated.")) +
    group("Maintenance",'<button type="button" class="btn tint" id="manage-refresh">Check in now</button><button type="button" class="btn text" id="manage-remove">Remove screen…</button>' +
      hint(device.pending?.length ? "Waiting for screen · next check-in "+new Date(device.next_checkin).toLocaleTimeString() : "Settings are up to date"));
  if (device.ble_address) {
    const send = document.createElement("button");
    send.type = "button"; send.className = "btn tint"; send.textContent = "Send current preview to C6";
    send.disabled = !device.current_item;
    send.onclick = async () => {
      send.disabled = true;
      $("#manage-message").textContent = "Transferring the frame over Bluetooth…";
      try {
        await api(endpoint+"/send-frame", {method:"POST"});
        $("#manage-message").textContent = "The C6 confirmed the display slot.";
      } catch (error) { $("#manage-message").textContent = error.message; }
      finally { send.disabled = false; }
    };
    body.lastElementChild.prepend(send);
  }
  if (defaultsOnly) {
    const sections = $$(".manage-group",body);
    for (const i of [0,1,5]) sections[i].hidden=true;
    for (const el of $$("[data-try]",body)) el.hidden=true;
    for (const el of $$("fieldset, .check",sections[3])) el.hidden=true;
    $('[name="led"]',sections[3]).closest("label").hidden=true;
  } else {
    const reset=document.createElement("button"); reset.type="button"; reset.className="btn text"; reset.textContent="Use defaults";
    $$(".manage-group",body)[2].append(reset);
    reset.onclick=async()=>{try {
      const defaults=await api("settings/new-screens"); cfg.button=defaults.button;
      for(const g of Object.keys(gestureLabels)){setField(controls[g], cfg.button[g].action); controls[g].dispatchEvent(new Event("change"));}
    } catch(err){report(err);} };
  }
  const controls = form.elements;
  controls.screenName.required = !defaultsOnly; controls.screenName.maxLength = 60;
  const report = err => { $("#manage-message").textContent = err.message; };
  if (!defaultsOnly && haMode()) {
    const area = controls.area;
    area.disabled = true;
    api("home-assistant/areas").then(areas => {
      if (!area.isConnected) return;
      area.innerHTML = options([["","No area"], ...areas.map(a=>[a.id,a.name])],device.area_id || "");
      area.disabled = false;
    }).catch(() => { if(area.isConnected) report(new Error("Could not load Home Assistant areas.")); });
  }
  const wakeEstimate = () => { $("#wake-estimate").textContent = `${1440/Number(controls.minutes.value)} scheduled wake-ups per day before night mode. Battery life has not been measured on this screen.`; };
  wakeEstimate(); controls.minutes.onchange = wakeEstimate;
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
      cfg.led = controls.led.value;
      for (const k of ["wake_on_motion","rotate_180"]) cfg[k]=controls[k].checked;
      for (const k of ["quiet","night"]) {
        const from=controls[k+"From"].value || null, to=controls[k+"To"].value || null;
        cfg[k]=k==="night" && !from && !to ? null : {from,to};
      }
      if(defaultsOnly){
        await api("settings/new-screens",json("PUT",{button:cfg.button,checkin_minutes:cfg.checkin_minutes,connection:cfg.connection}));
        dialog.close();toast("Defaults saved for new screens.");return;
      }
      const updated=await api(endpoint+"/settings",json("PUT",cfg)); cfg.version=updated.settings.version;
      await api(endpoint,json("PATCH",{name:controls.screenName.value,...(controls.area?.disabled ? {} : {area_id:controls.area?.value || null})}));
      if (controls.content.value!==contentKey(device.assignment)) await api("devices/assign",json("POST",{device_ids:[device.id],assignment:assignmentFor(controls.content.value)}));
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

export { options, openManage, moveScreen, wireRoundButton, assignmentFor, contentChoices };
