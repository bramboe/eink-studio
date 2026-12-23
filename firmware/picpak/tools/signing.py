"""Sign frame firmware, so frames take it over Wi-Fi.

python tools/signing.py new    make a key, once. It stays on this computer and never goes into the repository.
python tools/signing.py show   the public half, for UPDATE_KEY in main/defaults.h

Whoever has the key can put firmware on every frame. Without it, frames can only be updated by hand again.
"""

import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

KEY = Path(
    os.environ.get("EINK_STUDIO_FIRMWARE_KEY") or Path.home() / ".config/eink-studio/firmware-signing-key.pem"
)


def load():
    return serialization.load_pem_private_key(KEY.read_bytes(), None)


def public_hex(key) -> str:
    form = serialization.PublicFormat.UncompressedPoint
    return key.public_key().public_bytes(serialization.Encoding.X962, form).hex()


def sign(message: bytes, key=None) -> str:
    return (key or load()).sign(message, ec.ECDSA(hashes.SHA256())).hex()


def new() -> None:
    KEY.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    private = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    # "x": never replaces a key that is already there.
    with open(os.open(KEY, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        file.write(private)


if __name__ == "__main__":
    if sys.argv[1:] == ["new"]:
        new()
    elif sys.argv[1:] != ["show"]:
        sys.exit(__doc__)
    print(public_hex(load()))
