import { $, $$, state, enc, esc } from "./state.js";
import { api, toast } from "./api.js";
import { openGroup } from "./groups.js";
import { refresh } from "./navigation.js";
import { haMode } from "./library.js";
import { isLater, later } from "./home.js";
import { bluetoothRunning, frameName, jobsOf, openScreenDialog, signal } from "./add-screen.js";

/* A new frame shows itself on Home and Screens, with a button that starts adding it right there.
   This only looks at what was heard already; nothing connects to a frame until you press the button. */
const EVERY = 10000;
const ABOUT = {
  wifi: row => ["Add", row.by_button ? "On your Wi-Fi. Add it here, or press the button on a frame you already have." : "On your Wi-Fi, not added yet"],
  studio: row => ["Set up", `Ready to connect to Wi-Fi · ${signal(row.rssi)}`],
  installing: row => ["View", row.job.state === "button" ? "Hold its round button for about 3 seconds" : row.job.state === "waiting" ? "Waiting to be installed" : row.job.state === "sending" ? `Installing firmware · ${row.job.percent}%` : "Installing firmware…"],
};
const about = row => (ABOUT[row.kind] || (() => ["Add", `Found nearby · ${signal(row.rssi)}`]))(row);
// Firmware changes what a frame is, so one you put off comes back once it is ready for the next step.
const key = row => `nearby:${row.kind}:${row.address}`;
let drawn = "", looking = false;

function rowFor(row, rows) {
  const [label, text] = about(row), r = document.createElement("div");
  r.className = "flow-row";
  r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${esc(row.name)}</strong><small>${esc(text)}</small></div>
    ${row.job ? "" : `<button type="button" class="btn text" aria-label="Not now, ${esc(row.name)}">Not now</button>`}<button type="button" class="btn pri fr-add" aria-label="${label} ${esc(row.name)}">${label}</button>`;
  r.querySelector(".fr-add").onclick = () => openScreenDialog(row);
  const skip = r.querySelector(".text");
  if (skip) skip.onclick = () => { later(key(row)); draw(rows.filter(x => x !== row)); };
  return r;
}
// Two or more new frames are one message, with one button that goes through all of them.
function togetherRow(fresh, rows) {
  const r = document.createElement("div"), what = fresh.every(row => /^picpak-/.test(row.name)) ? "PicPaks" : "frames";
  r.className = "flow-row together";
  r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${fresh.length} ${what} found</strong><small>${esc(fresh.map(row => row.name).join(" · "))}</small></div>
    <div class="together-go"><button type="button" class="btn text" aria-label="Not now, ${fresh.length} ${what}">Not now</button><button type="button" class="btn pri fr-add">Start adding</button></div>`;
  r.querySelector(".fr-add").onclick = () => openScreenDialog({ several: true });
  r.querySelector(".text").onclick = () => { fresh.forEach(row => later(key(row))); draw(rows.filter(x => x.job)); };
  return r;
}
/* A frame that was added with the button of another one probably hangs next to it. The app cannot know that, nor which
   one is on the left, so it asks. The answer is kept with the screen: every phone in the house asks once. */
function neighbours() {
  return state.devices.flatMap(d => {
    const by = d.added_with && !d.group && !d.removing && state.devices.find(x => x.id === d.added_with);
    return by && !by.removing && !(by.group?.count >= 4) ? [{ d, by }] : [];
  });
}
function neighbourRow({ d, by }) {
  const r = document.createElement("div"), label = by.group ? "Add to group" : "Group them";
  r.className = "flow-row together";
  r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-split"/></svg></span><div class="fr-text"><strong>${esc(d.name)} is added</strong><small>${by.group ? `With the button of ${esc(by.name)}. Does it hang next to the group ${esc(by.group.name)}?` : `With the button of ${esc(by.name)}. Do they hang side by side? Then one photo can go over both.`}</small></div>
    <div class="together-go"><button type="button" class="btn text" aria-label="No, do not group ${esc(d.name)}">No</button><button type="button" class="btn pri fr-add" aria-label="${label}: ${esc(by.group?.name || by.name)} and ${esc(d.name)}">${label}</button></div>`;
  r.querySelector(".fr-add").onclick = () => {
    const members = by.group && state.devices.filter(x => x.group?.group === by.group.group);
    const dlg = by.group ? openGroup(by.group, members, { joins: d }) : openGroup(null, [], { pair: [by, d] });
    dlg.addEventListener("close", look);
  };
  const no = r.querySelector(".text");
  no.onclick = async () => {
    no.disabled = true;
    try { await api(`devices/${enc(d.id)}/group-offer`, { method: "DELETE" }); await refresh("devices"); look(); }
    catch (error) { toast(error.message); no.disabled = false; }
  };
  return r;
}
function draw(rows) {
  const fresh = rows.filter(row => !row.job), together = fresh.length > 1, beside = neighbours();
  const now = JSON.stringify([rows.map(row => together && !row.job ? row.name : [row.address, row.name, ...about(row)]), beside.map(({ d, by }) => [d.id, d.name, by.id, by.name, by.group])]);
  if (now === drawn) return; // keeps the focus on a button
  drawn = now;
  for (const box of $$(".nearby-found")) {
    box.hidden = !rows.length && !beside.length;
    box.replaceChildren(...beside.map(neighbourRow), ...rows.filter(row => row.job || !together).map(row => rowFor(row, rows)), ...(together ? [togetherRow(fresh, rows)] : []));
  }
}
let waiting = new Set(); // on the Wi-Fi and not added yet, at the last look
async function look() {
  if (looking || document.hidden || !["dash", "home"].includes(state.page) || $("dialog[open]")) return;
  looking = true;
  const [found, install] = await Promise.all([
    api("devices/discovered").catch(() => []), haMode() ? api("firmware/bluetooth").catch(() => null) : null,
  ]);
  looking = false;
  // One that no longer waits was added somewhere else, maybe with the button of a frame: show its screen right away.
  const still = new Set(found.filter(row => row.kind === "wifi" && !row.already_added).map(row => row.address));
  const gone = [...waiting].some(address => !still.has(address)); waiting = still;
  if (gone) await refresh("devices").catch(() => {});
  const jobs = jobsOf(install), running = jobs.filter(bluetoothRunning), busy = new Set(running.map(job => job.address));
  const rows = found.filter(row => !row.already_added && !busy.has(row.address) && !isLater(key(row)));
  rows.unshift(...running.map(job => ({ kind: "installing", address: job.address, name: frameName(job.address), job, several: jobs.length > 1 })));
  draw(rows);
}
export function startNearby() { look(); setInterval(look, EVERY); }
$("#screen-dialog").addEventListener("close", look);
document.addEventListener("visibilitychange", look);
