"""Byte-for-byte parity with the JavaScript reference in reference/image-pipeline.md.

golden/golden_sha256.json is produced by `node golden/topicpak_reference.js`
(the verbatim toPicPak() from the reference plus a deterministic chart generator).
"""

import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio.render import HEIGHT as H, WIDTH as W, render_rgb  # noqa: E402

GOLDEN = json.loads((Path(__file__).parent / "golden" / "golden_sha256.json").read_text())


def _mk(fn):
    out = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 3
            out[i : i + 3] = bytes(fn(x, y))
    return bytes(out)


def make_inputs():
    charts = {}
    charts["grey_ramp"] = _mk(lambda x, y: (x * 255 // (W - 1),) * 3)
    charts["green_ramp"] = _mk(lambda x, y: (0, x * 255 // (W - 1), 0))
    charts["rgb_gradient"] = _mk(lambda x, y: (x * 255 // (W - 1), y * 255 // (H - 1), (x * y) % 256))
    state = [12345]

    def rnd():
        state[0] = (state[0] * 48271) % 2147483647
        return (state[0] >> 8) & 255

    charts["lcg_noise"] = _mk(lambda x, y: (rnd(), rnd(), rnd()))
    pal = [
        (0, 0, 0),
        (255, 255, 255),
        (255, 255, 0),
        (255, 0, 0),
        (0, 128, 0),
        (0, 0, 255),
        (128, 128, 128),
        (255, 128, 0),
    ]
    charts["swatches"] = _mk(lambda x, y: pal[(x // 50 + 8 * (y // 150)) % 8])
    return charts


class RendererGoldenTest(unittest.TestCase):
    def test_matches_js_reference(self):
        inputs = make_inputs()
        self.assertEqual(set(inputs), set(GOLDEN))
        for name, rgb in inputs.items():
            with self.subTest(chart=name):
                frame = render_rgb(rgb).frame
                self.assertEqual(len(frame), 30000)
                self.assertEqual(hashlib.sha256(frame).hexdigest(), GOLDEN[name])


if __name__ == "__main__":
    unittest.main()
