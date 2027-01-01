import { base, groupOf, isPhoto, slicePreview, sameGroup, startImage, panelImage, state, enc, icon, esc, $, HOUSINGS, touchFirst, plural, panelOf, isPortrait, itemPreview, itemOriginal } from "./state.js";
import { playlistById, toast, designById, api, json } from "./api.js";
import {renderPanel, screenStatus} from "./on-screen.js";
import { renderAll, refresh } from "./navigation.js";
import { renderGallery } from "./library.js";
import { openPlaylist } from "./playlists.js";
import { blockOf, moveScreen } from "./screen-settings.js";
import { openGroup } from "./groups.js";
import { openScreenDialog } from "./add-screen.js";
import { renderUpdates } from "./updates.js";
import { clock, later } from "./times.js";

/* ---------- screens ---------- */
const rowMQ = matchMedia("(max-width:880px)"), isRow = () => rowMQ.matches, reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
const lastKey = {};
/* Demo: plays a playlist on one screen in the app only, quickly, so you see how it will look. The screen's
   own playlist when it has one, otherwise the first playlist. One full round, then the screen shows its
   real content again. Nothing is sent to the screen. */
const DEMO_MS = 2800;
function demoPlaylistFor(device) {
  const a = device.assignment;
  const own = a?.type === "playlist" ? playlistById(a.playlist_id) : null;
  return (own && own.design_ids.length ? own : state.playlists.find(pl => pl.design_ids.length)) || null;
}
function stopDemo(redraw = true) {
  if (!state.demo) return;
  clearInterval(state.demo.timer); state.demo = null;
  if (redraw) { renderScreens(); renderPanel(); }
}
function startDemo(device, ids=[device.id]) {
  const pl = demoPlaylistFor(device);
  if (!pl) return toast("Create a playlist first: the demo plays it on this screen.");
  stopDemo(false);
  state.demo = { deviceId: device.id, deviceIds: ids, playlist: pl, index: 0 };
  state.demo.timer = setInterval(() => {
    if(document.hidden) return;
    if (!state.demo) return;
    state.demo.index += 1;
    if (state.demo.index >= state.demo.playlist.design_ids.length) { stopDemo(); return; }
    renderScreens(); renderPanel();
  }, DEMO_MS);
  renderScreens(); renderPanel();
}
function screenView(device) {
  const ident = state.identify?.[device.id];
  if (ident && ident.until > Date.now())
    return { src: `api/identify-image?number=${ident.number}&colour=${enc(ident.colour || "")}`, key: `id${ident.number}`, tags: `<span class="tag prev">Identify ${ident.number}</span>` };
  if (state.demo && state.demo.deviceIds.includes(device.id)) {
    const { playlist, index } = state.demo, id = playlist.design_ids[index], item = designById(id);
    // A group that does not play it one by one shows its photos together, here too.
    const mine = groupOf(state.devices.filter(d => state.demo.deviceIds.includes(d.id))) && !(base(device)?.playlist_id === playlist.id && !base(device).slice) ? device.group : null;
    return { src: mine && item && isPhoto(item) ? slicePreview(item, device, mine.index, mine.count, mine.gap_mm) : itemPreview(item || id, device), key: `demo${id}`,
      tags: `<span class="tag prev">${icon("play")}Demo ${index + 1}/${playlist.design_ids.length}</span>` };
  }
  if (state.preview && state.sel.has(device.id)) {
    // The latest version: its framing can have changed while the picker is open.
    const item = designById(state.preview.item.id) || state.preview.item, order = selectedOrder(), index = order.indexOf(device.id);
    if (state.preview.split && order.length >= 2 && order.length <= 4) return { src: slicePreview(item, device, index, order.length, groupOf(state.devices.filter(d => state.sel.has(d.id)))?.gap_mm), key: `p${item.id}/${index}/${order.length}`, tags: `<span class="tag prev">Preview</span><span class="tag">${index + 1}/${order.length}</span>` };
    return { src: itemPreview(item, device), key: `p${item.id}`, tags: '<span class="tag prev">Preview</span>' };
  }
  if (!device.current_item && device.start_image) return { src: startImage(device), key: `s${device.start_image}` };
  if (!device.current_item && !device.updated_at) return { src: "", key: "" };
  const shown = device.current_item && designById(device.current_item.id);
  if (state.showOriginals && shown?.has_original) return { src: itemOriginal(shown, device), key: `o${shown.id}${shown.updated_at || ""}` };
  return { src: panelImage(device), key: `d${device.updated_at || ""}${device.photo16_shown ? "+" : ""}${device.child_lock_shown ? "l" : ""}${device.battery_low_shown ? "b" : ""}` };
}
function renderScreens() {
  renderUpdates();
  const list = $("#screen-list"), keep = isRow() ? list.scrollLeft : list.scrollTop; list.replaceChildren();
  state.devices.forEach(device => {
    const hs = HOUSINGS[device.case_color] || HOUSINGS.black, view = screenView(device), selected = state.sel.has(device.id);
    const el = document.createElement("button"); el.type = "button"; el.className = "device" + (selected ? " sel" : ""); el.setAttribute("aria-pressed", String(selected));
    el.setAttribute("aria-label", `${device.name}, ${panelOf(device).case_colours ? hs.name.toLowerCase() + " case" : panelOf(device).name}${device.current_item ? `, showing ${device.current_item.name}` : ""}`);
    el.innerHTML = `<div class="housing${device.case_color === "white" ? " light" : ""}" style="--h:${hs.h};--lab:${hs.lab}"><div class="panel${isPortrait(device) ? " portrait" : ""}"><div class="empty">Nothing on this screen yet</div></div>
      <div class="label"><span class="nm">${esc(device.name)}</span><span class="tags"><span class="tag">${esc(screenStatus(device))}</span></span></div></div>`;
    const panel = el.querySelector(".panel");
    if (view.src) {
      const img = document.createElement("img"); img.alt = ""; img.src = view.src; img.onload = () => panel.classList.add("has-image"); img.onerror = () => img.remove(); panel.prepend(img);
      if (lastKey[device.id] !== undefined && lastKey[device.id] !== view.key) requestAnimationFrame(() => panel.classList.add("refresh"));
    }
    if (device.applied_settings?.rotate_180) panel.querySelector("img")?.style.setProperty("transform","rotate(180deg)");
    if (Date.parse(device.status_until)>Date.now()) {
      const status=document.createElement("div"); status.className="panel-status";
      status.textContent=[device.name, device.current_item?.name || "Nothing showing", device.paused ? "Paused" : later(device.playback?.next_at) ? "Next change at " + clock(device.playback.next_at) : ""].filter(Boolean).join(" · ");
      panel.append(status);
      setTimeout(()=>status.remove(),Date.parse(device.status_until)-Date.now());
    }
    lastKey[device.id] = view.key;
    // A click or a tap selects just this screen; ⌘ or Ctrl (or Shift) adds or removes it. Touch screens have no
    // such key, so "Select several" does that there.
    el.onclick = e => {
      stopDemo(false);
      const multi = e.metaKey || e.ctrlKey || e.shiftKey || state.several;
      if (selected && state.sel.size === 1) return; // Screens always keeps one screen selected
      if (multi) { if (selected) state.sel.delete(device.id); else state.sel.add(device.id); }
      else { state.sel.clear(); state.sel.add(device.id); }
      if (!state.sel.size) state.preview = null;
      renderAll();
    };
    const wrap = document.createElement("div"); wrap.className = "device-wrap";
    wrap.draggable = true; wrap.dataset.screenId = device.id;
    wrap.ondragstart = e => e.dataTransfer.setData("application/x-eink-studio-screen",device.id);
    wrap.ondragover = e => { if(e.dataTransfer.types.includes("application/x-eink-studio-screen")) e.preventDefault(); };
    wrap.ondrop = e => { const id=e.dataTransfer.getData("application/x-eink-studio-screen"); if(state.devices.some(d=>d.id===id)){ e.preventDefault(); moveScreen(id,blockOf(device.id)).catch(err=>toast(err.message)); } };
    el.onkeydown = e => {
      if(e.altKey && ["ArrowUp","ArrowLeft","ArrowRight","ArrowDown"].includes(e.key)) {
        e.preventDefault();
        const step=["ArrowUp","ArrowLeft"].includes(e.key)?-1:1;
        moveScreen(device.id,Math.max(0,blockOf(device.id)+step)).catch(err=>toast(err.message));
      }
    };
    if (device.group) wrap.append(groupBar(device));
    wrap.append(el); list.append(wrap);
  });
  const add = document.createElement("button"); add.type = "button"; add.className = "add-screen"; add.innerHTML = icon("plus") + "Add screen"; add.title = "Add a PicPak or a simulated screen"; add.onclick = () => openScreenDialog(); list.append(add);
  $("#dev-count").textContent = String(state.devices.length); syncScreenHint();
  if (isRow()) list.scrollLeft = keep; else list.scrollTop = keep;
}
/* Above every screen of a group: its name and the place of this screen in it. It selects them all. */
function groupBar(device) {
  const { name, index, count } = device.group, bar = document.createElement("button"); bar.type = "button"; bar.className = "group-bar";
  const mine = state.devices.filter(d => sameGroup(d, device)), all = state.sel.size === count && mine.every(d => state.sel.has(d.id));
  bar.setAttribute("aria-pressed", String(all)); bar.setAttribute("aria-label", `Select the group ${name}, this is screen ${index + 1} of ${count}`);
  bar.innerHTML = `${icon("split")}<span class="nm">${esc(name)}</span><span class="of">${index + 1} of ${count}</span>`;
  bar.onclick = () => { stopDemo(false); state.sel = new Set(mine.map(d => d.id)); state.preview = null; renderAll(); };
  return bar;
}
/* How to select here: a mouse has the ⌘ and Ctrl keys, a touch screen has a button. */
function syncScreenHint() {
  const button = $("#several"), touch = touchFirst(), several = touch && state.devices.length > 1;
  if (!several && state.several) state.several = false;
  $("#group-screens").hidden = state.devices.filter(d => !d.group).length < 2;
  button.hidden = !several; button.setAttribute("aria-pressed", String(!!state.several)); button.textContent = state.several ? "Done" : "Select several";
  $("#screens-lead").textContent = touch ? (state.several ? "Tap screens to add or remove them." : "Tap a screen to select it.") : "Click a screen to select it. Hold ⌘ or Ctrl to select more.";
}
$("#group-screens").addEventListener("click", () => {
  const loose = state.devices.filter(d => state.sel.has(d.id) && !d.group);
  openGroup(null, loose.length > 1 ? loose : []);
});
$("#several").addEventListener("click", () => {
  state.several = !state.several;
  if (!state.several) { state.sel = new Set(selectedOrder().slice(0, 1)); state.preview = null; }
  renderAll();
});
const selectedOrder = () => state.devices.filter(d => state.sel.has(d.id)).map(d => d.id);

