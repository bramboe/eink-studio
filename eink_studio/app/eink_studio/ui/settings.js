import { startNearby } from "./nearby.js";
import { clock as time } from "./times.js";
import { $, $$, ago, touchFirst, pointer, plural, state, esc, setField, hasPicPak } from "./state.js";
import { checkinChoices, api, toast } from "./api.js";
import { refresh, syncDevices, loadAll, catchUp, setSideCollapsed } from "./navigation.js";
import { closeBeside } from "./unsaved.js";
import { syncScreenHint } from "./screens.js";
import { updatesGoOn } from "./updates.js";
import {loadEntities} from "./editor.js";
import {json} from "./api.js";
import { vaultForm, vaultLine, noteExamples } from "./vault-form.js";
import { haMode, phoneAddress } from "./library.js";
import { actionLabels,gestureLabels,options,actionPairs,batteryImpact } from "./screen-settings.js";

/* Settings: everything that applies to the whole app, in cards. Each card says what it is for;
   fields use the app's filled style; long forms (sources) stay closed until you choose Connect. */

// Appearance: a segmented choice instead of a bare select.
const system = matchMedia("(prefers-color-scheme: dark)");
const themeValue = () => localStorage.getItem("eink-studio-theme") || "system";
function applyTheme() {
  const value = themeValue();
  document.documentElement.dataset.theme = value === "system" ? (system.matches ? "dark" : "light") : value;
  $$("[data-theme-choice]").forEach(b => { const on = b.dataset.themeChoice === value; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); });
}
applyTheme(); system.addEventListener("change", applyTheme);
$$("[data-theme-choice]").forEach(b => b.onclick = () => { localStorage.setItem("eink-studio-theme", b.dataset.themeChoice); applyTheme(); });
$$("[data-side-choice]").forEach(b => b.onclick = () => setSideCollapsed(b.dataset.sideChoice === "icons"));

function select(parent, label, choices, value) {
  const l = document.createElement("label"); l.className = "fld";
  const span = document.createElement("span"); span.className = "lbl"; span.textContent = label; l.append(span);
  const c = document.createElement("select"); c.className = "in"; c.innerHTML = options(choices, value); l.append(c);
  parent.append(l); return c;
}

