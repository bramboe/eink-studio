import { $, state, enc, esc, icon, isPortrait, isWifi } from "./state.js";
import { api, json, toast } from "./api.js";
import { refresh, renderAll } from "./navigation.js";
import { screenView } from "./screens.js";
import { actionToast, picker } from "./on-screen.js";
import { askToClose, closeBeside, mayDrop } from "./unsaved.js";

/* ---------- a group of screens ----------
   2 to 4 screens that hang side by side and show one photo together. You put them in order by pressing the button
   on each frame from left to right, by tapping two frames against each other and saying which one hangs on the left,
   or by choosing them here. While this window is open the buttons of the frames do nothing else (see groups.Pairing
   in the server). */
const MOST = 4, MOST_GAP = 200;

/* `group`: the one to change, or null for a new one. `start`: the screens to begin with, from left to right.
   `pair`: two screens that hang side by side, of which you only still say which one is on the left.
   `joins`: a screen that comes into this group, at a place you choose. */
export function openGroup(group, start = [], { pair = null, joins = null } = {}) {
  const byId = id => state.devices.find(d => d.id === id);
  const before = start.map(d => d.id); let ids = [...before], note = "", named = !!group, tapped = null; // tapped: two frames of which you still have to say which hangs on the left
  const [one, other] = pair || [], open = () => pair && !ids.length; // the pair is asked about as long as nobody is chosen
  const dlg = document.createElement("dialog"); dlg.className = "picker-dialog group-dialog";
  dlg.innerHTML = `<form method="dialog" class="picker-sheet">
    <header class="picker-head"><div class="grow"><h2>${group ? "Group settings" : "Group screens"}</h2><p class="hint">Screens that hang side by side, from left to right. They can show one photo together.</p></div><button type="button" class="hbtn shut" aria-label="Close">${icon("x")}</button></header>
    <div class="group-body">
      <p class="banner group-say" role="status"></p>
      <div class="group-more group-tap" role="group" aria-label="Which one hangs on the left?" hidden></div>
      <ol class="group-row" aria-label="In this group, from left to right"></ol>
      <div class="group-more group-others" role="group" aria-label="Other screens"></div>
      <label class="fld"><span class="lbl">Name</span><input class="in" name="name" maxlength="60" autocomplete="off"></label>
      <label class="fld"><span class="lbl">Space between the pictures, in mm</span><input class="in" name="gap" type="number" inputmode="numeric" min="0" max="${MOST_GAP}" step="1"></label>
      <small class="hint">Measure from the edge of one picture to the edge of the next. That part is left out of the photo, so lines run on from frame to frame. With 0 nothing is left out.</small>
    </div>
    <footer class="picker-foot">${group ? '<button type="button" class="btn warn end">End group</button>' : ""}<span class="grow"></span><button type="button" class="btn text shut">Cancel</button><button type="submit" class="btn pri save">Save</button></footer>
  </form>`;
  document.body.append(dlg);
  const form = $("form", dlg), name = form.elements.name, gap = form.elements.gap, save = $(".save", dlg);
  name.value = group?.name || ""; gap.value = group?.gap_mm || 0;
  const buttons = state.devices.some(isWifi); // frames that tell the app when their button is pressed
  const knocks = state.devices.filter(d => d.feels_knocks && !d.removing).length > 1; // and that feel a tap against each other
  const free = () => state.devices.filter(d => !ids.includes(d.id) && !d.removing && (!d.group || d.group.group === group?.group) && (!open() || d.id === one.id || d.id === other.id));
  const dirty = () => ids.join() !== before.join() || Number(gap.value) !== (group?.gap_mm || 0) || named && name.value.trim() !== (group?.name || "");

  function say() {
    if (tapped) { const [a, b] = tapped.map(id => byId(id).name); return `${a} and ${b} were tapped together. Which one hangs on the left? Press its button, or choose it here.`; }
    if (note) return note;
    if (open()) return `Which one hangs on the left, ${one.name} or ${other.name}? ${buttons ? "Press its button, or choose it below." : "Choose it below."}`;
    if (joins && !ids.includes(joins.id)) return `${buttons ? `Press the button on ${joins.name}, or choose it below.` : `Choose ${joins.name} below.`} Then move it to where it hangs.`;
    const last = byId(ids.at(-1))?.name, press = buttons ? "press the button on" : "choose";
    if (!ids.length && knocks) return "Take two frames in your hands and tap them gently against each other, twice. Or press the button on the frame on the far left, or choose it below. It takes a few seconds to show up here; wait for that before you go on.";
    if (!ids.length) return buttons ? "Press the button on the frame on the far left, or choose it below. It takes a few seconds to show up here; wait for that before you press the next one." : "Choose the screen on the far left.";
    if (ids.length >= MOST) return `That is ${MOST}, the most a group can have.`;
    const next = ids.length === 1 ? `Now ${press} the one to the right of it.` : `Is there another one to the right? Then ${press} it too${knocks ? ", or tap it against one of these" : ""}.`;
    return `${last} is number ${ids.length}. ${next}`;
  }
  function add(id, at = ids.length) {
    const d = byId(id); note = "";
    if (!d) return;
    if (ids.includes(id)) note = `${d.name} is number ${ids.indexOf(id) + 1} already.`;
    else if (!refused(d, 1)) ids.splice(at, 0, id);
  }
  function choose(id) { // a press, or a choice here. Of a pair this is the left one, so the other comes to its right
    const right = open() && pair.some(d => d.id === id) ? (id === one.id ? other.id : one.id) : null;
    add(id);
    if (right && ids.includes(id)) add(right);
  }
  function refused(d, more) { // why this screen cannot be in the group with so many more, in `note`
    if (d.group && d.group.group !== group?.group) note = `${d.name} is in the group ${d.group.name}. Take it out there first.`;
    else if (ids.length + more > MOST) note = `A group has ${MOST} screens at most, so ${d.name} does not fit.`;
    else return false;
    return true;
  }
  /* Two frames felt a knock at the same moment. Hanging them up is a knock too, so frames that are in already say nothing. */
  function together(two) {
    const fresh = two.map(byId).filter(d => d && !ids.includes(d.id));
    if (!two.every(byId) || !fresh.length) return;
    note = ""; tapped = null;
    if (!fresh.some(d => refused(d, fresh.length))) tapped = two;
  }
  function hangsLeft(left) {
    const right = tapped.find(id => id !== left); tapped = null; note = "";
    if (ids.includes(right)) add(left, ids.indexOf(right));
    else { if (!ids.includes(left)) add(left); add(right, ids.indexOf(left) + 1); }
  }
  function hear({ kind, device_ids: [id, other] }) {
    if (kind === "tap") return together([id, other]);
    if (kind === "press" && tapped?.includes(id)) return hangsLeft(id);
    if (kind === "press") { tapped = null; return choose(id); }
    if (byId(id) && !tapped && !open() && !ids.includes(id)) note = `${byId(id).name} felt a tap. Waiting for the other frame, which can take half a minute. Nothing? Tap them again, or press their buttons.`;
  }
  function small(label, iconId, run, off) {
    const b = document.createElement("button"); b.type = "button"; b.className = "hbtn"; b.innerHTML = icon(iconId); b.title = label; b.setAttribute("aria-label", label); b.disabled = off;
    b.onclick = () => { run(); note = ""; draw(); ([...dlg.querySelectorAll(".group-row button")].find(x => x.title === label && !x.disabled) || $(".group-row button:not(:disabled), .group-others button", dlg))?.focus(); };
    return b;
  }
  function chip(text, label, iconId, run) {
    const b = document.createElement("button"); b.type = "button"; b.className = "fchip"; b.innerHTML = icon(iconId) + `<span>${esc(text)}</span>`; if (label) b.setAttribute("aria-label", label);
    b.onclick = () => { run(); draw(); ($(".group-others:not([hidden]) button", dlg) || save).focus(); };
    return b;
  }
  function draw() {
    ids = ids.filter(byId); if (tapped && !tapped.every(byId)) tapped = null;
    $(".group-say", dlg).textContent = say();
    const which = $(".group-tap", dlg); which.replaceChildren(); which.hidden = !tapped;
    for (const id of tapped || []) which.append(chip(byId(id).name, `${byId(id).name} hangs on the left`, "left", () => hangsLeft(id)));
    if (tapped) which.append(chip("Not these two", "", "x", () => { tapped = null; }));
    const row = $(".group-row", dlg); row.replaceChildren();
    ids.forEach((id, i) => {
      const d = byId(id), li = document.createElement("li"), view = screenView(d);
      li.innerHTML = `<span class="group-pic${isPortrait(d) ? " portrait" : ""}">${view.src ? `<img alt="" src="${esc(view.src)}">` : ""}<b>${i + 1}</b></span><span class="nm">${esc(d.name)}</span>`;
      const tools = document.createElement("span"); tools.className = "group-tools";
      tools.append(small(`Move ${d.name} to the left`, "left", () => { [ids[i - 1], ids[i]] = [ids[i], ids[i - 1]]; }, i === 0),
        small(`Move ${d.name} to the right`, "right", () => { [ids[i + 1], ids[i]] = [ids[i], ids[i + 1]]; }, i === ids.length - 1),
        small(`Take ${d.name} out`, "x", () => ids.splice(i, 1), false));
      li.append(tools); row.append(li);
    });
    const more = $(".group-others", dlg), left = free(); more.replaceChildren(); more.hidden = !!tapped || !left.length || ids.length >= MOST; // one question at a time
    for (const d of left) more.append(chip(d.name, "Add " + d.name, "plus", () => choose(d.id)));
    if (!named) name.value = ids.map(id => byId(id).name).join(" + ").slice(0, 60);
    save.disabled = ids.length < 2;
  }
  name.oninput = () => { named = !!name.value.trim(); };

  /* Hear which buttons are pressed and which frames are tapped for as long as this window is open. */
  let hurry = null;
  async function listen() {
    let after = null;
    while (dlg.open) {
      try {
        const { number, heard } = await api("groups/pairing", json("POST", { after }));
        if (after !== null && heard.length && dlg.open) { heard.forEach(hear); draw(); }
        after = number;
      } catch (_) { /* the app is away for a moment; the next round hears what was missed */ }
      await new Promise(done => { hurry = done; setTimeout(done, 1000); });
    }
    api("groups/pairing", { method: "DELETE" }).catch(() => {});
  }

  form.onsubmit = async e => {
    e.preventDefault(); save.disabled = true;
    try {
      const body = { name: name.value, device_ids: ids, gap_mm: Number(gap.value) };
      const saved = await api("groups" + (group ? "/" + enc(group.group) : ""), json(group ? "PATCH" : "POST", body));
      await refresh("devices"); dlg.close();
      state.sel = new Set(saved.device_ids); state.preview = null; renderAll();
      if (group) toast("Group saved."); else actionToast(`${saved.name} is a group now.`, "Choose a photo", () => picker(state.devices.filter(d => state.sel.has(d.id))));
    } catch (error) { toast(error.message); save.disabled = false; }
  };
  if (group) $(".end", dlg).onclick = async () => {
    if (!confirm(`End the group ${group.name}? The screens stay. A photo they show together is then whole on each of them.`)) return;
    try { await api("groups/" + enc(group.group), { method: "DELETE" }); dlg.close(); await refresh("devices"); toast("The group is gone. Its screens are still here."); }
    catch (error) { toast(error.message); }
  };
  dlg.addEventListener("cancel", e => { if (!mayDrop(dirty())) e.preventDefault(); });
  for (const b of dlg.querySelectorAll(".shut")) b.onclick = () => askToClose(dlg);
  dlg.onclose = () => { hurry?.(); dlg.remove(); };
  closeBeside(dlg); draw(); dlg.showModal(); listen();
  return dlg;
}
