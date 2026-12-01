import { state, enc, icon, esc, $, HOUSINGS, touchFirst, plural } from "./state.js";
import { playlistById, toast, designById, api, json } from "./api.js";
import { openMenu, closeMenu, showMenu } from "./menu.js";
import { renderAll, refresh } from "./navigation.js";
import { renderGallery } from "./library.js";
import { openPlaylist } from "./playlists.js";
import { openManage, moveScreen, wireRoundButton } from "./manage-screen.js";
import { openScreenDialog } from "./add-screen.js";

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
  if (redraw) renderScreens();
}
function startDemo(device) {
  const pl = demoPlaylistFor(device);
  if (!pl) return toast("Create a playlist first: the demo plays it on this screen.");
  stopDemo(false);
  state.demo = { deviceId: device.id, playlist: pl, index: 0 };
  state.demo.timer = setInterval(() => {
    if(document.hidden) return;
    if (!state.demo) return;
    state.demo.index += 1;
    if (state.demo.index >= state.demo.playlist.design_ids.length) { stopDemo(); return; }
    renderScreens();
  }, DEMO_MS);
  renderScreens();
}
function screenView(device) {
  const a = device.assignment || null;
  if (state.demo && state.demo.deviceId === device.id) {
    const { playlist, index } = state.demo, id = playlist.design_ids[index], item = designById(id);
    return { src: `api/designs/${enc(id)}/preview?v=${enc(item?.updated_at || "")}`, key: `demo${id}`,
      tags: `<span class="tag prev">${icon("play")}Demo ${index + 1}/${playlist.design_ids.length}</span>` };
  }
  if (state.preview && state.sel.has(device.id)) {
    const item = state.preview.item, order = selectedOrder(), index = order.indexOf(device.id);
    if (state.preview.split && order.length >= 2 && order.length <= 4) return { src: `api/designs/${enc(item.id)}/preview-slice?index=${index}&count=${order.length}`, key: `p${item.id}/${index}/${order.length}`, tags: `<span class="tag prev">Preview</span><span class="tag">${index + 1}/${order.length}</span>` };
    return { src: `api/designs/${enc(item.id)}/preview`, key: `p${item.id}`, tags: '<span class="tag prev">Preview</span>' };
  }
  let tags = "";
  if (a?.rule_id) tags = `<span class="tag alert">${icon("bell")}Rule</span>`;
  else if (a?.type === "playlist") { const pl = playlistById(a.playlist_id); if (pl) tags = `<span class="tag">${icon(pl.enabled ? "play" : "pause")}${esc(pl.name)}</span>`; }
  if (a?.slice && a.slice.count > 1) tags += `<span class="tag">${a.slice.index + 1}/${a.slice.count}</span>`;
  if (!device.current_item && !device.updated_at) return { src: "", key: "", tags };
  return { src: `api/devices/${enc(device.id)}/preview?updated=${enc(device.updated_at || "")}`, key: `d${device.updated_at || ""}`, tags };
}
function renderScreens() {
  const list = $("#screen-list"), keep = isRow() ? list.scrollLeft : list.scrollTop; list.replaceChildren();
  state.devices.forEach(device => {
    const hs = HOUSINGS[device.case_color] || HOUSINGS.black, view = screenView(device), selected = state.sel.has(device.id);
    const el = document.createElement("button"); el.type = "button"; el.className = "device" + (selected ? " sel" : ""); el.setAttribute("aria-pressed", String(selected));
    el.setAttribute("aria-label", `${device.name}, ${hs.name.toLowerCase()} case${device.current_item ? `, showing ${device.current_item.name}` : ""}`);
    el.innerHTML = `<div class="housing${device.case_color === "white" ? " light" : ""}" style="--h:${hs.h};--lab:${hs.lab}"><div class="panel"><div class="empty">Nothing on this screen yet</div></div>
      <div class="label"><span class="nm">${esc(device.name)}</span><span class="sub">${hs.name}</span><span class="tags"><span class="tag">${device.pending?.length?"Waiting for screen":device.ble_address?"C6 test board":"Simulated"}</span>${view.tags}</span></div></div>`;
    const panel = el.querySelector(".panel");
    if (view.src) {
      const img = document.createElement("img"); img.alt = ""; img.src = view.src; img.onload = () => panel.classList.add("has-image"); img.onerror = () => img.remove(); panel.prepend(img);
      if (lastKey[device.id] !== undefined && lastKey[device.id] !== view.key) requestAnimationFrame(() => panel.classList.add("refresh"));
    }
    if (device.applied_settings?.rotate_180) panel.querySelector("img")?.style.setProperty("transform","rotate(180deg)");
    if (Date.parse(device.status_until)>Date.now()) {
      const status=document.createElement("div"); status.className="panel-status";
      status.textContent=device.name+" · Simulated · "+(device.paused?"Paused":"Ready");
      panel.append(status);
      setTimeout(()=>status.remove(),Date.parse(device.status_until)-Date.now());
    }
    lastKey[device.id] = view.key;
    // A click selects just this screen; ⌘ or Ctrl (or Shift) adds or removes it. Touch screens have no such key,
    // so a tap there adds or removes. Clicking the only selected screen again clears the selection.
    el.addEventListener("pointerdown", e => { el.dataset.touch = String(e.pointerType === "touch" || e.pointerType === "pen"); });
    el.onclick = e => {
      const multi = e.metaKey || e.ctrlKey || e.shiftKey || el.dataset.touch === "true";
      if (multi) { if (selected) state.sel.delete(device.id); else state.sel.add(device.id); }
      else if (selected && state.sel.size === 1) state.sel.clear();
      else { state.sel.clear(); state.sel.add(device.id); }
      if (!state.sel.size) state.preview = null;
      renderScreens(); renderSelbar(); renderGallery();
    };
    // The demo button sits beside the screen button (buttons cannot be nested), over the screen's top-right corner.
    const wrap = document.createElement("div"); wrap.className = "device-wrap";
    const demoing = state.demo?.deviceId === device.id, demoPl = demoPlaylistFor(device);
    const demo = document.createElement("button"); demo.type = "button"; demo.className = "demo-btn" + (demoing ? " on" : "");
    demo.innerHTML = demoing ? `${icon("pause")}Stop` : `${icon("play")}Demo`;
    demo.title = demoPl ? `Play “${demoPl.name}” here as a quick preview` : "Create a playlist to see a demo";
    demo.setAttribute("aria-label", demoing ? `Stop the demo on ${device.name}` : `Play a playlist demo on ${device.name}`);
    demo.onclick = e => { e.stopPropagation(); if (demoing) stopDemo(); else startDemo(device); };
    const manage = document.createElement("button"); manage.type = "button"; manage.className = "demo-btn manage-btn";
    manage.textContent = "⚙"; manage.setAttribute("aria-label", "Manage "+device.name); manage.title = "Manage screen";
    manage.onclick = () => openManage(device);
    wrap.draggable = true; wrap.dataset.screenId = device.id;
    wrap.ondragstart = e => e.dataTransfer.setData("application/x-picpak-screen",device.id);
    wrap.ondragover = e => { if(e.dataTransfer.types.includes("application/x-picpak-screen")) e.preventDefault(); };
    wrap.ondrop = e => { const id=e.dataTransfer.getData("application/x-picpak-screen"); if(state.devices.some(d=>d.id===id)){ e.preventDefault(); moveScreen(id,state.devices.indexOf(device)).catch(err=>toast(err.message)); } };
    manage.onkeydown = e => {
      if(e.key===" ") { e.preventDefault(); manage.dataset.grabbed=manage.dataset.grabbed==="yes"?"no":"yes"; toast(manage.dataset.grabbed==="yes"?"Use arrow keys to move this screen.":"Position saved."); }
      if(manage.dataset.grabbed==="yes" && ["ArrowUp","ArrowLeft","ArrowRight","ArrowDown"].includes(e.key)) {
        e.preventDefault(); const direction=["ArrowUp","ArrowLeft"].includes(e.key)?-1:1;
        moveScreen(device.id,Math.max(0,Math.min(state.devices.length-1,state.devices.indexOf(device)+direction))).then(()=>{
          const next=$(`[data-screen-id="${CSS.escape(device.id)}"] .manage-btn`); next.dataset.grabbed="yes"; next.focus();
        }).catch(err=>toast(err.message));
      }
    };
    const round = document.createElement("button");
    round.type="button"; round.className="round-press"; round.setAttribute("aria-label","Press the round button on "+device.name);
    round.title="Click, double-click or hold for one second";
    wireRoundButton(round, device);
    wrap.append(el, demo, manage, round); list.append(wrap);
  });
  const add = document.createElement("button"); add.type = "button"; add.className = "add-screen"; add.innerHTML = icon("plus") + "Add screen"; add.onclick = openScreenDialog; list.append(add);
  $("#dev-count").textContent = String(state.devices.length);
  if (isRow()) list.scrollLeft = keep; else list.scrollTop = keep;
}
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

