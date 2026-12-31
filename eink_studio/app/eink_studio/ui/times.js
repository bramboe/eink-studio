/* Times, the same everywhere: 24 hours, and with the day when it is not today. */
const HM = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
export const clock = value => value ? new Date(value).toLocaleTimeString([], HM) : "";
export const later = value => !!value && Date.parse(value) > Date.now();
const dayOf = date => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
/* "14:32", "yesterday 14:32", "28 Dec 14:32". */
export function dayTime(value) {
  const at = new Date(value); if (Number.isNaN(at.getTime())) return "";
  const days = Math.round((dayOf(new Date()) - dayOf(at)) / 864e5);
  if (days === 0) return clock(at);
  if (days === 1) return "yesterday " + clock(at);
  if (days === -1) return "tomorrow " + clock(at);
  const year = at.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" };
  return at.toLocaleDateString([], { day: "numeric", month: "short", ...year }) + " " + clock(at);
}
