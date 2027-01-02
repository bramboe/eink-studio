import { $, $$, state, esc, enc, plural, icon, typeInfo, typeOf, HOUSINGS, previewV, isFrame, overGroup } from "./state.js";
import { api, toast, json, playlistById } from "./api.js";
import { clock } from "./times.js";
import { BIN_RULE } from "./playlist-times.js";
import { refresh, setPage } from "./navigation.js";
import { openScreenDialog } from "./add-screen.js";
import { openItemEditor } from "./editor.js";
import { openAlbum } from "./album.js";

/* ---------- Where and when ----------
   After a new item is saved (or a photo is uploaded) this step asks the two questions that matter: when
   should it show, and on which screens. Four ways: from now on, for a while, in a playlist, or every day
   at a time (a rule). Waste collection has a fifth: only when a bin goes out. The done state says per screen when it will actually change, with Undo. */

const MODES = [
  { id: "now", label: "From now on", hint: "Replaces what the screens show" },
  { id: "temp", label: "For a while", hint: "Then back to what they showed" },
  { id: "playlist", label: "In a playlist", hint: "Takes turns with other items" },
  { id: "daily", label: "Every day at", hint: "A rule shows it at a set time" },
];
/* A waste item knows when it is needed, so a rule can follow its own dates. */
const BIN = { id: "bin", label: "When a bin goes out", hint: `From ${BIN_RULE.at} the day before until ${BIN_RULE.until}` };
const modes = () => typeOf(place.item) === "waste" ? [BIN, ...MODES] : MODES;
const place = { item: null, mode: "now", ids: new Set(), undo: null };
const dlg = $("#place-dialog");

const chosen = () => state.devices.filter(d => place.ids.has(d.id));
const names = list => list.length <= 2 ? list.map(d => d.name).join(" and ") : `${list.length} screens`;

export function openPlace(item) {
  if (!item) return;
  if (!state.devices.length) { toast("Added to your library. Add a screen to show it."); return; }
  place.item = item; place.mode = modes()[0].id; place.undo = null;
  const sel = state.devices.filter(d => state.sel.has(d.id));
  place.ids = new Set((sel.length ? sel : state.devices.slice(0, 1)).map(d => d.id));
  $("#place-item").textContent = item.name;
  $("#place-thumb").src = `api/designs/${enc(item.id)}/preview?v=${previewV(item)}`;
  $("#place-body").hidden = false; $("#place-done").hidden = true; $("#place-done").replaceChildren();
  $("#place-later").hidden = false; $("#place-status").textContent = "";
  renderModes(); renderExtra(); renderScreensPick(); summary();
  dlg.showModal();
}

