import { startNearby } from "./nearby.js";
import { $, $$, touchFirst, pointer, plural, state, esc, setField, hasPicPak } from "./state.js";
import { api, toast } from "./api.js";
import { refresh, loadAll, setSideCollapsed } from "./navigation.js";
import { renderScreens } from "./screens.js";
import {renderPanel} from "./on-screen.js";
import {loadEntities} from "./editor.js";
import {json} from "./api.js";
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
  const minutes = select(box, "Check in every", [5, 15, 30, 60, 180].map(n => [String(n), n >= 60 ? (n / 60) + (n === 60 ? " hour" : " hours") : n + " minutes"]), String(cfg.checkin_minutes));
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

// Sources: one row per source with its status; the form opens only when you connect.
async function sources() {
  const box = $("#source-settings"); box.replaceChildren();
  const list = [
    ["ics", "Calendar feed (ICS)", "A calendar link from Google, Outlook or iCloud, for agendas outside Home Assistant.", "Feed URL", "webcal://… or https://…"],
    ["immich", "Immich", "Your own photo server, to import photos into the library.", "Server URL", "http://immich:2283"],
    ["obsidian", "Obsidian", "Notes that say what a screen shows, such as the recipes of the week. Your notes are only read, never changed.", "Folder of your vault", "/share/obsidian"],
  ];
  for (const [id, title, about, urlLabel, placeholder] of list) {
    const row = document.createElement("div"); row.className = "source-row"; box.append(row);
    row.innerHTML = `<div class="source-main"><div class="grow"><strong>${esc(title)}</strong><p class="hint">${esc(about)}</p></div>
      <span class="chip source-state">Checking…</span><button type="button" class="btn connect">Connect…</button><button type="button" class="btn text disconnect" hidden>Disconnect</button></div>
      <form class="source-form" hidden>
        <label class="fld"><span class="lbl">${esc(urlLabel)}</span><input type="${id === "obsidian" ? "text" : "url"}" required class="in" placeholder="${esc(placeholder)}"${id === "obsidian" ? ' list="vault-folders" autocomplete="off"' : ""}></label>
        ${id === "obsidian" ? '<datalist id="vault-folders"></datalist><p class="hint vault-hint"></p>' : ""}
        ${id === "immich" ? '<label class="fld"><span class="lbl">API key (read-only)</span><input type="password" required autocomplete="off" class="in"></label>' : ""}
        <div class="form-actions"><span class="hint grow source-msg" role="status"></span><button type="button" class="btn text cancel">Cancel</button><button class="btn pri">Connect</button></div>
      </form>`;
    const chip = $(".source-state", row), form = $(".source-form", row), connect = $(".connect", row), disconnect = $(".disconnect", row), msg = $(".source-msg", row);
    async function status() {
      const s = await api("sources/" + id + "/status");
      chip.textContent = s.connected ? "Connected" : "Not connected"; chip.className = "chip source-state" + (s.connected ? " ok" : "");
      connect.textContent = s.connected ? "Change…" : "Connect…"; disconnect.hidden = !s.connected;
    }
    connect.onclick = () => { form.hidden = false; connect.hidden = true; $("input", form).focus(); if (id === "obsidian") suggestVaults(form); };
    $(".cancel", row).onclick = () => { form.hidden = true; connect.hidden = false; form.reset(); msg.textContent = ""; };
    disconnect.onclick = async () => { try { await api("sources/" + id, { method: "DELETE" }); await status(); } catch (e) { toast(e.message); } };
    form.onsubmit = async e => {
      e.preventDefault(); msg.textContent = "Connecting…";
      try {
        await api("sources/" + id + "/connect", json("POST", { [id === "obsidian" ? "folder" : "url"]: $("input", form).value, ...(id === "immich" ? { api_key: $("input[type=password]", form).value } : {}) }));
        form.reset(); form.hidden = true; connect.hidden = false; msg.textContent = ""; await status(); toast(title + " connected.");
      } catch (err) { msg.textContent = err.message; }
    };
    if (id === "obsidian") row.append(noteExamples());
    status().catch(() => { chip.textContent = "Unknown"; });
  }
}
/* The folders that look like a vault, so nobody has to type a path. */
async function suggestVaults(form) {
  const [folders, now] = await Promise.all([api("sources/obsidian/folders").catch(() => []), api("sources/obsidian/status").catch(() => ({}))]);
  $("#vault-folders").replaceChildren(...folders.map(folder => Object.assign(document.createElement("option"), { value: folder })));
  const input = $("input", form); if (!input.value) setField(input, now.folder || folders[0] || "");
  $(".vault-hint", form).textContent = folders.length ? `Found ${folders.length === 1 ? "one folder" : `${folders.length} folders`} with notes in Home Assistant. Empty the field to choose from the list.`
    : "No folder with notes found yet. Put your vault, or a copy of it, in the share or media folder of Home Assistant. The Samba share app can do that.";
}
/* Screen notes to copy into Obsidian: the look and the content are both set there. */
function noteExamples() {
  const box = document.createElement("details"); box.className = "note-examples";
  box.innerHTML = `<summary>Example screen notes</summary><p class="hint">Copy one into a new note in Obsidian and change the names to yours. Then choose that note in a new Obsidian item.</p>
    <div class="note-tabs" role="group" aria-label="Example"></div><textarea class="in" readonly rows="13" aria-label="Example note" spellcheck="false"></textarea>
    <div class="form-actions"><span class="grow"></span><button type="button" class="btn tint">Copy</button></div>`;
  const text = $("textarea", box), tabs = $(".note-tabs", box);
  box.addEventListener("toggle", async () => {
    if (!box.open || tabs.children.length) return;
    try {
      (await api("sources/obsidian/examples")).forEach((example, i) => {
        const b = document.createElement("button"); b.type = "button"; b.className = "btn"; b.textContent = example.name;
        b.onclick = () => { setField(text, example.text); $$("button", tabs).forEach(x => x.setAttribute("aria-pressed", String(x === b))); };
        tabs.append(b); if (!i) b.click();
      });
    } catch (e) { toast(e.message); }
  });
  $(".btn.tint", box).onclick = () => {
    // Not navigator.clipboard: Home Assistant is often opened over plain http, where browsers leave it out.
    text.focus(); text.select(); toast(document.execCommand("copy") ? "Copied. Paste it into a note in Obsidian." : "Selected. Copy it with your keyboard.");
  };
  return box;
}
$("#settings-toggle").onclick = () => {
  $("#settings-dialog").showModal(); $("#about-version").textContent = "E-Ink Studio " + state.info.version;
  const integration = state.info.integration || {}, needsRestart = ["installed", "updated"].includes(integration.status);
  $("#ha-chip").textContent = haMode() ? "Connected" : "Standalone"; $("#ha-chip").className = "chip" + (haMode() ? " ok" : "");
  $("#integration-status").textContent = haMode() ? "E-Ink Studio integration " + (integration.bundled_version || "unknown") : "Running without Home Assistant. Sensors, calendars and lists from Home Assistant are not available.";
  $("#restart-banner").hidden = !(haMode() && needsRestart);
  $("#reload-entities").disabled = !haMode();
  addressRow();
  photoStyle().catch(e => toast(e.message)); defaultsForm().catch(e => toast(e.message)); sources().catch(e => toast(e.message));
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
function syncScreenHint() {
  $("#screens-lead").textContent = touchFirst() ? "Tap screens to select them." : "Click a screen to select it. Hold ⌘ or Ctrl to select more.";
}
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
$$("dialog:not(#manage-dialog)").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

export function start(){loadAll().then(startNearby); setTimeout(poll,delay); }
let delay = 30000;
async function poll() {
  try { if (!document.hidden) { state.devices=await api("devices"); renderScreens(); renderPanel(); delay=30000; } }
  catch { delay=Math.min(300000,delay*2); }
  setTimeout(poll,delay);
}


export { addExamples };
