
import { dayTime } from "./times.js";

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const icon = id => `<svg class="i"><use href="#i-${id}"/></svg>`;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
// Phones and tablets have no ⌘/Ctrl key: there a tap adds or removes a screen.
const pointer = {last:null};
const touchFirst = () => pointer.last ? pointer.last !== "mouse" : matchMedia("(pointer: coarse)").matches;
function setField(control, value, property = "value") { control[property] = value; control._syncSel?.(); }
const enc = encodeURIComponent;

const state = {
  info: null, devices: [], designs: [], playlists: [], rules: [], templates: [],
  sel: new Set(), preview: null, filter: "all", view: "items", showOriginal: new Set(),
  edit: null, editorTemplate: "photo", previewTimer: null,
};

const HOUSINGS = {
  black: { h: "#1d1e20", lab: "#f4f5f3", name: "Black" },
  white: { h: "#e9e9e5", lab: "#3a3c3a", name: "White" },
  blue: { h: "#2c5891", lab: "#f4f5f3", name: "Blue" },
  red: { h: "#b3352c", lab: "#fff", name: "Red" },
};
const TYPES = {
  photo: { label: "Photo", plural: "Photos", icon: "image", tone: "green" },
  photo_clock: { label: "Photo and clock", plural: "Photo and clock", icon: "image", tone: "green" },
  text: { label: "Text", plural: "Text", icon: "type", sub: "Typography", tone: "ink" },
  agenda: { label: "Agenda", plural: "Agendas", icon: "cal", sub: "Live from HA", subLocal: "Your events", tone: "blue" },
  weather_calendar: { label: "Weather and calendar", plural: "Weather and calendar", icon: "cal", tone: "blue" },
  drawing: { label: "Drawing", plural: "Drawings", icon: "edit", sub: "Draw by hand", tone: "yellow" },
  weather: { label: "Weather", plural: "Weather", icon: "cloud", sub: "Hours, day or week", subLocal: "Rain, the next two hours", tone: "blue" },
  combo: { label: "Combination", plural: "Combinations", icon: "split", sub: "Two items on one screen", tone: "ink" },
  weekly_menu: { label: "Weekly menu", plural: "Weekly menus", icon: "food", sub: "What we eat", tone: "yellow" },
  obsidian: { label: "Obsidian", plural: "Obsidian", icon: "type", sub: "A note says what and how", tone: "blue" },
  reminders: { label: "Reminders", plural: "Reminders", icon: "checks", sub: "Lists", tone: "red" },
  countdown: { label: "Countdown", plural: "Countdowns", icon: "moon", sub: "Nights until a day", tone: "red" },
  birthdays: { label: "Birthdays", plural: "Birthdays", icon: "gift", sub: "Who is next", tone: "red" },
  waste: { label: "Waste collection", plural: "Waste collection", icon: "trash", sub: "Which bin tonight", tone: "green" },
  prices: { label: "Electricity prices", plural: "Electricity prices", icon: "bolt", sub: "The cheapest hours", tone: "yellow" },
  rooms: { label: "Room temperatures", plural: "Room temperatures", icon: "home", sub: "How warm it is in every room", tone: "yellow" },
  sensor: { label: "Sensor", plural: "Sensors", icon: "gauge", sub: "Value from HA", tone: "green" },
  energy: { label: "Energy", plural: "Energy", icon: "gauge", tone: "green" },
  notification: { label: "Notification", plural: "Notifications", icon: "bell", tone: "red" },
};
const TILE_TYPES = ["text", "drawing", "combo", "agenda", "weather", "weekly_menu", "reminders", "countdown", "birthdays", "waste", "sensor", "rooms", "prices", "obsidian"];
const typeOf = item => item.template || item.type || "photo";
const typeInfo = id => TYPES[id] || { label: id.replace(/_/g, " "), plural: id.replace(/_/g, " "), icon: "image", tone: "ink" };
const isPhoto = item => typeOf(item) === "photo" || item.type === "photo";

