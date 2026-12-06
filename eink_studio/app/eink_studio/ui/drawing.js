import { $, enc, $$, setField, state, isPortrait, panelOf } from "./state.js";

/* ---------- drawing ----------
   A 400×300 sheet (or 300×400 when turned to portrait) in the panel's own colours, for a finger, a mouse or
   a pen (HA companion app). */
/* Drawing. Pen strokes go on a raster layer at 3× the panel's 400×300 (sharp on big screens); lines, arrows,
   rectangles, ellipses and text are objects on top that stay movable, also after saving. All drawing uses
   panel coordinates. Saving sends the finished picture (the app scales it to the panel), the pen layer and
   the objects. */
const DRAW_SCALE = 3;
let DW = 400, DH = 300;
const draw = { colour: "#121412", size: 6, tool: "pen", filled: false, font: "sans", background: "#e9e9e3", objects: [],
  selected: null, history: [], active: false, start: null, last: null, preview: null, drag: null, moved: false,
  textAt: null, editing: null, shift: false, locked: false };
const SHAPES = new Set(["line", "arrow", "rect", "ellipse"]);
const FONT_STACKS = { sans: "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif", serif: "Georgia, 'Times New Roman', serif",
  mono: "ui-monospace, Menlo, Consolas, monospace" };
const TEXT_SIZES = { 3: 22, 6: 34, 14: 54 };
const textSize = () => TEXT_SIZES[draw.size] || 34;
const canvasEl = $("#draw-canvas");
const layer = document.createElement("canvas"); layer.width = DW * DRAW_SCALE; layer.height = DH * DRAW_SCALE;
const layerCtx = layer.getContext("2d");
const prep = ctx => { ctx.setTransform(DRAW_SCALE, 0, 0, DRAW_SCALE, 0, 0); ctx.lineCap = "round"; ctx.lineJoin = "round"; return ctx; };
prep(layerCtx);
const viewCtx = () => canvasEl.getContext("2d");
const clone = list => JSON.parse(JSON.stringify(list));

