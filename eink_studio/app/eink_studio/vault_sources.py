"""Where the notes of an Obsidian vault come from, besides a folder of Home Assistant: a NAS, or Obsidian Sync.

Both are only read. A NAS is reached over SMB with the user's own account. For Obsidian Sync there is Obsidian's own
program without a window (Obsidian Headless): it signs in, and keeps a folder equal to the vault. Its licence does not
let us ship it, so it is fetched from Obsidian's npm package the first time someone signs in.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from contextlib import suppress
from pathlib import Path, PurePosixPath
from threading import RLock

from . import nas_search

# The libraries for a NAS tell every step, dozens of lines at each look, and at "debug" the messages themselves.
for _name in ("smbclient", "smbprotocol", "spnego"):
    logging.getLogger(_name).setLevel(logging.WARNING)

MAX_NOTE = 1024 * 1024
MAX_NOTES = 20_000


class VaultError(Exception):
    """Something about the vault or a note that the user can act on."""


class NeedsLogin(VaultError):
    """The NAS lets no one in without a user name and password."""


# ---------- a NAS ----------
class Nas:
    """A shared folder. Every use opens its own connection, and closes it.

    Without a user name it is opened as a guest. Such a connection has no key to sign with, so what is read over it
    could be changed on the way; with a user name every message is signed."""

    def __init__(self, address, username, password, port: int = 445) -> None:
        self.host, self.share, self.folder = _parse_address(address)
        self.username = username.strip() if isinstance(username, str) else ""
        self.password = password if isinstance(password, str) else ""
        self.guest = not self.username and not self.password
        if not self.guest and (not self.username or len(self.username) > 200):
            raise VaultError("Enter the user name for your NAS")
        if not self.guest and (not self.password or len(self.password) > 1000):
            raise VaultError("Enter the password for your NAS")
        self._login = {
            "username": self.username or "guest",
            "password": self.password,
            "port": port,
            "connection_timeout": 10,
            "connection_cache": {},
            "require_signing": not self.guest,
        }

    @property
    def address(self) -> str:
        return "/".join(["/", self.host, *([self.share] if self.share else []), *self.folder])

    def __enter__(self) -> Nas:
        return self

    def __exit__(self, *_) -> None:
        import smbclient

        with suppress(Exception):  # it was only read from: nothing can be lost here
            smbclient.reset_connection_cache(
                fail_on_error=False, connection_cache=self._login["connection_cache"]
            )

    def _path(self, *below: str) -> str:
        return "\\\\" + "\\".join([self.host, self.share, *self.folder, *below])

    def _ask(self, function, *args, **kwargs):
        """One call to the NAS, with its failure in words that say what to change."""
        from smbprotocol.exceptions import SMBException
        from spnego.exceptions import SpnegoError

        try:
            if self.guest:
                self._enter_as_guest(args[0])
            return function(*args, **kwargs, **self._login)
        except (SMBException, SpnegoError, OSError, ValueError) as err:
            if self.guest and _status(err) in (*_NOT_LET_IN, _NO_ACCESS):
                raise NeedsLogin("Your NAS asks for a user name and password") from err
            raise VaultError(_nas_trouble(err, self.host, self.share)) from err

    def _enter_as_guest(self, path: str) -> None:
        """Opens the shared folder without the check that needs a signing key; after that the library finds it open."""
        import smbclient
        from smbprotocol.tree import TreeConnect

        session = smbclient.register_session(self.host, **self._login)
        share = "\\".join(path.split("\\")[:4])
        if not any(tree.share_name == share for tree in session.tree_connect_table.values()):
            TreeConnect(session, share).connect(require_secure_negotiate=False)

    def _shares(self) -> dict:
        import smbclient

        def ask(path, **kwargs) -> list[str]:
            with smbclient.open_file(path, mode="r+b", buffering=0, file_type="pipe", **kwargs) as pipe:
                return nas_search.shares(pipe, self.host)

        try:
            names = self._ask(ask, f"\\\\{self.host}\\IPC$\\srvsvc")
        except NeedsLogin:
            raise
        except VaultError as err:
            if isinstance(err.__cause__, ConnectionError) or "could not be read" not in str(err):
                raise
            raise VaultError(
                f"Your NAS does not say which folders it shares. Add the name yourself, such as {self.host}/notes"
            ) from err
        if not names and self.guest:
            raise NeedsLogin("Your NAS asks for a user name and password")
        return {
            "folder": self.address,
            "parent": None,
            "folders": [f"{self.address}/{name}" for name in names],
            "vault": False,
        }

    def _entries(self, *below: str) -> list:
        import smbclient

        found = self._ask(lambda *a, **k: list(smbclient.scandir(*a, **k)), self._path(*below))
        # Names come from another computer: one that could lead out of the folder is not a name.
        return [e for e in found if not e.name.startswith(".") and not re.search(r"[/\\\0]", e.name)]

    def browse(self) -> dict:
        if not self.share:
            return self._shares()
        entries = self._entries()
        below = sorted((e.name for e in entries if e.is_dir(follow_symlinks=False)), key=str.casefold)
        return {
            "folder": self.address,
            "parent": self.address.rsplit("/", 1)[0],
            "folders": [f"{self.address}/{name}" for name in below[:500]],
            "vault": any(e.name.endswith(".md") for e in entries),
        }

    def notes(self) -> dict[str, tuple[int, int]]:
        """Every note with its size and when it was changed."""
        if not self.share:
            raise VaultError(f"Add the name of the shared folder, such as {self.host}/notes")
        found, waiting = {}, [()]
        while waiting:
            here = waiting.pop()
            for entry in self._entries(*here):
                if entry.is_dir(follow_symlinks=False):
                    waiting.append((*here, entry.name))
                elif entry.name.endswith(".md") and not entry.is_symlink():
                    info = entry.stat(follow_symlinks=False)
                    found["/".join((*here, entry.name))] = (info.st_size, info.st_mtime_ns)
            if len(found) > MAX_NOTES:
                raise VaultError("This vault has too many notes")
        if not found:
            raise VaultError("There are no notes in this folder of your NAS")
        return found

    def read(self, path: str) -> bytes:
        import smbclient

        def fetch(*args, **kwargs) -> bytes:
            with smbclient.open_file(*args, mode="rb", share_access="rwd", **kwargs) as stream:
                return stream.read(MAX_NOTE + 1)

        return self._ask(fetch, self._path(*path.split("/")))


def _parse_address(address) -> tuple[str, str, list[str]]:
    """The computer, the shared folder (or "") and the folders below it, however the address was written."""
    text = address.strip() if isinstance(address, str) else ""
    text = re.sub(r"^smb:", "", text, flags=re.I).replace("\\", "/")
    parts = [part for part in text.split("/") if part]
    if not parts or len(text) > 1000 or not re.fullmatch(r"[A-Za-z0-9._-]+|[0-9A-Fa-f:]+", parts[0]):
        raise VaultError("Enter the address of your NAS, such as 192.168.1.20/notes")
    if any(part in (".", "..") or re.search(r'[\0-\x1f:*?"<>|]', part) for part in parts[1:]):
        raise VaultError("This folder name cannot be used")
    return parts[0], parts[1] if len(parts) > 1 else "", parts[2:]


_NOT_LET_IN = (0xC000006D, 0xC000006A, 0xC000006E, 0xC0000071, 0xC0000072, 0xC0000234)
_NO_ACCESS = 0xC0000022


def _status(err: Exception) -> int | None:
    return getattr(err, "ntstatus", getattr(err, "status", None))


def _nas_trouble(err: Exception, host: str, share: str) -> str:
    status = _status(err)
    # Some let a wrong name in as a guest. Without a key to sign with, that is refused here.
    if status in _NOT_LET_IN or "authenticated as a guest" in str(err):
        return "Your NAS does not accept this user name and password"
    if status in (0xC00000CC, 0xC0000225):  # the second is what Samba answers
        return f"Your NAS has no shared folder “{share}”"
    if status == _NO_ACCESS:
        return "This user may not open that folder on your NAS"
    if status in (0xC0000034, 0xC000003A):
        return "This folder is not on your NAS"
    if isinstance(err, ValueError) and "connect" in str(err).lower():
        return f"“{host}” does not answer. Use the IP address of your NAS, and check that SMB is on"
    return "Your NAS could not be read"


# ---------- Obsidian Sync ----------
PACKAGE = "obsidian-headless@0.0.14"
_LONGEST_SYNC = 15 * 60  # a large vault goes on where it stopped at the next look
_NO_NODE = "Signing in to Obsidian needs Node.js 22 or later on the computer that runs E-Ink Studio"


class Account:
    """An Obsidian account, through Obsidian's own program.

    `live` belongs to the connected vault. Signing in happens in `new`, which takes its place only once a vault is
    chosen: a wrong password or a change of mind leaves the connection that worked alone."""

    _lock = RLock()
    _process: subprocess.Popen | None = None

    def __init__(self, data_dir: Path) -> None:
        self.base = data_dir / "obsidian-sync"
        self.live, self.new = self.base / "account", self.base / "signing-in"

    @staticmethod
    def available() -> bool:
        """Whether this computer can run Obsidian's program."""
        node = shutil.which("node")
        if not node or not shutil.which("npm"):
            return False
        try:
            answer = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return False
        version = re.match(r"v(\d+)", answer.stdout)
        return bool(version) and int(version[1]) >= 22

    def _signed_in(self, home: Path) -> bool:
        return any(home.glob("**/auth_token"))

    @property
    def home(self) -> Path:
        return self.new if self._signed_in(self.new) else self.live

    @property
    def signed_in(self) -> bool:
        return self._signed_in(self.home)

    def folder(self, vault: str) -> Path:
        if not isinstance(vault, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", vault):
            raise VaultError("Choose a vault")
        return self.base / "vaults" / vault

    # ---------- Obsidian's program ----------
    @staticmethod
    def _environment(home: Path) -> dict[str, str]:
        """Only what it needs: the app's own environment holds the key to Home Assistant."""
        return {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "XDG_CONFIG_HOME": str(home)}

    def _program(self) -> str:
        folder = Path.home() / ".cache" / "eink-studio" / PACKAGE.replace("@", "-")
        program = folder / "node_modules" / "obsidian-headless" / "cli.js"
        if program.is_file():
            return str(program)
        if not self.available():
            raise VaultError(_NO_NODE)
        part = folder.with_name(folder.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        (part / "package.json").write_text('{"private": true}')
        command = ["npm", "install", "--no-audit", "--no-fund", "--no-update-notifier", PACKAGE]
        try:
            done = subprocess.run(
                command, cwd=part, env=self._environment(part), capture_output=True, timeout=240
            )
        except (OSError, subprocess.SubprocessError) as err:
            raise VaultError("Obsidian's sign-in program could not be downloaded") from err
        if done.returncode:
            raise VaultError("Obsidian's sign-in program could not be downloaded")
        shutil.rmtree(part / ".npm", ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)
        part.rename(folder)
        return str(program)

    def _run(self, home: Path, *args: str, secret: str = "", timeout: int = 60) -> tuple[int, str, str]:
        """Secrets go in through the input: other programs can see what is on a command line."""
        with Account._lock:
            program = self._program()
            home.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                process = subprocess.Popen(
                    ["node", program, *args],
                    cwd=home,
                    env=self._environment(home),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as err:
                raise VaultError(_NO_NODE) from err
            Account._process = process
            try:
                out, err = process.communicate(secret, timeout=timeout)
            except subprocess.TimeoutExpired as late:
                process.kill()
                process.communicate()
                raise VaultError("Obsidian did not answer in time") from late
            finally:
                Account._process = None
            return process.returncode, out, err

    @classmethod
    def stop(cls) -> None:
        """End a sync that is going on, for someone who disconnects meanwhile."""
        process = cls._process
        if process:
            with suppress(OSError):
                process.terminate()

    # ---------- signing in ----------
    def sign_in(self, email, password, code=None) -> bool:
        """Returns False when the account also wants the code of its two-step verification."""
        if not isinstance(email, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+", email.strip()):
            raise VaultError("Enter the email address of your Obsidian account")
        if not isinstance(password, str) or not password or len(password) > 1000:
            raise VaultError("Enter the password of your Obsidian account")
        code = re.sub(r"\s", "", code) if isinstance(code, str) else ""
        if code and not re.fullmatch(r"[A-Za-z0-9-]{4,40}", code):
            raise VaultError("Enter the code from your authenticator app")
        with Account._lock:
            shutil.rmtree(self.new, ignore_errors=True)
            args = ["login", f"--email={email.strip()}", *([f"--mfa={code}"] if code else [])]
            status, _, trouble = self._run(self.new, *args, secret=password)
            if self._signed_in(self.new):
                return True
            shutil.rmtree(self.new, ignore_errors=True)
            if status == 0:  # it asked for the code, and there was no one to answer
                return False
            raise VaultError(_reason(trouble) or "Obsidian did not accept this email address and password")

    def vaults(self) -> list[dict]:
        status, out, trouble = self._run(self.home, "sync-list-remote", "--json")
        try:
            found = json.loads(out) if status == 0 else None
            every = [*found["vaults"], *found["shared"]]
            return [{"id": str(v["id"]), "name": str(v["name"])[:200]} for v in every]
        except (ValueError, KeyError, TypeError) as err:
            raise VaultError(_reason(trouble) or "Obsidian did not list your vaults") from err

    def choose(self, vault: str, password=None) -> str | None:
        """Prepare this vault for syncing. Returns its name, or None when it needs its encryption password."""
        folder = self.folder(vault)
        with Account._lock:
            home = self.home
            name = next((v["name"] for v in self.vaults() if v["id"] == vault), None)
            if name is None:
                raise VaultError("This vault is not in your Obsidian account")
            secret = password if isinstance(password, str) else ""
            if home == self.new:
                shutil.rmtree(folder, ignore_errors=True)
            where = f"--path={folder}"
            status, _, trouble = self._run(
                home, "sync-setup", f"--vault={vault}", where, "--device-name=E-Ink Studio", secret=secret
            )
            if status and "Password not provided" in trouble:
                return None
            if status and "validate password" in trouble:
                raise VaultError("This is not the encryption password of the vault")
            if status == 0:
                # Never sends a change back. There is no way to ask for notes alone: PDFs are the fewest besides.
                look = ("--mode=mirror-remote", "--file-types=pdf", "--configs=")
                status, _, trouble = self._run(home, "sync-config", where, *look)
            if status:
                raise VaultError(_reason(trouble) or "This vault could not be prepared")
            if home == self.new:
                self._sign_out(self.live)
                self.new.rename(self.live)
            for other in (self.base / "vaults").iterdir():
                if other != folder:
                    self._run(self.live, "sync-unlink", f"--path={other}")
                    shutil.rmtree(other, ignore_errors=True)
            return name

    def sync(self, vault: str) -> Path:
        """Bring the folder of the vault up to date, and return it."""
        folder = self.folder(vault)
        status, out, trouble = self._run(self.live, "sync", f"--path={folder}", timeout=_LONGEST_SYNC)
        if status or "Fully synced" not in out:
            raise VaultError(_reason(trouble) or "Obsidian Sync could not be reached")
        return folder

    def _sign_out(self, home: Path) -> None:
        if self._signed_in(home):
            with suppress(VaultError):  # without internet the key is still removed here
                self._run(home, "logout", timeout=20)
        shutil.rmtree(home, ignore_errors=True)

    def cancel(self) -> None:
        """Forget a sign-in for which no vault was chosen."""
        with Account._lock:
            self._sign_out(self.new)

    def forget(self) -> None:
        self.stop()
        with Account._lock:
            self._sign_out(self.new)
            self._sign_out(self.live)
            shutil.rmtree(self.base, ignore_errors=True)


def _reason(trouble: str) -> str | None:
    """What Obsidian itself says is wrong, out of the error its program prints."""
    said = re.search(r"error: (['\"`])(.+?)\1,?\s*$", trouble, re.M)
    if said:
        return f"Obsidian says: {said[2][:200]}"
    if "No account logged in" in trouble:
        return "Sign in to Obsidian again"
    if re.search(r"ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ETIMEDOUT|fetch failed", trouble):
        return "Obsidian could not be reached. Check the internet connection"
    return None


def safe_note(path: str) -> bool:
    parts = PurePosixPath(path)
    return not parts.is_absolute() and ".." not in parts.parts