// Defaults for new screens: one row per press, then the behaviour fields side by side.
async function defaultsForm() {
  const form = $("#default-form"), list = $("#default-button"), box = $("#default-fields"), save = form.querySelector("button[type=submit]");
  const status = $("#defaults-status");
  save.disabled = true; list.replaceChildren(); box.replaceChildren(); status.textContent = "";
  form.querySelectorAll(".set-impact").forEach(p => p.remove());
  const cfg = await api("settings/new-screens");
  const read = {};
  for (const [key, label] of Object.entries(gestureLabels)) {
    const row = document.createElement("div"); row.className = "set-press"; list.append(row);
    const c = select(row, label, actionPairs(key, Object.entries(actionLabels).filter(([a]) => haMode() || !["run_script", "send_to_ha"].includes(a))), cfg.button[key].action);
    const slot = document.createElement("div"); slot.className = "set-target"; row.append(slot);
    let target, prop;
    async function update() {
      slot.replaceChildren(); target = null; const a = c.value;
      prop = { show_item: "item_id", switch_playlist: "playlist_id", run_script: "entity_id" }[a];
      if (!prop) return;
      const rows = a === "show_item" ? state.designs : a === "switch_playlist" ? state.playlists : await loadEntities("script");
      if (a === c.value) target = select(slot, { item_id: "Item", playlist_id: "Playlist", entity_id: "Script" }[prop], rows.map(r => [r.id || r.entity_id, r.name]), cfg.button[key][prop]);
    }
    c.onchange = () => { status.textContent = "Unsaved changes"; update().catch(e => toast(e.message)); };
    await update();
    read[key] = () => ({ action: c.value, ...(prop ? { [prop]: target?.value } : {}) });
  }
  const minutes = select(box, "Check in every", checkinChoices, String(cfg.checkin_minutes));
  const impact = document.createElement("p"); impact.className = "hint set-impact"; box.after(impact);
  const why = document.createElement("p"); why.className = "hint set-impact"; impact.after(why);
  const showImpact = () => { const i = batteryImpact(minutes.value, "own"); impact.textContent = i.line; why.textContent = i.why; };
  showImpact();
  minutes.onchange = () => { status.textContent = "Unsaved changes"; showImpact(); };
  save.disabled = false;
  form.onsubmit = async e => {
    e.preventDefault(); save.disabled = true;
    try {
      await api("settings/new-screens", json("PUT", { button: Object.fromEntries(Object.entries(read).map(([k, fn]) => [k, fn()])), checkin_minutes: Number(minutes.value), connection: cfg.connection }));
      status.textContent = "Saved. New screens start with these settings.";
    } catch (err) { status.textContent = err.message; }
    finally { save.disabled = false; }
  };
}
// The language of the words that items add themselves. Choosing another one draws those items again.
async function screenLanguage() {
  const box = $("#set-language .seg"), status = $("#language-status"), now = await api("settings/language");
  status.textContent = "";
  const buttons = Object.entries(now.languages).map(([key, name]) => {
    const b = document.createElement("button"); b.type = "button"; b.setAttribute("role", "radio"); b.dataset.language = key; b.lang = key; b.textContent = name; return b;
  });
  const show = language => buttons.forEach(b => { const on = b.dataset.language === language; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); });
  let chosen = now.screens; box.replaceChildren(...buttons); show(chosen);
  buttons.forEach(b => b.onclick = async () => {
    if (b.dataset.language === chosen) return;
    show(b.dataset.language); buttons.forEach(x => x.disabled = true); status.textContent = "Drawing your items again…";
    try { chosen = (await api("settings/language", json("PUT", { screens: b.dataset.language }))).screens; status.textContent = "Saved. Frames change at their next check-in."; await refresh("designs", "devices"); }
    catch (err) { show(chosen); status.textContent = err.message; }
    finally { buttons.forEach(x => x.disabled = false); }
  });
}
// The network the frames should know for later. The password only goes one way: into the app, and on to the frames.
const NETWORK_STATE = { in_use: "Uses it", has_it: "Has it", waiting: "Gets it at its next check-in", needs_update: "Update its firmware first" };
async function frameNetwork(now) {
  now ||= await api("settings/frame-network");
  const card = $("#set-network"), form = $("#network-form"), given = $("#network-given"), status = $("#network-status");
  card.hidden = $("#set-network-link").hidden = !now.frames; if (!now.frames) return;
  form.hidden = !!now.ssid; given.hidden = !now.ssid; status.textContent = ""; given.replaceChildren();
  form.onsubmit = async e => {
    e.preventDefault(); const go = $("button", form), f = form.elements; go.disabled = true; status.textContent = "";
    try { const next = await api("settings/frame-network", json("PUT", { ssid: f.ssid.value, password: f.password.value })); form.reset(); await frameNetwork(next); }
    catch (err) { status.textContent = err.message; }
    finally { go.disabled = false; }
  };
  if (!now.ssid) return;
  const all = now.screens.every(s => ["in_use", "has_it"].includes(s.state)), uses = now.screens.every(s => s.state === "in_use");
  const line = document.createElement("p"), list = document.createElement("ul"), foot = document.createElement("div");
  line.append(Object.assign(document.createElement("b"), { textContent: now.ssid }), uses ? ": all your frames use it now." : all ? ": all your frames have it. You can change the router now." : ": wait with changing the router until every frame has it.");
  list.className = "network-frames";
  for (const s of now.screens) {
    const li = document.createElement("li"), what = document.createElement("span"), due = s.state === "waiting" && s.next_checkin && Date.parse(s.next_checkin) > Date.now();
    what.className = "hint"; what.textContent = NETWORK_STATE[s.state] + (due ? ", around " + time(s.next_checkin) : "");
    li.append(Object.assign(document.createElement("span"), { textContent: s.name }), what); list.append(li);
  }
  foot.className = "set-foot";
  const stop = document.createElement("button"); stop.type = "button"; stop.className = "btn"; stop.textContent = all ? "Enter another network" : "Stop and forget it";
  stop.onclick = async () => { stop.disabled = true; try { await api("settings/frame-network", { method: "DELETE" }); await frameNetwork(); } catch (err) { toast(err.message); stop.disabled = false; } };
  foot.append(Object.assign(document.createElement("span"), { className: "hint grow", textContent: all ? "The app has forgotten the password." : "The app forgets the password when every frame has it." }), stop);
  given.append(line, list, foot);
}
// Colours: the style new items start with. Items you have keep theirs; each one changes in its editor.
async function photoStyle() {
  // Only while you have a PicPak (or no screen yet): other screens render one way.
  $("#set-photos").hidden = $("#set-photos-link").hidden = !hasPicPak(); if (!hasPicPak()) return;
  const status = $("#photo-style-status"), buttons = $$("[data-photo-style]");
  const sides = $$("[data-photo-pick]"), stamp = Date.now();
  const load = img => { img.src = `api/settings/colours/compare/${img.dataset.compare}?v=${stamp}`; };
  const show = style => {
    buttons.forEach(b => { const on = b.dataset.photoStyle === style; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); });
    // The side with colour correction shows the style you chose, or the usual one while you chose none.
    const after = sides[1], img = after.querySelector("img"), next = style === "classic" ? "measured" : style;
    if (after.dataset.photoPick !== next) { after.dataset.photoPick = img.dataset.compare = next; after.querySelector("span").textContent = `With: ${next === "better" ? "richer colours" : "true to the panel"}`; load(img); }
    sides.forEach(s => s.classList.toggle("on", s.dataset.photoPick === style));
  };
  // Before and after: the newest photo in the library (or a sample), as the panel shows it in each style.
  $$("[data-compare]").forEach(load);
  sides.forEach(s => s.onclick = () => buttons.find(b => b.dataset.photoStyle === s.dataset.photoPick)?.click());
  const now = await api("settings/colours"); show(now.style); status.textContent = "";
  buttons.forEach(b => b.onclick = async () => {
    const before = buttons.find(x => x.classList.contains("on"))?.dataset.photoStyle;
    if (b.dataset.photoStyle === before) return;
    show(b.dataset.photoStyle); buttons.forEach(x => x.disabled = true);
    try { await api("settings/colours", json("PUT", { style: b.dataset.photoStyle })); status.textContent = "Saved. New items start in this style."; }
    catch (err) { show(before); status.textContent = err.message; }
    finally { buttons.forEach(x => x.disabled = false); }
  });
}
$("#settings-dialog").addEventListener("close", () => $("#source-settings").replaceChildren());

