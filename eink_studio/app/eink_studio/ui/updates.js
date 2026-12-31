import { state, $, plural } from "./state.js";
import { api, toast } from "./api.js";
import { refresh } from "./navigation.js";

/* Firmware over Wi-Fi for every frame at once. A frame that failed keeps its own "Try again", next to the reason. */
const names = list => new Intl.ListFormat("en").format(list.map(d => d.name));
const withUpdate = () => state.devices.filter(d => d.update && !d.removing);
/* The frame is fetching it now. The app hears of that at the visit that starts it, before the first part. */
export const isUpdating = u => u?.progress != null;
const startsLater = u => ["waiting", "installing"].includes(u.state) && !isUpdating(u); // "installing": it stopped halfway
/* Something can happen at any moment, so look more often. */
export const updatesGoOn = () => withUpdate().some(d => isUpdating(d.update) || startsLater(d.update) && !d.update.charge_first);
export const readyToUpdate = () => withUpdate().filter(d => d.update.how === "wifi" && !d.update.state && !d.update.charge_first);
export async function updateAll() {
  const { asked } = await api("firmware-updates", { method: "POST" });
  await refresh("devices");
  toast(asked.length ? `${plural(asked.length, "frame", "frames")} will update at the next check-in.` : "Every frame is already updating or up to date.");
}
export function renderUpdates() {
  const box = $("#frame-updates"), all = withUpdate(), ready = readyToUpdate();
  const pick = test => all.filter(d => d.update.how === "wifi" && test(d.update));
  const installing = pick(isUpdating), waiting = pick(u => startsLater(u) && !u.charge_first);
  const failed = pick(u => u.state === "failed"), charge = pick(u => u.charge_first && u.state !== "failed" && !isUpdating(u));
  const again = all.filter(d => d.update.how === "again");
  box.hidden = !all.length; if (!all.length) return;
  const lines = [
    ready.length && `Ready to update: ${names(ready)}.`,
    installing.length && `Installing now: ${names(installing)}. This takes a few minutes.`,
    waiting.length && `Starts at the next check-in: ${names(waiting)}. Tap the frame's button to start now.`,
    charge.length && `Charge to at least 40% first: ${names(charge)}.`,
    failed.length && `Not updated: ${names(failed)}. Open the screen to see why.`,
    again.length && `Needs one more installation by hand: ${names(again)}. Open the screen to see how.`,
  ].filter(Boolean);
  const text = [`Firmware ${all[0].update.version} is available.`, ...lines].join("\n"), p = box.querySelector("p");
  if (p.textContent !== text) p.textContent = text; // read out once per change
  const button = box.querySelector("button");
  button.hidden = !ready.length; button.textContent = ready.length > 1 ? `Update ${ready.length} frames` : "Update frame";
}
$("#frame-updates button").addEventListener("click", async e => {
  const button = e.currentTarget; button.disabled = true;
  try { await updateAll(); } catch (error) { toast(error.message); }
  button.disabled = false;
});
