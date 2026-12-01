/* PicPak Builder. All requests use relative paths for Home Assistant ingress. */
(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const state = { devices: [], designs: [], playlists: [], rules: [], templates: [], selectedScreens: new Set(), selectedContent: null, activeLibrary: "items", info: null, edit: null, previewTimer: null };
  const COLORS = { black: "#15191d", white: "#fdfdfd", blue: "#2c68a7", red: "#c8474a" };
  const toast = (message) => { const el = $("#toast"); el.textContent = message; el.classList.add("visible"); clearTimeout(el._timer); el._timer = setTimeout(() => el.classList.remove("visible"), 3000); };
  const api = async (path, options = {}) => {
    const response = await fetch(`api/${path}`, options);
    if (!response.ok) { let detail = response.statusText; try { detail = (await response.json()).detail || detail; } catch (_) {} throw new Error(detail); }
    if (response.status === 204) return null;
    return response.headers.get("content-type")?.includes("application/json") ? response.json() : response;
  };
  const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const safe = (value) => String(value ?? "");
  const button = (label, action, cls = "quiet-button") => { const el = document.createElement("button"); el.type = "button"; el.className = cls; el.textContent = label; el.addEventListener("click", action); return el; };
  const setStatus = (text) => { $("#app-status").textContent = text; };

  function switchTab(id) {
    $$(".nav-tab").forEach(tab => { const active = tab.dataset.tab === id; tab.classList.toggle("is-active", active); tab.setAttribute("aria-selected", String(active)); });
    $$(".page").forEach(page => { const active = page.id === id; page.hidden = !active; page.classList.toggle("is-active", active); });
  }
  $$(".nav-tab").forEach(tab => tab.addEventListener("click", () => switchTab(tab.dataset.tab)));
  $$(".segment").forEach(tab => tab.addEventListener("click", () => { state.activeLibrary = tab.dataset.library; $$(".segment").forEach(item => { const active = item === tab; item.classList.toggle("is-active", active); item.setAttribute("aria-selected", String(active)); }); $("#library-items").hidden = state.activeLibrary !== "items"; $("#library-playlists").hidden = state.activeLibrary !== "playlists"; }));

  async function loadAll() {
    try {
      [state.info, state.devices, state.designs, state.playlists, state.rules, state.templates] = await Promise.all([
        api("info"), api("devices"), api("designs"), api("playlists"), api("rules"), api("templates")
      ]);
      setStatus(`${state.info.mode === "ha_app" ? "Home Assistant" : "Standalone"} · v${state.info.version}`);
      renderScreens(); renderItems(); renderPlaylists(); renderRules(); renderCreateTiles(); populateRuleForm(); updateSelection();
    } catch (error) { setStatus(`Could not connect · ${error.message}`); }
  }

  function renderScreens() {
    const list = $("#screen-list"), query = $("#screen-search").value.trim().toLowerCase(); list.replaceChildren();
    state.devices.filter(device => `${device.name} ${device.case_color}`.toLowerCase().includes(query)).forEach(device => {
      const card = document.createElement("article"); card.className = `screen-card case-${device.case_color}${state.selectedScreens.has(device.id) ? " is-selected" : ""}`; card.dataset.device = device.id;
      const check = document.createElement("input"); check.type = "checkbox"; check.checked = state.selectedScreens.has(device.id); check.setAttribute("aria-label", `Select ${device.name}`);
      const previewWrap = document.createElement("div"); previewWrap.className = "screen-panel";
      const img = document.createElement("img"); img.alt = device.current_item?.name ? `Displayed item: ${device.current_item.name}` : "Empty PicPak screen";
      const splitTargets = selectedDeviceOrder(); const splitPreview = state.previewSplit && state.selectedContent?.type === "photo" && splitTargets.length >= 2 && splitTargets.length <= 4;
      const splitIndex = splitTargets.indexOf(device.id);
      img.src = splitPreview && splitIndex >= 0 ? `api/designs/${state.selectedContent.id}/preview-slice?index=${splitIndex}&count=${splitTargets.length}` : `api/devices/${encodeURIComponent(device.id)}/preview?updated=${encodeURIComponent(device.updated_at || "")}`;
      img.onerror = () => { img.removeAttribute("src"); previewWrap.classList.add("is-empty"); };
      const empty = document.createElement("span"); empty.className = "empty-display"; empty.textContent = "PICPAK"; previewWrap.append(img, empty);
      const content = document.createElement("div"); content.className = "screen-card-copy"; const name = document.createElement("strong"); name.textContent = device.name;
      const details = document.createElement("span"); details.textContent = device.current_item?.name || "Ready for content"; content.append(name, details);
      const stateChip = document.createElement("span"); stateChip.className = "screen-status"; stateChip.textContent = device.assignment?.type === "playlist" ? "Playlist" : device.state === "displaying" ? "On screen" : "Ready";
      card.append(check, previewWrap, content, stateChip); list.append(card);
      const toggle = () => { if (state.selectedScreens.has(device.id)) state.selectedScreens.delete(device.id); else state.selectedScreens.add(device.id); check.checked = state.selectedScreens.has(device.id); card.classList.toggle("is-selected", check.checked); updateSelection(); };
      check.addEventListener("change", toggle); card.addEventListener("click", (event) => { if (event.target !== check) toggle(); });
    });
  }
  $("#screen-search").addEventListener("input", renderScreens);
  function updateSelection() {
    const n = state.selectedScreens.size; $("#selection-count").textContent = `${n} screen${n === 1 ? "" : "s"} selected`;
    const canSplit = state.selectedContent?.type === "photo" && n >= 2 && n <= 4;
    $("#split-option").hidden = !canSplit;
    if (!canSplit) { state.previewSplit = false; $("#split-photo").checked = false; }
    renderScreens();
    $("#selection-bar").classList.toggle("has-content", !!state.selectedContent);
    $("#selection-bar").querySelector("span").textContent = state.selectedContent ? `Ready to show “${state.selectedContent.name}”.` : "Choose content to preview it on your screens.";
    $("#put-on-screens").disabled = !n || !state.selectedContent;
  }
  function selectedDeviceOrder() { return state.devices.filter(device => state.selectedScreens.has(device.id)).map(device => device.id); }
  $("#split-photo").addEventListener("change", () => { state.previewSplit = $("#split-photo").checked; renderScreens(); });

  function renderItems() {
    const container = $("#library-items"); container.replaceChildren();
    if (!state.designs.length) { const empty = document.createElement("p"); empty.className = "empty-state"; empty.textContent = "Your library is empty. Upload a photo or create an item to get started."; container.append(empty); return; }
    state.designs.forEach(item => {
      const card = document.createElement("article"); card.className = `library-card${state.selectedContent?.id === item.id ? " is-picked" : ""}`;
      const img = document.createElement("img"); img.loading = "lazy"; img.src = `api/designs/${item.id}/preview`; img.alt = `${item.name} preview`;
      const title = document.createElement("strong"); title.textContent = item.name; const type = document.createElement("span"); type.className = "item-type"; type.textContent = item.type || "Photo";
      const pick = button(state.selectedContent?.id === item.id ? "Selected" : "Select", () => { state.selectedContent = item; renderItems(); updateSelection(); }, "small-button");
      const edit = button("Edit", () => openItemEditor(item), "text-button");
      const actions = document.createElement("div"); actions.className = "card-actions"; actions.append(pick, edit);
      const copy = document.createElement("div"); copy.className = "library-card-copy"; copy.append(title, type, actions); card.append(img, copy); container.append(card);
    });
  }

  const tileTypes = ["photo", "text", "agenda", "weekly_menu", "reminders", "sensor"];
  function renderCreateTiles() {
    const container = $("#create-tiles"); container.replaceChildren();
    const icons = { photo: "▧", text: "T", agenda: "▦", weekly_menu: "☷", reminders: "✓", sensor: "⌁" };
    const titles = { photo: "Photo", text: "Text", agenda: "Agenda", weekly_menu: "Weekly menu", reminders: "Reminders", sensor: "Sensor" };
    tileTypes.forEach(type => { const tile = button("", () => openItemEditor(null, type), "create-tile"); const glyph = document.createElement("span"); glyph.className = "tile-icon"; glyph.textContent = icons[type]; const label = document.createElement("strong"); label.textContent = titles[type]; const desc = document.createElement("small"); desc.textContent = type === "photo" ? "Dithered photo" : type === "sensor" || type === "agenda" || type === "reminders" ? "Home Assistant data" : "Design an item"; tile.append(glyph, label, desc); container.append(tile); });
  }

  function fieldsFor(type, values = {}) {
    const spec = state.templates.find(template => template.id === type); const wrap = $("#item-fields"); wrap.replaceChildren();
    if (!spec) return;
    spec.fields.forEach(field => {
      const label = document.createElement("label"); label.className = "field-label"; label.textContent = field.label;
      let input;
      if (field.multiline) { input = document.createElement("textarea"); input.rows = 3; }
      else if (["size", "alignment", "typeface", "colour_scheme", "header_colour", "show", "source", "highlight_today", "alert", "show_max"].includes(field.key)) {
        input = document.createElement("select"); const choices = { size: ["S", "M", "L", "XL"], alignment: ["left", "center", "right"], typeface: ["sans", "serif", "mono"], colour_scheme: ["black-white", "red-white", "white-black", "white-red", "black-yellow", "yellow-black"], header_colour: ["black", "red"], show: ["today", "3 days", "week"], source: ["manual", "Home Assistant todo", "Home Assistant calendar"], highlight_today: ["true", "false"], alert: ["false", "true"], show_max: ["3", "4", "5", "6", "7", "8"] }[field.key] || [safe(field.default)];
        choices.forEach(value => { const option = document.createElement("option"); option.value = value; option.textContent = value; input.append(option); });
      } else { input = document.createElement("input"); input.type = "text"; }
      input.name = field.key; input.value = values[field.key] ?? field.default ?? ""; label.append(input); wrap.append(label);
    });
  }
  function collectFields() { return Object.fromEntries($$("#item-fields [name]").map(input => [input.name, input.value])); }
  function openItemEditor(item = null, type = "photo") {
    state.edit = item; type = item?.template || (item?.type === "photo" ? "photo" : item?.type) || type;
    const spec = state.templates.find(template => template.id === type) || state.templates.find(template => template.type === type) || state.templates[0];
    if (!spec) return;
    $("#item-id").value = item?.id || ""; $("#item-name").value = item?.name || ""; $("#editor-kind").textContent = item ? "EDIT ITEM" : "NEW ITEM"; $("#editor-title").textContent = item ? "Edit item" : `Create ${spec.name.toLowerCase()}`;
    fieldsFor(spec.id, item?.config || item?.template_values || {});
    $("#photo-field").hidden = !spec.needs_image || !!item; $("#photo-adjust").hidden = !item || item.type !== "photo"; $("#original-toggle").hidden = !item || item.type !== "photo"; $("#show-original").checked = false;
    $("#live-options").hidden = !spec.live || state.info?.mode !== "ha_app"; $("#live-refresh").checked = !!item?.source_refresh?.enabled;
    $("#live-interval").value = String(item?.source_refresh?.interval_minutes || 60);
    const config = item?.config || item?.template_values || {};
    const liveEntity = item?.source_refresh?.calendar_entity || item?.source_refresh?.todo_entity || item?.source_refresh?.sensor_entity || item?.source_refresh?.weather_entity || (spec.id === "weekly_menu" ? config.calendar_entity_id || config.todo_entity_id : "") || "";
    $("#live-entity").value = liveEntity;
    const domain = liveDomainFor(spec.id);
    $("#live-entity").placeholder = `${domain}.example`;
    $("#live-refresh").disabled = domain === "manual";
    if ($("#live-refresh").disabled) $("#live-refresh").checked = false;
    $("#photo-brightness").value = item?.adjust?.brightness || 0; $("#photo-contrast").value = item?.adjust?.contrast || 0;
    $("#item-preview").src = item ? `api/designs/${item.id}/preview?t=${Date.now()}` : ""; $("#item-status").textContent = ""; $("#editor").showModal();
    if (!item && spec.id !== "photo") previewTemplate();
  }
  $("#close-editor").addEventListener("click", () => $("#editor").close());
  $("#item-photo").addEventListener("change", previewTemplate);
  $("#item-fields").addEventListener("input", () => { clearTimeout(state.previewTimer); state.previewTimer = setTimeout(previewTemplate, 300); });
  async function previewTemplate() {
    const type = state.edit?.template || state.templates.find(t => t.id === $("#editor-title").textContent.replace("Create ", ""))?.id;
    const currentType = state.edit?.template || (state.edit?.type === "photo" ? "photo" : null) || (state.templates.find(t => `Create ${t.name.toLowerCase()}` === $("#editor-title").textContent)?.id);
    const template = currentType || state.templates.find(t => t.id === "photo")?.id;
    if (!template || template === "photo" && !$("#item-photo").files[0]) return;
    const body = new FormData(); body.append("values", JSON.stringify(collectFields())); if ($("#item-photo").files[0]) body.append("file", $("#item-photo").files[0]);
    try { const response = await fetch(`api/templates/${template}/preview`, { method: "POST", body }); if (!response.ok) throw new Error((await response.json()).detail); $("#item-preview").src = URL.createObjectURL(await response.blob()); } catch (error) { $("#item-status").textContent = error.message; }
  }
  // Keep the selected template stable across input events.
  let editorTemplate = "photo";
  const originalOpen = openItemEditor;
  openItemEditor = function(item = null, type = "photo") { editorTemplate = item?.template || (item?.type === "photo" ? "photo" : item?.type) || type; originalOpen(item, type); };
  previewTemplate = async function() {
    if (state.edit) return;
    if (editorTemplate === "photo") {
      const file = $("#item-photo").files[0]; if (!file) return;
      const body = new FormData(); body.append("file", file);
      try { const response = await fetch("api/render/preview", { method: "POST", body }); if (!response.ok) throw new Error((await response.json()).detail); $("#item-preview").src = URL.createObjectURL(await response.blob()); } catch (error) { $("#item-status").textContent = error.message; }
      return;
    }
    const body = new FormData(); body.append("values", JSON.stringify(collectFields()));
    try { const response = await fetch(`api/templates/${editorTemplate}/preview`, { method: "POST", body }); if (!response.ok) throw new Error((await response.json()).detail); $("#item-preview").src = URL.createObjectURL(await response.blob()); } catch (error) { $("#item-status").textContent = error.message; }
  };
  $("#show-original").addEventListener("change", () => { if (state.edit) $("#item-preview").src = `api/designs/${state.edit.id}/${$("#show-original").checked ? "original" : "preview"}?t=${Date.now()}`; });
  ["#photo-brightness", "#photo-contrast"].forEach(selector => $(selector).addEventListener("input", () => { if (state.edit) api(`designs/${state.edit.id}`, json("PUT", { adjust: { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) } })).then(() => { $("#item-preview").src = `api/designs/${state.edit.id}/preview?t=${Date.now()}`; }).catch(error => toast(error.message)); }));
  $("#item-form").addEventListener("submit", async event => {
    event.preventDefault(); const name = $("#item-name").value.trim(); $("#item-status").textContent = "Saving…";
    try {
      let saved;
      if (state.edit) saved = await api(`designs/${state.edit.id}`, json("PUT", { name, config: collectFields(), adjust: { brightness: Number($("#photo-brightness").value), contrast: Number($("#photo-contrast").value) }, source_refresh: liveRefreshConfig() }));
      else if (editorTemplate === "photo") { const body = new FormData(); body.append("name", name); body.append("file", $("#item-photo").files[0]); saved = await api("designs", { method: "POST", body }); }
      else { const body = new FormData(); body.append("name", name); body.append("template_id", editorTemplate); body.append("values", JSON.stringify(collectFields())); body.append("source_refresh", JSON.stringify(liveRefreshConfig())); saved = await api("designs/template", { method: "POST", body }); }
      state.designs = await api("designs"); state.selectedContent = saved; renderItems(); populateRuleForm(); updateSelection(); $("#editor").close(); toast("Item saved to your library.");
    } catch (error) { $("#item-status").textContent = error.message; }
  });
  function liveDomainFor(type) {
    if (type === "agenda" || type === "weather_calendar") return "calendar";
    if (type === "weekly_menu") return collectFields().source === "Home Assistant calendar" ? "calendar" : collectFields().source === "Home Assistant todo" ? "todo" : "manual";
    if (type === "reminders") return "todo";
    return "sensor";
  }
  $("#item-fields").addEventListener("change", event => {
    if (editorTemplate !== "weekly_menu" || event.target.name !== "source") return;
    const domain = liveDomainFor(editorTemplate); $("#live-entity").placeholder = domain === "manual" ? "Manual entry" : `${domain}.example`;
    $("#live-refresh").disabled = domain === "manual";
    if (domain === "manual") $("#live-refresh").checked = false;
    else { const key = domain === "calendar" ? "calendar_entity_id" : "todo_entity_id"; $("#live-entity").value = $(`#item-fields [name="${key}"]`)?.value || ""; }
  });
  function liveRefreshConfig() {
    if (!$("#live-refresh").checked) return { enabled: false };
    const entity = $("#live-entity").value.trim(); const domain = liveDomainFor(editorTemplate);
    if (domain === "manual") return { enabled: false };
    return { enabled: true, interval_minutes: Number($("#live-interval").value), [`${domain}_entity`]: entity };
  }

  $("#browse-upload").addEventListener("click", () => $("#quick-upload").click());
  $("#quick-upload").addEventListener("change", async event => { const file = event.target.files[0]; if (!file) return; try { const body = new FormData(); body.append("name", file.name.replace(/\.[^.]+$/, "")); body.append("file", file); const item = await api("designs", { method: "POST", body }); state.designs = await api("designs"); state.selectedContent = item; renderItems(); updateSelection(); toast("Photo added to your library. Select screens and put it on display when ready."); } catch (error) { toast(error.message); } event.target.value = ""; });
  $("#put-on-screens").addEventListener("click", async () => { const targets = selectedDeviceOrder(); if (!targets.length || !state.selectedContent) return; const assignment = state.selectedContent.kind === "playlist" ? { type: "playlist", playlist_id: state.selectedContent.id } : { type: "item", item_id: state.selectedContent.id }; if (state.previewSplit && assignment.type === "item") assignment.slice = { count: targets.length }; const body = { device_ids: targets, assignment }; try { await api("devices/assign", json("POST", body)); state.devices = await api("devices"); state.playlists = await api("playlists"); renderScreens(); renderPlaylists(); toast(state.previewSplit ? `Photo split across ${targets.length} screens.` : "Content assigned to selected screens."); state.previewSplit = false; $("#split-photo").checked = false; updateSelection(); } catch (error) { toast(error.message); } });

  function renderPlaylists() {
    const box = $("#library-playlists"); box.replaceChildren();
    if (!state.playlists.length) { const empty = document.createElement("p"); empty.className = "empty-state"; empty.textContent = "No playlists yet. Create one to rotate items on selected screens."; box.append(empty); return; }
    state.playlists.forEach(playlist => { const card = document.createElement("article"); card.className = "playlist-card"; const copy = document.createElement("div"); const name = document.createElement("strong"); name.textContent = playlist.name; const summary = document.createElement("p"); summary.className = "muted"; summary.textContent = `${playlist.design_ids.length} items · changes every ${Math.round(playlist.interval_seconds / 60)} min · ${(playlist.target_device_ids || []).length} screens${playlist.enabled ? "" : " · Paused"}`; copy.append(name, summary); const select = button(state.selectedContent?.kind === "playlist" && state.selectedContent.id === playlist.id ? "Selected" : "Select", () => { state.selectedContent = { ...playlist, kind: "playlist" }; renderPlaylists(); updateSelection(); }, "small-button"); const edit = button("Edit", () => openPlaylist(playlist), "text-button"); const pause = button(playlist.enabled ? "Pause" : "Resume", async () => { try { await api(`playlists/${playlist.id}`, json("PUT", { ...playlist, enabled: !playlist.enabled })); state.playlists = await api("playlists"); renderPlaylists(); } catch (error) { toast(error.message); } }, "text-button"); const del = button("Delete", () => deletePlaylist(playlist), "text-button"); const actions = document.createElement("div"); actions.append(select, edit, pause, del); card.append(copy, actions); box.append(card); });
  }
  function openPlaylist(playlist = null) {
    $("#playlist-id").value = playlist?.id || ""; $("#playlist-name").value = playlist?.name || ""; $("#playlist-interval").value = String(playlist?.interval_seconds || 3600); $("#playlist-quiet-start").value = playlist?.quiet_start || ""; $("#playlist-quiet-end").value = playlist?.quiet_end || ""; $("#playlist-title").textContent = playlist ? "Edit playlist" : "New playlist";
    const items = $("#playlist-items"); items.replaceChildren(); state.designs.forEach(item => { const label = document.createElement("label"); label.className = "playlist-item-option"; const input = document.createElement("input"); input.type = "checkbox"; input.value = item.id; input.checked = (playlist?.design_ids || []).includes(item.id); const title = document.createElement("span"); title.textContent = item.name; const move = document.createElement("span"); move.className = "move-controls"; [["↑", -1], ["↓", 1]].forEach(([glyph, delta]) => { const control = document.createElement("button"); control.type = "button"; control.textContent = glyph; control.setAttribute("aria-label", `${delta < 0 ? "Move up" : "Move down"} ${item.name}`); control.addEventListener("click", event => { event.preventDefault(); const options = $$(".playlist-item-option", items); const index = options.indexOf(label); const other = options[index + delta]; if (!other) return; if (delta < 0) items.insertBefore(label, other); else items.insertBefore(other, label); }); move.append(control); }); label.append(input, title, move); items.append(label); });
    const targets = $("#playlist-targets"); targets.replaceChildren(); state.devices.forEach(device => { const label = document.createElement("label"); const input = document.createElement("input"); input.type = "checkbox"; input.value = device.id; input.checked = (playlist?.target_device_ids || []).includes(device.id); label.append(input, document.createTextNode(device.name)); targets.append(label); }); $("#playlist-status").textContent = ""; $("#playlist-dialog").showModal();
  }
  $("#new-playlist").addEventListener("click", () => openPlaylist()); $$(".close-playlist").forEach(el => el.addEventListener("click", () => $("#playlist-dialog").close()));
  $("#playlist-form").addEventListener("submit", async event => { event.preventDefault(); const body = { name: $("#playlist-name").value.trim(), interval_seconds: Number($("#playlist-interval").value), design_ids: $$("#playlist-items input:checked").map(i => i.value), target_device_ids: $$("#playlist-targets input:checked").map(i => i.value), quiet_start: $("#playlist-quiet-start").value || null, quiet_end: $("#playlist-quiet-end").value || null, enabled: true }; const id = $("#playlist-id").value; try { await api(`playlists${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); state.playlists = await api("playlists"); renderPlaylists(); $("#playlist-dialog").close(); toast("Playlist saved."); } catch (error) { $("#playlist-status").textContent = error.message; } });
  async function deletePlaylist(playlist) { if (!confirm(`Delete playlist “${playlist.name}”?`)) return; try { await api(`playlists/${playlist.id}`, { method: "DELETE" }); state.playlists = await api("playlists"); renderPlaylists(); } catch (error) { toast(error.message); } }

  function populateRuleForm() {
    const select = $("#rule-item"); select.replaceChildren(); state.designs.forEach(item => { const option = document.createElement("option"); option.value = item.id; option.textContent = item.name; select.append(option); });
    const targets = $("#rule-targets"); targets.replaceChildren(); state.devices.forEach(device => { const label = document.createElement("label"); const input = document.createElement("input"); input.type = "checkbox"; input.value = device.id; label.append(input, document.createTextNode(device.name)); targets.append(label); });
    const trigger = $("#rule-trigger-type").value; const fields = $("#rule-trigger-fields"); fields.replaceChildren();
    const untilChange = $("#rule-duration").querySelector('option[value="until_change"]'); untilChange.disabled = trigger === "time"; if (trigger === "time" && $("#rule-duration").value === "until_change") $("#rule-duration").value = "600";
    if (trigger === "time") { const label = document.createElement("label"); label.textContent = "Time"; const input = document.createElement("input"); input.type = "time"; input.id = "rule-at"; input.required = true; label.append(input); fields.append(label); }
    else { const label = document.createElement("label"); label.textContent = "Home Assistant entity"; const input = document.createElement("input"); input.id = "rule-entity"; input.placeholder = "binary_sensor.front_door"; input.required = true; label.append(input); const stateLabel = document.createElement("label"); stateLabel.textContent = "When state becomes"; const stateInput = document.createElement("input"); stateInput.id = "rule-to-state"; stateInput.placeholder = "on"; stateInput.required = true; stateLabel.append(stateInput); fields.append(label, stateLabel); }
  }
  $("#rule-trigger-type").addEventListener("change", populateRuleForm);
  function openRule(rule = null) { $("#rule-id").value = rule?.id || ""; $("#rule-name").value = rule?.name || ""; $("#rule-trigger-type").value = rule?.trigger?.type || "state"; $("#rule-duration").value = String(rule?.duration || 600); $("#rule-quiet-start").value = rule?.quiet_start || ""; $("#rule-quiet-end").value = rule?.quiet_end || ""; $("#rule-editor-title").textContent = rule ? "Edit rule" : "New rule"; populateRuleForm(); if (rule?.trigger?.type === "time") $("#rule-at").value = rule.trigger.at; else if (rule) { $("#rule-entity").value = rule.trigger.entity_id; $("#rule-to-state").value = rule.trigger.to_state; } $("#rule-item").value = rule?.design_id || ""; $$("#rule-targets input").forEach(input => input.checked = rule ? rule.target_device_ids.includes(input.value) : input.value === "simulator"); $("#rule-save-status").textContent = ""; $("#rule-editor").hidden = false; $("#rule-name").focus(); }
  $("#new-rule").addEventListener("click", () => openRule()); $$(".close-rule").forEach(el => el.addEventListener("click", () => $("#rule-editor").hidden = true));
  $("#rule-form").addEventListener("submit", async event => { event.preventDefault(); const type = $("#rule-trigger-type").value; const trigger = type === "time" ? { type, at: $("#rule-at").value } : { type, entity_id: $("#rule-entity").value.trim(), to_state: $("#rule-to-state").value.trim() }; const body = { name: $("#rule-name").value.trim(), design_id: $("#rule-item").value, trigger, target_device_ids: $$("#rule-targets input:checked").map(input => input.value), duration: $("#rule-duration").value === "until_change" ? "until_change" : Number($("#rule-duration").value), quiet_start: $("#rule-quiet-start").value || null, quiet_end: $("#rule-quiet-end").value || null, enabled: true }; const id = $("#rule-id").value; try { await api(`rules${id ? `/${id}` : ""}`, json(id ? "PUT" : "POST", body)); state.rules = await api("rules"); renderRules(); $("#rule-editor").hidden = true; toast("Rule saved."); } catch (error) { $("#rule-save-status").textContent = error.message; } });
  function renderRules() { const list = $("#rule-list"); list.replaceChildren(); if (!state.rules.length) { const empty = document.createElement("div"); empty.className = "empty-state"; empty.textContent = "No rules yet. Add one to show an item when a time or Home Assistant state matches."; list.append(empty); return; } state.rules.forEach(rule => { const card = document.createElement("article"); card.className = "rule-card"; const copy = document.createElement("div"); const title = document.createElement("strong"); title.textContent = rule.name; const trigger = document.createElement("p"); trigger.className = "muted"; trigger.textContent = rule.trigger.type === "time" ? `Every day at ${rule.trigger.at}` : `${rule.trigger.entity_id} becomes ${rule.trigger.to_state}`; const meta = document.createElement("small"); meta.textContent = `Show ${state.designs.find(d => d.id === rule.design_id)?.name || "item"} · ${(rule.target_device_ids || []).length} screens`; copy.append(title, trigger, meta); const actions = document.createElement("div"); actions.className = "rule-actions"; actions.append(button("Test now", async () => { try { await api(`rules/${rule.id}/test`, { method: "POST" }); state.devices = await api("devices"); renderScreens(); toast("Rule tested on selected screens."); } catch (error) { toast(error.message); } }, "small-button"), button("Edit", () => openRule(rule), "text-button"), button("Delete", async () => { if (!confirm(`Delete rule “${rule.name}”?`)) return; try { await api(`rules/${rule.id}`, { method: "DELETE" }); state.rules = await api("rules"); renderRules(); } catch (error) { toast(error.message); } }, "text-button")); card.append(copy, actions); list.append(card); }); }

  $("#add-screen").addEventListener("click", async () => { const name = prompt("Screen name"); if (!name) return; const color = prompt("Case colour: black, white, blue, or red", "black"); try { await api("devices", json("POST", { name, case_color: color })); state.devices = await api("devices"); renderScreens(); } catch (error) { toast(error.message); } });
  $("#theme-toggle").addEventListener("click", () => { const dark = document.documentElement.dataset.theme !== "dark"; document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("picpak-theme", dark ? "dark" : "light"); });
  document.documentElement.dataset.theme = localStorage.getItem("picpak-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  $("#settings-toggle").addEventListener("click", () => $("#settings-dialog").showModal()); $$(".close-settings").forEach(el => el.addEventListener("click", () => $("#settings-dialog").close()));
  $("#settings-content").textContent = "Appearance is saved in this browser. Home Assistant credentials and source URLs remain in the private app data directory.";
  loadAll();
  setInterval(async () => { try { state.devices = await api("devices"); renderScreens(); } catch (_) {} }, 30000);
})();
