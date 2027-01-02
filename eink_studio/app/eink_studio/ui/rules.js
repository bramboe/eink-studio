import { $, state, setField, $$, plural, icon, esc, enc, HOUSINGS, isWifi, isFrame, previewV, typeOf } from "./state.js";
import { toast, api, json, designById } from "./api.js";
import { refresh } from "./navigation.js";
import { selectedOrder } from "./screens.js";
import { screenToggles } from "./playlists.js";
import { haMode } from "./library.js";
import { loadEntities } from "./editor.js";
import { undoToast } from "./on-screen.js";
import { mayDrop } from "./unsaved.js";
import { ALL, BIN_RULE, DAYS } from "./playlist-times.js";

/* ---------- rules ---------- */
/* What people use rules for most. Each fills in the form; all of it can be changed. */
const STARTS = [
  { label: "An appliance is done", hint: "For a washing machine, a dryer or a dishwasher on a plug that measures its power. Pick that power sensor, and a number a little above what it uses when it stands still.",
    rule: { name: "Laundry done", trigger: { type: "state", entity_ids: [""], below: 5, for_minutes: 3 }, duration: "until_press" }, message: { title: "The laundry is done", text: "Press the button when you have seen this", colour: "red" } },
  { label: "Left open too long", hint: "Pick the sensors of your windows and doors. The message names the ones that are open, for as long as they are.",
    rule: { name: "Left open", trigger: { type: "state", entity_ids: [""], to_state: "on", for_minutes: 10 }, duration: "until_change" }, message: { title: "Still open: {name}", text: "", colour: "yellow" } },
  { label: "A value is too high", hint: "For a freezer, the humidity in a bathroom or the CO₂ in a bedroom. Pick the sensor and the highest value that is still fine.",
    rule: { name: "Too high", trigger: { type: "state", entity_ids: [""], above: "", for_minutes: 10 }, duration: "until_change" }, message: { title: "{name}: {value}", text: "Higher than it should be", colour: "red" } },
  { label: "A chore at a fixed time", time: true, hint: "It stays on the screens until someone has done it and presses the button.",
    rule: { name: "Bins", trigger: { type: "time", at: "19:00", days: [0] }, duration: "until_press" }, message: { title: "Put the bins out", text: "Press the button when it is done", colour: "black" } },
];
const isMessage = item => item?.template === "notification";
const ownWords = () => !$("#rule-message").hidden;
function populateRuleForm(rule = null) {
  const select = $("#rule-item"); select.replaceChildren(new Option("A message you write here", ""));
  const library = document.createElement("optgroup"); library.label = "From your library";
  state.designs.forEach(item => { const o = document.createElement("option"); setField(o, item.id); o.textContent = item.name; library.append(o); });
  if (state.designs.length) select.append(library);
  setField(select, rule ? rule.design_id || "" : state.designs.find(item => !isMessage(item))?.id || "");
  screenToggles($("#rule-targets"), rule ? rule.target_device_ids || [] : selectedOrder().length ? selectedOrder() : state.devices.slice(0, 1).map(d => d.id), "rule-target");
  renderTriggerFields();
}
// Home Assistant entities the rule can listen to, loaded once. "sensor" brings the binary sensors along.
const entityList = () => haMode() ? Promise.all(["light", "sensor", "person", "switch", "input_boolean"].map(d => loadEntities(d).catch(() => []))).then(lists => lists.flat()) : Promise.resolve([]);
const ON_OFF = /^(binary_sensor|light|switch|input_boolean)\./, PERSON = /^person\./;
const triggerEntities = t => t.entity_ids || [t.entity_id];
const pickedEntities = () => $$("#rule-entities input").map(i => i.value.trim()).filter(Boolean);
let addEntityRow = () => {};
let findTriggered = () => [], syncTrigger = () => {};
const WAITS = [0, 1, 3, 5, 10, 15, 30, 60, 120, 240], timeText = minutes => minutes % 60 ? plural(minutes, "minute", "minutes") : plural(minutes / 60, "hour", "hours");
const waitOption = minutes => new Option(minutes ? `When it stays so for ${timeText(minutes)}` : "Right away", minutes);
/* A rule that saves another time than the form offers, made by AI for example, keeps it. */
function setWait(minutes) {
  const select = $("#rule-for"); if (!select) return;
  if (!WAITS.includes(minutes)) select.append(waitOption(minutes));
  setField(select, String(minutes));
}
const STATE_WORDS = { on: "turns on (open, detected)", off: "turns off (closed, clear)", home: "is home", not_home: "is away" };
function renderTriggerFields() {
  const trigger = $("#rule-trigger-type").value, fields = $("#rule-trigger-fields"); fields.replaceChildren();
  findTriggered = () => []; syncTrigger = () => {};
  // One way of ending belongs to a time, the other to something in Home Assistant.
  for (const [ends, type] of [["until_change", "state"], ["until_time", "time"]]) {
    const option = $(`#rule-duration option[value="${ends}"]`); option.disabled = option.hidden = trigger !== type;
    if (trigger !== type && $("#rule-duration").value === ends) setField($("#rule-duration"), "600");
  }
  renderUntil();
  const field = (label, id, attrs) => { const l = document.createElement("label"); l.className = "fld"; l.innerHTML = `<span class="lbl">${label}</span>`; const i = document.createElement("input"); i.className = "in"; i.id = id; i.required = true; Object.assign(i, attrs); l.append(i); fields.append(l); return i; };
  if (trigger === "time") {
    field("At", "rule-at", { type: "time" });
    const which = document.createElement("label"); which.className = "fld"; which.id = "rule-waste-field";
    which.innerHTML = `<span class="lbl">Which days</span><select class="in" id="rule-waste"><option value="">Days of the week</option>${Object.entries(WASTE).map(([value, text]) => `<option value="${value}">${text}</option>`).join("")}</select>`;
    fields.append(which); $("select", which).onchange = renderDays;
    const days = document.createElement("div"); days.className = "group form-span"; days.id = "rule-days-field"; days.innerHTML = `<span class="lbl">On these days</span><div class="toggles pl-days" id="rule-days" role="group" aria-label="Days">${DAYS.map((d, i) => `<label class="tg"><input type="checkbox" value="${i}" checked>${d}</label>`).join("")}</div>`;
    fields.append(days); renderDays(); return;
  }
  const box = document.createElement("div"); box.className = "fld rule-entities"; box.id = "rule-entities"; box.setAttribute("role", "group"); box.setAttribute("aria-label", "Lights, people or sensors");
  box.innerHTML = '<span class="lbl">Lights, people or sensors</span><div class="re-rows"></div><button type="button" class="btn text re-add">Add another</button>';
  fields.append(box);
  const change = document.createElement("label"); change.className = "fld";
  change.innerHTML = '<span class="lbl">What happens</span><select class="in" id="rule-change"><option value="to_state">It becomes</option><option value="above">It goes above</option><option value="below">It goes below</option></select>'; fields.append(change);
  const to = field("State", "rule-to-state", { placeholder: "on", autocomplete: "off" });
  $("#rule-change").onchange = () => {
    const number = $("#rule-change").value !== "to_state", was = to.type;
    $(".lbl", to.closest(".fld")).textContent = number ? "Number" : "State";
    Object.assign(to, number ? { type: "number", step: "any", placeholder: "25" } : { type: "text", placeholder: "on" });
    if (was !== to.type) setField(to, ""); sync();
  };
  const wait = document.createElement("label"); wait.className = "fld"; wait.innerHTML = '<span class="lbl">The rule goes off</span><select class="in" id="rule-for"></select>'; $("select", wait).append(...WAITS.map(waitOption)); fields.append(wait);
  const which = document.createElement("label"); which.className = "fld"; which.id = "rule-match-field";
  which.innerHTML = '<span class="lbl">Goes off when</span><select class="in" id="rule-match"><option value="any">One of them does this</option><option value="all">All of them are like this</option></select>'; fields.append(which);
  const hint = document.createElement("p"); hint.className = "hint form-span trigger-hint"; fields.append(hint);
  const elist = document.createElement("datalist"); elist.id = "rule-entity-list";
  const slist = document.createElement("datalist"); slist.id = "rule-state-list"; to.setAttribute("list", slist.id);
  fields.append(elist, slist);
  let list = [];
  const sync = () => {
    const rows = $$(".re-row", box), found = pickedEntities().map(id => list.find(x => x.entity_id === id)).filter(Boolean);
    which.hidden = rows.length < 2; rows.forEach(row => { $(".re-out", row).hidden = rows.length < 2; });
    const states = [...new Set([...(found.some(e => ON_OFF.test(e.entity_id)) ? ["on", "off"] : []), ...(found.some(e => PERSON.test(e.entity_id)) ? ["home", "not_home"] : []), ...found.map(e => e.state)].filter(v => v && !["unknown", "unavailable"].includes(v)))];
    slist.innerHTML = states.map(v => `<option value="${esc(v)}">${esc(STATE_WORDS[v] || v)}</option>`).join("");
    const number = $("#rule-change").value !== "to_state", odd = number && found.find(e => e.state === "" || Number.isNaN(Number(e.state)));
    hint.textContent = odd ? `${odd.name} is now “${odd.state}”. That is not a number, so it cannot go above or below one.`
      : found.length === 1 ? `${found[0].name} is now “${found[0].state}”.${number ? " The rule goes off when it passes the number, not again while it stays there." : PERSON.test(found[0].entity_id) ? " A person uses home and not_home." : " Lights and binary sensors (doors, motion) use on and off."}`
      : found.length ? `Now: ${found.map(e => `${e.name} “${e.state}”`).join(", ")}.` : "Pick a light, a person or a sensor, then what should make the rule go off.";
    // A rule that tells about something that happens does not start with how it is when you save it.
    const duration = $("#rule-duration").value, news = duration === "until_press" || (duration !== "until_change" && $("#rule-for").value !== "0"), limit = Number(to.value);
    const so = e => to.value !== "" && (!number ? e.state === to.value.trim() : e.state !== "" && ($("#rule-change").value === "above" ? Number(e.state) > limit : Number(e.state) < limit));
    if (news && !odd && found.some(so)) hint.textContent += " That is so already, so the rule goes off the next time.";
  };
  syncTrigger = sync; to.addEventListener("input", sync);
  findTriggered = () => { const found = pickedEntities().map(id => list.find(x => x.entity_id === id) || { entity_id: id, name: id, state: "" }); return $("#rule-match").value === "all" ? found : found.slice(0, 1); };
  addEntityRow = (value = "") => {
    const row = document.createElement("div"); row.className = "re-row";
    row.innerHTML = `<input class="in" required autocomplete="off" placeholder="light.kitchen" list="rule-entity-list" aria-label="Entity"><button type="button" class="btn icon re-out" aria-label="Remove this entity">${icon("x")}</button>`;
    const input = $("input", row); setField(input, value); input.addEventListener("input", sync);
    $(".re-out", row).onclick = () => { row.remove(); sync(); $("input", box).focus(); };
    $(".re-rows", box).append(row); sync(); return input;
  };
  $(".re-add", box).onclick = () => addEntityRow().focus();
  addEntityRow();
  entityList().then(l => {
    list = l; elist.innerHTML = list.slice(0, 600).map(e => `<option value="${esc(e.entity_id)}">${esc(e.name)}</option>`).join(""); sync(); previewMessage();
  });
}
$("#rule-trigger-type").addEventListener("change", renderTriggerFields);
/* A waste item knows its own days, so a rule can follow those. */
const WASTE = { day_before: "The day before a bin goes out", day_of: "The day a bin goes out" };
const isWaste = () => typeOf(state.designs.find(d => d.id === $("#rule-item").value) || {}) === "waste";
function renderDays() {
  const which = $("#rule-waste"); if (!which) return;
  $("#rule-waste-field").hidden = !isWaste(); if (!isWaste()) setField(which, "");
  $("#rule-days-field").hidden = !!which.value;
}
function renderUntil() {
  const on = $("#rule-duration").value === "until_time"; $("#rule-until-field").hidden = !on; $("#rule-until").required = on;
}
$("#rule-duration").addEventListener("change", renderUntil);
/* A new rule for a waste item starts as most people need it: from the evening before until the bin is emptied. */
function binTimes() {
  if (isWaste() && !$("#rule-id").value && !($("#rule-trigger-type").value === "time" && $("#rule-at").value)) {
    setField($("#rule-trigger-type"), "time"); renderTriggerFields();
    setField($("#rule-at"), BIN_RULE.at); setField($("#rule-waste"), BIN_RULE.waste); setField($("#rule-duration"), "until_time"); setField($("#rule-until"), BIN_RULE.until);
  }
  renderDays(); renderUntil();
}
$("#rule-item").addEventListener("change", binTimes);
/* ---------- the message of a rule ---------- */
const readMessage = () => ({ title: $("#rule-title").value.trim(), text: $("#rule-text").value.trim(), colour: $("#rule-colour").value });
function setMessage(message) { setField($("#rule-title"), message?.title || ""); setField($("#rule-text"), message?.text || ""); setField($("#rule-colour"), message?.colour || "red"); }
/* Words of your own, for a new message and for one from the library. */
function renderMessage() {
  const item = designById($("#rule-item").value), box = $("#rule-message"), id = $("#rule-id").value;
  box.hidden = !!item && !isMessage(item); $("#rule-title").required = !box.hidden;
  $("#rule-places").hidden = $("#rule-trigger-type").value === "time";
  const others = item ? [...state.rules.filter(r => r.design_id === item.id && r.id !== id), ...state.playlists.filter(p => p.design_ids?.includes(item.id))].map(x => `“${x.name}”`) : [];
  const hint = $("#rule-message-hint"); hint.hidden = !others.length;
  hint.textContent = others.length ? `${others.join(" and ")} ${others.length === 1 ? "shows" : "show"} this message too, so what you change here changes there.` : "";
  previewMessage();
}
let previewing = 0, previewTimer;
function previewMessage() {
  clearTimeout(previewTimer); if (!ownWords()) return;
  previewTimer = setTimeout(async () => {
    const seq = ++previewing, message = readMessage(), item = designById($("#rule-item").value), about = findTriggered();
    const words = { ...(isMessage(item) ? item.config : {}), title: message.title || $("#rule-title").placeholder, subtitle: message.text, header_colour: message.colour, about_at: localNow() };
    words.about_name = about.map(e => e.name).join(", "); words.about_value = about.map(e => e.value ? `${e.value}${/^[°%]/.test(e.unit) ? "" : " "}${e.unit || ""}`.trim() : e.state).join(", ");
    const body = new FormData(); body.append("values", JSON.stringify(words));
    try {
      const reply = await fetch("api/templates/notification/preview", { method: "POST", body }); if (!reply.ok || seq !== previewing) return;
      const img = $("#rule-preview"), was = img.src; img.src = URL.createObjectURL(await reply.blob()); if (was.startsWith("blob:")) URL.revokeObjectURL(was);
    } catch (_) { /* the form works without it */ }
  }, 250);
}
const localNow = () => { const now = new Date(); return new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
$("#rule-item").addEventListener("change", () => {
  const item = designById($("#rule-item").value);
  if (isMessage(item)) setMessage(messageOf(item));
  renderMessage();
});
const messageOf = item => ({ title: item.config?.title, text: item.config?.subtitle ?? item.config?.message, colour: item.config?.header_colour });
$("#rule-message").addEventListener("input", previewMessage);
/* {name} and {value} go where you were typing. */
let typedIn = null;
["#rule-title", "#rule-text"].forEach(id => $(id).addEventListener("focus", e => { typedIn = e.target; }));
$$("#rule-places button").forEach(b => b.addEventListener("click", () => {
  const field = typedIn || $("#rule-title"), at = field.selectionStart ?? field.value.length, end = field.selectionEnd ?? at;
  field.setRangeText(b.dataset.place, at, end, "end"); field.focus(); field.dispatchEvent(new Event("input", { bubbles: true }));
}));
/* What the form says now, as the app saves it. */
function readRule() {
  const type = $("#rule-trigger-type").value, id = $("#rule-id").value, existing = id ? state.rules.find(r => r.id === id) : null;
  const days = $$("#rule-days input:checked").map(i => Number(i.value)), change = $("#rule-change")?.value, value = $("#rule-to-state")?.value.trim();
  const waste = $("#rule-waste")?.value, ends = $("#rule-duration").value, until = ends === "until_time" ? { until: $("#rule-until").value } : {};
  const trigger = type === "time" ? { type, at: $("#rule-at").value, ...until, ...(waste ? { waste } : { days }) } : { type, entity_ids: pickedEntities(), match: $("#rule-match").value, for_minutes: Number($("#rule-for").value), [change]: change === "to_state" ? value : value === "" ? null : Number(value) };
  const words = ownWords() ? { message: readMessage() } : {};
  return { name: $("#rule-name").value.trim(), design_id: $("#rule-item").value || null, ...words, trigger, target_device_ids: $$("#rule-targets input:checked").map(i => i.value), ...(ends === "until_time" ? {} : { duration: Number(ends) || ends }), quiet_start: $("#rule-quiet-start").value || null, quiet_end: $("#rule-quiet-end").value || null, example: false, enabled: existing ? existing.enabled !== false : true };
}
/* What the app would refuse, said before you send it. */
function missing(rule) {
  if (rule.trigger.type === "time" && rule.trigger.until === rule.trigger.at) return ["Choose another time for it to end than to begin.", "#rule-until"];
  if (rule.trigger.days && !rule.trigger.days.length) return ["Choose at least one day.", "#rule-days input"];
  if (rule.enabled && !rule.target_device_ids.length) return ["Choose at least one screen.", "#rule-targets input"];
  if (!rule.quiet_start !== !rule.quiet_end) return ["Fill in both quiet hours, or leave both empty.", rule.quiet_start ? "#rule-quiet-end" : "#rule-quiet-start"];
  return null;
}
let opened = "";
const changed = () => !$("#rule-editor").hidden && JSON.stringify(readRule()) !== opened;
function openRule(rule = null) {
  if (!mayDrop(changed())) return;
  renderStarts(rule); fillRule(rule);
  $("#rule-editor-title").textContent = rule ? "Edit rule" : "New rule";
  $("#rule-editor").hidden = false; $("#new-rule").hidden = true; $("#rule-editor").scrollIntoView({ block: "start", behavior: "smooth" }); $("#rule-name").focus();
}
function renderStarts(rule) {
  const box = $("#rule-starts"), row = $(".rule-starts", box), hint = $("#rule-start-hint"); box.hidden = !!rule; hint.hidden = true;
  row.replaceChildren(...STARTS.filter(start => start.time || haMode()).map(start => {
    const b = document.createElement("button"); b.type = "button"; b.className = "btn outline"; b.textContent = start.label; b.setAttribute("aria-pressed", "false");
    b.onclick = () => {
      if (!mayDrop(changed())) return;
      fillRule({ ...start.rule, target_device_ids: $$("#rule-targets input:checked").map(i => i.value) }, start.message);
      $$("button", row).forEach(x => x.setAttribute("aria-pressed", String(x === b))); hint.textContent = start.hint; hint.hidden = false;
    };
    return b;
  }));
}
/* Put a rule in the form: a saved one, a start with its message, or nothing yet. */
function fillRule(rule = null, message = null) {
  const stateOpt = $("#rule-trigger-type").querySelector('option[value="state"]'); stateOpt.hidden = stateOpt.disabled = !haMode();
  setField($("#rule-id"), rule?.id || ""); setField($("#rule-name"), rule?.name || ""); setField($("#rule-trigger-type"), rule?.trigger?.type || (haMode() ? "state" : "time"));
  setField($("#rule-duration"), rule?.trigger?.until ? "until_time" : String(rule?.duration || 600)); setField($("#rule-until"), rule?.trigger?.until || ""); setField($("#rule-quiet-start"), rule?.quiet_start || ""); setField($("#rule-quiet-end"), rule?.quiet_end || "");
  populateRuleForm(rule);
  if (rule?.trigger?.type === "time") { setField($("#rule-at"), rule.trigger.at); $$("#rule-days input").forEach(i => { i.checked = (rule.trigger.days || ALL).includes(Number(i.value)); }); } else if (rule) {
    $("#rule-entities .re-rows").replaceChildren(); triggerEntities(rule.trigger).forEach(id => addEntityRow(id));
    setField($("#rule-match"), rule.trigger.match || "any"); const change = ["above", "below"].find(key => rule.trigger[key] != null) || "to_state";
    setField($("#rule-change"), change); $("#rule-change").onchange(); setField($("#rule-to-state"), String(rule.trigger[change] ?? "")); setWait(rule.trigger.for_minutes || 0);
  }
  const item = designById(rule?.design_id); setMessage(message || (isMessage(item) ? messageOf(item) : null));
  $("#rule-form details").open = !!(rule?.quiet_start || rule?.quiet_end);
  if (rule && $("#rule-waste")) setField($("#rule-waste"), rule.trigger.waste || "");
  binTimes();
  $("#rule-save-status").textContent = ""; renderMessage(); syncTrigger(); renderRuleFrames();
  opened = JSON.stringify(readRule());
}
/* A frame sleeps between its check-ins; say when it will show this. */
function renderRuleFrames() {
  const note = $("#rule-frames"), chosen = $$("#rule-targets input:checked").map(i => i.value);
  const frames = state.devices.filter(d => chosen.includes(d.id) && isWifi(d)), most = Math.max(0, ...frames.map(d => d.settings?.checkin_minutes || 0));
  const press = $("#rule-duration").value === "until_press", several = chosen.length > 1;
  const one = frames.length === 1, stays = Number($("#rule-duration").value) ? " Its time starts when it is on the frame." : "";
  const leaves = press ? `A single press on ${several ? "one of these screens takes the message away on all of them" : "the button takes the message away"}, and does nothing else then. You can also take it away in the app.${several && most ? " A frame that sleeps follows at its next check-in." : ""}` : "";
  note.hidden = !most && !press;
  note.textContent = !most ? leaves : ($("#rule-trigger-type").value === "time" ? `${one ? "The frame wakes" : "The frames wake"} up for this, a minute or two after the time you choose.${stays}`
    : `${one ? "The frame shows" : "The frames show"} this at the next check-in, up to ${plural(most, "minute", "minutes")} later.${stays}`) + (leaves && ` ${leaves}`);
}
$("#rule-form").addEventListener("change", () => { renderRuleFrames(); syncTrigger(); $("#rule-places").hidden = $("#rule-trigger-type").value === "time"; previewMessage(); });
const closeRule = () => { $("#rule-editor").hidden = true; $("#new-rule").hidden = $("#page-rules").hidden; };
$("#new-rule").addEventListener("click", () => openRule()); $$(".close-rule").forEach(el => el.addEventListener("click", () => { if (mayDrop(changed())) closeRule(); }));
$("#rule-form").addEventListener("submit", async e => {
  e.preventDefault(); const id = $("#rule-id").value, body = readRule(), wrong = missing(body), field = wrong && $(wrong[1]);
  if (wrong) { $("#rule-save-status").textContent = wrong[0]; if (field?.closest("details")) field.closest("details").open = true; field?.focus(); return; }
  try { await api(`rules${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("rules", "designs"); closeRule(); toast("Rule saved."); }
  catch (error) { $("#rule-save-status").textContent = error.message; }
});
const durationLabel = (d, until) => until ? `until ${until}` : d === "until_change" ? "until it changes back" : d === "until_press" ? "until someone presses the button" : d >= 3600 ? "for " + plural(d / 3600, "hour", "hours") : d >= 60 ? "for " + plural(Math.round(d / 60), "minute", "minutes") : "for " + plural(d, "second", "seconds");
let names = {}, classes = {};
const VERBS = {
  door: ["opens", "closes"], garage_door: ["opens", "closes"], window: ["opens", "closes"], opening: ["opens", "closes"],
  motion: ["detects motion", "is clear"], occupancy: ["detects someone", "is clear"], presence: ["detects someone", "is clear"],
};
const dayNames = days => !days ? "Every day" : String(days) === "0,1,2,3,4" ? "Weekdays" : String(days) === "5,6" ? "Weekends" : days.map(d => DAYS[d]).join(", ");
function whenText(t) {
  const all = t.match === "all" && triggerEntities(t).length > 1;
  return happens(t) + (t.for_minutes ? `${all ? "" : " and stays so"} for <b>${timeText(t.for_minutes)}</b>` : "");
}
function happens(t) {
  if (t.waste) return `${WASTE[t.waste]}, at <b>${esc(t.at)}</b>`;
  if (t.type === "time") return `${dayNames(t.days)} at <b>${esc(t.at)}</b>`;
  const ids = triggerEntities(t), called = ids.map(id => names[id] || id);
  const level = ["above", "below"].find(key => t[key] != null), goes = level && `${level} <b>${esc(t[level])}</b>`;
  const become = `<b>“${esc(t.to_state)}”</b>`, onOff = ["on", "off"].includes(t.to_state) && ids.every(id => ON_OFF.test(id));
  if (ids.length > 1) {
    const some = called.length > 4 ? [...called.slice(0, 3), `${called.length - 3} more`] : called, all = t.match === "all";
    const text = `<b>${esc(some.slice(0, -1).join(", "))}</b> ${all ? "and" : "or"} <b>${esc(some.at(-1))}</b>`;
    if (level) return all ? `${text} are all ${goes}` : `${text} goes ${goes}`;
    const kinds = [...new Set(ids.map(id => classes[id]))], verb = kinds.length === 1 && VERBS[kinds[0]]?.[t.to_state === "on" ? 0 : 1];
    return all ? `${text} are all ${onOff ? t.to_state : become}` : `${text} ${onOff ? verb || `turns ${t.to_state}` : `becomes ${become}`}`;
  }
  const verbs = VERBS[classes[ids[0]]] || ["turns on", "turns off"], word = { on: verbs[0], off: verbs[1] }[t.to_state];
  if (level) return `<b>${esc(called[0])}</b> goes ${goes}`;
  if (PERSON.test(ids[0]) && ["home", "not_home"].includes(t.to_state)) return `<b>${esc(called[0])}</b> ${t.to_state === "home" ? "comes home" : "leaves home"}`;
  return `<b>${esc(called[0])}</b> ${word ? esc(word) : `becomes ${become}`}`;
}
/* A simulated screen shows it at once; a frame sleeps until its next check-in. */
function testedText(screens, rule) {
  const frames = screens.filter(isFrame), now = screens.length - frames.length;
  const later = frames.length === 1 ? "The frame shows it at its next check-in. Tap its button to wake it now." : "The frames show it at their next check-in. Tap a button to wake one now.";
  return !frames.length ? `Shown on ${plural(now, "screen", "screens")} ${rule.duration === "until_press" ? "until someone presses the button" : "for a moment"}.` : now ? `Shown on ${plural(now, "screen", "screens")}. ${later}` : later;
}
async function addExampleRule() {
  try { await api("rules/example", { method: "POST" }); await refresh("rules"); toast("Example rule added. It is off until you turn it on."); }
  catch (error) { toast(error.message); }
}
function renderRules() {
  const list = $("#rule-list"); list.replaceChildren(); $("#rule-count").textContent = state.rules.length ? String(state.rules.length) : "";
  if (haMode() && !Object.keys(names).length && state.rules.some(r => r.trigger.type === "state"))
    entityList().then(l => { if (!l.length) return; names = Object.fromEntries(l.map(e => [e.entity_id, e.name])); classes = Object.fromEntries(l.map(e => [e.entity_id, e.device_class])); renderRules(); });
  if(state.ruleScreen){const clear=document.createElement("button"); clear.className="btn text"; clear.textContent="Show all rules"; clear.onclick=()=>{state.ruleScreen=null;renderRules();};list.append(clear);}
  if (!state.rules.length) {
    list.innerHTML = '<div class="card empty-card rule-empty"><p>No rules yet. Start from an example, or make your own with New rule.</p><button type="button" class="btn tint">Add an example rule</button></div>';
    list.querySelector("button").onclick = addExampleRule; return;
  }
  state.rules.filter(r => !state.ruleScreen || (r.enabled && r.target_device_ids?.includes(state.ruleScreen))).forEach(rule => {
    const item = designById(rule.design_id), on = rule.enabled !== false, time = rule.trigger.type === "time";
    const screens = state.devices.filter(d => (rule.target_device_ids || []).includes(d.id));
    const c = document.createElement("article"); c.className = "card rule" + (on ? "" : " off");
    c.innerHTML = `<div class="r-head"><span class="r-ic">${icon(time ? "cal" : "bell")}</span><div class="grow"><h3>${esc(rule.name)}${rule.example ? ' <span class="chip accent">Example</span>' : ""}</h3>
        <div class="r-sub">${on ? "On" : "Off"} · ${time ? "Time of day" : "Home Assistant"}</div></div><input type="checkbox" class="sw" aria-label="Rule on"${on ? " checked" : ""}></div>
      ${rule.example && !on ? '<p class="banner r-note">This example is off, so it never takes over a screen by itself. Press Test now to see it, change it with Edit, or switch it on.</p>' : ""}
      <div class="r-body">${item ? `<img alt="" loading="lazy" src="api/designs/${enc(item.id)}/preview?v=${previewV(item)}">` : "<div></div>"}
        <ol class="r-flow">
          <li><span class="k">When</span><span>${whenText(rule.trigger)}</span></li>
          <li><span class="k">Show</span><span><b>${esc(item?.name || "Missing item")}</b> ${esc(durationLabel(rule.duration, rule.trigger.until))}</span></li>
          <li><span class="k">On</span><span class="r-screens">${screens.length ? screens.map(d => `<span class="sdot" style="--h:${(HOUSINGS[d.case_color] || HOUSINGS.black).h}"><i></i>${esc(d.name)}</span>`).join("") : '<span class="muted">No screens chosen</span>'}</span></li>
          <li><span class="k">Then</span><span>Back to the playlist or photo${rule.quiet_start && rule.quiet_end ? ` · quiet ${esc(rule.quiet_start)}–${esc(rule.quiet_end)}` : ""}</span></li>
        </ol></div>
      <div class="r-foot"><button type="button" class="btn tint a-test">${icon("show")}Test now</button><span class="grow"></span><button type="button" class="btn text a-edit">Edit</button><button type="button" class="btn text warn a-del">Delete</button></div>`;
    c.querySelector(".sw").onchange = async e => { try { await api(`rules/${rule.id}`, json("PUT", { ...rule, enabled: e.target.checked })); await refresh("rules"); } catch (error) { toast(error.message); e.target.checked = !e.target.checked; } };
    c.querySelector(".a-test").onclick = async () => { try { await api(`rules/${rule.id}/test`, { method: "POST" }); await refresh("devices"); toast(testedText(screens, rule)); } catch (error) { toast(error.message); } };
    c.querySelector(".a-edit").onclick = () => openRule(rule);
    c.querySelector(".a-del").onclick = async () => { if (!confirm(`Delete rule “${rule.name}”?${on && screens.length ? ` It no longer takes over ${screens.length === 1 ? screens[0].name : `${screens.length} screens`}.` : ""}`)) return;
      try { await api(`rules/${rule.id}`, { method: "DELETE" }); await refresh("rules"); undoToast("Rule deleted.", async () => { await api(`rules/${rule.id}/undo-delete`, { method: "POST" }); await refresh("rules"); }); } catch (error) { toast(error.message); } };
    list.append(c);
  });
}

export { renderRules };
