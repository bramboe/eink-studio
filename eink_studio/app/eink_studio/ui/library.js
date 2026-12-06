import { state, TILE_TYPES, $, typeInfo, icon, esc, setField, typeOf, TYPES, $$, isPhoto, enc, plural, touchFirst, isPortrait, itemPreview, itemOriginal, usualShape } from "./state.js";
import { toast, api, intervalLabel, playlistById, json, photoFile } from "./api.js";
import { openMenu, closeMenu, showMenu } from "./menu.js";
import { renderAll, refresh } from "./navigation.js";
import { assign } from "./on-screen.js";
import { selectedOrder } from "./screens.js";
import { openPlaylist } from "./playlists.js";
import { openItemEditor } from "./editor.js";
import { addExamples } from "./settings.js";
import { openPlace, renderHaCards, HA_CARD_TYPES } from "./add-content.js";

/* ---------- create ---------- */
const HA_ONLY = new Set(["sensor"]);
const haMode = () => state.info?.mode === "ha_app";
const availableTypes = () => TILE_TYPES.filter(t => state.templates.some(s => s.id === t) && (haMode() || !HA_ONLY.has(t)));
function renderTiles() {
  const box = $("#create-tiles"); box.replaceChildren();
  const all = availableTypes(), ha = haMode() ? all.filter(t => HA_CARD_TYPES.includes(t)) : [];
  renderHaCards(ha);
  all.filter(t => !ha.includes(t)).forEach(t => {
    const info = typeInfo(t), b = document.createElement("button"); b.type = "button"; b.className = "tile";
    b.innerHTML = `<span class="ic" data-tone="${info.tone}">${icon(info.icon)}</span>${esc(info.label)}<small>${esc((!haMode() && info.subLocal) || info.sub || "")}</small>`; b.onclick = () => openItemEditor(null, t); box.append(b);
  });
}
const drop = $("#drop");
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => { const f = e.dataTransfer?.files?.[0]; if (f) uploadPhoto(f); });
/* Upload buttons on Home and Library, and dropping a photo anywhere on the Library page. */
$$("[data-upload]").forEach(b => b.addEventListener("click", () => $("#quick-upload").click()));
const libDrop = $("#page-home"), hasFiles = e => state.page === "library" && e.dataTransfer?.types.includes("Files");
["dragenter", "dragover"].forEach(ev => libDrop.addEventListener(ev, e => { if (hasFiles(e)) { e.preventDefault(); libDrop.classList.add("drop-over"); } }));
["dragleave", "drop"].forEach(ev => libDrop.addEventListener(ev, e => { if (ev === "dragleave" && libDrop.contains(e.relatedTarget)) return; libDrop.classList.remove("drop-over"); }));
libDrop.addEventListener("drop", e => { if (!hasFiles(e)) return; e.preventDefault(); const f = e.dataTransfer.files[0]; if (f?.type.startsWith("image/")) uploadPhoto(f); });
$("#quick-upload").addEventListener("change", e => { const f = e.target.files[0]; if (f) uploadPhoto(f); setField(e.target, ""); });
$("#camera-upload").addEventListener("change", e => { const f = e.target.files[0]; if (f) uploadPhoto(f); setField(e.target, ""); });
$$("[data-camera]").forEach(b => b.addEventListener("click", () => $("#camera-upload").click()));

/* "Photos on your phone?": a QR code with the address this page has in the browser. Inside Home Assistant that
   is the app's panel in Home Assistant (the phone signs in there); a computer-only address gets no code. */
function phoneAddress() {
  let loc = location;
  try { if (window.top !== window && window.top.location.href) loc = window.top.location; } catch (_) { /* another origin */ }
  if (/^(localhost|127\.|\[::1\]|0\.0\.0\.0)/.test(loc.hostname)) return null;
  return loc.origin + loc.pathname;
}
export function renderPhoneQr() {
  const card = $("#phone-qr"), url = phoneAddress();
  card.hidden = !url;
  if (!url) return;
  const img = $("#phone-qr-img"), src = "api/qr?text=" + encodeURIComponent(url);
  if (img.getAttribute("src") !== src) img.src = src;
  $("#phone-qr-text").textContent = haMode()
    ? "Scan this to open E-Ink Studio on your phone, then pick a photo or take one. Sign in to Home Assistant if it asks."
    : "Scan this to open E-Ink Studio on your phone, then pick a photo or take one. No app needed.";
}
async function uploadPhoto(file) {
  if (!file.type.startsWith("image/")) return toast("Choose an image file.");
  try {
    toast("Adding photo…");
    const body = new FormData(); body.append("name", file.name.replace(/\.[^.]+$/, "").slice(0, 80) || "Photo"); body.append("file", await photoFile(file));
    const saved = await api("designs", { method: "POST", body }); state.designs = await api("designs");
    renderAll(); toast("Photo added to your library."); openPlace(state.designs.find(d => d.id === saved?.id) || saved);
  } catch (error) { toast(error.message); }
}

