import { showItemUse } from "./insights.js";
import { ago, itemTrouble, state, plural, $, $$, esc, setField, typeInfo, enc, isPhoto, usualShape, panelOf, hasPicPak, hasOtherPanel, itemScreen, shapeOf, splitShape, splitShapes, splitOf, splitLooks, gapShare } from "./state.js";
import { api, json, toast, designById, photoFile } from "./api.js";
import { openMenu, closeMenu, trackMenu } from "./menu.js";
import { openSources, refresh, renderAll } from "./navigation.js";
import { haMode, HA_ONLY } from "./library.js";
import { setupDrawing, setDrawFull, exportDrawing } from "./drawing.js";
import { openPlace } from "./add-content.js";
import { showAlbum, saveAlbum, onNextPhoto } from "./album.js";
import { roomsField } from "./rooms-field.js";

/* ---------- item editor ----------
   UX principle: never start with an empty canvas. A new item opens with real data where we
   have it (the most useful sensor, your first calendar, your shopping list) and with a sample
   otherwise, so the panel preview always shows something you can react to. */
const CHOICES = { weight: ["regular", "bold"], scale: ["S", "M", "L"], header_case: ["upper", "as typed"], size: ["S", "M", "L", "XL"], alignment: ["left", "center", "right"], show: ["today", "3 days", "week"], period: ["2 hours", "3 hours", "day", "week"], layout: ["side", "stacked"], split: ["even", "first", "second"],  highlight_today: ["true", "false"], count: ["nights", "days"], cheap_hours: ["1", "2", "3", "4", "6"], alert: ["auto", "false", "true"], show_max: ["3", "4", "5", "6", "7", "8"] };
const CHOICE_LABELS = { today: "Next 24 hours", "2 hours": "Rain, next 2 hours", "3 hours": "Next 3 hours", side: "Side by side", stacked: "Above each other", even: "Equal", first: "First item larger", second: "Second item larger", regular: "Regular", bold: "Bold", S: "Small", M: "Medium", L: "Large", XL: "Extra large", upper: "UPPERCASE", "as typed": "As typed", auto: "Automatic", false: "No", true: "Yes", "Home Assistant todo": "Home Assistant to-do list", "Home Assistant calendar": "Home Assistant calendar", manual: "Type it myself", "ICS feed": "Calendar feed (ICS)", Obsidian: "Note in Obsidian" };
const RAIN = "2 hours"; // the weather period that comes from the rain radar; the others need a weather service
const FEED_TYPES = ["agenda", "waste"]; // filled from a calendar: from Home Assistant, a feed, or typed
const HA_CALENDAR = "Home Assistant calendar", ICS_FEED = "ICS feed", VAULT = "Obsidian";
/* Where an agenda gets its events. Standalone has no Home Assistant, but a calendar feed works everywhere. */
const choicesFor = key => key === "period" && !haMode() ? [RAIN] : key !== "source" ? CHOICES[key] : FEED_TYPES.includes(state.editorTemplate) ? [...(haMode() ? [HA_CALENDAR] : []), ICS_FEED, "manual"]
  : ["manual", ...(haMode() ? ["Home Assistant todo", HA_CALENDAR] : []), VAULT];
