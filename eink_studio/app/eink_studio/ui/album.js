import { $, $$, state, setField, itemTrouble, ago, plural } from "./state.js";
import { api, json, toast } from "./api.js";
import { refresh } from "./navigation.js";
import { openPlace } from "./add-content.js";

/* An iCloud shared album as one photo item that moves on by itself. Adding it asks for the link and how it
   should change; after that it is an ordinary photo item, with these two choices in the editor. */
const dlg = $("#album-dialog");
const choices = where => ({ order: $(`#${where}-order`).value, interval_minutes: Number($(`#${where}-interval`).value) });

export function openAlbum() {
  $("#album-form").reset(); $$("select", dlg).forEach(s => s._syncSel?.());
  $("#album-status").textContent = ""; $("#album-go").disabled = false;
  dlg.showModal(); $("#album-link").focus();
}
$$("[data-album]").forEach(b => b.addEventListener("click", openAlbum));
$$("[data-album-close]").forEach(b => b.addEventListener("click", () => dlg.close()));
$("#album-form").addEventListener("submit", async e => {
  e.preventDefault();
  const go = $("#album-go"), status = $("#album-status");
  go.disabled = true; status.textContent = "Reading the album…";
  try {
    const saved = await api("albums", json("POST", { link: $("#album-link").value.trim(), name: $("#album-name").value.trim() || null, ...choices("album") }));
    await refresh("designs");
    const wanted = dlg.open; dlg.close();
    toast(`${plural(saved.album.count, "photo", "photos")} found in “${saved.album.title}”.`);
    if (wanted) openPlace(state.designs.find(d => d.id === saved.id) || saved);
  } catch (error) { status.textContent = error.message; }
  finally { go.disabled = false; }
});

/* ---------- in the editor ---------- */
export function showAlbum(item) {
  const box = $("#album-options"), album = item?.album; box.hidden = !album; if (!album) return;
  setField($("#item-album-order"), album.order); setField($("#item-album-interval"), String(album.interval_minutes));
  const trouble = itemTrouble(item);
  $("#item-album-hint").textContent = `${trouble ? `${trouble.reason} The last photo stays on the screen. ` : ""}${plural(album.count, "photo", "photos")} in “${album.title}”${!trouble && item.source_refreshed_at ? `, checked ${ago(item.source_refreshed_at)}` : ""}. Each new photo starts centred; passe-partout, brightness and contrast stay.`;
}
export const saveAlbum = item => item?.album ? api(`albums/${item.id}`, json("PUT", choices("item-album"))) : null;
/* `done(saved)` shows the item again in the editor. */
export function onNextPhoto(done) {
  $("#item-album-next").addEventListener("click", async e => {
    const item = state.edit, button = e.currentTarget; if (!item) return;
    button.disabled = true; $("#item-status").textContent = "Getting the next photo…";
    try {
      await saveAlbum(item);
      const saved = await api(`albums/${item.id}/next`, { method: "POST" });
      if (state.edit?.id === saved.id) { $("#item-status").textContent = saved.updated_at === item.updated_at ? "There is no other photo to show." : ""; done(saved); }
      refresh("designs", "devices").catch(() => {});
    } catch (error) { if (state.edit?.id === item.id) $("#item-status").textContent = error.message; }
    finally { button.disabled = false; }
  });
}
