import { $, state, esc, icon } from "./state.js";
import { api, json, toast } from "./api.js";
import { haMode } from "./library.js";
import { openItemEditor } from "./editor.js";
import { showMenu } from "./menu.js";

/* "What should your screens show?" on Home. Pick a kind and a screen, then the editor opens filled in.
   With an AI connected (Home Assistant's AI Task, or your own ChatGPT, Gemini or Claude key) you can also
   say it in your own words: the AI proposes the item, screens and timing, and you still check it in the
   editor before anything reaches a screen. */

const KINDS = [
  ["photo", "Photo"], ["text", "Text"], ["notification", "Notice"], ["reminders", "List"],
  ["weekly_menu", "Weekly menu"], ["agenda", "Agenda"], ["sensor", "Sensor"],
];
const ask = { kind: "text", screen: null, busy: false };

export async function loadAiStatus() {
  try { state.ai = await api("ai/status"); } catch (_) { state.ai = null; }
}

function tries() {
  const [a, b] = state.devices, on = d => d ? ` on ${d.name}` : "";
  return [
    `“Welcome home, dinner at 18:30”${on(a)}`,
    `Shopping list: milk, eggs, bread${on(b || a)}`,
    `This week's menu: pasta, soup, tacos, curry, salad, pizza, leftovers`,
  ];
}

export function renderAsk() {
  const box = $("#dash-ask"); if (!box) return;
  const ai = !!state.ai?.available, kinds = KINDS.filter(([k]) => k !== "sensor" || haMode());
  if (ask.screen && !state.devices.some(d => d.id === ask.screen)) ask.screen = null;
  const screen = state.devices.find(d => d.id === ask.screen);
  const keep = $("#ask-input", box)?.value || "";
  box.innerHTML = `<div class="ask-kinds" role="radiogroup" aria-label="Kind of item"></div>
    ${ai ? `<label for="ask-input" class="ask-label">What should your screens show?</label><input id="ask-input" class="ask-input" autocomplete="off" maxlength="500" placeholder="Say it in your own words">`
      : `<p class="ask-label">Pick a kind and a screen, and it opens filled in. <button type="button" class="link-btn" data-ask-connect>Want to type it in your own words? Connect an AI</button></p>`}
    <div class="ask-foot"><button type="button" class="chip-btn" data-ask-screen aria-haspopup="menu">${esc(screen ? "On: " + screen.name : state.devices.length ? "On: choose later" : "No screens yet")}${icon("chev")}</button>
    ${ai ? `<span class="ask-via hint">${esc(state.ai.source === "home_assistant" ? "Uses Home Assistant's AI" : "Uses your " + (state.ai.providers.find(p => p.id === state.ai.own_key?.provider)?.name || "AI"))}</span>` : ""}
    <span class="grow"></span><button type="button" class="ask-go" aria-label="Create and check it">${icon("right")}</button></div>`;
  const row = $(".ask-kinds", box);
  for (const [id, label] of kinds) {
    const b = document.createElement("button"); b.type = "button"; b.className = "chip-btn" + (id === ask.kind ? " on" : "");
    b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(id === ask.kind)); b.textContent = label;
    b.onclick = () => { ask.kind = ask.kind === id && ai ? null : id; renderAsk(); };
    row.append(b);
  }
  const input = $("#ask-input", box);
  if (input) { input.value = keep; input.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); go(); } }; }
  $("[data-ask-connect]", box)?.addEventListener("click", openAiSettings);
  const sb = $("[data-ask-screen]", box);
  sb.disabled = !state.devices.length;
  sb.onclick = () => showMenu(sb, [...state.devices.map(d => ({ label: d.name, check: d.id === ask.screen, run: () => { ask.screen = d.id; renderAsk(); } })), "-", { label: "Choose later", run: () => { ask.screen = null; renderAsk(); } }]);
  const goBtn = $(".ask-go", box); goBtn.onclick = go; goBtn.disabled = ask.busy; goBtn.classList.toggle("busy", ask.busy);
  const tryBox = $("#dash-try");
  tryBox.hidden = !ai; tryBox.replaceChildren();
  if (ai) {
    tryBox.append(Object.assign(document.createElement("span"), { className: "hint", textContent: "Try:" }));
    for (const t of tries()) {
      const c = document.createElement("button"); c.type = "button"; c.className = "chip-btn try"; c.textContent = t;
      c.onclick = () => { const i = $("#ask-input"); i.value = t.replace(/[“”]/g, ""); i.focus(); };
      tryBox.append(c);
    }
  }
}

