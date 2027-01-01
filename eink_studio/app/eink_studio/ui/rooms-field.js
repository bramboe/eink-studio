/* The rooms of an item with the temperature of every room: which, in which order, and what is comfortable there.
   The server keeps them as text, one line per room: source|name|floor|comfortable from|to (see rooms.py). */
import { $, esc, icon, setField } from "./state.js";
import { movable } from "./movable.js";

const MOST = 12;
const clean = text => text.replace(/[|\s]+/g, " ").trim().slice(0, 40);
const parse = text => String(text || "").split("\n").map(line => line.split("|")).filter(p => p[0] && p[1]).map(([source, name, floor = "", low = "", high = ""]) => ({ source, name, floor, low, high }));
const write = rooms => rooms.map(r => [r.source, r.name, r.floor, r.low, r.high].join("|")).join("\n");
const said = text => Object.fromEntries(String(text || "").split("\n").filter(Boolean).map(line => line.split(" ")));
const zone = r => r.low !== "" && r.high !== "" ? `comfortable ${r.low}–${r.high}°` : r.low !== "" ? `comfortable from ${r.low}°` : r.high !== "" ? `comfortable up to ${r.high}°` : "no comfort zone";

/* `live`: is there a Home Assistant to choose from. `names(domain)` gives its choices, `choose(domain, field, button,
   current, pick, skip)` opens them as a menu, and `changed(read)` hears every change; `read`: with new temperatures. */
