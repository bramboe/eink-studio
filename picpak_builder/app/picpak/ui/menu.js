import { icon, esc, $$, setField } from "./state.js";

/* ---------- menu (ha-button-menu pattern) ---------- */
let openMenu = null;
export function trackMenu(menu) { openMenu=menu; }
function closeMenu() { if (!openMenu) return; const { m, anchor, onClose } = openMenu; openMenu = null; m.remove(); anchor.setAttribute("aria-expanded", "false"); if (onClose) onClose(); }
function showMenu(anchor, list, { title, onClose } = {}) {
  closeMenu(); const m = document.createElement("div"); m.className = "menu"; m.setAttribute("role", "menu");
  if (title) { const h = document.createElement("div"); h.className = "mh"; h.textContent = title; m.append(h); }
  list.forEach(it => {
    if (it === "-") { const d = document.createElement("div"); d.className = "sep"; m.append(d); return; }
    const b = document.createElement("button"), chk = it.check !== undefined; b.type = "button"; b.className = "mi" + (it.accent ? " accent" : ""); b.setAttribute("role", chk ? "menuitemcheckbox" : "menuitem"); if (chk) b.setAttribute("aria-checked", String(it.check));
    b.innerHTML = (chk ? `<span class="cb">${icon("check")}</span>` : it.icon ? icon(it.icon) : "") + `<span class="t">${esc(it.label)}</span>` + (it.meta ? `<span class="m">${esc(it.meta)}</span>` : "");
    b.onclick = e => { e.stopPropagation(); if (chk) { const v = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", String(v)); it.run(v); } else { closeMenu(); it.run(); } };
    m.append(b);
  });
  (anchor.closest("dialog") || document.body).append(m); const r = anchor.getBoundingClientRect(), mw = m.offsetWidth, mh = m.offsetHeight; let top = r.bottom + 6; if (top + mh > innerHeight - 8) top = Math.max(8, r.top - mh - 6);
  m.style.top = top + "px"; m.style.left = Math.max(8, Math.min(r.right - mw, innerWidth - mw - 8)) + "px"; anchor.setAttribute("aria-expanded", "true"); openMenu = { m, anchor, onClose }; (m.querySelector(".mi") || m).focus();
}
document.addEventListener("click", e => { if (openMenu && !openMenu.m.contains(e.target) && !openMenu.anchor.contains(e.target)) closeMenu(); });
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && openMenu) { const a = openMenu.anchor; closeMenu(); a.focus(); }
  if (openMenu && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); const its = [...openMenu.m.querySelectorAll(".mi")], i = its.indexOf(document.activeElement); its[(i + (e.key === "ArrowDown" ? 1 : -1) + its.length) % its.length].focus(); }
});
$$(".col,#page-rules").forEach(c => c.addEventListener("scroll", closeMenu, { passive: true }));
addEventListener("resize", closeMenu);

/* ---------- HA-style select: a filled field that opens a menu instead of the native popup ---------- */

function openSelectMenu(select, btn, fld) {
  closeMenu();
  const m = document.createElement("div"); m.className = "menu select-menu"; m.setAttribute("role", "listbox");
  [...select.options].forEach(o => {
    const b = document.createElement("button"); b.type = "button"; b.className = "mi"; b.setAttribute("role", "option"); b.setAttribute("aria-selected", String(o.selected)); b.disabled = o.disabled;
    b.innerHTML = `<span class="t">${esc(o.textContent)}</span>`;
    b.onclick = e => {
      e.stopPropagation(); closeMenu();
      if (select.value !== o.value) { setField(select, o.value); select.dispatchEvent(new Event("input", { bubbles: true })); select.dispatchEvent(new Event("change", { bubbles: true })); }
      btn.focus();
    };
    m.append(b);
  });
  (btn.closest("dialog") || document.body).append(m);
  const r = fld.getBoundingClientRect(); m.style.minWidth = `${r.width}px`; m.style.maxWidth = `${Math.max(r.width, 320)}px`;
  const mh = m.offsetHeight, mw = m.offsetWidth; let top = r.bottom + 2; if (top + mh > innerHeight - 8) top = Math.max(8, r.top - mh - 2);
  m.style.top = `${top}px`; m.style.left = `${Math.max(8, Math.min(r.left, innerWidth - mw - 8))}px`;
  fld.classList.add("open"); btn.setAttribute("aria-expanded", "true");
  openMenu = { m, anchor: btn, onClose: () => fld.classList.remove("open") };
  (m.querySelector('[aria-selected="true"]:not(:disabled)') || m.querySelector(".mi:not(:disabled)"))?.focus();
}
function enhanceSelect(select) {
  if (select._syncSel) return;
  const fld = select.closest(".fld"); if (!fld) return;
  fld.classList.add("select");
  const btn = document.createElement("button"); btn.type = "button"; btn.className = "sel-btn"; btn.setAttribute("aria-haspopup", "listbox"); btn.setAttribute("aria-expanded", "false");
  select.before(btn); select.tabIndex = -1; select.setAttribute("aria-hidden", "true");
  const sync = () => { const o = select.selectedOptions[0]; btn.textContent = o ? o.textContent : ""; btn.disabled = select.disabled; };
  select._syncSel = sync; sync();
  new MutationObserver(sync).observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
  select.addEventListener("change", sync);
  btn.addEventListener("click", e => { e.preventDefault(); if (openMenu && openMenu.anchor === btn) return closeMenu(); openSelectMenu(select, btn, fld); });
  btn.addEventListener("keydown", e => { if (["ArrowDown", "ArrowUp", " ", "Enter"].includes(e.key) && !openMenu) { e.preventDefault(); openSelectMenu(select, btn, fld); } });
}
const enhanceAll = () => $$("select.in").forEach(enhanceSelect);
new MutationObserver(enhanceAll).observe(document.body, { childList: true, subtree: true });
enhanceAll();

export { openMenu, closeMenu, showMenu };