const center = o => {
  if (o.type === "text") return [o.x0 + (o.w || 40) / 2, o.y0 + (o.h || o.size) / 2];
  return [(o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2];
};
const turn = ([x, y], [cx, cy], angle) => {
  const c = Math.cos(angle), s = Math.sin(angle);
  return [cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c];
};
const isLine = o => o.type === "line" || o.type === "arrow";
// A point in the object's own (unrotated) frame.
const local = (o, p) => (o.rot && !isLine(o) ? turn(p, center(o), -o.rot) : p);
const textFont = o => `600 ${o.size}px ${FONT_STACKS[o.font] || FONT_STACKS.sans}`;
// Width and height of a text object, stored on it for selection, handles and hit testing.
function measure(o) {
  const ctx = layerCtx; ctx.save(); ctx.font = textFont(o);
  const lines = String(o.text).split("\n");
  o.w = Math.max(...lines.map(line => ctx.measureText(line).width)); o.h = o.size * (1.2 * (lines.length - 1) + 1.1);
  ctx.restore();
}
function paintObject(ctx, o) {
  if (o.type === "text") measure(o);
  if (o.rot && !isLine(o)) {
    const [cx, cy] = center(o); ctx.save(); ctx.translate(cx, cy); ctx.rotate(o.rot); ctx.translate(-cx, -cy);
    paintObject(ctx, { ...o, rot: 0 }); ctx.restore(); return;
  }
  ctx.strokeStyle = o.colour; ctx.fillStyle = o.colour; ctx.lineWidth = o.size;
  const { x0, y0, x1, y1 } = o;
  if (o.type === "text") {
    ctx.font = textFont(o); ctx.textBaseline = "top";
    String(o.text).split("\n").forEach((line, i) => ctx.fillText(line, x0, y0 + i * o.size * 1.2));
    return;
  }
  ctx.beginPath();
  if (o.type === "line" || o.type === "arrow") {
    ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
    if (o.type === "arrow" && Math.hypot(x1 - x0, y1 - y0) > 2) {
      const angle = Math.atan2(y1 - y0, x1 - x0), head = Math.max(10, o.size * 3);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x1 - head * Math.cos(angle - 0.45), y1 - head * Math.sin(angle - 0.45));
      ctx.moveTo(x1, y1); ctx.lineTo(x1 - head * Math.cos(angle + 0.45), y1 - head * Math.sin(angle + 0.45)); ctx.stroke();
    }
    return;
  }
  if (o.type === "rect") ctx.rect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
  else ctx.ellipse((x0 + x1) / 2, (y0 + y1) / 2, Math.abs(x1 - x0) / 2, Math.abs(y1 - y0) / 2, 0, 0, Math.PI * 2);
  if (o.filled) ctx.fill(); else ctx.stroke();
}
function bounds(o) {
  if (o.type === "text") return [o.x0, o.y0, o.x0 + (o.w || 40), o.y0 + (o.h || o.size)];
  const pad = o.size / 2;
  return [Math.min(o.x0, o.x1) - pad, Math.min(o.y0, o.y1) - pad, Math.max(o.x0, o.x1) + pad, Math.max(o.y0, o.y1) + pad];
}
function hit(o, p) {
  const [x, y] = local(o, p);
  const grab = Math.max(8, o.size / 2 + 6);
  if (o.type === "line" || o.type === "arrow") {
    const dx = o.x1 - o.x0, dy = o.y1 - o.y0, len = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((x - o.x0) * dx + (y - o.y0) * dy) / len));
    return Math.hypot(x - (o.x0 + t * dx), y - (o.y0 + t * dy)) <= grab;
  }
  const [bx0, by0, bx1, by1] = bounds(o);
  if (o.type === "ellipse") {
    const rx = (bx1 - bx0) / 2 + 4, ry = (by1 - by0) / 2 + 4;
    return ((x - (bx0 + bx1) / 2) / rx) ** 2 + ((y - (by0 + by1) / 2) / ry) ** 2 <= 1;
  }
  return x >= bx0 - 4 && x <= bx1 + 4 && y >= by0 - 4 && y <= by1 + 4;
}
function render(selection = true) {
  const ctx = viewCtx(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(layer, 0, 0); prep(ctx);
  draw.objects.forEach(o => paintObject(ctx, o));
  if (draw.preview) paintObject(ctx, draw.preview);
  if (selection && draw.selected) paintHandles(ctx, draw.selected);
  $("#draw-delete").hidden = !draw.selected;
}
/* Handles on a picked object: corners resize (text scales its letters), the round handle above rotates
   (Shift snaps to 15°). Lines and arrows get a handle on each end. Sizes follow the screen, so they stay
   easy to grab on a phone. */
const unit = () => DW / Math.max(1, canvasEl.offsetWidth);
function handles(o) {
  if (isLine(o)) return [{ kind: "end0", at: [o.x0, o.y0] }, { kind: "end1", at: [o.x1, o.y1] }];
  const [x0, y0, x1, y1] = bounds(o), c = center(o), r = o.rot || 0, pad = 3 * unit();
  const corners = [["nw", x0 - pad, y0 - pad], ["ne", x1 + pad, y0 - pad], ["se", x1 + pad, y1 + pad], ["sw", x0 - pad, y1 + pad]];
  return [...corners.map(([kind, x, y]) => ({ kind, at: turn([x, y], c, r) })), { kind: "rotate", at: turn([(x0 + x1) / 2, y0 - pad - 22 * unit()], c, r) }];
}
function paintHandles(ctx, o) {
  const u = unit(), size = 9 * u;
  ctx.save(); ctx.strokeStyle = "#2a5a96"; ctx.lineWidth = 1.5 * u;
  if (!isLine(o)) {
    const [x0, y0, x1, y1] = bounds(o), [cx, cy] = center(o), pad = 3 * u;
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(o.rot || 0); ctx.translate(-cx, -cy);
    ctx.setLineDash([5 * u, 4 * u]); ctx.strokeRect(x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad); ctx.setLineDash([]);
    ctx.beginPath(); ctx.moveTo((x0 + x1) / 2, y0 - pad); ctx.lineTo((x0 + x1) / 2, y0 - pad - 22 * u); ctx.stroke();
    ctx.restore();
  }
  handles(o).forEach(h => {
    ctx.fillStyle = "#fff"; ctx.beginPath();
    if (h.kind === "rotate" || isLine(o)) ctx.arc(h.at[0], h.at[1], size / 1.6, 0, Math.PI * 2);
    else ctx.rect(h.at[0] - size / 2, h.at[1] - size / 2, size, size);
    ctx.fill(); ctx.stroke();
  });
  ctx.restore();
}
const handleAt = (o, p) => handles(o).find(h => Math.hypot(h.at[0] - p[0], h.at[1] - p[1]) <= 14 * unit()) || null;
function applyHandle(drag, p) {
  const { o, orig, handle } = drag;
  if (handle.kind === "end0") { o.x0 = p[0]; o.y0 = p[1]; return; }
  if (handle.kind === "end1") { o.x1 = p[0]; o.y1 = p[1]; return; }
  const c = drag.center;
  if (handle.kind === "rotate") {
    let angle = Math.atan2(p[1] - c[1], p[0] - c[0]) + Math.PI / 2;
    if (draw.shift) angle = Math.round(angle / (Math.PI / 12)) * (Math.PI / 12);
    o.rot = angle; return;
  }
  if (o.type === "text") {
    const scale = Math.hypot(p[0] - c[0], p[1] - c[1]) / Math.max(1, Math.hypot(handle.at[0] - c[0], handle.at[1] - c[1]));
    o.size = Math.max(8, Math.min(200, orig.size * scale));
    const w = orig.w * o.size / orig.size, h = orig.h * o.size / orig.size;
    o.w = w; o.h = h; o.x0 = c[0] - w / 2; o.y0 = c[1] - h / 2; return;
  }
  // Box: the opposite corner stays put, in the shape's own rotated frame.
  const r = orig.rot || 0, q = turn(p, c, -r);
  const opposite = { nw: [orig.x1, orig.y1], ne: [orig.x0, orig.y1], se: [orig.x0, orig.y0], sw: [orig.x1, orig.y0] }[handle.kind];
  const lx0 = Math.min(q[0], opposite[0]), lx1 = Math.max(q[0], opposite[0]), ly0 = Math.min(q[1], opposite[1]), ly1 = Math.max(q[1], opposite[1]);
  const mid = turn([(lx0 + lx1) / 2, (ly0 + ly1) / 2], c, r), w = Math.max(4, lx1 - lx0), h = Math.max(4, ly1 - ly0);
  o.x0 = mid[0] - w / 2; o.x1 = mid[0] + w / 2; o.y0 = mid[1] - h / 2; o.y1 = mid[1] + h / 2;
}
function snapshot() {
  draw.history.push({ image: layerCtx.getImageData(0, 0, layer.width, layer.height), objects: clone(draw.objects), background: draw.background });
  if (draw.history.length > 20) draw.history.shift();
}
function paintBackground(colour) { layerCtx.fillStyle = colour; layerCtx.fillRect(0, 0, DW, DH); }
function select(o) { draw.selected = o; render(); }

// Fullscreen is always landscape. On a phone held upright the stage turns a quarter so you draw in landscape;
// where the device allows it (browser fullscreen plus orientation lock) the screen itself turns instead.
const portraitPhone = matchMedia("(orientation: portrait) and (max-width: 820px)");
const coarse = matchMedia("(pointer: coarse)");
const rotated = () => $("#editor").classList.contains("draw-rotate");
function updateRotation() {
  $("#editor").classList.toggle("draw-rotate", $("#editor").classList.contains("draw-full") && portraitPhone.matches && !draw.locked && DW > DH);
  requestAnimationFrame(positionText);
}
portraitPhone.addEventListener("change", updateRotation);
async function lockLandscape() {
  if (!coarse.matches || !portraitPhone.matches || !document.documentElement.requestFullscreen || !screen.orientation?.lock) return;
  try { await document.documentElement.requestFullscreen(); await screen.orientation.lock("landscape"); draw.locked = true; }
  catch (_) { draw.locked = false; if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); }
  updateRotation();
}
function releaseLandscape() {
  if (!draw.locked) return; draw.locked = false;
  try { screen.orientation.unlock(); } catch (_) { /* not supported */ }
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}
function setDrawFull(on) {
  const dialog = $("#editor"), button = $("#draw-full");
  dialog.classList.toggle("draw-full", on);
  button.setAttribute("aria-pressed", String(on));
  button.title = on ? "Exit fullscreen" : "Fullscreen"; button.setAttribute("aria-label", button.title);
  button.querySelector("use").setAttribute("href", on ? "#i-shrink" : "#i-expand");
  if (on) lockLandscape(); else releaseLandscape();
  updateRotation();
}
$("#draw-full").addEventListener("click", () => setDrawFull(true));
$("#draw-exit").addEventListener("click", () => setDrawFull(false));
$("#editor").addEventListener("cancel", e => {
  if (!$("#draw-text").hidden) { e.preventDefault(); cancelText(); return; }
  if ($("#editor").classList.contains("draw-full")) { e.preventDefault(); setDrawFull(false); }
});
$("#draw-save").addEventListener("click", () => $("#item-form").requestSubmit());

