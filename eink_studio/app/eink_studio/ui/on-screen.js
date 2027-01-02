import { gapShare, groupOf, overGroup, sameGroup, splitLook, touchFirst, $, state, enc, esc, icon, isPhoto, panelOf, isPortrait, itemPreview, isFrame, isWifi, splitShape, splitOf, base } from "./state.js";
import { clock as time, dayTime } from "./times.js";
import { api, json, toast, designById, playlistById, intervalLabel } from "./api.js";
import { renderAll, refresh, setPage } from "./navigation.js";
import { renderRules } from "./rules.js";
import { renderScreens, screenView, startDemo, stopDemo } from "./screens.js";
import { openManage, pressScreen } from "./screen-settings.js";
import { openPlaylist } from "./playlists.js";
import { openScreenPage } from "./screen-page.js";
import { openItemEditor } from "./editor.js";
import { closeBeside } from "./unsaved.js";
import { openGroup } from "./groups.js";

/* "On this screen": what the selected screen shows, and the ways to change it.
   Actions are grouped by kind so they do not all look alike:
   - header: the screen itself (Preview playlist, Screen settings, close)
   - facts: what is on it now, with small inline links to edit a single fact (quiet hours, rules)
   - action bar: changing what it shows (one primary action, then lighter ones)
   - simulator strip: pretend presses of the round button, only for simulated screens */

const picked = () => state.devices.filter(d => state.sel.has(d.id));
const post = (path, data) => api(path, json("POST", data));
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
function button(parent, label, run, cls = "btn", iconId) {
  const b = el("button", cls); b.type = "button";
  b.innerHTML = (iconId ? icon(iconId) : "") + `<span>${esc(label)}</span>`;
  b.onclick = async () => { b.disabled = true; try { await run(); } catch (e) { toast(e.message); } finally { b.disabled = false; } };
  parent.append(b); return b;
}
function iconButton(parent, label, iconId, run) {
  const b = el("button", "hbtn"); b.type = "button"; b.innerHTML = icon(iconId);
  b.setAttribute("aria-label", label); b.title = label; b.onclick = run; parent.append(b); return b;
}

export function screenStatus(d) {
  if (d.removing) return "Removing… (waiting for screen)";
  if (d.available === false) return d.on_panel?.screen === "battery" ? "Battery empty" : "Out of reach";
  if (d.override || d.assignment?.rule_id) return d.assignment?.rule_id === "manual" ? "Temporary item" : "Rule active";
  if (d.battery_percent != null && d.battery_percent <= 20) return "Battery " + d.battery_percent + "%";
  if (d.pending?.length) return "Waiting for screen";
  const pl = playlistById(base(d)?.playlist_id);
  if (pl) return (d.paused || !pl.enabled ? "Paused · " : "▶ ") + pl.name + " " + ((d.playback?.index ?? 0) + 1) + "/" + pl.design_ids.length;
  if (d.needs_send) return "Waiting to be sent";
  return isFrame(d) ? "Linked" : "Simulated";
}
function statusTone(text) {
  if (/Rule|Temporary/.test(text)) return "chip bad";
  if (/Out of reach|Battery|Waiting|Removing/.test(text)) return "chip warn";
  if (/^▶/.test(text)) return "chip ok";
  return "chip";
}
/* Why a frame is not heard from, as far as the app can tell, and what helps. */
export function goneText(d) {
  const seen = d.last_seen ? `Last seen ${dayTime(d.last_seen)}` : "Not seen yet", low = d.battery_percent != null && d.battery_percent <= 10 && !d.charging;
  if (d.on_panel?.screen === "battery") return `${seen}. Its battery is empty. Charge it, then it goes on by itself.`;
  if (low) return `${seen}, with ${d.battery_percent}% battery. It is probably empty now. Charge it, then it goes on by itself.`;
  return `${seen}. Move it closer to your Wi-Fi or charge it, and tap its button.`;
}
/* The way back from a rule or a temporary item, named after what comes back. */
export const backLabel = d => { const a = base(d); return d.override?.until_press ? "Take the message away" : a?.playlist_id ? "Back to playlist" : a?.item_id ? "Back to item" : "Stop showing this"; };
/* A message with one thing to do about it, for ten seconds. */
export function actionToast(message, label, run) {
  const t = $("#toast"); toast(message); clearTimeout(t._t);
  const b = button(t, label, async () => { clearTimeout(t._t); t.classList.remove("show"); try { await run(); } catch (error) { toast(error.message); } }, "btn text undo");
  t._t = setTimeout(() => { b.remove(); t.classList.remove("show"); }, 10000);
}
export const undoToast = (message, undo) => actionToast(message, "Undo", async () => { await undo(); toast("Change undone."); });
export async function assign(assignment, targets = picked()) {
  if (!targets.length) return;
  const result = await post("devices/assign", { device_ids: targets.map(d => d.id), assignment, offer_undo: true });
  state.preview = null; await refresh("devices", "playlists");
  undoToast("Content changed.", async () => {
    await post("devices/assign/undo/" + enc(result.undo), {});
    await refresh("devices", "playlists");
  });
}

