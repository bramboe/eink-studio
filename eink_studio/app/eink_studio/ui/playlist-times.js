import { typeOf, isPhoto } from "./state.js";
import { intervalLabel } from "./api.js";

/* When an item of a playlist may show, in words and as a day. The app itself decides in playlist_turns.py;
   inWindow and the days here follow the same rule, for the preview while you edit. */
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const ALL = [0, 1, 2, 3, 4, 5, 6];
const WHEN = {
  always: { label: "Always" },
  morning: { label: "Morning", hint: "6:00–11:00", from: "06:00", to: "11:00" },
  day: { label: "Daytime", hint: "11:00–17:00", from: "11:00", to: "17:00" },
  evening: { label: "Evening", hint: "17:00–23:00", from: "17:00", to: "23:00" },
  workdays: { label: "Weekdays", hint: "Mon–Fri", days: [0, 1, 2, 3, 4] },
  weekend: { label: "Weekend", hint: "Sat and Sun", days: [5, 6] },
  custom: { label: "Own days and times" },
};
/* How a rule for a waste item starts: from the evening before until the bin is emptied. */
const BIN_RULE = { type: "time", at: "17:00", until: "09:00", waste: "day_before" };
const whenOf = key => { const w = WHEN[key]; return key === "always" ? null : { days: w.days || ALL, from: w.from || null, to: w.to || null }; };
const same = (a, b) => (a.from || null) === (b.from || null) && (a.to || null) === (b.to || null) && String(a.days || ALL) === String(b.days || ALL);
function presetOf(when) {
  if (!when) return "always";
  return ["morning", "day", "evening", "workdays", "weekend"].find(key => same(when, whenOf(key))) || "custom";
}
function daysLabel(days) {
  const key = String(days || ALL);
  if (key === String(ALL)) return "";
  if (key === "0,1,2,3,4") return "Weekdays";
  if (key === "5,6") return "Weekend";
  return days.map(d => DAYS[d]).join(", ");
}
function whenLabel(when) {
  if (!when) return "Always";
  const preset = presetOf(when);
  if (preset !== "custom") return WHEN[preset].label;
  return [daysLabel(when.days), when.from && when.to ? `${when.from}–${when.to}` : ""].filter(Boolean).join(" ") || "Always";
}
const minutes = clock => Number(clock.slice(0, 2)) * 60 + Number(clock.slice(3));
/* day: 0 = Monday, minute: since midnight. Hours past midnight belong to the day they start on. */
function inWindow(when, day, minute) {
  if (!when) return true;
  const days = when.days || ALL;
  if (!when.from || !when.to) return days.includes(day);
  const from = minutes(when.from), to = minutes(when.to);
  if (from < to) return days.includes(day) && minute >= from && minute < to;
  return (days.includes(day) && minute >= from) || (days.includes((day + 6) % 7) && minute < to);
}
/* A day in parts: from, to (minutes), the items that take turns, and whether it is quiet then. */
function dayParts(ids, settings, day, quiet) {
  const night = quiet?.from && quiet?.to && quiet.from !== quiet.to ? { from: quiet.from, to: quiet.to } : null;
  const edges = new Set([0, 1440]);
  for (const when of [...ids.map(id => settings[id]?.when), night]) if (when?.from && when?.to) { edges.add(minutes(when.from)); edges.add(minutes(when.to)); }
  const at = [...edges].sort((a, b) => a - b), parts = [];
  for (let i = 0; i < at.length - 1; i++) {
    const still = !!night && inWindow(night, day, at[i]), items = still ? [] : ids.filter(id => inWindow(settings[id]?.when, day, at[i]));
    const last = parts.at(-1);
    if (last && last.quiet === still && String(last.items) === String(items)) last.to = at[i + 1];
    else parts.push({ from: at[i], to: at[i + 1], items, quiet: still });
  }
  return parts;
}
const clock = m => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;

/* Only these can have nothing to show (EMPTY_WORDS in playlist_turns.py). */
const canBeEmpty = item => ["agenda", "reminders", "weekly_menu"].includes(typeOf(item));
function settingsLabel(own = {}) {
  return [whenLabel(own.when), own.seconds ? intervalLabel(own.seconds).replace(/^every /, "").replace("daily", "1 day") : "", own.skip_empty ? "skipped when empty" : ""].filter(Boolean).join(" · ");
}

/* Playlists to start with, filled from the library. `need` says what is still missing. */
const STARTERS = [
  { id: "family", name: "Family day", text: "Weather and agenda in the morning, the menu in the daytime, photos in the evening",
    build(find) {
      return { parts: [["weather", find("weather", 1), { when: whenOf("morning") }], ["an agenda", find("agenda", 1), { when: whenOf("morning"), skip_empty: true }],
        ["a weekly menu", find("weekly_menu", 1), { when: whenOf("day"), skip_empty: true }], ["photos", find("photo", 30), { when: whenOf("evening") }]],
      interval: 3600, quiet: ["23:00", "06:00"] };
    } },
  { id: "photos", name: "Photo frame", text: "Your photos shuffled, with the weather once a day",
    build(find) {
      return { parts: [["photos", find("photo", 99), {}], ["weather", find("weather", 1), { when: { days: ALL, from: "07:00", to: "10:00" }, seconds: 10800 }]],
        interval: 10800, order: "shuffled" };
    } },
  { id: "kitchen", name: "Kitchen", text: "The weekly menu and your lists, each skipped while it is empty",
    build(find) {
      return { parts: [["a weekly menu", find("weekly_menu", 1), { skip_empty: true }], ["a list", find("reminders", 3), { skip_empty: true }]], interval: 7200 };
    } },
];
function starter(id, designs) {
  const start = STARTERS.find(s => s.id === id);
  const find = (type, most) => designs.filter(d => type === "photo" ? isPhoto(d) : typeOf(d) === type).slice(0, most).map(d => d.id);
  const made = start.build(find), settings = {};
  for (const [, ids, own] of made.parts) if (Object.keys(own).length) for (const id of ids) settings[id] = structuredClone(own);
  return { name: start.name, design_ids: made.parts.flatMap(p => p[1]), item_settings: settings, interval_seconds: made.interval, order: made.order || "listed",
    quiet_start: made.quiet?.[0] || null, quiet_end: made.quiet?.[1] || null, missing: made.parts.filter(p => !p[1].length).map(p => p[0]) };
}

export { DAYS, ALL, BIN_RULE, WHEN, whenOf, presetOf, whenLabel, inWindow, dayParts, clock, canBeEmpty, settingsLabel, STARTERS, starter };
