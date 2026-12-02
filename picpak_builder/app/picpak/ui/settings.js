import { $, $$, touchFirst, pointer, plural, state } from "./state.js";
import { api, toast } from "./api.js";
import { refresh, loadAll } from "./navigation.js";
import { renderScreens } from "./screens.js";
import {renderPanel} from "./on-screen.js";
import {loadEntities} from "./editor.js";
import {json} from "./api.js";
import { haMode } from "./library.js";
import { actionLabels,gestureLabels,options } from "./screen-settings.js";

const theme=$("#theme-choice"), system=matchMedia("(prefers-color-scheme: dark)");
theme.value=localStorage.getItem("picpak-theme")||"system";
function applyTheme(){document.documentElement.dataset.theme=theme.value==="system"?(system.matches?"dark":"light"):theme.value;}
applyTheme();system.addEventListener("change",applyTheme);
theme.onchange=()=>{localStorage.setItem("picpak-theme",theme.value);applyTheme();};
async function defaultsForm(){
  const form=$("#default-form"), box=$("#default-fields"),save=form.querySelector("button[type=submit]");
  save.disabled=true;box.replaceChildren();
  const cfg=await api("settings/new-screens");
  function select(parent,label,choices,value){
    const l=document.createElement("label");l.className="fld";l.textContent=label;
    const c=document.createElement("select");c.className="in";c.innerHTML=options(choices,value);l.append(c);parent.append(l);return c;
  }
  const read={};
  for(const [key,label] of Object.entries(gestureLabels)){
    const c=select(box,label,Object.entries(actionLabels).filter(([a])=>haMode()||!["run_script","send_to_ha"].includes(a)),cfg.button[key].action);
    const slot=document.createElement("div");box.append(slot);let target,prop;
    async function update(){
      slot.replaceChildren();target=null;const a=c.value;
      prop={show_item:"item_id",switch_playlist:"playlist_id",run_script:"entity_id"}[a];
      if(!prop)return;
      const rows=a==="show_item"?state.designs:a==="switch_playlist"?state.playlists:await loadEntities("script");
      if(a===c.value)target=select(slot,"Target",rows.map(r=>[r.id||r.entity_id,r.name]),cfg.button[key][prop]);
    }
    c.onchange=()=>update().catch(e=>toast(e.message));await update();
    read[key]=()=>({action:c.value,...(prop?{[prop]:target?.value}:{} )});
  }
  const minutes=select(box,"Check in every",[5,15,30,60,180].map(n=>[String(n),n+" minutes"]),String(cfg.checkin_minutes));
  const connection=select(box,"Connection",[["ble","Bluetooth"],["ble_wifi","Bluetooth and Wi-Fi"]],cfg.connection);
  save.disabled=false;
  form.onsubmit=async e=>{e.preventDefault();try{await api("settings/new-screens",json("PUT",{button:Object.fromEntries(Object.entries(read).map(([k,fn])=>[k,fn()])),checkin_minutes:Number(minutes.value),connection:connection.value}));toast("Defaults saved.");}catch(err){toast(err.message);}};
}
$("#settings-dialog").addEventListener("close",()=>$("#source-settings").replaceChildren());
async function sources(){
  const box=$("#source-settings");box.replaceChildren();
  for(const [id,title] of [["ics","ICS calendar"],["immich","Immich"]]){
    const f=document.createElement("form");f.className="group";box.append(f);
    f.innerHTML='<strong></strong><span role="status"></span><label>Server or feed URL <input type="url" required class="in"></label>'+(id==="immich"?'<label>API key <input type="password" required autocomplete="off" class="in"></label>':'')+'<div class="panel-actions"><button class="btn">Connect</button><button type="button" class="btn disconnect">Disconnect</button></div>';
    $("strong",f).textContent=title;
    const report=(msg)=>$("[role=status]",f).textContent=msg;
    async function status(){const s=await api("sources/"+id+"/status");report(s.connected?"Connected":"Disconnected");$(".disconnect",f).disabled=!s.connected;}
    $(".disconnect",f).onclick=async()=>{try{await api("sources/"+id,{method:"DELETE"});await status();}catch(e){report(e.message);}};
    f.onsubmit=async e=>{e.preventDefault();try{await api("sources/"+id+"/connect",json("POST",{url:$("input",f).value,...(id==="immich"?{api_key:$("input[type=password]",f).value}:{})}));f.reset();await status();}catch(err){report(err.message);}};
    status().catch(e=>report(e.message));
  }
}
$("#settings-toggle").onclick=()=>{
  $("#settings-dialog").showModal();$("#about-version").textContent="PicPak Builder "+state.info.version;
  const integration=state.info.integration||{};
  $("#integration-status").textContent=haMode()?"Connected · Integration "+(integration.bundled_version||"unknown")+(["installed","updated"].includes(integration.status)?" · Restart Home Assistant to finish the update.":""):"Standalone mode";
  $("#reload-entities").disabled=!haMode();defaultsForm().catch(e=>toast(e.message));sources().catch(e=>toast(e.message));
};
$("#editor-sources").onclick=()=>{$("#settings-toggle").click();$("#source-settings").scrollIntoView({block:"start"});};
$("#reload-entities").onclick=async()=>{try{state.ha={};await Promise.all(["sensor","todo","calendar","script"].map(loadEntities));toast("Entity lists refreshed.");}catch(e){toast(e.message);}};
$$(".close-settings").forEach(el=>el.onclick=()=>$("#settings-dialog").close());
function syncScreenHint() {
  $("#screens-lead").textContent = touchFirst() ? "Tap screens to select them." : "Click a screen to select it. Hold ⌘ or Ctrl to select more.";
}
document.addEventListener("pointerdown",e=>{pointer.last=e.pointerType;syncScreenHint();});
syncScreenHint();
$("#settings-content").textContent = "Light or dark is saved in this browser. Home Assistant credentials and source URLs stay in the private app data folder.";
// Examples: in Home Assistant built from your own sensors, calendar and lists; otherwise generic ones.
async function addExamples() {
  try {
    const created = await api("library/examples", { method: "POST" });
    await refresh("designs");
    toast(created.length ? `${plural(created.length, "example", "examples")} added to your library.` : "No examples could be added.");
  } catch (error) { toast(error.message); }
}
$("#add-examples").addEventListener("click", async () => { $("#settings-dialog").close(); await addExamples(); });
$("#settings-toggle").addEventListener("click", () => {
  $("#examples-hint").textContent = haMode()
    ? "Adds ready-made items from your Home Assistant: your most useful sensor, first calendar and shopping list, kept up to date."
    : "Adds a few ready-made items to your library: a note, an agenda, a shopping list, a weekly menu and a notification.";
});
$$("dialog:not(#manage-dialog)").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

export function start(){loadAll(); setTimeout(poll,delay); }
let delay = 30000;
async function poll() {
  try { if (!document.hidden) { state.devices=await api("devices"); renderScreens(); renderPanel(); delay=30000; } }
  catch { delay=Math.min(300000,delay*2); }
  setTimeout(poll,delay);
}


export { addExamples };
