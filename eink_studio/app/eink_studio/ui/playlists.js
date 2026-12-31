import { $, state, esc, icon, plural, enc, HOUSINGS, setField, $$, previewV, isFrame } from "./state.js";
import { intervalLabel, designById, toast, api, json, playlistById } from "./api.js";
import { refresh, setView } from "./navigation.js";
import { DAYS, ALL, WHEN, whenOf, presetOf, dayParts, clock, canBeEmpty, settingsLabel, STARTERS, starter } from "./playlist-times.js";
import {showMenu} from "./menu.js";
import { openItemEditor } from "./editor.js";
import {renderAll, setPage} from "./navigation.js";
import { undoToast } from "./on-screen.js";
import { askToClose, mayDrop } from "./unsaved.js";

/* ---------- playlists ---------- */
function renderPlaylists() {
  const box = $("#library-playlists"), q = $("#search").value.trim().toLowerCase(); box.replaceChildren();
  state.playlists.filter(pl => !q || pl.name.toLowerCase().includes(q)).forEach(pl => {
    const screens = state.devices.filter(d => (pl.target_device_ids || []).includes(d.id));
    const c = document.createElement("article"); c.className = "card pl" + (pl.enabled ? "" : " off");
    c.innerHTML = `<div class="pl-head"><h3>${esc(pl.name)}</h3><span class="chip ${pl.enabled ? "ok" : ""}">${icon(pl.enabled ? "play" : "pause")}${pl.enabled ? "Playing" : "Paused"}</span></div>
      <div class="pl-meta"><span>${plural(pl.design_ids.length, "item", "items")}</span><span>·</span><span>Changes ${esc(intervalLabel(pl.interval_seconds))}${pl.order === "shuffled" ? ", shuffled" : ""}</span><span>·</span><span>${screens.length ? esc(screens.map(d => d.name).join(", ")) : "No screens"}</span>${pl.quiet_start && pl.quiet_end ? `<span>·</span><span>Quiet ${esc(pl.quiet_start)}–${esc(pl.quiet_end)}</span>` : ""}</div>
      <div class="strip"></div>
      <div class="panel-actions targets"></div><div class="pl-foot"><button class="btn tint a-edit">Edit</button><button class="btn more" aria-label="Playlist actions">⋯</button></div>`;
    for(const d of screens){const b=document.createElement("button");b.className="chip";b.textContent=d.name;b.onclick=()=>{state.sel=new Set([d.id]);setPage("home");renderAll();$("#on-screen").scrollIntoView({block:"nearest"});};$(".targets",c).append(b);}
    const strip = c.querySelector(".strip");
    pl.design_ids.forEach((id, i) => { const d = designById(id); if (!d) return; const s = document.createElement("div"); s.className = "st"; s.innerHTML = `<img alt="" loading="lazy" src="api/designs/${enc(id)}/preview?v=${previewV(d)}"><span class="ord">${i + 1}</span><span class="n">${esc(d.name)}</span>${pl.item_settings?.[id] ? `<span class="w">${esc(settingsLabel(pl.item_settings[id]))}</span>` : ""}`; strip.append(s); });
    if (!strip.children.length) strip.outerHTML = '<p class="pl-empty">This playlist is empty.</p>';
    $(".a-edit",c).onclick=()=>openPlaylist(pl);
    const more=$(".more",c);
    more.onclick=()=>showMenu(more,[
      {label:pl.enabled?"Pause everywhere":"Resume everywhere",run:()=>change("PUT",{...pl,enabled:!pl.enabled})},
      {label:"Duplicate",run:()=>change("POST",{...pl,name:pl.name.slice(0,73)+" (copy)",target_device_ids:[]})},
      {label:"Delete",run:async()=>{
        const on=screens.length?` ${screens.length===1?screens[0].name+" keeps":screens.length+" screens keep"} the last image until you choose something else.`:"";
        if(!confirm(`Delete playlist “${pl.name}”? Its items stay in your library.${on}`)||!await change("DELETE"))return;
        undoToast("Playlist deleted.",async()=>{await api(`playlists/${pl.id}/undo-delete`,{method:"POST"});await refresh("playlists","devices");});
      }}]);
    async function change(method,data){try{await api("playlists"+(method==="POST"?"":"/"+pl.id),json(method,data));await refresh("playlists","devices");return true;}catch(e){toast(e.message);return false;}}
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
let afterSave = null, browse = false;
/* ---------- the editor ---------- */
const INTERVALS = [60, 300, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400];
const spell = s => intervalLabel(s).replace(/^every /, "").replace("daily", "1 day");
// The playlist being edited: chosen items in order, and what differs per item.
let draft = { ids: [], own: {}, open: null, day: 0 };
const today = () => (new Date().getDay() + 6) % 7;
function fillIntervals(select, value, first) {
  const all = [...new Set([...INTERVALS, ...(value ? [value] : [])])].sort((a, b) => a - b);
  select.replaceChildren(...(first ? [new Option(first, "")] : []), ...all.map(s => new Option(spell(s), String(s))));
  setField(select, value ? String(value) : first ? "" : "3600");
}
function fillForm(pl) {
  setField($("#playlist-name"), pl.name); fillIntervals($("#playlist-interval"), pl.interval_seconds || 3600);
  setField($("#playlist-order"), pl.order || "listed");
  setField($("#playlist-quiet-start"), pl.quiet_start || ""); setField($("#playlist-quiet-end"), pl.quiet_end || "");
  draft = { ids: (pl.design_ids || []).filter(designById), own: structuredClone(pl.item_settings || {}), open: null, day: today() };
  renderDraft();
}
function openPlaylist(pl = null, preset = {}) {
  afterSave = preset.onSaved || null;
  setField($("#playlist-id"), pl?.id || ""); $("#playlist-title").textContent = pl ? "Edit playlist" : "New playlist";
  fillForm(pl || { name: `Playlist ${state.playlists.length + 1}`, design_ids: preset.items });
  $("#playlist-missing").hidden = true; $("#playlist-status").textContent = "";
  showLibrary(false); renderStarters(!pl && !preset.items?.length); renderCheckin(pl);
  $("#playlist-dialog").showModal(); opened = JSON.stringify(readPlaylist());
}
/* What the form says now, as the app saves it. */
function readPlaylist() {
  const existing = playlistById($("#playlist-id").value);
  return { name: $("#playlist-name").value.trim(), interval_seconds: Number($("#playlist-interval").value), order: $("#playlist-order").value, design_ids: draft.ids, item_settings: draft.own, target_device_ids: existing?.target_device_ids || [], quiet_start: $("#playlist-quiet-start").value || null, quiet_end: $("#playlist-quiet-end").value || null, enabled: existing ? existing.enabled : true };
}
let opened = "";
$("#playlist-dialog").addEventListener("cancel", e => { if (e.target === e.currentTarget && !mayDrop(JSON.stringify(readPlaylist()) !== opened)) e.preventDefault(); });
function renderStarters(show) {
  const box = $("#playlist-starters"); box.hidden = !show; if (!show) return;
  $(".pl-starters", box).replaceChildren(...STARTERS.map(s => {
    const made = starter(s.id, state.designs), b = document.createElement("button"); b.type = "button"; b.className = "pl-starter"; b.disabled = !made.design_ids.length;
    b.innerHTML = `<strong>${esc(s.name)}</strong><small>${esc(made.design_ids.length ? s.text : "Add " + made.missing.join(", ") + " to your library first")}</small>`;
    b.onclick = () => {
      fillForm(made); const note = $("#playlist-missing"); note.hidden = !made.missing.length;
      note.textContent = `Your library has no ${made.missing.map(m => m.replace(/^an? /, "")).join(" or ")} yet. Add it there, then put it in this playlist.`;
    };
    return b;
  }));
}
/* A frame sleeps between its check-ins, so a shorter time than that does nothing. */
function renderCheckin(pl) {
  const own = state.devices.filter(d => (pl?.target_device_ids || []).includes(d.id) && isFrame(d)), frames = own.length ? own : state.devices.filter(isFrame);
  const most = Math.max(0, ...frames.map(d => d.settings?.checkin_minutes || 0)), note = $("#playlist-checkin");
  note.hidden = !most; note.dataset.seconds = most * 60;
  note.textContent = `${frames.length === 1 ? "Your frame checks" : "Your frames check"} in every ${spell(most * 60)}, and just after a change of the playlist. A time per item shorter than ${spell(most * 60)} has no use.`;
}
function renderDraft(focus) {
  const box = $("#playlist-items"); box.replaceChildren(...draft.ids.map(itemRow));
  $("#playlist-none").hidden = !!draft.ids.length;
  renderFound(); renderDay();
  if (focus) $(focus, box)?.focus();
}
function move(id, to) {
  const from = draft.ids.indexOf(id); to = Math.max(0, Math.min(draft.ids.length - 1, to)); if (from === to) return;
  draft.ids.splice(from, 1); draft.ids.splice(to, 0, id);
  $("#playlist-moved").textContent = `${designById(id)?.name || "Item"} is now number ${to + 1} of ${draft.ids.length}.`;
}
function itemRow(id) {
  const item = designById(id), own = draft.own[id] || {}, open = draft.open === id;
  const row = document.createElement("div"); row.className = "choice pl-item" + (open ? " open" : ""); row.dataset.id = id; row.setAttribute("role", "listitem");
  row.innerHTML = `<div class="pl-row"><button type="button" class="pl-grip" aria-label="Move ${esc(item.name)}. Drag, or use the up and down arrow keys"><i aria-hidden="true"></i></button>
    <button type="button" class="pl-open" aria-expanded="${open}"><img alt="" loading="lazy" src="api/designs/${enc(id)}/preview?v=${previewV(item)}"><span class="t"><b>${esc(item.name)}</b><small>${esc(settingsLabel(own))}</small></span><svg class="i"><use href="#i-chev"/></svg></button>
    <button type="button" class="btn icon pl-edit" aria-label="Edit ${esc(item.name)}" title="Edit item">${icon("edit")}</button>
    <button type="button" class="btn icon pl-out" aria-label="Take ${esc(item.name)} out of the playlist">${icon("x")}</button></div>`;
  $(".pl-open", row).onclick = () => { draft.open = open ? null : id; renderDraft(`[data-id="${id}"] .pl-open`); };
  $(".pl-edit", row).onclick = () => editItem(id);
  $(".pl-out", row).onclick = () => { draft.ids = draft.ids.filter(x => x !== id); delete draft.own[id]; renderDraft(); $("#playlist-add").focus(); };
  const grip = $(".pl-grip", row);
  grip.onkeydown = e => {
    const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (!by) return;
    e.preventDefault(); move(id, draft.ids.indexOf(id) + by); renderDraft(`[data-id="${id}"] .pl-grip`);
  };
  grip.onpointerdown = e => {
    if (e.button) return;
    e.preventDefault(); grip.setPointerCapture(e.pointerId); row.classList.add("dragging");
    const box = row.parentElement, body = row.closest(".sheet-body");
    grip.onpointermove = m => {
      const edge = body.getBoundingClientRect();
      if (m.clientY < edge.top + 40) body.scrollTop -= 12; else if (m.clientY > edge.bottom - 40) body.scrollTop += 12;
      const before = [...box.children].find(r => { if (r === row) return false; const b = r.getBoundingClientRect(); return m.clientY < b.top + b.height / 2; });
      // Moving the row in the page would drop the pointer, so its neighbours move around it.
      if (before) { while (row.nextElementSibling !== before) { if (row.compareDocumentPosition(before) & Node.DOCUMENT_POSITION_FOLLOWING) row.before(row.nextElementSibling); else row.after(row.previousElementSibling); } }
      else while (row.nextElementSibling) row.before(row.nextElementSibling);
    };
    grip.onpointerup = grip.onpointercancel = () => {
      grip.onpointermove = grip.onpointerup = grip.onpointercancel = null; row.classList.remove("dragging");
      move(id, [...box.children].indexOf(row)); renderDraft(`[data-id="${id}"] .pl-grip`);
    };
  };
  if (open) row.append(itemOptions(id, item));
  return row;
}
/* The item editor opens over this window, which keeps what you changed in the playlist. */
function editItem(id) {
  $("#editor").addEventListener("close", async () => {
    await refresh("designs").catch(() => {}); // how a photo looks may have changed
    if ($("#playlist-dialog").open) renderDraft(`[data-id="${id}"] .pl-edit`);
  }, { once: true });
  openItemEditor(designById(id));
}
function itemOptions(id, item) {
  const own = draft.own[id] || {}, preset = draft.custom === id ? "custom" : presetOf(own.when), box = document.createElement("div"); box.className = "pl-options";
  box.innerHTML = `<div class="form-grid"><label class="fld"><span class="lbl">Show</span><select class="in" data-when>${Object.entries(WHEN).map(([k, w]) => `<option value="${k}"${k === preset ? " selected" : ""}>${esc(w.label + (w.hint ? " · " + w.hint : ""))}</option>`).join("")}</select></label>
      <label class="fld"><span class="lbl">Stays for</span><select class="in" data-stay></select></label></div>
    ${preset === "custom" ? `<div class="toggles pl-days" role="group" aria-label="Days">${DAYS.map((d, i) => `<label class="tg"><input type="checkbox" value="${i}"${(own.when?.days || ALL).includes(i) ? " checked" : ""}>${d}</label>`).join("")}</div>
      <div class="quiet-hours"><label class="fld"><span class="lbl">From</span><input class="in" type="time" data-from value="${esc(own.when?.from || "")}"></label><label class="fld"><span class="lbl">To</span><input class="in" type="time" data-to value="${esc(own.when?.to || "")}"></label></div><p class="hint">Leave the times empty for the whole day.</p>` : ""}
    ${canBeEmpty(item) ? `<label class="check"><input type="checkbox" data-skip${own.skip_empty ? " checked" : ""}>Skip while there is nothing on it</label>` : ""}`;
  fillIntervals($("[data-stay]", box), own.seconds, "As the playlist");
  const set = change => {
    const next = { ...draft.own[id], ...change };
    for (const k of Object.keys(next)) if (!next[k]) delete next[k];
    draft.own[id] = next; $(`[data-id="${id}"] .pl-open small`).textContent = settingsLabel(next); renderDay();
  };
  $("[data-when]", box).onchange = e => {
    const custom = e.target.value === "custom"; draft.custom = custom ? id : null;
    set({ when: custom ? own.when || { days: ALL, from: null, to: null } : whenOf(e.target.value) });
    renderDraft(`[data-id="${id}"] .pl-options .sel-btn`);
  };
  $("[data-stay]", box).onchange = e => set({ seconds: Number(e.target.value) || null });
  if ($("[data-skip]", box)) $("[data-skip]", box).onchange = e => set({ skip_empty: e.target.checked });
  const custom = () => set({ when: { days: $$(".pl-days input:checked", box).map(i => Number(i.value)), from: $("[data-from]", box).value || null, to: $("[data-to]", box).value || null } });
  $$(".pl-days input, [data-from], [data-to]", box).forEach(i => i.addEventListener("change", custom));
  return box;
}

function showLibrary(on) { $("#playlist-library").hidden = !on; $("#playlist-add").setAttribute("aria-expanded", String(on)); setField($("#playlist-find"), ""); renderFound(); }
$("#playlist-add").onclick = () => showLibrary($("#playlist-library").hidden);
$("#playlist-find").oninput = renderFound;
$("#playlist-find").onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };
function renderFound() {
  const q = $("#playlist-find").value.trim().toLowerCase(), left = state.designs.filter(d => !draft.ids.includes(d.id)), found = left.filter(d => !q || d.name.toLowerCase().includes(q));
  const box = $(".pl-found");
  box.replaceChildren(...found.map(d => {
    const b = document.createElement("button"); b.type = "button"; b.className = "choice"; b.setAttribute("aria-label", "Add " + d.name);
    b.innerHTML = `<img alt="" loading="lazy" src="api/designs/${enc(d.id)}/preview?v=${previewV(d)}"><span class="t">${esc(d.name)}</span>${icon("plus")}`;
    b.onclick = () => {
      const next = b.nextElementSibling || b.previousElementSibling, focus = next?.getAttribute("aria-label");
      draft.ids.push(d.id); if (canBeEmpty(d)) draft.own[d.id] = { skip_empty: true };
      renderDraft(); ([...box.children].find(x => x.getAttribute("aria-label") === focus) || $("#playlist-add")).focus();
    };
    return b;
  }));
  if (!found.length) box.innerHTML = `<p class="hint">${!state.designs.length ? "Your library is empty. Add items there first." : left.length ? "No item with that name." : "Everything in your library is in this playlist."}</p>`;
}

/* What plays when: the chosen day in parts, with the items that take turns in each. */
function renderDay() {
  const box = $("#playlist-day"); box.hidden = !draft.ids.length; if (!draft.ids.length) return;
  $(".seg", box).replaceChildren(...DAYS.map((name, i) => {
    const b = document.createElement("button"); b.type = "button"; b.textContent = name; b.classList.toggle("on", i === draft.day); b.setAttribute("aria-pressed", String(i === draft.day));
    if (i === today()) b.title = "Today";
    b.onclick = () => { draft.day = i; renderDay(); $$(".seg button", box)[i].focus(); }; return b;
  }));
  const quiet = { from: $("#playlist-quiet-start").value, to: $("#playlist-quiet-end").value }, parts = dayParts(draft.ids, draft.own, draft.day, quiet);
  const shuffled = $("#playlist-order").value === "shuffled", names = ids => ids.map(id => designById(id)?.name || "Item");
  $(".pl-parts", box).replaceChildren(...parts.map(p => {
    const li = document.createElement("li"); li.className = p.quiet ? "quiet" : p.items.length ? "" : "gap";
    const list = names(p.items), text = p.quiet ? "Quiet hours" : !list.length ? "Nothing planned: the last image stays" : list.slice(0, 4).join(", ") + (list.length > 4 ? ` and ${list.length - 4} more` : "");
    li.innerHTML = `<span class="pl-time">${clock(p.from)}–${clock(p.to)}</span><span class="grow"><b>${esc(text)}</b>${p.items.length > 1 ? `<small>${shuffled ? "shuffled" : "in turn"}</small>` : ""}</span>`;
    return li;
  }));
  const every = ALL.flatMap(day => dayParts(draft.ids, draft.own, day, quiet).map(p => ({ ...p, day }))), gaps = every.filter(p => !p.quiet && !p.items.length);
  const maybe = every.some(p => p.items.length && p.items.every(id => draft.own[id]?.skip_empty));
  const days = [...new Set(gaps.map(g => g.day))];
  $("#playlist-gap").textContent = gaps.length ? `${days.length === 7 ? "Every day has" : days.map(d => DAYS[d]).join(", ") + (days.length > 1 ? " have" : " has")} hours without an item. Set one item to Always to fill them, or leave the last image on.`
    : maybe ? "When everything planned at a time is empty, the last image stays." : "";
}
["#playlist-order", "#playlist-quiet-start", "#playlist-quiet-end"].forEach(s => $(s).addEventListener("change", renderDay));
$$(".close-playlist").forEach(el => el.addEventListener("click", () => askToClose($("#playlist-dialog"))));
$("#browse-library").onclick = () => { browse = true; const form = $("#playlist-form"); if (form.reportValidity()) form.requestSubmit(); else browse = false; };
$("#playlist-form").addEventListener("submit", async e => {
  e.preventDefault(); const toLibrary = browse; browse = false; const id = $("#playlist-id").value;
  if (!draft.ids.length) { $("#playlist-status").textContent = "Add one or more items first."; return; }
  const body = readPlaylist();
  if (!body.quiet_start !== !body.quiet_end) { $("#playlist-status").textContent = "Fill in both quiet hours, or leave both empty."; $(body.quiet_start ? "#playlist-quiet-end" : "#playlist-quiet-start").focus(); return; }
  try { const saved=await api(`playlists${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("playlists", "devices"); $("#playlist-dialog").close(); if(afterSave){const run=afterSave;afterSave=null;await run(saved);}else if(toLibrary){state.libraryPlaylist=saved.id;setPage("library");renderAll();}else setPage("playlists"); toast("Playlist saved."); }
  catch (error) { $("#playlist-status").textContent = error.message; }
});

export { renderPlaylists, openPlaylist, screenToggles };