/* A screen's profile (panel size, colours, connections, button), from /api/info. */
const PICPAK = { id: "picpak_42", name: "PicPak 4.2″", model: "PicPak", size: "4.2″", inches: 4.2, width: 400, height: 300, colours: ["black", "white", "yellow", "red"], colour_label: "4 colours", connections: ["ble", "ble_wifi"], button: true, case_colours: true };
const panelById = id => state.info?.panels?.find(p => p.id === (id || "picpak_42")) || PICPAK;
const panelOf = d => panelById(d?.panel);
/* The colour style is measured for PicPak panels only: it matters while you have a PicPak, or no screen yet. */
const hasPicPak = () => !state.devices.length || state.devices.some(d => panelOf(d).id === "picpak_42");
const hasOtherPanel = () => state.devices.some(d => panelOf(d).id !== "picpak_42");
const isPortrait = d => d?.settings?.orientation === "portrait";
const ORIENTATIONS = [["landscape", "Landscape"], ["portrait", "Portrait"]];
const shapeOf = d => isPortrait(d) ? "portrait" : "landscape";
/* A photo split over screens is one wide picture with a framing of its own: "landscape-2" is what two landscape
   screens show together. The server knows the same names (panels.WIDE). */
const splitShape = (d, count) => `${shapeOf(d)}-${count}`;
const splitOf = (d, item) => [d.assignment, d.override?.assignment].find(a => a?.slice && item && (a.type === "playlist"
  ? isPhoto(item) && state.playlists.some(pl => pl.id === a.playlist_id && pl.design_ids.includes(item.id)) : a.item_id === item.id))?.slice;
const splitShapes = item => [...new Set(state.devices.filter(d => splitOf(d, item)).map(d => splitShape(d, splitOf(d, item).count)))];
/* Screens that hang side by side as one: each knows its group, and the list has them together, left to right. */
const sameGroup = (a, b) => !!a?.group && a.group.group === b?.group?.group;
/* The group that exactly these screens make up, or null. */
const groupOf = devices => devices.length > 1 && devices[0].group?.count === devices.length && devices.every(d => sameGroup(d, devices[0])) ? devices[0].group : null;
/* On all screens of a group a photo, or the photos of a playlist, go over them together; elsewhere each shows them whole. */
const overGroup = (devices, assignment, item) => groupOf(devices) && (assignment.type === "playlist" || isPhoto(item)) ? { ...assignment, slice: { count: devices.length } } : assignment;
/* What one screen shows of a photo that goes over `count` of them. */
const slicePreview = (item, d, index, count, gap) => `api/designs/${enc(item.id)}/preview-slice?index=${index}&count=${count}&gap=${gap || 0}&shape=${shapeOf(d)}&panel=${enc(d.panel || "picpak_42")}&v=${previewV(item)}`;
/* How the screens of a split photo hang: the space between two pictures, and the kind of panel it is measured on. */
const splitLook = (d, gap) => ({ gap: gap || 0, panel: d.panel || "picpak_42" });
const splitLooks = item => Object.fromEntries(state.devices.filter(d => splitOf(d, item)).map(d => [splitShape(d, splitOf(d, item).count), splitLook(d, splitOf(d, item).gap_mm)]));
/* That space as a part of the width of one picture (the server: panels.gap_pixels). */
const gapShare = ({ gap, panel }, portrait) => { const p = panelById(panel); return gap * Math.hypot(p.width, p.height) / (p.inches * 25.4) / (portrait ? p.height : p.width); };
/* An item's picture as screen d shows it: its own shape and panel (the library picture for a landscape PicPak). */
const itemPreview = (item, d) => {
  const id = typeof item === "string" ? item : item?.id, q = new URLSearchParams();
  if (d && (isPortrait(d) || (d.panel && d.panel !== "picpak_42"))) { q.set("shape", shapeOf(d)); q.set("panel", d.panel || "picpak_42"); }
  if (typeof item === "object" && item?.updated_at) q.set("v", item.updated_at + (item.rendered_at ? "~" + item.rendered_at : ""));
  return `api/designs/${enc(id)}/preview${[...q].length ? "?" + q : ""}`;
};
/* An item before dithering, laid out the way screen d shows it (a photo: framed the way it is for that shape). */
const itemOriginal = (item, d) => `api/designs/${enc(item.id)}/original?shape=${shapeOf(d)}&panel=${enc(d?.panel || "picpak_42")}&v=${enc(item.updated_at || "")}`;
/* The shape most screens hang in, for new things. */
const usualShape = () => state.devices.filter(isPortrait).length * 2 > state.devices.length ? "portrait" : "landscape";
/* Where an item is seen: the screen it is on, otherwise a screen in the shape most screens hang in. */
const itemScreen = item => state.devices.find(d => d.current_item?.id === item?.id || (d.assignment?.type === "item" && d.assignment.item_id === item?.id))
  || { panel: "picpak_42", settings: { orientation: usualShape() } };