const ENTITY_FIELDS = { entity_id: "sensor", calendar_entity_id: "calendar", todo_entity_id: "todo", weather_entity_id: "weather", obsidian_note: "obsidian" };
const ENTITY_LABELS = { sensor: "Sensor", calendar: "Calendar", todo: "To-do list", weather: "Weather service", obsidian: "Screen note", room: "Sensor", outdoor: "Sensor" };
const LIVE_FIELDS = { sensor: ["value", "unit"], agenda: ["events"], waste: ["events"], reminders: ["items"] };
// What the source fills in for a weather item: it has no field of its own in the form.
const PRICE_VALUES = ["prices", "day", "currency"];
const WEATHER_VALUES = ["forecast", "temperature", "condition", "gust", "rain"];
const ROOM_VALUES = ["readings", "unit"];
/* A new countdown and waste item start with dates that are still to come. */
function dateSample(type) {
  const day = n => { const d = new Date(); d.setDate(d.getDate() + n); return d; }, short = d => `${d.getDate()}-${d.getMonth() + 1}`;
  if (type === "countdown") { const d = day(5); return { until: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` }; }
  return type === "waste" ? { events: [[1, "Paper"], [4, "Garden waste"], [8, "Plastic"], [15, "General waste"]].map(([n, what]) => `${short(day(n))} ${what}`).join("\n") } : {};
}
const FIELD_HINTS = { people: "One per line, day first: Emma 12-03-2018. Without a year the age is left out.", events: "One per line, day first: 5-1 Paper. Without a year it is every year." };
// Items that can be part of a combination.
const comboParts = () => state.designs.filter(d => d.template !== "combo" && d.id !== state.edit?.id);
const prettyChoice = v => CHOICE_LABELS[v] || (v.charAt(0).toUpperCase() + v.slice(1)).replace(/-/g, " / ");
const editor = { extra: {}, nameTouched: false, entityNames: {}, previewSeq: 0, shape: "landscape", crop: {}, mat: null, dirty: false, feed: null, place: null, opened: 0 }; // place: is there a location for the rain? null: not known yet

const noPrices = "No sensor in Home Assistant lists the prices per hour. Integrations that do: Nord Pool, ENTSO-e, EPEX Spot, Frank Energie and Zonneplan.";
const noRooms = "No room in Home Assistant has a temperature sensor yet. Give your sensors a room there, or add them here yourself.";
async function loadEntities(domain) {
  state.ha = state.ha || {};
  if (["room", "outdoor"].includes(domain)) {
    if (!state.ha.rooms) { state.ha.rooms = api("home-assistant/rooms"); state.ha.rooms.catch(() => { delete state.ha.rooms; }); }
    const found = await state.ha.rooms;
    return domain === "room" ? found.rooms : [{ entity_id: "", name: "Not on the screen", value: "", unit: "", area: "" }, ...found.outdoor];
  }
  if (domain === "obsidian") return loadNotes(); // asked again each time: notes come and go
  if (!state.ha[domain]) {
    state.ha[domain] = domain === "sensor"
      ? api("home-assistant/sensors")
      : api(`home-assistant/entities?domain=${domain}`).then(list => list.map(e => ({ entity_id: e.entity_id, name: e.name, state: e.state, value: domain === "todo" && /^\d+$/.test(e.state) ? plural(Number(e.state), "open item", "open items") : "", unit: "", area: "", score: 0 })));
    state.ha[domain].catch(() => { delete state.ha[domain]; });
  }
  return state.ha[domain];
}
/* What this item can follow: electricity prices need a sensor that lists them. */
const choicesIn = async domain => (await loadEntities(domain)).filter(e => state.editorTemplate !== "prices" || e.prices);
/* The notes in the vault that describe a screen, as the picker shows them. */
const LAYOUT_NAMES = { week: "Week", today: "Today", list: "List", note: "Page" };
const loadNotes = () => api("sources/obsidian/sync", { method: "POST" }).catch(() => {}).then(() => api("sources/obsidian/screens")).then(list => list.filter(n => isNote() || n.layout === "week").map(n => ({ entity_id: n.path, name: n.title, value: LAYOUT_NAMES[n.layout] || "", unit: "", area: "", score: 0 })));
/* A new Obsidian item starts with the chosen screen note, or the first one of the vault. A weekly menu starts with the first week. */
async function firstNote(path) {
  const status = $("#item-status"); status.textContent = "";
  try {
    const { connected } = await api("sources/obsidian/status");
    if (!connected) {
      status.textContent = "Connect your Obsidian vault first. ";
      const b = document.createElement("button"); b.type = "button"; b.className = "btn text"; b.textContent = "Open Settings"; b.onclick = () => openSources(); status.append(b); return;
    }
    const notes = await loadNotes(), note = notes.find(n => n.entity_id === path) || notes[0], fld = $('#item-fields [data-entity-key="obsidian_note"]');
    if (!fld || fld.hidden || !$("#editor").open) return;
    if (!note) { status.textContent = noNotes(); return; }
    await pickEntity("obsidian", note, fld.querySelector("input"), fld.querySelector("button"), true);
  } catch (error) { status.textContent = `Obsidian: ${error.message}`; }
}
const isNote = () => state.editorTemplate === "obsidian";
function bestEntity(domain, list) {
  if (!list.length) return null;
  if (domain === "sensor") {
    const live = list.filter(e => e.value !== "—");
    return live.find(e => e.device_class === "temperature" && /outdoor|outside|buiten|tuin|garden|weather|weer/i.test(`${e.name} ${e.area} ${e.entity_id}`))
      || live.find(e => e.device_class === "temperature") || live[0] || list[0];
  }
  if (domain === "todo") return list.find(e => /shopping|boodschap/i.test(`${e.name} ${e.entity_id}`)) || list[0];
  return list[0];
}
const entityLine = e => [e.area, e.value !== "" && e.value != null ? `${e.value}${e.unit ? ` ${e.unit}` : ""}` : ""].filter(Boolean).join(" · ");

function entityFieldVisible(key) {
  if (key === "obsidian_note") return isNote() || $('#item-fields [name="source"]')?.value === VAULT; // also without Home Assistant
  if (!haMode()) return false;
  const source = $('#item-fields [name="source"]')?.value;
  if (FEED_TYPES.includes(state.editorTemplate)) return source === HA_CALENDAR;
  if (state.editorTemplate !== "weekly_menu") return true;
  return key === "todo_entity_id" ? source === "Home Assistant todo" : key === "calendar_entity_id" ? source === "Home Assistant calendar" : true;
}
const wantsRooms = () => state.editorTemplate === "rooms" && haMode();
const wantsRain = () => state.editorTemplate === "weather" && $('#item-fields [name="period"]')?.value === RAIN;
const wantsFeed = () => FEED_TYPES.includes(state.editorTemplate) && $('#item-fields [name="source"]')?.value === ICS_FEED;
/* The source the item is filled from: a Home Assistant entity, or the calendar feed once it is connected. */
function activeSource() {
  if (wantsFeed()) return editor.feed ? { domain: "ics", id: ICS_FEED } : null;
  if (wantsRooms()) return $('#item-fields [name="rooms"]')?.value ? { domain: "rooms", id: "rooms" } : null;
  for (const [key, domain] of Object.entries(ENTITY_FIELDS)) {
    const input = $(`#item-fields [name="${key}"]`);
    if (input && input.value && entityFieldVisible(key)) return { key, domain, id: input.value };
  }
  return wantsRain() && (haMode() || editor.place) ? { domain: "rain", id: "Buienradar" } : null;
}
function syncEditorFields() {
  $$("#item-fields [data-entity-key]").forEach(fld => { fld.hidden = !entityFieldVisible(fld.dataset.entityKey); });
  const entity = activeSource(), liveKeys = entity ? LIVE_FIELDS[state.editorTemplate] || [] : [];
  $$("#item-fields [name]").forEach(input => {
    if (input.type === "hidden") return;
    const live = liveKeys.includes(input.name); input.readOnly = live; input.closest(".fld")?.classList.toggle("live", live);
  });
  if (state.editorTemplate === "weekly_menu") { const manual = $('#item-fields [name="source"]')?.value === "manual" || !entity; const days = $('#item-fields [name="days"]'); if (days) { days.readOnly = !manual; days.closest(".fld").classList.toggle("live", !manual); } }
  const spec = state.templates.find(t => t.id === state.editorTemplate);
  const typed = FEED_TYPES.includes(state.editorTemplate) && $('#item-fields [name="source"]')?.value === "manual";
  // Typed events are shown as they are; the period only says what to read from a calendar.
  const show = $('#item-fields [name="show"]')?.closest(".fld"); if (show) show.hidden = typed;
  // Right under the choice it belongs to.
  const missing = $("#feed-missing"); missing.hidden = !wantsFeed() || editor.feed !== false;
  $("#feed-until").textContent = state.edit ? "Until then this item keeps the dates it has." : "Until then this item shows sample dates.";
  if (!missing.hidden) $('#item-fields [name="source"]').closest(".fld").after(missing);
  const rain = wantsRain(), noPlace = $("#place-missing"); noPlace.hidden = !rain || haMode() || editor.place !== false;
  $("#rain-hint").hidden = !rain;
  if (rain) $('#item-fields [name="period"]').closest(".fld").after($("#rain-hint"), noPlace);
  $("#live-options").hidden = !spec?.live || typed || (wantsFeed() ? !editor.feed : !haMode() && !isNote() && !["obsidian", "rain"].includes(entity?.domain));
  $("#live-refresh").disabled = !entity; if (!entity && !(wantsFeed() && editor.feed === null) && !(rain && !haMode() && editor.place === null)) $("#live-refresh").checked = false;
  const feed = entity?.domain === "ics", trouble = itemTrouble(state.edit), last = state.edit?.source_refreshed_at;
  if (isNote()) $("#live-hint").textContent = `${trouble ? `${trouble.reason} ` : last && state.edit.source_refresh?.enabled ? `Last updated ${ago(last)}. ` : ""}What it shows and how it looks is set in the note in Obsidian. If your vault cannot be reached, the screen goes on with the app's own copy.`;
  else if (entity?.domain === "obsidian") $("#live-hint").textContent = `${trouble ? `${trouble.reason} ` : last && state.edit.source_refresh?.enabled ? `Last updated ${ago(last)}. ` : ""}The dishes come from the note “${editor.entityNames[entity.id] || entity.id}”; how it looks is set here. If your vault cannot be reached, the screen goes on with the app's own copy.`;
  else if (entity?.domain === "rain") $("#live-hint").textContent = `${trouble ? `${trouble.reason} ` : last && state.edit.source_refresh?.enabled ? `Last updated ${ago(last)}. ` : ""}Updates from Buienradar. A screen shows the new rain at its next check-in, so let it check in often. If Buienradar cannot be reached, the last image stays on the screen. After half an hour it says since when it was not updated.`;
  else if (wantsRooms()) $("#live-hint").textContent = entity ? `${trouble ? `${trouble.reason} ` : last && state.edit.source_refresh?.enabled ? `Last updated ${ago(last)}. ` : ""}A screen only changes when a room is half a degree warmer or colder. If Home Assistant cannot be reached, the last image stays on the screen. After half an hour it says since when it was not updated.` : "Add a room above to keep this item up to date.";
  else $("#live-hint").textContent = entity ? `${trouble ? `${trouble.reason} ` : last && state.edit.source_refresh?.enabled ? `Last updated ${ago(last)}. ` : ""}Updates from ${feed ? "your calendar feed" : editor.entityNames[entity.id] || entity.id}. If ${feed ? "it" : "Home Assistant"} cannot be reached, the last image stays on the screen. After half an hour it says since when it was not updated.` : `Choose a ${ENTITY_LABELS[ENTITY_FIELDS[Object.keys(ENTITY_FIELDS).find(k => $(`#item-fields [name="${k}"]`) && entityFieldVisible(k))] || "sensor"]?.toLowerCase() || "source"} above to keep this item up to date.`;
}

function entityField(field, value) {
  const domain = ENTITY_FIELDS[field.key];
  const fld = document.createElement("div"); fld.className = "fld select entity wide"; fld.dataset.entityKey = field.key; fld.tabIndex = -1;
  fld.innerHTML = `<span class="lbl">${esc(ENTITY_LABELS[domain])}</span><button type="button" class="sel-btn" aria-haspopup="listbox" aria-expanded="false"></button><input type="hidden" name="${esc(field.key)}">`;
  const btn = fld.querySelector("button"), input = fld.querySelector("input");
  setField(input, value || "");
  btn.textContent = value ? (editor.entityNames[value] || value) : `Choose a ${ENTITY_LABELS[domain].toLowerCase()}`;
  fld.addEventListener("click", e => { if (e.target.closest(".menu")) return; e.preventDefault(); e.stopPropagation(); if (openMenu && openMenu.anchor === btn) return closeMenu(); openEntityMenu(domain, fld, btn, input); });
  btn.addEventListener("keydown", e => { if (["ArrowDown", "Enter", " "].includes(e.key) && !openMenu) { e.preventDefault(); openEntityMenu(domain, fld, btn, input); } });
  return fld;
}
async function openEntityMenu(domain, fld, btn, input, pick = e => pickEntity(domain, e, input, btn, true), skip = []) {
  closeMenu();
  const m = document.createElement("div"); m.className = "menu select-menu entity-menu"; m.setAttribute("role", "dialog"); m.setAttribute("aria-label", `Choose a ${ENTITY_LABELS[domain].toLowerCase()}`);
  m.innerHTML = `<div class="menu-search"><svg class="i"><use href="#i-search"/></svg><input type="search" placeholder="Search ${{ sensor: "sensors", todo: "to-do lists", weather: "weather services", obsidian: "screen notes", room: "sensors", outdoor: "sensors" }[domain] || "calendars"}" aria-label="Search"></div><div class="menu-list" role="listbox"><p class="menu-note">Loading from ${domain === "obsidian" ? "your vault" : "Home Assistant"}…</p></div>`;
  (btn.closest("dialog") || document.body).append(m);
  const r = fld.getBoundingClientRect(), width = Math.max(r.width, 340);
  m.style.width = `${width}px`; m.style.maxWidth = "calc(100vw - 16px)"; m.style.left = `${Math.max(8, Math.min(r.left, innerWidth - width - 8))}px`;
  const place = () => { const mh = m.offsetHeight; let top = r.bottom + 2; if (top + mh > innerHeight - 8) top = Math.max(8, r.top - mh - 2); m.style.top = `${top}px`; };
  place(); fld.classList.add("open"); btn.setAttribute("aria-expanded", "true");
  trackMenu({ m, anchor: btn, onClose: () => fld.classList.remove("open") });
  const search = m.querySelector("input"), listEl = m.querySelector(".menu-list"); search.focus();
  let list;
  try { list = (await choicesIn(domain)).filter(e => !skip.includes(e.entity_id)); } catch (error) { listEl.innerHTML = `<p class="menu-note">${esc(error.message)}</p>`; return; }
  if (!openMenu || openMenu.m !== m) return;
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const hits = list.filter(e => !q || `${e.name} ${e.entity_id} ${e.area} ${e.device_class || ""}`.toLowerCase().includes(q));
    listEl.replaceChildren();
    if (!hits.length) { listEl.innerHTML = `<p class="menu-note">${list.length ? "Nothing matches." : domain === "obsidian" ? noNotes() : state.editorTemplate === "prices" ? noPrices : domain === "room" ? "No other sensor in Home Assistant tells a temperature." : `No ${ENTITY_LABELS[domain].toLowerCase()}s in Home Assistant.`}</p>`; place(); return; }
    const groups = !q && domain === "sensor" && hits.length > 12 ? [["Suggested", hits.slice(0, 8)], ["All sensors", hits.slice(8, 250)]] : domain === "room" ? [["Of a room", hits.filter(e => e.likely)], ["Other sensors", hits.filter(e => !e.likely).slice(0, 200)]].filter(([, items]) => items.length) : [[null, hits.slice(0, 250)]];
    groups.forEach(([title, items]) => {
      if (title) { const h = document.createElement("div"); h.className = "mh"; h.textContent = title; listEl.append(h); }
      items.forEach(e => {
        const b = document.createElement("button"); b.type = "button"; b.className = "mi two-line"; b.setAttribute("role", "option"); b.setAttribute("aria-selected", String(e.entity_id === input.value));
        const line = entityLine(e);
        b.innerHTML = `<span class="t">${esc(e.name)}</span><span class="s">${esc(line ? `${line} · ` : "")}${esc(e.entity_id)}</span>`;
        b.onclick = ev => { ev.stopPropagation(); closeMenu(); btn.focus(); pick(e); };
        listEl.append(b);
      });
    });
    if (hits.length > 250) { const more = document.createElement("p"); more.className = "menu-note"; more.textContent = `${hits.length - 250} more, type to narrow down.`; listEl.append(more); }
    place();
  };
  search.addEventListener("input", draw);
  search.addEventListener("keydown", e => { if (e.key === "ArrowDown") { e.preventDefault(); listEl.querySelector(".mi")?.focus(); } if (e.key === "Enter") { e.preventDefault(); listEl.querySelector(".mi")?.click(); } });
  draw();
}
async function pickEntity(domain, entity, input, btn, userPicked) {
  setField(input, entity.entity_id); editor.entityNames[entity.entity_id] = entity.name; btn.textContent = entity.name;
  syncEditorFields();
  await fillFromSource(userPicked);
}
const noNotes = () => `${isNote() ? "No screen notes yet. A screen note has the property “eink”." : "No screen note for a week yet. It has the property “eink: week”."} Settings, under Sources, has examples to copy.`;
const refreshFrom = source => ["ics", "rain", "rooms"].includes(source.domain) ? { [source.domain]: true } : source.domain === "obsidian" ? { obsidian: source.id } : { [`${source.domain}_entity`]: source.id };
async function fillFromSource(picked, keepLive = false) {
  const entity = activeSource() || (picked && wantsRooms() ? { domain: "rooms", id: "rooms" } : null); if (!entity) return previewTemplate();
  const seq = ++editor.previewSeq, from = { ics: "Calendar feed", obsidian: "Obsidian", rain: "Buienradar" }[entity.domain] || "Home Assistant";
  $("#item-status").textContent = entity.domain === "ics" ? "Reading your calendar feed…" : entity.domain === "obsidian" ? "Reading your vault…" : entity.domain === "rain" ? "Asking Buienradar…" : "Getting data from Home Assistant…";
  try {
    const values = await api("home-assistant/fill", json("POST", { template_id: state.editorTemplate, values: collectFields(), refresh: refreshFrom(entity), picked }));
    if (seq !== editor.previewSeq) return;
    Object.entries(values).forEach(([k, v]) => { const input = $(`#item-fields [name="${k}"]`); if (input && !ENTITY_FIELDS[k]) setField(input, v); else if (!input) editor.extra[k] = v; });
    $(".rooms-field")?.update(values);
    if (!editor.nameTouched) setField($("#item-name"), autoName(values));
    if (!keepLive) $("#live-refresh").checked = true;
    if (["sensor", "obsidian"].includes(entity.domain) && !state.edit) setField($("#live-interval"), "15");
    $("#item-status").textContent = "";
    if (wantsRooms()) { syncEditorFields(); if (picked && !values.rooms) $("#item-status").textContent = noRooms; }
  } catch (error) { if (seq === editor.previewSeq) $("#item-status").textContent = error.message.startsWith("Buienradar") ? error.message : `${from}: ${error.message}`; }
  previewTemplate();
}
/* Is a calendar feed connected? Asked when the editor opens and again after Settings closes. */
async function checkFeed() {
  const opened = editor.opened;
  let connected = null;
  try { connected = !!(await api("sources/ics/status")).connected; } catch (_) { /* unknown */ }
  if (opened !== editor.opened || !$("#editor").open) return false;
  editor.feed = connected; return true;
}
/* Without Home Assistant the location for the rain is typed once, in Settings. */
async function checkPlace() {
  const opened = editor.opened;
  let set = null;
  try { set = !!(await api("sources/rain/status")).connected; } catch (_) { /* unknown */ }
  if (opened !== editor.opened || !$("#editor").open) return false;
  editor.place = set; syncEditorFields(); return true;
}
/* A shower does not wait for an hour. Back to another period, the interval is what it was. */
function rainInterval() {
  const interval = $("#live-interval");
  if (wantsRain()) { if (Number(interval.value) > 15) { editor.interval = interval.value; setField(interval, "15"); } }
  else if (editor.interval) { setField(interval, editor.interval); editor.interval = null; }
}
function autoName(values = collectFields()) {
  const t = state.editorTemplate;
  const pick = t === "drawing" ? `Drawing · ${new Date().toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : t === "sensor" ? [values.friendly_name, values.subline].filter(Boolean).join(" · ") : t === "agenda" ? values.calendar : t === "reminders" ? values.list : ["countdown", "birthdays", "waste", "prices"].includes(t) ? values.title : t === "text" ? (values.text || "").split("\n")[0].slice(0, 40) : t === "weekly_menu" ? "Weekly menu" : t === "obsidian" ? values.title : t === "weather" ? `Weather · ${{ [RAIN]: "rain", "3 hours": "3 hours", week: "week" }[values.period] || "day"}` : t === "combo" ? [values.first, values.second].map(id => designById(id)?.name).filter(Boolean).map(n => n.length > 36 ? n.slice(0, 35).trim() + "…" : n).join(" + ") : "";
  return (pick || typeInfo(t).label).slice(0, 80);
}

// Colours: the four panel colours as swatches, any combination allowed (yellow on yellow too).
const PANEL_COLOURS = [["black", "Black", "#121412"], ["white", "White", "#e9e9e3"], ["yellow", "Yellow", "#caae3e"], ["red", "Red", "#a43f37"]];
const isColourField = key => key === "colour_scheme" || key.endsWith("_colour");
const AUTO_COLOURS = new Set(["header_text_colour", "text_colour", "value_colour", "day_colour", "checkbox_colour", "highlight_text_colour", "highlight_day_colour", "alert_text_colour"]);
function swatchRow(label, current, onPick, auto = false, none = false) { // auto: true, or what it is called
  const row = document.createElement("div"); row.className = "swatch-row"; row.setAttribute("role", "radiogroup"); row.setAttribute("aria-label", label);
  row.innerHTML = `<span class="lbl">${esc(label)}</span>`;
  const name = document.createElement("span"); name.className = "swatch-name";
  const opts = [...(none ? [["none", "None", null]] : []), ...(auto ? [["auto", auto === true ? "Automatic" : auto, null]] : []), ...PANEL_COLOURS];
  opts.forEach(([id, title, hex]) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "swatch" + (id === "auto" ? " auto" : id === "none" ? " none" : ""); b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(id === current)); b.setAttribute("aria-label", title); b.title = title; if (hex) b.style.setProperty("--c", hex);
    b.onclick = () => { $$(".swatch", row).forEach(x => x.setAttribute("aria-checked", String(x === b))); name.textContent = title; onPick(id); };
    if (id === current) name.textContent = title;
    row.append(b);
  });
  row.append(name);
  return row;
}
function colourField(field, value) {
  const wrap = document.createElement("div"); wrap.className = "group colour-field wide";
  const input = document.createElement("input"); input.type = "hidden"; input.name = field.key;
  const changed = () => input.dispatchEvent(new Event("input", { bubbles: true }));
  if (field.key === "colour_scheme") {
    const [fg = "black", bg = "white"] = String(value || field.default || "black-white").split("-");
    const current = { fg, bg }; setField(input, `${fg}-${bg}`);
    wrap.append(swatchRow("Text", fg, id => { current.fg = id; setField(input, `${current.fg}-${current.bg}`); changed(); }),
      swatchRow("Background", bg, id => { current.bg = id; setField(input, `${current.fg}-${current.bg}`); changed(); }));
  } else {
    setField(input, value || field.default || (AUTO_COLOURS.has(field.key) ? "auto" : "black"));
    const byWeather = state.editorTemplate === "weather" && field.key === "header_colour" && "Follows the weather";
    wrap.append(swatchRow(field.label, input.value, id => { setField(input, id); changed(); }, byWeather || AUTO_COLOURS.has(field.key), ["divider_colour", "warning_colour"].includes(field.key)));
  }
  wrap.append(input);
  return wrap;
}

/* Ready-made designs: a layout with colours that suit it, each shown with the item's own content. */
const weatherDesigns = () => state.templates.find(t => t.id === "weather")?.designs || [];
const ACCENTED = ["cards", "curve", "bars"]; // the layouts that use the accent colour
const SAMPLE_WEATHER = { temperature: "14°", condition: "partlycloudy", forecast: ["09:00|cloudy|11°||", "12:00|partlycloudy|14°||", "15:00|sunny|16°||", "18:00|rainy|12°||1.2 mm"].join("\n") };
function designField(field, value) {
  const wrap = document.createElement("div"); wrap.className = "designs wide";
  wrap.innerHTML = `<h3 id="designs-title">Design</h3><div class="design-grid" role="radiogroup" aria-labelledby="designs-title">${weatherDesigns().map(d => `<button type="button" class="design" role="radio" aria-checked="false" data-design="${esc(d.id)}"><span class="design-pic"><img alt="" hidden></span><span>${esc(d.name)}</span></button>`).join("")}</div>`;
  const input = document.createElement("input"); input.type = "hidden"; input.name = field.key; setField(input, value || field.default); wrap.append(input);
  $$("[data-design]", wrap).forEach(b => { b.onclick = () => pickDesign(weatherDesigns().find(d => d.id === b.dataset.design)); });
  editor.designsShown = "";
  return wrap;
}
function pickDesign(design) {
  const spec = state.templates.find(t => t.id === "weather");
  Object.entries(design.values).forEach(([key, value]) => {
    const input = $(`#item-fields [name="${key}"]`), field = spec.fields.find(f => f.key === key);
    if (isColourField(key)) input.closest(".colour-field").replaceWith(colourField(field, value)); else setField(input, value);
  });
  syncDesigns(); clearTimeout(state.previewTimer); previewTemplate();
}
const SAMPLE_RAIN = { temperature: "9°", condition: "rainy", rain: [0, 0, 0.3, 1.2, 3.9, 7, 14, 9, 4, 1.5, 0.4, 0, 0, 0, 0, 0, 0.6, 1.8, 1, 0.3, 0, 0, 0, 0].map((mm, i) => `${13 + Math.floor(i / 12)}:${String(i % 12 * 5).padStart(2, "0")}|${mm}`).join("\n") };
/* The rain has one layout, so there the designs are sets of colours, each shown once. */
const coloursOf = design => JSON.stringify({ ...design.values, design: "" });
const shownDesigns = () => { const all = weatherDesigns(); return wantsRain() ? all.filter((d, i) => all.findIndex(o => coloursOf(o) === coloursOf(d)) === i) : all; };
/* Marks the design these fields make; with other colours, the first one with the same layout. */
function syncDesigns() {
  const layout = $('#item-fields [name="design"]')?.value; if (layout === undefined) return;
  $('#item-fields [name="accent_colour"]').closest(".colour-field").hidden = !wantsRain() && !ACCENTED.includes(layout);
  const rain = wantsRain(), now = collectFields(), shown = shownDesigns(), same = shown.filter(d => rain || d.values.design === layout);
  const on = same.find(d => Object.entries(d.values).every(([k, v]) => !(k in now) || now[k] === v || (rain && k === "design"))) || (rain ? null : same[0]);
  $$("[data-design]").forEach(b => { b.hidden = !shown.some(d => d.id === b.dataset.design); b.setAttribute("aria-checked", String(b.dataset.design === on?.id)); });
}
/* One at a time, so the preview above never waits for them. */
async function showDesigns() {
  if (state.editorTemplate !== "weather" || !$("#editor").open) return;
  const values = collectFields(), rain = wantsRain(); if (!values[rain ? "rain" : "forecast"]) Object.assign(values, rain ? SAMPLE_RAIN : SAMPLE_WEATHER);
  const wanted = JSON.stringify([editor.opened, editor.shape, ...["period", "forecast", "rain", "gust", "temperature", "condition", "location", "typeface", "weight"].map(k => values[k])]);
  if (wanted === editor.designsShown) return;
  editor.designsShown = wanted;
  $(".design-grid").classList.toggle("portrait", editor.shape === "portrait");
  for (const design of shownDesigns()) {
    const body = new FormData(); body.append("values", JSON.stringify({ ...values, ...design.values })); body.append("shape", editor.shape);
    const blob = await fetch("api/templates/weather/preview", { method: "POST", body }).then(r => r.ok ? r.blob() : null).catch(() => null);
    if (wanted !== editor.designsShown || !$("#editor").open) return;
    const img = $(`[data-design="${design.id}"] img`); if (!blob || !img) continue;
    const url = URL.createObjectURL(blob); img.onload = () => URL.revokeObjectURL(url); img.src = url; img.hidden = false;
  }
}