/* What stops when a source goes. The items stay, with what they show now. */
function lostWithout(id, title) {
  const uses = { ics: it => it.source_refresh?.ics, obsidian: it => it.source_refresh?.obsidian, rain: it => it.source_refresh?.rain }[id];
  const items = uses ? state.designs.filter(it => it.source_refresh?.enabled && uses(it)).map(it => `“${it.name}”`) : [];
  const some = items.length > 3 ? [...items.slice(0, 2), `${items.length - 2} more items`] : items;
  const what = !items.length ? (id === "immich" ? "The photos you imported stay in your library." : "No item uses it now.")
    : `${some.length > 1 ? `${some.slice(0, -1).join(", ")} and ${some.at(-1)}` : some[0]} ${items.length === 1 ? "is" : "are"} no longer updated. What ${items.length === 1 ? "it shows" : "they show"} now stays.`;
  return `${id === "rain" ? "Forget the location for the rain?" : `Disconnect ${title}?`} ${what}`;
}
// Sources: one row per source with its status; the form opens only when you connect.
async function sources() {
  const box = $("#source-settings"); box.replaceChildren();
  const list = [
    ["ics", "Calendar feed (ICS)", "A calendar link from Google, Outlook or iCloud, for agendas outside Home Assistant.", "Feed URL", "webcal://… or https://…"],
    ["immich", "Immich", "Your own photo server, to import photos into the library.", "Server URL", "http://immich:2283"],
    ["obsidian", "Obsidian", "Notes that say what a screen shows, such as the recipes of the week. The app keeps a copy of your notes and looks for changes. It never changes your notes.", "", ""],
    // In Home Assistant the rain is for its own home location.
    ...(haMode() ? [] : [["rain", "Rain forecast", "Where to show the rain of the next two hours for, in the Netherlands or Belgium. Hold your home in a map app to see its two numbers. They are kept and sent to Buienradar rounded to about a kilometre.", "Location", "52.10, 5.18"]]),
  ];
  for (const [id, title, about, urlLabel, placeholder] of list) {
    const row = document.createElement("div"); row.className = "source-row"; box.append(row);
    row.innerHTML = `<div class="source-main"><div class="grow"><strong>${esc(title)}</strong><p class="hint">${esc(about)}</p></div>
      <span class="chip source-state">Checking…</span><button type="button" class="btn connect">Connect…</button><button type="button" class="btn text disconnect" hidden>Disconnect</button></div>
      <form class="source-form" hidden>
        <label class="fld"><span class="lbl">${esc(urlLabel)}</span><input type="${id === "rain" ? "text" : "url"}" required class="in" autocomplete="off" placeholder="${esc(placeholder)}"></label>
        ${id === "immich" ? '<label class="fld"><span class="lbl">API key (read-only)</span><input type="password" required autocomplete="off" class="in"></label>' : ""}
        <div class="form-actions"><span class="hint grow source-msg" role="status"></span><button type="button" class="btn text cancel">Cancel</button><button class="btn pri">${id === "rain" ? "Save" : "Connect"}</button></div>
      </form>`;
    const chip = $(".source-state", row), form = $(".source-form", row), connect = $(".connect", row), disconnect = $(".disconnect", row), msg = $(".source-msg", row);
    async function status() {
      const s = await api("sources/" + id + "/status");
      chip.textContent = s.connected ? s.location || "Connected" : id === "rain" ? "No location" : "Not connected"; chip.className = "chip source-state" + (s.connected ? " ok" : "");
      if (id === "obsidian") { if (s.error) { chip.textContent = s.checked_at ? "Using the copy" : "Not reachable"; chip.className = "chip source-state"; } vaultLine(row, s, status); }
      connect.textContent = s.connected ? "Change…" : id === "rain" ? "Set…" : "Connect…"; disconnect.hidden = !s.connected; if (id === "rain") disconnect.textContent = "Forget";
    }
    connect.onclick = () => { form.hidden = false; connect.hidden = true; $("input", form).focus(); };
    $(".cancel", row).onclick = () => { form.hidden = true; connect.hidden = false; form.reset(); msg.textContent = ""; };
    disconnect.onclick = async () => {
      if (!confirm(lostWithout(id, title))) return;
      try { await api("sources/" + id, { method: "DELETE" }); await status(); } catch (e) { toast(e.message); } };
    form.onsubmit = async e => {
      e.preventDefault(); msg.textContent = id === "rain" ? "Asking Buienradar…" : "Connecting…";
      try {
        await api("sources/" + id + "/connect", json("POST", { [id === "rain" ? "location" : "url"]: $("input", form).value, ...(id === "immich" ? { api_key: $("input[type=password]", form).value } : {}) }));
        form.reset(); form.hidden = true; connect.hidden = false; msg.textContent = ""; await status(); toast(id === "rain" ? "Location saved." : title + " connected.");
      } catch (err) { msg.textContent = err.message; }
    };
    if (id === "obsidian") {
      const close = () => { form.hidden = true; connect.hidden = false; };
      const open = vaultForm(form, { close, done: async () => { close(); await status(); toast("Obsidian connected."); } });
      connect.onclick = () => { form.hidden = false; connect.hidden = true; open().catch(e => toast(e.message)); };
      row.append(noteExamples());
    }
    status().catch(() => { chip.textContent = "Unknown"; });
  }
}
$("#settings-toggle").onclick = () => {
  $("#settings-dialog").showModal(); $("#about-version").textContent = "E-Ink Studio " + state.info.version;
  const integration = state.info.integration || {}, needsRestart = ["installed", "updated"].includes(integration.status);
  $("#ha-chip").textContent = haMode() ? "Connected" : "Standalone"; $("#ha-chip").className = "chip" + (haMode() ? " ok" : "");
  $("#integration-status").textContent = haMode() ? "E-Ink Studio integration " + (integration.bundled_version || "unknown") : "Running without Home Assistant. Sensors, calendars and lists from Home Assistant are not available.";
  $("#restart-banner").hidden = !(haMode() && needsRestart);
  $("#reload-entities").disabled = !haMode();
  addressRow();
  screenLanguage().catch(e => toast(e.message)); frameNetwork().catch(e => toast(e.message)); photoStyle().catch(e => toast(e.message)); defaultsForm().catch(e => toast(e.message)); sources().catch(e => toast(e.message));
};
/* The address in the codes on empty screens, with a way to use the one this page is opened at. */
function addressRow() {
  const now = state.info.app_address, here = phoneAddress();
  $("#app-address").hidden = !now; $("#app-address-now").textContent = now || "";
  const use = $("#app-address-use"); use.hidden = !now || !here || here === now; use.textContent = `Use ${here} instead`;
  use.onclick = async () => {
    try { state.info.app_address = (await api("settings/app-address", json("PUT", { url: here }))).url; await refresh("devices"); addressRow(); toast("Empty screens now use this address."); }
    catch (e) { toast(e.message); }
  };
}
$$(".set-nav a").forEach(a => a.onclick = e => { e.preventDefault(); $(a.getAttribute("href")).scrollIntoView({ behavior: "smooth", block: "start" }); });
$("#reload-entities").onclick = async () => { try { state.ha = {}; await Promise.all(["sensor", "todo", "calendar", "weather", "script"].map(loadEntities)); toast("Lists refreshed."); } catch (e) { toast(e.message); } };
$$(".close-settings").forEach(el => el.onclick = () => $("#settings-dialog").close());
document.addEventListener("pointerdown",e=>{pointer.last=e.pointerType;syncScreenHint();});
syncScreenHint();
$("#settings-content").textContent = "Light or dark is saved in this browser. Home Assistant credentials and source URLs stay in the private app data folder.";
// Examples: in Home Assistant built from your own sensors, calendar and lists; otherwise generic ones.
async function addExamples() {
  try {
    const created = await api("library/examples", { method: "POST" });
    await refresh("designs");
    toast(created.length ? `${plural(created.length, "example", "examples")} added to your library.` : "No examples could be added.");
  } catch (error) { toast(error.message); }
}
$("#add-examples").addEventListener("click", async () => { $("#settings-dialog").close(); await addExamples(); });
$("#settings-toggle").addEventListener("click", () => {
  $("#examples-hint").textContent = haMode()
    ? "Adds ready-made items from your Home Assistant: your most useful sensor, first calendar and shopping list, kept up to date."
    : "Adds a few ready-made items to your library: a note, an agenda, a shopping list, a weekly menu and a notification.";
});
$$("dialog").forEach(closeBeside);

