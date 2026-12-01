/* PicPak Builder UI. All requests use relative paths so Home Assistant ingress works.
   Layout and interaction follow design/ui-redesign/demo.html. */
(() => {
  "use strict";
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const icon = id => `<svg class="i"><use href="#i-${id}"/></svg>`;
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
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
    agenda: { label: "Agenda", plural: "Agendas", icon: "cal", sub: "Live from HA" },
    weather_calendar: { label: "Weather and calendar", plural: "Weather and calendar", icon: "cal" },
    weekly_menu: { label: "Weekly menu", plural: "Weekly menus", icon: "food", sub: "What we eat" },
    reminders: { label: "Reminders", plural: "Reminders", icon: "checks", sub: "Lists" },
    sensor: { label: "Sensor", plural: "Sensors", icon: "gauge", sub: "Value from HA" },
    energy: { label: "Energy", plural: "Energy", icon: "gauge" },
    notification: { label: "Notification", plural: "Notifications", icon: "bell" },
  };
  const TILE_TYPES = ["text", "agenda", "weekly_menu", "reminders", "sensor"];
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
    $$(".seg button").forEach(b => { const on = b.dataset.view === view; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); });
    $("#view-items").hidden = view !== "items"; $("#view-playlists").hidden = view !== "playlists";
  }
  $$(".seg button").forEach(b => b.addEventListener("click", () => setView(b.dataset.view)));
  $("#search").addEventListener("input", () => { renderGallery(); renderPlaylists(); });

  async function loadAll() {
    try {
      [state.info, state.devices, state.designs, state.playlists, state.rules, state.templates] = await Promise.all([
        api("info"), api("devices"), api("designs"), api("playlists"), api("rules"), api("templates"),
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
  function screenView(device) {
    const a = device.assignment || null;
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
        <div class="label"><span class="nm">${esc(device.name)}</span><span class="sub">${hs.name}</span><span class="tags">${view.tags}</span></div></div>`;
      const panel = el.querySelector(".panel");
      if (view.src) {
        const img = document.createElement("img"); img.alt = ""; img.src = view.src; img.onload = () => panel.classList.add("has-image"); img.onerror = () => img.remove(); panel.prepend(img);
        if (lastKey[device.id] !== undefined && lastKey[device.id] !== view.key) requestAnimationFrame(() => panel.classList.add("refresh"));
      }
      lastKey[device.id] = view.key;
      el.onclick = () => { if (selected) state.sel.delete(device.id); else state.sel.add(device.id); if (!state.sel.size) state.preview = null; renderScreens(); renderSelbar(); renderGallery(); };
      list.append(el);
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
      const els = [...list.querySelectorAll(".device,.add-screen")], max = row() ? list.scrollWidth - list.clientWidth : list.scrollHeight - list.clientHeight;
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
        (n ? `<button class="btn tint" id="sel-play" type="button" aria-haspopup="menu" aria-expanded="false">${icon("play")}Play playlist${icon("chev")}</button><button class="btn text" id="sel-clear" type="button">Clear</button>` : '<span class="muted">Tap screens on the left to show something.</span>');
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
  function renderTiles() {
    const box = $("#create-tiles"); box.replaceChildren();
    TILE_TYPES.filter(t => state.templates.some(s => s.id === t)).forEach(t => {
      const info = typeInfo(t), b = document.createElement("button"); b.type = "button"; b.className = "tile";
      b.innerHTML = `<span class="ic">${icon(info.icon)}</span>${esc(info.label)}<small>${esc(info.sub || "")}</small>`; b.onclick = () => openItemEditor(null, t); box.append(b);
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
    if (!shown.length) { g.innerHTML = `<div class="card empty-card">${q ? `Nothing found for “${esc(q)}”.` : "Your library is empty. Upload a photo or create something above."}</div>`; return; }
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
      const sp = c.querySelector(".a-split"); if (sp) sp.onclick = () => { if (state.sel.size < 2 || state.sel.size > 4) return toast("Tap two to four screens on the left to split a photo."); state.preview = { item: it, split: true }; renderAll(); };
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

  /* ---------- item editor ---------- */
  const CHOICES = { size: ["S", "M", "L", "XL"], alignment: ["left", "center", "right"], typeface: ["sans", "serif", "mono"], colour_scheme: ["black-white", "red-white", "white-black", "white-red", "black-yellow", "yellow-black"], header_colour: ["black", "red"], show: ["today", "3 days", "week"], source: ["manual", "Home Assistant todo", "Home Assistant calendar"], highlight_today: ["true", "false"], alert: ["false", "true"], show_max: ["3", "4", "5", "6", "7", "8"] };
  const prettyChoice = v => v === "true" ? "Yes" : v === "false" ? "No" : (v.charAt(0).toUpperCase() + v.slice(1)).replace(/-/g, " / ");
  function fieldsFor(templateId, values = {}) {
    const spec = state.templates.find(t => t.id === templateId), wrap = $("#item-fields"); wrap.replaceChildren(); if (!spec) return;
    spec.fields.forEach(field => {
      const label = document.createElement("label"); label.className = "fld"; const title = document.createElement("span"); title.className = "lbl"; title.textContent = field.label; label.append(title);
      let input;
      if (field.multiline) { input = document.createElement("textarea"); input.rows = 3; label.classList.add("wide"); }
      else if (CHOICES[field.key]) { input = document.createElement("select"); CHOICES[field.key].forEach(v => { const o = document.createElement("option"); o.value = v; o.textContent = prettyChoice(v); input.append(o); }); }
      else { input = document.createElement("input"); input.type = "text"; }
      input.className = "in"; input.name = field.key; input.value = values[field.key] ?? field.default ?? ""; label.append(input); wrap.append(label);
    });
  }
  const collectFields = () => Object.fromEntries($$("#item-fields [name]").map(i => [i.name, i.value]));
  function liveDomainFor(type) {
    if (type === "agenda" || type === "weather_calendar") return "calendar";
    if (type === "weekly_menu") { const s = collectFields().source; return s === "Home Assistant calendar" ? "calendar" : s === "Home Assistant todo" ? "todo" : "manual"; }
    if (type === "reminders") return "todo";
    return "sensor";
  }
  function syncLiveDomain() {
    const domain = liveDomainFor(state.editorTemplate); $("#live-entity").placeholder = domain === "manual" ? "Manual entry" : `${domain}.example`;
    $("#live-refresh").disabled = domain === "manual"; if (domain === "manual") $("#live-refresh").checked = false;
  }
  function openItemEditor(item = null, type = "photo") {
    state.edit = item; state.editorTemplate = item ? (item.template || (item.type === "photo" ? "photo" : item.type)) : type;
    const spec = state.templates.find(t => t.id === state.editorTemplate) || state.templates.find(t => t.type === state.editorTemplate);
    if (!spec) return toast("This item type is not available.");
    state.editorTemplate = spec.id;
    $("#item-id").value = item?.id || ""; $("#item-name").value = item?.name || ""; $("#editor-kind").textContent = item ? "EDIT ITEM" : "NEW ITEM";
    $("#editor-title").textContent = item ? item.name : `New ${spec.name.toLowerCase()}`;
    const config = item?.config || item?.template_values || {};
    fieldsFor(spec.id, config);
    const photo = spec.id === "photo";
    $("#photo-field").hidden = !spec.needs_image || !!item; $("#item-photo").value = "";
    $("#photo-adjust").hidden = !item || !photo; $("#original-toggle").hidden = !item || !photo; $("#show-original").checked = false;
    $("#live-options").hidden = !spec.live || state.info?.mode !== "ha_app"; $("#live-refresh").checked = !!item?.source_refresh?.enabled;
    $("#live-interval").value = String(item?.source_refresh?.interval_minutes || 60);
    const sr = item?.source_refresh || {};
    $("#live-entity").value = sr.calendar_entity || sr.todo_entity || sr.sensor_entity || sr.weather_entity || (spec.id === "weekly_menu" ? config.calendar_entity_id || config.todo_entity_id || "" : "");
    syncLiveDomain();
    $("#photo-brightness").value = item?.adjust?.brightness || 0; $("#photo-contrast").value = item?.adjust?.contrast || 0;
    const img = $("#item-preview"); if (item) img.src = `api/designs/${enc(item.id)}/preview?t=${Date.now()}`; else img.removeAttribute("src");
    $("#item-status").textContent = ""; $("#editor").showModal();
    if (!item && !photo) previewTemplate();
  }
  async function previewTemplate() {
    if (state.edit) return;
    const body = new FormData(); let path;
    if (state.editorTemplate === "photo") { const f = $("#item-photo").files[0]; if (!f) return; body.append("file", f); path = "api/render/preview"; }
    else { body.append("values", JSON.stringify(collectFields())); const f = $("#item-photo").files[0]; if (f) body.append("file", f); path = `api/templates/${state.editorTemplate}/preview`; }
    try { const r = await fetch(path, { method: "POST", body }); if (!r.ok) throw new Error((await r.json()).detail); $("#item-preview").src = URL.createObjectURL(await r.blob()); $("#item-status").textContent = ""; }
    catch (error) { $("#item-status").textContent = error.message; }
  }
  const closeEditor = () => $("#editor").close();
  $("#close-editor").addEventListener("click", closeEditor); $("#cancel-editor").addEventListener("click", closeEditor);
  $("#item-photo").addEventListener("change", () => { const f = $("#item-photo").files[0]; if (f && !$("#item-name").value) $("#item-name").value = f.name.replace(/\.[^.]+$/, "").slice(0, 80); previewTemplate(); });
  $("#item-fields").addEventListener("input", () => { clearTimeout(state.previewTimer); state.previewTimer = setTimeout(previewTemplate, 300); });
  $("#item-fields").addEventListener("change", e => {
    if (state.editorTemplate !== "weekly_menu" || e.target.name !== "source") return; syncLiveDomain();
    const domain = liveDomainFor("weekly_menu"); if (domain !== "manual") $("#live-entity").value = $(`#item-fields [name="${domain === "calendar" ? "calendar_entity_id" : "todo_entity_id"}"]`)?.value || "";
  });
  $("#show-original").addEventListener("change", () => { if (state.edit) $("#item-preview").src = `api/designs/${enc(state.edit.id)}/${$("#show-original").checked ? "original" : "preview"}?t=${Date.now()}`; });
  let adjustTimer = null;
  ["#photo-brightness", "#photo-contrast"].forEach(s => $(s).addEventListener("input", () => {
    if (!state.edit) return; clearTimeout(adjustTimer);
    adjustTimer = setTimeout(() => api(`designs/${state.edit.id}`, json("PUT", { adjust: { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) } }))
      .then(() => { $("#show-original").checked = false; $("#item-preview").src = `api/designs/${enc(state.edit.id)}/preview?t=${Date.now()}`; }).catch(error => toast(error.message)), 200);
  }));
  function liveRefreshConfig() {
    if (!$("#live-refresh").checked) return { enabled: false };
    const domain = liveDomainFor(state.editorTemplate); if (domain === "manual") return { enabled: false };
    return { enabled: true, interval_minutes: Number($("#live-interval").value), [`${domain}_entity`]: $("#live-entity").value.trim() };
  }
  $("#item-form").addEventListener("submit", async e => {
    e.preventDefault(); const name = $("#item-name").value.trim(); $("#item-status").textContent = "Saving…";
    try {
      let saved;
      if (state.edit) {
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
  function openScreenDialog() {
    $("#screen-name").value = ""; $("#screen-status").textContent = "";
    const box = $("#screen-colors"); box.replaceChildren();
    Object.entries(HOUSINGS).forEach(([id, hs], i) => { const l = document.createElement("label"); l.className = "tg"; l.style.setProperty("--h", hs.h); l.innerHTML = `<input type="radio" name="case" value="${id}"${i === 0 ? " checked" : ""}><i></i>${hs.name}`; box.append(l); });
    $("#screen-dialog").showModal(); $("#screen-name").focus();
  }
  $$(".close-screen").forEach(el => el.addEventListener("click", () => $("#screen-dialog").close()));
  $("#screen-form").addEventListener("submit", async e => {
    e.preventDefault();
    try { await api("devices", json("POST", { name: $("#screen-name").value.trim(), case_color: $('#screen-colors input:checked').value })); await refresh("devices"); $("#screen-dialog").close(); toast("Screen added."); }
    catch (error) { $("#screen-status").textContent = error.message; }
  });
  $("#theme-toggle").addEventListener("click", () => { const dark = document.documentElement.dataset.theme !== "dark"; document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("picpak-theme", dark ? "dark" : "light"); });
  document.documentElement.dataset.theme = localStorage.getItem("picpak-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  $("#settings-toggle").addEventListener("click", () => $("#settings-dialog").showModal()); $$(".close-settings").forEach(el => el.addEventListener("click", () => $("#settings-dialog").close()));
  $("#settings-content").textContent = "Light or dark is saved in this browser. Home Assistant credentials and source URLs stay in the private app data folder.";
  $$("dialog").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

  loadAll();
  setInterval(async () => { if (document.hidden) return; try { state.devices = await api("devices"); renderScreens(); } catch (_) { /* offline */ } }, 30000);
})();
