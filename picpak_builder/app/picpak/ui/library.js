import { state, TILE_TYPES, $, typeInfo, icon, esc, setField, typeOf, TYPES, $$, isPhoto, enc, plural, touchFirst } from "./state.js";
import { toast, api, intervalLabel, playlistById, json } from "./api.js";
import { openMenu, closeMenu, showMenu } from "./menu.js";
import { renderAll, refresh } from "./navigation.js";
import { selectedOrder } from "./screens.js";
import { openPlaylist } from "./playlists.js";
import { openItemEditor } from "./editor.js";
import { addExamples } from "./settings.js";

/* ---------- create ---------- */
const HA_ONLY = new Set(["sensor"]);
const haMode = () => state.info?.mode === "ha_app";
const availableTypes = () => TILE_TYPES.filter(t => state.templates.some(s => s.id === t) && (haMode() || !HA_ONLY.has(t)));
function renderTiles() {
  const box = $("#create-tiles"); box.replaceChildren();
  const types = availableTypes();
  types.forEach(t => {
    const info = typeInfo(t), b = document.createElement("button"); b.type = "button"; b.className = "tile";
    b.innerHTML = `<span class="ic">${icon(info.icon)}</span>${esc(info.label)}<small>${esc((!haMode() && info.subLocal) || info.sub || "")}</small>`; b.onclick = () => openItemEditor(null, t); box.append(b);
  });
}
const drop = $("#drop");
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => { const f = e.dataTransfer?.files?.[0]; if (f) uploadPhoto(f); });
$("#quick-upload").addEventListener("change", e => { const f = e.target.files[0]; if (f) uploadPhoto(f); setField(e.target, ""); });
async function uploadPhoto(file) {
  if (!file.type.startsWith("image/")) return toast("Choose an image file.");
  try {
    const body = new FormData(); body.append("name", file.name.replace(/\.[^.]+$/, "").slice(0, 80) || "Photo"); body.append("file", file);
    const item = await api("designs", { method: "POST", body }); state.designs = await api("designs");
    if (state.sel.size) state.preview = { item, split: false };
    renderAll(); toast(state.sel.size ? "Photo added. Check the preview, then put it on the screens." : "Photo added to your library.");
  } catch (error) { toast(error.message); }
}