function fieldsFor(templateId, values = {}) {
  const spec = state.templates.find(t => t.id === templateId), wrap = $("#item-fields"); wrap.after($("#feed-missing"), $("#place-missing"), $("#rain-hint")); wrap.replaceChildren(); if (!spec) return;
  // Source pickers first: they decide what the rest of the form shows. Style comes last, in its own section.
  const rank = key => key === "source" ? 2 : ENTITY_FIELDS[key] ? 1 : 0;
  const ordered = [...spec.fields].sort((a, b) => rank(b.key) - rank(a.key));
  const styleFields = ordered.filter(f => f.style), contentFields = ordered.filter(f => !f.style);
  const build = (field, into) => {
    if (ENTITY_FIELDS[field.key]) { if (haMode() || field.key === "obsidian_note") into.append(entityField(field, values[field.key] ?? "")); return; }
    if (templateId === "rooms" && field.key === "rooms") { into.append(roomsField(values, { live: haMode(), names: loadEntities, choose: chooseSensor, changed: roomsChanged })); return; }
    if (templateId === "rooms" && field.key === "outdoor") return; // part of the field above
    if (field.key === "design") { into.append(designField(field, values.design)); return; }
    if (isColourField(field.key)) { into.append(colourField(field, values[field.key])); return; }
    const label = document.createElement("label"); label.className = "fld"; const title = document.createElement("span"); title.className = "lbl"; title.textContent = field.key === "friendly_name" ? "Title" : field.label; label.append(title);
    let input;
    if (field.multiline) { input = document.createElement("textarea"); input.rows = 3; label.classList.add("wide"); }
    else if (field.key === "typeface") { input = typefaceSelect(); }
    else if (templateId === "combo" && ["first", "second"].includes(field.key)) {
      input = document.createElement("select"); label.classList.add("wide");
      comboParts().forEach(d => { const o = document.createElement("option"); setField(o, d.id); o.textContent = `${d.name} · ${typeInfo(d.template || d.type).label}`; input.append(o); });
    }
    else if (choicesFor(field.key)) { input = document.createElement("select"); choicesFor(field.key).forEach(v => { const o = document.createElement("option"); setField(o, v); o.textContent = prettyChoice(v); input.append(o); }); }
    else { input = document.createElement("input"); input.type = field.key === "until" ? "date" : "text"; }
    input.className = "in"; input.name = field.key;
    let value = values[field.key] ?? field.default ?? "";
    if (field.key === "typeface") value = state.fonts?.aliases?.[value] || value;
    setField(input, value);
    if (input.tagName === "SELECT" && !input.value && input.options.length) setField(input, 0, "selectedIndex");
    label.append(input);
    if (FIELD_HINTS[field.key] && templateId !== "agenda") { const hint = document.createElement("small"); hint.className = "hint"; hint.textContent = FIELD_HINTS[field.key]; label.append(hint); }
    into.append(label);
  };
  contentFields.forEach(field => build(field, wrap));
  if (styleFields.length) {
    const section = document.createElement("section"); section.className = "style-section wide";
    section.innerHTML = '<h3>Style</h3><div class="style-grid"></div>';
    const grid = section.querySelector(".style-grid");
    styleFields.filter(f => isColourField(f.key)).forEach(field => build(field, grid));
    const typeRow = document.createElement("div"); typeRow.className = "style-type";
    styleFields.filter(f => !isColourField(f.key)).forEach(field => build(field, typeRow));
    if (typeRow.children.length) grid.append(typeRow);
    wrap.append(section);
  }
}
const chooseSensor = (domain, fld, btn, current, pick, skip) => openMenu?.anchor === btn ? closeMenu() : openEntityMenu(domain, fld, btn, { value: current }, pick, skip);
function roomsChanged(read) {
  const had = !$("#live-refresh").disabled; // whether it stays up to date is already chosen
  editor.dirty = true; clearTimeout(state.previewTimer); syncEditorFields();
  if (read && activeSource()) fillFromSource(false, had); else previewTemplate();
}
function typefaceSelect() {
  const select = document.createElement("select");
  const families = state.fonts?.families?.length ? state.fonts.families.map(f => f.name) : ["sans", "serif", "mono"];
  families.forEach(name => { const o = document.createElement("option"); setField(o, name); o.textContent = prettyChoice(name); select.append(o); });
  return select;
}
const collectFields = () => ({ ...editor.extra, ...Object.fromEntries($$("#item-fields [name]").filter(i => !i.closest("[hidden]")).map(i => [i.name, i.value])) });

