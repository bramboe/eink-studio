import { $, $$, ago, state, esc } from "./state.js";
import { api, json, toast } from "./api.js";
import { haMode } from "./library.js";

/* AI control: off until you switch it on, and then only what is ticked here. The server checks every call;
   this card only shows and saves the choices. */
const PARTS = [
  ["show", "Show items and playlists", "Puts something on a screen, pauses a playlist or goes to the next item."],
  ["notify", "Send messages", "A short message on a screen. It goes away after an hour."],
  ["items", "Make and change items", "Texts, agendas, lists, sensors and weather. Not your photos and drawings."],
  ["playlists", "Make and change playlists", "The items, their order and their times."],
  ["rules", "Prepare rules", "A rule that AI saves is always off, until you switch it on."],
  ["screens", "Change screen settings", "The name, how often it checks in, how it hangs, quiet hours and night mode."],
  ["sources", "Look up your data", "Names and current values of your sensors, lights, calendars, lists, weather and screen notes, to show them in an item."],
];
const sw = (attrs, title, about, on) => `<label class="ai-row"><span class="grow"><strong>${esc(title)}</strong>${about ? `<small>${esc(about)}</small>` : ""}</span><input type="checkbox" class="sw" ${attrs}${on ? " checked" : ""}></label>`;
const status = text => { $("#ai-status").textContent = text; };
let queue = Promise.resolve(), waiting = 0;

/* One change at a time, in the order of the clicks. What a click means is fixed at that moment, and the card is
   drawn again only when nothing waits: an answer to the first click must not undo the second. */
function save(change) {
  waiting++; status("Saving…");
  queue = queue.then(async () => {
    let now, problem;
    try { now = await api("settings/ai", json("PUT", change)); }
    catch (e) { problem = e.message; }
    if (--waiting) { if (problem) toast(problem); return; }
    draw(now || await api("settings/ai")); status(problem || "Saved.");
  }).catch(e => status(e.message));
}

function draw(now) {
  $("#ai-enabled").checked = now.enabled;
  $("#ai-options").hidden = !now.enabled;
  // Keep the focus on the switch that was just used.
  const focus = document.activeElement?.closest?.("#ai-options") && document.activeElement;
  const key = focus && ["aiPart", "aiScreen"].map(k => focus.dataset[k] && [k, focus.dataset[k]]).find(Boolean);
  $("#ai-parts").innerHTML = PARTS.map(([id, title, about]) => sw(`data-ai-part="${id}"`, title, about, now.permissions[id])).join("");
  $("#ai-screens").innerHTML = state.devices.map(d => sw(`data-ai-screen="${esc(d.id)}"`, d.name, "", now.screens.includes(d.id))).join("");
  $("#ai-screens-hint").textContent = now.screens.length ? "AI does not see or change your other screens. New screens start off." : "Choose at least one screen, or AI cannot show anything.";
  $("#ai-screens-hint").classList.toggle("banner", !now.screens.length);
  $("#ai-assist-row").hidden = !haMode(); $("#ai-assist").checked = now.assist;
  $("#ai-changes").innerHTML = now.changes.map(c => `<li><span class="grow">${esc(c.text)}</span><small>${esc(ago(c.at))}${c.via === "assist" ? " · Assist" : ""}</small></li>`).join("") || '<li class="hint">Nothing yet.</li>';
  $$("[data-ai-part]").forEach(b => b.onchange = () => save({ permissions: { [b.dataset.aiPart]: b.checked } }));
  $$("[data-ai-screen]").forEach(b => b.onchange = () => save({ screens: $$("[data-ai-screen]").filter(x => x.checked).map(x => x.dataset.aiScreen) }));
  if (key) $$(`#ai-options input`).find(x => x.dataset[key[0]] === key[1])?.focus();
}
async function load() { draw(await api("settings/ai")); }

$("#ai-enabled").onchange = e => { save({ enabled: e.target.checked }); };
$("#ai-assist").onchange = e => { save({ assist: e.target.checked }); };
$("#ai-copy").onclick = async () => {
  try { await navigator.clipboard.writeText($("#ai-command").textContent); toast("Copied."); }
  catch { getSelection().selectAllChildren($("#ai-command")); toast("Select and copy the command."); }
};
$("#settings-toggle").addEventListener("click", () => {
  const address = haMode() ? location.origin + "/api/eink_studio/mcp" : new URL("api/ai/mcp", location.href).href;
  $("#ai-command").textContent = `claude mcp add --transport http eink-studio ${address}` + (haMode() ? ' --header "Authorization: Bearer YOUR_TOKEN"' : "");
  $("#ai-token-hint").hidden = !haMode(); $("#ai-open-hint").hidden = haMode();
  status(""); load().catch(e => status(e.message));
});
