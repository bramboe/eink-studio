"""An Obsidian vault on a NAS, or in Obsidian Sync."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from fastapi.testclient import TestClient
from smbprotocol.exceptions import SMBOSError

from eink_studio import vault
from eink_studio.config import Settings
from eink_studio.main import create_app
from eink_studio.vault_sources import Account, Nas, VaultError, _parse_address

SCREEN = "---\neink: note\n---\nHello"

# Does what Obsidian's program does, as far as the app looks at it.
PROGRAM = r"""
const fs = require("fs"), path = require("path"), args = process.argv.slice(2), home = process.env.XDG_CONFIG_HOME;
const option = name => (args.find(a => a.startsWith(`--${name}=`)) || "").split("=").slice(1).join("=");
const stdin = () => fs.readFileSync(0, "utf8"), token = path.join(home, "obsidian-headless", "auth_token");
const fail = (text, code = 1) => { console.error(text); process.exit(code); };
fs.appendFileSync(path.join(__dirname, "calls"), JSON.stringify({ args, env: Object.keys(process.env) }) + "\n");
if (args[0] === "login") {
  const password = stdin();
  if (password !== "right" && password !== "right2") fail("Login failed: s [Error]: x {\n  error: 'Login failed, please check your email and password.'\n}", 2);
  if (password === "right2" && option("mfa") !== "123456") process.exit(0);
  fs.mkdirSync(path.dirname(token), { recursive: true }); fs.writeFileSync(token, option("email"));
} else if (!fs.existsSync(token)) fail('No account logged in. Run "ob login" first.', 2);
else if (args[0] === "sync-list-remote") console.log(JSON.stringify({ vaults: [{ id: "a1", name: "Home" }], shared: [{ id: "b2", name: "Locked" }] }));
else if (args[0] === "sync-setup") {
  if (option("vault") === "b2") { const p = stdin(); if (!p) fail("Password not provided.", 2); if (p !== "key") fail("Failed to validate password.", 2); }
  fs.mkdirSync(option("path"), { recursive: true });
} else if (args[0] === "sync") {
  if (fs.existsSync(path.join(__dirname, "down"))) fail("Sync failed: TypeError: fetch failed");
  fs.writeFileSync(path.join(option("path"), "House.md"), "---\neink: note\n---\nHello"); console.log("Fully synced");
} else if (args[0] === "logout") fs.rmSync(token);
"""


class Server(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.data = self.temp / "data"
        self.data.mkdir()
        settings = Settings(
            data_dir=self.data,
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        installer = patch("eink_studio.main.ensure_integration")
        installer.start()
        self.addCleanup(installer.stop)
        self.client = TestClient(create_app(settings))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def post(self, path, **payload):
        return self.client.post("/api/sources/obsidian/" + path, json=payload)

    def connect(self, **payload):
        answer = self.post("connect", **payload)
        if vault._running:
            vault._running.join()
        return answer

    def status(self):
        return self.client.get("/api/sources/obsidian/status").json()


class OnANas(Server):
    LOGIN = {"address": "nas/notes/Vault", "username": "reader", "password": "secret"}

    def setUp(self):
        super().setUp()
        self.shares = self.temp / "nas"
        self.folder = self.shares / "notes" / "Vault"
        (self.folder / "Food").mkdir(parents=True)
        (self.folder / ".obsidian").mkdir()
        (self.folder / ".obsidian" / "hidden.md").write_text("x")
        (self.folder / "Food" / "Soupe épicée.md").write_text("soup")
        (self.folder / "House.md").write_text(SCREEN)
        for name, stand_in in (("scandir", self.scandir), ("open_file", self.open_file)):
            fake = patch(f"smbclient.{name}", stand_in)
            fake.start()
            self.addCleanup(fake.stop)

    def local(self, path, password):
        if password != "secret":
            raise SMBOSError(0xC000006D, path)
        host, share, *below = path.removeprefix("\\\\").split("\\")
        if not (self.shares / share).is_dir():
            raise SMBOSError(0xC0000225, path)
        target = self.shares.joinpath(share, *below)
        if not target.exists():
            raise SMBOSError(0xC0000034, path)
        return target

    def scandir(self, path, *, password, **_):
        return os.scandir(self.local(path, password))

    def open_file(self, path, *, mode, share_access, password, **_):
        return self.local(path, password).open(mode)

    def test_choose_a_folder_and_keep_a_copy(self):
        shown = self.post("nas/browse", **{**self.LOGIN, "address": r"\\nas\notes"}).json()
        self.assertEqual(
            (shown["folders"], shown["parent"], shown["vault"]), (["//nas/notes/Vault"], None, False)
        )
        shown = self.post("nas/browse", **{**self.LOGIN, "address": shown["folders"][0]}).json()
        self.assertEqual((shown["parent"], shown["vault"]), ("//nas/notes", True))
        self.assertEqual(shown["folders"], ["//nas/notes/Vault/Food"])

        self.assertEqual(self.connect(type="nas", **self.LOGIN).status_code, 200)
        status = self.status()
        self.assertEqual((status["type"], status["folder"], status["notes"]), ("nas", "//nas/notes/Vault", 2))
        self.assertNotIn("secret", json.dumps(status))
        self.assertEqual((self.data / "obsidian.json").stat().st_mode & 0o077, 0)
        self.assertEqual((self.data / "obsidian/Food/Soupe épicée.md").read_text(), "soup")
        self.assertFalse((self.data / "obsidian/.obsidian").exists())
        self.assertEqual(len(self.client.get("/api/sources/obsidian/screens").json()), 1)

        # Off for a while: the copy stays, and it says so.
        self.folder.rename(self.shares / "away")
        self.assertIn("not on your NAS", self.post("sync").json()["error"])
        self.assertTrue((self.data / "obsidian/House.md").exists())
        (self.shares / "away").rename(self.folder)
        (self.folder / "House.md").unlink()
        self.assertIsNone(self.post("sync").json()["error"])
        self.assertFalse((self.data / "obsidian/House.md").exists())

    def test_the_saved_password_is_only_for_the_same_nas_and_user(self):
        self.connect(type="nas", **self.LOGIN)
        again = {**self.LOGIN, "password": ""}
        self.assertEqual(self.post("nas/browse", **again).status_code, 200)
        for change in ({"address": "other/notes"}, {"username": "someone"}):
            with self.subTest(change):
                self.assertIn(
                    "Enter the password", self.post("nas/browse", **{**again, **change}).json()["detail"]
                )

    def test_says_what_is_wrong_and_keeps_what_worked(self):
        self.connect(type="nas", **self.LOGIN)
        (self.folder.parent / "Empty").mkdir()
        for change, message in (
            ({"password": "wrong"}, "does not accept"),
            ({"address": "nas/nothing"}, "no shared folder “nothing”"),
            ({"address": "nas/notes/Nope"}, "not on your NAS"),
            ({"address": "nas/notes/Empty"}, "no notes"),
            ({"address": "nas"}, "such as nas/notes"),
            ({"username": " "}, "user name"),
        ):
            with self.subTest(change):
                answer = self.connect(type="nas", **{**self.LOGIN, **change})
                self.assertEqual(answer.status_code, 422)
                self.assertIn(message, answer.json()["detail"])
        self.assertEqual(self.status()["folder"], "//nas/notes/Vault")

    def test_addresses(self):
        for text in ("nas/a/b", "smb://nas/a/b/", r"\\nas\a\b", " //nas/a/b"):
            self.assertEqual(_parse_address(text), ("nas", "a", ["b"]))
        for text in ("", None, "user@nas/a", "nas/../a", "nas/a/..", "nas/a*", "na s/a"):
            with self.subTest(text), self.assertRaises(VaultError):
                _parse_address(text)

    def test_names_from_the_nas_cannot_leave_the_copy(self):
        def entry(name):
            return SimpleNamespace(
                name=name,
                is_dir=lambda **_: False,
                is_symlink=lambda: False,
                stat=lambda **_: os.stat(self.temp),
            )

        names = [entry(name) for name in ("../../out.md", r"..\out.md", "good.md")]
        with patch("smbclient.scandir", lambda *_, **__: names), Nas("nas/notes", "u", "p") as nas:
            self.assertEqual(list(nas.notes()), ["good.md"])


@unittest.skipUnless(Account.available(), "needs Node.js 22")
class InObsidianSync(Server):
    LOGIN = {"email": "someone@example.com", "password": "right"}

    def setUp(self):
        super().setUp()
        self.tool = self.temp / "tool"
        self.tool.mkdir()
        (self.tool / "cli.js").write_text(PROGRAM)
        for change in (
            patch.object(Account, "_program", lambda _: str(self.tool / "cli.js")),
            patch.dict(os.environ, {"SUPERVISOR_TOKEN": "not-a-real-token"}),
        ):
            change.start()
            self.addCleanup(change.stop)
        self.account = self.data / "obsidian-sync"

    def calls(self):
        return [json.loads(line) for line in (self.tool / "calls").read_text().splitlines()]

    def signed_in(self):
        return self.client.get("/api/sources/obsidian/account").json()["signed_in"]

    def test_sign_in_choose_a_vault_and_disconnect(self):
        self.assertFalse(self.signed_in())
        self.assertEqual(self.post("account", **self.LOGIN).json(), {"signed_in": True, "needs": None})
        found = self.client.get("/api/sources/obsidian/account/vaults").json()
        self.assertEqual([v["name"] for v in found], ["Home", "Locked"])
        self.assertEqual(self.connect(type="account", vault="a1").status_code, 200)
        status = self.status()
        self.assertEqual((status["folder"], status["notes"], status["error"]), ("Home", 1, None))
        look = next(c["args"] for c in self.calls() if c["args"][0] == "sync-config")
        self.assertIn("--mode=mirror-remote", look)
        # No password on a command line or on disk, and nothing of Home Assistant for the program.
        self.assertNotIn("right", json.dumps([c["args"] for c in self.calls()]))
        self.assertFalse(any("SUPERVISOR_TOKEN" in c["env"] for c in self.calls()))
        self.assertFalse(any(b"right" in p.read_bytes() for p in self.data.rglob("*") if p.is_file()))

        (self.tool / "down").touch()
        self.assertIn("could not be reached", self.post("sync").json()["error"])
        self.assertTrue((self.data / "obsidian/House.md").exists())
        self.client.delete("/api/sources/obsidian")
        self.assertEqual(self.calls()[-1]["args"], ["logout"])
        self.assertFalse(self.account.exists() or (self.data / "obsidian").exists())

    def test_a_code_and_a_wrong_password(self):
        self.assertIn(
            "check your email", self.post("account", **{**self.LOGIN, "password": "no"}).json()["detail"]
        )
        login = {**self.LOGIN, "password": "right2"}
        self.assertEqual(self.post("account", **login).json()["needs"], "code")
        self.assertFalse(self.signed_in())
        self.assertTrue(self.post("account", **login, code="123 456").json()["signed_in"])
        for wrong in ({"email": "--json"}, {"email": ""}, {"password": ""}, {"code": "--x=1; ls"}):
            with self.subTest(wrong):
                self.assertEqual(self.post("account", **{**self.LOGIN, **wrong}).status_code, 422)

    def test_a_vault_with_its_own_password(self):
        self.post("account", **self.LOGIN)
        self.assertEqual(self.connect(type="account", vault="b2").json()["needs"], "password")
        self.assertFalse(self.status()["connected"])
        wrong = self.connect(type="account", vault="b2", password="no")
        self.assertIn("not the encryption password", wrong.json()["detail"])
        self.assertEqual(self.connect(type="account", vault="b2", password="key").status_code, 200)
        self.assertEqual(self.status()["folder"], "Locked")
        self.connect(type="account", vault="a1")  # another one from the same account
        self.assertEqual([p.name for p in (self.account / "vaults").iterdir()], ["a1"])
        for vault_id in ("../x", "c3", None):
            with self.subTest(vault_id):
                self.assertEqual(self.connect(type="account", vault=vault_id).status_code, 422)

    def test_a_change_of_mind_leaves_the_connection_alone(self):
        self.post("account", **self.LOGIN)
        self.connect(type="account", vault="a1")
        self.post("account", **{**self.LOGIN, "email": "other@example.com"})
        self.assertTrue((self.account / "signing-in").exists())
        self.client.delete("/api/sources/obsidian/account")
        self.assertFalse((self.account / "signing-in").exists())
        self.assertIsNone(self.post("sync").json()["error"])

    def test_another_source_signs_out(self):
        self.post("account", **self.LOGIN)
        self.connect(type="account", vault="a1")
        share = self.temp / "share"
        share.mkdir()
        (share / "Note.md").write_text(SCREEN)
        with patch.dict(os.environ, {"EINK_STUDIO_VAULTS": str(share)}):
            self.assertEqual(self.connect(folder=str(share)).status_code, 200)
        self.assertEqual(self.calls()[-1]["args"], ["logout"])
        self.assertFalse(self.account.exists())
        self.assertEqual(os.listdir(self.data / "obsidian"), ["Note.md"])


class WithoutNode(unittest.TestCase):
    def test_says_what_is_missing(self):
        with patch.object(shutil, "which", return_value=None), tempfile.TemporaryDirectory() as folder:
            with patch.object(Path, "home", return_value=Path(folder)):
                self.assertFalse(Account.available())
                with self.assertRaisesRegex(VaultError, "Node.js 22"):
                    Account(Path(folder)).sign_in("someone@example.com", "x")


if __name__ == "__main__":
    unittest.main()