// A new combination starts with something to look at: the weather or an agenda, and the next best item.
function startCombo() {
  const order = ["weather", "agenda", "reminders", "weekly_menu", "photo", "sensor"], rank = d => { const at = order.indexOf(d.template || d.type); return at < 0 ? order.length : at; };
  const parts = comboParts().sort((a, b) => rank(a) - rank(b)), first = parts[0];
  const second = parts.find(d => rank(d) !== rank(first)) || parts[1];
  return { first: first?.id, second: second?.id };
}
/* `type` and `note` are for a new item; `shape` is the one to open a saved photo in, for screens that hang like `look`. */
async function openItemEditor(item = null, type = "photo", note = "", shape = "", look = null) {
  state.edit = item; state.editorTemplate = item ? (item.template || (item.type === "photo" ? "photo" : item.type)) : type;
  const spec = state.templates.find(t => t.id === state.editorTemplate) || state.templates.find(t => t.type === state.editorTemplate);
  if (!spec) return toast("This item type is not available.");
  if (!item && HA_ONLY.has(spec.id) && !haMode()) return toast("This needs E-Ink Studio running as a Home Assistant app.");
  if (spec.id === "combo" && !item && state.designs.filter(d => d.template !== "combo").length < 2) return toast("Make two items first. Then you can put them on one screen.");
  state.editorTemplate = spec.id;
  editor.extra = {}; editor.nameTouched = !!item; editor.previewSeq++;
  setField($("#item-id"), item?.id || ""); $("#editor-kind").textContent = item ? "EDIT ITEM" : "NEW ITEM";
  $("#editor-title").textContent = item ? item.name : spec.id === "obsidian" ? "New Obsidian screen" : `New ${spec.name.toLowerCase()}`;
  const config = item?.config || item?.template_values || (spec.id === "combo" ? startCombo() : spec.id === "weather" ? { ...weatherDesigns()[0]?.values } : dateSample(spec.id));
  if (spec.id === "prices") PRICE_VALUES.forEach(k => { if (config[k]) editor.extra[k] = config[k]; });
  if (spec.id === "rooms") ROOM_VALUES.forEach(k => { if (config[k]) editor.extra[k] = config[k]; });
  if (spec.id === "weather") WEATHER_VALUES.forEach(k => { if (config[k]) editor.extra[k] = config[k]; });
  if (spec.id === "obsidian") Object.entries(config).forEach(([k, v]) => { if (k !== "obsidian_note") editor.extra[k] = v; });
  if (config.alert_active) editor.extra.alert_active = config.alert_active;
  const sr = item?.source_refresh || {};
  const entityValues = { entity_id: sr.sensor_entity || config.entity_id, calendar_entity_id: sr.calendar_entity || config.calendar_entity_id, todo_entity_id: sr.todo_entity || config.todo_entity_id, weather_entity_id: sr.weather_entity || config.weather_entity_id, obsidian_note: sr.obsidian || config.obsidian_note };
  // Agendas made before there was a choice have no source of their own: their live settings tell.
  const source = !FEED_TYPES.includes(spec.id) ? {} : { source: sr.ics ? ICS_FEED : entityValues.calendar_entity_id && config.source !== "manual" && config.source !== ICS_FEED ? HA_CALENDAR : config.source || (item || !haMode() ? "manual" : HA_CALENDAR) };
  editor.feed = editor.place = editor.interval = null; editor.opened++;
  fieldsFor(spec.id, { ...config, ...source, ...Object.fromEntries(Object.entries(entityValues).filter(([, v]) => v)) });
  if (entityValues.obsidian_note) editor.entityNames[entityValues.obsidian_note] = (spec.id === "obsidian" && config.title) || entityValues.obsidian_note.split("/").pop().replace(/\.md$/, "");
  if (config.friendly_name && entityValues.entity_id) editor.entityNames[entityValues.entity_id] = editor.entityNames[entityValues.entity_id] || config.friendly_name;
  $$("#item-fields [data-entity-key]").forEach(fld => { const id = fld.querySelector("input").value; if (id) fld.querySelector("button").textContent = editor.entityNames[id] || id; });
  setField($("#item-name"), item?.name || autoName());
  const photo = spec.id === "photo";
  $("#photo-field").hidden = !spec.needs_image || !!item || spec.id === "drawing"; setField($("#item-photo"), "");
  $("#photo-adjust").hidden = !item || !photo; setOriginal(false); $("#show-original").hidden = !item || !photo;
  openCompare(false); showItemStyle(spec.id === "combo" ? null : item || null); // each half keeps its own colours
  $("#combo-hint").hidden = spec.id !== "combo"; showAlbum(item);
  $("#live-refresh").checked = !!sr.enabled; setField($("#live-interval"), String(sr.interval_minutes || (spec.id === "rooms" ? 30 : 60)));
  if (!item) rainInterval();
  syncEditorFields();
  syncDesigns();
  setupDrawing(spec.id === "drawing" ? (item || "new") : null);
  setField($("#photo-brightness"), item?.adjust?.brightness || 0); setField($("#photo-contrast"), item?.adjust?.contrast || 0);
  // Every item fits landscape and portrait screens: preview it in the shape most screens hang in.
  $("#preview-shape").hidden = spec.id === "drawing";
  editor.crop = JSON.parse(JSON.stringify(item?.crop || {})); framingImage = null;
  editor.mat = item?.mat ? JSON.parse(JSON.stringify(item.mat)) : null; syncMat();
  const img = $("#item-preview"); img.style.cssText = ""; img.removeAttribute("src");
  // In the shape it is seen in: the screen it is on (as its library card shows it), else most screens' shape.
  const on = itemScreen(item), split = photo && splitOf(on, item);
  editor.looks = { ...(item ? splitLooks(item) : {}), ...(look ? { [shape]: look } : {}) };
  offerShapes(photo && item ? [...new Set([...(shape ? [shape] : []), ...splitShapes(item)])] : []);
  if (spec.id !== "drawing") setPreviewShape(shape || (split ? splitShape(on, split.count) : item ? shapeOf(on) : usualShape()));
  if (item && photo) setOriginal(true);
  if (item) showSaved();
  showItemUse(item);
  $("#item-status").textContent = ""; editor.dirty = false; editor.before = item ? lookOf(item) : null; $("#editor").showModal(); $("#editor .sheet-body").scrollTop = 0;
  const feedKnown = FEED_TYPES.includes(spec.id) ? checkFeed() : null;
  const placeKnown = spec.id === "weather" && !haMode() ? checkPlace() : null;
  if (item) { showDesigns(); if (await feedKnown) syncEditorFields(); return; }
  if (photo) { $("#item-photo").click(); return; }
  if (spec.id === "drawing") return;
  previewTemplate();
  if (isNote()) { await firstNote(note); return; }
  // Without Home Assistant, a connected calendar feed is the best start for an agenda.
  const useFeed = async () => {
    if (!feedKnown || !await feedKnown || !editor.feed || editor.dirty) return;
    setField($('#item-fields [name="source"]'), ICS_FEED); syncEditorFields(); await fillFromSource(true);
  };
  if (feedKnown && !haMode()) { await useFeed(); return; }
  if (placeKnown) { if (await placeKnown && editor.place && !editor.dirty) await fillFromSource(true); return; }
  if (wantsRooms()) { await fillFromSource(true); return; }
  // Never an empty canvas: pick the most useful Home Assistant source and fill the item from it.
  const keys = Object.keys(ENTITY_FIELDS).filter(k => $(`#item-fields [data-entity-key="${k}"]`) && entityFieldVisible(k));
  if (!keys.length) return;
  const key = keys[0], domain = ENTITY_FIELDS[key], seq = editor.previewSeq;
  try {
    const best = bestEntity(domain, await choicesIn(domain));
    if (!best) { if (spec.id === "prices") $("#item-status").textContent = noPrices; await useFeed(); return; }
    if (!best || seq !== editor.previewSeq || !$("#editor").open) return;
    const fld = $(`#item-fields [data-entity-key="${key}"]`);
    await pickEntity(domain, best, fld.querySelector("input"), fld.querySelector("button"), true);
  } catch (error) { $("#item-status").textContent = `Home Assistant: ${error.message}`; }
}
/* ---------- shape and framing ----------
   The preview shows the item on a landscape or a portrait screen. A saved photo is framed per shape: the
   original fills the preview, drag moves it and zoom cuts it closer; each shape keeps its own framing.
   A photo split over screens also has the shape of those screens together, such as "landscape-2". */
