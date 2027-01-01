import { ago, itemTrouble, state, TILE_TYPES, $, typeInfo, icon, esc, setField, typeOf, TYPES, $$, isPhoto, enc, plural, touchFirst, isPortrait, itemPreview, itemOriginal, itemScreen } from "./state.js";
import { toast, api, intervalLabel, playlistById, json, photoFile } from "./api.js";
import { openMenu, closeMenu, showMenu } from "./menu.js";
import { renderAll, refresh } from "./navigation.js";
import { actionToast, assign, undoToast } from "./on-screen.js";
import { selectedOrder } from "./screens.js";
import { openPlaylist } from "./playlists.js";
import { openItemEditor } from "./editor.js";
import { addExamples } from "./settings.js";
import { openPlace, renderHaCards, HA_CARD_TYPES } from "./add-content.js";

/* ---------- create ---------- */
const HA_ONLY = new Set(["sensor", "rooms", "prices"]);
const haMode = () => state.info?.mode === "ha_app";
const availableTypes = () => TILE_TYPES.filter(t => state.templates.some(s => s.id === t) && (haMode() || !HA_ONLY.has(t)));
function renderTiles() {
  const box = $("#create-tiles"); box.replaceChildren();
  const all = availableTypes(), ha = haMode() ? all.filter(t => HA_CARD_TYPES.includes(t)) : [];
  renderHaCards(ha);
  all.filter(t => !ha.includes(t)).forEach(t => {
    const info = typeInfo(t), b = document.createElement("button"); b.type = "button"; b.className = "tile"; b.dataset.type = t;
    b.innerHTML = `<span class="ic" data-tone="${info.tone}">${icon(info.icon)}</span>${esc(info.label)}<small>${esc((!haMode() && info.subLocal) || info.sub || "")}</small>`; b.onclick = () => openItemEditor(null, t); box.append(b);
  });
}
const drop = $("#drop");
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => uploadPhotos(e.dataTransfer?.files));
/* Upload buttons on Home and Library, and dropping a photo anywhere on the Library page. */
$$("[data-upload]").forEach(b => b.addEventListener("click", () => $("#quick-upload").click()));
const libDrop = $("#page-home"), hasFiles = e => state.page === "library" && e.dataTransfer?.types.includes("Files");
["dragenter", "dragover"].forEach(ev => libDrop.addEventListener(ev, e => { if (hasFiles(e)) { e.preventDefault(); libDrop.classList.add("drop-over"); } }));
["dragleave", "drop"].forEach(ev => libDrop.addEventListener(ev, e => { if (ev === "dragleave" && libDrop.contains(e.relatedTarget)) return; libDrop.classList.remove("drop-over"); }));
libDrop.addEventListener("drop", e => { if (!hasFiles(e)) return; e.preventDefault(); uploadPhotos(e.dataTransfer.files); });
["#quick-upload", "#camera-upload"].forEach(id => $(id).addEventListener("change", e => { uploadPhotos(e.target.files); setField(e.target, ""); }));
$$("[data-camera]").forEach(b => b.addEventListener("click", () => $("#camera-upload").click()));

/* "Photos on your phone?": a QR code with the address this page has in the browser. Inside Home Assistant that
   is the app's panel in Home Assistant (the phone signs in there); a computer-only address gets no code. */