/* ---------- library ---------- */
function renderFilters() {
  const box = $("#filters"), counts = {};
  state.designs.forEach(d => { const t = typeOf(d); counts[t] = (counts[t] || 0) + 1; });
  const order = Object.keys(TYPES).filter(t => counts[t]).concat(Object.keys(counts).filter(t => !TYPES[t]));
  const opts = [{ id: "all", label: "All", n: state.designs.length }, ...order.map(t => ({ id: t, label: typeInfo(t).plural, n: counts[t], ic: typeInfo(t).icon, tone: typeInfo(t).tone }))];
  if (!opts.some(o => o.id === state.filter)) state.filter = "all";
  box.hidden = state.designs.length === 0;
  box.innerHTML = opts.map(o => `<button type="button" class="fchip${o.id === state.filter ? " on" : ""}" data-f="${esc(o.id)}" aria-pressed="${o.id === state.filter}">${o.id === state.filter ? icon("check") : o.ic ? `<span class="fic" data-tone="${o.tone}">${icon(o.ic)}</span>` : ""}${esc(o.label)} <span class="n">${o.n}</span></button>`).join("");
  $$(".fchip", box).forEach(b => b.onclick = () => { state.filter = b.dataset.f; renderGallery(); });
}
function renderGallery() {
  renderFilters();
  const editing=playlistById(state.libraryPlaylist), context=$("#playlist-context");context.replaceChildren();
  if(editing){context.append("Adding items to "+editing.name);const done=document.createElement("button");done.textContent="Done";done.className="btn text";done.onclick=()=>{state.libraryPlaylist=null;renderGallery();};context.append(done);}

  const g = $("#library-items"), q = $("#search").value.trim().toLowerCase(); g.replaceChildren();
  const shown = state.designs.filter(it => (!q || it.name.toLowerCase().includes(q)) && (state.filter === "all" || typeOf(it) === state.filter));
  if (!shown.length && !q && !state.designs.length) {
    // The create tiles above are the way in; each opens filled in, so the library needs no copies of them.
    g.innerHTML = '<div class="library-empty"><p class="lead">Upload a photo, create an item, or add examples in Settings.</p></div>';
    return;
  }
  if (!shown.length) { g.innerHTML = `<div class="card empty-card">Nothing found${q ? ` for “${esc(q)}”` : " for this filter"}.</div>`; return; }
  shown.forEach(it => {
    const info = typeInfo(typeOf(it)), photo = isPhoto(it), orig = it.has_original && (state.showOriginals ? !state.showOriginal.has(it.id) : state.showOriginal.has(it.id));
    const inLists = state.playlists.filter(pl => pl.design_ids.includes(it.id));
    const fixed = state.devices.filter(d => d.assignment?.type === "item" && d.assignment.item_id === it.id && !d.assignment.rule_id).length;
    const usedRules = state.rules.filter(r => r.design_id === it.id).length;
    const live = it.source_refresh?.enabled;
    // Shown the way a screen shows it: the screen it is on, otherwise the shape most screens hang in.
    const where = state.devices.find(d => d.current_item?.id === it.id || (d.assignment?.type === "item" && d.assignment.item_id === it.id))
      || { panel: "picpak_42", settings: { orientation: usualShape() } };
    const src = orig ? itemOriginal(it, where) : itemPreview(it, where);
    const c = document.createElement("article"); c.className = "card item" + (state.preview?.item.id === it.id ? " previewing" : "");
    const targets=state.page==="library"?[]:state.devices.filter(d=>state.sel.has(d.id));
    const label=editing?(editing.design_ids.includes(it.id)?"In "+editing.name:"Add to "+editing.name):targets.length===1?"Show on "+targets[0].name:targets.length?"Show on "+targets.length+" screens":"Edit";
    c.innerHTML = `<button class="thumb${isPortrait(where)?" portrait":""}" type="button" aria-label="Edit ${esc(it.name)}"><img loading="lazy" alt="" class="${orig?"orig":""}" src="${src}"></button>
      <div class="i-head"><h3>${esc(it.name)}</h3></div><div class="i-chips"><span class="chip type-chip" data-tone="${info.tone}">${esc(info.label)}</span>${live?'<span class="chip ok">Live</span>':""}${inLists.map(p=>`<span class="chip accent">${esc(p.name)}</span>`).join("")}</div>
      <div class="i-foot"><button class="btn tint primary-action">${esc(label)}</button><button class="btn more" aria-label="More actions for ${esc(it.name)}" aria-haspopup="menu">⋯</button></div>`;
    $(".thumb",c).onclick=()=>openItemEditor(it);
    $(".primary-action",c).disabled=!!editing?.design_ids.includes(it.id);
    $(".primary-action",c).onclick=()=>editing?savePlaylistMembership(it,new Map([[editing.id,true]])):targets.length?assign({type:"item",item_id:it.id},targets).catch(e=>toast(e.message)):openItemEditor(it);
    const more=$(".more",c);
    function showOn(item){
      const show=devices=>assign({type:"item",item_id:item.id},devices).catch(e=>toast(e.message));
      showMenu(more,[...state.devices.map(d=>({label:d.name,run:()=>show([d])})),
        ...(state.devices.length>1?["-",{label:"All screens",run:()=>show(state.devices)}]:[])],{title:"Show on"});
    }
    function memberships(){
      const changes=new Map();
      showMenu(more,[...state.playlists.map(pl=>({label:pl.name,check:pl.design_ids.includes(it.id),run:on=>changes.set(pl.id,on)})),
        {label:"New playlist with this item",run:()=>openPlaylist(null,{items:[it.id]})}],{title:"Add to playlist",onClose:()=>{if(changes.size)savePlaylistMembership(it,changes);}});
    }
    more.onclick=()=>showMenu(more,[
      {label:"Edit",run:()=>openItemEditor(it)},
      ...(state.devices.length?[{label:"Show on…",run:()=>showOn(it)}]:[]),
      {label:"Add to playlist…",run:memberships},
      ...(it.has_original?[{label:orig?"Show panel version":"Show original",run:()=>{if(state.showOriginal.has(it.id))state.showOriginal.delete(it.id);else state.showOriginal.add(it.id);renderGallery();}}]:[]),
      ...(photo && targets.length>=2 && targets.length<=4?[{label:"Split across screens",run:()=>assign({type:"item",item_id:it.id,slice:{count:targets.length}},targets).catch(e=>toast(e.message))}]:[]),
      {label:"Duplicate",run:async()=>{try{await api("designs/"+enc(it.id)+"/duplicate",{method:"POST"});await refresh("designs");}catch(e){toast(e.message);}}},
      {label:"Delete",run:()=>deleteItem(it)}]);
    if (it.source_refresh_error) {
      const warning = document.createElement("small"); warning.className="tag alert";
      warning.textContent="Refresh failed"; warning.title=it.source_refresh_error; c.append(warning);
    }
    g.append(c);
  });
}
async function savePlaylistMembership(item, changes) {
  try {
    for (const [id, on] of changes) {
      const pl = playlistById(id); if (!pl) continue;
      const ids = on ? [...new Set([...pl.design_ids, item.id])] : pl.design_ids.filter(x => x !== item.id);
      if (!ids.length) { toast(`${pl.name} needs at least one item. Delete the playlist instead.`); continue; }
      await api(`playlists/${id}`, json("PUT", { ...pl, design_ids: ids }));
    }
    await refresh("playlists");
  } catch (error) { toast(error.message); await refresh("playlists"); }
}
async function deleteItem(item) {
  if (!confirm(`Delete “${item.name}” from your library?`)) return;
  try { await api(`designs/${item.id}`, { method: "DELETE" }); if (state.preview?.item.id === item.id) state.preview = null; await refresh("designs", "playlists", "rules", "devices"); toast("Item deleted."); }
  catch (error) { toast(error.message); }
}

export { renderGallery, renderTiles, haMode, HA_ONLY };