const oneShape = () => editor.shape.split("-")[0];
const across = () => Number(editor.shape.split("-")[1] || 1);
/* The space between two of those screens, as a part of the width of one: that much of the photo is not shown. */
const look = () => editor.looks?.[editor.shape] || { gap: 0, panel: "picpak_42" };
const space = () => across() > 1 ? gapShare(look(), oneShape() === "portrait") : 0;
const shapeAspect = () => (oneShape() === "portrait" ? 3 / 4 : 4 / 3) * (across() + space() * (across() - 1));
function offerShapes(shapes) {
  $$("#preview-shape .wide").forEach(b => b.remove());
  for (const shape of shapes) {
    const [one, count] = shape.split("-"), b = document.createElement("button"), label = `Over ${count} ${one} screens together`;
    b.type = "button"; b.className = "wide"; b.dataset.shape = shape; b.title = label; b.setAttribute("role", "radio"); b.setAttribute("aria-label", label);
    b.innerHTML = `<i class="sheet-ic${one === "portrait" ? " tall" : ""}"></i>`.repeat(Number(count));
    $("#preview-shape").append(b);
  }
}
const FRAME_HINT = $("#frame-hint").textContent;
function setPreviewShape(shape) {
  editor.shape = shape; showCompare();
  $$("#preview-shape [data-shape]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.shape === shape)));
  const panel = $("#item-preview").closest(".panel"), wide = across() > 1;
  panel.classList.toggle("portrait", shape === "portrait"); panel.classList.toggle("wide", wide);
  panel.style.setProperty("--across", across()); panel.style.setProperty("--aspect", shapeAspect());
  const share = space(), total = across() + share * (across() - 1); panel.classList.toggle("spaced", share > 0);
  panel.style.setProperty("--part", 100 / total + "%"); panel.style.setProperty("--step", 100 * (1 + share) / total + "%");
  $("#frame-hint").textContent = wide ? `Drag the photo to choose what the ${across()} screens show together, zoom to cut it closer. ${share > 0 ? "The dark strips are the space between the frames, which shows nothing." : "The lines are where one screen ends and the next begins."}` : FRAME_HINT;
  setField($("#mat-size"), String(Math.round(matSize() * 100))); setField($("#mat-ratio"), matRatio());
}
const framingPhoto = () => !!state.edit && state.editorTemplate === "photo";
const framing = () => framingPhoto() && $("#show-original").getAttribute("aria-pressed") === "true";
let framingImage = null;
// What a saved item looks like now, in the chosen shape.
function showSaved() {
  const it = state.edit, img = $("#item-preview"), panel = img.closest(".panel");
  showCompare();
  if (!it || state.editorTemplate === "drawing") return;
  panel.classList.toggle("framing", framing());
  if (framing()) {
    if (framingImage?.id === it.id) { img.src = framingImage.src; drawFraming(); return; }
    const probe = new Image(), src = `api/designs/${enc(it.id)}/original?t=${Date.now()}`;
    probe.onload = () => { framingImage = { id: it.id, src, w: probe.naturalWidth, h: probe.naturalHeight }; if (framing()) { img.src = src; drawFraming(); } };
    probe.src = src; return;
  }
  img.style.cssText = ""; panel.querySelector(".mat-window")?.setAttribute("hidden", "");
  img.src = `api/designs/${enc(it.id)}/preview?shape=${editor.shape}${across() > 1 ? `&gap=${look().gap}&panel=${enc(look().panel)}` : ""}&t=${Date.now()}`;
}
const framingOf = () => (editor.crop[editor.shape] ||= { cx: 0.5, cy: 0.5, zoom: 1 });
/* ---------- passe-partout ----------
   A mat drawn around the photo. The photo shows through a window in its own shape (landscape or portrait),
   as large as the user sets it per screen shape; the server draws the same (panels.mat_window). */
const MAT_DEFAULT = 0.8;
const matSize = () => editor.mat?.size?.[oneShape()] ?? MAT_DEFAULT;
const matRatio = () => editor.mat?.ratio?.[oneShape()] || "photo";
const MAT_HEX = { white: "#ffffff", black: "#000000", yellow: "#f2c230", red: "#d8342a", blue: "#2f5fb3", green: "#2f8a4c" };
// The window's width / height: the photo's own, or the chosen ratio.
function matAspect() {
  const r = matRatio(); if (r === "photo") return framingImage.w / framingImage.h;
  const [a, b] = r.split(":").map(Number); return a / b;
}
function matWindow(W, H, aspect, scale) {
  const [fw, fh] = aspect > W / H ? [W, W / aspect] : [H * aspect, H];
  const w = fw * scale, h = fh * scale;
  return { left: (W - w) / 2, top: (H - h) * 0.45, w, h };
}
function syncMat() {
  const on = !!editor.mat;
  $("#mat-on").checked = on; $("#mat-options").hidden = !on;
  // Blue and green only when a screen can show them.
  const six = state.devices.some(d => panelOf(d).colours.includes("blue"));
  $$("#mat-colour .six").forEach(b => { b.hidden = !six && b.dataset.colour !== editor.mat?.colour; });
  $$("#mat-colour [data-colour]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.colour === (editor.mat?.colour || "white"))));
  setField($("#mat-size"), String(Math.round(matSize() * 100)));
  setField($("#mat-ratio"), matRatio());
  $("#mat-line").checked = editor.mat?.line !== false;
}
let matTimer = null;
// Saves the whole passe-partout (or null: off), so quick changes after each other are never lost.
function saveMat() {
  clearTimeout(matTimer);
  const id = state.edit.id;
  matTimer = setTimeout(() => api(`designs/${id}`, json("PUT", { mat: editor.mat ? JSON.parse(JSON.stringify(editor.mat)) : null }))
    .then(saved => { if (state.edit?.id === id) state.edit.mat = saved.mat; refresh("designs", "devices"); })
    .catch(error => toast(error.message)), 300);
}
$("#mat-on").addEventListener("change", () => {
  if (!framingPhoto()) return;
  editor.mat = $("#mat-on").checked ? { colour: editor.mat?.colour || "white", line: true, size: {}, ratio: {} } : null;
  syncMat(); startFraming(); drawFraming(); saveMat();
});
$$("#mat-colour [data-colour]").forEach(button => button.addEventListener("click", () => {
  if (!editor.mat) return;
  editor.mat.colour = button.dataset.colour; syncMat(); startFraming(); drawFraming(); saveMat();
}));
$("#mat-ratio").addEventListener("change", () => {
  if (!editor.mat) return;
  const value = $("#mat-ratio").value;
  (editor.mat.ratio ||= {})[oneShape()] = value; startFraming(); settleFraming(); saveMat();
});
$("#mat-line").addEventListener("change", () => {
  if (!editor.mat) return;
  editor.mat.line = $("#mat-line").checked; startFraming(); drawFraming(); saveMat();
});
$("#mat-size").addEventListener("input", () => {
  if (!editor.mat) return;
  const value = Number($("#mat-size").value) / 100;
  (editor.mat.size ||= {})[oneShape()] = value; startFraming(); drawFraming(); saveMat();
});
// The window the photo shows through on the preview, in pixels (the whole preview without a mat).
function frameWindow() {
  const panel = $("#item-preview").closest(".panel"), W = panel.clientWidth, H = panel.clientHeight;
  return editor.mat ? matWindow(W, H, matAspect(), matSize()) : { left: 0, top: 0, w: W, h: H };
}
// The visible part of the photo for the current shape (the same rule as the server's crop_box).
function frameBox() {
  const { w, h } = framingImage, f = editor.crop[editor.shape] || {};
  const aspect = editor.mat ? matAspect() : shapeAspect();
  const zoom = Math.max(1, f.zoom || 1);
  let bw = w / h > aspect ? h * aspect : w, bh = w / h > aspect ? h : w / aspect; bw /= zoom; bh /= zoom;
  const cx = Math.min(Math.max((f.cx ?? 0.5) * w, bw / 2), w - bw / 2), cy = Math.min(Math.max((f.cy ?? 0.5) * h, bh / 2), h - bh / 2);
  return { bw, bh, cx, cy, zoom };
}
function drawFraming() {
  if (!framingImage) return;
  const img = $("#item-preview"), panel = img.closest(".panel"), b = frameBox(), win = frameWindow(), s = win.w / b.bw;
  img.style.cssText = `position:absolute;left:0;top:0;max-width:none;width:${framingImage.w * s}px;height:${framingImage.h * s}px;` +
    `transform:translate(${win.left - (b.cx - b.bw / 2) * s}px,${win.top - (b.cy - b.bh / 2) * s}px);object-fit:fill;image-rendering:auto`;
  let mat = panel.querySelector(".mat-window");
  if (!mat) { mat = document.createElement("div"); mat.className = "mat-window"; mat.setAttribute("aria-hidden", "true"); panel.append(mat); }
  mat.hidden = !editor.mat || !framing();
  if (editor.mat) {
    const colour = editor.mat.colour || "white", line = editor.mat.line !== false;
    Object.assign(mat.style, { left: win.left + "px", top: win.top + "px", width: win.w + "px", height: win.h + "px",
      boxShadow: `0 0 0 3000px ${MAT_HEX[colour] || "#fff"}`,
      outline: line ? `1px solid ${["white", "yellow"].includes(colour) ? "#000" : "#fff"}` : "none" });
  }
  setField($("#photo-zoom"), String(Math.round(b.zoom * 100)));
  setField($("#mat-size"), String(Math.round(matSize() * 100))); setField($("#mat-ratio"), matRatio());
}
// Keep the centre inside the photo after a move or a zoom.
function settleFraming() { const b = frameBox(), f = framingOf(); f.cx = +(b.cx / framingImage.w).toFixed(4); f.cy = +(b.cy / framingImage.h).toFixed(4); drawFraming(); }
let framingTimer = null;
function saveFraming(value = framingOf()) {
  clearTimeout(framingTimer);
  const id = state.edit.id, shape = editor.shape;
  framingTimer = setTimeout(() => api(`designs/${id}`, json("PUT", { crop: { [shape]: value } }))
    .then(saved => { if (state.edit?.id === id) state.edit.crop = saved.crop; refresh("designs", "devices"); })
    .catch(error => toast(error.message)), 350);
}
function startFraming() { if (!framing()) { setOriginal(true); showSaved(); } }
$("#preview-shape").addEventListener("click", e => {
  const button = e.target.closest("[data-shape]");
  if (!button || button.dataset.shape === editor.shape) return;
  setPreviewShape(button.dataset.shape);
  const spec = state.templates.find(t => t.id === state.editorTemplate);
  if (state.edit && (spec?.needs_image || state.editorTemplate === "photo")) showSaved(); else previewTemplate();
});
{
  const img = $("#item-preview"), pointers = new Map(); let pinch = null;
  img.addEventListener("pointerdown", e => {
    if (!framingPhoto()) return;
    e.preventDefault(); startFraming(); if (!framingImage) return;
    img.setPointerCapture(e.pointerId); pointers.set(e.pointerId, [e.clientX, e.clientY]);
    if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), zoom: framingOf().zoom || 1 }; }
  });
  img.addEventListener("pointermove", e => {
    if (!pointers.has(e.pointerId) || !framingImage) return;
    const [px, py] = pointers.get(e.pointerId); pointers.set(e.pointerId, [e.clientX, e.clientY]);
    const f = framingOf();
    if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      f.zoom = Math.min(4, Math.max(1, pinch.zoom * Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d));
    } else {
      const box = frameBox(), s = frameWindow().w / box.bw;
      f.cx = (box.cx - (e.clientX - px) / s) / framingImage.w; f.cy = (box.cy - (e.clientY - py) / s) / framingImage.h;
    }
    settleFraming();
  });
  const release = e => { if (!pointers.delete(e.pointerId)) return; if (pointers.size < 2) pinch = null; if (!pointers.size) saveFraming(); };
  img.addEventListener("pointerup", release); img.addEventListener("pointercancel", release);
  img.addEventListener("wheel", e => {
    if (!framing() || !framingImage) return;
    e.preventDefault(); const f = framingOf(); f.zoom = Math.min(4, Math.max(1, (f.zoom || 1) * (e.deltaY < 0 ? 1.08 : 1 / 1.08)));
    settleFraming(); saveFraming();
  }, { passive: false });
}
$("#photo-zoom").addEventListener("input", () => {
  if (!framingPhoto()) return; startFraming(); if (!framingImage) return;
  framingOf().zoom = Number($("#photo-zoom").value) / 100; settleFraming(); saveFraming();
});
$("#photo-centre").addEventListener("click", () => {
  if (!framingPhoto()) return; startFraming();
  delete editor.crop[editor.shape]; drawFraming(); saveFraming(null);
});
addEventListener("resize", () => { if (framing()) drawFraming(); });

