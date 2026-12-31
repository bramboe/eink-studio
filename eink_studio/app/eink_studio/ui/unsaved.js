import { $ } from "./state.js";

/* ---------- unsaved work ----------
   Closing a window or leaving a page never throws away what you typed without asking. A form says that it has
   something to lose with data-dirty="true"; one question covers every way out: the buttons, Escape, a click beside
   the window and the back button. */
const ASK = "Discard unsaved changes?";
const PAGE_FORM = "#screen-detail form[data-dirty='true']";
/* The page you are on. After a yes the form counts as clean, so nothing asks a second time. */
export function mayLeavePage() {
  const form = $(PAGE_FORM);
  if (!form) return true;
  if (!confirm(ASK)) return false;
  form.dataset.dirty = "false"; return true;
}
/* A form in a window or in the page: dirty() tells whether closing it loses something. */
export const mayDrop = dirty => !dirty || confirm(ASK);

/* Close a window the way Escape does, so a window that wants to ask can stop it. */
export function askToClose(dialog) {
  if (dialog.dispatchEvent(new Event("cancel", { cancelable: true }))) dialog.close();
}
/* A click beside a window closes it. Not when the press began inside, as when you select text and let go outside. */
export function closeBeside(dialog) {
  let began = false;
  dialog.addEventListener("pointerdown", e => { began = e.target === dialog; });
  dialog.addEventListener("click", e => { if (e.target === dialog && began) askToClose(dialog); began = false; });
}