// The sheet's shape: landscape (400×300) or portrait (300×400), in panel units.
function setShape(shape) {
  [DW, DH] = shape === "portrait" ? [300, 400] : [400, 300];
  layer.width = canvasEl.width = DW * DRAW_SCALE; layer.height = canvasEl.height = DH * DRAW_SCALE;
  layerCtx.setTransform(1, 0, 0, 1, 0, 0); layerCtx.clearRect(0, 0, layer.width, layer.height); prep(layerCtx);
  canvasEl.closest(".panel")?.classList.toggle("portrait", shape === "portrait");
  $$("#draw-shape [data-shape]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.shape === shape)));
  updateRotation();
}
const sheetShape = () => DH > DW ? "portrait" : "landscape";
// A new drawing starts in the shape most screens hang in.
const usualShape = () => state.devices.filter(isPortrait).length * 2 > state.devices.length ? "portrait" : "landscape";
function setupDrawing(item) {
  const on = !!item;
  canvasEl.hidden = !on; $("#draw-tools").hidden = !on; $("#item-preview").hidden = on;
  cancelText();
  if (!on) { canvasEl.closest(".panel")?.classList.remove("portrait"); setDrawFull(false); return; }
  // Blue and green only when a screen can show them (a six-colour Spectra 6); four-colour screens show them black.
  const six = state.devices.some(d => panelOf(d).colours.includes("blue"));
  $$("#draw-tools .swatch.six").forEach(b => { b.hidden = !six; });
  if (!six && ["#3d6fd6", "#3f8f4e"].includes(draw.colour)) draw.colour = "#121412";
  draw.history = []; draw.objects = []; draw.selected = null; draw.tool = "pen"; draw.background = "#e9e9e3"; syncDrawTools();
  setShape(item === "new" ? usualShape() : item.config?.shape === "portrait" ? "portrait" : "landscape");
  setDrawFull(false);
  if (item !== "new") {
    try { draw.objects = JSON.parse(item.config?.objects || "[]"); } catch (_) { draw.objects = []; }
    const img = new Image();
    img.onload = () => { layerCtx.drawImage(img, 0, 0, DW, DH); render(); draw.history = []; snapshot(); };
    img.onerror = () => { paintBackground(draw.background); render(); snapshot(); };
    img.src = `api/designs/${enc(item.id)}/source?t=${Date.now()}`;
    return;
  }
  // A drawing starts on a blank sheet: the one exception to "never an empty canvas" (the product owner's choice).
  paintBackground(draw.background);
  render(); snapshot();
}
function syncDrawTools() {
  $$("#draw-tools [data-tool]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.tool === draw.tool)));
  $$("#draw-tools [data-colour]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.colour === draw.colour)));
  $$("#draw-tools [data-size]").forEach(b => b.setAttribute("aria-checked", String(Number(b.dataset.size) === draw.size)));
  $$("#draw-tools [data-font]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.font === draw.font)));
  const sel = draw.tool === "move" ? draw.selected : null;
  $("#draw-filled").hidden = !(draw.tool === "rect" || draw.tool === "ellipse" || (sel && (sel.type === "rect" || sel.type === "ellipse")));
  $("#draw-filled").setAttribute("aria-pressed", String(sel ? !!sel.filled : draw.filled));
  $("#draw-fonts").hidden = !(draw.tool === "text" || sel?.type === "text");
  canvasEl.dataset.tool = draw.tool;
  positionText();
}
const point = e => {
  const r = canvasEl.getBoundingClientRect();
  return rotated() ? [(e.clientY - r.top) * DW / r.height, (r.right - e.clientX) * DH / r.width]
    : [(e.clientX - r.left) * DW / r.width, (e.clientY - r.top) * DH / r.height];
};
function stroke(from, to) {
  const erase = draw.tool === "eraser";
  layerCtx.strokeStyle = erase ? draw.background : draw.colour; layerCtx.lineWidth = erase ? draw.size * 3 : draw.size;
  layerCtx.beginPath(); layerCtx.moveTo(from[0], from[1]); layerCtx.lineTo(to[0], to[1]); layerCtx.stroke();
}
// Shift keeps lines at 45° steps and makes squares and circles.
function constrain(start, end) {
  if (!draw.shift) return end;
  const dx = end[0] - start[0], dy = end[1] - start[1];
  if (draw.tool === "line" || draw.tool === "arrow") {
    const angle = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4), length = Math.hypot(dx, dy);
    return [start[0] + Math.cos(angle) * length, start[1] + Math.sin(angle) * length];
  }
  const side = Math.max(Math.abs(dx), Math.abs(dy));
  return [start[0] + Math.sign(dx || 1) * side, start[1] + Math.sign(dy || 1) * side];
}

/* Text: with the Text tool, tap the canvas and type; Enter places it (Shift+Enter for a new line), Esc cancels.
   Tap existing text with the Text tool to edit it; use Move to drag it. */
const textEl = $("#draw-text");
function positionText() {
  if (textEl.hidden || !draw.textAt) return;
  const k = canvasEl.offsetWidth / DW;
  Object.assign(textEl.style, { left: `${draw.textAt[0] * k}px`, top: `${draw.textAt[1] * k}px`, fontSize: `${textSize() * k}px`,
    fontFamily: FONT_STACKS[draw.font], color: draw.colour });
  textEl.style.width = "1px"; textEl.style.width = `${Math.max(40, textEl.scrollWidth + 6)}px`;
  textEl.style.height = "1px"; textEl.style.height = `${textEl.scrollHeight}px`;
}
function placeText(p, value = "") { draw.textAt = p; setField(textEl, value); textEl.hidden = false; positionText(); textEl.focus(); }
function cancelText() {
  if (!textEl.hidden && draw.editing) { draw.objects.push(draw.editing); render(); }
  draw.editing = null; textEl.hidden = true; setField(textEl, "");
}
function commitText() {
  if (textEl.hidden) return;
  const text = textEl.value.replace(/\s+$/, ""); textEl.hidden = true; draw.editing = null;
  if (text.trim()) draw.objects.push({ type: "text", x0: draw.textAt[0], y0: draw.textAt[1], text, colour: draw.colour, size: textSize(), font: draw.font });
  render(); snapshot();
}
textEl.addEventListener("input", positionText);
textEl.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commitText(); } });
const topHit = p => [...draw.objects].reverse().find(o => hit(o, p)) || null;