function renderModes() {
  const box = $("#place-modes"); box.replaceChildren();
  modes().forEach(m => {
    const b = document.createElement("button"); b.type = "button"; b.className = "place-mode" + (m.id === place.mode ? " on" : "");
    b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(m.id === place.mode)); b.dataset.mode = m.id;
    b.innerHTML = `<b>${esc(m.label)}</b><small>${esc(m.hint)}</small>`;
    b.onclick = () => { place.mode = m.id; renderModes(); renderExtra(); summary(); };
    box.append(b);
  });
}
function field(label, control) { return `<label class="fld"><span class="lbl">${esc(label)}</span>${control}</label>`; }
function renderExtra() {
  const box = $("#place-extra");
  if (place.mode === "temp") box.innerHTML = field("Show it for", '<select class="in" id="place-duration"><option value="hour">One hour</option><option value="manual">Until I return it</option></select>');
  else if (place.mode === "playlist") {
    const opts = state.playlists.map(pl => `<option value="${esc(pl.id)}">${esc(pl.name)} · ${plural(pl.design_ids.length, "item", "items")}</option>`).join("");
    box.innerHTML = field("Playlist", `<select class="in" id="place-playlist">${opts}<option value="">New playlist</option></select>`);
  } else if (place.mode === "daily") box.innerHTML = `<div class="place-inline">${field("At", '<input class="in" type="time" id="place-at" value="07:00" required>')}${field("For", '<select class="in" id="place-for"><option value="600">10 minutes</option><option value="1800" selected>30 minutes</option></select>')}</div>`;
  else box.replaceChildren();
  $$("select,input", box).forEach(c => c.addEventListener("input", summary));
}
function renderScreensPick() {
  const box = $("#place-screens"); box.replaceChildren();
  state.devices.forEach(d => {
    const hs = HOUSINGS[d.case_color] || HOUSINGS.black, on = place.ids.has(d.id);
    const b = document.createElement("button"); b.type = "button"; b.className = "pick-screen" + (on ? " on" : ""); b.setAttribute("aria-pressed", String(on));
    b.innerHTML = `<span class="pick-swatch" style="--h:${hs.h}" aria-hidden="true"></span><span class="grow"><b>${esc(d.name)}</b><small>${esc(d.current_item ? "Now: " + d.current_item.name : "Nothing showing")}</small></span><span class="pick-check" aria-hidden="true">${icon("check")}</span>`;
    b.onclick = () => { if (place.ids.has(d.id)) place.ids.delete(d.id); else place.ids.add(d.id); renderScreensPick(); summary(); };
    box.append(b);
  });
  $("#place-all").textContent = place.ids.size === state.devices.length ? "None" : "All screens";
}
$("#place-all").onclick = () => { place.ids = place.ids.size === state.devices.length ? new Set() : new Set(state.devices.map(d => d.id)); renderScreensPick(); summary(); };

function summary() {
  const list = chosen(), who = names(list), item = `“${place.item.name}”`, go = $("#place-go");
  let text = "", label = "Show it", ok = list.length > 0;
  if (place.mode === "now") text = `${who} ${list.length === 1 ? "shows" : "show"} ${item} from now on.`;
  else if (place.mode === "temp") text = `${who} ${list.length === 1 ? "shows" : "show"} ${item} ${$("#place-duration")?.value === "manual" ? "until you return it" : "for an hour"}, then ${list.length === 1 ? "goes" : "go"} back.`;
  else if (place.mode === "playlist") {
    const pl = playlistById($("#place-playlist")?.value);
    text = `${item} joins ${pl ? pl.name : "a new playlist"}${list.length ? `, playing on ${who}` : ""}.`; label = "Add to playlist"; ok = true;
  } else if (place.mode === "bin") {
    text = `${who} ${list.length === 1 ? "shows" : "show"} ${item} only when a bin goes out, and then ${list.length === 1 ? "goes" : "go"} back.`; label = "Save rule";
  } else {
    const at = $("#place-at")?.value || "07:00", mins = Number($("#place-for")?.value || 1800) / 60;
    text = `Every day at ${at}, ${who} ${list.length === 1 ? "shows" : "show"} ${item} for ${mins} minutes.`; label = "Save rule";
  }
  if (!list.length && place.mode !== "playlist") text = "Choose at least one screen.";
  $("#place-summary").textContent = text; go.textContent = label; go.disabled = !ok;
}

