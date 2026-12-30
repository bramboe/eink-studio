import { $, state, esc, icon, plural, enc, ago } from "./state.js";
import { api, toast, designById, playlistById } from "./api.js";
import { setPage, openSources } from "./navigation.js";
import { openPlaylist } from "./playlists.js";
import { openItemEditor } from "./editor.js";
import { openScreenPage } from "./screen-page.js";
import { later, isLater } from "./home.js";
import { actionLabels, gestureLabels } from "./screen-settings.js";

/* ---------- Insights: how much everything is used ----------
   The numbers come added up from the server (insights_report.py). A refresh counts when a frame took the picture. */

const CAUSES = [["playlist", "Playlist"], ["data", "New content"], ["rule", "Rule"], ["hand", "By hand or button"]];
const SOURCES = { obsidian: "Obsidian", ics: "Calendar feed", weather: "Weather", home_assistant: "Home Assistant", album: "iCloud albums" };
const FEW = 5;
const view = { days: 30, data: null, seq: 0, all: false, unused: null };

const num = n => Number(n).toLocaleString();
const times = n => n === 1 ? "once" : `${num(n)} times`;
const share = (part, of) => of ? Math.round(part / of * 100) : 0;
const listed = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
const screenName = id => state.devices.find(d => d.id === id)?.name;
const screenNames = ids => listed(ids.map(screenName).filter(Boolean));
const dayName = iso => new Date(`${iso}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
const sinceName = iso => new Date(iso).toLocaleDateString([], { day: "numeric", month: "long" });
function duration(seconds) {
  const hours = seconds / 3600;
  if (hours >= 48) return `${Math.round(hours / 24)} days`;
  if (hours >= 1) return plural(Math.round(hours), "hour", "hours");
  return plural(Math.round(seconds / 60), "minute", "minutes");
}
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}
function card(title, ...rows) {
  const box = el("section", "card ins-card"), head = el("h2", "", title);
  box.append(head, ...rows);
  return box;
}
/* One line: a name, what there is to say about it and a number at the end. With `run` the whole line is a button. */
function row(name, sub, value, { run, bar } = {}) {
  const line = el(run ? "button" : "div", "ins-row");
  if (run) { line.type = "button"; line.onclick = run; }
  const text = el("span", "grow");
  text.append(el("b", "", name));
  if (bar != null) { const track = el("span", "ins-bar"), fill = el("i"); fill.style.width = `${bar}%`; track.append(fill); text.append(track); }
  if (sub) text.append(el("small", "", sub));
  line.append(text);
  if (value) line.append(el("span", "ins-value", value));
  return line;
}

function totals(data) {
  const t = data.totals, calls = t.checkins + t.missed;
  const change = t.before ? Math.round((t.refreshes - t.before) / t.before * 100) : null;
  const edited = [["items", "item", "items"], ["playlists", "playlist", "playlists"], ["rules", "rule", "rules"], ["screens", "screen", "screens"]]
    .filter(([key]) => t.edited[key]).map(([key, one, many]) => plural(t.edited[key], one, many));
  const tiles = [
    ["Screen refreshes", num(t.refreshes), change == null ? `In ${data.days} days` : change ? `${Math.abs(change)}% ${change > 0 ? "more" : "fewer"} than before` : "As many as before"],
    ["Items shown", `${t.items_shown} of ${t.items}`, t.items > t.items_shown ? `${t.items - t.items_shown} not used` : "All of them"],
    ["Check-ins on time", calls ? `${Math.floor(t.checkins / calls * 100)}%` : "—", !calls ? (data.screens.some(s => s.real) ? "None yet" : "No real frame yet") : t.missed ? `${num(t.missed)} missed` : "None missed"],
    ["Edits", num(t.edits), edited.join(", ") || "Nothing changed"],
  ];
  const box = el("div", "stats");
  tiles.forEach(([label, value, sub]) => {
    const tile = el("div", "card stat"), note = el("span", "stat-s", sub);
    note.title = sub; tile.append(el("span", "stat-l", label), el("span", "stat-v", value), note); box.append(tile);
  });
  return box;
}

/* ---------- worth a look ---------- */
function tipRow(tip, data) {
  const screen = state.devices.find(d => d.id === tip.screen);
  if (tip.kind === "battery") {
    const playlist = playlistById(tip.playlist); if (!playlist || !screen) return null;
    const wait = m => m % 60 ? `${m} minutes` : plural(m / 60, "hour", "hours");
    return { key: `ins-battery-${tip.playlist}-${tip.screen}`, text: `${playlist.name} causes ${tip.share}% of the refreshes on ${screen.name}`,
      sub: `Changing every ${wait(tip.minutes * 2)} instead of every ${wait(tip.minutes)} would roughly halve that, which saves battery.`, label: "Open playlist", run: () => openPlaylist(playlist) };
  }
  if (tip.kind === "unused") return { key: `ins-unused-${tip.items.length}`, text: `${plural(tip.items.length, "item was", "items were")} not shown for ${tip.days} days`,
    sub: "Nothing is removed by itself.", label: "Review", run: () => { view.unused = new Set(tip.items); render(); $("#ins-content").scrollIntoView({ block: "start" }); } };
  if (tip.kind === "rule") {
    const rule = state.rules.find(r => r.id === tip.rule);
    return rule && { key: `ins-rule-${tip.rule}`, text: `${rule.name} has not run yet`, sub: `The rule is on, but nothing set it off since ${sinceName(tip.since)}.`, label: "Check rule", run: () => setPage("rules") };
  }
  if (tip.kind === "missed") return screen && { key: `ins-missed-${tip.screen}`, text: `${screen.name} missed ${tip.missed} of ${tip.of} check-ins`,
    sub: "Its connection may be weak where it hangs.", label: "Open screen", run: () => openScreenPage(screen) };
  if (tip.kind === "source") return { key: `ins-source-${tip.source}`, text: `${SOURCES[tip.source] || tip.source} failed ${tip.failed} of ${tip.of} times`,
    sub: `Counted over ${data.days} days. The last good content stays on the screen.`, label: "Check sources", run: () => openSources() };
  return null;
}
function tips(data) {
  const rows = data.tips.map(tip => tipRow(tip, data)).filter(tip => tip && !isLater(tip.key));
  if (!rows.length) return null;
  const box = card("Worth a look");
  rows.forEach(tip => {
    const line = row(tip.text, tip.sub), acts = el("span", "att-acts"), go = el("button", "btn tint", tip.label), wait = el("button", "btn text", "Later");
    go.type = wait.type = "button"; go.onclick = tip.run; wait.onclick = () => { later(tip.key); render(); };
    acts.append(go, wait); line.classList.add("ins-tip"); line.append(acts); box.append(line);
  });
  return box;
}

/* ---------- refreshes per day ---------- */
function chart(data) {
  const box = card("Refreshes per day, by cause"), days = data.per_day, sum = day => CAUSES.reduce((n, [key]) => n + day[key], 0);
  const legend = el("div", "ins-legend");
  CAUSES.forEach(([key, label]) => { const item = el("span"), dot = el("i"); dot.dataset.cause = key; item.append(dot, `${label} ${num(data.totals.causes[key])}`); legend.append(item); });
  const top = Math.max(...days.map(sum), 1), plot = el("div", "ins-plot"), tip = el("div", "ins-pop");
  tip.hidden = true;
  plot.setAttribute("role", "img");
  plot.setAttribute("aria-label", `${num(data.totals.refreshes)} refreshes in ${data.days} days, at most ${num(top)} on one day. The table below has every day.`);
  days.forEach(day => {
    const col = el("span", "ins-col"), stack = el("span", "ins-stack");
    stack.style.height = `${sum(day) / top * 100}%`;
    CAUSES.forEach(([key]) => { if (day[key]) { const part = el("i"); part.dataset.cause = key; part.style.flexGrow = day[key]; stack.append(part); } });
    col.append(stack);
    col.onpointerenter = () => {
      tip.replaceChildren(el("b", "", `${dayName(day.day)}: ${num(sum(day))}`), ...CAUSES.filter(([key]) => day[key]).map(([key, label]) => el("span", "", `${num(day[key])} ${label.toLowerCase()}`)));
      tip.hidden = false;
      tip.style.left = `${Math.min(Math.max(col.offsetLeft + col.offsetWidth / 2, 84), plot.offsetWidth - 84)}px`;
    };
    plot.append(col);
  });
  plot.onpointerleave = () => { tip.hidden = true; };
  plot.append(tip);
  const axis = el("div", "ins-axis"); axis.append(el("span", "", dayName(days[0].day)), el("span", "", `Highest day: ${num(Math.max(...days.map(sum)))}`), el("span", "", "Today"));
  const table = el("details", "ins-table");
  table.innerHTML = `<summary>Show as a table</summary><div><table><thead><tr><th scope="col">Day</th>${CAUSES.map(([, label]) => `<th scope="col">${label}</th>`).join("")}</tr></thead><tbody>${
    [...days].reverse().map(day => `<tr><th scope="row">${esc(dayName(day.day))}</th>${CAUSES.map(([key]) => `<td>${num(day[key])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  box.append(plot, axis, legend, table);
  return box;
}

/* ---------- per kind ---------- */
function contentCard(data) {
  const box = card("Content"), only = view.unused, rows = only ? data.items.filter(it => only.has(it.id)) : data.items;
  box.id = "ins-content";
  if (only) {
    const bar = el("div", "ins-only"), all = el("button", "btn text", "Show everything"); all.type = "button"; all.onclick = () => { view.unused = null; render(); };
    bar.append(el("span", "grow", "Not shown for a long time"), all); box.append(bar);
  }
  const most = Math.max(...data.items.map(it => it.seconds), 1);
  (view.all || only ? rows : rows.slice(0, FEW)).forEach(it => {
    const facts = [it.seconds ? `On ${screenNames(it.screens) || "a removed screen"}, ${duration(it.seconds)} in total` : it.last_at ? `Last shown ${ago(it.last_at)}` : it.combinations ? "Only as part of a combination" : "Not shown since counting began",
      it.updates ? `updated ${times(it.updates)}` : "", it.edits ? `edited ${times(it.edits)}` : ""].filter(Boolean);
    box.append(row(it.name, facts.join(", "), it.shown || !it.seconds ? times(it.shown) : "", { bar: it.seconds / most * 100, run: () => { const item = designById(it.id); if (item) openItemEditor(item); } }));
  });
  if (!rows.length) box.append(el("p", "hint", "Your library is empty."));
  if (!only && rows.length > FEW) {
    const more = el("button", "btn text", view.all ? "Show fewer" : `Show all ${rows.length}`); more.type = "button"; more.onclick = () => { view.all = !view.all; render(); };
    box.append(more);
  }
  return box;
}
function playlistCard(data) {
  const box = card("Playlists");
  data.playlists.forEach(pl => {
    const most = [...pl.items].sort((a, b) => b.seconds - a.seconds)[0], time = pl.items.reduce((n, it) => n + it.seconds, 0);
    const facts = [plural(pl.items.length, "item", "items"), time && pl.items.length > 1 ? `${designById(most.id)?.name || "One item"} was on ${share(most.seconds, time)}% of the time` : "",
      pl.skipped ? `${plural(pl.skipped, "turn", "turns")} passed before the frame checked in` : ""].filter(Boolean);
    box.append(row(pl.name, facts.join(", "), plural(pl.turns, "turn", "turns"), { run: () => { const found = playlistById(pl.id); if (found) openPlaylist(found); } }));
  });
  if (!data.playlists.length) box.append(el("p", "hint", "No playlists yet."));
  return box;
}
function ruleCard(data) {
  const box = card("Rules");
  data.rules.forEach(rule => box.append(row(rule.name, rule.last_at ? `Last ran ${ago(rule.last_at)}` : rule.enabled ? "Has not run since counting began" : "Off", times(rule.runs), { run: () => setPage("rules") })));
  if (!data.rules.length) box.append(el("p", "hint", "No rules yet."));
  return box;
}
function screenCard(data) {
  const box = card("Screens");
  data.screens.forEach(s => {
    const most = designById(s.most)?.name, facts = [most ? `Mostly ${most}` : "", s.presses ? `button pressed ${times(s.presses)}` : "", s.measured ? `${s.battery}% battery used` : ""].filter(Boolean);
    box.append(row(s.name, facts.join(", "), plural(s.refreshes, "refresh", "refreshes"), { run: () => { const d = state.devices.find(x => x.id === s.id); if (d) openScreenPage(d); } }));
  });
  if (!data.screens.length) box.append(el("p", "hint", "No screens yet."));
  return box;
}
/* Which presses are used, per screen, and what they did. Who pressed is not known to a frame. */
function buttonCard(data) {
  const box = card("Button"), rows = [];
  data.screens.filter(s => s.presses).sort((a, b) => b.presses - a.presses).forEach(s => {
    const run = () => { const d = state.devices.find(x => x.id === s.id); if (d) openScreenPage(d); };
    let known = 0;
    Object.entries(gestureLabels).forEach(([press, label]) => {
      const did = Object.entries(s.buttons[press] || {}).sort((a, b) => b[1] - a[1]), count = did.reduce((n, [, one]) => n + one, 0);
      if (!count) return;
      known += count;
      const what = ([action, n]) => `${action === "none" ? "Does nothing" : actionLabels[action] || action}${did.length > 1 ? ` (${num(n)})` : ""}`;
      rows.push([`${s.name}: ${label.toLowerCase()}`, did.map(what).join(", "), count, run]);
    });
    if (s.presses > known) rows.push([`${s.name}: other presses`, "From before the kind of press was counted", s.presses - known, run]);
  });
  const most = Math.max(...rows.map(([, , count]) => count), 1);
  rows.forEach(([name, sub, count, run]) => box.append(row(name, sub, times(count), { run, bar: count / most * 100 })));
  if (!rows.length) box.append(el("p", "hint", "Nobody pressed a button in this period."));
  return box;
}
function sourceCard(data) {
  if (!data.sources.length && !data.albums.length) return null;
  const box = card("Sources and albums");
  data.sources.forEach(s => box.append(row(SOURCES[s.id] || s.id, s.failed ? `${num(s.failed)} of ${num(s.ok + s.failed)} updates failed, last ${ago(s.failed_at)}` : `${plural(s.ok, "update", "updates")}, none failed`)));
  data.albums.forEach(a => box.append(row(a.name, `${a.shown} of ${plural(a.photos, "photo", "photos")} picked${a.most > 1 ? `, none more than ${a.most} times` : ""}`)));
  return box;
}

function render() {
  const box = $("#insights-body"), data = view.data;
  if (!data) return;
  const pair = el("div", "ins-grid"), left = el("div", "ins-side"), right = el("div", "ins-side");
  left.append(...[contentCard(data), sourceCard(data)].filter(Boolean));
  right.append(playlistCard(data), ruleCard(data), screenCard(data), buttonCard(data));
  pair.append(left, right);
  const days = (Date.now() - Date.parse(data.since)) / 864e5;
  const young = days < data.days ? el("p", "hint ins-since", `Counting began on ${sinceName(data.since)}, so these numbers are not over the whole period yet.`) : null;
  box.replaceChildren(...[young, totals(data), tips(data), chart(data), pair].filter(Boolean));
}
export async function renderInsights() {
  if (state.page !== "insights") return;
  const seq = ++view.seq;
  document.querySelectorAll("#insights-days button").forEach(b => { const on = Number(b.dataset.days) === view.days; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
  if (view.data) render(); else $("#insights-body").replaceChildren(el("p", "hint", "Loading…"));
  try {
    const data = await api(`insights?days=${view.days}`);
    if (seq !== view.seq) return;
    view.data = data; render();
  } catch (error) {
    if (seq !== view.seq) return;
    if (view.data) toast(error.message); else $("#insights-body").replaceChildren(el("p", "hint", `Could not load the numbers: ${error.message}`));
  }
}
document.querySelectorAll("#insights-days button").forEach(b => b.addEventListener("click", () => { view.days = Number(b.dataset.days); renderInsights(); }));

/* ---------- one line in the editor of an item ---------- */
let asked = 0;
export async function showItemUse(item) {
  const line = $("#item-use"), seq = ++asked;
  line.hidden = true;
  if (!item) return;
  let use;
  try { use = await api(`insights/items/${enc(item.id)}`); } catch (_) { return; /* only extra information */ }
  if (seq !== asked) return;
  const where = screenName(use.last_screen), used = [[use.playlists, "playlist", "playlists"], [use.rules, "rule", "rules"], [use.combinations, "combination", "combinations"]].filter(([n]) => n).map(([n, one, many]) => plural(n, one, many));
  const shown = use.last_at ? `${use.shown ? `Shown ${times(use.shown)}` : "Shown"}, last ${ago(use.last_at)}${where ? ` on ${where}` : ""}.` : `Not shown since ${sinceName(use.since)}.`;
  line.innerHTML = `${icon("chart")}<span>${esc(`${shown} ${used.length ? `In ${listed(used)}` : "In no playlist or rule"}${use.edits ? `, edited ${times(use.edits)}` : ""}.`)}</span>`;
  line.hidden = false;
}