export function phoneAddress() {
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
async function sendPhoto(file) {
  const body = new FormData(); body.append("name", file.name.replace(/\.[^.]+$/, "").slice(0, 80) || "Photo"); body.append("file", await photoFile(file));
  return api("designs", { method: "POST", body });
}
/* One photo goes straight on to "Where and when". Several go into the library one after the other: together they can
   be more than Home Assistant lets through at once. */
let adding = false;
async function uploadPhotos(list) {
  const files = [...(list || [])], photos = files.filter(f => f.type.startsWith("image/"));
  if (!files.length) return;
  if (!photos.length) return toast("Choose an image file.");
  if (adding) return toast("Wait until the other photos are in your library.");
  adding = true;
  const saved = [], lost = [];
  try {
    for (const [i, photo] of photos.entries()) {
      toast(photos.length === 1 ? "Adding photo…" : `Adding photo ${i + 1} of ${photos.length}…`, 60000);
      try { saved.push(await sendPhoto(photo)); } catch (error) { lost.push([photo.name, error.message]); }
    }
    if (saved.length) { state.designs = await api("designs"); renderAll(); }
  } catch (error) { return toast(error.message); } finally { adding = false; }
  if (photos.length === 1) {
    if (lost.length) return toast(lost[0][1]);
    toast("Photo added to your library."); openPlace(state.designs.find(d => d.id === saved[0].id) || saved[0]); return;
  }
  const missing = !lost.length ? "" : ` Not added: ${lost.slice(0, 3).map(([name]) => name).join(", ")}${lost.length > 3 ? ` and ${lost.length - 3} more` : ""}.`;
  if (!saved.length) return toast(`No photo could be added. ${lost[0][1]}`, 8000);
  actionToast(`${plural(saved.length, "photo", "photos")} added to your library.${missing}`, "Make a playlist", () => openPlaylist(null, { items: saved.map(d => d.id) }));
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
    const live = it.source_refresh?.enabled || it.album, trouble = itemTrouble(it);
    // Shown the way a screen shows it: the screen it is on, otherwise the shape most screens hang in.
    const where = itemScreen(it);
    const src = orig ? itemOriginal(it, where) : itemPreview(it, where);
    const c = document.createElement("article"); c.className = "card item" + (state.preview?.item.id === it.id ? " previewing" : "");
    const targets=state.page==="library"?[]:state.devices.filter(d=>state.sel.has(d.id));
    const label=editing?(editing.design_ids.includes(it.id)?"In "+editing.name:"Add to "+editing.name):targets.length===1?"Show on "+targets[0].name:targets.length?"Show on "+targets.length+" screens":"Edit";
    c.innerHTML = `<button class="thumb${isPortrait(where)?" portrait":""}" type="button" aria-label="Edit ${esc(it.name)}"><img loading="lazy" alt="" class="${orig?"orig":""}" src="${src}"></button>
      <div class="i-head"><h3>${esc(it.name)}</h3></div><div class="i-chips"><span class="chip type-chip" data-tone="${info.tone}">${esc(info.label)}</span>${trouble?'<span class="chip bad">Not updating</span>':live?`<span class="chip ok">Live${it.source_refreshed_at?` · ${esc(ago(it.source_refreshed_at))}`:""}</span>`:""}${inLists.map(p=>`<span class="chip accent">${esc(p.name)}</span>`).join("")}${trouble?`<p class="i-trouble">${esc(trouble.reason)}</p>`:""}</div>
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
// What goes with an item when it is deleted, in words. The server does the same in delete_design.
function deleteEffects(item) {
  const combos = state.designs.filter(d => d.template === "combo" && [d.config?.first, d.config?.second].includes(item.id));
  const gone = new Set([item.id, ...combos.map(d => d.id)]);
  const lists = state.playlists.filter(p => p.design_ids.some(id => gone.has(id)));
  const emptied = lists.filter(p => p.design_ids.every(id => gone.has(id)));
  const names = all => all.map(x => `“${x.name}”`).join(", ");
  const line = (all, one, more, after) => all.length ? [`${all.length === 1 ? one : more} ${names(all)} ${after(all.length)}`] : [];
  const also = n => `${n === 1 ? "is" : "are"} deleted too.`;
  const shown = state.devices.filter(d => gone.has(d.current_item?.id));
  return { gone, lines: [
    ...line(lists.filter(p => !emptied.includes(p)), "It is also removed from playlist", "It is also removed from playlists", () => "").map(t => t.trim() + "."),
    ...line(emptied, "Playlist", "Playlists", n => `${n === 1 ? "has" : "have"} nothing else to show and ${also(n)}`),
    ...line(state.rules.filter(r => gone.has(r.design_id)), "Rule", "Rules", also),
    ...line(combos, "Combination", "Combinations", also),
    ...(shown.length ? [`${shown.map(d => d.name).join(", ")} ${shown.length === 1 ? "keeps" : "keep"} showing it until the next change.`] : []),
  ] };
}
const WITH_ITEMS = ["designs", "playlists", "rules", "devices", "bin"];
async function bringBack(id) {
  await api(`bin/${enc(id)}/restore`, { method: "POST" });
  await refresh(...WITH_ITEMS);
}
/* The bin: what was deleted in the last thirty days, to bring back or delete for good. */
function renderBin() {
  const all = state.bin || [], list = $("#bin-list");
  $$("[data-bin]").forEach(b => { b.hidden = !all.length; b.textContent = `Bin (${all.length})`; });
  $("#bin-empty").hidden = !!all.length; $("#empty-bin").hidden = !all.length;
  list.replaceChildren(...all.map(it => {
    const li = document.createElement("li");
    li.innerHTML = `<img alt="" loading="lazy" src="api/bin/${enc(it.id)}/picture"><div class="grow"><strong>${esc(it.name)}</strong>
      <span class="hint">${esc(typeInfo(it.type).label)} · deleted ${esc(ago(it.deleted_at))} · ${plural(it.days_left, "day", "days")} left</span></div>
      <button type="button" class="btn tint" aria-label="Bring back ${esc(it.name)}">Bring back</button><button type="button" class="btn text warn" aria-label="Delete ${esc(it.name)} for good">Delete</button>`;
    const [back, away] = $$("button", li);
    const act = run => async () => { back.disabled = away.disabled = true; try { await run(); } catch (error) { toast(error.message); await refresh("bin"); } };
    back.onclick = act(async () => { await bringBack(it.id); toast(`“${it.name}” is back.`); if (!state.bin.length) $("#bin-dialog").close(); });
    away.onclick = () => { if (confirm(`Delete “${it.name}” for good? You cannot undo this.`)) act(async () => { await api(`bin/${enc(it.id)}`, { method: "DELETE" }); await refresh("bin"); })(); };
    return li;
  }));
}
$$("[data-bin]").forEach(b => b.addEventListener("click", async () => {
  try { await refresh("bin"); } catch (error) { toast(error.message); return; }
  $("#settings-dialog").close(); $("#bin-dialog").showModal();
}));
$("#empty-bin").addEventListener("click", async () => {
  if (!confirm(`Delete ${plural(state.bin.length, "item", "items")} for good? You cannot undo this.`)) return;
  try { await api("bin", { method: "DELETE" }); await refresh("bin"); $("#bin-dialog").close(); toast("The bin is empty."); } catch (error) { toast(error.message); }
});
async function deleteItem(item) {
  // Fetch first, so the warning also knows what was changed on another device.
  try { await refresh("designs", "playlists", "rules", "devices"); } catch (error) { toast(error.message); return; }
  const dialog = $("#delete-item-dialog"), button = $("#confirm-delete-item"), { gone, lines: effects } = deleteEffects(item);
  $("#delete-item-title").textContent = `Delete “${item.name}”?`;
  const list = $("#delete-item-effects"); list.hidden = !effects.length;
  list.replaceChildren(...effects.map(text => { const li = document.createElement("li"); li.textContent = text; return li; }));
  button.disabled = false;
  button.onclick = async () => {
    button.disabled = true;
    try {
      await api(`designs/${enc(item.id)}`, { method: "DELETE" });
      dialog.close();
      if (gone.has(state.preview?.item.id)) state.preview = null;
      await refresh(...WITH_ITEMS);
      undoToast("Moved to the bin.", () => bringBack(item.id));
    } catch (error) { dialog.close(); toast(error.message); }
  };
  dialog.showModal();
}

export { renderBin, renderGallery, renderTiles, haMode, HA_ONLY };
