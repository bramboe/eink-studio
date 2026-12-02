import { $, state, esc, icon, plural, enc, HOUSINGS, setField, $$ } from "./state.js";
import { intervalLabel, designById, toast, api, json, playlistById } from "./api.js";
import { refresh, setView } from "./navigation.js";
import { playPlaylist, selectedOrder } from "./screens.js";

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
    c.querySelector(".a-play").onclick = () => { if (!state.sel.size) return toast("Tap screens first."); playPlaylist(pl, selectedOrder()); };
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
  setField($("#playlist-id"), pl?.id || ""); setField($("#playlist-name"), pl?.name || `Playlist ${state.playlists.length + 1}`); setField($("#playlist-interval"), String(pl?.interval_seconds || 3600));
  if (![...$("#playlist-interval").options].some(o => o.selected)) setField($("#playlist-interval"), "3600");
  setField($("#playlist-quiet-start"), pl?.quiet_start || ""); setField($("#playlist-quiet-end"), pl?.quiet_end || ""); $("#playlist-title").textContent = pl ? "Edit playlist" : "New playlist";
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

export { renderPlaylists, openPlaylist, screenToggles };
