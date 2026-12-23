"""Put a finished build into the app, so it can be installed from there: python tools/bundle.py [build folder]."""

import re
import sys
from pathlib import Path

import signing

HERE = Path(__file__).resolve().parents[1]
APP = HERE.parents[1] / "eink_studio/app"
sys.path.insert(0, str(APP))

from eink_studio.flasher import FIRMWARE, signed_text, write_bundle  # noqa: E402

build = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / ".pio/build/picpak"
version = re.search(r'define FW_VERSION\s+"([^"]+)"', (HERE / "main/defaults.h").read_text())[1]
files = {
    0x0: ("bootloader.bin", "bootloader.bin"),
    0x8000: ("partitions.bin", "partitions.bin"),
    0x10000: ("otadata.bin", "ota_data_initial.bin"),
    0x20000: ("app.bin", "firmware.bin"),
}
header = (HERE / "main/defaults.h").read_text()
key = signing.load()
if signing.public_hex(key) != re.search(r'define UPDATE_KEY\s+"([^"]+)"', header)[1]:
    sys.exit("This is not the key the frames trust. See tools/signing.py.")
parts = {at: (name, (build / source).read_bytes()) for at, (name, source) in files.items()}
if version.encode() + b"\0" not in parts[0x20000][1]:
    sys.exit(f"The build is not version {version}. Build it again first.")
write_bundle(FIRMWARE, version, parts, signing.sign(signed_text(version, parts[0x20000][1]), key))
print(f"Firmware {version} is in {FIRMWARE.relative_to(HERE.parents[1])}")
