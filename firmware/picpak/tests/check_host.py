"""Run the app's side of the setup against the frame's own C code: check_host.py HOST_FRAME [ROUNDS]"""

import importlib.util
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "eink_studio/app/eink_studio/integration/custom_components/eink_studio/secure_setup.py"
spec = importlib.util.spec_from_file_location("secure_setup", CLIENT)
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class Host:
    def __init__(self, path):
        self.run = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(self, line):
        self.run.stdin.write(line + "\n")
        self.run.stdin.flush()
        return self.run.stdout.readline().strip()

    def send(self, kind, data):
        reply = self.ask(f"{kind} {data.hex()}")
        return None if reply == "refused" else bytes.fromhex(reply)


def connect(host, code):
    host.ask("open")
    session = s.SecureSession(code)
    answer = host.send("session", session.hello())
    if answer is None:
        return None
    answer = host.send("session", session.prove(answer))
    if answer is None:
        return None
    session.finish(answer)
    return session


def rigged(host, key):
    """Log in without the code, with a public key that makes the shared secret zero."""
    host.ask("open")
    answer = host.send("session", s.message(0, [(1, s.USERNAME), (2, key)]))
    if answer is None:
        return False
    fields = s.read_message(answer, 1)
    secret = s.digest(b"")
    proof = s.digest(s.GROUP, s.digest(s.USERNAME), fields[3], key, fields[2], secret)
    return host.send("session", s.message(2, [(1, proof)])) is not None


def main():
    host, rounds = Host(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 300
    started = time.monotonic()
    # Enough rounds to meet numbers that start with a zero byte, where such code usually goes wrong.
    for i in range(rounds):
        code = f"{(i * 7919) % 1000000:06d}"
        host.ask(f"start {code} 5")
        session = connect(host, code)
        assert session, f"round {i}: the right code was refused"
        for text in (b'{"op":"status"}', b"x" * 300):
            assert session.decrypt(host.send("app", session.encrypt(text))) == text
    print(f"{rounds} sessions with the right code, {time.monotonic() - started:.0f} s")

    host.ask("start 123456 5")
    assert all(connect(host, "123457") is None for _ in range(5))
    assert connect(host, "123456") is None, "still open after five wrong codes"
    print("closed after five wrong codes")

    session = None
    host.ask("start 123456 5")
    session = connect(host, "123456")
    sealed = bytearray(session.encrypt(b"hello"))
    sealed[0] ^= 1
    assert host.send("app", bytes(sealed)) is None
    print("a changed message is refused")

    zero, prime = bytes(s.SIZE), s.padded(s.PRIME)
    for name, key in (("zero", zero), ("prime", prime)):
        host.ask("start 123456 5")
        assert not rigged(host, key), f"in without the code ({name})"
    host.ask("start 123456 5")
    host.ask("raw")
    print("rigged key refused; without our check:", "gets in" if rigged(host, prime) else "also refused")

    for serial, name in (
        ("D6AB12R", "picpak-red-339e"),
        ("D2AB12N", "picpak-black-339e"),
        ("-", "picpak-339e"),
    ):
        assert host.ask(f"name {serial} 02000000339e") == name
    print("the name in the router follows the colour")


if __name__ == "__main__":
    main()
