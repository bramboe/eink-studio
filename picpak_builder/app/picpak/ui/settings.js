import { $, $$, touchFirst, pointer, plural, state } from "./state.js";
import { api, toast } from "./api.js";
import { refresh, loadAll } from "./navigation.js";
import { renderScreens } from "./screens.js";
import { haMode } from "./library.js";
import { openManage } from "./manage-screen.js";

$("#new-screen-defaults").onclick=async()=>{
  try {
    const defaults=await api("settings/new-screens");
    openManage({name:"New screen",settings:{...defaults,led:"on_press",night:null,quiet:{from:null,to:null}}},true);
  } catch(err){toast(err.message);}
};
$("#theme-toggle").addEventListener("click", () => { const dark = document.documentElement.dataset.theme !== "dark"; document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("picpak-theme", dark ? "dark" : "light"); });
document.documentElement.dataset.theme = localStorage.getItem("picpak-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
$("#settings-toggle").addEventListener("click", () => $("#settings-dialog").showModal()); $$(".close-settings").forEach(el => el.addEventListener("click", () => $("#settings-dialog").close()));
function syncScreenHint() {
  $("#screens-lead").textContent = touchFirst() ? "Tap screens to select them." : "Click a screen to select it. Hold ⌘ or Ctrl to select more.";
}
document.addEventListener("pointerdown",e=>{pointer.last=e.pointerType;syncScreenHint();});
syncScreenHint();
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
$$("dialog:not(#manage-dialog)").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

export function start(){loadAll(); setTimeout(poll,delay); }
let delay = 30000;
async function poll() {
  try { if (!document.hidden) { state.devices=await api("devices"); renderScreens(); delay=30000; } }
  catch { delay=Math.min(300000,delay*2); }
  setTimeout(poll,delay);
}


export { addExamples };
