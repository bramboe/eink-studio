import { $, state, enc, esc, icon, isPortrait, isWifi } from "./state.js";
import { api, json, toast } from "./api.js";
import { refresh, renderAll } from "./navigation.js";
import { screenView } from "./screens.js";
import { actionToast, picker } from "./on-screen.js";
import { askToClose, closeBeside, mayDrop } from "./unsaved.js";

/* ---------- a group of screens ----------
   2 to 4 screens that hang side by side and show one photo together. You put them in order by pressing the button
   on each frame from left to right, or by choosing them here. While this window is open the buttons of the frames do
   nothing else (see groups.Pairing in the server). */
const MOST = 4, MOST_GAP = 200;

/* `group`: the one to change, or null for a new one. `start`: the screens to begin with, from left to right.
   `pair`: two screens that hang side by side, of which you only still say which one is on the left.
   `joins`: a screen that comes into this group, at a place you choose. */
export function openGroup(group, start = [], { pair = null, joins = null } = {}) {
  const byId = id => state.devices.find(d => d.id === id);
  const before = start.map(d => d.id); let ids = [...before], note = "", named = !!group;
  const [one, other] = pair || [], open = () => pair && !ids.length; // the pair is asked about as long as nobody is chosen
  const dlg = document.createElement("dialog"); dlg.className = "picker-dialog group-dialog";
  dlg.innerHTML = `<form method="dialog" class="picker-sheet">
    <header class="picker-head"><div class="grow"><h2>${group ? "Group settings" : "Group screens"}</h2><p class="hint">Screens that hang side by side, from left to right. They can show one photo together.</p></div><button type="button" class="hbtn shut" aria-label="Close">${icon("x")}</button></header>
    <div class="group-body">
      <p class="banner group-say" role="status"></p>
      <ol class="group-row" aria-label="In this group, from left to right"></ol>
      <div class="group-more" role="group" aria-label="Other screens"></div>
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
  const free = () => state.devices.filter(d => !ids.includes(d.id) && !d.removing && (!d.group || d.group.group === group?.group) && (!open() || d.id === one.id || d.id === other.id));
  const dirty = () => ids.join() !== before.join() || Number(gap.value) !== (group?.gap_mm || 0) || named && name.value.trim() !== (group?.name || "");

  function say() {
    if (note) return note;
    if (open()) return `Which one hangs on the left, ${one.name} or ${other.name}? ${buttons ? "Press its button, or choose it below." : "Choose it below."}`;
    if (joins && !ids.includes(joins.id)) return `${buttons ? `Press the button on ${joins.name}, or choose it below.` : `Choose ${joins.name} below.`} Then move it to where it hangs.`;
    const last = byId(ids.at(-1))?.name, press = buttons ? "press the button on" : "choose";
    if (!ids.length) return buttons ? "Press the button on the frame on the far left, or choose it below. It takes a few seconds to show up here; wait for that before you press the next one." : "Choose the screen on the far left.";
    if (ids.length >= MOST) return `That is ${MOST}, the most a group can have.`;
    const next = ids.length === 1 ? `Now ${press} the one to the right of it.` : `Is there another one to the right? Then ${press} it too.`;
    return `${last} is number ${ids.length}. ${next}`;
  }
  function add(id) {
    const d = byId(id); note = "";
    if (!d) return;
    if (ids.includes(id)) note = `${d.name} is number ${ids.indexOf(id) + 1} already.`;
    else if (d.group && d.group.group !== group?.group) note = `${d.name} is in the group ${d.group.name}. Take it out there first.`;
    else if (ids.length >= MOST) note = `A group has ${MOST} screens at most, so ${d.name} does not fit.`;
    else if (open() && (id === one.id || id === other.id)) ids.push(id, id === one.id ? other.id : one.id);
    else ids.push(id);
  }
  function small(label, iconId, run, off) {
    const b = document.createElement("button"); b.type = "button"; b.className = "hbtn"; b.innerHTML = icon(iconId); b.title = label; b.setAttribute("aria-label", label); b.disabled = off;
    b.onclick = () => { run(); note = ""; draw(); ([...dlg.querySelectorAll(".group-row button")].find(x => x.title === label && !x.disabled) || $(".group-row button:not(:disabled), .group-more button", dlg))?.focus(); };
    return b;
  }
  function draw() {
    ids = ids.filter(byId); $(".group-say", dlg).textContent = say();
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
    const more = $(".group-more", dlg), left = free(); more.replaceChildren(); more.hidden = !left.length || ids.length >= MOST;
    for (const d of left) {
      const b = document.createElement("button"); b.type = "button"; b.className = "fchip"; b.innerHTML = icon("plus") + `<span>${esc(d.name)}</span>`; b.setAttribute("aria-label", "Add " + d.name);
      b.onclick = () => { add(d.id); draw(); ($(".group-more button", dlg) || save).focus(); }; more.append(b);
    }
    if (!named) name.value = ids.map(id => byId(id).name).join(" + ").slice(0, 60);
    save.disabled = ids.length < 2;
  }
  name.oninput = () => { named = !!name.value.trim(); };

  /* Hear which buttons are pressed for as long as this window is open. */
  let hurry = null;
  async function listen() {
    let after = null;
    while (dlg.open) {
      try {
        const heard = await api("groups/pairing", json("POST", { after }));
        if (after !== null && heard.device_ids.length && dlg.open) { heard.device_ids.forEach(add); draw(); }
        after = heard.number;
      } catch (_) { /* the app is away for a moment; the next round hears what was pressed */ }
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