let started = false;
const go = ok => { if (ok && !started) { started = true; startNearby(); } return ok; };
export function start() {
  looking = true;
  loadAll().then(ok => { looking = false; lookedAt = Date.now(); if (!go(ok)) silent(); });
  setInterval(poll, 1000); document.addEventListener("visibilitychange", poll);
}
/* Every half minute, every five seconds around a firmware update, and at once when you come back to this page. */
let lookedAt = Date.now(), retry = 0, looking = false;
async function poll() {
  if (looking || document.hidden || Date.now() - lookedAt < (retry || (updatesGoOn() ? 5000 : 30000))) return;
  await look();
}
/* When the app does not answer, once is not enough to say so: it looks again after three seconds, then says it, and
   keeps trying by itself. */
const line = $("#offline"), tryAgain = $("#offline button");
async function look() {
  looking = true; lookedAt = Date.now();
  try {
    if (!line.hidden) { const back = go(await catchUp()); if (!back) throw new Error("not back yet"); answers(back === "updated"); }
    else await syncDevices();
    retry = 0;
  } catch { if (retry) silent(); else retry = 3000; }
  looking = false;
}
function silent() {
  retry = line.hidden ? 5000 : Math.min(30000, retry * 1.5);
  if (!line.hidden) return;
  $("b", line).textContent = "E-Ink Studio does not answer."; $("span span", line).textContent = "Your frames keep what they show. Trying again…";
  tryAgain.textContent = "Try again"; tryAgain.onclick = async () => { if (looking) return; tryAgain.disabled = true; await look(); tryAgain.disabled = false; };
  line.hidden = false;
}
function answers(updated) {
  line.hidden = !updated;
  if (!updated) { toast("E-Ink Studio answers again."); return; }
  $("b", line).textContent = "E-Ink Studio was updated."; $("span span", line).textContent = "Reload this page to use the new version.";
  tryAgain.textContent = "Reload"; tryAgain.onclick = () => location.reload();
}


export { addExamples };
