"""Renderer tests: byte-for-byte match with the JS reference (requires Node.js)."""

from __future__ import annotations

import io
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from PIL import Image  # noqa: E402

from eink_studio.render import (  # noqa: E402
    FRAME_BYTES,
    HEIGHT,
    WIDTH,
    pack,
    quantize_dither,
    quantize_flat,
    render_flat,
    render_image,
    render_rgb,
    unpack,
)

REF_JS = ROOT / "tools" / "reference_topicpak.js"
NODE = shutil.which("node")


def _ramps() -> bytes:
    out = bytearray()
    for y in range(HEIGHT):
        band = y * 6 // HEIGHT
        for x in range(WIDTH):
            v = x * 255 // (WIDTH - 1)
            out += bytes([(v, v, v), (0, v, 0), (0, 0, v), (v, 0, 0), (v, v, 0), (v, 255 - v, 128)][band])
    return bytes(out)


def _noise(seed: int) -> bytes:
    rnd = random.Random(seed)
    return bytes(rnd.randrange(256) for _ in range(WIDTH * HEIGHT * 3))


def _photo_like() -> bytes:
    img = Image.radial_gradient("L").resize((WIDTH, HEIGHT))
    r = img
    g = Image.linear_gradient("L").resize((WIDTH, HEIGHT))
    b = g.transpose(Image.Transpose.ROTATE_180)
    return Image.merge("RGB", (r, g, b)).tobytes()


CASES = {
    "white": bytes([255]) * (WIDTH * HEIGHT * 3),
    "black": bytes(WIDTH * HEIGHT * 3),
    "ramps": _ramps(),
    "noise1": _noise(1),
    "noise2": _noise(2),
    "gradients": _photo_like(),
}


class RenderTests(unittest.TestCase):
    def test_frame_size_and_solid_colours(self):
        self.assertEqual(FRAME_BYTES, 30000)
        self.assertEqual(render_rgb(CASES["white"]).frame, bytes([0x55]) * 30000)  # code 1
        self.assertEqual(render_rgb(CASES["black"]).frame, bytes(30000))  # code 0
        yellow = bytes([255, 255, 0]) * (WIDTH * HEIGHT)
        self.assertEqual(render_rgb(yellow).frame, bytes([0xAA]) * 30000)  # code 2
        red = bytes([255, 0, 0]) * (WIDTH * HEIGHT)
        self.assertEqual(render_rgb(red).frame, bytes([0xFF]) * 30000)  # code 3

    def test_blue_is_black(self):
        blue = bytes([0, 0, 255]) * (WIDTH * HEIGHT)
        self.assertEqual(set(render_rgb(blue).codes), {0})

    def test_flat_renderer_does_not_spread_error(self):
        # A crisp UI/text fill maps each pixel independently rather than dithering neighbours.
        rgb = bytes([248, 248, 248]) * (WIDTH * HEIGHT)
        self.assertEqual(set(quantize_flat(rgb)), {1})
        self.assertEqual(set(render_flat(rgb).codes), {1})

    def test_flip_and_pack_roundtrip(self):
        codes = bytearray(random.Random(7).randrange(4) for _ in range(WIDTH * HEIGHT))
        frame = pack(codes)
        self.assertEqual(len(frame), 30000)
        self.assertEqual(unpack(frame), codes)
        # First byte maps to the bottom-left group; MSB is the leftmost pixel.
        last_row = (HEIGHT - 1) * WIDTH
        expect = (
            (codes[last_row] << 6)
            | (codes[last_row + 1] << 4)
            | (codes[last_row + 2] << 2)
            | codes[last_row + 3]
        )
        self.assertEqual(frame[0], expect)

    def test_render_image_any_size(self):
        img = Image.new("RGBA", (1024, 300), (255, 0, 0, 0))  # transparant -> wit
        buf = io.BytesIO()
        img.save(buf, "PNG")
        buf.seek(0)
        result = render_image(buf)
        self.assertEqual(len(result.frame), 30000)
        self.assertEqual(set(result.codes), {1})
        self.assertTrue(result.preview_png().startswith(b"\x89PNG"))

    @unittest.skipUnless(NODE, "Node.js not found")
    def test_byte_exact_against_js_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, rgb in CASES.items():
                with self.subTest(case=name):
                    src = Path(tmp) / f"{name}.rgb"
                    dst = Path(tmp) / f"{name}.bin"
                    src.write_bytes(rgb)
                    subprocess.run([NODE, str(REF_JS), str(src), str(dst)], check=True)
                    expected = dst.read_bytes()
                    got = pack(quantize_dither(rgb))
                    self.assertEqual(len(expected), 30000)
                    if got != expected:
                        diff = sum(a != c for a, c in zip(got, expected))
                        self.fail(f"{name}: {diff} of 30000 bytes differ")


if __name__ == "__main__":
    unittest.main(verbosity=2)