/* Change content / Show something now / Split a photo: a picker with thumbnails. Pointing at a choice
   previews it on the screen card; Use applies it. */
export function picker(devices, mode = "content") {
  stopDemo(false);
  const group = mode === "content" ? groupOf(devices) : null;
  const titles = { content: "Change content", temporary: "Show something now", split: "Split a photo" };
  const hints = {
    content: `Choose what ${group ? group.name : devices.length === 1 ? devices[0].name : devices.length + " screens"} should show.${touchFirst() ? "" : " Point at a choice to preview it on the screen."}`,
    temporary: "Shown for a while, then the screen goes back to its playlist or item.",
    split: `One photo across ${devices.length} screens, left to right in the order of the screens list.${new Set(devices.map(isPortrait)).size > 1 ? " For one picture that runs on, hang them all the same way: landscape or portrait." : ""}`,
  };
  const dlg = el("dialog", "picker-dialog");
  dlg.innerHTML = `<form method="dialog" class="picker-sheet">
    <header class="picker-head"><div class="grow"><h2></h2><p class="hint"></p></div><button class="hbtn" value="cancel" aria-label="Close">${icon("x")}</button></header>
    <div class="seg picker-tabs" role="tablist" aria-label="Kind of content"></div>
    <label class="search picker-find" hidden>${icon("search")}<input type="search" placeholder="Search" aria-label="Search these choices" autocomplete="off"></label>
    <div class="picker-grid" role="listbox"></div>
    <footer class="picker-foot"><div class="duration grow"></div><button class="btn text" value="cancel">Cancel</button></footer>
  </form>`;
  document.body.append(dlg);
  $("h2", dlg).textContent = titles[mode]; $(".hint", dlg).textContent = hints[mode];
  const grid = $(".picker-grid", dlg), tabs = $(".picker-tabs", dlg), foot = $(".picker-foot", dlg);
  // Tiles in the shape of the screens they are for: upright when every one of them hangs in portrait.
  grid.classList.toggle("portrait", devices.length > 0 && devices.every(isPortrait));
  let selected = null, kind = "item";
  const find = $(".picker-find", dlg), search = $("input", find);
  search.onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };
  search.oninput = () => {
    const q = search.value.trim().toLowerCase(), cards = [...grid.querySelectorAll(".choice-card[data-name]")];
    cards.forEach(c => { c.hidden = !!q && !c.dataset.name.includes(q); });
    grid.querySelectorAll(".choice-new").forEach(c => { c.hidden = !!q; });
    $(".picker-none", grid)?.remove(); if (q && cards.every(c => c.hidden)) grid.append(el("p", "hint picker-none", "Nothing with that name."));
  };
  const use = el("button", "btn pri", "Use"); use.type = "button"; use.disabled = true;
  // What of the photo shows is chosen in its editor, which opens on top; the cards here follow.
  const adjust = el("button", "btn", "Adjust crop"); adjust.type = "button"; adjust.disabled = true;
  adjust.onclick = () => adjustSplit(selected, devices[0], devices.length, group?.gap_mm);
  if (mode === "split" || group) foot.append(adjust);
  // The screens of a group show a photo together, unless you want the same one on each.
  const across = () => mode === "split" || !!group && $(".duration select", dlg).value === "across";
  foot.append(use);

  function preview(row) {
    const item = kind === "playlist" ? designById(row.design_ids[0]) : row;
    if (item) { state.preview = { item, split: across() && isPhoto(item) }; renderScreens(); }
  }
  function fill(type) {
    selected = null; kind = type; use.disabled = adjust.disabled = true; grid.replaceChildren(); state.preview = null; renderScreens();
    for (const b of tabs.children) { const on = b.dataset.kind === type; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); }
    const rows = type === "playlist" ? state.playlists.filter(r => r.design_ids.length)
      : state.designs.filter(r => mode !== "split" || isPhoto(r));
    search.value = ""; find.hidden = rows.length <= 8;
    if (group) offerWays(type);
    // Something new instead: make it, upload it, or start a playlist; afterwards you are back on Screens.
    const create = (iconId, label, sub, run) => {
      const card = el("button", "choice-card choice-new"); card.type = "button";
      card.innerHTML = `<span class="new-art">${icon(iconId)}</span><span class="name">${esc(label)}</span><span class="meta">${esc(sub)}</span>`;
      card.onclick = () => { dlg.close(); run(); };
      grid.append(card);
    };
    if (type === "playlist") create("plus", "New playlist", "Pick items, then it plays here", () => { const a = { type: "playlist" }, way = across() ? overGroup(devices, a) : a; openPlaylist(null, { onSaved: pl => assign({ ...way, playlist_id: pl.id }, devices).catch(e => toast(e.message)) }); });
    else {
      if (mode !== "split") create("plus", "New item", "Text, drawing, agenda…", () => { state.returnTo = "home"; setPage("add"); });
      create("upload", "Upload photo", "From this device", () => { state.returnTo = "home"; $("#quick-upload").click(); });
    }
    for (const row of rows) {
      const thumbId = type === "playlist" ? row.design_ids[0] : row.id;
      const card = el("button", "choice-card"); card.type = "button"; card.setAttribute("role", "option"); card.setAttribute("aria-selected", "false"); card.dataset.name = row.name.toLowerCase();
      card.innerHTML = `<img alt="" loading="lazy" src="${itemPreview(thumbId, devices.length === 1 ? devices[0] : null)}"><span class="name">${esc(row.name)}</span>` +
        (type === "playlist" ? `<span class="meta">${row.design_ids.length} items · ${esc(intervalLabel(row.interval_seconds))}</span>` : "");
      card.onclick = () => {
        selected = row; preview(row); use.disabled = false;
        adjust.disabled = kind === "playlist" || !across() || !canAdjust(row);
        for (const c of grid.children) c.setAttribute("aria-selected", String(c === card));
      };
      card.onpointerenter = card.onfocus = () => preview(row);
      card.ondblclick = () => use.click();
      grid.append(card);
    }
    if (!rows.length && type === "playlist") grid.append(el("p", "hint", "No playlists yet."));
  }
  if (mode === "content") {
    for (const [type, label] of [["item", "Items"], ["playlist", "Playlists"]]) {
      const b = el("button", "", label); b.type = "button"; b.dataset.kind = type; b.setAttribute("role", "tab"); b.onclick = () => fill(type); tabs.append(b);
    }
  } else tabs.remove();
  // What a group does with a photo, and with a playlist.
  function offerWays(type) {
    const list = type === "playlist", box = $(".duration", dlg); adjust.hidden = list;
    const before = $("select", box)?.value || "across";
    box.innerHTML = `<label class="fld"><span class="lbl">${list ? "The screens go" : "A photo goes"}</span><select class="in"><option value="across">${list ? "Through it together" : "Over the screens together"}</option><option value="each">${list ? "Each their own way" : "On every screen, whole"}</option></select></label>${list ? '<p class="hint"></p>' : ""}`;
    const select = $("select", box), say = () => { if (list) $(".hint", box).textContent = across() ? "Photos run over the screens, other items are whole on each. All change together." : "Every screen has its own place and shows every item whole."; };
    select.value = before; say();
    select.onchange = () => { say(); if (selected) { preview(selected); adjust.disabled = kind === "playlist" || !across() || !canAdjust(selected); } };
  }
  if (mode === "temporary") {
    const box = $(".duration", dlg);
    box.innerHTML = '<label class="fld"><span class="lbl">Show for</span><select class="in"><option value="hour">One hour</option><option value="manual">Until I return it</option></select></label>';
    if (devices[0].playback?.next_at) $("select", box).add(new Option("Until the next playlist change", "next"), 0);
  }
  use.onclick = async () => {
    if (!selected) return;
    use.disabled = true;
    try {
      if (mode === "temporary") {
        await command(devices[0], { action: "temporary", item_id: selected.id, duration: $("select", dlg).value });
        undoToast("Showing " + selected.name + " for now.", () => command(devices[0], { action: "return" }));
      } else {
        const a = kind === "playlist" ? { type: kind, playlist_id: selected.id } : { type: kind, item_id: selected.id };
        await assign(mode === "split" ? { ...a, slice: { count: devices.length } } : across() ? overGroup(devices, a, selected) : a, devices);
      }
      dlg.close();
    } catch (e) { toast(e.message); use.disabled = false; }
  };
  dlg.onclose = () => { state.preview = null; dlg.remove(); renderAll(); };
  closeBeside(dlg);
  fill("item"); dlg.showModal();
}
/* A split photo is cut to the shape of the screens together; its editor shows where one screen ends and the next begins. */
const canAdjust = item => (item?.template || "photo") === "photo" && !!item?.has_original;
const adjustSplit = (item, d, count, gap) => openItemEditor(designById(item.id) || item, undefined, undefined, splitShape(d, count), splitLook(d, gap)).catch(e => toast(e.message));
function splitFact(dl, d, item, label = "Source") {
  const part = splitOf(d, item);
  if (!part) return false;
  const dd = fact(dl, label, `Part ${part.index + 1} of ${part.count} of one photo`);
  if (canAdjust(item)) inlineLink(dd, "Adjust crop", () => adjustSplit(item, d, part.count, part.gap_mm));
  return true;
}
/* The playlist of a screen, or of a group that goes through it together: how fast, what is next, every item to jump to. */
function playlistFacts(dl, d, pl) {
  const items = pl.design_ids, idx = d.playback?.index ?? 0, least = d.playback?.at_least_s;
  const dd = fact(dl, "Playlist", ""); dd.append(el("strong", "", pl.name), " · changes " + intervalLabel(Math.max(least || 0, pl.interval_seconds)));
  if (least > pl.interval_seconds) dd.append(el("span", "hint", ", as often as all these frames check in"));
  if (!items.length) return;
  fact(dl, "Next", d.paused || !pl.enabled ? "Paused" : d.playback?.next_id ? (designById(d.playback.next_id)?.name || "Item") + (d.playback.next_at ? " at " + dayTime(d.playback.next_at) : "") : "This item stays");
  const strip = el("div", "order-strip");
  items.forEach((id, i) => {
    const b = el("button", "order-dot", String(i + 1)); b.type = "button";
    b.title = (i === idx ? "Now: " : "Jump to ") + (designById(id)?.name || "Item");
    b.setAttribute("aria-label", b.title); b.setAttribute("aria-current", String(i === idx)); b.disabled = !!d.override;
    b.onclick = async () => { try { await command(d, { action: "jump", index: i }); undoToast("Jumped to " + (designById(id)?.name || "item") + ".", () => command(d, { action: "jump", index: idx })); } catch (e) { toast(e.message); } };
    strip.append(b);
  });
  fact(dl, "Order", strip);
}
const pauseButton = (parent, d) => button(parent, d.paused ? "Resume" : "Pause", async () => {
  await command(d, { action: d.paused ? "resume" : "pause" });
  undoToast(d.paused ? "Playlist resumed." : "Playlist paused.", () => command(d, { action: d.paused ? "pause" : "resume" }));
}, "btn outline", d.paused ? "play" : "pause");