async function go() {
  const text = $("#ask-input")?.value.trim() || "";
  if (ask.screen) state.sel = new Set([ask.screen]);
  if (!text) {
    if (!ask.kind) { toast("Pick a kind, or say what you want."); return; }
    if (ask.kind === "photo") { $("#quick-upload").click(); return; }
    openItemEditor(null, ask.kind); return;
  }
  if (ask.kind === "photo") { toast("Photos come from a file: clear the text and press the arrow to upload one."); return; }
  ask.busy = true; renderAsk();
  try {
    const r = await api("ai/interpret", json("POST", { prompt: text, kind: ask.kind }));
    if (r.screen_ids.length) state.sel = new Set(r.screen_ids);
    state.placePreset = { mode: { now: "now", for_now: "temp", daily: "daily" }[r.when] || "now", at: r.at };
    await openItemEditor(null, r.kind, { name: r.name, values: r.values });
    $("#ask-input").value = "";
  } catch (e) { toast(e.message); }
  finally { ask.busy = false; renderAsk(); }
}

/* ---------- Settings › AI ---------- */
function openAiSettings() { $("#settings-toggle").click(); requestAnimationFrame(() => $("#set-ai")?.scrollIntoView({ block: "start" })); }

export async function renderAiSettings() {
  const box = $("#ai-settings"); if (!box) return;
  await loadAiStatus();
  const s = state.ai;
  if (!s) { box.innerHTML = '<p class="hint">Could not read the AI settings.</p>'; return; }
  const own = s.own_key, ha = s.ha_entities.length;
  box.innerHTML = `${s.ha_mode ? `<div class="set-row"><span class="src-dot ${ha ? "on" : ""}"></span><span class="grow"><b>Home Assistant AI</b><br><small class="hint">${ha ? esc("Uses " + s.ha_entities.map(e => e.name).join(", ") + ". Nothing to set up here.") : "No AI Task in Home Assistant yet. Add OpenAI, Google Gemini, Anthropic or Ollama there, then choose it under Settings › AI."}</small></span></div>` : ""}
    <div class="set-row"><span class="src-dot ${own ? "on" : ""}"></span><span class="grow"><b>Your own key</b><br><small class="hint">${own ? esc(`${s.providers.find(p => p.id === own.provider)?.name} · ${own.model}${ha ? " · used when Home Assistant has no AI" : ""}`) : s.ha_mode ? "Only needed without an AI in Home Assistant." : "ChatGPT, Gemini or Claude, with an API key from that service."}</small></span>
    ${own ? '<button type="button" class="btn text" data-ai-forget>Remove</button>' : ""}<button type="button" class="btn tint" data-ai-edit>${own ? "Change" : "Connect"}</button></div>
    <form class="ai-form" hidden><div class="form-grid">
      <label class="fld"><span class="lbl">Service</span><select class="in" name="provider">${s.providers.map(p => `<option value="${p.id}"${own?.provider === p.id ? " selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label>
      <label class="fld"><span class="lbl">Model</span><input class="in" name="model" autocomplete="off" value="${esc(own?.model || s.providers[0].model)}"></label>
      <label class="fld wide"><span class="lbl">API key</span><input class="in" name="api_key" type="password" autocomplete="off" placeholder="${own ? "Leave empty to keep the saved key" : ""}"></label></div>
      <p class="hint">The key stays on this server and is never shown again. What you type in the box on Home is sent to this service to fill in the item.</p>
      <div class="set-row"><span class="hint grow" data-ai-msg></span><button type="button" class="btn text" data-ai-cancel>Cancel</button><button class="btn pri">Save</button></div></form>`;
  const form = $(".ai-form", box);
  const models = Object.fromEntries(s.providers.map(p => [p.id, p.model]));
  form.elements.provider.onchange = () => { form.elements.model.value = models[form.elements.provider.value]; };
  $("[data-ai-edit]", box).onclick = () => { form.hidden = false; form.elements.api_key.focus(); };
  $("[data-ai-cancel]", box).onclick = () => { form.hidden = true; };
  $("[data-ai-forget]", box)?.addEventListener("click", async () => {
    if (!confirm("Remove the saved key?")) return;
    await api("ai/settings", { method: "DELETE" }); await renderAiSettings(); renderAsk();
  });
  form.onsubmit = async e => {
    e.preventDefault();
    try {
      await api("ai/settings", json("PUT", { provider: form.elements.provider.value, model: form.elements.model.value, api_key: form.elements.api_key.value }));
      await renderAiSettings(); renderAsk(); toast("AI connected.");
    } catch (err) { $("[data-ai-msg]", box).textContent = err.message; }
  };
}
$("#settings-toggle").addEventListener("click", () => { renderAiSettings(); });
