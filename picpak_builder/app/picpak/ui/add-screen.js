import { $, enc, setField, $$, HOUSINGS, state } from "./state.js";
import { api, playlistById, json, toast } from "./api.js";
import { refresh } from "./navigation.js";
import { haMode } from "./library.js";
import { assignmentFor, contentChoices, options } from "./screen-settings.js";

let addStep = 0;
let nearbyChoice = null, scanGeneration = 0, scanTimer;
const addingC6 = () => haMode() && $('[name="screen-kind"]:checked')?.value === "c6";
function stopScan() {
  scanGeneration++;
  clearTimeout(scanTimer);
}
async function scanNearby() {
  stopScan();
  const generation = scanGeneration, results = $("#nearby-results");
  try {
    const rows = await api("devices/discovered");
    if (generation !== scanGeneration) return;
    results.replaceChildren();
    if (!rows.length) results.textContent = "Waiting for a screen. Move it closer to a Bluetooth proxy.";
    for (const row of rows) {
      const button = document.createElement("button");
      button.type = "button"; button.className = "btn tint";
      button.disabled = row.already_added;
      button.textContent = row.name+" · "+row.rssi+" dBm · "+row.proxy+(row.already_added?" · Already added":" · Identify and choose");
      button.onclick = async () => {
        stopScan();
        const token = scanGeneration;
        results.textContent = "Reading board identity…";
        try {
          const id = await api("devices/discovered/"+enc(row.address)+"/identify",{method:"POST"});
          if (token !== scanGeneration) return;
          nearbyChoice = row; setField($("#screen-name"), row.name);
          results.textContent = row.name+" · "+id.hw_version+" · "+id.sw_version;
          $("#screen-next").disabled = false;
        } catch (error) { if (token === scanGeneration) results.textContent = error.message; }
      };
      results.append(button);
    }
    scanTimer = setTimeout(scanNearby, 5000);
  } catch (error) {
    if (generation === scanGeneration) results.textContent = "Could not read nearby screens. Check that the updated PicPak integration is loaded in Home Assistant. "+error.message;
  }
}
$("#scan-nearby").onclick = () => { nearbyChoice=null; $("#screen-next").disabled=true; scanNearby(); };
$("#screen-dialog").addEventListener("close", stopScan);
function showAddStep(step) {
  stopScan();
  addStep=step;
  const find = step===1 && addingC6();
  $("#nearby-panel").hidden = !find;
  $("#screen-next").disabled = find;
  if (find) {
    nearbyChoice=null; $("#nearby-results").textContent="Searching through Home Assistant…"; scanNearby();
  }
  $$("[data-add-step]").forEach(section=>{section.hidden=Number(section.dataset.addStep)!==step;});
  $("#screen-step").textContent=`Step ${step+1} of 4`;
  $("#screen-back").hidden=step===0;
  $("#screen-next").textContent=step===3?"Add screen":"Next";
  if(step===2) $("#screen-name").focus();
  if(step===3) updateFirstPreview();
}
function updateFirstPreview() {
  const assignment=assignmentFor($("#first-content").value);
  const id=assignment?.item_id || playlistById(assignment?.playlist_id)?.design_ids[0];
  const preview=$("#first-preview"); preview.hidden=!id;
  if(id) preview.src=`api/designs/${enc(id)}/preview`;
  preview.style.borderColor=HOUSINGS[$('#screen-colors input:checked').value].h;
}
$("#first-content").onchange=updateFirstPreview;
$("#screen-back").onclick=()=>showAddStep(addStep-1);
function openScreenDialog() {
  nearbyChoice = null;
  $("#nearby-choice").hidden = !haMode();
  $(haMode() ? '[name="screen-kind"][value="c6"]' : '[name="screen-kind"][value="simulator"]').checked = true;
  let n=1; while(state.devices.some(d=>d.name==="PicPak "+n)) n++;
  setField($("#screen-name"), "PicPak "+n);
  const choices=contentChoices(), examples=state.playlists.find(p=>p.name==="Examples");
  $("#first-content").innerHTML=options(choices, examples?"playlist:"+examples.id:choices[0][0]); $("#screen-status").textContent = "";
  const box = $("#screen-colors"); box.replaceChildren();
  Object.entries(HOUSINGS).forEach(([id, hs], i) => { const l = document.createElement("label"); l.className = "tg"; l.style.setProperty("--h", hs.h); l.innerHTML = `<input type="radio" name="case" value="${id}"${i === 0 ? " checked" : ""}><i></i>${hs.name}`; box.append(l); });
  showAddStep(0); $("#screen-dialog").showModal();
}
$$(".close-screen").forEach(el => el.addEventListener("click", () => $("#screen-dialog").close()));
$("#screen-form").addEventListener("submit", async e => {
  e.preventDefault();
  if(addStep<3){showAddStep(addStep+1);return;}
  if($("#screen-next").disabled) return;
  $("#screen-next").disabled=true;
  try {
    const linked=addingC6(), first=assignmentFor($("#first-content").value);
    if(linked) $("#screen-status").textContent="Verifying the board…";
    const device=await api("devices",json("POST",{kind:linked?"c6":"simulator",discovery_token:nearbyChoice?.address,name:$("#screen-name").value.trim(),case_color:$('#screen-colors input:checked').value,
      assignment:first}));
    state.sel=new Set([device.id]); state.preview=null;
    await refresh("devices","playlists"); $("#screen-dialog").close();
    $(`[data-screen-id="${CSS.escape(device.id)}"]`)?.scrollIntoView({block:"nearest",inline:"nearest"});
    if (linked && first) {
      toast("Screen added. Sending the first image to the C6…");
      try { await api("devices/"+enc(device.id)+"/send-frame",{method:"POST"}); toast("First image confirmed by the C6."); }
      catch(error) { toast("Screen added. Retry the image from Screen settings. "+error.message); }
    } else toast("Screen added.");
  }
  catch (error) { $("#screen-status").textContent = error.message; }
  finally { $("#screen-next").disabled=false; }
});

export { openScreenDialog };
