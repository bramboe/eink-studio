import { $, state, setField, $$, plural, icon, esc, enc, HOUSINGS } from "./state.js";
import { toast, api, json, designById } from "./api.js";
import { refresh } from "./navigation.js";
import { selectedOrder } from "./screens.js";
import { screenToggles } from "./playlists.js";

/* ---------- rules ---------- */
function populateRuleForm(rule = null) {
  const select = $("#rule-item"); select.replaceChildren();
  state.designs.forEach(item => { const o = document.createElement("option"); setField(o, item.id); o.textContent = item.name; select.append(o); });
  screenToggles($("#rule-targets"), rule ? rule.target_device_ids || [] : selectedOrder().length ? selectedOrder() : state.devices.slice(0, 1).map(d => d.id), "rule-target");
  renderTriggerFields();
}
function renderTriggerFields() {
  const trigger = $("#rule-trigger-type").value, fields = $("#rule-trigger-fields"); fields.replaceChildren();
  const until = $("#rule-duration").querySelector('option[value="until_change"]'); until.disabled = trigger === "time"; if (trigger === "time" && $("#rule-duration").value === "until_change") setField($("#rule-duration"), "600");
  const field = (label, id, attrs) => { const l = document.createElement("label"); l.className = "fld"; l.innerHTML = `<span class="lbl">${label}</span>`; const i = document.createElement("input"); i.className = "in"; i.id = id; i.required = true; Object.assign(i, attrs); l.append(i); fields.append(l); };
  if (trigger === "time") field("Time", "rule-at", { type: "time" });
  else { field("Home Assistant entity", "rule-entity", { placeholder: "binary_sensor.front_door" }); field("When state becomes", "rule-to-state", { placeholder: "on" }); }
}
$("#rule-trigger-type").addEventListener("change", renderTriggerFields);
function openRule(rule = null) {
  if (!state.designs.length) return toast("Add an item to your library first.");
  setField($("#rule-id"), rule?.id || ""); setField($("#rule-name"), rule?.name || ""); setField($("#rule-trigger-type"), rule?.trigger?.type || "state");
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
  const body = { name: $("#rule-name").value.trim(), design_id: $("#rule-item").value, trigger, target_device_ids: $$("#rule-targets input:checked").map(i => i.value), duration: $("#rule-duration").value === "until_change" ? "until_change" : Number($("#rule-duration").value), quiet_start: $("#rule-quiet-start").value || null, quiet_end: $("#rule-quiet-end").value || null, enabled: existing ? existing.enabled !== false : true };
  try { await api(`rules${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("rules"); closeRule(); toast("Rule saved."); }
  catch (error) { $("#rule-save-status").textContent = error.message; }
});
const durationLabel = d => d === "until_change" ? "Until the state changes" : d >= 60 ? plural(Math.round(d / 60), "minute", "minutes") : plural(d, "second", "seconds");
function renderRules() {
  const list = $("#rule-list"); list.replaceChildren(); $("#rule-count").textContent = state.rules.length ? String(state.rules.length) : "";
  if(state.ruleScreen){const clear=document.createElement("button"); clear.className="btn text"; clear.textContent="Show all rules"; clear.onclick=()=>{state.ruleScreen=null;renderRules();};list.append(clear);}
  if (!state.rules.length) { list.innerHTML = '<div class="card empty-card">No rules yet. Add one to show an item when a time or Home Assistant state matches.</div>'; return; }
  state.rules.filter(r => !state.ruleScreen || (r.enabled && r.target_device_ids?.includes(state.ruleScreen))).forEach(rule => {
    const item = designById(rule.design_id), on = rule.enabled !== false, time = rule.trigger.type === "time";
    const screens = state.devices.filter(d => (rule.target_device_ids || []).includes(d.id));
    const c = document.createElement("article"); c.className = "card rule" + (on ? "" : " off");
    c.innerHTML = `<div class="r-head"><span class="r-ic">${icon(time ? "cal" : "bell")}</span><div class="grow"><h3>${esc(rule.name)}</h3><div class="r-sub">${time ? `Every day at ${esc(rule.trigger.at)}` : `When <code>${esc(rule.trigger.entity_id)}</code> becomes “${esc(rule.trigger.to_state)}”`}</div></div><input type="checkbox" class="sw" aria-label="Rule active"${on ? " checked" : ""}></div>
      <div class="r-body">${item ? `<img alt="" loading="lazy" src="api/designs/${enc(item.id)}/preview?v=${enc(item.updated_at || "")}">` : "<div></div>"}<dl>
        <dt>Shows</dt><dd>${esc(item?.name || "Missing item")}</dd>
        <dt>On</dt><dd>${screens.length ? screens.map(d => `<span class="sdot" style="--h:${(HOUSINGS[d.case_color] || HOUSINGS.black).h}"><i></i>${esc(d.name)}</span>`).join("") : '<span class="muted">No screens</span>'}</dd>
        <dt>For</dt><dd>${esc(durationLabel(rule.duration))}</dd>
        ${rule.quiet_start && rule.quiet_end ? `<dt>Quiet</dt><dd>${esc(rule.quiet_start)}–${esc(rule.quiet_end)}</dd>` : ""}</dl></div>
      <div class="r-foot"><button type="button" class="btn tint a-test">${icon("show")}Test now</button><span class="grow"></span><button type="button" class="btn text a-edit">Edit</button><button type="button" class="btn warn a-del">Delete</button></div>`;
    c.querySelector(".sw").onchange = async e => { try { await api(`rules/${rule.id}`, json("PUT", { ...rule, enabled: e.target.checked })); await refresh("rules"); } catch (error) { toast(error.message); e.target.checked = !e.target.checked; } };
    c.querySelector(".a-test").onclick = async () => { try { await api(`rules/${rule.id}/test`, { method: "POST" }); await refresh("devices"); toast(`Rule tested on ${plural(screens.length, "screen", "screens")}.`); } catch (error) { toast(error.message); } };
    c.querySelector(".a-edit").onclick = () => openRule(rule);
    c.querySelector(".a-del").onclick = async () => { if (!confirm(`Delete rule “${rule.name}”?`)) return; try { await api(`rules/${rule.id}`, { method: "DELETE" }); await refresh("rules"); } catch (error) { toast(error.message); } };
    list.append(c);
  });
}

export { renderRules };