export async function command(d, data) { await post("devices/" + enc(d.id) + "/playback", data); await refresh("devices"); }

function fact(dl, label, value) {
  const dt = el("dt", "", label), dd = el("dd");
  if (value instanceof Node) dd.append(value); else dd.textContent = value;
  dl.append(dt, dd); return dd;
}
function inlineLink(parent, label, run) { const b = el("button", "link-btn", label); b.type = "button"; b.onclick = run; parent.append(" ", b); return b; }

export function renderPanel() {
  const panel = $("#on-screen"), devices = picked(); panel.replaceChildren();
  panel.classList.toggle("empty", !devices.length);
  if (!devices.length) {
    panel.append(el("p", "hint", "Select a screen to see what it shows and change it."));
    return;
  }
  const d = devices[0], single = devices.length === 1, pl = playlistById(base(d)?.playlist_id), group = groupOf(devices);
  // A group that goes through a playlist together is steered as one, by way of a screen that has nothing else on it now.
  const plays = !!(group && pl && devices.every(x => base(x)?.playlist_id === pl.id && base(x).slice)), lead = devices.find(x => !x.override) || d;

  // Header: the screen(s) and actions about the screen itself.
  const head = el("header", "sp-head"), title = el("div", "sp-title grow");
  title.append(el("span", "eyebrow", single ? "On this screen" : group ? "Group of " + devices.length + " screens" : "Selected screens"), el("h2", "", single ? d.name : group ? group.name : devices.length + " screens"));
  head.append(title);
  if (single) { const s = screenStatus(d); head.append(el("span", statusTone(s), s)); }
  const tools = el("div", "sp-tools"); head.append(tools);
  if (state.playlists.some(p => p.design_ids.length)) {
    const demo = button(tools, state.demo ? "Stop preview" : "Preview playlist", () => state.demo ? stopDemo() : startDemo(d, devices.map(x => x.id)), "btn text", state.demo ? "pause" : "play");
    demo.title = "Plays the playlist quickly on the card here. Nothing is sent to the screen.";
  }
  if (single) button(tools, "Details", () => openScreenPage(d), "btn text", "expand").title = "Details";
  if (single) iconButton(tools, "Screen settings", "gear", () => openManage(d));
  if (group) iconButton(tools, "Group settings", "gear", () => openGroup(group, devices));
  if (!(single && state.page === "home")) iconButton(tools, "Close", "x", () => { state.sel.clear(); state.preview = null; stopDemo(false); renderAll(); });
  panel.append(head);

  // Facts: what is on it.
  const body = el("div", "sp-body"); panel.append(body);
  if (single) {
    const view = screenView(d);
    const frame = el("div", "sp-image" + (isPortrait(d) ? " portrait" : ""));
    if (view.src) { const img = el("img"); img.alt = "What " + d.name + " shows now"; img.src = view.src; frame.append(img); }
    else frame.append(el("span", "hint", "Nothing yet"));
    body.append(frame);
    const dl = el("dl", "sp-facts"); body.append(dl);
    if (d.override) fact(dl, "Right now", (d.assignment?.rule_id === "manual" ? "Temporary item" : "Rule") + (d.override.waits_until ? ", as soon as the frame checks in" : d.override.expires_at ? " until " + dayTime(d.override.expires_at) : d.override.until_press ? ", until someone presses the button" : ""));
    fact(dl, "Showing", d.current_item?.name || "Nothing");
    if (pl) {
      splitFact(dl, d, designById(d.current_item?.id), "Photo");
      playlistFacts(dl, d, pl);
    } else if (base(d)?.type === "item" && !splitFact(dl, d, designById(d.current_item?.id))) fact(dl, "Source", "A single item");
    if (d.group) { const g = fact(dl, "Group", `${d.group.name}, ${d.group.index + 1} of ${d.group.count}${d.playback?.screens?.length > 1 ? ", in one playlist together" : ""}`); inlineLink(g, "Select all", () => { state.sel = new Set(state.devices.filter(x => sameGroup(x, d)).map(x => x.id)); renderAll(); }); }
    const quiet = d.settings.quiet || {}, start = quiet.from || pl?.quiet_start, end = quiet.to || pl?.quiet_end;
    const q = fact(dl, "Quiet hours", start && end ? start + "–" + end : "Off"); inlineLink(q, "Edit", () => editQuiet(d));
    const n = state.rules.filter(r => r.enabled && r.target_device_ids?.includes(d.id)).length;
    const r = fact(dl, "Rules", n ? n + (n === 1 ? " rule can interrupt" : " rules can interrupt") : "None can interrupt");
    if (n) inlineLink(r, "View", () => { state.ruleScreen = d.id; setPage("rules"); renderRules(); });
    fact(dl, "Status", [d.last_seen ? (d.available === false ? "Last seen " : "Seen ") + dayTime(d.last_seen) : "No check-in yet", d.battery_percent != null ? "battery " + d.battery_percent + "%" : "", isFrame(d) ? "over " + (isWifi(d) && d.last_link !== "bluetooth" ? "Wi-Fi" : "Bluetooth") : "simulated"].filter(Boolean).join(" · "));
  } else {
    if (group) body.append(wall(devices, group));
    else { const names = el("div", "sp-names"); devices.forEach(x => names.append(el("span", "chip", x.name))); body.append(names); }
    const what = x => { const { slice, ...rest } = base(x) || {}; return JSON.stringify(rest); }, same = devices.every(x => what(x) === what(d));
    const item = designById(lead.current_item?.id), part = splitOf(lead, item);
    const together = part && devices.every(x => x.current_item?.id === item.id && splitOf(x, item)?.count === part.count);
    const dl = el("dl", "sp-facts"); body.append(dl);
    const dd = fact(dl, "Showing", together ? `${item.name}, split over ${part.count} screens` : plays && devices.every(x => x.current_item?.id === item?.id) ? `${item.name}, whole on every screen`
      : plays ? "Something else on one of them for now" : same ? (pl ? `All play ${pl.name}${group ? ", each their own way" : ""}` : "All show " + (d.current_item?.name || "nothing")) : "Different content");
    if (together && canAdjust(item)) inlineLink(dd, "Adjust crop", () => adjustSplit(item, lead, part.count, part.gap_mm));
    if (plays) {
      playlistFacts(dl, lead, pl);
      if (panelOf(d).button) fact(dl, "Button", "A press on one moves all of them on." + (devices.some(isWifi) ? " The others follow at their next check-in, or when you press theirs." : ""));
    }
    if (group) { const g = fact(dl, "Space between", group.gap_mm ? group.gap_mm + " mm" : "None"); inlineLink(g, "Edit", () => openGroup(group, devices)); }
  }

  // A screen waiting to be cleared and removed: say so, and offer to keep it.
  if (single && d.removing) {
    const note = el("div", "banner sp-removing");
    note.append(el("span", "grow", "This screen gets a blank image at its next check-in and is then removed." + (isWifi(d) ? " Tap its button to finish sooner." : isFrame(d) ? "" : " Check in now from Screen settings to finish sooner.")));
    button(note, "Keep this screen", async () => {
      try { await post("devices/" + enc(d.id) + "/cancel-removal", {}); await refresh("devices", "playlists", "rules"); toast("The screen stays, with its content back."); }
      catch (error) { toast(error.message); }
    }, "btn tint");
    panel.append(note);
    return;
  }

  // Action bar: changing what it shows. One primary, the rest lighter.
  const actions = el("div", "sp-actions"); panel.append(actions);
  button(actions, "Change content", () => picker(devices), "btn pri", "edit");
  if (!group && devices.length >= 2 && devices.length <= 4) button(actions, "Split a photo", () => picker(devices, "split"), "btn tint", "split");
  if (single) {
    if (d.override) button(actions, backLabel(d), () => command(d, { action: "return" }), "btn tint", "refresh");
    else button(actions, "Show something now", () => picker(devices, "temporary"), "btn tint", "show");
    if (pl) pauseButton(actions, d);
  } else if (plays) pauseButton(actions, lead);

  // Simulator: the round button, for screens without hardware.
  if (single && !isFrame(d) && panelOf(d).button) {
    const sim = el("div", "sp-sim");
    sim.append(el("span", "sp-sim-label", "Round button"), el("span", "hint grow", "Try what a press does on this simulated screen"));
    for (const [press, label, mark] of [["single", "Single", "●"], ["double", "Double", "●●"], ["long", "Long", "━"]]) {
      const b = el("button", "sim-press"); b.type = "button"; b.innerHTML = `<i aria-hidden="true">${mark}</i>${label}`;
      b.setAttribute("aria-label", label + " press on " + d.name);
      b.onclick = async () => { try { await pressScreen(d.id, press); } catch (e) { toast(e.message); } };
      sim.append(b);
    }
    panel.append(sim);
  }
}