/* Magnetic scroll: you pull the cards against a spring; past the threshold the next one falls into place. */
(function magnet() {
  const list = $("#screen-list"); let idx = 0, pull = 0, anim = 0, animating = false, cool = 0, idle = 0;
  const row = () => isRow(), get = () => row() ? list.scrollLeft : list.scrollTop, set = v => { if (row()) list.scrollLeft = v; else list.scrollTop = v; };
  function stops() {
    const els = [...list.querySelectorAll(".device-wrap,.add-screen")], max = row() ? list.scrollWidth - list.clientWidth : list.scrollHeight - list.clientHeight;
    const raw = els.map(el => Math.min(max, Math.max(0, (row() ? el.offsetLeft - list.offsetLeft : el.offsetTop - list.offsetTop) - 6)));
    const out = raw.filter((v, i) => i === 0 || v - raw[i - 1] > 1); return out.length ? out : [0];
  }
  const T = () => { const f = list.querySelector(".device"); return Math.max(48, Math.min(110, (f ? (row() ? f.offsetWidth : f.offsetHeight) : 300) * 0.2)); };
  const resist = x => Math.sign(x) * T() * 0.9 * (1 - Math.exp(-Math.abs(x) / T()));
  const nearestStop = () => { const st = stops(), c = get(); let b = 0; st.forEach((v, i) => { if (Math.abs(v - c) < Math.abs(st[b] - c)) b = i; }); return b; };
  const stop = () => { cancelAnimationFrame(anim); animating = false; };
  function fallTo(i, bounce) {
    const st = stops(); idx = Math.max(0, Math.min(st.length - 1, i)); pull = 0; stop(); const from = get(), to = st[idx];
    if (reduceMotion.matches || Math.abs(to - from) < 1) { set(to); return 0; }
    const dur = Math.min(440, 240 + Math.abs(to - from) * 0.45), t0 = performance.now(), c = bounce ? 1.05 : 0, ease = k => { const q = k - 1; return 1 + (c + 1) * q * q * q + c * q * q; }; animating = true;
    const tick = t => { const k = Math.min(1, (t - t0) / dur); set(from + (to - from) * ease(k)); if (k < 1) anim = requestAnimationFrame(tick); else animating = false; }; anim = requestAnimationFrame(tick); return dur;
  }
  function push(delta, touch) {
    if (reduceMotion.matches) return;
    const now = performance.now(); if (!touch && now < cool) return; if (pull === 0 && !animating) idx = nearestStop(); stop();
    const st = stops(), atStart = idx === 0 && pull + delta < 0, atEnd = idx === st.length - 1 && pull + delta > 0; pull += (atStart || atEnd) ? delta * 0.45 : delta;
    if (!atEnd && pull > T() && idx < st.length - 1) { cool = now + fallTo(idx + 1, true) * 0.8; return; }
    if (!atStart && pull < -T() && idx > 0) { cool = now + fallTo(idx - 1, true) * 0.8; return; }
    set(st[idx] + resist(pull)); clearTimeout(idle); if (!touch) idle = setTimeout(() => { if (pull) fallTo(idx, false); }, 150);
  }
  list.addEventListener("wheel", e => {
    if(reduceMotion.matches) return;
    let d = e.deltaY; if (row()) { if (Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return; d = e.deltaX; } else if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) d = e.deltaX;
    e.preventDefault(); if (e.deltaMode === 1) d *= 16; else if (e.deltaMode === 2) d *= list.clientHeight; push(d, false);
  }, { passive: false });
  let tp = null, tLast = 0, tT = 0, tVel = 0;
  list.addEventListener("touchstart", e => { const t = e.touches[0]; tp = tLast = row() ? t.clientX : t.clientY; tVel = 0; tT = performance.now(); stop(); idx = nearestStop(); pull = 0; set(stops()[idx]); }, { passive: true });
  list.addEventListener("touchmove", e => { if (tp === null) return; const t = e.touches[0], p = row() ? t.clientX : t.clientY, now = performance.now(), d = tLast - p; tVel = 0.7 * tVel + 0.3 * (d / Math.max(1, now - tT)); tLast = p; tT = now; if (e.cancelable) e.preventDefault(); push(d, true); }, { passive: false });
  list.addEventListener("touchend", () => { if (tp === null) return; tp = null; if (tVel > 0.45 && idx < stops().length - 1 && pull >= 0) fallTo(idx + 1, true); else if (tVel < -0.45 && idx > 0 && pull <= 0) fallTo(idx - 1, true); else fallTo(idx, false); }, { passive: true });
  list.addEventListener("keydown", e => { if (e.target !== list) return; const f = ["ArrowDown", "ArrowRight", "PageDown"].includes(e.key) ? 1 : ["ArrowUp", "ArrowLeft", "PageUp"].includes(e.key) ? -1 : 0; if (!f) return; e.preventDefault(); if (pull === 0 && !animating) idx = nearestStop(); fallTo(idx + f, true); });
  addEventListener("resize", () => { stop(); pull = 0; const st = stops(); idx = Math.min(idx, st.length - 1); set(st[idx] || 0); });
})();

// Identify on a simulator: the card shows the identify image for 15 seconds.
function showIdentify(deviceId, number, colour) {
  state.identify = { ...(state.identify || {}), [deviceId]: { number, colour, until: Date.now() + 15000 } };
  renderScreens();
  document.querySelector(`[data-screen-id="${CSS.escape(deviceId)}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  setTimeout(renderScreens, 15100);
}
export {syncScreenHint, showIdentify, renderScreens, selectedOrder, screenView, startDemo, stopDemo};