async function previewTemplate() {
  if (state.editorTemplate === "drawing" || (state.edit && state.editorTemplate === "photo")) return;
  const seq = ++editor.previewSeq, body = new FormData(); let path;
  const photo = chosenPhoto(), f = photo && await photo.catch(error => { $("#item-status").textContent = error.message; return null; });
  if (seq !== editor.previewSeq) return;
  if (state.editorTemplate === "photo") { if (!f) return; body.append("file", f); path = "api/render/preview"; }
  else { body.append("values", JSON.stringify(collectFields())); if (f) body.append("file", f); path = `api/templates/${state.editorTemplate}/preview`; }
  body.append("shape", editor.shape); if (state.edit && state.editorTemplate !== "photo") body.append("style", itemStyle(state.edit));
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const r = await fetch(path, { method: "POST", body });
      if (!r.ok) { let detail = r.statusText; try { detail = (await r.json()).detail || detail; } catch (_) { /* not JSON */ } throw Object.assign(new Error(detail), { final: true }); }
      const blob = await r.blob(); if (seq !== editor.previewSeq) return;
      $("#item-preview").style.cssText = ""; $("#item-preview").src = URL.createObjectURL(blob); if ($("#item-status").textContent.startsWith("Preview")) $("#item-status").textContent = "";
      showDesigns(); return;
    } catch (error) {
      if (seq !== editor.previewSeq) return;
      if (error.final || attempt === 1) { $("#item-status").textContent = error.final ? error.message : "Preview could not load. Check the connection to the app."; return; }
      await new Promise(res => setTimeout(res, 600));
    }
  }
}
const closeEditor = () => { editor.previewSeq++; setDrawFull(false); $("#item-preview").style.cssText = ""; $(".mat-window")?.setAttribute("hidden", ""); $("#item-preview").closest(".panel").classList.remove("framing", "wide"); $("#editor").close(); };
/* How a photo looks (light, framing, passe-partout, colours) is saved as you change it, so a screen can show it.
   Closing without saving puts it back to how it was when you opened it. */
