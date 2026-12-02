import { $, state, enc, esc, isPhoto } from "./state.js";
import { api, json, toast, designById, playlistById, intervalLabel } from "./api.js";
import { renderAll, refresh, setPage } from "./navigation.js";
import { renderRules } from "./rules.js";
import { renderScreens, screenView, startDemo, stopDemo } from "./screens.js";
import { openManage, pressScreen } from "./screen-settings.js";

const picked = () => state.devices.filter(d=>state.sel.has(d.id));
const base = d => d.override?.assignment || d.assignment;
const time = value => value ? new Date(value).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",hour12:false}) : "";
const post = (path, data) => api(path,json("POST",data));
function button(parent,label,run,style="btn") {
  const b=document.createElement("button"); b.type="button"; b.className=style;b.textContent=label;
  b.onclick=async()=>{b.disabled=true;try{await run();}catch(e){toast(e.message);}finally{b.disabled=false;}};
  parent.append(b);return b;
}
export function screenStatus(d) {
  if(d.override || d.assignment?.rule_id) return d.assignment?.rule_id==="manual"?"Temporary item":"Rule active";
  if(d.available===false) return "Out of reach";
  if(d.battery_percent!=null && d.battery_percent<=20) return "Battery "+d.battery_percent+"%";
  if(d.pending?.length) return "Waiting for screen";
  const pl=playlistById(base(d)?.playlist_id);
  if(pl) return (d.paused || !pl.enabled?"Paused · ":"▶ ")+pl.name+" "+((d.playback?.index??0)+1)+"/"+pl.design_ids.length;
  return d.ble_address?"Linked":"Simulated";
}
function undoToast(message,undo) {
  const el=$("#toast"); toast(message);clearTimeout(el._t);
  const b=button(el,"Undo",async()=>{clearTimeout(el._t);await undo();toast("Change undone.");});
  el._t=setTimeout(()=>{b.remove();el.classList.remove("show");},10000);
}
export async function assign(assignment,targets=picked()){
  if(!targets.length)return;
  const result=await post("devices/assign",{device_ids:targets.map(d=>d.id),assignment,offer_undo:true});
  state.preview=null;await refresh("devices","playlists");
  undoToast("Content changed.",async()=>{
    await post("devices/assign/undo/"+enc(result.undo),{});
    await refresh("devices","playlists");
  });
}
function picker(devices,mode="content"){
  stopDemo(false);
  const dlg=document.createElement("dialog");dlg.className="small-dialog";
  dlg.innerHTML='<div class="small-sheet"><h2></h2><div class="panel-actions tabs"></div><div class="picker-list"></div><div class="duration"></div><div class="panel-actions foot"></div></div>';
  document.body.append(dlg); $("h2",dlg).textContent={content:"Change content",temporary:"Show something now",split:"Split a photo"}[mode];
  const choices=$(".picker-list",dlg),tabs=$(".tabs",dlg),foot=$(".foot",dlg);
  let selected, kind;
  function preview(row){const item=kind==="playlist"?designById(row.design_ids[0]):row;if(item){state.preview={item,split:mode==="split"};renderScreens();}}
  function fill(type){
    selected=null;kind=type;use.disabled=true;choices.replaceChildren();state.preview=null;renderScreens();
    for(const row of (type==="playlist"?state.playlists:state.designs).filter(r=>type==="playlist"?r.design_ids.length:mode!=="split"||isPhoto(r))){
      const b=button(choices,row.name,()=>{selected=row;preview(row);use.disabled=false;for(const btn of choices.children)btn.setAttribute("aria-pressed",String(btn===b));});
      b.onpointerenter=b.onfocus=()=>preview(row);
    }
    if(!choices.children.length)choices.textContent="No matching content.";
  }
  if(mode==="content"){button(tabs,"Items",()=>fill("item"));button(tabs,"Playlists",()=>fill("playlist"));}
  if(mode==="temporary"){
    $(".duration",dlg).innerHTML='<label>Duration <select><option value="hour">One hour</option><option value="manual">Until returned</option></select></label>';
    if(devices[0].playback?.next_at)$("select",dlg).add(new Option("Until next playlist change","next"));
  }
  button(foot,"Cancel",()=>dlg.close());
  const use=button(foot,"Use",async()=>{
    if(!selected)return;
    if(mode==="temporary"){
      await command(devices[0],{action:"temporary",item_id:selected.id,duration:$("select",dlg).value});
      undoToast("Temporary item is showing.",()=>command(devices[0],{action:"return"}));
    }else{
      const a=kind==="playlist"?{type:kind,playlist_id:selected.id}:{type:kind,item_id:selected.id};
      if(mode==="split")a.slice={count:devices.length};await assign(a,devices);
    }
    dlg.close();
  },"btn pri");
  dlg.onclose=()=>{state.preview=null;dlg.remove();renderAll();}; fill("item");dlg.showModal();
}
async function command(d,data){await post("devices/"+enc(d.id)+"/playback",data);await refresh("devices");}
export function renderPanel(){
  const panel=$("#on-screen"), devices=picked();panel.replaceChildren();
  if(!devices.length){panel.textContent="Select a screen to see and change what it shows.";return;}
  const d=devices[0], single=devices.length===1, pl=playlistById(base(d)?.playlist_id);
  const heading=document.createElement("h2");heading.textContent=single?"On this screen · "+d.name:"On "+devices.length+" screens";panel.append(heading);
  const details=document.createElement("div");panel.append(details);
  const actions=document.createElement("div");actions.className="panel-actions";panel.append(actions);
  if(single){
    const view=screenView(d), idx=d.playback?.index??0, items=pl?.design_ids||[];
    details.innerHTML=(view.src?'<img class="current-image" alt="Current screen preview">':'')+'<div class="summary"></div>';
    if(view.src)$("img",details).src=view.src;
    const summary=$(".summary",details);
    function line(text){const p=document.createElement("p");p.textContent=text;summary.append(p);}
    if(d.ble_address)line("Builder preview · use Screen settings to transfer to the C6.");
    if(d.override)line((d.assignment?.rule_id==="manual"?"Temporary item":"Rule active")+(d.override.expires_at?" until "+time(d.override.expires_at):""));
    line((pl?pl.name+" · "+intervalLabel(pl.interval_seconds)+" · ":"")+"Now: "+(d.current_item?.name||"Nothing showing"));
    if(items.length){
      line(d.paused||!pl.enabled?"Playback paused":"Next: "+(designById(items[(idx+1)%items.length])?.name||"Item")+(d.playback?.next_at?" · "+time(d.playback.next_at):""));
      const strip=document.createElement("div");strip.className="panel-actions";summary.append(strip);
      items.forEach((id,i)=>{const b=button(strip,String(i+1),async()=>{await command(d,{action:"jump",index:i});undoToast("Position changed.",()=>command(d,{action:"jump",index:idx}));});b.title=designById(id)?.name||"Item";b.setAttribute("aria-pressed",String(i===idx));b.disabled=!!d.override;});
    }
    const quiet=d.settings.quiet||{}, start=quiet.from||pl?.quiet_start,end=quiet.to||pl?.quiet_end;
    line("Quiet hours: "+(start&&end?start+"–"+end:"Off"));
    line([screenStatus(d),d.last_seen?"Last seen "+time(d.last_seen):"No check-in yet",d.battery_percent!=null?"Battery "+d.battery_percent+"%":""].filter(Boolean).join(" · "));
    button(summary,state.rules.filter(r=>r.enabled&&r.target_device_ids?.includes(d.id)).length+" interrupting rules",()=>{state.ruleScreen=d.id;setPage("rules");renderRules();},"btn text");
  }else{
    const same=devices.every(x=>JSON.stringify(base(x))===JSON.stringify(base(d)));
    details.textContent=same?(pl?"All play "+pl.name:"All show "+(d.current_item?.name||"no content")):"Mixed content";
  }
  button(actions,"Change content",()=>picker(devices),"btn pri");
  if(devices.length>=2&&devices.length<=4)button(actions,"Split a photo",()=>picker(devices,"split"));
  if(single){
    if(d.override)button(actions,"Return to content",()=>command(d,{action:"return"}));
    else button(actions,"Show something now",()=>picker(devices,"temporary"));
    if(pl)button(actions,d.paused?"Resume":"Pause",async()=>{await command(d,{action:d.paused?"resume":"pause"});undoToast("Playback changed.",()=>command(d,{action:d.paused?"pause":"resume"}));});
    button(actions,"Quiet hours",()=>editQuiet(d));
    button(actions,"Screen settings",()=>openManage(d));
    if(!d.ble_address)for(const g of ["single","double","long"])button(actions,g[0].toUpperCase()+g.slice(1)+" press",()=>pressScreen(d.id,g));
  }
  if(state.playlists.some(p=>p.design_ids.length))button(actions,state.demo?"Stop demo":"Demo",()=>state.demo?stopDemo():startDemo(d,devices.map(x=>x.id)));
  button(actions,"Clear selection",()=>{state.sel.clear();state.preview=null;stopDemo(false);renderAll();},"btn text");
}
function editQuiet(d){
  const dlg=document.createElement("dialog");dlg.className="small-dialog";dlg.innerHTML='<form class="small-sheet"><h2>Quiet hours</h2><label>From <input type="time" name="from"></label><label>To <input type="time" name="to"></label><div class="panel-actions"></div></form>';
  document.body.append(dlg);const f=$("form",dlg),actions=$(".panel-actions",dlg);
  for(const k of ["from","to"])f.elements[k].value=d.settings.quiet?.[k]||"";
  button(actions,"Cancel",()=>dlg.close());button(actions,"Save",async()=>{const quiet={from:f.elements.from.value||null,to:f.elements.to.value||null};const path="devices/"+enc(d.id)+"/settings";
    await api(path,json("PUT",{...d.settings,quiet}));await refresh("devices");dlg.close();
    undoToast("Quiet hours saved.",async()=>{const current=state.devices.find(x=>x.id===d.id);await api(path,json("PUT",{...current.settings,quiet:d.settings.quiet}));await refresh("devices");});});
  dlg.onclose=()=>dlg.remove();dlg.showModal();
}
