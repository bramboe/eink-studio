/* A row you drag by its grip, or move with the up and down arrow keys. `moved` hears its new place in the list. */
export function movable(row, grip, moved) {
  const place = () => [...row.parentElement.children].indexOf(row);
  grip.onkeydown = e => {
    const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (!by) return;
    e.preventDefault(); moved(place() + by);
  };
  grip.onpointerdown = e => {
    if (e.button) return;
    e.preventDefault(); grip.setPointerCapture(e.pointerId); row.classList.add("dragging");
    const box = row.parentElement, body = row.closest(".sheet-body");
    grip.onpointermove = m => {
      const edge = body.getBoundingClientRect();
      if (m.clientY < edge.top + 40) body.scrollTop -= 12; else if (m.clientY > edge.bottom - 40) body.scrollTop += 12;
      const before = [...box.children].find(r => { if (r === row) return false; const b = r.getBoundingClientRect(); return m.clientY < b.top + b.height / 2; });
      // Moving the row in the page would drop the pointer, so its neighbours move around it.
      if (before) { while (row.nextElementSibling !== before) { if (row.compareDocumentPosition(before) & Node.DOCUMENT_POSITION_FOLLOWING) row.before(row.nextElementSibling); else row.after(row.previousElementSibling); } }
      else while (row.nextElementSibling) row.before(row.nextElementSibling);
    };
    grip.onpointerup = grip.onpointercancel = () => {
      grip.onpointermove = grip.onpointerup = grip.onpointercancel = null; row.classList.remove("dragging");
      moved(place());
    };
  };
}