/* The screens of a group as they hang, with the space between them. */
function wall(devices, group) {
  const box = el("div", "sp-wall");
  for (const d of devices) {
    const view = screenView(d), part = el("figure", "sp-part" + (isPortrait(d) ? " portrait" : "")), img = el("img");
    if (view.src) { img.alt = "What " + d.name + " shows now"; img.src = view.src; part.append(img); } else part.append(el("span", "hint", "Nothing yet"));
    part.append(el("figcaption", "", d.name)); box.append(part);
  }
  const share = gapShare(splitLook(devices[0], group.gap_mm), isPortrait(devices[0]));
  box.style.setProperty("--gap", 100 * share / (devices.length + share * (devices.length - 1)) + "%");
  return box;
}

function editQuiet(d) {
  const dlg = el("dialog", "small-dialog");
  dlg.innerHTML = `<form method="dialog" class="small-sheet"><h2>Quiet hours · ${esc(d.name)}</h2>
    <p class="hint">No changes reach this screen between these times. Leave both empty to use the playlist's quiet hours.</p>
    <div class="quiet-hours"><label class="fld"><span class="lbl">From</span><input class="in" type="time" name="from"></label><label class="fld"><span class="lbl">To</span><input class="in" type="time" name="to"></label></div>
    <div class="form-actions"><button type="button" class="btn text clear-quiet">Turn off</button><span class="grow"></span><button class="btn text" value="cancel">Cancel</button><button type="button" class="btn pri save-quiet">Save</button></div></form>`;
  document.body.append(dlg); const f = $("form", dlg);
  for (const k of ["from", "to"]) f.elements[k].value = d.settings.quiet?.[k] || "";
  const path = "devices/" + enc(d.id) + "/settings";
  async function save(quiet) {
    await api(path, json("PUT", { ...d.settings, quiet })); await refresh("devices"); dlg.close();
    undoToast("Quiet hours saved.", async () => { const current = state.devices.find(x => x.id === d.id); await api(path, json("PUT", { ...current.settings, quiet: d.settings.quiet })); await refresh("devices"); });
  }
  $(".save-quiet", dlg).onclick = () => save({ from: f.elements.from.value || null, to: f.elements.to.value || null }).catch(e => toast(e.message));
  $(".clear-quiet", dlg).onclick = () => save({ from: null, to: null }).catch(e => toast(e.message));
  dlg.onclose = () => dlg.remove(); dlg.showModal();
}
