import { $, $$, state, esc } from "./state.js";
import { api } from "./api.js";
import { haMode } from "./library.js";
import { isLater, later } from "./home.js";
import { bluetoothRunning, jobsOf, openScreenDialog, signal } from "./add-screen.js";

/* A new frame shows itself on Home and Screens, with a button that starts adding it right there.
   This only looks at what was heard already; nothing connects to a frame until you press the button. */
const EVERY = 10000;
const ABOUT = {
  wifi: () => ["Add", "On your Wi-Fi, not added yet"],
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
  const r = document.createElement("div"), what = fresh.every(row => row.name.startsWith("PicPak")) ? "PicPaks" : "frames";
  r.className = "flow-row together";
  r.innerHTML = `<span class="fr-ic"><svg class="i"><use href="#i-show"/></svg></span><div class="fr-text"><strong>${fresh.length} ${what} found</strong><small>${esc(fresh.map(row => row.name.replace(/^PicPak /, "")).join(" · "))}</small></div>
    <div class="together-go"><button type="button" class="btn text" aria-label="Not now, ${fresh.length} ${what}">Not now</button><button type="button" class="btn pri fr-add">Start adding</button></div>`;
  r.querySelector(".fr-add").onclick = () => openScreenDialog({ several: true });
  r.querySelector(".text").onclick = () => { fresh.forEach(row => later(key(row))); draw(rows.filter(x => x.job)); };
  return r;
}
function draw(rows) {
  const fresh = rows.filter(row => !row.job), together = fresh.length > 1;
  const now = JSON.stringify(rows.map(row => together && !row.job ? row.name : [row.address, row.name, ...about(row)]));
  if (now === drawn) return; // keeps the focus on a button
  drawn = now;
  for (const box of $$(".nearby-found")) {
    box.hidden = !rows.length;
    box.replaceChildren(...rows.filter(row => row.job || !together).map(row => rowFor(row, rows)), ...(together ? [togetherRow(fresh, rows)] : []));
  }
}
async function look() {
  if (looking || document.hidden || !["dash", "home"].includes(state.page) || $("dialog[open]")) return;
  looking = true;
  const [found, install] = await Promise.all([
    api("devices/discovered").catch(() => []), haMode() ? api("firmware/bluetooth").catch(() => null) : null,
  ]);
  looking = false;
  const jobs = jobsOf(install), running = jobs.filter(bluetoothRunning), busy = new Set(running.map(job => job.address));
  const rows = found.filter(row => !row.already_added && !busy.has(row.address) && !isLater(key(row)));
  rows.unshift(...running.map(job => ({ kind: "installing", address: job.address, name: `PicPak ${job.address.slice(-5)}`, job, several: jobs.length > 1 })));
  draw(rows);
}
export function startNearby() { look(); setInterval(look, EVERY); }
$("#screen-dialog").addEventListener("close", look);
document.addEventListener("visibilitychange", look);