const framed = crop => Object.fromEntries(Object.entries(crop || {}).filter(([, f]) => f && !((f.cx ?? 0.5) === 0.5 && (f.cy ?? 0.5) === 0.5 && (f.zoom || 1) === 1)).sort());
const lookOf = (item, adjust = item.adjust, crop = item.crop, mat = item.mat) => structuredClone({
  adjust: { brightness: Number(adjust?.brightness) || 0, contrast: Number(adjust?.contrast) || 0 }, crop: framed(crop), mat: mat || null, colour_style: itemStyle(item) });
const lookNow = () => framingPhoto() ? lookOf(state.edit, { brightness: $("#photo-brightness").value, contrast: $("#photo-contrast").value }, editor.crop, editor.mat) : lookOf(state.edit);
const lookChanged = () => !!state.edit && !!editor.before && JSON.stringify(lookNow()) !== JSON.stringify(editor.before);
async function putLookBack() {
  [framingTimer, matTimer, adjustTimer].forEach(clearTimeout);
  const { adjust, crop, mat, colour_style } = editor.before, path = `designs/${state.edit.id}`;
  $("#item-status").textContent = "Putting it back…";
  if (!framingPhoto()) return api(path, json("PUT", { colour_style }));
  const shapes = Object.fromEntries([...new Set([...Object.keys(editor.crop), ...Object.keys(crop)])].map(shape => [shape, crop[shape] || null]));
  await api(path, json("PUT", { adjust, colour_style, crop: shapes, mat: null }));
  if (mat) await api(path, json("PUT", { mat }));
}
/* Closing without saving asks first, but only when you changed something yourself. */
const leaveEditor = async () => {
  const look = lookChanged();
  if ((editor.dirty || look) && !confirm("Close without saving your changes?")) return;
  if (look) try { await putLookBack(); } catch (error) { $("#item-status").textContent = error.message; return; }
  closeEditor(); if (look) refresh("designs", "devices").catch(() => {});
};
$("#close-editor").addEventListener("click", leaveEditor); $("#cancel-editor").addEventListener("click", leaveEditor);
$("#editor").addEventListener("cancel", e => { if (e.target !== e.currentTarget) return; e.preventDefault(); leaveEditor(); });
// Photo settings have a check of their own, see lookChanged.
["input", "change"].forEach(type => $("#item-form").addEventListener(type, e => { if (e.isTrusted && !e.target.closest("#photo-adjust, .menu")) editor.dirty = true; }));
$("#item-fields").addEventListener("click", e => { if (e.isTrusted && e.target.closest(".swatch, .design, .entity-menu .mi")) editor.dirty = true; });
$("#draw-canvas").addEventListener("pointerdown", () => { editor.dirty = true; });
$("#feed-connect").addEventListener("click", () => openSources());
$("#place-set").addEventListener("click", () => openSources());
$("#settings-dialog").addEventListener("close", async () => {
  if ($("#editor").open && isNote() && !activeSource()) { await firstNote(); return; }
  if ($("#editor").open && wantsRain() && !haMode()) {
    const had = editor.place;
    if (await checkPlace() && editor.place && !had) await fillFromSource(true);
    return;
  }
  if (!$("#editor").open || !wantsFeed()) return;
  const before = editor.feed;
  if (!await checkFeed()) return;
  syncEditorFields(); if (editor.feed && !before) await fillFromSource(true);
});
$("#item-name").addEventListener("input", () => { editor.nameTouched = true; });
// The picked photo, copied once into memory so preview and save always upload it (see photoFile).
let pickedPhoto = null;
const chosenPhoto = () => $("#item-photo").files[0] ? (pickedPhoto ||= photoFile($("#item-photo").files[0])) : null;
$("#item-photo").addEventListener("change", () => { pickedPhoto = null; const f = $("#item-photo").files[0]; if (f && !editor.nameTouched) setField($("#item-name"), f.name.replace(/\.[^.]+$/, "").slice(0, 80)); previewTemplate(); });
$("#item-fields").addEventListener("input", e => {
  if (!editor.nameTouched && ["text", "title", "friendly_name", "calendar", "list", "first", "second", "period"].includes(e.target.name)) setField($("#item-name"), autoName());
  syncDesigns();
  clearTimeout(state.previewTimer); state.previewTimer = setTimeout(previewTemplate, 300);
});
$("#item-fields").addEventListener("change", e => {
  if (["show", "period"].includes(e.target.name)) {
    const had = !$("#live-refresh").disabled; // a source of its own: whether it stays up to date is already chosen
    if (e.target.name === "period") { rainInterval(); syncEditorFields(); }
    if (activeSource()) { clearTimeout(state.previewTimer); fillFromSource(false, had); }
    return;
  }
  if (e.target.name !== "source") return;
  clearTimeout(state.previewTimer); $("#item-status").textContent = ""; syncEditorFields();
  if (activeSource()) { fillFromSource(false); return; }
  if (e.target.value === VAULT) { firstNote(); return; }
  if (wantsFeed() || e.target.value === "manual") { previewTemplate(); return; }
  const key = e.target.value === "Home Assistant todo" ? "todo_entity_id" : e.target.value === "Home Assistant calendar" ? "calendar_entity_id" : null;
  if (key) $(`#item-fields [data-entity-key="${key}"]`)?.click(); else previewTemplate();
});
/* The eye-style icon button switches between the panel version and the original photo. */
function setOriginal(on) {
  const b = $("#show-original"), label = on ? "Show as on the screen" : "Show original";
  b.setAttribute("aria-pressed", String(on)); b.title = label; b.setAttribute("aria-label", label);
}
$("#show-original").addEventListener("click", () => {
  const on = $("#show-original").getAttribute("aria-pressed") !== "true"; setOriginal(on); showSaved();
});
/* ---------- colours: each item has its own style ---------- */
const ITEM_STYLE_HINT = {
  classic: () => "Exactly the picture the PicPak app would send.",
  measured: item => isPhoto(item)
    ? "Mixes the four inks as they were measured on a PicPak panel: orange stays orange, grey stays free of coloured dots. Measured on another frame, so yours may differ a little."
    : "Each colour becomes the ink that looks nearest on a PicPak panel, and greys stay black or white. Letters stay crisp: nothing is dithered.",
  better: item => isPhoto(item)
    ? "Dithered against the colours a real PicPak panel shows: cleaner shadows, fewer loose specks, browns stay brown. Measured on other frames, so yours may differ a little."
    : "Each colour becomes the ink that looks nearest on a real PicPak panel, so in-between colours such as orange or grey pick a better ink. Letters stay crisp: nothing is dithered.",
};
const STYLE_NAME = { measured: "true to the panel", better: "richer colours", classic: "as in the PicPak app" };
const itemStyle = item => STYLE_NAME[item?.colour_style] ? item.colour_style : "classic";
// The item without and with colour correction, in the panel's own colours. Looking changes nothing.
function showCompare() {
  const it = state.edit, view = $("#item-compare-view"); if (!it || view.hidden) return;
  const style = itemStyle(it) === "classic" ? "measured" : itemStyle(it);
  $("#item-compare-name").textContent = `With: ${STYLE_NAME[style]}`; view.classList.toggle("tall", oneShape() === "portrait");
  $$("[data-item-compare]").forEach(img => { img.src = `api/settings/colours/compare/${img.dataset.itemCompare === "without" ? "classic" : style}?item=${enc(it.id)}&shape=${oneShape()}&t=${Date.now()}`; });
}
function openCompare(on) { $("#item-compare-view").hidden = !on; $("#item-compare").setAttribute("aria-expanded", String(on)); $("#item-compare").textContent = on ? "Hide comparison" : "Compare without and with"; showCompare(); }
$("#item-compare").addEventListener("click", () => openCompare($("#item-compare-view").hidden));
// Only for PicPak panels: the inks of other screens have not been measured, so they always render one way.
function showItemStyle(item) {
  $("#photo-colours").hidden = !item || !hasPicPak(); if ($("#photo-colours").hidden) return;
  const style = itemStyle(item);
  $$("[data-item-style]").forEach(b => { const on = b.dataset.itemStyle === style; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); });
  $("#photo-colours-hint").textContent = ITEM_STYLE_HINT[style](item) + (hasOtherPanel() ? " Other kinds of screen show this item as they always do." : "");
}
$$("[data-item-style]").forEach(b => b.addEventListener("click", async () => {
  const it = state.edit; if (!it || b.classList.contains("on")) return;
  const before = it.colour_style || "classic", buttons = $$("[data-item-style]");
  showItemStyle({ ...it, colour_style: b.dataset.itemStyle }); buttons.forEach(x => x.disabled = true);
  try {
    const saved = await api(`designs/${it.id}`, json("PUT", { colour_style: b.dataset.itemStyle }));
    if (state.edit?.id === saved.id) { state.edit = saved; if (isPhoto(saved)) setOriginal(false); showSaved(); }
    refresh("designs").catch(() => {});
  } catch (error) { showItemStyle({ ...it, colour_style: before }); toast(error.message); }
  finally { buttons.forEach(x => x.disabled = false); }
}));
let adjustTimer = null;
["#photo-brightness", "#photo-contrast"].forEach(s => $(s).addEventListener("input", () => {
  if (!state.edit) return; clearTimeout(adjustTimer);
  adjustTimer = setTimeout(() => api(`designs/${state.edit.id}`, json("PUT", { adjust: { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) } }))
    .then(() => { setOriginal(false); showSaved(); }).catch(error => toast(error.message)), 200);
}));
function liveRefreshConfig() {
  // The feed's status is not known (yet): keep the item's own setting.
  const source = activeSource() || (wantsFeed() && state.edit?.source_refresh?.ics && editor.feed === null ? { domain: "ics" } : null)
    || (wantsRain() && state.edit?.source_refresh?.rain && !editor.place ? { domain: "rain" } : null);
  if (!$("#live-refresh").checked || !source) return { enabled: false };
  return { enabled: true, interval_minutes: Number($("#live-interval").value), ...refreshFrom(source) };
}
$("#item-form").addEventListener("submit", async e => {
  e.preventDefault(); const name = $("#item-name").value.trim() || autoName(); $("#item-status").textContent = "Saving…";
  try {
    let saved;
    if (state.editorTemplate === "drawing") {
      const out = await exportDrawing();
      if (state.edit) saved = await api(`designs/${state.edit.id}`, json("PUT", { name, config: { objects: out.objects, shape: out.shape }, image: out.imageUrl, layer: out.layerUrl }));
      else {
        const body = new FormData(); body.append("name", name); body.append("template_id", "drawing"); body.append("values", JSON.stringify({ objects: out.objects, shape: out.shape }));
        body.append("source_refresh", "{}"); body.append("file", out.image, "drawing.png"); body.append("layer", out.layer, "layer.png");
        saved = await api("designs/template", { method: "POST", body });
      }
    } else if (state.edit) {
      const body = { name, config: collectFields(), source_refresh: liveRefreshConfig() };
      if (isPhoto(state.edit)) body.adjust = { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) };
      saved = await api(`designs/${state.edit.id}`, json("PUT", body));
      await saveAlbum(state.edit);
    } else if (state.editorTemplate === "photo") {
      const f = await chosenPhoto(); if (!f) throw new Error("Choose a photo first");
      const body = new FormData(); body.append("name", name); body.append("file", f); saved = await api("designs", { method: "POST", body });
    } else {
      const body = new FormData(); body.append("name", name); body.append("template_id", state.editorTemplate); body.append("values", JSON.stringify(collectFields())); body.append("source_refresh", JSON.stringify(liveRefreshConfig()));
      const f = await chosenPhoto(); if (f) body.append("file", f);
      saved = await api("designs/template", { method: "POST", body });
    }
    const isNew = !state.edit;
    closeEditor(); await refresh("designs", "devices");
    toast(isNew ? "Item added to your library." : "Item saved.");
    if (isNew) openPlace(state.designs.find(d => d.id === saved?.id) || saved);
  } catch (error) { $("#item-status").textContent = error.message; }
});

// Another photo from the album: it starts without the framing of the one before.
onNextPhoto(saved => {
  state.edit = saved; editor.crop = JSON.parse(JSON.stringify(saved.crop || {})); editor.before = lookOf(saved); framingImage = null;
  showAlbum(saved); showSaved(); showCompare();
});

export { openItemEditor, loadEntities };