export function roomsField(values, { live, names, choose, changed }) {
  const wrap = document.createElement("div"); wrap.className = "rooms-field wide";
  wrap.innerHTML = `<h3 id="rooms-title">Rooms</h3><div class="choice-list" role="list" aria-labelledby="rooms-title"></div>
    <p class="hint" data-none>No rooms yet.</p><div data-add><button type="button" class="btn" aria-haspopup="listbox" aria-expanded="false">${icon("plus")}Add a room</button></div>
    <p class="hint" data-hint></p><span class="visually-hidden" aria-live="polite"></span>
    <div class="fld select entity" data-outdoor><span class="lbl">Outside</span><button type="button" class="sel-btn" aria-label="Outside" aria-haspopup="listbox" aria-expanded="false"></button></div>
    <input type="hidden" name="rooms"><input type="hidden" name="outdoor">`;
  const list = $("[role=list]", wrap), rooms = $("[name=rooms]", wrap), outdoor = $("[name=outdoor]", wrap), add = $("[data-add]", wrap), outside = $("[data-outdoor]", wrap);
  let all = parse(values.rooms), now = said(values.readings), open = null;
  const keep = () => setField(rooms, write(all));
  const named = async (button, domain, id) => { button.textContent = id; try { const found = (await names(domain)).find(c => c.entity_id === id); if (found) button.textContent = found.name; } catch (_) { /* its id says enough */ } };
  const line = r => [now[r.source] !== undefined ? `${now[r.source]}°` : "no reading", zone(r), r.floor].filter(Boolean).join(" · ");

  function draw(focus) {
    keep(); list.replaceChildren(...all.map(row));
    $("[data-none]", wrap).hidden = !!all.length; add.hidden = !live || all.length >= MOST;
    $("[data-hint]", wrap).textContent = all.length >= MOST ? `${MOST} rooms is the most that fits on a screen.` : all.length > 9 ? "Up to 9 rooms are easy to read from across the room." : all.length ? "The first room is at the top of the screen. A line comes between two floors." : "";
    if (focus) $(focus, list)?.focus();
  }
  function row(r) {
    const at = all.indexOf(r), isOpen = open === r, item = document.createElement("div");
    item.className = "choice pl-item" + (isOpen ? " open" : ""); item.dataset.at = at; item.setAttribute("role", "listitem");
    item.innerHTML = `<div class="pl-row"><button type="button" class="pl-grip" aria-label="Move ${esc(r.name)}. Drag, or use the up and down arrow keys"><i aria-hidden="true"></i></button>
      <button type="button" class="pl-open" aria-expanded="${isOpen}"><span class="t"><b>${esc(r.name)}</b><small>${esc(line(r))}</small></span><svg class="i"><use href="#i-chev"/></svg></button>
      <button type="button" class="btn icon pl-out" aria-label="Leave out ${esc(r.name)}">${icon("x")}</button></div>`;
    $(".pl-open", item).onclick = () => { open = isOpen ? null : r; draw(`[data-at="${at}"] .pl-open`); };
    $(".pl-out", item).onclick = () => { all = all.filter(x => x !== r); draw(); ($(`[data-at="${Math.min(at, all.length - 1)}"] .pl-out`, list) || $("button", add)).focus(); changed(false); };
    movable(item, $(".pl-grip", item), to => {
      to = Math.max(0, Math.min(all.length - 1, to));
      if (to !== at) { all.splice(at, 1); all.splice(to, 0, r); $("[aria-live]", wrap).textContent = `${r.name} is now number ${to + 1} of ${all.length}.`; changed(false); }
      draw(`[data-at="${to}"] .pl-grip`); // also when it is back where it was: the page may have moved it
    });
    if (isOpen) item.append(options(r, item));
    return item;
  }
  function options(r, item) {
    const box = document.createElement("div"); box.className = "pl-options";
    box.innerHTML = `<div class="form-grid"><label class="fld"><span class="lbl">Name</span><input class="in" type="text" maxlength="40" data-key="name"></label>
      <label class="fld"><span class="lbl">Floor</span><input class="in" type="text" maxlength="40" data-key="floor"></label>
      <label class="fld"><span class="lbl">Comfortable from</span><input class="in" type="number" step="0.5" data-key="low"></label>
      <label class="fld"><span class="lbl">Comfortable to</span><input class="in" type="number" step="0.5" data-key="high"></label>
      <div class="fld select entity form-span"><span class="lbl">Sensor</span><button type="button" class="sel-btn" aria-label="Sensor" aria-haspopup="listbox" aria-expanded="false"></button></div></div>`;
    box.querySelectorAll("[data-key]").forEach(input => {
      setField(input, r[input.dataset.key]);
      // Without a name there is no room: then it keeps the one it had.
      input.oninput = () => { const text = clean(input.value); if (!text && input.dataset.key === "name") return; r[input.dataset.key] = text; keep(); $(".pl-open b", item).textContent = r.name; $(".pl-open small", item).textContent = line(r); };
    });
    const fld = $(".entity", box), button = $("button", fld);
    named(button, "room", r.source);
    opens(fld, button, () => choose("room", fld, button, r.source, c => { r.source = c.entity_id; draw(`[data-at="${all.indexOf(r)}"] .entity button`); changed(true); }, all.filter(x => x !== r).map(x => x.source)));
    return box;
  }
  function opens(fld, button, show) {
    button.disabled = !live;
    fld.onclick = e => { if (!live || e.target.closest(".menu")) return; e.preventDefault(); e.stopPropagation(); show(); };
  }
  opens(add, $("button", add), () => choose("room", add, $("button", add), "", c => {
    const room = { source: c.entity_id, name: c.room, floor: c.floor, low: String(c.low), high: String(c.high) };
    all.splice(all.findLastIndex(r => r.floor === room.floor) + 1 || all.length, 0, room); now[c.entity_id] ??= c.value === "—" ? undefined : c.value;
    open = null; draw(`[data-at="${all.indexOf(room)}"] .pl-open`); changed(true);
  }, all.map(r => r.source)));
  let shown = null; // the form may already have the new value when we hear of it
  const showOutdoor = id => {
    setField(outdoor, id); if (shown === id) return;
    shown = id; if (id) named($("button", outside), "outdoor", id); else $("button", outside).textContent = "Not on the screen";
  };
  opens(outside, $("button", outside), () => choose("outdoor", outside, $("button", outside), outdoor.value, c => { showOutdoor(c.entity_id); changed(true); }, []));
  /* What Home Assistant said: new temperatures, and for a new item the rooms it proposes. */
  wrap.update = answer => {
    now = said(answer.readings);
    if (write(all) !== answer.rooms) { all = parse(answer.rooms); open = null; draw(); }
    else list.querySelectorAll(".pl-open small").forEach((small, i) => { small.textContent = line(all[i]); });
    showOutdoor(answer.outdoor || "");
  };
  showOutdoor(values.outdoor || ""); draw();
  return wrap;
}
