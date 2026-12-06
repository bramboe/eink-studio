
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
  weekly_menu: { label: "Weekly menu", plural: "Weekly menus", icon: "food", sub: "What we eat", tone: "yellow" },
  reminders: { label: "Reminders", plural: "Reminders", icon: "checks", sub: "Lists", tone: "red" },
  sensor: { label: "Sensor", plural: "Sensors", icon: "gauge", sub: "Value from HA", tone: "green" },
  energy: { label: "Energy", plural: "Energy", icon: "gauge", tone: "green" },
  notification: { label: "Notification", plural: "Notifications", icon: "bell", tone: "red" },
};
const TILE_TYPES = ["text", "drawing", "agenda", "weekly_menu", "reminders", "sensor"];
const typeOf = item => item.template || item.type || "photo";
const typeInfo = id => TYPES[id] || { label: id.replace(/_/g, " "), plural: id.replace(/_/g, " "), icon: "image", tone: "ink" };
const isPhoto = item => typeOf(item) === "photo" || item.type === "photo";

/* A screen's profile (panel size, colours, connections, button), from /api/info. */
const PICPAK = { id: "picpak_42", name: "PicPak 4.2″", model: "PicPak", size: "4.2″", width: 400, height: 300, colours: ["black", "white", "yellow", "red"], colour_label: "4 colours", connections: ["ble", "ble_wifi"], button: true, case_colours: true };
const panelById = id => state.info?.panels?.find(p => p.id === (id || "picpak_42")) || PICPAK;
const panelOf = d => panelById(d?.panel);
const isPortrait = d => d?.settings?.orientation === "portrait";
const ORIENTATIONS = [["landscape", "Landscape"], ["portrait", "Portrait"]];
const CONNECTIONS = { ble: "Bluetooth", ble_wifi: "Bluetooth and Wi-Fi", wifi: "Wi-Fi" };
const INK_HEX = { black: "#17171a", white: "#f4f3ee", red: "#d8342a", yellow: "#f2c230", blue: "#2f5fb3", green: "#2f8a4c" };

export { $, state, plural, icon, esc, $$, setField, enc, HOUSINGS, touchFirst, TILE_TYPES, typeInfo, typeOf, TYPES, isPhoto, pointer, panelOf, panelById, isPortrait, ORIENTATIONS, CONNECTIONS, INK_HEX };