const post = (path, body) => api(path, json("POST", body));
$("#place-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (!$("#place-done").hidden) { dlg.close(); return; }
  const list = chosen(), item = place.item, ids = list.map(d => d.id);
  $("#place-status").textContent = "Saving…"; $("#place-go").disabled = true;
  try {
    let done;
    if (place.mode === "now") {
      const r = await post("devices/assign", { device_ids: ids, assignment: overGroup(list, { type: "item", item_id: item.id }, item), offer_undo: true });
      done = { lead: `“${item.name}” is on its way.`, undo: () => post("devices/assign/undo/" + enc(r.undo), {}) };
    } else if (place.mode === "temp") {
      const duration = $("#place-duration").value;
      for (const d of list) await post(`devices/${enc(d.id)}/playback`, { action: "temporary", item_id: item.id, duration });
      done = { lead: `“${item.name}” is on its way, ${duration === "manual" ? "until you return it" : "for an hour"}.`, undo: async () => { for (const d of list) await post(`devices/${enc(d.id)}/playback`, { action: "return" }); } };
    } else if (place.mode === "playlist") {
      let pl = playlistById($("#place-playlist").value), created = false;
      const before = pl ? { ...pl, design_ids: [...pl.design_ids] } : null;
      if (pl) await api(`playlists/${enc(pl.id)}`, json("PUT", { ...pl, design_ids: [...new Set([...pl.design_ids, item.id])] }));
      else { pl = await post("playlists", { name: `${item.name} and more`, interval_seconds: 3600, design_ids: [item.id], target_device_ids: [], quiet_start: null, quiet_end: null, enabled: true }); created = true; }
      let undoAssign = null;
      if (ids.length) { const r = await post("devices/assign", { device_ids: ids, assignment: overGroup(list, { type: "playlist", playlist_id: pl.id }), offer_undo: true }); undoAssign = r.undo; }
      done = { lead: `“${item.name}” is in ${pl.name}.`, undo: async () => {
        if (undoAssign) await post("devices/assign/undo/" + enc(undoAssign), {});
        if (created) await api(`playlists/${enc(pl.id)}`, { method: "DELETE" });
        else if (before && !before.design_ids.includes(item.id)) await api(`playlists/${enc(pl.id)}`, json("PUT", before));
      } };
    } else if (place.mode === "bin") {
      const rule = await post("rules", { name: `${item.name} when a bin goes out`.slice(0, 80), design_id: item.id, trigger: BIN_RULE, target_device_ids: ids, example: false, enabled: true });
      done = { lead: `From ${BIN_RULE.at} the day before a collection until ${BIN_RULE.until}. The rule is on.`, rule: true, undo: () => api(`rules/${enc(rule.id)}`, { method: "DELETE" }) };
    } else {
      const at = $("#place-at").value || "07:00";
      const rule = await post("rules", { name: `${item.name} at ${at}`, design_id: item.id, trigger: { type: "time", at }, target_device_ids: ids, duration: Number($("#place-for").value), quiet_start: null, quiet_end: null, example: false, enabled: true });
      done = { lead: `Every day at ${at}. The rule is on.`, rule: true, undo: () => api(`rules/${enc(rule.id)}`, { method: "DELETE" }) };
    }
    await refresh("devices", "playlists", "rules");
    showDone(done, list);
  } catch (error) { $("#place-status").textContent = error.message; $("#place-go").disabled = false; }
});

function showDone(done, list) {
  const box = $("#place-done");
  const fresh = state.devices.filter(d => list.some(x => x.id === d.id));
  const rows = done.rule ? "" : fresh.map(d => {
    const when = !isFrame(d) ? "Showing it now" : d.firmware?.mode === "stock" ? "Ready to send. Open this screen to put it on the frame" : d.next_checkin ? `Changes at its next check-in, around ${clock(d.next_checkin)}` : "Changes at its next check-in";
    return `<li><span class="done-dot" aria-hidden="true">${icon("check")}</span><span class="grow"><b>${esc(d.name)}</b><small>${esc(when)}</small></span></li>`;
  }).join("");
  box.innerHTML = `<div class="done-head"><span class="done-big" aria-hidden="true">${icon("check")}</span><div><h3>${esc(done.lead)}</h3><p class="hint">${done.rule ? "You can change it on the Rules page." : fresh.some(d => d.firmware?.mode === "stock") ? "A PicPak with its own firmware needs a press on its button to receive this." : "Screens wake up on their own to save battery."}</p></div></div>${rows ? `<ul class="done-list">${rows}</ul>` : ""}<div class="done-actions"><button type="button" class="btn" id="place-undo">Undo</button></div>`;
  $("#place-undo").onclick = async () => {
    try { await done.undo(); await refresh("devices", "playlists", "rules"); toast("Change undone."); dlg.close(); } catch (error) { toast(error.message); }
  };
  $("#place-body").hidden = true; box.hidden = false; $("#place-later").hidden = true; $("#place-status").textContent = "";
  $("#place-go").textContent = "Done"; $("#place-go").disabled = false;
}
$$("[data-place-close]").forEach(b => b.addEventListener("click", () => dlg.close()));
dlg.addEventListener("close", () => { const back = state.returnTo; state.returnTo = null; if (back) setPage(back); });

