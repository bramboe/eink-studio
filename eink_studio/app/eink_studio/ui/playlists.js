import { $, state, esc, icon, plural, enc, HOUSINGS, setField, $$ } from "./state.js";
import { intervalLabel, designById, toast, api, json, playlistById } from "./api.js";
import { refresh, setView } from "./navigation.js";
import {showMenu} from "./menu.js";
import {renderAll, setPage} from "./navigation.js";

/* ---------- playlists ---------- */
function renderPlaylists() {
  const box = $("#library-playlists"), q = $("#search").value.trim().toLowerCase(); box.replaceChildren();
  state.playlists.filter(pl => !q || pl.name.toLowerCase().includes(q)).forEach(pl => {
    const screens = state.devices.filter(d => (pl.target_device_ids || []).includes(d.id));
    const c = document.createElement("article"); c.className = "card pl" + (pl.enabled ? "" : " off");
    c.innerHTML = `<div class="pl-head"><h3>${esc(pl.name)}</h3><span class="chip ${pl.enabled ? "ok" : ""}">${icon(pl.enabled ? "play" : "pause")}${pl.enabled ? "Playing" : "Paused"}</span></div>
      <div class="pl-meta"><span>${plural(pl.design_ids.length, "item", "items")}</span><span>·</span><span>Changes ${esc(intervalLabel(pl.interval_seconds))}</span><span>·</span><span>${screens.length ? esc(screens.map(d => d.name).join(", ")) : "No screens"}</span>${pl.quiet_start && pl.quiet_end ? `<span>·</span><span>Quiet ${esc(pl.quiet_start)}–${esc(pl.quiet_end)}</span>` : ""}</div>
      <div class="strip"></div>
      <div class="panel-actions targets"></div><div class="pl-foot"><button class="btn tint a-edit">Edit</button><button class="btn more" aria-label="Playlist actions">⋯</button></div>`;
    for(const d of screens){const b=document.createElement("button");b.className="chip";b.textContent=d.name;b.onclick=()=>{state.sel=new Set([d.id]);setPage("home");renderAll();$("#on-screen").scrollIntoView({block:"nearest"});};$(".targets",c).append(b);}
    const strip = c.querySelector(".strip");
    pl.design_ids.forEach((id, i) => { const d = designById(id); if (!d) return; const s = document.createElement("div"); s.className = "st"; s.innerHTML = `<img alt="" loading="lazy" src="api/designs/${enc(id)}/preview?v=${enc(d.updated_at || "")}"><span class="ord">${i + 1}</span><span class="n">${esc(d.name)}</span>`; strip.append(s); });
    if (!strip.children.length) strip.outerHTML = '<p class="pl-empty">This playlist is empty.</p>';
    $(".a-edit",c).onclick=()=>openPlaylist(pl);
    const more=$(".more",c);
    more.onclick=()=>showMenu(more,[
      {label:pl.enabled?"Pause everywhere":"Resume everywhere",run:()=>change("PUT",{...pl,enabled:!pl.enabled})},
      {label:"Duplicate",run:()=>change("POST",{...pl,name:pl.name.slice(0,73)+" (copy)",target_device_ids:[]})},
      {label:"Delete",run:()=>{if(confirm("Delete "+pl.name+"?"))change("DELETE");}}]);
    async function change(method,data){try{await api("playlists"+(method==="POST"?"":"/"+pl.id),json(method,data));await refresh("playlists","devices");}catch(e){toast(e.message);}}
    box.append(c);
  });
  const add = document.createElement("button"); add.type = "button"; add.className = "new-pl"; add.innerHTML = icon("plus") + "New playlist"; add.onclick = () => openPlaylist(); box.append(add);
}
function screenToggles(container, checkedIds, name, type = "checkbox") {
  container.replaceChildren();
  state.devices.forEach(d => {
    const hs = HOUSINGS[d.case_color] || HOUSINGS.black, label = document.createElement("label"); label.className = "tg"; label.style.setProperty("--h", hs.h);
    label.innerHTML = `<input type="${type}" name="${name}" value="${esc(d.id)}"${checkedIds.includes(d.id) ? " checked" : ""}><i></i>${esc(d.name)}`; container.append(label);
  });
}
let afterSave = null;
function openPlaylist(pl = null, preset = {}) {
  afterSave = preset.onSaved || null;
  setField($("#playlist-id"), pl?.id || ""); setField($("#playlist-name"), pl?.name || `Playlist ${state.playlists.length + 1}`); setField($("#playlist-interval"), String(pl?.interval_seconds || 3600));
  if (![...$("#playlist-interval").options].some(o => o.selected)) setField($("#playlist-interval"), "3600");
  setField($("#playlist-quiet-start"), pl?.quiet_start || ""); setField($("#playlist-quiet-end"), pl?.quiet_end || ""); $("#playlist-title").textContent = pl ? "Edit playlist" : "New playlist";
  const chosen = pl?.design_ids || preset.items || [];
  const ordered = [...chosen.map(designById).filter(Boolean), ...state.designs.filter(d => !chosen.includes(d.id))];
  const box = $("#playlist-items"); box.replaceChildren();
  if (!ordered.length) box.innerHTML = '<p class="hint">Your library is empty. Add items first.</p>';
  ordered.forEach(item => {
    const row = document.createElement("label"); row.className = "choice";
    row.innerHTML = `<input type="checkbox" value="${esc(item.id)}"${chosen.includes(item.id) ? " checked" : ""}><img alt="" loading="lazy" src="api/designs/${enc(item.id)}/preview"><span class="t">${esc(item.name)}</span><span class="mv"><button type="button" class="btn icon" aria-label="Move ${esc(item.name)} up">↑</button><button type="button" class="btn icon" aria-label="Move ${esc(item.name)} down">↓</button></span>`;
    const [up, down] = $$(".mv button", row);
    up.onclick = e => { e.preventDefault(); const prev = row.previousElementSibling; if (prev) box.insertBefore(row, prev); };
    down.onclick = e => { e.preventDefault(); const next = row.nextElementSibling; if (next) box.insertBefore(next, row); };
    box.append(row);
  });
  $("#playlist-status").textContent = ""; $("#playlist-dialog").showModal();
}
$$(".close-playlist").forEach(el => el.addEventListener("click", () => $("#playlist-dialog").close()));
$("#playlist-form").addEventListener("submit", async e => {
  e.preventDefault(); const id = $("#playlist-id").value, existing = id ? playlistById(id) : null;
  const body = { name: $("#playlist-name").value.trim(), interval_seconds: Number($("#playlist-interval").value), design_ids: $$("#playlist-items input:checked").map(i => i.value), target_device_ids: existing?.target_device_ids || [], quiet_start: $("#playlist-quiet-start").value || null, quiet_end: $("#playlist-quiet-end").value || null, enabled: existing ? existing.enabled : true };
  try { const saved=await api(`playlists${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("playlists", "devices"); $("#playlist-dialog").close(); if(afterSave){const run=afterSave;afterSave=null;await run(saved);}else if(e.submitter?.id==="browse-library"){state.libraryPlaylist=saved.id;setPage("library");renderAll();}else setPage("playlists"); toast("Playlist saved."); }
  catch (error) { $("#playlist-status").textContent = error.message; }
});

export { renderPlaylists, openPlaylist, screenToggles };