canvasEl.addEventListener("pointerdown", e => {
  e.preventDefault(); draw.shift = e.shiftKey;
  if (draw.tool === "text") return;
  try { canvasEl.setPointerCapture(e.pointerId); } catch (_) { /* synthetic or lost pointer */ }
  const p = point(e); draw.active = true; draw.start = draw.last = p; draw.moved = false;
  if (draw.tool === "move") {
    const handle = draw.selected && handleAt(draw.selected, p);
    const o = handle ? draw.selected : topHit(p); draw.selected = o; syncDrawTools();
    // Boxes keep x0/y0 as their top-left corner, so the resize handles know which corner is which.
    if (o && (o.x1 !== undefined) && !isLine(o)) { const x0 = Math.min(o.x0, o.x1), x1 = Math.max(o.x0, o.x1), y0 = Math.min(o.y0, o.y1), y1 = Math.max(o.y0, o.y1); Object.assign(o, { x0, x1, y0, y1 }); }
    draw.drag = o ? { o, from: p, handle, center: center(o), orig: { ...o } } : null; render(); return;
  }
  if (draw.selected) { draw.selected = null; }
  if (SHAPES.has(draw.tool)) draw.preview = { type: draw.tool, x0: p[0], y0: p[1], x1: p[0], y1: p[1], colour: draw.colour, size: draw.size, filled: draw.filled };
  else { stroke(p, p); render(); }
});
canvasEl.addEventListener("pointermove", e => {
  if (!draw.active) return; e.preventDefault(); draw.shift = e.shiftKey;
  const p = point(e);
  if (draw.tool === "move") {
    if (!draw.drag) return;
    if (draw.drag.handle) { applyHandle(draw.drag, p); draw.moved = true; render(); return; }
    const dx = p[0] - draw.drag.from[0], dy = p[1] - draw.drag.from[1], { o, orig } = draw.drag;
    o.x0 = orig.x0 + dx; o.y0 = orig.y0 + dy; if (o.x1 !== undefined) { o.x1 = orig.x1 + dx; o.y1 = orig.y1 + dy; }
    draw.moved = true; render(); return;
  }
  if (draw.preview) { const end = constrain(draw.start, p); draw.preview.x1 = end[0]; draw.preview.y1 = end[1]; render(); return; }
  stroke(draw.last, p); draw.last = p; render();
});
function endPointer() {
  if (!draw.active) return; draw.active = false;
  if (draw.tool === "move") { if (draw.moved) snapshot(); draw.drag = null; return; }
  if (draw.preview) {
    const o = draw.preview; draw.preview = null;
    if (Math.hypot(o.x1 - o.x0, o.y1 - o.y0) > 2) draw.objects.push(o);
    render();
  }
  snapshot();
}
// Text is placed on pointer-up so the on-screen keyboard may open (it needs a finished tap).
canvasEl.addEventListener("pointerup", e => {
  if (draw.tool !== "text") { endPointer(); return; }
  commitText();
  const p = point(e), existing = [...draw.objects].reverse().find(o => o.type === "text" && hit(o, p));
  if (existing) {
    draw.objects = draw.objects.filter(o => o !== existing); draw.editing = existing;
    draw.colour = existing.colour; draw.font = existing.font;
    draw.size = Number(Object.keys(TEXT_SIZES).find(k => TEXT_SIZES[k] === existing.size) || draw.size);
    syncDrawTools(); render(); placeText([existing.x0, existing.y0], existing.text);
  } else placeText(p);
});
canvasEl.addEventListener("pointercancel", () => { draw.preview = null; endPointer(); render(); });
addEventListener("keydown", e => {
  if (e.key === "Shift") draw.shift = true;
  if ((e.key === "Delete" || e.key === "Backspace") && draw.selected && $("#editor").open && document.activeElement !== textEl
      && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) { e.preventDefault(); $("#draw-delete").click(); }
});
addEventListener("keyup", e => { if (e.key === "Shift") draw.shift = false; });
const refocusText = () => { if (!textEl.hidden) { positionText(); textEl.focus(); } };
// With Move, a picked shape takes the colour, size, fill or lettering you choose.
function restyleSelected(change) { const o = draw.tool === "move" && draw.selected; if (!o) return false; change(o); render(); snapshot(); return true; }
$$("#draw-tools [data-tool]").forEach(b => b.addEventListener("click", () => {
  if (b.dataset.tool !== "text") commitText();
  draw.tool = b.dataset.tool; if (draw.tool !== "move") draw.selected = null; syncDrawTools(); render();
}));
$$("#draw-tools [data-colour]").forEach(b => b.addEventListener("click", () => {
  draw.colour = b.dataset.colour; if (draw.tool === "eraser") draw.tool = "pen";
  restyleSelected(o => { o.colour = draw.colour; }); syncDrawTools(); refocusText();
}));
$$("#draw-tools [data-size]").forEach(b => b.addEventListener("click", () => {
  draw.size = Number(b.dataset.size);
  restyleSelected(o => { o.size = o.type === "text" ? textSize() : draw.size; }); syncDrawTools(); refocusText();
}));
$$("#draw-tools [data-font]").forEach(b => b.addEventListener("click", () => {
  draw.font = b.dataset.font; restyleSelected(o => { if (o.type === "text") o.font = draw.font; }); syncDrawTools(); refocusText();
}));
$("#draw-filled").addEventListener("click", () => {
  if (!restyleSelected(o => { o.filled = !o.filled; })) draw.filled = !draw.filled; syncDrawTools();
});
$("#draw-delete").addEventListener("click", () => { if (!draw.selected) return; draw.objects = draw.objects.filter(o => o !== draw.selected); draw.selected = null; render(); snapshot(); syncDrawTools(); });
$("#draw-fill").addEventListener("click", () => { commitText(); draw.background = draw.colour; paintBackground(draw.colour); render(); snapshot(); });
$("#draw-undo").addEventListener("click", () => {
  if (!textEl.hidden) { cancelText(); return; }
  if (draw.history.length < 2) return;
  draw.history.pop(); const last = draw.history[draw.history.length - 1];
  layerCtx.putImageData(last.image, 0, 0); draw.objects = clone(last.objects); draw.background = last.background; draw.selected = null; render(); syncDrawTools();
});
// Turning the sheet starts it over, after asking when there is something on it.
$$("#draw-shape [data-shape]").forEach(button => button.addEventListener("click", () => {
  const shape = button.dataset.shape;
  if (shape === sheetShape()) return;
  if ((draw.history.length > 1 || draw.objects.length) && !confirm(`Turn the sheet to ${shape}? This starts the drawing over.`)) return;
  cancelText(); draw.objects = []; draw.selected = null; draw.history = [];
  setShape(shape); paintBackground(draw.background); render(); snapshot();
}));
$("#draw-clear").addEventListener("click", () => { cancelText(); draw.objects = []; draw.selected = null; paintBackground(draw.background); render(); snapshot(); });
// The finished picture, the pen layer on its own, and the objects, for saving.
async function exportDrawing() {
  commitText(); render(false);
  const toBlob = c => new Promise(res => c.toBlob(res, "image/png"));
  const result = { image: await toBlob(canvasEl), imageUrl: canvasEl.toDataURL("image/png"), layer: await toBlob(layer), layerUrl: layer.toDataURL("image/png"),
    objects: JSON.stringify(draw.objects.map(({ w, h, ...o }) => o)), shape: sheetShape() };
  render(); return result;
}
// Keep the text box on the same spot when the canvas changes size (fullscreen, rotating a phone).
if ("ResizeObserver" in window) new ResizeObserver(() => positionText()).observe(canvasEl); else addEventListener("resize", positionText);

export { setupDrawing, setDrawFull, exportDrawing };
