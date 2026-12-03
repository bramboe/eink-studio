import { $, state, setField, $$, plural, icon, esc, enc, HOUSINGS } from "./state.js";
import { toast, api, json, designById } from "./api.js";
import { refresh } from "./navigation.js";
import { selectedOrder } from "./screens.js";
import { screenToggles } from "./playlists.js";
import { haMode } from "./library.js";
import { loadEntities } from "./editor.js";

/* ---------- rules ---------- */
function populateRuleForm(rule = null) {
  const select = $("#rule-item"); select.replaceChildren();
  state.designs.forEach(item => { const o = document.createElement("option"); setField(o, item.id); o.textContent = item.name; select.append(o); });
  screenToggles($("#rule-targets"), rule ? rule.target_device_ids || [] : selectedOrder().length ? selectedOrder() : state.devices.slice(0, 1).map(d => d.id), "rule-target");
  renderTriggerFields();
}
// Home Assistant entities the rule can listen to (sensors and binary sensors), loaded once.
const entityList = () => haMode() ? loadEntities("sensor").catch(() => []) : Promise.resolve([]);
const STATE_WORDS = { on: "turns on (open, detected)", off: "turns off (closed, clear)", home: "is home", not_home: "is away" };
function renderTriggerFields() {
  const trigger = $("#rule-trigger-type").value, fields = $("#rule-trigger-fields"); fields.replaceChildren();
  const until = $("#rule-duration").querySelector('option[value="until_change"]'); until.disabled = trigger === "time"; if (trigger === "time" && $("#rule-duration").value === "until_change") setField($("#rule-duration"), "600");
  const field = (label, id, attrs) => { const l = document.createElement("label"); l.className = "fld"; l.innerHTML = `<span class="lbl">${label}</span>`; const i = document.createElement("input"); i.className = "in"; i.id = id; i.required = true; Object.assign(i, attrs); l.append(i); fields.append(l); return i; };
  if (trigger === "time") { field("Every day at", "rule-at", { type: "time" }); return; }
  const entity = field("Entity", "rule-entity", { placeholder: "binary_sensor.front_door", autocomplete: "off" });
  const to = field("Becomes", "rule-to-state", { placeholder: "on", autocomplete: "off" });
  const hint = document.createElement("p"); hint.className = "hint form-span trigger-hint"; fields.append(hint);
  const elist = document.createElement("datalist"); elist.id = "rule-entity-list"; entity.setAttribute("list", elist.id);
  const slist = document.createElement("datalist"); slist.id = "rule-state-list"; to.setAttribute("list", slist.id);
  fields.append(elist, slist);
  entityList().then(list => {
    elist.innerHTML = list.slice(0, 400).map(e => `<option value="${esc(e.entity_id)}">${esc(e.name)}</option>`).join("");
    const sync = () => {
      const e = list.find(x => x.entity_id === entity.value.trim());
      const states = [...new Set([...(e?.entity_id.startsWith("binary_sensor.") ? ["on", "off"] : []), e?.state].filter(v => v && !["unknown", "unavailable"].includes(v)))];
      slist.innerHTML = states.map(v => `<option value="${esc(v)}">${esc(STATE_WORDS[v] || v)}</option>`).join("");
      hint.textContent = e ? `${e.name} is now “${e.state}”. Binary sensors (doors, motion) use on and off.` : "Pick an entity, then the state that should make the rule go off.";
    };
    entity.addEventListener("input", sync); sync();
  });
}
$("#rule-trigger-type").addEventListener("change", renderTriggerFields);
function openRule(rule = null) {
  if (!state.designs.length) return toast("Add an item to your library first.");
  const stateOpt = $("#rule-trigger-type").querySelector('option[value="state"]'); stateOpt.hidden = stateOpt.disabled = !haMode();
  setField($("#rule-id"), rule?.id || ""); setField($("#rule-name"), rule?.name || ""); setField($("#rule-trigger-type"), rule?.trigger?.type || (haMode() ? "state" : "time"));
  setField($("#rule-duration"), String(rule?.duration || 600)); setField($("#rule-quiet-start"), rule?.quiet_start || ""); setField($("#rule-quiet-end"), rule?.quiet_end || "");
  $("#rule-editor-title").textContent = rule ? "Edit rule" : "New rule"; populateRuleForm(rule);
  if (rule?.trigger?.type === "time") setField($("#rule-at"), rule.trigger.at); else if (rule) { setField($("#rule-entity"), rule.trigger.entity_id); setField($("#rule-to-state"), rule.trigger.to_state); }
  if (rule) setField($("#rule-item"), rule.design_id);
  $("#rule-save-status").textContent = ""; $("#rule-editor").hidden = false; $("#new-rule").hidden = true; $("#rule-editor").scrollIntoView({ block: "start", behavior: "smooth" }); $("#rule-name").focus();
}
const closeRule = () => { $("#rule-editor").hidden = true; $("#new-rule").hidden = $("#page-rules").hidden; };
$("#new-rule").addEventListener("click", () => openRule()); $$(".close-rule").forEach(el => el.addEventListener("click", closeRule));
$("#rule-form").addEventListener("submit", async e => {
  e.preventDefault(); const type = $("#rule-trigger-type").value;
  const trigger = type === "time" ? { type, at: $("#rule-at").value } : { type, entity_id: $("#rule-entity").value.trim(), to_state: $("#rule-to-state").value.trim() };
  const id = $("#rule-id").value, existing = id ? state.rules.find(r => r.id === id) : null;
  const body = { name: $("#rule-name").value.trim(), design_id: $("#rule-item").value, trigger, target_device_ids: $$("#rule-targets input:checked").map(i => i.value), duration: $("#rule-duration").value === "until_change" ? "until_change" : Number($("#rule-duration").value), quiet_start: $("#rule-quiet-start").value || null, quiet_end: $("#rule-quiet-end").value || null, example: false, enabled: existing ? existing.enabled !== false : true };
  try { await api(`rules${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("rules"); closeRule(); toast("Rule saved."); }
  catch (error) { $("#rule-save-status").textContent = error.message; }
});
const durationLabel = d => d === "until_change" ? "until it changes back" : d >= 60 ? "for " + plural(Math.round(d / 60), "minute", "minutes") : "for " + plural(d, "second", "seconds");
let names = {}, classes = {};
const VERBS = {
  door: ["opens", "closes"], garage_door: ["opens", "closes"], window: ["opens", "closes"], opening: ["opens", "closes"],
  motion: ["detects motion", "is clear"], occupancy: ["detects someone", "is clear"], presence: ["detects someone", "is clear"],
};
function whenText(t) {
  if (t.type === "time") return `Every day at <b>${esc(t.at)}</b>`;
  const name = names[t.entity_id] || t.entity_id, verbs = VERBS[classes[t.entity_id]] || ["turns on", "turns off"];
  const word = { on: verbs[0], off: verbs[1] }[t.to_state];
  return `<b>${esc(name)}</b> ${word ? esc(word) : `becomes <b>“${esc(t.to_state)}”</b>`}`;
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
      <div class="r-body">${item ? `<img alt="" loading="lazy" src="api/designs/${enc(item.id)}/preview?v=${enc(item.updated_at || "")}">` : "<div></div>"}
        <ol class="r-flow">
          <li><span class="k">When</span><span>${whenText(rule.trigger)}</span></li>
          <li><span class="k">Show</span><span><b>${esc(item?.name || "Missing item")}</b> ${esc(durationLabel(rule.duration))}</span></li>
          <li><span class="k">On</span><span class="r-screens">${screens.length ? screens.map(d => `<span class="sdot" style="--h:${(HOUSINGS[d.case_color] || HOUSINGS.black).h}"><i></i>${esc(d.name)}</span>`).join("") : '<span class="muted">No screens chosen</span>'}</span></li>
          <li><span class="k">Then</span><span>Back to the playlist or photo${rule.quiet_start && rule.quiet_end ? ` · quiet ${esc(rule.quiet_start)}–${esc(rule.quiet_end)}` : ""}</span></li>
        </ol></div>
      <div class="r-foot"><button type="button" class="btn tint a-test">${icon("show")}Test now</button><span class="grow"></span><button type="button" class="btn text a-edit">Edit</button><button type="button" class="btn text warn a-del">Delete</button></div>`;
    c.querySelector(".sw").onchange = async e => { try { await api(`rules/${rule.id}`, json("PUT", { ...rule, enabled: e.target.checked })); await refresh("rules"); } catch (error) { toast(error.message); e.target.checked = !e.target.checked; } };
    c.querySelector(".a-test").onclick = async () => { try { await api(`rules/${rule.id}/test`, { method: "POST" }); await refresh("devices"); toast(`Shown on ${plural(screens.length, "screen", "screens")} for a moment.`); } catch (error) { toast(error.message); } };
    c.querySelector(".a-edit").onclick = () => openRule(rule);
    c.querySelector(".a-del").onclick = async () => { if (!confirm(`Delete rule “${rule.name}”?`)) return; try { await api(`rules/${rule.id}`, { method: "DELETE" }); await refresh("rules"); } catch (error) { toast(error.message); } };
    list.append(c);
  });
}

export { renderRules };