/* What a screen shows, in the shades its frame draws. The second image of a photo comes a little later, at its own address. */
const panelImage = d => `api/devices/${enc(d.id)}/preview?updated=${enc(d.updated_at || "")}${d.photo16_shown ? "&photo16=1" : ""}${d.child_lock_shown ? "&lock=1" : ""}${d.battery_low_shown ? "&battery=1" : ""}`;
/* What a screen goes back to after a rule or a temporary item. */
const base = d => d.override ? d.override.assignment : d.assignment;
/* A screen without content shows a code that opens it here. */
const startImage = d => `api/devices/${enc(d.id)}/preview?start=${enc(d.start_image)}`;
/* "just now", "11 min ago", "28 Dec 14:32": short enough for a chip. */
function ago(iso) {
  const then = new Date(iso), m = Math.round((Date.now() - then) / 60000);
  if (!Number.isFinite(m)) return "";
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.round(m / 60)} h ago`;
  return dayTime(then);
}
/* Why a live item is not being updated, since when, and where to fix that. null when all is well. */
function itemTrouble(item) {
  if (item?.template === "combo") {
    const parts = [item.config?.first, item.config?.second].map(id => state.designs.find(d => d.id === id));
    return parts.map(itemTrouble).find(Boolean) || null;
  }
  const error = (item?.source_refresh?.enabled || item?.album) && item.source_refresh_error;
  if (!error) return null;
  const last = item.source_refreshed_at, reason = String(error).replace(/[.\s]+$/, "");
  return { reason: `${reason}. ${last ? `Last updated ${ago(last)}.` : "Not updated yet."}`, feed: !!item.source_refresh?.ics, vault: !!item.source_refresh?.obsidian, missing: /no (ics feed|obsidian vault) is connected|no location for the rain/i.test(error), place: !!item.source_refresh?.rain };
}
/* A screen that shows something, and shows it as it is now. */
const upToDate = d => d.available !== false && !d.removing && !d.pending?.length && !!d.current_item
  && !itemTrouble(state.designs.find(it => it.id === d.current_item.id));
const CONNECTIONS = { ble: "Bluetooth only", ble_wifi: "Wi-Fi, with Bluetooth as backup", wifi: "Wi-Fi" };
// Real frames: with the original firmware the app sends, over Bluetooth. With ours the frame fetches by itself,
// over Wi-Fi and, from the version that says so (`bluetooth`), over Bluetooth too.
const isWifi = d => d.firmware?.mode === "wifi";
const isFrame = d => !!d.ble_address || isWifi(d);
const connectionOf = d => d.ble_address ? "Bluetooth" : isWifi(d) && !d.bluetooth ? "Wi-Fi" : CONNECTIONS[d.settings.connection] || "Bluetooth";
const INK_HEX = { black: "#17171a", white: "#f4f3ee", red: "#d8342a", yellow: "#f2c230", blue: "#2f5fb3", green: "#2f8a4c" };

export { overGroup, slicePreview, sameGroup, groupOf, splitLook, splitLooks, gapShare, base, isWifi, isFrame, connectionOf, startImage, panelImage, ago, itemTrouble, upToDate, $, state, plural, icon, esc, $$, setField, enc, HOUSINGS, touchFirst, TILE_TYPES, typeInfo, typeOf, TYPES, isPhoto, pointer, panelOf, panelById, hasPicPak, hasOtherPanel, isPortrait, ORIENTATIONS, shapeOf, splitShape, splitOf, splitShapes, itemPreview, previewV, itemOriginal, usualShape, itemScreen, CONNECTIONS, INK_HEX };

/* The version in an item's preview address: it changes when the item changes or is rendered again. */
const previewV = item => encodeURIComponent((item?.updated_at || "") + (item?.rendered_at ? "~" + item.rendered_at : ""));
