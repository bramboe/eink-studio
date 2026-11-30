// PicPak Builder UI. Alle paden zijn relatief, zodat HA-ingress werkt.
(function () {
  const $ = (s) => document.querySelector(s);
  let designCache = [];

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => {
        const on = t === tab;
        t.classList.toggle("active", on);
        t.setAttribute("aria-selected", String(on));
      });
      document.querySelectorAll(".panel").forEach((p) => {
        p.hidden = p.id !== tab.dataset.tab;
      });
    });
  });

  const STATUS = {
    disabled: "Integration installation is disabled in the app options.",
    unavailable: "Home Assistant config directory is unavailable (standalone mode).",
    up_to_date: "PicPak integration is up to date.",
    installed: "PicPak integration installed. Restart Home Assistant once.",
    updated: "PicPak integration updated. Restart Home Assistant once.",
    refused: "A different custom_components/picpak directory already exists; no files were changed.",
    error: "Could not install integration.",
  };

  fetch("api/info")
    .then((r) => r.json())
    .then((info) => {
      $("#meta").textContent = `v${info.version} · ${info.mode === "ha_app" ? "Home Assistant" : "standalone"}`;
      if (info.mode === "ha_app") {
        loadWeatherEntities();
        loadCalendarEntities();
      } else {
        $("#ha-source-status").textContent = "Home Assistant data sources are available when PicPak Builder runs as a Home Assistant app.";
      }
      const s = info.integration.status;
      if (info.mode === "ha_app" || s !== "unavailable") {
        $("#integration-card").innerHTML =
          `<strong>HA-integratie</strong><p class="muted"></p>`;
        $("#integration-card p").textContent =
          (STATUS[s] || s) + (info.integration.detail ? ` (${info.integration.detail})` : "");
      }
    })
    .catch(() => { $("#meta").textContent = "Core is unreachable"; });

  async function loadDevices() {
    const list = $("#devices");
    try {
      const response = await fetch("api/devices");
      if (!response.ok) throw new Error(response.statusText);
      const devices = await response.json();
      list.replaceChildren();
      devices.forEach((device) => {
        const card = document.createElement("article");
        card.className = "device-card";
        const heading = document.createElement("div");
        heading.className = "device-heading";
        const title = document.createElement("h2");
        title.textContent = device.name;
        const badge = document.createElement("span");
        badge.className = "badge";
        badge.textContent = device.state === "displaying" ? "Displaying simulated image" : "Simulator ready";
        heading.append(title, badge);
        const description = document.createElement("p");
        description.className = "muted";
        description.textContent = device.current_design
          ? `Showing: ${device.current_design.name}`
          : "No design sent yet.";
        card.append(heading, description);
        if (device.state === "displaying") {
          const preview = document.createElement("img");
          preview.className = "simulator-preview";
          preview.src = `api/devices/simulator/preview?t=${encodeURIComponent(device.updated_at || "")}`;
          preview.alt = `Current simulator display: ${device.current_design.name}`;
          card.append(preview);
        }
        const note = document.createElement("p");
        note.className = "muted small";
        note.textContent = "Software simulator; this is not a physical PicPak.";
        card.append(note);
        list.append(card);
      });
    } catch (error) {
      list.textContent = `Could not load devices: ${error.message}`;
    }
  }

  const drop = $("#drop");
  const input = $("#file");
  const saveButton = $("#save-design");
  let selectedFile = null;
  async function render(file) {
    if (!file) return;
    selectedFile = file;
    saveButton.disabled = false;
    $("#preview-caption").textContent = "Converting…";
    const body = new FormData();
    body.append("file", file);
    const t0 = performance.now();
    try {
      const r = await fetch("api/render/preview", { method: "POST", body });
      if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
      const url = URL.createObjectURL(await r.blob());
      $("#preview").src = url;
      $("#preview-caption").textContent =
        `${file.name} · 400 × 300 · omgezet in ${Math.round(performance.now() - t0)} ms`;
    } catch (e) {
      $("#preview-caption").textContent = `Failed: ${e.message}`;
    }
  }
  input.addEventListener("change", () => render(input.files[0]));
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => render(e.dataTransfer.files[0]));

  const templateSelect = $("#template-select");
  const templateFile = $("#template-file");
  let templates = [];
  let templatePreviewUrl = null;

  function selectedTemplate() {
    return templates.find((item) => item.id === templateSelect.value);
  }

  function renderTemplateFields() {
    const spec = selectedTemplate();
    const fields = $("#template-fields");
    fields.replaceChildren();
    $("#template-file-row").hidden = !spec?.needs_image;
    $("#ha-source").hidden = spec?.id !== "weather_calendar";
    $("#ics-source").hidden = spec?.id !== "weather_calendar";
    $("#source-refresh").hidden = spec?.id !== "weather_calendar";
    if (!spec) return;
    spec.fields.forEach((field) => {
      const label = document.createElement("label");
      label.htmlFor = `template-field-${field.key}`;
      label.textContent = field.label;
      const input = field.multiline ? document.createElement("textarea") : document.createElement("input");
      input.id = `template-field-${field.key}`;
      input.dataset.templateKey = field.key;
      input.value = field.default || "";
      if (field.multiline) input.rows = 3;
      fields.append(label, input);
    });
    $("#template-preview-caption").textContent = `${spec.name} · create a preview to see it`;
  }

  async function loadEntityOptions(domain, select) {
    const response = await fetch(`api/home-assistant/entities?domain=${encodeURIComponent(domain)}`);
    if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
    const entities = await response.json();
    select.replaceChildren();
    entities.forEach((entity) => {
      const option = document.createElement("option");
      option.value = entity.entity_id;
      option.textContent = `${entity.name} (${entity.entity_id})`;
      option.dataset.state = entity.state || "";
      option.dataset.attributes = JSON.stringify(entity.attributes || {});
      select.append(option);
    });
    if (!entities.length) select.add(new Option("No entities found", ""));
    return entities;
  }

  function setTemplateField(key, value) {
    const field = $(`#template-fields [data-template-key="${CSS.escape(key)}"]`);
    if (field) field.value = value == null ? "" : String(value);
  }

  function agendaLines(events) {
    return events.slice(0, 4).map((event) => {
      const start = event.start?.dateTime || event.start?.date || "";
      const parsed = start.includes("T") ? new Date(start) : new Date(`${start}T12:00:00`);
      const time = start.includes("T")
        ? parsed.toLocaleString("nl-NL", { weekday: "short", hour: "2-digit", minute: "2-digit" })
        : parsed.toLocaleDateString("nl-NL", { weekday: "short", day: "2-digit", month: "2-digit" });
      return `${time}  ${event.summary || "Afspraak"}`;
    });
  }

  async function loadWeatherEntities() {
    try {
      await loadEntityOptions("weather", $("#weather-entity"));
    } catch (error) {
      $("#ha-source-status").textContent = `Could not load weather entities: ${error.message}`;
    }
  }

  async function loadCalendarEntities() {
    try {
      await loadEntityOptions("calendar", $("#calendar-entity"));
    } catch (error) {
      $("#ha-source-status").textContent = `Could not load calendars: ${error.message}`;
    }
  }

  $("#load-weather").addEventListener("click", async () => {
    const option = $("#weather-entity").selectedOptions[0];
    if (!option || !option.value) return;
    const attributes = JSON.parse(option.dataset.attributes || "{}");
    const unit = attributes.temperature_unit || attributes.unit_of_measurement || "°C";
    setTemplateField("location", attributes.friendly_name || option.textContent.split(" (")[0]);
    setTemplateField("temperature", attributes.temperature == null ? option.dataset.state : `${attributes.temperature} ${unit}`);
    setTemplateField("condition", option.dataset.state || "Onbekend");
    $("#ha-source-status").textContent = `Fetched weather from ${option.value}.`;
  });

  $("#load-calendar").addEventListener("click", async () => {
    const entityId = $("#calendar-entity").value;
    if (!entityId) return;
    try {
      const response = await fetch(`api/home-assistant/calendars/${encodeURIComponent(entityId)}/events?days=3`);
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      const events = await response.json();
      const lines = agendaLines(events);
      setTemplateField("events", lines.join("\n") || "No events");
      $("#ha-source-status").textContent = `Fetched ${lines.length} event(s) from ${entityId}.`;
    } catch (error) {
      $("#ha-source-status").textContent = `Could not fetch calendar: ${error.message}`;
    }
  });

  async function loadIcsEvents() {
    try {
      const response = await fetch("api/sources/ics/events?days=3");
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      const events = await response.json();
      const lines = agendaLines(events);
      setTemplateField("events", lines.join("\n") || "No events");
      $("#ics-status").textContent = `Fetched ${lines.length} event(s) from the ICS feed.`;
    } catch (error) {
      $("#ics-status").textContent = `Could not fetch ICS feed: ${error.message}`;
    }
  }

  async function loadIcsStatus() {
    try {
      const response = await fetch("api/sources/ics/status");
      if (!response.ok) throw new Error(response.statusText);
      const status = await response.json();
      $("#ics-status").textContent = status.connected
        ? "ICS feed connected; enter a new URL to replace it."
        : "The feed URL is stored on the server only.";
    } catch (error) {
      $("#ics-status").textContent = `Could not load ICS status: ${error.message}`;
    }
  }

  $("#ics-connect").addEventListener("click", async () => {
    const url = $("#ics-url").value.trim();
    if (!url) {
      $("#ics-status").textContent = "Enter the ICS feed URL.";
      return;
    }
    $("#ics-connect").disabled = true;
    $("#ics-status").textContent = "Checking ICS feed…";
    try {
      const response = await fetch("api/sources/ics/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      $("#ics-url").value = "";
      await loadIcsEvents();
    } catch (error) {
      $("#ics-status").textContent = `Could not connect ICS feed: ${error.message}`;
    } finally {
      $("#ics-connect").disabled = false;
    }
  });
  $("#ics-refresh").addEventListener("click", loadIcsEvents);
  $("#ics-disconnect").addEventListener("click", async () => {
    try {
      const response = await fetch("api/sources/ics", { method: "DELETE" });
      if (!response.ok) throw new Error(response.statusText);
      $("#ics-status").textContent = "ICS feed disconnected.";
      $("#template-status").textContent = "";
    } catch (error) {
      $("#ics-status").textContent = `Could not disconnect: ${error.message}`;
    }
  });

  function templateValues() {
    return Object.fromEntries(
      [...$("#template-fields").querySelectorAll("[data-template-key]")]
        .map((field) => [field.dataset.templateKey, field.value]),
    );
  }

  async function loadTemplates() {
    try {
      const response = await fetch("api/templates");
      if (!response.ok) throw new Error(response.statusText);
      templates = await response.json();
      templateSelect.replaceChildren();
      templates.forEach((spec) => {
        const option = document.createElement("option");
        option.value = spec.id;
        option.textContent = spec.name;
        templateSelect.append(option);
      });
      renderTemplateFields();
    } catch (error) {
      $("#template-status").textContent = `Could not load templates: ${error.message}`;
    }
  }

  templateSelect.addEventListener("change", renderTemplateFields);
  $("#template-preview-button").addEventListener("click", async () => {
    const spec = selectedTemplate();
    if (!spec) return;
    if (spec.needs_image && !templateFile.files[0]) {
      $("#template-status").textContent = "Choose an image for this template first.";
      return;
    }
    $("#template-status").textContent = "Creating preview…";
    const body = new FormData();
    body.append("values", JSON.stringify(templateValues()));
    if (templateFile.files[0]) body.append("file", templateFile.files[0]);
    try {
      const response = await fetch(`api/templates/${spec.id}/preview`, { method: "POST", body });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      if (templatePreviewUrl) URL.revokeObjectURL(templatePreviewUrl);
      templatePreviewUrl = URL.createObjectURL(await response.blob());
      $("#template-preview").src = templatePreviewUrl;
      $("#template-preview-caption").textContent = `${spec.name} · 400 × 300 · BWRY`;
      $("#template-status").textContent = "Preview ready.";
    } catch (error) {
      $("#template-status").textContent = `Preview failed: ${error.message}`;
    }
  });

  const folderInput = $("#folder-files");
  const importFolderButton = $("#import-folder");
  folderInput.addEventListener("change", () => {
    const count = folderInput.files.length;
    importFolderButton.disabled = count === 0 || count > 50;
    $("#folder-status").textContent = count > 50
      ? "Select up to 50 files."
      : count ? `${count} file(s) selected.` : "";
  });
  importFolderButton.addEventListener("click", async () => {
    if (!folderInput.files.length) return;
    const body = new FormData();
    [...folderInput.files].forEach((file) => body.append("files", file, file.webkitRelativePath || file.name));
    importFolderButton.disabled = true;
    $("#folder-status").textContent = "Importing folder…";
    try {
      const response = await fetch("api/designs/import-folder", { method: "POST", body });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      const result = await response.json();
      $("#folder-status").textContent = `Imported ${result.imported.length} image(s); skipped ${result.rejected.length}.`;
      folderInput.value = "";
      await refreshDesignSchedule();
    } catch (error) {
      $("#folder-status").textContent = `Import failed: ${error.message}`;
    } finally {
      importFolderButton.disabled = false;
    }
  });

  async function loadImmichAssets() {
    const gallery = $("#immich-gallery");
    try {
      const response = await fetch("api/sources/immich/assets?limit=24");
      if (!response.ok) {
        const detail = (await response.json()).detail || response.statusText;
        if (response.status === 409) {
          gallery.textContent = "Connect to Immich above to view photos.";
          return;
        }
        throw new Error(detail);
      }
      const assets = await response.json();
      gallery.replaceChildren();
      if (!assets.length) {
        gallery.textContent = "No photos found in Immich.";
        return;
      }
      assets.forEach((asset) => {
        const card = document.createElement("article");
        card.className = "immich-card";
        const image = document.createElement("img");
        image.src = `api/sources/immich/assets/${encodeURIComponent(asset.id)}/thumbnail`;
        image.alt = asset.name;
        image.loading = "lazy";
        const name = document.createElement("p");
        name.textContent = asset.name;
        const importButton = document.createElement("button");
        importButton.type = "button";
        importButton.textContent = "Import design";
        importButton.addEventListener("click", async () => {
          importButton.disabled = true;
          try {
            const result = await fetch(`api/designs/immich/${encodeURIComponent(asset.id)}`, { method: "POST" });
            if (!result.ok) throw new Error((await result.json()).detail || result.statusText);
            $("#immich-status").textContent = `Imported photo: ${asset.name}`;
            await refreshDesignSchedule();
          } catch (error) {
            $("#immich-status").textContent = `Import failed: ${error.message}`;
          } finally {
            importButton.disabled = false;
          }
        });
        card.append(image, name, importButton);
        gallery.append(card);
      });
    } catch (error) {
      gallery.textContent = `Could not load Immich photos: ${error.message}`;
    }
  }

  async function loadImmichStatus() {
    try {
      const response = await fetch("api/sources/immich/status");
      if (!response.ok) throw new Error(response.statusText);
      const status = await response.json();
      if (status.connected) {
        $("#immich-url").value = status.url;
        $("#immich-status").textContent = "Immich connected.";
        await loadImmichAssets();
      } else {
        $("#immich-gallery").textContent = "Connect to Immich above to view photos.";
      }
    } catch (error) {
      $("#immich-status").textContent = `Could not load Immich status: ${error.message}`;
    }
  }

  $("#immich-connect").addEventListener("click", async () => {
    const url = $("#immich-url").value.trim();
    const api_key = $("#immich-key").value;
    if (!url || !api_key) {
      $("#immich-status").textContent = "Enter the Immich server URL and API key.";
      return;
    }
    $("#immich-connect").disabled = true;
    $("#immich-status").textContent = "Checking connection…";
    try {
      const response = await fetch("api/sources/immich/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, api_key }),
      });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      const result = await response.json();
      $("#immich-url").value = result.url;
      $("#immich-key").value = "";
      $("#immich-status").textContent = "Connected; the key is stored locally.";
      await loadImmichAssets();
    } catch (error) {
      $("#immich-status").textContent = `Could not connect: ${error.message}`;
    } finally {
      $("#immich-connect").disabled = false;
    }
  });

  $("#template-save-button").addEventListener("click", async () => {
    const spec = selectedTemplate();
    const name = $("#template-name").value.trim();
    if (!spec || !name) {
      $("#template-status").textContent = "Choose a template and enter a design name.";
      return;
    }
    if (spec.needs_image && !templateFile.files[0]) {
      $("#template-status").textContent = "Choose an image for this template first.";
      return;
    }
    const body = new FormData();
    body.append("name", name);
    body.append("template_id", spec.id);
    body.append("values", JSON.stringify(templateValues()));
    body.append("source_refresh", JSON.stringify({
      enabled: $("#template-auto-refresh").checked,
      interval_minutes: Number($("#refresh-interval").value),
      weather_entity: $("#refresh-weather").checked ? $("#weather-entity").value : null,
      calendar_entity: $("#refresh-calendar").checked ? $("#calendar-entity").value : null,
      ics: $("#refresh-ics").checked,
    }));
    if (templateFile.files[0]) body.append("file", templateFile.files[0]);
    $("#template-status").textContent = "Saving template…";
    try {
      const response = await fetch("api/designs/template", { method: "POST", body });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      $("#template-status").textContent = "Template design saved.";
      $("#template-name").value = "";
      await refreshDesignSchedule();
    } catch (error) {
      $("#template-status").textContent = `Could not save: ${error.message}`;
    }
  });

  async function loadDesigns() {
    const list = $("#design-list");
    try {
      const response = await fetch("api/designs");
      if (!response.ok) throw new Error(response.statusText);
      const designs = await response.json();
      designCache = designs;
      list.replaceChildren();
      if (!designs.length) {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "No designs saved yet.";
        list.append(empty);
        return;
      }
      designs.forEach((design) => {
        const card = document.createElement("article");
        card.className = "design-card";
        const image = document.createElement("img");
        image.src = `api/designs/${design.id}/preview`;
        image.alt = `Paneelvoorbeeld: ${design.name}`;
        image.width = 200;
        image.height = 150;
        const title = document.createElement("strong");
        title.textContent = design.name;
        const details = document.createElement("p");
        details.className = "muted";
        details.textContent = `${design.width} × ${design.height} · ${design.frame_bytes} bytes`;
        const refreshInfo = design.source_refresh?.enabled
          ? document.createElement("p")
          : null;
        if (refreshInfo) {
          refreshInfo.className = design.source_refresh_error ? "muted small error" : "muted small";
          refreshInfo.textContent = design.source_refresh_error
            ? `Automatic refresh: last attempt failed · every ${design.source_refresh.interval_minutes} min`
            : `Automatic refresh: every ${design.source_refresh.interval_minutes} min`;
        }
        const identifier = document.createElement("code");
        identifier.className = "design-id";
        identifier.textContent = `ID: ${design.id}`;
        const actions = document.createElement("div");
        actions.className = "design-actions";
        const show = document.createElement("button");
        show.type = "button";
        show.textContent = "Show on simulator";
        show.addEventListener("click", async () => {
          show.disabled = true;
          try {
            const result = await fetch("api/devices/simulator/show", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ design_id: design.id }),
            });
            if (!result.ok) throw new Error((await result.json()).detail || result.statusText);
            await loadDevices();
            document.querySelector('[data-tab="devices"]').click();
          } catch (error) {
            show.textContent = `Failed: ${error.message}`;
            show.disabled = false;
          }
        });
        const download = document.createElement("a");
        download.href = `api/designs/${design.id}/frame`;
        download.textContent = "Download .bin";
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          const result = await fetch(`api/designs/${design.id}`, { method: "DELETE" });
          if (result.ok) refreshDesignSchedule();
        });
        actions.append(show, download, remove);
        card.append(image, title, details);
        if (refreshInfo) card.append(refreshInfo);
        card.append(identifier, actions);
        list.append(card);
      });
    } catch (error) {
      list.textContent = `Could not load designs: ${error.message}`;
    }
  }

  saveButton.addEventListener("click", async () => {
    const name = $("#design-name").value.trim();
    if (!selectedFile || !name) {
      $("#save-status").textContent = "Choose an image and enter a name.";
      return;
    }
    saveButton.disabled = true;
    $("#save-status").textContent = "Saving design…";
    const body = new FormData();
    body.append("name", name);
    body.append("file", selectedFile);
    try {
      const response = await fetch("api/designs", { method: "POST", body });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      $("#save-status").textContent = "Design saved.";
      $("#design-name").value = "";
      await refreshDesignSchedule();
    } catch (error) {
      $("#save-status").textContent = `Could not save: ${error.message}`;
    } finally {
      saveButton.disabled = !selectedFile;
    }
  });

  function renderDesignOptions() {
    const checkboxList = $("#playlist-design-options");
    checkboxList.replaceChildren();
    const ruleSelect = $("#rule-design");
    ruleSelect.replaceChildren();
    designCache.forEach((design) => {
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = design.id;
      label.append(checkbox, document.createTextNode(` ${design.name}`));
      checkboxList.append(label);
      const option = document.createElement("option");
      option.value = design.id;
      option.textContent = design.name;
      ruleSelect.append(option);
    });
    if (!designCache.length) {
      checkboxList.textContent = "Save a design first.";
      ruleSelect.add(new Option("Save a design first", ""));
    }
  }

  async function loadPlaylists() {
    const list = $("#playlist-list");
    try {
      const response = await fetch("api/playlists");
      if (!response.ok) throw new Error(response.statusText);
      const playlists = await response.json();
      const active = playlists.find((playlist) => playlist.enabled);
      if (active) $("#playlist-interval").value = Math.max(1, Math.round(active.interval_seconds / 60));
      list.replaceChildren();
      if (!playlists.length) {
        list.textContent = "No playlists saved.";
        return;
      }
      playlists.forEach((playlist) => {
        const row = document.createElement("article");
        row.className = "schedule-card";
        const title = document.createElement("strong");
        title.textContent = `${playlist.name}${playlist.enabled ? " · active" : " · paused"}`;
        const detail = document.createElement("p");
        detail.className = "muted";
        detail.textContent = `${playlist.design_ids.length} design(s) · change every ${Math.round(playlist.interval_seconds / 60)} min` +
          (playlist.quiet_start && playlist.quiet_end ? ` · stil ${playlist.quiet_start}–${playlist.quiet_end}` : "");
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          await fetch(`api/playlists/${playlist.id}`, { method: "DELETE" });
          loadPlaylists();
        });
        row.append(title, detail, remove);
        list.append(row);
      });
      updateBatteryEstimate();
    } catch (error) {
      list.textContent = `Could not load playlists: ${error.message}`;
    }
  }

  async function loadRules() {
    const list = $("#rule-list");
    try {
      const response = await fetch("api/rules");
      if (!response.ok) throw new Error(response.statusText);
      const rules = await response.json();
      list.replaceChildren();
      if (!rules.length) {
        list.textContent = "No rules saved.";
        return;
      }
      rules.forEach((rule) => {
        const row = document.createElement("article");
        row.className = "schedule-card";
        const title = document.createElement("strong");
        title.textContent = rule.name;
        const trigger = rule.trigger.type === "time"
          ? `Om ${rule.trigger.at}`
          : `Als ${rule.trigger.entity_id} = ${rule.trigger.to_state}`;
        const design = designCache.find((item) => item.id === rule.design_id);
        const detail = document.createElement("p");
        detail.className = "muted";
        detail.textContent = `${trigger} → ${design?.name || "design deleted"}`;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "Delete";
        remove.addEventListener("click", async () => {
          await fetch(`api/rules/${rule.id}`, { method: "DELETE" });
          loadRules();
        });
        row.append(title, detail, remove);
        list.append(row);
      });
    } catch (error) {
      list.textContent = `Could not load rules: ${error.message}`;
    }
  }

  async function refreshDesignSchedule() {
    await loadDesigns();
    renderDesignOptions();
    await Promise.all([loadPlaylists(), loadRules()]);
  }

  let batteryProfileLoaded = false;
  async function updateBatteryEstimate() {
    if (!batteryProfileLoaded) return;
    const interval = Number($("#playlist-interval").value);
    if (!Number.isInteger(interval) || interval < 1 || interval > 10080) {
      $("#battery-estimate").textContent = "Enter a valid interval for the estimate.";
      return;
    }
    try {
      const response = await fetch(`api/power-estimate?interval_minutes=${interval}`);
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      const estimate = (await response.json()).estimate;
      $("#battery-estimate").textContent = `Estimated ${estimate.estimated_days} days (${estimate.estimated_hours} hours), averaging ${estimate.average_current_ma} mA with one refresh every ${interval} min.`;
    } catch (error) {
      $("#battery-estimate").textContent = `Estimate failed: ${error.message}`;
    }
  }

  async function loadBatteryProfile() {
    try {
      const response = await fetch("api/power-profile");
      if (!response.ok) throw new Error(response.statusText);
      const profile = (await response.json()).profile;
      batteryProfileLoaded = Boolean(profile);
      if (profile) {
        $("#battery-capacity").value = profile.capacity_mah;
        $("#battery-sleep").value = profile.sleep_current_ma;
        $("#battery-refresh").value = profile.refresh_charge_mah;
        $("#battery-reserve").value = profile.reserve_percent;
        $("#battery-status").textContent = "Measured profile loaded.";
        await updateBatteryEstimate();
      }
    } catch (error) {
      $("#battery-status").textContent = `Could not load battery profile: ${error.message}`;
    }
  }

  $("#battery-save").addEventListener("click", async () => {
    const payload = {
      capacity_mah: $("#battery-capacity").value,
      sleep_current_ma: $("#battery-sleep").value,
      refresh_charge_mah: $("#battery-refresh").value,
      reserve_percent: $("#battery-reserve").value,
    };
    try {
      const response = await fetch("api/power-profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      batteryProfileLoaded = true;
      $("#battery-status").textContent = "Measurements saved.";
      await updateBatteryEstimate();
    } catch (error) {
      $("#battery-status").textContent = `Could not save: ${error.message}`;
    }
  });
  $("#playlist-interval").addEventListener("input", updateBatteryEstimate);

  function renderRuleTriggerFields() {
    const fields = $("#rule-trigger-fields");
    fields.replaceChildren();
    if ($("#rule-trigger-type").value === "time") {
      const label = document.createElement("label");
      label.htmlFor = "rule-at";
      label.textContent = "Time";
      const input = document.createElement("input");
      input.id = "rule-at";
      input.type = "time";
      input.required = true;
      fields.append(label, input);
    } else {
      [["rule-entity-id", "HA entity", "sensor.example"], ["rule-to-state", "Target state", "on"]].forEach(([id, text, placeholder]) => {
        const label = document.createElement("label");
        label.htmlFor = id;
        label.textContent = text;
        const input = document.createElement("input");
        input.id = id;
        input.placeholder = placeholder;
        fields.append(label, input);
      });
    }
  }

  $("#rule-trigger-type").addEventListener("change", renderRuleTriggerFields);
  renderRuleTriggerFields();
  $("#save-playlist").addEventListener("click", async () => {
    const design_ids = [...$("#playlist-design-options").querySelectorAll("input:checked")].map((input) => input.value);
    const payload = {
      name: $("#playlist-name").value.trim(),
      design_ids,
      interval_seconds: Number($("#playlist-interval").value) * 60,
      quiet_start: $("#playlist-quiet-start").value || null,
      quiet_end: $("#playlist-quiet-end").value || null,
      enabled: true,
    };
    try {
      const response = await fetch("api/playlists", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      $("#playlist-status").textContent = "Playlist started on the simulator.";
      await loadPlaylists();
    } catch (error) {
      $("#playlist-status").textContent = `Could not save playlist: ${error.message}`;
    }
  });

  $("#save-rule").addEventListener("click", async () => {
    const type = $("#rule-trigger-type").value;
    const trigger = type === "time"
      ? { type, at: $("#rule-at").value }
      : { type, entity_id: $("#rule-entity-id").value.trim(), to_state: $("#rule-to-state").value.trim() };
    const payload = {
      name: $("#rule-name").value.trim(),
      design_id: $("#rule-design").value,
      trigger,
      quiet_start: $("#rule-quiet-start").value || null,
      quiet_end: $("#rule-quiet-end").value || null,
      enabled: true,
    };
    try {
      const response = await fetch("api/rules", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
      $("#rule-status").textContent = "Rule saved.";
      await loadRules();
    } catch (error) {
      $("#rule-status").textContent = `Could not save rule: ${error.message}`;
    }
  });
  loadDevices();
  loadTemplates();
  loadIcsStatus();
  loadBatteryProfile();
  loadImmichStatus();
  refreshDesignSchedule();
})();