/* ---------- Add content page ---------- */
const HA_CARDS = { agenda: "Your calendar, today and next", weather: "Rain in the next two hours, the day or the week", reminders: "A to-do or shopping list", weekly_menu: "What you eat this week", sensor: "Any value, like the outside temperature", rooms: "How warm it is in every room" };
export function renderHaCards(types) {
  const box = $("#ha-cards"); box.replaceChildren();
  types.forEach(t => {
    const info = typeInfo(t), b = document.createElement("button"); b.type = "button"; b.className = "card ha-card";
    b.innerHTML = `<span class="ic" data-tone="${info.tone}">${icon(info.icon)}</span><span><b>${esc(info.label)}</b><small>${esc(HA_CARDS[t] || info.sub || "")}</small></span>`;
    b.onclick = () => openItemEditor(null, t); box.append(b);
  });
  $("#add-ha").hidden = !types.length;
}
export const HA_CARD_TYPES = Object.keys(HA_CARDS);

/* The screen notes in the vault, each ready to add. With none, or no vault, the general tile says what to do. */
const NOTE_CARDS = { week: ["cal", "The whole week"], today: ["cal", "What is on today"], list: ["checks", "A list"], note: ["type", "A page"] };
export async function renderVaultCards() {
  let notes = [];
  try { if ((await api("sources/obsidian/status")).connected) notes = await api("sources/obsidian/screens"); } catch (_) { /* the tile stays */ }
  $("#vault-cards").replaceChildren(...notes.map(note => {
    const [picture, sub] = NOTE_CARDS[note.layout] || NOTE_CARDS.note, b = document.createElement("button"); b.type = "button"; b.className = "card ha-card";
    b.innerHTML = `<span class="ic" data-tone="blue">${icon(picture)}</span><span><b>${esc(note.title)}</b><small>${esc(sub)}</small></span>`;
    b.onclick = () => openItemEditor(null, "obsidian", note.path); return b;
  }));
  $("#add-vault").hidden = !notes.length;
  const tile = $('#create-tiles [data-type="obsidian"]'); if (tile) tile.hidden = !!notes.length;
}
$("#settings-dialog").addEventListener("close", () => { if (state.page === "add") renderVaultCards(); });

/* Phone: the + in the tab bar opens a short sheet with the same choices. */
const sheet = $("#add-sheet");
function sheetRow(iconId, title, sub, run, tone = "ink") {
  const b = document.createElement("button"); b.type = "button"; b.className = "sheet-row";
  b.innerHTML = `<span class="ic" data-tone="${tone}">${icon(iconId)}</span><span class="grow"><b>${esc(title)}</b><small>${esc(sub)}</small></span>${icon("right")}`;
  b.onclick = () => { sheet.close(); run(); }; return b;
}
$$("[data-sheet=add]").forEach(b => b.addEventListener("click", () => {
  const list = $("#add-sheet-list"); list.replaceChildren(
    sheetRow("image", "From your photos", "Pick a photo", () => $("#quick-upload").click(), "green"),
    sheetRow("camera", "Take a photo", "Straight to a screen", () => $("#camera-upload").click(), "green"),
    sheetRow("image", "iCloud shared album", "Shows its photos in turn", () => openAlbum(), "green"),
    sheetRow("grid", "Make something", "Text, drawing, agenda and more", () => setPage("add"), "yellow"),
    sheetRow("show", "Add a screen", "Nearby, new kit or simulated", () => openScreenDialog(), "blue"),
  );
  sheet.showModal();
}));
sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); });
