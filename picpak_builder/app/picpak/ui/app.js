/* PicPak Builder UI. All requests use relative paths so Home Assistant ingress works.
   Layout and interaction follow design/ui-redesign/demo.html. */
(() => {
  "use strict";
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const icon = id => `<svg class="i"><use href="#i-${id}"/></svg>`;
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  // Phones and tablets have no ⌘/Ctrl key: there a tap adds or removes a screen.
  const touchFirst = () => matchMedia("(pointer: coarse)").matches && !matchMedia("(any-pointer: fine)").matches;
  const enc = encodeURIComponent;

  const state = {
    info: null, devices: [], designs: [], playlists: [], rules: [], templates: [],
    sel: new Set(), preview: null, filter: "all", view: "items", showOriginal: new Set(),
    edit: null, editorTemplate: "photo", previewTimer: null,
  };

  const HOUSINGS = {
    black: { h: "#1d1e20", lab: "#f4f5f3", name: "Black" },
    white: { h: "#e9e9e5", lab: "#3a3c3a", name: "White" },
    blue: { h: "#2c5891", lab: "#f4f5f3", name: "Blue" },
    red: { h: "#b3352c", lab: "#fff", name: "Red" },
  };
  const TYPES = {
    photo: { label: "Photo", plural: "Photos", icon: "image" },
    photo_clock: { label: "Photo and clock", plural: "Photo and clock", icon: "image" },
    text: { label: "Text", plural: "Text", icon: "type", sub: "Typography" },
    agenda: { label: "Agenda", plural: "Agendas", icon: "cal", sub: "Live from HA", subLocal: "Your events" },
    weather_calendar: { label: "Weather and calendar", plural: "Weather and calendar", icon: "cal" },
    drawing: { label: "Drawing", plural: "Drawings", icon: "edit", sub: "Draw by hand" },
    weekly_menu: { label: "Weekly menu", plural: "Weekly menus", icon: "food", sub: "What we eat" },
    reminders: { label: "Reminders", plural: "Reminders", icon: "checks", sub: "Lists" },
    sensor: { label: "Sensor", plural: "Sensors", icon: "gauge", sub: "Value from HA" },
    energy: { label: "Energy", plural: "Energy", icon: "gauge" },
    notification: { label: "Notification", plural: "Notifications", icon: "bell" },
  };
  const TILE_TYPES = ["text", "drawing", "agenda", "weekly_menu", "reminders", "sensor"];
  const typeOf = item => item.template || item.type || "photo";
  const typeInfo = id => TYPES[id] || { label: id.replace(/_/g, " "), plural: id.replace(/_/g, " "), icon: "image" };
  const isPhoto = item => typeOf(item) === "photo" || item.type === "photo";

  /* ---------- helpers ---------- */
  const toast = message => { const el = $("#toast"); el.textContent = message; el.classList.add("show"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("show"), 3200); };
  async function api(path, options = {}) {
    const response = await fetch(`api/${path}`, options);
    if (!response.ok) { let detail = response.statusText; try { detail = (await response.json()).detail || detail; } catch (_) { /* not JSON */ } throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail)); }
    if (response.status === 204) return null;
    return response.headers.get("content-type")?.includes("application/json") ? response.json() : response;
  }
  const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const designById = id => state.designs.find(d => d.id === id);
  const playlistById = id => state.playlists.find(p => p.id === id);
  const intervalLabel = s => s >= 86400 ? (s === 86400 ? "daily" : `every ${Math.round(s / 86400)} days`) : s >= 3600 ? `every ${plural(Math.round(s / 3600), "hour", "hours")}` : `every ${plural(Math.max(1, Math.round(s / 60)), "minute", "minutes")}`;

  /* ---------- menu (ha-button-menu pattern) ---------- */
  let openMenu = null;
  function closeMenu() { if (!openMenu) return; const { m, anchor, onClose } = openMenu; openMenu = null; m.remove(); anchor.setAttribute("aria-expanded", "false"); if (onClose) onClose(); }
  function showMenu(anchor, list, { title, onClose } = {}) {
    closeMenu(); const m = document.createElement("div"); m.className = "menu"; m.setAttribute("role", "menu");
    if (title) { const h = document.createElement("div"); h.className = "mh"; h.textContent = title; m.append(h); }
    list.forEach(it => {
      if (it === "-") { const d = document.createElement("div"); d.className = "sep"; m.append(d); return; }
      const b = document.createElement("button"), chk = it.check !== undefined; b.type = "button"; b.className = "mi" + (it.accent ? " accent" : ""); b.setAttribute("role", chk ? "menuitemcheckbox" : "menuitem"); if (chk) b.setAttribute("aria-checked", String(it.check));
      b.innerHTML = (chk ? `<span class="cb">${icon("check")}</span>` : it.icon ? icon(it.icon) : "") + `<span class="t">${esc(it.label)}</span>` + (it.meta ? `<span class="m">${esc(it.meta)}</span>` : "");
      b.onclick = e => { e.stopPropagation(); if (chk) { const v = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", String(v)); it.run(v); } else { closeMenu(); it.run(); } };
      m.append(b);
    });
    (anchor.closest("dialog") || document.body).append(m); const r = anchor.getBoundingClientRect(), mw = m.offsetWidth, mh = m.offsetHeight; let top = r.bottom + 6; if (top + mh > innerHeight - 8) top = Math.max(8, r.top - mh - 6);
    m.style.top = top + "px"; m.style.left = Math.max(8, Math.min(r.right - mw, innerWidth - mw - 8)) + "px"; anchor.setAttribute("aria-expanded", "true"); openMenu = { m, anchor, onClose }; (m.querySelector(".mi") || m).focus();
  }
  document.addEventListener("click", e => { if (openMenu && !openMenu.m.contains(e.target) && !openMenu.anchor.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && openMenu) { const a = openMenu.anchor; closeMenu(); a.focus(); }
    if (openMenu && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); const its = [...openMenu.m.querySelectorAll(".mi")], i = its.indexOf(document.activeElement); its[(i + (e.key === "ArrowDown" ? 1 : -1) + its.length) % its.length].focus(); }
  });
  $$(".col,#page-rules").forEach(c => c.addEventListener("scroll", closeMenu, { passive: true }));
  addEventListener("resize", closeMenu);

  /* ---------- HA-style select: a filled field that opens a menu instead of the native popup ---------- */
  for (const prop of ["value", "selectedIndex"]) {
    const desc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, prop);
    Object.defineProperty(HTMLSelectElement.prototype, prop, { configurable: true, get() { return desc.get.call(this); }, set(v) { desc.set.call(this, v); this._syncSel?.(); } });
  }
  function openSelectMenu(select, btn, fld) {
    closeMenu();
    const m = document.createElement("div"); m.className = "menu select-menu"; m.setAttribute("role", "listbox");
    [...select.options].forEach(o => {
      const b = document.createElement("button"); b.type = "button"; b.className = "mi"; b.setAttribute("role", "option"); b.setAttribute("aria-selected", String(o.selected)); b.disabled = o.disabled;
      b.innerHTML = `<span class="t">${esc(o.textContent)}</span>`;
      b.onclick = e => {
        e.stopPropagation(); closeMenu();
        if (select.value !== o.value) { select.value = o.value; select.dispatchEvent(new Event("input", { bubbles: true })); select.dispatchEvent(new Event("change", { bubbles: true })); }
        btn.focus();
      };
      m.append(b);
    });
    (btn.closest("dialog") || document.body).append(m);
    const r = fld.getBoundingClientRect(); m.style.minWidth = `${r.width}px`; m.style.maxWidth = `${Math.max(r.width, 320)}px`;
    const mh = m.offsetHeight, mw = m.offsetWidth; let top = r.bottom + 2; if (top + mh > innerHeight - 8) top = Math.max(8, r.top - mh - 2);
    m.style.top = `${top}px`; m.style.left = `${Math.max(8, Math.min(r.left, innerWidth - mw - 8))}px`;
    fld.classList.add("open"); btn.setAttribute("aria-expanded", "true");
    openMenu = { m, anchor: btn, onClose: () => fld.classList.remove("open") };
    (m.querySelector('[aria-selected="true"]:not(:disabled)') || m.querySelector(".mi:not(:disabled)"))?.focus();
  }
  function enhanceSelect(select) {
    if (select._syncSel) return;
    const fld = select.closest(".fld"); if (!fld) return;
    fld.classList.add("select");
    const btn = document.createElement("button"); btn.type = "button"; btn.className = "sel-btn"; btn.setAttribute("aria-haspopup", "listbox"); btn.setAttribute("aria-expanded", "false");
    select.before(btn); select.tabIndex = -1; select.setAttribute("aria-hidden", "true");
    const sync = () => { const o = select.selectedOptions[0]; btn.textContent = o ? o.textContent : ""; btn.disabled = select.disabled; };
    select._syncSel = sync; sync();
    new MutationObserver(sync).observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
    select.addEventListener("change", sync);
    btn.addEventListener("click", e => { e.preventDefault(); if (openMenu && openMenu.anchor === btn) return closeMenu(); openSelectMenu(select, btn, fld); });
    btn.addEventListener("keydown", e => { if (["ArrowDown", "ArrowUp", " ", "Enter"].includes(e.key) && !openMenu) { e.preventDefault(); openSelectMenu(select, btn, fld); } });
  }
  const enhanceAll = () => $$("select.in").forEach(enhanceSelect);
  new MutationObserver(enhanceAll).observe(document.body, { childList: true, subtree: true });
  enhanceAll();

  /* ---------- navigation ---------- */
  function setPage(page) {
    $$("nav button").forEach(b => { const on = b.dataset.page === page; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
    $("#page-home").hidden = page !== "home"; $("#page-rules").hidden = page !== "rules"; $("#new-rule").hidden = page !== "rules" || !$("#rule-editor").hidden;
    $(".search").style.visibility = page === "home" ? "" : "hidden";
  }
  $$("nav button").forEach(b => b.addEventListener("click", () => setPage(b.dataset.page)));
  function setView(view) {
    state.view = view;
    $$(".content-head .seg button").forEach(b => { const on = b.dataset.view === view; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); });
    $("#view-items").hidden = view !== "items"; $("#view-playlists").hidden = view !== "playlists";
  }
  $$(".content-head .seg button").forEach(b => b.addEventListener("click", () => setView(b.dataset.view)));
  $("#search").addEventListener("input", () => { renderGallery(); renderPlaylists(); });

  async function loadAll() {
    try {
      [state.info, state.devices, state.designs, state.playlists, state.rules, state.templates, state.fonts] = await Promise.all([
        api("info"), api("devices"), api("designs"), api("playlists"), api("rules"), api("templates"), api("fonts").catch(() => ({ families: [], aliases: {} })),
      ]);
      $("#app-status").textContent = `${state.info.mode === "ha_app" ? "Home Assistant" : "Standalone"} · v${state.info.version}`;
      renderTiles(); renderAll();
    } catch (error) { $("#app-status").textContent = `Could not connect · ${error.message}`; }
  }
  async function refresh(...keys) {
    const values = await Promise.all(keys.map(k => api(k)));
    keys.forEach((k, i) => { state[k] = values[i]; });
    renderAll();
  }
  function renderAll() { renderScreens(); renderSelbar(); renderGallery(); renderPlaylists(); renderRules(); $("#pl-count").textContent = state.playlists.length ? `(${state.playlists.length})` : ""; }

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
      const now = performance.now(); if (!touch && now < cool) return; if (pull === 0 && !animating) idx = nearestStop(); stop();
      const st = stops(), atStart = idx === 0 && pull + delta < 0, atEnd = idx === st.length - 1 && pull + delta > 0; pull += (atStart || atEnd) ? delta * 0.45 : delta;
      if (!atEnd && pull > T() && idx < st.length - 1) { cool = now + fallTo(idx + 1, true) * 0.8; return; }
      if (!atStart && pull < -T() && idx > 0) { cool = now + fallTo(idx - 1, true) * 0.8; return; }
      set(st[idx] + resist(pull)); clearTimeout(idle); if (!touch) idle = setTimeout(() => { if (pull) fallTo(idx, false); }, 150);
    }
    list.addEventListener("wheel", e => {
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
        (n ? `<button class="btn tint" id="sel-play" type="button" aria-haspopup="menu" aria-expanded="false">${icon("play")}Play playlist${icon("chev")}</button><button class="btn text" id="sel-clear" type="button">Clear</button>` : `<span class="muted">${touchFirst() ? "Tap screens on the left to show something." : "Select a screen on the left to show something."}</span>`);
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

  /* ---------- create ---------- */
  const HA_ONLY = new Set(["sensor"]);
  const haMode = () => state.info?.mode === "ha_app";
  const availableTypes = () => TILE_TYPES.filter(t => state.templates.some(s => s.id === t) && (haMode() || !HA_ONLY.has(t)));
  function renderTiles() {
    const box = $("#create-tiles"); box.replaceChildren();
    const types = availableTypes();
    box.style.gridTemplateColumns = `repeat(${Math.min(types.length, 6)},minmax(0,1fr))`;
    types.forEach(t => {
      const info = typeInfo(t), b = document.createElement("button"); b.type = "button"; b.className = "tile";
      b.innerHTML = `<span class="ic">${icon(info.icon)}</span>${esc(info.label)}<small>${esc((!haMode() && info.subLocal) || info.sub || "")}</small>`; b.onclick = () => openItemEditor(null, t); box.append(b);
    });
  }
  const drop = $("#drop");
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => { const f = e.dataTransfer?.files?.[0]; if (f) uploadPhoto(f); });
  $("#quick-upload").addEventListener("change", e => { const f = e.target.files[0]; if (f) uploadPhoto(f); e.target.value = ""; });
  async function uploadPhoto(file) {
    if (!file.type.startsWith("image/")) return toast("Choose an image file.");
    try {
      const body = new FormData(); body.append("name", file.name.replace(/\.[^.]+$/, "").slice(0, 80) || "Photo"); body.append("file", file);
      const item = await api("designs", { method: "POST", body }); state.designs = await api("designs");
      if (state.sel.size) state.preview = { item, split: false };
      renderAll(); toast(state.sel.size ? "Photo added. Check the preview, then put it on the screens." : "Photo added to your library.");
    } catch (error) { toast(error.message); }
  }

  /* ---------- library ---------- */
  function renderFilters() {
    const box = $("#filters"), counts = {};
    state.designs.forEach(d => { const t = typeOf(d); counts[t] = (counts[t] || 0) + 1; });
    const order = Object.keys(TYPES).filter(t => counts[t]).concat(Object.keys(counts).filter(t => !TYPES[t]));
    const opts = [{ id: "all", label: "All", n: state.designs.length }, ...order.map(t => ({ id: t, label: typeInfo(t).plural, n: counts[t], ic: typeInfo(t).icon }))];
    if (!opts.some(o => o.id === state.filter)) state.filter = "all";
    box.hidden = state.designs.length === 0;
    box.innerHTML = opts.map(o => `<button type="button" class="fchip${o.id === state.filter ? " on" : ""}" data-f="${esc(o.id)}" aria-pressed="${o.id === state.filter}">${o.id === state.filter ? icon("check") : o.ic ? icon(o.ic) : ""}${esc(o.label)} <span class="n">${o.n}</span></button>`).join("");
    $$(".fchip", box).forEach(b => b.onclick = () => { state.filter = b.dataset.f; renderGallery(); });
  }
  function renderGallery() {
    renderFilters();
    const g = $("#library-items"), q = $("#search").value.trim().toLowerCase(); g.replaceChildren();
    const shown = state.designs.filter(it => (!q || it.name.toLowerCase().includes(q)) && (state.filter === "all" || typeOf(it) === state.filter));
    if (!shown.length && !q && !state.designs.length) {
      // The create tiles above are the way in; each opens filled in, so the library needs no copies of them.
      g.innerHTML = `<div class="library-empty"><p class="lead">Your library is empty. Upload a photo or pick something above: it opens filled in, ready to adjust.</p>
        <button type="button" class="btn tint" data-add-examples>${icon("plus")}${haMode() ? "Add examples from your Home Assistant" : "Add examples"}</button></div>`;
      g.querySelector("[data-add-examples]").onclick = addExamples;
      return;
    }
    if (!shown.length) { g.innerHTML = `<div class="card empty-card">Nothing found${q ? ` for “${esc(q)}”` : " for this filter"}.</div>`; return; }
    shown.forEach(it => {
      const info = typeInfo(typeOf(it)), photo = isPhoto(it), orig = photo && state.showOriginal.has(it.id);
      const inLists = state.playlists.filter(pl => pl.design_ids.includes(it.id));
      const fixed = state.devices.filter(d => d.assignment?.type === "item" && d.assignment.item_id === it.id && !d.assignment.rule_id).length;
      const usedRules = state.rules.filter(r => r.design_id === it.id).length;
      const live = it.source_refresh?.enabled;
      const c = document.createElement("article"); c.className = "card item" + (state.preview?.item.id === it.id ? " previewing" : "");
      c.innerHTML = `<div class="thumb"><img loading="lazy" alt="" class="${orig ? "orig" : ""}" src="api/designs/${enc(it.id)}/${orig ? "original" : "preview"}?v=${enc(it.updated_at || "")}">${photo ? `${orig ? '<span class="mode-flag">Original</span>' : ""}<button type="button" class="ov${orig ? " on" : ""}" title="${orig ? "Show panel version" : "Show original"}" aria-label="${orig ? "Show panel version" : "Show original"}">${icon("eye")}</button>` : ""}</div>
        <div class="i-head"><h3>${esc(it.name)}</h3>${fixed ? `<span class="chip accent">On ${fixed}</span>` : ""}</div>
        <div class="i-chips"><span class="chip">${icon(info.icon)}${esc(info.label)}</span>${live ? `<span class="chip ok">${icon("refresh")}Live · ${esc(intervalLabel((it.source_refresh.interval_minutes || 60) * 60))}</span>` : ""}${usedRules ? `<span class="chip bad">${icon("bell")}In ${plural(usedRules, "rule", "rules")}</span>` : ""}</div>
        <div></div>
        <div class="i-lists">${inLists.length ? inLists.map(pl => `<span class="chip accent">${esc(pl.name)}</span>`).join("") : '<span class="none">In no playlist</span>'}
          <button type="button" class="btn add a-lists" aria-haspopup="menu" aria-expanded="false">${icon("plus")}Playlist</button></div>
        <div class="i-foot"><button type="button" class="btn tint a-show">${icon("show")}Show</button>${photo ? `<button type="button" class="btn a-split">${icon("split")}Split</button>` : ""}
          <button type="button" class="btn icon a-edit" title="Edit" aria-label="Edit ${esc(it.name)}">${icon("edit")}</button><button type="button" class="btn icon a-del" title="Delete" aria-label="Delete ${esc(it.name)}">${icon("trash")}</button></div>`;
      const ov = c.querySelector(".ov"); if (ov) ov.onclick = () => { if (orig) state.showOriginal.delete(it.id); else state.showOriginal.add(it.id); renderGallery(); };
      const lb = c.querySelector(".a-lists");
      lb.onclick = () => {
        if (openMenu && openMenu.anchor === lb) return closeMenu();
        const changes = new Map();
        showMenu(lb, [...state.playlists.map(pl => ({ label: pl.name, check: pl.design_ids.includes(it.id), meta: String(pl.design_ids.length), run: v => changes.set(pl.id, v) })), ...(state.playlists.length ? ["-"] : []),
          { label: "New playlist with this item", icon: "plus", accent: true, run: () => openPlaylist(null, { items: [it.id], targets: selectedOrder() }) }],
          { title: "In playlists", onClose: () => { if (changes.size) savePlaylistMembership(it, changes); } });
      };
      c.querySelector(".a-show").onclick = () => { if (!state.sel.size) return toast("Tap a screen on the left first."); state.preview = { item: it, split: false }; renderAll(); };
      const sp = c.querySelector(".a-split"); if (sp) sp.onclick = () => { if (state.sel.size < 2 || state.sel.size > 4) return toast(touchFirst() ? "Tap two to four screens on the left to split a photo." : "Select two to four screens on the left (hold ⌘ or Ctrl) to split a photo."); state.preview = { item: it, split: true }; renderAll(); };
      c.querySelector(".a-edit").onclick = () => openItemEditor(it);
      c.querySelector(".a-del").onclick = () => deleteItem(it);
      g.append(c);
    });
  }
  async function savePlaylistMembership(item, changes) {
    try {
      for (const [id, on] of changes) {
        const pl = playlistById(id); if (!pl) continue;
        const ids = on ? [...new Set([...pl.design_ids, item.id])] : pl.design_ids.filter(x => x !== item.id);
        if (!ids.length) { toast(`${pl.name} needs at least one item. Delete the playlist instead.`); continue; }
        await api(`playlists/${id}`, json("PUT", { ...pl, design_ids: ids }));
      }
      await refresh("playlists");
    } catch (error) { toast(error.message); await refresh("playlists"); }
  }
  async function deleteItem(item) {
    if (!confirm(`Delete “${item.name}” from your library?`)) return;
    try { await api(`designs/${item.id}`, { method: "DELETE" }); if (state.preview?.item.id === item.id) state.preview = null; await refresh("designs", "playlists", "rules", "devices"); toast("Item deleted."); }
    catch (error) { toast(error.message); }
  }

  /* ---------- playlists ---------- */
  function renderPlaylists() {
    const box = $("#library-playlists"), q = $("#search").value.trim().toLowerCase(); box.replaceChildren();
    state.playlists.filter(pl => !q || pl.name.toLowerCase().includes(q)).forEach(pl => {
      const screens = state.devices.filter(d => (pl.target_device_ids || []).includes(d.id));
      const c = document.createElement("article"); c.className = "card pl" + (pl.enabled ? "" : " off");
      c.innerHTML = `<div class="pl-head"><h3>${esc(pl.name)}</h3><span class="chip ${pl.enabled ? "ok" : ""}">${icon(pl.enabled ? "play" : "pause")}${pl.enabled ? "Playing" : "Paused"}</span></div>
        <div class="pl-meta"><span>${plural(pl.design_ids.length, "item", "items")}</span><span>·</span><span>Changes ${esc(intervalLabel(pl.interval_seconds))}</span><span>·</span><span>${screens.length ? esc(screens.map(d => d.name).join(", ")) : "No screens"}</span>${pl.quiet_start && pl.quiet_end ? `<span>·</span><span>Quiet ${esc(pl.quiet_start)}–${esc(pl.quiet_end)}</span>` : ""}</div>
        <div class="strip"></div>
        <div class="pl-foot"><button type="button" class="btn tint a-play">${icon("play")}Play on selected</button><button type="button" class="btn a-pause">${icon(pl.enabled ? "pause" : "play")}${pl.enabled ? "Pause" : "Resume"}</button><span class="grow"></span><button type="button" class="btn text a-edit">Edit</button><button type="button" class="btn warn a-del">Delete</button></div>`;
      const strip = c.querySelector(".strip");
      pl.design_ids.forEach((id, i) => { const d = designById(id); if (!d) return; const s = document.createElement("div"); s.className = "st"; s.innerHTML = `<img alt="" loading="lazy" src="api/designs/${enc(id)}/preview?v=${enc(d.updated_at || "")}"><span class="ord">${i + 1}</span><span class="n">${esc(d.name)}</span>`; strip.append(s); });
      if (!strip.children.length) strip.outerHTML = '<p class="pl-empty">This playlist is empty.</p>';
      c.querySelector(".a-play").onclick = () => { if (!state.sel.size) return toast("Tap screens on the left first."); playPlaylist(pl, selectedOrder()); };
      c.querySelector(".a-pause").onclick = async () => { try { await api(`playlists/${pl.id}`, json("PUT", { ...pl, enabled: !pl.enabled })); await refresh("playlists"); } catch (error) { toast(error.message); } };
      c.querySelector(".a-edit").onclick = () => openPlaylist(pl);
      c.querySelector(".a-del").onclick = async () => { if (!confirm(`Delete playlist “${pl.name}”?`)) return; try { await api(`playlists/${pl.id}`, { method: "DELETE" }); await refresh("playlists", "devices"); } catch (error) { toast(error.message); } };
      box.append(c);
    });
    const add = document.createElement("button"); add.type = "button"; add.className = "new-pl"; add.innerHTML = icon("plus") + "New playlist"; add.onclick = () => openPlaylist(null, { targets: selectedOrder() }); box.append(add);
  }
  function screenToggles(container, checkedIds, name, type = "checkbox") {
    container.replaceChildren();
    state.devices.forEach(d => {
      const hs = HOUSINGS[d.case_color] || HOUSINGS.black, label = document.createElement("label"); label.className = "tg"; label.style.setProperty("--h", hs.h);
      label.innerHTML = `<input type="${type}" name="${name}" value="${esc(d.id)}"${checkedIds.includes(d.id) ? " checked" : ""}><i></i>${esc(d.name)}`; container.append(label);
    });
  }
  function openPlaylist(pl = null, preset = {}) {
    $("#playlist-id").value = pl?.id || ""; $("#playlist-name").value = pl?.name || `Playlist ${state.playlists.length + 1}`; $("#playlist-interval").value = String(pl?.interval_seconds || 3600);
    if (![...$("#playlist-interval").options].some(o => o.selected)) $("#playlist-interval").value = "3600";
    $("#playlist-quiet-start").value = pl?.quiet_start || ""; $("#playlist-quiet-end").value = pl?.quiet_end || ""; $("#playlist-title").textContent = pl ? "Edit playlist" : "New playlist";
    const chosen = pl?.design_ids || preset.items || [];
    const ordered = [...chosen.map(designById).filter(Boolean), ...state.designs.filter(d => !chosen.includes(d.id))];
    const box = $("#playlist-items"); box.replaceChildren();
    if (!ordered.length) box.innerHTML = '<p class="hint">Your library is empty. Add items first.</p>';
    ordered.forEach(item => {
      const row = document.createElement("label"); row.className = "choice";
      row.innerHTML = `<input type="checkbox" value="${esc(item.id)}"${chosen.includes(item.id) ? " checked" : ""}><img alt="" loading="lazy" src="api/designs/${enc(item.id)}/preview"><span class="t">${esc(item.name)}</span><span class="mv"><button type="button" class="btn icon" aria-label="Move ${esc(item.name)} up">↑</button><button type="button" class="btn icon" aria-label="Move ${esc(item.name)} down">↓</button></span>`;
      const [up, down] = $$(".mv button", row);
      up.onclick = e => { e.preventDefault(); const prev = row.previousElementSibling; if (prev) box.insertBefore(row, prev); };
      down.onclick = e => { e.preventDefault(); const next = row.nextElementSibling; if (next) box.insertBefore(next, row); };
      box.append(row);
    });
    screenToggles($("#playlist-targets"), pl?.target_device_ids || preset.targets || [], "pl-target");
    $("#playlist-status").textContent = ""; $("#playlist-dialog").showModal();
  }
  $$(".close-playlist").forEach(el => el.addEventListener("click", () => $("#playlist-dialog").close()));
  $("#playlist-form").addEventListener("submit", async e => {
    e.preventDefault(); const id = $("#playlist-id").value, existing = id ? playlistById(id) : null;
    const body = { name: $("#playlist-name").value.trim(), interval_seconds: Number($("#playlist-interval").value), design_ids: $$("#playlist-items input:checked").map(i => i.value), target_device_ids: $$("#playlist-targets input:checked").map(i => i.value), quiet_start: $("#playlist-quiet-start").value || null, quiet_end: $("#playlist-quiet-end").value || null, enabled: existing ? existing.enabled : true };
    try { await api(`playlists${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("playlists", "devices"); $("#playlist-dialog").close(); setView("playlists"); toast("Playlist saved."); }
    catch (error) { $("#playlist-status").textContent = error.message; }
  });

  /* ---------- item editor ----------
     UX principle: never start with an empty canvas. A new item opens with real data where we
     have it (the most useful sensor, your first calendar, your shopping list) and with a sample
     otherwise, so the panel preview always shows something you can react to. */
  const CHOICES = { weight: ["regular", "bold"], scale: ["S", "M", "L"], header_case: ["upper", "as typed"], size: ["S", "M", "L", "XL"], alignment: ["left", "center", "right"], show: ["today", "3 days", "week"], source: ["manual", "Home Assistant todo", "Home Assistant calendar"], highlight_today: ["true", "false"], alert: ["auto", "false", "true"], show_max: ["3", "4", "5", "6", "7", "8"] };
  const CHOICE_LABELS = { regular: "Regular", bold: "Bold", S: "Small", M: "Medium", L: "Large", XL: "Extra large", upper: "UPPERCASE", "as typed": "As typed", auto: "Automatic", false: "No", true: "Yes", "Home Assistant todo": "Home Assistant to-do list", "Home Assistant calendar": "Home Assistant calendar", manual: "Type it myself" };
  const ENTITY_FIELDS = { entity_id: "sensor", calendar_entity_id: "calendar", todo_entity_id: "todo" };
  const ENTITY_LABELS = { sensor: "Sensor", calendar: "Calendar", todo: "To-do list" };
  const LIVE_FIELDS = { sensor: ["value", "unit"], agenda: ["events"], reminders: ["items"] };
  const prettyChoice = v => CHOICE_LABELS[v] || (v.charAt(0).toUpperCase() + v.slice(1)).replace(/-/g, " / ");
  const editor = { extra: {}, nameTouched: false, entityNames: {}, previewSeq: 0 };

  async function loadEntities(domain) {
    state.ha = state.ha || {};
    if (!state.ha[domain]) {
      state.ha[domain] = domain === "sensor"
        ? api("home-assistant/sensors")
        : api(`home-assistant/entities?domain=${domain}`).then(list => list.map(e => ({ entity_id: e.entity_id, name: e.name, value: domain === "todo" && /^\d+$/.test(e.state) ? plural(Number(e.state), "open item", "open items") : "", unit: "", area: "", score: 0 })));
      state.ha[domain].catch(() => { delete state.ha[domain]; });
    }
    return state.ha[domain];
  }
  function bestEntity(domain, list) {
    if (!list.length) return null;
    if (domain === "sensor") {
      const live = list.filter(e => e.value !== "—");
      return live.find(e => e.device_class === "temperature" && /outdoor|outside|buiten|tuin|garden|weather|weer/i.test(`${e.name} ${e.area} ${e.entity_id}`))
        || live.find(e => e.device_class === "temperature") || live[0] || list[0];
    }
    if (domain === "todo") return list.find(e => /shopping|boodschap/i.test(`${e.name} ${e.entity_id}`)) || list[0];
    return list[0];
  }
  const entityLine = e => [e.area, e.value !== "" && e.value != null ? `${e.value}${e.unit ? ` ${e.unit}` : ""}` : ""].filter(Boolean).join(" · ");

  function entityFieldVisible(key) {
    if (!haMode()) return false;
    if (state.editorTemplate !== "weekly_menu") return true;
    const source = $('#item-fields [name="source"]')?.value;
    return key === "todo_entity_id" ? source === "Home Assistant todo" : key === "calendar_entity_id" ? source === "Home Assistant calendar" : true;
  }
  function activeEntity() {
    for (const [key, domain] of Object.entries(ENTITY_FIELDS)) {
      const input = $(`#item-fields [name="${key}"]`);
      if (input && input.value && entityFieldVisible(key)) return { key, domain, id: input.value };
    }
    return null;
  }
  function syncEditorFields() {
    $$("#item-fields [data-entity-key]").forEach(fld => { fld.hidden = !entityFieldVisible(fld.dataset.entityKey); });
    const entity = activeEntity(), liveKeys = entity ? LIVE_FIELDS[state.editorTemplate] || [] : [];
    $$("#item-fields [name]").forEach(input => {
      if (input.type === "hidden") return;
      const live = liveKeys.includes(input.name); input.readOnly = live; input.closest(".fld")?.classList.toggle("live", live);
    });
    if (state.editorTemplate === "weekly_menu") { const manual = $('#item-fields [name="source"]')?.value === "manual" || !entity; const days = $('#item-fields [name="days"]'); if (days) { days.readOnly = !manual; days.closest(".fld").classList.toggle("live", !manual); } }
    const spec = state.templates.find(t => t.id === state.editorTemplate);
    const canLive = !!spec?.live && haMode();
    $("#live-options").hidden = !canLive;
    $("#live-refresh").disabled = !entity; if (!entity) $("#live-refresh").checked = false;
    $("#live-hint").textContent = entity ? `Updates from ${editor.entityNames[entity.id] || entity.id}. If Home Assistant is unreachable, the last image stays on the screen.` : `Choose a ${ENTITY_LABELS[ENTITY_FIELDS[Object.keys(ENTITY_FIELDS).find(k => $(`#item-fields [name="${k}"]`) && entityFieldVisible(k))] || "sensor"]?.toLowerCase() || "source"} above to keep this item up to date.`;
  }

  function entityField(field, value) {
    const domain = ENTITY_FIELDS[field.key];
    const fld = document.createElement("div"); fld.className = "fld select entity wide"; fld.dataset.entityKey = field.key; fld.tabIndex = -1;
    fld.innerHTML = `<span class="lbl">${esc(ENTITY_LABELS[domain])}</span><button type="button" class="sel-btn" aria-haspopup="listbox" aria-expanded="false"></button><input type="hidden" name="${esc(field.key)}">`;
    const btn = fld.querySelector("button"), input = fld.querySelector("input");
    input.value = value || "";
    btn.textContent = value ? (editor.entityNames[value] || value) : `Choose a ${ENTITY_LABELS[domain].toLowerCase()}`;
    fld.addEventListener("click", e => { if (e.target.closest(".menu")) return; e.preventDefault(); e.stopPropagation(); if (openMenu && openMenu.anchor === btn) return closeMenu(); openEntityMenu(domain, fld, btn, input); });
    btn.addEventListener("keydown", e => { if (["ArrowDown", "Enter", " "].includes(e.key) && !openMenu) { e.preventDefault(); openEntityMenu(domain, fld, btn, input); } });
    return fld;
  }
  async function openEntityMenu(domain, fld, btn, input) {
    closeMenu();
    const m = document.createElement("div"); m.className = "menu select-menu entity-menu"; m.setAttribute("role", "dialog"); m.setAttribute("aria-label", `Choose a ${ENTITY_LABELS[domain].toLowerCase()}`);
    m.innerHTML = `<div class="menu-search"><svg class="i"><use href="#i-search"/></svg><input type="search" placeholder="Search ${domain === "sensor" ? "sensors" : domain === "todo" ? "to-do lists" : "calendars"}" aria-label="Search"></div><div class="menu-list" role="listbox"><p class="menu-note">Loading from Home Assistant…</p></div>`;
    (btn.closest("dialog") || document.body).append(m);
    const r = fld.getBoundingClientRect(), width = Math.max(r.width, 340);
    m.style.width = `${width}px`; m.style.maxWidth = "calc(100vw - 16px)"; m.style.left = `${Math.max(8, Math.min(r.left, innerWidth - width - 8))}px`;
    const place = () => { const mh = m.offsetHeight; let top = r.bottom + 2; if (top + mh > innerHeight - 8) top = Math.max(8, r.top - mh - 2); m.style.top = `${top}px`; };
    place(); fld.classList.add("open"); btn.setAttribute("aria-expanded", "true");
    openMenu = { m, anchor: btn, onClose: () => fld.classList.remove("open") };
    const search = m.querySelector("input"), listEl = m.querySelector(".menu-list"); search.focus();
    let list;
    try { list = await loadEntities(domain); } catch (error) { listEl.innerHTML = `<p class="menu-note">${esc(error.message)}</p>`; return; }
    if (!openMenu || openMenu.m !== m) return;
    const draw = () => {
      const q = search.value.trim().toLowerCase();
      const hits = list.filter(e => !q || `${e.name} ${e.entity_id} ${e.area} ${e.device_class || ""}`.toLowerCase().includes(q));
      listEl.replaceChildren();
      if (!hits.length) { listEl.innerHTML = `<p class="menu-note">${list.length ? "Nothing matches." : `No ${ENTITY_LABELS[domain].toLowerCase()}s in Home Assistant.`}</p>`; place(); return; }
      const groups = !q && domain === "sensor" && hits.length > 12 ? [["Suggested", hits.slice(0, 8)], ["All sensors", hits.slice(8, 250)]] : [[null, hits.slice(0, 250)]];
      groups.forEach(([title, items]) => {
        if (title) { const h = document.createElement("div"); h.className = "mh"; h.textContent = title; listEl.append(h); }
        items.forEach(e => {
          const b = document.createElement("button"); b.type = "button"; b.className = "mi two-line"; b.setAttribute("role", "option"); b.setAttribute("aria-selected", String(e.entity_id === input.value));
          const line = entityLine(e);
          b.innerHTML = `<span class="t">${esc(e.name)}</span><span class="s">${esc(line ? `${line} · ` : "")}${esc(e.entity_id)}</span>`;
          b.onclick = ev => { ev.stopPropagation(); closeMenu(); btn.focus(); pickEntity(domain, e, input, btn, true); };
          listEl.append(b);
        });
      });
      if (hits.length > 250) { const more = document.createElement("p"); more.className = "menu-note"; more.textContent = `${hits.length - 250} more, type to narrow down.`; listEl.append(more); }
      place();
    };
    search.addEventListener("input", draw);
    search.addEventListener("keydown", e => { if (e.key === "ArrowDown") { e.preventDefault(); listEl.querySelector(".mi")?.focus(); } if (e.key === "Enter") { e.preventDefault(); listEl.querySelector(".mi")?.click(); } });
    draw();
  }
  async function pickEntity(domain, entity, input, btn, userPicked) {
    input.value = entity.entity_id; editor.entityNames[entity.entity_id] = entity.name; btn.textContent = entity.name;
    syncEditorFields();
    await fillFromHA(userPicked);
  }
  async function fillFromHA(picked) {
    const entity = activeEntity(); if (!entity) return previewTemplate();
    const seq = ++editor.previewSeq;
    $("#item-status").textContent = "Getting data from Home Assistant…";
    try {
      const values = await api("home-assistant/fill", json("POST", { template_id: state.editorTemplate, values: collectFields(), refresh: { [`${entity.domain}_entity`]: entity.id }, picked }));
      if (seq !== editor.previewSeq) return;
      Object.entries(values).forEach(([k, v]) => { const input = $(`#item-fields [name="${k}"]`); if (input && !ENTITY_FIELDS[k]) input.value = v; else if (!input) editor.extra[k] = v; });
      if (!editor.nameTouched) $("#item-name").value = autoName(values);
      $("#live-refresh").checked = true;
      if (state.editorTemplate === "sensor" && !state.edit) $("#live-interval").value = "15";
      $("#item-status").textContent = "";
    } catch (error) { $("#item-status").textContent = `Home Assistant: ${error.message}`; }
    previewTemplate();
  }
  function autoName(values = collectFields()) {
    const t = state.editorTemplate;
    const pick = t === "drawing" ? `Drawing · ${new Date().toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : t === "sensor" ? [values.friendly_name, values.subline].filter(Boolean).join(" · ") : t === "agenda" ? values.calendar : t === "reminders" ? values.list : t === "text" ? (values.text || "").split("\n")[0].slice(0, 40) : t === "weekly_menu" ? "Weekly menu" : "";
    return (pick || typeInfo(t).label).slice(0, 80);
  }

  // Colours: the four panel colours as swatches, any combination allowed (yellow on yellow too).
  const PANEL_COLOURS = [["black", "Black", "#121412"], ["white", "White", "#e9e9e3"], ["yellow", "Yellow", "#caae3e"], ["red", "Red", "#a43f37"]];
  const isColourField = key => key === "colour_scheme" || key.endsWith("_colour");
  const AUTO_COLOURS = new Set(["header_text_colour", "text_colour", "value_colour", "day_colour", "checkbox_colour", "highlight_text_colour", "highlight_day_colour", "alert_text_colour"]);
  function swatchRow(label, current, onPick, auto = false, none = false) {
    const row = document.createElement("div"); row.className = "swatch-row"; row.setAttribute("role", "radiogroup"); row.setAttribute("aria-label", label);
    row.innerHTML = `<span class="lbl">${esc(label)}</span>`;
    const name = document.createElement("span"); name.className = "swatch-name";
    const opts = [...(none ? [["none", "None", null]] : []), ...(auto ? [["auto", "Automatic", null]] : []), ...PANEL_COLOURS];
    opts.forEach(([id, title, hex]) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "swatch" + (id === "auto" ? " auto" : id === "none" ? " none" : ""); b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(id === current)); b.setAttribute("aria-label", title); b.title = title; if (hex) b.style.setProperty("--c", hex);
      b.onclick = () => { $$(".swatch", row).forEach(x => x.setAttribute("aria-checked", String(x === b))); name.textContent = title; onPick(id); };
      if (id === current) name.textContent = title;
      row.append(b);
    });
    row.append(name);
    return row;
  }
  function colourField(field, value) {
    const wrap = document.createElement("div"); wrap.className = "group colour-field wide";
    const input = document.createElement("input"); input.type = "hidden"; input.name = field.key;
    const changed = () => input.dispatchEvent(new Event("input", { bubbles: true }));
    if (field.key === "colour_scheme") {
      const [fg = "black", bg = "white"] = String(value || field.default || "black-white").split("-");
      const current = { fg, bg }; input.value = `${fg}-${bg}`;
      wrap.append(swatchRow("Text", fg, id => { current.fg = id; input.value = `${current.fg}-${current.bg}`; changed(); }),
        swatchRow("Background", bg, id => { current.bg = id; input.value = `${current.fg}-${current.bg}`; changed(); }));
    } else {
      input.value = value || field.default || (AUTO_COLOURS.has(field.key) ? "auto" : "black");
      wrap.append(swatchRow(field.label, input.value, id => { input.value = id; changed(); }, AUTO_COLOURS.has(field.key), field.key === "divider_colour"));
    }
    wrap.append(input);
    return wrap;
  }

  function fieldsFor(templateId, values = {}) {
    const spec = state.templates.find(t => t.id === templateId), wrap = $("#item-fields"); wrap.replaceChildren(); if (!spec) return;
    // Source pickers first: they decide what the rest of the form shows. Style comes last, in its own section.
    const ordered = [...spec.fields].sort((a, b) => (ENTITY_FIELDS[b.key] ? 1 : 0) - (ENTITY_FIELDS[a.key] ? 1 : 0));
    const styleFields = ordered.filter(f => f.style), contentFields = ordered.filter(f => !f.style);
    const build = (field, into) => {
      if (ENTITY_FIELDS[field.key]) { if (haMode()) into.append(entityField(field, values[field.key] ?? "")); return; }
      if (templateId === "weekly_menu" && field.key === "source" && !haMode()) return;
      if (isColourField(field.key)) { into.append(colourField(field, values[field.key])); return; }
      const label = document.createElement("label"); label.className = "fld"; const title = document.createElement("span"); title.className = "lbl"; title.textContent = field.key === "friendly_name" ? "Title" : field.label; label.append(title);
      let input;
      if (field.multiline) { input = document.createElement("textarea"); input.rows = 3; label.classList.add("wide"); }
      else if (field.key === "typeface") { input = typefaceSelect(); }
      else if (CHOICES[field.key]) { input = document.createElement("select"); CHOICES[field.key].forEach(v => { const o = document.createElement("option"); o.value = v; o.textContent = prettyChoice(v); input.append(o); }); }
      else { input = document.createElement("input"); input.type = "text"; }
      input.className = "in"; input.name = field.key;
      let value = values[field.key] ?? field.default ?? "";
      if (field.key === "typeface") value = state.fonts?.aliases?.[value] || value;
      input.value = value;
      if (input.tagName === "SELECT" && !input.value && input.options.length) input.selectedIndex = 0;
      label.append(input); into.append(label);
    };
    contentFields.forEach(field => build(field, wrap));
    if (styleFields.length) {
      const section = document.createElement("section"); section.className = "style-section wide";
      section.innerHTML = '<h3>Style</h3><div class="style-grid"></div>';
      const grid = section.querySelector(".style-grid");
      styleFields.filter(f => isColourField(f.key)).forEach(field => build(field, grid));
      const typeRow = document.createElement("div"); typeRow.className = "style-type";
      styleFields.filter(f => !isColourField(f.key)).forEach(field => build(field, typeRow));
      if (typeRow.children.length) grid.append(typeRow);
      wrap.append(section);
    }
  }
  function typefaceSelect() {
    const select = document.createElement("select");
    const families = state.fonts?.families?.length ? state.fonts.families.map(f => f.name) : ["sans", "serif", "mono"];
    families.forEach(name => { const o = document.createElement("option"); o.value = name; o.textContent = prettyChoice(name); select.append(o); });
    return select;
  }
  const collectFields = () => ({ ...editor.extra, ...Object.fromEntries($$("#item-fields [name]").filter(i => !i.closest("[hidden]")).map(i => [i.name, i.value])) });

  async function openItemEditor(item = null, type = "photo") {
    state.edit = item; state.editorTemplate = item ? (item.template || (item.type === "photo" ? "photo" : item.type)) : type;
    const spec = state.templates.find(t => t.id === state.editorTemplate) || state.templates.find(t => t.type === state.editorTemplate);
    if (!spec) return toast("This item type is not available.");
    if (!item && HA_ONLY.has(spec.id) && !haMode()) return toast("Sensors need PicPak Builder running as a Home Assistant app.");
    state.editorTemplate = spec.id;
    editor.extra = {}; editor.nameTouched = !!item; editor.previewSeq++;
    $("#item-id").value = item?.id || ""; $("#editor-kind").textContent = item ? "EDIT ITEM" : "NEW ITEM";
    $("#editor-title").textContent = item ? item.name : `New ${spec.name.toLowerCase()}`;
    const config = item?.config || item?.template_values || {};
    if (config.alert_active) editor.extra.alert_active = config.alert_active;
    const sr = item?.source_refresh || {};
    const entityValues = { entity_id: sr.sensor_entity || config.entity_id, calendar_entity_id: sr.calendar_entity || config.calendar_entity_id, todo_entity_id: sr.todo_entity || config.todo_entity_id };
    fieldsFor(spec.id, { ...config, ...Object.fromEntries(Object.entries(entityValues).filter(([, v]) => v)) });
    if (config.friendly_name && entityValues.entity_id) editor.entityNames[entityValues.entity_id] = editor.entityNames[entityValues.entity_id] || config.friendly_name;
    $$("#item-fields [data-entity-key]").forEach(fld => { const id = fld.querySelector("input").value; if (id) fld.querySelector("button").textContent = editor.entityNames[id] || id; });
    $("#item-name").value = item?.name || autoName();
    const photo = spec.id === "photo";
    $("#photo-field").hidden = !spec.needs_image || !!item || spec.id === "drawing"; $("#item-photo").value = "";
    $("#photo-adjust").hidden = !item || !photo; $("#original-toggle").hidden = !item || !photo; $("#show-original").checked = false;
    $("#live-refresh").checked = !!sr.enabled; $("#live-interval").value = String(sr.interval_minutes || 60);
    syncEditorFields();
    setupDrawing(spec.id === "drawing" ? (item || "new") : null);
    $("#photo-brightness").value = item?.adjust?.brightness || 0; $("#photo-contrast").value = item?.adjust?.contrast || 0;
    const img = $("#item-preview"); if (item) img.src = `api/designs/${enc(item.id)}/preview?t=${Date.now()}`; else img.removeAttribute("src");
    $("#item-status").textContent = ""; $("#editor").showModal();
    if (item) return;
    if (photo) { $("#item-photo").click(); return; }
    if (spec.id === "drawing") return;
    previewTemplate();
    // Never an empty canvas: pick the most useful Home Assistant source and fill the item from it.
    const keys = Object.keys(ENTITY_FIELDS).filter(k => $(`#item-fields [data-entity-key="${k}"]`) && entityFieldVisible(k));
    if (!keys.length) return;
    const key = keys[0], domain = ENTITY_FIELDS[key], seq = editor.previewSeq;
    try {
      const best = bestEntity(domain, await loadEntities(domain));
      if (!best || seq !== editor.previewSeq || !$("#editor").open) return;
      const fld = $(`#item-fields [data-entity-key="${key}"]`);
      await pickEntity(domain, best, fld.querySelector("input"), fld.querySelector("button"), true);
    } catch (error) { $("#item-status").textContent = `Home Assistant: ${error.message}`; }
  }
  async function previewTemplate() {
    if (state.editorTemplate === "drawing" || (state.edit && state.editorTemplate === "photo")) return;
    const seq = ++editor.previewSeq, body = new FormData(); let path;
    if (state.editorTemplate === "photo") { const f = $("#item-photo").files[0]; if (!f) return; body.append("file", f); path = "api/render/preview"; }
    else { body.append("values", JSON.stringify(collectFields())); const f = $("#item-photo").files[0]; if (f) body.append("file", f); path = `api/templates/${state.editorTemplate}/preview`; }
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const r = await fetch(path, { method: "POST", body });
        if (!r.ok) { let detail = r.statusText; try { detail = (await r.json()).detail || detail; } catch (_) { /* not JSON */ } throw Object.assign(new Error(detail), { final: true }); }
        const blob = await r.blob(); if (seq !== editor.previewSeq) return;
        $("#item-preview").src = URL.createObjectURL(blob); if ($("#item-status").textContent.startsWith("Preview")) $("#item-status").textContent = "";
        return;
      } catch (error) {
        if (seq !== editor.previewSeq) return;
        if (error.final || attempt === 1) { $("#item-status").textContent = error.final ? error.message : "Preview could not load. Check the connection to the app."; return; }
        await new Promise(res => setTimeout(res, 600));
      }
    }
  }
  const closeEditor = () => { editor.previewSeq++; setDrawFull(false); $("#editor").close(); };
  $("#close-editor").addEventListener("click", closeEditor); $("#cancel-editor").addEventListener("click", closeEditor);
  $("#item-name").addEventListener("input", () => { editor.nameTouched = true; });
  $("#item-photo").addEventListener("change", () => { const f = $("#item-photo").files[0]; if (f && !editor.nameTouched) $("#item-name").value = f.name.replace(/\.[^.]+$/, "").slice(0, 80); previewTemplate(); });
  $("#item-fields").addEventListener("input", e => {
    if (!editor.nameTouched && ["text", "friendly_name", "calendar", "list"].includes(e.target.name)) $("#item-name").value = autoName();
    clearTimeout(state.previewTimer); state.previewTimer = setTimeout(previewTemplate, 300);
  });
  $("#item-fields").addEventListener("change", e => {
    if (e.target.name !== "source") return;
    syncEditorFields();
    const entity = activeEntity();
    if (entity) { fillFromHA(false); return; }
    const key = e.target.value === "Home Assistant todo" ? "todo_entity_id" : e.target.value === "Home Assistant calendar" ? "calendar_entity_id" : null;
    if (key) $(`#item-fields [data-entity-key="${key}"]`)?.click(); else previewTemplate();
  });
  $("#show-original").addEventListener("change", () => { if (state.edit) $("#item-preview").src = `api/designs/${enc(state.edit.id)}/${$("#show-original").checked ? "original" : "preview"}?t=${Date.now()}`; });
  let adjustTimer = null;
  ["#photo-brightness", "#photo-contrast"].forEach(s => $(s).addEventListener("input", () => {
    if (!state.edit) return; clearTimeout(adjustTimer);
    adjustTimer = setTimeout(() => api(`designs/${state.edit.id}`, json("PUT", { adjust: { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) } }))
      .then(() => { $("#show-original").checked = false; $("#item-preview").src = `api/designs/${enc(state.edit.id)}/preview?t=${Date.now()}`; }).catch(error => toast(error.message)), 200);
  }));
  function liveRefreshConfig() {
    const entity = activeEntity();
    if (!$("#live-refresh").checked || !entity) return { enabled: false };
    return { enabled: true, interval_minutes: Number($("#live-interval").value), [`${entity.domain}_entity`]: entity.id };
  }
  $("#item-form").addEventListener("submit", async e => {
    e.preventDefault(); const name = $("#item-name").value.trim() || autoName(); $("#item-status").textContent = "Saving…";
    try {
      let saved;
      if (state.editorTemplate === "drawing") {
        const out = await exportDrawing();
        if (state.edit) saved = await api(`designs/${state.edit.id}`, json("PUT", { name, config: { objects: out.objects }, image: out.imageUrl, layer: out.layerUrl }));
        else {
          const body = new FormData(); body.append("name", name); body.append("template_id", "drawing"); body.append("values", JSON.stringify({ objects: out.objects }));
          body.append("source_refresh", "{}"); body.append("file", out.image, "drawing.png"); body.append("layer", out.layer, "layer.png");
          saved = await api("designs/template", { method: "POST", body });
        }
      } else if (state.edit) {
        const body = { name, config: collectFields(), source_refresh: liveRefreshConfig() };
        if (isPhoto(state.edit)) body.adjust = { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) };
        saved = await api(`designs/${state.edit.id}`, json("PUT", body));
      } else if (state.editorTemplate === "photo") {
        const f = $("#item-photo").files[0]; if (!f) throw new Error("Choose a photo first");
        const body = new FormData(); body.append("name", name); body.append("file", f); saved = await api("designs", { method: "POST", body });
      } else {
        const body = new FormData(); body.append("name", name); body.append("template_id", state.editorTemplate); body.append("values", JSON.stringify(collectFields())); body.append("source_refresh", JSON.stringify(liveRefreshConfig()));
        const f = $("#item-photo").files[0]; if (f) body.append("file", f);
        saved = await api("designs/template", { method: "POST", body });
      }
      closeEditor(); await refresh("designs", "devices");
      if (!state.edit && state.sel.size && saved?.id) { state.preview = { item: designById(saved.id) || saved, split: false }; renderAll(); }
      toast(state.edit ? "Item saved." : "Item added to your library.");
    } catch (error) { $("#item-status").textContent = error.message; }
  });

  /* ---------- drawing ----------
     A 400×300 canvas in the panel's own colours, for a finger, a mouse or a pen (HA companion app). */
  /* Drawing. Pen strokes go on a raster layer at 3× the panel's 400×300 (sharp on big screens); lines, arrows,
     rectangles, ellipses and text are objects on top that stay movable, also after saving. All drawing uses
     panel coordinates. Saving sends the finished picture (the app scales it to the panel), the pen layer and
     the objects. */
  const DRAW_SCALE = 3, DW = 400, DH = 300;
  const draw = { colour: "#121412", size: 6, tool: "pen", filled: false, font: "sans", background: "#e9e9e3", objects: [],
    selected: null, history: [], active: false, start: null, last: null, preview: null, drag: null, moved: false,
    textAt: null, editing: null, shift: false, locked: false };
  const SHAPES = new Set(["line", "arrow", "rect", "ellipse"]);
  const FONT_STACKS = { sans: "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif", serif: "Georgia, 'Times New Roman', serif",
    mono: "ui-monospace, Menlo, Consolas, monospace" };
  const TEXT_SIZES = { 3: 22, 6: 34, 14: 54 };
  const textSize = () => TEXT_SIZES[draw.size] || 34;
  const canvasEl = $("#draw-canvas");
  const layer = document.createElement("canvas"); layer.width = DW * DRAW_SCALE; layer.height = DH * DRAW_SCALE;
  const layerCtx = layer.getContext("2d");
  const prep = ctx => { ctx.setTransform(DRAW_SCALE, 0, 0, DRAW_SCALE, 0, 0); ctx.lineCap = "round"; ctx.lineJoin = "round"; return ctx; };
  prep(layerCtx);
  const viewCtx = () => canvasEl.getContext("2d");
  const clone = list => JSON.parse(JSON.stringify(list));

  const center = o => {
    if (o.type === "text") return [o.x0 + (o.w || 40) / 2, o.y0 + (o.h || o.size) / 2];
    return [(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2];
  };
  const turn = ([x, y], [cx, cy], angle) => {
    const c = Math.cos(angle), s = Math.sin(angle);
    return [cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c];
  };
  const isLine = o => o.type === "line" || o.type === "arrow";
  // A point in the object's own (unrotated) frame.
  const local = (o, p) => (o.rot && !isLine(o) ? turn(p, center(o), -o.rot) : p);
  const textFont = o => `600 ${o.size}px ${FONT_STACKS[o.font] || FONT_STACKS.sans}`;
  // Width and height of a text object, stored on it for selection, handles and hit testing.
  function measure(o) {
    const ctx = layerCtx; ctx.save(); ctx.font = textFont(o);
    const lines = String(o.text).split("\n");
    o.w = Math.max(...lines.map(line => ctx.measureText(line).width)); o.h = o.size * (1.2 * (lines.length - 1) + 1.1);
    ctx.restore();
  }
  function paintObject(ctx, o) {
    if (o.type === "text") measure(o);
    if (o.rot && !isLine(o)) {
      const [cx, cy] = center(o); ctx.save(); ctx.translate(cx, cy); ctx.rotate(o.rot); ctx.translate(-cx, -cy);
      paintObject(ctx, { ...o, rot: 0 }); ctx.restore(); return;
    }
    ctx.strokeStyle = o.colour; ctx.fillStyle = o.colour; ctx.lineWidth = o.size;
    const { x0, y0, x1, y1 } = o;
    if (o.type === "text") {
      ctx.font = textFont(o); ctx.textBaseline = "top";
      String(o.text).split("\n").forEach((line, i) => ctx.fillText(line, x0, y0 + i * o.size * 1.2));
      return;
    }
    ctx.beginPath();
    if (o.type === "line" || o.type === "arrow") {
      ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
      if (o.type === "arrow" && Math.hypot(x1 - x0, y1 - y0) > 2) {
        const angle = Math.atan2(y1 - y0, x1 - x0), head = Math.max(10, o.size * 3);
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x1 - head * Math.cos(angle - 0.45), y1 - head * Math.sin(angle - 0.45));
        ctx.moveTo(x1, y1); ctx.lineTo(x1 - head * Math.cos(angle + 0.45), y1 - head * Math.sin(angle + 0.45)); ctx.stroke();
      }
      return;
    }
    if (o.type === "rect") ctx.rect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
    else ctx.ellipse((x0 + x1) / 2, (y0 + y1) / 2, Math.abs(x1 - x0) / 2, Math.abs(y1 - y0) / 2, 0, 0, Math.PI * 2);
    if (o.filled) ctx.fill(); else ctx.stroke();
  }
  function bounds(o) {
    if (o.type === "text") return [o.x0, o.y0, o.x0 + (o.w || 40), o.y0 + (o.h || o.size)];
    const pad = o.size / 2;
    return [Math.min(o.x0, o.x1) - pad, Math.min(o.y0, o.y1) - pad, Math.max(o.x0, o.x1) + pad, Math.max(o.y0, o.y1) + pad];
  }
  function hit(o, p) {
    const [x, y] = local(o, p);
    const grab = Math.max(8, o.size / 2 + 6);
    if (o.type === "line" || o.type === "arrow") {
      const dx = o.x1 - o.x0, dy = o.y1 - o.y0, len = dx * dx + dy * dy || 1;
      const t = Math.max(0, Math.min(1, ((x - o.x0) * dx + (y - o.y0) * dy) / len));
      return Math.hypot(x - (o.x0 + t * dx), y - (o.y0 + t * dy)) <= grab;
    }
    const [bx0, by0, bx1, by1] = bounds(o);
    if (o.type === "ellipse") {
      const rx = (bx1 - bx0) / 2 + 4, ry = (by1 - by0) / 2 + 4;
      return ((x - (bx0 + bx1) / 2) / rx) ** 2 + ((y - (by0 + by1) / 2) / ry) ** 2 <= 1;
    }
    return x >= bx0 - 4 && x <= bx1 + 4 && y >= by0 - 4 && y <= by1 + 4;
  }
  function render(selection = true) {
    const ctx = viewCtx(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(layer, 0, 0); prep(ctx);
    draw.objects.forEach(o => paintObject(ctx, o));
    if (draw.preview) paintObject(ctx, draw.preview);
    if (selection && draw.selected) paintHandles(ctx, draw.selected);
    $("#draw-delete").hidden = !draw.selected;
  }
  /* Handles on a picked object: corners resize (text scales its letters), the round handle above rotates
     (Shift snaps to 15°). Lines and arrows get a handle on each end. Sizes follow the screen, so they stay
     easy to grab on a phone. */
  const unit = () => DW / Math.max(1, canvasEl.offsetWidth);
  function handles(o) {
    if (isLine(o)) return [{ kind: "end0", at: [o.x0, o.y0] }, { kind: "end1", at: [o.x1, o.y1] }];
    const [x0, y0, x1, y1] = bounds(o), c = center(o), r = o.rot || 0, pad = 3 * unit();
    const corners = [["nw", x0 - pad, y0 - pad], ["ne", x1 + pad, y0 - pad], ["se", x1 + pad, y1 + pad], ["sw", x0 - pad, y1 + pad]];
    return [...corners.map(([kind, x, y]) => ({ kind, at: turn([x, y], c, r) })), { kind: "rotate", at: turn([(x0 + x1) / 2, y0 - pad - 22 * unit()], c, r) }];
  }
  function paintHandles(ctx, o) {
    const u = unit(), size = 9 * u;
    ctx.save(); ctx.strokeStyle = "#2a5a96"; ctx.lineWidth = 1.5 * u;
    if (!isLine(o)) {
      const [x0, y0, x1, y1] = bounds(o), [cx, cy] = center(o), pad = 3 * u;
      ctx.save(); ctx.translate(cx, cy); ctx.rotate(o.rot || 0); ctx.translate(-cx, -cy);
      ctx.setLineDash([5 * u, 4 * u]); ctx.strokeRect(x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo((x0 + x1) / 2, y0 - pad); ctx.lineTo((x0 + x1) / 2, y0 - pad - 22 * u); ctx.stroke();
      ctx.restore();
    }
    handles(o).forEach(h => {
      ctx.fillStyle = "#fff"; ctx.beginPath();
      if (h.kind === "rotate" || isLine(o)) ctx.arc(h.at[0], h.at[1], size / 1.6, 0, Math.PI * 2);
      else ctx.rect(h.at[0] - size / 2, h.at[1] - size / 2, size, size);
      ctx.fill(); ctx.stroke();
    });
    ctx.restore();
  }
  const handleAt = (o, p) => handles(o).find(h => Math.hypot(h.at[0] - p[0], h.at[1] - p[1]) <= 14 * unit()) || null;
  function applyHandle(drag, p) {
    const { o, orig, handle } = drag;
    if (handle.kind === "end0") { o.x0 = p[0]; o.y0 = p[1]; return; }
    if (handle.kind === "end1") { o.x1 = p[0]; o.y1 = p[1]; return; }
    const c = drag.center;
    if (handle.kind === "rotate") {
      let angle = Math.atan2(p[1] - c[1], p[0] - c[0]) + Math.PI / 2;
      if (draw.shift) angle = Math.round(angle / (Math.PI / 12)) * (Math.PI / 12);
      o.rot = angle; return;
    }
    if (o.type === "text") {
      const scale = Math.hypot(p[0] - c[0], p[1] - c[1]) / Math.max(1, Math.hypot(handle.at[0] - c[0], handle.at[1] - c[1]));
      o.size = Math.max(8, Math.min(200, orig.size * scale));
      const w = orig.w * o.size / orig.size, h = orig.h * o.size / orig.size;
      o.w = w; o.h = h; o.x0 = c[0] - w / 2; o.y0 = c[1] - h / 2; return;
    }
    // Box: the opposite corner stays put, in the shape's own rotated frame.
    const r = orig.rot || 0, q = turn(p, c, -r);
    const opposite = { nw: [orig.x1, orig.y1], ne: [orig.x0, orig.y1], se: [orig.x0, orig.y0], sw: [orig.x1, orig.y0] }[handle.kind];
    const lx0 = Math.min(q[0], opposite[0]), lx1 = Math.max(q[0], opposite[0]), ly0 = Math.min(q[1], opposite[1]), ly1 = Math.max(q[1], opposite[1]);
    const mid = turn([(lx0 + lx1) / 2, (ly0 + ly1) / 2], c, r), w = Math.max(4, lx1 - lx0), h = Math.max(4, ly1 - ly0);
    o.x0 = mid[0] - w / 2; o.x1 = mid[0] + w / 2; o.y0 = mid[1] - h / 2; o.y1 = mid[1] + h / 2;
  }
  function snapshot() {
    draw.history.push({ image: layerCtx.getImageData(0, 0, layer.width, layer.height), objects: clone(draw.objects), background: draw.background });
    if (draw.history.length > 20) draw.history.shift();
  }
  function paintBackground(colour) { layerCtx.fillStyle = colour; layerCtx.fillRect(0, 0, DW, DH); }
  function select(o) { draw.selected = o; render(); }

  // Fullscreen is always landscape. On a phone held upright the stage turns a quarter so you draw in landscape;
  // where the device allows it (browser fullscreen plus orientation lock) the screen itself turns instead.
  const portraitPhone = matchMedia("(orientation: portrait) and (max-width: 820px)");
  const coarse = matchMedia("(pointer: coarse)");
  const rotated = () => $("#editor").classList.contains("draw-rotate");
  function updateRotation() {
    $("#editor").classList.toggle("draw-rotate", $("#editor").classList.contains("draw-full") && portraitPhone.matches && !draw.locked);
    requestAnimationFrame(positionText);
  }
  portraitPhone.addEventListener("change", updateRotation);
  async function lockLandscape() {
    if (!coarse.matches || !portraitPhone.matches || !document.documentElement.requestFullscreen || !screen.orientation?.lock) return;
    try { await document.documentElement.requestFullscreen(); await screen.orientation.lock("landscape"); draw.locked = true; }
    catch (_) { draw.locked = false; if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); }
    updateRotation();
  }
  function releaseLandscape() {
    if (!draw.locked) return; draw.locked = false;
    try { screen.orientation.unlock(); } catch (_) { /* not supported */ }
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  function setDrawFull(on) {
    const dialog = $("#editor"), button = $("#draw-full");
    dialog.classList.toggle("draw-full", on);
    button.setAttribute("aria-pressed", String(on));
    button.title = on ? "Exit fullscreen" : "Fullscreen"; button.setAttribute("aria-label", button.title);
    button.querySelector("use").setAttribute("href", on ? "#i-shrink" : "#i-expand");
    if (on) lockLandscape(); else releaseLandscape();
    updateRotation();
  }
  $("#draw-full").addEventListener("click", () => setDrawFull(true));
  $("#draw-exit").addEventListener("click", () => setDrawFull(false));
  $("#editor").addEventListener("cancel", e => {
    if (!$("#draw-text").hidden) { e.preventDefault(); cancelText(); return; }
    if ($("#editor").classList.contains("draw-full")) { e.preventDefault(); setDrawFull(false); }
  });
  $("#draw-save").addEventListener("click", () => $("#item-form").requestSubmit());

  function setupDrawing(item) {
    const on = !!item;
    canvasEl.hidden = !on; $("#draw-tools").hidden = !on; $("#item-preview").hidden = on;
    cancelText();
    if (!on) { setDrawFull(false); return; }
    draw.history = []; draw.objects = []; draw.selected = null; draw.tool = "pen"; draw.background = "#e9e9e3"; syncDrawTools();
    canvasEl.width = DW * DRAW_SCALE; canvasEl.height = DH * DRAW_SCALE;
    layerCtx.setTransform(1, 0, 0, 1, 0, 0); layerCtx.clearRect(0, 0, layer.width, layer.height); prep(layerCtx);
    setDrawFull(false);
    if (item !== "new") {
      try { draw.objects = JSON.parse(item.config?.objects || "[]"); } catch (_) { draw.objects = []; }
      const img = new Image();
      img.onload = () => { layerCtx.drawImage(img, 0, 0, DW, DH); render(); draw.history = []; snapshot(); };
      img.onerror = () => { paintBackground(draw.background); render(); snapshot(); };
      img.src = `api/designs/${enc(item.id)}/source?t=${Date.now()}`;
      return;
    }
    // A drawing starts on a blank sheet: the one exception to "never an empty canvas" (the product owner's choice).
    paintBackground(draw.background);
    render(); snapshot();
  }
  function syncDrawTools() {
    $$("#draw-tools [data-tool]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.tool === draw.tool)));
    $$("#draw-tools [data-colour]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.colour === draw.colour)));
    $$("#draw-tools [data-size]").forEach(b => b.setAttribute("aria-checked", String(Number(b.dataset.size) === draw.size)));
    $$("#draw-tools [data-font]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.font === draw.font)));
    const sel = draw.tool === "move" ? draw.selected : null;
    $("#draw-filled").hidden = !(draw.tool === "rect" || draw.tool === "ellipse" || (sel && (sel.type === "rect" || sel.type === "ellipse")));
    $("#draw-filled").setAttribute("aria-pressed", String(sel ? !!sel.filled : draw.filled));
    $("#draw-fonts").hidden = !(draw.tool === "text" || sel?.type === "text");
    canvasEl.dataset.tool = draw.tool;
    positionText();
  }
  const point = e => {
    const r = canvasEl.getBoundingClientRect();
    return rotated() ? [(e.clientY - r.top) * DW / r.height, (r.right - e.clientX) * DH / r.width]
      : [(e.clientX - r.left) * DW / r.width, (e.clientY - r.top) * DH / r.height];
  };
  function stroke(from, to) {
    const erase = draw.tool === "eraser";
    layerCtx.strokeStyle = erase ? draw.background : draw.colour; layerCtx.lineWidth = erase ? draw.size * 3 : draw.size;
    layerCtx.beginPath(); layerCtx.moveTo(from[0], from[1]); layerCtx.lineTo(to[0], to[1]); layerCtx.stroke();
  }
  // Shift keeps lines at 45° steps and makes squares and circles.
  function constrain(start, end) {
    if (!draw.shift) return end;
    const dx = end[0] - start[0], dy = end[1] - start[1];
    if (draw.tool === "line" || draw.tool === "arrow") {
      const angle = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4), length = Math.hypot(dx, dy);
      return [start[0] + Math.cos(angle) * length, start[1] + Math.sin(angle) * length];
    }
    const side = Math.max(Math.abs(dx), Math.abs(dy));
    return [start[0] + Math.sign(dx || 1) * side, start[1] + Math.sign(dy || 1) * side];
  }

  /* Text: with the Text tool, tap the canvas and type; Enter places it (Shift+Enter for a new line), Esc cancels.
     Tap existing text with the Text tool to edit it; use Move to drag it. */
  const textEl = $("#draw-text");
  function positionText() {
    if (textEl.hidden || !draw.textAt) return;
    const k = canvasEl.offsetWidth / DW;
    Object.assign(textEl.style, { left: `${draw.textAt[0] * k}px`, top: `${draw.textAt[1] * k}px`, fontSize: `${textSize() * k}px`,
      fontFamily: FONT_STACKS[draw.font], color: draw.colour });
    textEl.style.width = "1px"; textEl.style.width = `${Math.max(40, textEl.scrollWidth + 6)}px`;
    textEl.style.height = "1px"; textEl.style.height = `${textEl.scrollHeight}px`;
  }
  function placeText(p, value = "") { draw.textAt = p; textEl.value = value; textEl.hidden = false; positionText(); textEl.focus(); }
  function cancelText() {
    if (!textEl.hidden && draw.editing) { draw.objects.push(draw.editing); render(); }
    draw.editing = null; textEl.hidden = true; textEl.value = "";
  }
  function commitText() {
    if (textEl.hidden) return;
    const text = textEl.value.replace(/\s+$/, ""); textEl.hidden = true; draw.editing = null;
    if (text.trim()) draw.objects.push({ type: "text", x0: draw.textAt[0], y0: draw.textAt[1], text, colour: draw.colour, size: textSize(), font: draw.font });
    render(); snapshot();
  }
  textEl.addEventListener("input", positionText);
  textEl.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commitText(); } });
  const topHit = p => [...draw.objects].reverse().find(o => hit(o, p)) || null;

  canvasEl.addEventListener("pointerdown", e => {
    e.preventDefault(); draw.shift = e.shiftKey;
    if (draw.tool === "text") return;
    try { canvasEl.setPointerCapture(e.pointerId); } catch (_) { /* synthetic or lost pointer */ }
    const p = point(e); draw.active = true; draw.start = draw.last = p; draw.moved = false;
    if (draw.tool === "move") {
      const handle = draw.selected && handleAt(draw.selected, p);
      const o = handle ? draw.selected : topHit(p); draw.selected = o; syncDrawTools();
      // Boxes keep x0/y0 as their top-left corner, so the resize handles know which corner is which.
      if (o && (o.x1 !== undefined) && !isLine(o)) { const x0 = Math.min(o.x0, o.x1), x1 = Math.max(o.x0, o.x1), y0 = Math.min(o.y0, o.y1), y1 = Math.max(o.y0, o.y1); Object.assign(o, { x0, x1, y0, y1 }); }
      draw.drag = o ? { o, from: p, handle, center: center(o), orig: { ...o } } : null; render(); return;
    }
    if (draw.selected) { draw.selected = null; }
    if (SHAPES.has(draw.tool)) draw.preview = { type: draw.tool, x0: p[0], y0: p[1], x1: p[0], y1: p[1], colour: draw.colour, size: draw.size, filled: draw.filled };
    else { stroke(p, p); render(); }
  });
  canvasEl.addEventListener("pointermove", e => {
    if (!draw.active) return; e.preventDefault(); draw.shift = e.shiftKey;
    const p = point(e);
    if (draw.tool === "move") {
      if (!draw.drag) return;
      if (draw.drag.handle) { applyHandle(draw.drag, p); draw.moved = true; render(); return; }
      const dx = p[0] - draw.drag.from[0], dy = p[1] - draw.drag.from[1], { o, orig } = draw.drag;
      o.x0 = orig.x0 + dx; o.y0 = orig.y0 + dy; if (o.x1 !== undefined) { o.x1 = orig.x1 + dx; o.y1 = orig.y1 + dy; }
      draw.moved = true; render(); return;
    }
    if (draw.preview) { const end = constrain(draw.start, p); draw.preview.x1 = end[0]; draw.preview.y1 = end[1]; render(); return; }
    stroke(draw.last, p); draw.last = p; render();
  });
  function endPointer() {
    if (!draw.active) return; draw.active = false;
    if (draw.tool === "move") { if (draw.moved) snapshot(); draw.drag = null; return; }
    if (draw.preview) {
      const o = draw.preview; draw.preview = null;
      if (Math.hypot(o.x1 - o.x0, o.y1 - o.y0) > 2) draw.objects.push(o);
      render();
    }
    snapshot();
  }
  // Text is placed on pointer-up so the on-screen keyboard may open (it needs a finished tap).
  canvasEl.addEventListener("pointerup", e => {
    if (draw.tool !== "text") { endPointer(); return; }
    commitText();
    const p = point(e), existing = [...draw.objects].reverse().find(o => o.type === "text" && hit(o, p));
    if (existing) {
      draw.objects = draw.objects.filter(o => o !== existing); draw.editing = existing;
      draw.colour = existing.colour; draw.font = existing.font;
      draw.size = Number(Object.keys(TEXT_SIZES).find(k => TEXT_SIZES[k] === existing.size) || draw.size);
      syncDrawTools(); render(); placeText([existing.x0, existing.y0], existing.text);
    } else placeText(p);
  });
  canvasEl.addEventListener("pointercancel", () => { draw.preview = null; endPointer(); render(); });
  addEventListener("keydown", e => {
    if (e.key === "Shift") draw.shift = true;
    if ((e.key === "Delete" || e.key === "Backspace") && draw.selected && $("#editor").open && document.activeElement !== textEl
        && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) { e.preventDefault(); $("#draw-delete").click(); }
  });
  addEventListener("keyup", e => { if (e.key === "Shift") draw.shift = false; });
  const refocusText = () => { if (!textEl.hidden) { positionText(); textEl.focus(); } };
  // With Move, a picked shape takes the colour, size, fill or lettering you choose.
  function restyleSelected(change) { const o = draw.tool === "move" && draw.selected; if (!o) return false; change(o); render(); snapshot(); return true; }
  $$("#draw-tools [data-tool]").forEach(b => b.addEventListener("click", () => {
    if (b.dataset.tool !== "text") commitText();
    draw.tool = b.dataset.tool; if (draw.tool !== "move") draw.selected = null; syncDrawTools(); render();
  }));
  $$("#draw-tools [data-colour]").forEach(b => b.addEventListener("click", () => {
    draw.colour = b.dataset.colour; if (draw.tool === "eraser") draw.tool = "pen";
    restyleSelected(o => { o.colour = draw.colour; }); syncDrawTools(); refocusText();
  }));
  $$("#draw-tools [data-size]").forEach(b => b.addEventListener("click", () => {
    draw.size = Number(b.dataset.size);
    restyleSelected(o => { o.size = o.type === "text" ? textSize() : draw.size; }); syncDrawTools(); refocusText();
  }));
  $$("#draw-tools [data-font]").forEach(b => b.addEventListener("click", () => {
    draw.font = b.dataset.font; restyleSelected(o => { if (o.type === "text") o.font = draw.font; }); syncDrawTools(); refocusText();
  }));
  $("#draw-filled").addEventListener("click", () => {
    if (!restyleSelected(o => { o.filled = !o.filled; })) draw.filled = !draw.filled; syncDrawTools();
  });
  $("#draw-delete").addEventListener("click", () => { if (!draw.selected) return; draw.objects = draw.objects.filter(o => o !== draw.selected); draw.selected = null; render(); snapshot(); syncDrawTools(); });
  $("#draw-fill").addEventListener("click", () => { commitText(); draw.background = draw.colour; paintBackground(draw.colour); render(); snapshot(); });
  $("#draw-undo").addEventListener("click", () => {
    if (!textEl.hidden) { cancelText(); return; }
    if (draw.history.length < 2) return;
    draw.history.pop(); const last = draw.history[draw.history.length - 1];
    layerCtx.putImageData(last.image, 0, 0); draw.objects = clone(last.objects); draw.background = last.background; draw.selected = null; render(); syncDrawTools();
  });
  $("#draw-clear").addEventListener("click", () => { cancelText(); draw.objects = []; draw.selected = null; paintBackground(draw.background); render(); snapshot(); });
  // The finished picture, the pen layer on its own, and the objects, for saving.
  async function exportDrawing() {
    commitText(); render(false);
    const toBlob = c => new Promise(res => c.toBlob(res, "image/png"));
    const result = { image: await toBlob(canvasEl), imageUrl: canvasEl.toDataURL("image/png"), layer: await toBlob(layer), layerUrl: layer.toDataURL("image/png"),
      objects: JSON.stringify(draw.objects.map(({ w, h, ...o }) => o)) };
    render(); return result;
  }
  // Keep the text box on the same spot when the canvas changes size (fullscreen, rotating a phone).
  if ("ResizeObserver" in window) new ResizeObserver(() => positionText()).observe(canvasEl); else addEventListener("resize", positionText);

  /* ---------- rules ---------- */
  function populateRuleForm(rule = null) {
    const select = $("#rule-item"); select.replaceChildren();
    state.designs.forEach(item => { const o = document.createElement("option"); o.value = item.id; o.textContent = item.name; select.append(o); });
    screenToggles($("#rule-targets"), rule ? rule.target_device_ids || [] : selectedOrder().length ? selectedOrder() : state.devices.slice(0, 1).map(d => d.id), "rule-target");
    renderTriggerFields();
  }
  function renderTriggerFields() {
    const trigger = $("#rule-trigger-type").value, fields = $("#rule-trigger-fields"); fields.replaceChildren();
    const until = $("#rule-duration").querySelector('option[value="until_change"]'); until.disabled = trigger === "time"; if (trigger === "time" && $("#rule-duration").value === "until_change") $("#rule-duration").value = "600";
    const field = (label, id, attrs) => { const l = document.createElement("label"); l.className = "fld"; l.innerHTML = `<span class="lbl">${label}</span>`; const i = document.createElement("input"); i.className = "in"; i.id = id; i.required = true; Object.assign(i, attrs); l.append(i); fields.append(l); };
    if (trigger === "time") field("Time", "rule-at", { type: "time" });
    else { field("Home Assistant entity", "rule-entity", { placeholder: "binary_sensor.front_door" }); field("When state becomes", "rule-to-state", { placeholder: "on" }); }
  }
  $("#rule-trigger-type").addEventListener("change", renderTriggerFields);
  function openRule(rule = null) {
    if (!state.designs.length) return toast("Add an item to your library first.");
    $("#rule-id").value = rule?.id || ""; $("#rule-name").value = rule?.name || ""; $("#rule-trigger-type").value = rule?.trigger?.type || "state";
    $("#rule-duration").value = String(rule?.duration || 600); $("#rule-quiet-start").value = rule?.quiet_start || ""; $("#rule-quiet-end").value = rule?.quiet_end || "";
    $("#rule-editor-title").textContent = rule ? "Edit rule" : "New rule"; populateRuleForm(rule);
    if (rule?.trigger?.type === "time") $("#rule-at").value = rule.trigger.at; else if (rule) { $("#rule-entity").value = rule.trigger.entity_id; $("#rule-to-state").value = rule.trigger.to_state; }
    if (rule) $("#rule-item").value = rule.design_id;
    $("#rule-save-status").textContent = ""; $("#rule-editor").hidden = false; $("#new-rule").hidden = true; $("#rule-editor").scrollIntoView({ block: "start", behavior: "smooth" }); $("#rule-name").focus();
  }
  const closeRule = () => { $("#rule-editor").hidden = true; $("#new-rule").hidden = $("#page-rules").hidden; };
  $("#new-rule").addEventListener("click", () => openRule()); $$(".close-rule").forEach(el => el.addEventListener("click", closeRule));
  $("#rule-form").addEventListener("submit", async e => {
    e.preventDefault(); const type = $("#rule-trigger-type").value;
    const trigger = type === "time" ? { type, at: $("#rule-at").value } : { type, entity_id: $("#rule-entity").value.trim(), to_state: $("#rule-to-state").value.trim() };
    const id = $("#rule-id").value, existing = id ? state.rules.find(r => r.id === id) : null;
    const body = { name: $("#rule-name").value.trim(), design_id: $("#rule-item").value, trigger, target_device_ids: $$("#rule-targets input:checked").map(i => i.value), duration: $("#rule-duration").value === "until_change" ? "until_change" : Number($("#rule-duration").value), quiet_start: $("#rule-quiet-start").value || null, quiet_end: $("#rule-quiet-end").value || null, enabled: existing ? existing.enabled !== false : true };
    try { await api(`rules${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); await refresh("rules"); closeRule(); toast("Rule saved."); }
    catch (error) { $("#rule-save-status").textContent = error.message; }
  });
  const durationLabel = d => d === "until_change" ? "Until the state changes" : d >= 60 ? plural(Math.round(d / 60), "minute", "minutes") : plural(d, "second", "seconds");
  function renderRules() {
    const list = $("#rule-list"); list.replaceChildren(); $("#rule-count").textContent = state.rules.length ? String(state.rules.length) : "";
    if (!state.rules.length) { list.innerHTML = '<div class="card empty-card">No rules yet. Add one to show an item when a time or Home Assistant state matches.</div>'; return; }
    state.rules.forEach(rule => {
      const item = designById(rule.design_id), on = rule.enabled !== false, time = rule.trigger.type === "time";
      const screens = state.devices.filter(d => (rule.target_device_ids || []).includes(d.id));
      const c = document.createElement("article"); c.className = "card rule" + (on ? "" : " off");
      c.innerHTML = `<div class="r-head"><span class="r-ic">${icon(time ? "cal" : "bell")}</span><div class="grow"><h3>${esc(rule.name)}</h3><div class="r-sub">${time ? `Every day at ${esc(rule.trigger.at)}` : `When <code>${esc(rule.trigger.entity_id)}</code> becomes “${esc(rule.trigger.to_state)}”`}</div></div><input type="checkbox" class="sw" aria-label="Rule active"${on ? " checked" : ""}></div>
        <div class="r-body">${item ? `<img alt="" loading="lazy" src="api/designs/${enc(item.id)}/preview?v=${enc(item.updated_at || "")}">` : "<div></div>"}<dl>
          <dt>Shows</dt><dd>${esc(item?.name || "Missing item")}</dd>
          <dt>On</dt><dd>${screens.length ? screens.map(d => `<span class="sdot" style="--h:${(HOUSINGS[d.case_color] || HOUSINGS.black).h}"><i></i>${esc(d.name)}</span>`).join("") : '<span class="muted">No screens</span>'}</dd>
          <dt>For</dt><dd>${esc(durationLabel(rule.duration))}</dd>
          ${rule.quiet_start && rule.quiet_end ? `<dt>Quiet</dt><dd>${esc(rule.quiet_start)}–${esc(rule.quiet_end)}</dd>` : ""}</dl></div>
        <div class="r-foot"><button type="button" class="btn tint a-test">${icon("show")}Test now</button><span class="grow"></span><button type="button" class="btn text a-edit">Edit</button><button type="button" class="btn warn a-del">Delete</button></div>`;
      c.querySelector(".sw").onchange = async e => { try { await api(`rules/${rule.id}`, json("PUT", { ...rule, enabled: e.target.checked })); await refresh("rules"); } catch (error) { toast(error.message); e.target.checked = !e.target.checked; } };
      c.querySelector(".a-test").onclick = async () => { try { await api(`rules/${rule.id}/test`, { method: "POST" }); await refresh("devices"); toast(`Rule tested on ${plural(screens.length, "screen", "screens")}.`); } catch (error) { toast(error.message); } };
      c.querySelector(".a-edit").onclick = () => openRule(rule);
      c.querySelector(".a-del").onclick = async () => { if (!confirm(`Delete rule “${rule.name}”?`)) return; try { await api(`rules/${rule.id}`, { method: "DELETE" }); await refresh("rules"); } catch (error) { toast(error.message); } };
      list.append(c);
    });
  }

  /* ---------- screens dialog, theme, settings ---------- */
  const gestureLabels = {single: "Single press", double: "Double press", long: "Long press"};
  const actionLabels = {next_item: "Next item", previous_item: "Previous item", show_item: "Show a specific item",
    switch_playlist: "Switch to playlist", toggle_pause: "Pause or resume playlist", show_status: "Show status",
    refresh_now: "Refresh from Builder now", send_to_ha: "Send to Home Assistant", run_script: "Run a script", none: "Do nothing"};
  const options = (pairs, selected) => pairs.map(([key, label]) =>
    `<option value="${esc(key)}"${key === selected ? " selected" : ""}>${esc(label)}</option>`).join("");
  const field = (label, control) => `<label class="fld"><span class="lbl">${esc(label)}</span>${control}</label>`;
  const screenSelect = (name, pairs, selected) => `<select class="in" name="${name}">${options(pairs, selected)}</select>`;
  const input = (name, value, type = "text") => `<input class="in" name="${name}" type="${type}" value="${esc(value)}">`;
  const contentChoices = () => [...state.playlists.map(p => ["playlist:"+p.id, p.name]), ...state.designs.map(d => ["item:"+d.id, d.name]), ["", "Leave empty"]];
  const contentKey = a => a?.type === "playlist" ? "playlist:"+a.playlist_id : a?.item_id ? "item:"+a.item_id : "";
  function assignmentFor(value) {
    if (!value) return null;
    const [type, id] = value.split(":");
    return type === "item" ? {type, item_id:id} : {type, playlist_id:id};
  }
  async function pressScreen(id, press) {
    const event = await api(`devices/${enc(id)}/press`, json("POST", {press}));
    await refresh("devices", "playlists");
    toast(`${gestureLabels[press]} · ${actionLabels[event.action]}`);
  }
  function wireRoundButton(button, device) {
    let singleTimer, holdTimer, second=false, held=false;
    const run = gesture => pressScreen(device.id, gesture).catch(err=>toast(err.message));
    const start = () => {
      second = Boolean(singleTimer); clearTimeout(singleTimer); singleTimer=null; held=false;
      holdTimer=setTimeout(()=>{ held=true; run("long"); }, 1000);
    };
    const release = () => {
      clearTimeout(holdTimer);
      if (held) return;
      if (second) { run("double"); return; }
      if (device.settings.button.double.action==="none") { run("single"); return; }
      singleTimer=setTimeout(()=>{ singleTimer=null; run("single"); },400);
    };
    button.onpointerdown=e=>{ if(e.button!==0) return; button.setPointerCapture(e.pointerId); start(); };
    button.onpointerup=e=>{ if(e.button===0) release(); };
    button.onpointercancel=()=>{clearTimeout(holdTimer);clearTimeout(singleTimer);singleTimer=null;};
    button.onkeydown=e=>{if([" ","Enter"].includes(e.key)){e.preventDefault();if(!e.repeat) start();}};
    button.onkeyup=e=>{if([" ","Enter"].includes(e.key)){e.preventDefault();release();}};
    button.onclick=e=>{if(e.detail===0 && !held && !singleTimer && e.isTrusted===false) run("single");};
  }
  async function moveScreen(id, target) {
    const ids = state.devices.map(d => d.id);
    ids.splice(ids.indexOf(id), 1);
    ids.splice(target, 0, id);
    state.devices = await api("devices/order", json("PUT", ids));
    renderAll();
  }
  function openManage(device, defaultsOnly = false) {
    const dialog = $("#manage-dialog"), form = $("#manage-form"), body = $(".sheet-body", dialog);
    const cfg = structuredClone(device.settings), endpoint = `devices/${enc(device.id)}`;
    const group = (title, html) => `<section class="manage-group"><h3>${title}</h3>${html}</section>`;
    const hint = text => `<small class="hint">${esc(text)}</small>`;
    const windowFields = (key, title) => `<fieldset><legend>${title}</legend><div class="form-grid">${field("From",input(key+"From",cfg[key]?.from,"time"))}${field("To",input(key+"To",cfg[key]?.to,"time"))}</div></fieldset>`;
    $("#manage-title").textContent = defaultsOnly ? "New screens" : device.name;
    $("#manage-message").textContent = "";
    const pairs = Object.entries(actionLabels).filter(([a]) => haMode() || !["send_to_ha","run_script"].includes(a));
    const gestures = Object.entries(gestureLabels).map(([g,label]) =>
      `<div>${field(label,screenSelect(g,pairs,cfg.button[g].action))}<div data-target="${g}"></div><button type="button" class="btn text" data-try="${g}">Try saved action</button></div>`).join("");
    body.innerHTML = group("Overview", field("Name",input("screenName",device.name)) + (haMode() ? field("Area",input("area",device.area_id)) : "") +
      hint(`${device.ble_address ? "C6 test board · "+device.firmware.version+" · Local preview" : "Simulated"} · ${device.current_item?.name || "Nothing showing"} · ${device.last_seen ? "Last seen "+new Date(device.last_seen).toLocaleString() : "No check-in yet"}`)) +
      group("Content",field("Showing",screenSelect("content",contentChoices(),contentKey(device.assignment))) + windowFields("quiet","Quiet hours")) +
      group("Button", gestures + hint("Hold 10 seconds · Setup mode (always)") + (haMode() ? hint("Every press is also sent to Home Assistant.") : "")) +
      group("Behaviour", field("Check in every",screenSelect("minutes",[5,15,30,60,180].map(n=>[String(n),n+" minutes"]),String(cfg.checkin_minutes))) +
        '<small class="hint" id="wake-estimate"></small>' + windowFields("night","Night mode") +
        field("Status light",screenSelect("led",[["on_press","On press"],["off","Off"]],cfg.led)) +
        ["wake_on_motion","rotate_180"].map((k,i)=>`<label class="check"><input type="checkbox" class="sw" name="${k}" ${cfg[k]?"checked":""}> ${["Wake on motion","Mounted upside down"][i]}</label>`).join("")) +
      group("Connection",field("Connect over",screenSelect("connection",[["ble","Bluetooth"],["ble_wifi","Bluetooth and Wi-Fi"]],cfg.connection)) +
        hint("Bluetooth uses less power. Wi-Fi can transfer images faster. Radio settings are simulated.")) +
      group("Maintenance",'<button type="button" class="btn tint" id="manage-refresh">Check in now</button><button type="button" class="btn text" id="manage-remove">Remove screen…</button>' +
        hint(device.pending?.length ? "Waiting for screen · next check-in "+new Date(device.next_checkin).toLocaleTimeString() : "Settings are up to date"));
    if (device.ble_address) {
      const send = document.createElement("button");
      send.type = "button"; send.className = "btn tint"; send.textContent = "Send current preview to C6";
      send.disabled = !device.current_item;
      send.onclick = async () => {
        send.disabled = true;
        $("#manage-message").textContent = "Transferring the frame over Bluetooth…";
        try {
          await api(endpoint+"/send-frame", {method:"POST"});
          $("#manage-message").textContent = "The C6 confirmed the display slot.";
        } catch (error) { $("#manage-message").textContent = error.message; }
        finally { send.disabled = false; }
      };
      body.lastElementChild.prepend(send);
    }
    if (defaultsOnly) {
      const sections = $$(".manage-group",body);
      for (const i of [0,1,5]) sections[i].hidden=true;
      for (const el of $$("[data-try]",body)) el.hidden=true;
      for (const el of $$("fieldset, .check",sections[3])) el.hidden=true;
      $('[name="led"]',sections[3]).closest("label").hidden=true;
    } else {
      const reset=document.createElement("button"); reset.type="button"; reset.className="btn text"; reset.textContent="Use defaults";
      $$(".manage-group",body)[2].append(reset);
      reset.onclick=async()=>{try {
        const defaults=await api("settings/new-screens"); cfg.button=defaults.button;
        for(const g of Object.keys(gestureLabels)){controls[g].value=cfg.button[g].action; controls[g].dispatchEvent(new Event("change"));}
      } catch(err){report(err);} };
    }
    const controls = form.elements;
    controls.screenName.required = !defaultsOnly; controls.screenName.maxLength = 60;
    const report = err => { $("#manage-message").textContent = err.message; };
    const wakeEstimate = () => { $("#wake-estimate").textContent = `${1440/Number(controls.minutes.value)} scheduled wake-ups per day before night mode. Battery life has not been measured on this screen.`; };
    wakeEstimate(); controls.minutes.onchange = wakeEstimate;
    async function renderTarget(g) {
      const action = controls[g].value, saved = cfg.button[g], box = $(`[data-target="${g}"]`,body);
      box.replaceChildren();
      let values, key;
      if (action === "show_item") { values = state.designs.map(d=>[d.id,d.name]); key = "item_id"; }
      if (action === "switch_playlist") { values = state.playlists.map(p=>[p.id,p.name]); key = "playlist_id"; }
      if (action === "run_script") { values = (await loadEntities("script")).map(e=>[e.entity_id,e.name]); key = "entity_id"; }
      if (key && controls[g].value === action) {
        box.innerHTML = field("Target",screenSelect(g+"Target",values,saved[key]));
        controls[g+"Target"].dataset.key = key; controls[g+"Target"].required = true;
      }
    }
    for (const g of Object.keys(gestureLabels)) {
      controls[g].onchange = () => renderTarget(g).catch(report);
      renderTarget(g).catch(report);
      $(`[data-try="${g}"]`,body).onclick = () => pressScreen(device.id,g).catch(report);
    }
    $("#manage-refresh").onclick = async () => { try { await api(endpoint+"/refresh",{method:"POST"}); await refresh("devices"); dialog.close(); openManage(state.devices.find(d=>d.id===device.id)); } catch(err){report(err);} };
    $("#manage-remove").onclick = () => {
      const remove = $("#remove-screen-dialog"); $("#remove-title").textContent = "Remove "+device.name+"?";
      $("#remove-choice").value = "keep"; remove.showModal();
      $("#confirm-remove").onclick = async () => { try {
        await api(endpoint+"?clear="+($("#remove-choice").value==="clear"),{method:"DELETE"});
        state.sel.delete(device.id); if (!state.sel.size) state.preview=null;
        if (state.demo?.deviceId === device.id) stopDemo(false);
        remove.close(); dialog.close(); await refresh("devices","playlists","rules");
      } catch(err){remove.close();report(err);} };
    };
    form.onsubmit = async e => {
      e.preventDefault();
      try {
        for (const g of Object.keys(gestureLabels)) {
          const target = controls[g+"Target"];
          cfg.button[g] = {action:controls[g].value};
          if (target) cfg.button[g][target.dataset.key] = target.value;
        }
        cfg.checkin_minutes = Number(controls.minutes.value); cfg.connection = controls.connection.value;
        cfg.led = controls.led.value;
        for (const k of ["wake_on_motion","rotate_180"]) cfg[k]=controls[k].checked;
        for (const k of ["quiet","night"]) {
          const from=controls[k+"From"].value || null, to=controls[k+"To"].value || null;
          cfg[k]=k==="night" && !from && !to ? null : {from,to};
        }
        if(defaultsOnly){
          await api("settings/new-screens",json("PUT",{button:cfg.button,checkin_minutes:cfg.checkin_minutes,connection:cfg.connection}));
          dialog.close();toast("Defaults saved for new screens.");return;
        }
        const updated=await api(endpoint+"/settings",json("PUT",cfg)); cfg.version=updated.settings.version;
        await api(endpoint,json("PATCH",{name:controls.screenName.value,area_id:controls.area?.value || null}));
        if (controls.content.value!==contentKey(device.assignment)) await api("devices/assign",json("POST",{device_ids:[device.id],assignment:assignmentFor(controls.content.value)}));
        await refresh("devices","playlists"); dialog.close(); toast("Screen saved.");
      } catch(err){report(err);}
    };
    dialog.showModal();
  }
  let addStep = 0;
  let nearbyChoice = null, scanGeneration = 0, scanTimer;
  const addingC6 = () => haMode() && $("#screen-kind").value === "c6";
  function stopScan() {
    scanGeneration++;
    clearTimeout(scanTimer);
  }
  async function scanNearby() {
    stopScan();
    const generation = scanGeneration, results = $("#nearby-results");
    try {
      const rows = await api("devices/discovered");
      if (generation !== scanGeneration) return;
      results.replaceChildren();
      if (!rows.length) results.textContent = "Waiting for a PicPak C6. Move it closer to a Bluetooth proxy.";
      for (const row of rows) {
        const button = document.createElement("button");
        button.type = "button"; button.className = "btn tint";
        button.disabled = row.already_added;
        button.textContent = row.name+" · "+row.rssi+" dBm · "+row.proxy+(row.already_added?" · Already added":" · Identify and choose");
        button.onclick = async () => {
          stopScan();
          const token = scanGeneration;
          results.textContent = "Reading board identity…";
          try {
            const id = await api("devices/discovered/"+enc(row.address)+"/identify",{method:"POST"});
            if (token !== scanGeneration) return;
            nearbyChoice = row; $("#screen-name").value = row.name;
            results.textContent = row.name+" · "+id.hw_version+" · "+id.sw_version;
            $("#screen-next").disabled = false;
          } catch (error) { if (token === scanGeneration) results.textContent = error.message; }
        };
        results.append(button);
      }
      scanTimer = setTimeout(scanNearby, 5000);
    } catch (error) {
      if (generation === scanGeneration) results.textContent = "Could not read nearby screens. Check that the updated PicPak integration is loaded in Home Assistant. "+error.message;
    }
  }
  $("#scan-nearby").onclick = () => { nearbyChoice=null; $("#screen-next").disabled=true; scanNearby(); };
  $("#screen-dialog").addEventListener("close", stopScan);
  $("#screen-kind").onchange = () => {
    $("#screen-kind-hint").textContent = addingC6() ? "Find a C6 test board through Home Assistant Bluetooth." : "Try a screen and its round button without a frame.";
  };
  function showAddStep(step) {
    stopScan();
    addStep=step;
    const find = step===1 && addingC6();
    $("#nearby-panel").hidden = !find;
    $("#screen-next").disabled = find;
    if (find) {
      nearbyChoice=null; $("#nearby-results").textContent="Searching through Home Assistant…"; scanNearby();
    }
    $$("[data-add-step]").forEach(section=>{section.hidden=Number(section.dataset.addStep)!==step;});
    $("#screen-step").textContent=`Step ${step+1} of 4`;
    $("#screen-back").hidden=step===0;
    $("#screen-next").textContent=step===3?"Add screen":"Next";
    if(step===2) $("#screen-name").focus();
    if(step===3) updateFirstPreview();
  }
  function updateFirstPreview() {
    const assignment=assignmentFor($("#first-content").value);
    const id=assignment?.item_id || playlistById(assignment?.playlist_id)?.design_ids[0];
    const preview=$("#first-preview"); preview.hidden=!id;
    if(id) preview.src=`api/designs/${enc(id)}/preview`;
    preview.style.borderColor=HOUSINGS[$('#screen-colors input:checked').value].h;
  }
  $("#first-content").onchange=updateFirstPreview;
  $("#screen-back").onclick=()=>showAddStep(addStep-1);
  function openScreenDialog() {
    nearbyChoice = null;
    $("#screen-kind-field").hidden = !haMode();
    $("#screen-kind").value = haMode()?"c6":"simulator";
    $("#screen-kind").dispatchEvent(new Event("change"));
    let n=1; while(state.devices.some(d=>d.name==="PicPak "+n)) n++;
    $("#screen-name").value = "PicPak "+n;
    const choices=contentChoices(), examples=state.playlists.find(p=>p.name==="Examples");
    $("#first-content").innerHTML=options(choices, examples?"playlist:"+examples.id:choices[0][0]); $("#screen-status").textContent = "";
    const box = $("#screen-colors"); box.replaceChildren();
    Object.entries(HOUSINGS).forEach(([id, hs], i) => { const l = document.createElement("label"); l.className = "tg"; l.style.setProperty("--h", hs.h); l.innerHTML = `<input type="radio" name="case" value="${id}"${i === 0 ? " checked" : ""}><i></i>${hs.name}`; box.append(l); });
    showAddStep(0); $("#screen-dialog").showModal();
  }
  $$(".close-screen").forEach(el => el.addEventListener("click", () => $("#screen-dialog").close()));
  $("#screen-form").addEventListener("submit", async e => {
    e.preventDefault();
    if(addStep<3){showAddStep(addStep+1);return;}
    if($("#screen-next").disabled) return;
    $("#screen-next").disabled=true;
    try {
      const linked=addingC6(), first=assignmentFor($("#first-content").value);
      if(linked) $("#screen-status").textContent="Verifying the board…";
      const device=await api("devices",json("POST",{kind:linked?"c6":"simulator",discovery_token:nearbyChoice?.address,name:$("#screen-name").value.trim(),case_color:$('#screen-colors input:checked').value,
        assignment:first}));
      state.sel=new Set([device.id]); state.preview=null;
      await refresh("devices","playlists"); $("#screen-dialog").close();
      $(`[data-screen-id="${CSS.escape(device.id)}"]`)?.scrollIntoView({block:"nearest",inline:"nearest"});
      if (linked && first) {
        toast("Screen added. Sending the first image to the C6…");
        try { await api("devices/"+enc(device.id)+"/send-frame",{method:"POST"}); toast("First image confirmed by the C6."); }
        catch(error) { toast("Screen added. Retry the image from Manage. "+error.message); }
      } else toast("Screen added.");
    }
    catch (error) { $("#screen-status").textContent = error.message; }
    finally { $("#screen-next").disabled=false; }
  });
  $("#new-screen-defaults").onclick=async()=>{
    try {
      const defaults=await api("settings/new-screens");
      openManage({name:"New screen",settings:{...defaults,led:"on_press",night:null,quiet:{from:null,to:null}}},true);
    } catch(err){toast(err.message);}
  };
  $("#theme-toggle").addEventListener("click", () => { const dark = document.documentElement.dataset.theme !== "dark"; document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("picpak-theme", dark ? "dark" : "light"); });
  document.documentElement.dataset.theme = localStorage.getItem("picpak-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  $("#settings-toggle").addEventListener("click", () => $("#settings-dialog").showModal()); $$(".close-settings").forEach(el => el.addEventListener("click", () => $("#settings-dialog").close()));
  if (touchFirst()) $("#screens-lead").textContent = "Tap screens to select them. Selected screens show the preview straight away.";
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
  $$("dialog").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

  loadAll();
  setInterval(async () => { if (document.hidden) return; try { state.devices = await api("devices"); renderScreens(); } catch (_) { /* offline */ } }, 30000);
})();