/* ---------- selection bar ---------- */
function renderSelbar() {
  const bar = $("#selbar"), n = state.sel.size, picked = state.devices.filter(d => state.sel.has(d.id)); bar.classList.toggle("live", !!state.preview);
  if (!state.preview) {
    bar.innerHTML = `<span class="chip">${n} selected</span><span class="names">${esc(picked.map(d => d.name).join(", ") || "No screen")}</span><span class="grow"></span>` +
      (n ? `<button class="btn tint" id="sel-play" type="button" aria-haspopup="menu" aria-expanded="false">${icon("play")}Play playlist${icon("chev")}</button><button class="btn text" id="sel-clear" type="button">Clear</button>` : `<span class="muted">${touchFirst() ? "Tap a screen to show something." : "Select a screen to show something."}</span>`);
    if (picked.length === 1) { const b=document.createElement("button"); b.className="btn text"; b.textContent=picked[0].name; b.onclick=()=>openManage(picked[0]); $(".names",bar).replaceChildren(b); }
    if (n) {
      $("#sel-clear").onclick = () => { state.sel.clear(); renderAll(); };
      const btn = $("#sel-play");
      btn.onclick = () => {
        if (openMenu && openMenu.anchor === btn) return closeMenu();
        const items = state.playlists.map(pl => {
          const on = picked.filter(d => d.assignment?.type === "playlist" && d.assignment.playlist_id === pl.id).length;
          return { label: pl.name, icon: "play", meta: on === picked.length && on ? "playing" : plural(pl.design_ids.length, "item", "items"), run: () => playPlaylist(pl, selectedOrder()) };
        });
        showMenu(btn, [...items, ...(items.length ? ["-"] : []), { label: "New playlist", icon: "plus", accent: true, run: () => openPlaylist(null, { targets: selectedOrder() }) }], { title: `Play on ${plural(n, "screen", "screens")}` });
      };
    }
    return;
  }
  const split = state.preview.split && n > 1;
  bar.innerHTML = `<span class="chip accent">Preview</span><span class="names"><b>${esc(state.preview.item.name)}</b> on ${plural(n, "screen", "screens")}${split ? ", split" : ""}</span><span class="grow"></span>
    <button class="btn text" id="cancel-preview" type="button">Cancel</button><button class="btn pri" id="apply-preview" type="button">Put on ${n === 1 ? "screen" : "screens"}</button>`;
  $("#cancel-preview").onclick = () => { state.preview = null; renderAll(); };
  $("#apply-preview").onclick = applyPreview;
}
async function applyPreview() {
  const targets = selectedOrder(), p = state.preview; if (!p || !targets.length) return;
  const assignment = { type: "item", item_id: p.item.id }; if (p.split && targets.length > 1) assignment.slice = { count: targets.length };
  try {
    await api("devices/assign", json("POST", { device_ids: targets, assignment }));
    state.preview = null; await refresh("devices", "playlists");
    toast(`${p.item.name} is on ${plural(targets.length, "screen", "screens")}${assignment.slice ? ", split" : ""}.`);
  } catch (error) { toast(error.message); }
}
async function playPlaylist(pl, targets) {
  if (!pl.design_ids.length) return toast(`${pl.name} is empty.`);
  try { await api("devices/assign", json("POST", { device_ids: targets, assignment: { type: "playlist", playlist_id: pl.id } })); if (!pl.enabled) await api(`playlists/${pl.id}`, json("PUT", { ...pl, enabled: true })); state.preview = null; await refresh("devices", "playlists"); toast(`${pl.name} plays on ${plural(targets.length, "screen", "screens")}.`); }
  catch (error) { toast(error.message); }
}

export { renderScreens, renderSelbar, selectedOrder, playPlaylist, stopDemo };
