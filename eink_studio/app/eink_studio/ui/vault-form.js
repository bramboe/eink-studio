import { $, $$, ago, plural, setField } from "./state.js";
import { api, json, toast } from "./api.js";

/* Connecting an Obsidian vault. First where it is, then the steps that belong to that place. */
const KINDS = [["nas", "NAS"], ["account", "Obsidian account"], ["folder", "Home Assistant folder"]];
const field = (name, label, attrs) => `<label class="fld" data-name="${name}"><span class="lbl">${label}</span><input name="${name}" class="in" ${attrs}></label>`;
const secret = 'type="password" required autocomplete="off"';

/* Fills the form and returns what opens it. */
export function vaultForm(form, { close, done }) {
  form.innerHTML = `<div class="note-tabs" role="group" aria-label="Where is your vault?">${KINDS.map(([id, label]) => `<button type="button" class="btn" data-kind="${id}">${label}</button>`).join("")}</div>
    <fieldset class="vault-kind" data-kind="nas">
      ${field("address", "Address of your NAS", 'type="text" required autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="192.168.1.20"')}
      ${field("username", "User name on the NAS", 'type="text" required autocomplete="off" autocapitalize="none" spellcheck="false"')}
      ${field("password", "Password", secret)}
    </fieldset>
    <fieldset class="vault-kind" data-kind="account">
      <div class="vault-kind sign-in">
        ${field("email", "Email address of your Obsidian account", 'type="email" required autocomplete="off"')}
        ${field("account_password", "Password", secret)}
        ${field("code", "Code from your authenticator app", 'type="text" required inputmode="numeric" autocomplete="one-time-code"')}
      </div>
      ${field("encryption", "Encryption password of this vault", secret)}
    </fieldset>
    <fieldset class="vault-kind" data-kind="folder">${field("folder", "Folder of your vault", 'type="text" required autocomplete="off" placeholder="/share/obsidian"')}</fieldset>
    <div class="folder-list" role="group"></div>
    <p class="hint vault-hint" role="status"></p>
    <div class="form-actions"><button type="button" class="btn text other" hidden></button><span class="grow"></span><button type="button" class="btn text cancel">Cancel</button><button class="btn pri"></button></div>`;
  const input = name => $(`[name=${name}]`, form), list = $(".folder-list", form), hint = $(".vault-hint", form), go = $(".btn.pri", form), other = $(".other", form);
  // `opened`: the NAS showed this folder. `atTop`: it showed which folders it shares, and one is still to be chosen.
  // `step`: how far signing in is. `turn`: answers to a place you left are dropped.
  let kind, saved = {}, opened = null, atTop = false, blocked = false, step = "", vault = null, turn = 0;
  const say = text => { hint.textContent = text; };
  const show = (name, on) => { const box = input(name).closest(".fld"); box.hidden = !on; input(name).disabled = !on; };
  const rows = (label, items) => {
    list.setAttribute("aria-label", label);
    list.replaceChildren(...items.map(([text, run, pressed]) => { const b = document.createElement("button"); b.type = "button"; b.textContent = text; if (pressed !== undefined) b.setAttribute("aria-pressed", String(pressed)); b.onclick = () => run(b); return b; }));
  };
  const offer = (text, run) => { other.hidden = !text; other.textContent = text || ""; other.onclick = run || null; };
  const button = () => { go.disabled = blocked || (kind === "nas" && atTop); go.textContent = kind === "nas" && !opened ? "Open" : kind === "account" && step !== "vaults" ? "Sign in" : "Connect"; };
  const base = path => path.split("/").pop();

  /* Folders to click through; the field shows where you are. */
  function folders(here, visit) {
    rows("Folders", [...(here.folder ? [["‹ Back", () => visit(here.parent || "")]] : []), ...here.folders.map(path => [here.folder ? base(path) : path, () => visit(path)])]);
    if (here.folder) say(here.vault ? "This folder has notes. Press Connect to use it." : here.folders.length ? "Open the folder with your notes, or press Connect to use this one and all below it." : "This folder has no notes.");
  }
  async function visitFolder(path) {
    const mine = turn;
    let here;
    try { here = await api("sources/obsidian/browse?folder=" + encodeURIComponent(path || "")); }
    catch (e) { if (mine !== turn) return; if (path) await visitFolder(""); say(e.message); return; }
    if (mine !== turn) return;
    setField(input("folder"), here.folder || "");
    say("Folders of Home Assistant itself, and network storage you added there with Share as its use.");
    folders(here, visitFolder);
  }
  const login = on => { show("username", on); show("password", on); };
  const nas = address => ({ type: "nas", address, username: input("username").disabled ? "" : input("username").value, password: input("password").disabled ? "" : input("password").value });
  /* What the NAS shows here. It is asked without a password first; the fields for that come when it wants one. */
  async function visitNas(address) {
    if (!address) return findNas();
    const mine = ++turn; say("Opening…");
    const here = await api("sources/obsidian/nas/browse", json("POST", nas(address)));
    if (mine !== turn) return;
    if (here.needs) {
      setField(input("address"), address.replace(/^\/\//, "")); opened = null; atTop = false; rows("Folders", []); offer();
      login(true); button(); input("username").focus();
      say(`${here.reason}. A user that can only read is enough. The password stays in the app and its backups.`);
      return;
    }
    atTop = !here.parent; opened = atTop ? null : here.folder;
    setField(input("address"), here.folder.replace(/^\/\//, "")); button();
    folders(here, path => visitNas(path).catch(e => say(e.message)));
    if (atTop) say(here.folders.length ? "Choose the shared folder with your notes." : "This NAS shares no folders with this user.");
    offer(input("username").disabled && "Sign in to this NAS", () => { offer(); login(true); nasChanged(); input("username").focus(); });
  }
  /* The computers in the network that share folders. Another one can still be typed. */
  async function findNas() {
    const mine = ++turn; opened = null; atTop = false; offer(); login(false); rows("Computers", []);
    ["address", "username", "password"].forEach(name => setField(input(name), "")); button(); say("Looking for a NAS in your network…");
    let found = [], trouble = "";
    try { found = await api("sources/obsidian/nas"); } catch (e) { trouble = `${e.message}. `; }
    if (mine !== turn) return;
    rows("Computers", found.map(({ address, name }) => [name === address ? address : `${name} · ${address}`, () => visitNas(address).catch(e => { setField(input("address"), address); say(e.message); })]));
    if (!input("address").value) say(found.length ? "These computers share folders. Choose yours, or type its address." : `${trouble}No NAS found. Type its address, and check that SMB is on. A NAS in another network is not found by itself.`);
  }
  function nasChanged() { turn++; opened = null; atTop = false; rows("Folders", []); say(""); button(); }
  ["address", "username", "password"].forEach(name => input(name).addEventListener("input", nasChanged));

  function account(next) {
    step = next; vault = null;
    $(".sign-in", form).hidden = step === "vaults";
    ["email", "account_password"].forEach(name => show(name, step !== "vaults"));
    show("code", step === "code"); show("encryption", false);
    offer(step === "vaults" && "Use another account", () => { account("sign-in"); say(""); input("email").focus(); }); rows("Vaults", []); button();
  }
  async function vaults() {
    const mine = turn; account("vaults"); say("Looking for your vaults…");
    const found = await api("sources/obsidian/account/vaults");
    if (mine !== turn) return;
    rows("Vaults", found.map(v => [v.name, b => {
      vault = v.id; show("encryption", false); say("");
      $$("button", list).forEach(x => x.setAttribute("aria-pressed", String(x === b)));
    }, false]));
    if (found.length === 1) $("button", list).click();
    say(found.length ? "Choose the vault with your screen notes." : "This account has no vault in Obsidian Sync.");
  }

  async function choose(next) {
    kind = next; turn++; opened = null; atTop = blocked = false; offer(); rows("Folders", []); say("");
    $$(".note-tabs button", form).forEach(b => b.setAttribute("aria-pressed", String(b.dataset.kind === kind)));
    $$("fieldset", form).forEach(f => { f.hidden = f.disabled = f.dataset.kind !== kind; });
    button();
    const mine = turn;
    if (kind === "folder") return visitFolder(saved.type === "folder" ? saved.folder : "");
    if (kind === "nas") {
      const known = saved.type === "nas";
      input("password").required = !(known && saved.username); input("password").placeholder = known && saved.username ? "Leave empty to keep the saved one" : "";
      if (!known) return findNas();
      login(!!saved.username); setField(input("username"), saved.username || ""); setField(input("address"), saved.folder.replace(/^\/\//, ""));
      return visitNas(saved.folder);
    }
    account("sign-in"); say("Checking…");
    const here = await api("sources/obsidian/account");
    if (mine !== turn) return;
    if (!here.available) { blocked = true; button(); $("fieldset[data-kind=account]", form).hidden = true; say("Signing in works in the Home Assistant app. Here it needs Node.js 22 or later on this computer."); return; }
    if (here.signed_in) return vaults();
    say("For vaults in Obsidian Sync, a paid service of Obsidian. The app downloads Obsidian’s own sync program (a beta) the first time, and does not keep your password.");
  }
  $$(".note-tabs button", form).forEach(b => b.onclick = () => choose(b.dataset.kind).catch(e => say(e.message)));

  const clear = () => { turn++; form.reset(); say(""); };
  const cancel = () => { if (kind === "account") api("sources/obsidian/account", { method: "DELETE" }).catch(() => {}); clear(); close(); };
  $(".cancel", form).onclick = cancel;
  async function connect(payload) {
    say("Connecting…");
    const answer = await api("sources/obsidian/connect", json("POST", payload));
    if (answer.needs) { show("encryption", true); input("encryption").focus(); say("This vault has its own encryption password. The app turns it into a key and keeps only that."); return; }
    clear(); await done();
  }
  form.onsubmit = async e => {
    e.preventDefault(); go.disabled = true;
    try {
      if (kind === "folder") await connect({ type: kind, folder: input("folder").value });
      else if (kind === "nas") await (opened ? connect(nas(opened)) : visitNas(input("address").value));
      else if (step === "vaults") { if (vault) await connect({ type: kind, vault, password: input("encryption").value }); else say("Choose a vault first."); }
      else {
        say("Signing in… The first time this can take a minute.");
        const answer = await api("sources/obsidian/account", json("POST", { email: input("email").value, password: input("account_password").value, code: input("code").value }));
        if (answer.needs) { account("code"); input("code").focus(); say("Your account asks for a code."); }
        else { setField(input("account_password"), ""); setField(input("code"), ""); await vaults(); }
      }
    } catch (err) { say(err.message); }
    finally { button(); }
  };
  return async () => {
    const mine = ++turn;
    saved = await api("sources/obsidian/status");
    if (mine === turn) await choose(saved.type || "nas"); // unless a place was clicked meanwhile
  };
}

/* When the notes were last looked at, with a way to look now. The first copy of a vault can take a while. */
export function vaultLine(row, s, again) {
  let line = $(".vault-line", row);
  if (!line) { line = document.createElement("div"); line.className = "vault-line"; $(".source-main", row).after(line); }
  line.hidden = !s.connected; if (!s.connected) return;
  line.innerHTML = `<p class="hint grow"></p><button type="button" class="btn text">Check now</button>`;
  const text = $("p", line), look = $("button", line), from = s.type === "account" ? `the vault ${s.folder} in Obsidian Sync` : s.folder.replace(/^\/\//, "");
  if (!s.checked_at && !s.error) {
    text.textContent = `Copying your notes from ${from}…`; look.hidden = true;
    setTimeout(() => { if (line.isConnected) again().catch(() => {}); }, 2000);
    return;
  }
  const copy = `${plural(s.notes, "note", "notes")} copied from ${from}`;
  text.textContent = s.error ? `${s.error}. ${s.checked_at ? `Your screens use the copy from ${ago(s.checked_at)}.` : "There is no copy yet."}` : `${copy}. Checked ${ago(s.checked_at)}, and again every 5 minutes.`;
  look.onclick = async () => {
    look.disabled = true; text.textContent = "Looking for changes…";
    try { await api("sources/obsidian/sync", { method: "POST" }); } catch (err) { toast(err.message); }
    again().catch(() => {});
  };
}
/* Screen notes to copy into Obsidian: the look and the content are both set there. */
export function noteExamples() {
  const box = document.createElement("details"); box.className = "note-examples";
  box.innerHTML = `<summary>Example screen notes</summary><p class="hint">Copy one into a new note in Obsidian and change the names to yours. Then choose that note in a new Obsidian item.</p>
    <div class="note-tabs" role="group" aria-label="Example"></div><textarea class="in" readonly rows="13" aria-label="Example note" spellcheck="false"></textarea>
    <div class="form-actions"><span class="grow"></span><button type="button" class="btn tint">Copy</button></div>`;
  const text = $("textarea", box), tabs = $(".note-tabs", box);
  box.addEventListener("toggle", async () => {
    if (!box.open || tabs.children.length) return;
    try {
      (await api("sources/obsidian/examples")).forEach((example, i) => {
        const b = document.createElement("button"); b.type = "button"; b.className = "btn"; b.textContent = example.name;
        b.onclick = () => { setField(text, example.text); $$("button", tabs).forEach(x => x.setAttribute("aria-pressed", String(x === b))); };
        tabs.append(b); if (!i) b.click();
      });
    } catch (e) { toast(e.message); }
  });
  $(".btn.tint", box).onclick = () => {
    // Not navigator.clipboard: Home Assistant is often opened over plain http, where browsers leave it out.
    text.focus(); text.select(); toast(document.execCommand("copy") ? "Copied. Paste it into a note in Obsidian." : "Selected. Copy it with your keyboard.");
  };
  return box;
}