/* ---------- library ---------- */
function renderFilters() {
  const box = $("#filters"), counts = {};
  state.designs.forEach(d => { const t = typeOf(d); counts[t] = (counts[t] || 0) + 1; });
  const order = Object.keys(TYPES).filter(t => counts[t]).concat(Object.keys(counts).filter(t => !TYPES[t]));
  const opts = [{ id: "all", label: "All", n: state.designs.length }, ...order.map(t => ({ id: t, label: typeInfo(t).plural, n: counts[t], ic: typeInfo(t).icon }))];
  if (!opts.some(o => o.id === state.filter)) state.filter = "all";
  box.hidden = state.designs.length === 0;
  box.innerHTML = opts.map(o => `<button type="button" class="fchip${o.id === state.filter ? " on" : ""}" data-f="${esc(o.id)}" aria-pressed="${o.id === state.filter}">${o.id === state.filter ? icon("check") : o.ic ? icon(o.ic) : ""}${esc(o.label)} <span class="n">${o.n}</span></button>`).join("");
  $$(".fchip", box).forEach(b => b.onclick = () => { state.filter = b.dataset.f; renderGallery(); });
}
function renderGallery() {
  renderFilters();
  const g = $("#library-items"), q = $("#search").value.trim().toLowerCase(); g.replaceChildren();
  const shown = state.designs.filter(it => (!q || it.name.toLowerCase().includes(q)) && (state.filter === "all" || typeOf(it) === state.filter));
  if (!shown.length && !q && !state.designs.length) {
    // The create tiles above are the way in; each opens filled in, so the library needs no copies of them.
    g.innerHTML = `<div class="library-empty"><p class="lead">Your library is empty. Upload a photo or pick something above: it opens filled in, ready to adjust.</p>
      <button type="button" class="btn tint" data-add-examples>${icon("plus")}${haMode() ? "Add examples from your Home Assistant" : "Add examples"}</button></div>`;
    g.querySelector("[data-add-examples]").onclick = addExamples;
    return;
  }
  if (!shown.length) { g.innerHTML = `<div class="card empty-card">Nothing found${q ? ` for “${esc(q)}”` : " for this filter"}.</div>`; return; }
  shown.forEach(it => {
    const info = typeInfo(typeOf(it)), photo = isPhoto(it), orig = photo && state.showOriginal.has(it.id);
    const inLists = state.playlists.filter(pl => pl.design_ids.includes(it.id));
    const fixed = state.devices.filter(d => d.assignment?.type === "item" && d.assignment.item_id === it.id && !d.assignment.rule_id).length;
    const usedRules = state.rules.filter(r => r.design_id === it.id).length;
    const live = it.source_refresh?.enabled;
    const c = document.createElement("article"); c.className = "card item" + (state.preview?.item.id === it.id ? " previewing" : "");
    c.innerHTML = `<div class="thumb"><img loading="lazy" alt="" class="${orig ? "orig" : ""}" src="api/designs/${enc(it.id)}/${orig ? "original" : "preview"}?v=${enc(it.updated_at || "")}">${photo ? `${orig ? '<span class="mode-flag">Original</span>' : ""}<button type="button" class="ov${orig ? " on" : ""}" title="${orig ? "Show panel version" : "Show original"}" aria-label="${orig ? "Show panel version" : "Show original"}">${icon("eye")}</button>` : ""}</div>
      <div class="i-head"><h3>${esc(it.name)}</h3>${fixed ? `<span class="chip accent">On ${fixed}</span>` : ""}</div>
      <div class="i-chips"><span class="chip">${icon(info.icon)}${esc(info.label)}</span>${live ? `<span class="chip ok">${icon("refresh")}Live · ${esc(intervalLabel((it.source_refresh.interval_minutes || 60) * 60))}</span>` : ""}${usedRules ? `<span class="chip bad">${icon("bell")}In ${plural(usedRules, "rule", "rules")}</span>` : ""}</div>
      <div></div>
      <div class="i-lists">${inLists.length ? inLists.map(pl => `<span class="chip accent">${esc(pl.name)}</span>`).join("") : '<span class="none">In no playlist</span>'}
        <button type="button" class="btn add a-lists" aria-haspopup="menu" aria-expanded="false">${icon("plus")}Playlist</button></div>
      <div class="i-foot"><button type="button" class="btn tint a-show">${icon("show")}Show</button>${photo ? `<button type="button" class="btn a-split">${icon("split")}Split</button>` : ""}
        <button type="button" class="btn icon a-edit" title="Edit" aria-label="Edit ${esc(it.name)}">${icon("edit")}</button><button type="button" class="btn icon a-del" title="Delete" aria-label="Delete ${esc(it.name)}">${icon("trash")}</button></div>`;
    const ov = c.querySelector(".ov"); if (ov) ov.onclick = () => { if (orig) state.showOriginal.delete(it.id); else state.showOriginal.add(it.id); renderGallery(); };
    const lb = c.querySelector(".a-lists");
    lb.onclick = () => {
      if (openMenu && openMenu.anchor === lb) return closeMenu();
      const changes = new Map();
      showMenu(lb, [...state.playlists.map(pl => ({ label: pl.name, check: pl.design_ids.includes(it.id), meta: String(pl.design_ids.length), run: v => changes.set(pl.id, v) })), ...(state.playlists.length ? ["-"] : []),
        { label: "New playlist with this item", icon: "plus", accent: true, run: () => openPlaylist(null, { items: [it.id], targets: selectedOrder() }) }],
        { title: "In playlists", onClose: () => { if (changes.size) savePlaylistMembership(it, changes); } });
    };
    c.querySelector(".a-show").onclick = () => { if (!state.sel.size) return toast("Tap a screen first."); state.preview = { item: it, split: false }; renderAll(); };
    const sp = c.querySelector(".a-split"); if (sp) sp.onclick = () => { if (state.sel.size < 2 || state.sel.size > 4) return toast(touchFirst() ? "Tap two to four screens to split a photo." : "Select two to four screens (hold ⌘ or Ctrl) to split a photo."); state.preview = { item: it, split: true }; renderAll(); };
    c.querySelector(".a-edit").onclick = () => openItemEditor(it);
    c.querySelector(".a-del").onclick = () => deleteItem(it);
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
