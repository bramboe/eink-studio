import { $, plural } from "./state.js";
import { api } from "./api.js";
import { refresh } from "./navigation.js";

/* ---------- the library as one file ----------
   Saving is a normal download. Bringing one in goes in parts, because Home Assistant refuses very large uploads, and
   the app then adds the items in the background: a large library takes minutes. */
const PART = 4 * 1024 * 1024;
const pick = $("#library-import"), file = $("#library-file"), bar = $("#library-progress"), status = $("#library-status");
const say = text => { status.textContent = text; };
const wait = ms => new Promise(done => setTimeout(done, ms));
const progress = share => { bar.hidden = share == null; if (share != null) bar.value = Math.round(share * 100); };

function report(result) {
  const parts = [[result.items, "item", "items"], [result.playlists, "playlist", "playlists"], [result.rules, "rule", "rules"]].filter(([n]) => n).map(([n, one, many]) => plural(n, one, many));
  const added = parts.length ? `Added ${parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0]}.` : "Nothing was added.";
  say([added, result.rules ? "Rules are off and have no screen yet: open each one, choose its screens and turn it on." : "",
    result.without_source ? `${plural(result.without_source, "item uses", "items use")} a source that is not connected here. Until you connect it, what was on it stays.` : "",
    result.skipped.length ? "Left out:" : ""].filter(Boolean).join(" "));
  if (!result.skipped.length) return;
  const list = document.createElement("ul"), rows = result.skipped.slice(0, 20).map(s => `${s.name}: ${s.reason}`);
  if (result.skipped.length > 20) rows.push(`${result.skipped.length - 20} more`);
  list.append(...rows.map(text => Object.assign(document.createElement("li"), { textContent: text })));
  status.append(list);
}
let following = false;
async function follow() {
  if (following) return; following = true; pick.disabled = true;
  try {
    for (;;) {
      const now = await api("library/import");
      if (now.state === "working") { progress(now.total ? now.done / now.total : 0); say(`Adding ${Math.min(now.done + 1, now.total)} of ${now.total}…`); await wait(700); continue; }
      progress(null);
      if (now.state === "done") { report(now); await refresh("designs", "playlists", "rules", "devices"); }
      else say("The copy could not be added. What was added so far stays in your library.");
      return;
    }
  } catch (error) { progress(null); say(error.message); }
  finally { following = false; pick.disabled = false; }
}
pick.addEventListener("click", () => file.click());
file.addEventListener("change", async () => {
  const chosen = file.files[0]; file.value = ""; if (!chosen) return;
  if (!confirm(`Add everything from “${chosen.name}” to your library? Nothing you have is replaced.`)) return;
  pick.disabled = true;
  try {
    for (let at = 0; at < chosen.size || at === 0; at += PART) {
      progress(at / Math.max(1, chosen.size)); say("Sending the file…");
      await api(`library/import?offset=${at}`, { method: "PUT", body: chosen.slice(at, at + PART) });
    }
    await api("library/import", { method: "POST" });
  } catch (error) { progress(null); say(error.message); pick.disabled = false; return; }
  await follow();
});
/* Settings opened again while it goes on: show where it is. */
$("#settings-toggle").addEventListener("click", async () => {
  if (following) return;
  say(""); progress(null);
  try { if ((await api("library/import")).state === "working") await follow(); } catch (_) { /* says so when you try */ }
});
