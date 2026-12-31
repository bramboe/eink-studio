"""Render each image to the PicPak's 30,000-byte BWRY format.

Follows reference/image-pipeline.md (byte-for-byte match with the
toPicPak JavaScript reference):
  1. resize to 400×300 (cover/crop or contain on white)
  2. choose the nearest palette colour using BT.601 weights
  3. apply Atkinson dithering, distributing 1/8 error to 6 neighbours without clamping
  4. mirror vertically
  5. pack 2 bpp, 4 pixels/byte, MSB-first

Dithering uses float32 buffers (array('f')), like Float32Array in the
JavaScript reference; otherwise rounding differs and output changes.
"""

from __future__ import annotations

import io
from array import array
from dataclasses import dataclass
from typing import BinaryIO

from PIL import Image, ImageOps

WIDTH = 400
HEIGHT = 300
FRAME_BYTES = WIDTH * HEIGHT // 4

# Code -> logical colour (for calculations).
PALETTE = ((0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0))
# Code -> colour as shown by the panel, in sRGB: the preview, and what the "measured" colour style aims for.
# Measured by GottZ/open-PicPak, documentation/device.md (section 4.3).
PANEL_COLORS = ((18, 20, 18), (205, 206, 198), (202, 174, 62), (164, 63, 55))
CODE_NAMES = ("black", "white", "yellow", "red")

_LW = (0.299, 0.587, 0.114)
_KERNEL = ((1, 0), (2, 0), (-1, 1), (0, 1), (1, 1), (0, 2))


# Four pixels in a byte, two bits each: the same byte with its pixels in reverse order.
_MIRRORED = bytes((b & 3) << 6 | (b & 12) << 2 | (b & 48) >> 2 | b >> 6 for b in range(256))


def upside_down(frame: bytes) -> bytes:
    return frame[::-1].translate(_MIRRORED)


def quantize_dither(rgb: bytes, width: int = WIDTH, height: int = HEIGHT) -> bytearray:
    """Return the palette code (0..3) for each pixel, upright, after Atkinson dithering.

    `rgb` is width*height*3 bytes (RGB, row by row).
    """
    n = width * height
    if len(rgb) != n * 3:
        raise ValueError(f"expected {n * 3} RGB bytes, got {len(rgb)}")
    # list(): array("f", bytes) zou de bytes als ruwe floats lezen
    r = array("f", list(rgb[0::3]))
    g = array("f", list(rgb[1::3]))
    b = array("f", list(rgb[2::3]))
    codes = bytearray(n)
    pal = PALETTE
    w0, w1, w2 = _LW
    kernel = _KERNEL

    for y in range(height):
        row = y * width
        for x in range(width):
            i = row + x
            R = r[i]
            G = g[i]
            B = b[i]
            best = 0
            bd = float("inf")
            for k in range(4):
                pr, pg, pb = pal[k]
                dr = R - pr
                dg = G - pg
                db = B - pb
                d = w0 * dr * dr + w1 * dg * dg + w2 * db * db
                if d < bd:
                    bd = d
                    best = k
            codes[i] = best
            pr, pg, pb = pal[best]
            eR = (R - pr) / 8
            eG = (G - pg) / 8
            eB = (B - pb) / 8
            for dx, dy in kernel:
                nx = x + dx
                ny = y + dy
                if 0 <= nx < width and ny < height:
                    j = ny * width + nx
                    r[j] += eR
                    g[j] += eG
                    b[j] += eB
    return codes


def quantize_flat(rgb: bytes, width: int = WIDTH, height: int = HEIGHT) -> bytearray:
    """Map each pixel independently to the nearest BWRY colour, without dithering."""
    n = width * height
    if len(rgb) != n * 3:
        raise ValueError(f"expected {n * 3} RGB bytes, got {len(rgb)}")
    codes = bytearray(n)
    w0, w1, w2 = _LW
    for i in range(n):
        red, green, blue = rgb[i * 3 : i * 3 + 3]
        best, best_distance = 0, float("inf")
        for code, (pr, pg, pb) in enumerate(PALETTE):
            dr, dg, db = red - pr, green - pg, blue - pb
            distance = w0 * dr * dr + w1 * dg * dg + w2 * db * db
            if distance < best_distance:
                best, best_distance = code, distance
        codes[i] = best
    return codes


def pack(codes: bytes, width: int = WIDTH, height: int = HEIGHT) -> bytes:
    """Mirror vertically and pack four colour codes per byte, MSB-first."""
    out = bytearray(width * height // 4)
    o = 0
    for y in range(height - 1, -1, -1):
        base = y * width
        for x in range(base, base + width, 4):
            out[o] = (codes[x] << 6) | (codes[x + 1] << 4) | (codes[x + 2] << 2) | codes[x + 3]
            o += 1
    return bytes(out)


def unpack(frame: bytes, width: int = WIDTH, height: int = HEIGHT) -> bytearray:
    """Reverse pack: decode 30,000 bytes to upright pixel codes."""
    if len(frame) != width * height // 4:
        raise ValueError("Invalid framebuffer size")
    codes = bytearray(width * height)
    o = 0
    for y in range(height - 1, -1, -1):
        base = y * width
        for x in range(base, base + width, 4):
            v = frame[o]
            o += 1
            codes[x] = v >> 6
            codes[x + 1] = (v >> 4) & 3
            codes[x + 2] = (v >> 2) & 3
            codes[x + 3] = v & 3
    return codes


def fit_image(img: Image.Image, mode: str = "cover", size: tuple[int, int] = (WIDTH, HEIGHT)) -> Image.Image:
    """Fit an image to `size` (400×300 by default) as RGB. cover fills and crops; contain fits on white."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        canvas = Image.new("RGBA", img.size, (255, 255, 255, 255))
        canvas.alpha_composite(img)
        img = canvas
    img = img.convert("RGB")
    width, height = size
    if mode == "contain":
        fitted = ImageOps.contain(img, size, Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", size, (255, 255, 255))
        canvas.paste(fitted, ((width - fitted.width) // 2, (height - fitted.height) // 2))
        return canvas
    if img.size == size:
        return img
    return ImageOps.fit(img, size, Image.Resampling.LANCZOS)


@dataclass
class RenderResult:
    codes: bytearray  # Upright, one code per pixel.
    frame: bytes  # 30,000 bytes ready for transmission.
    inks: tuple = PANEL_COLORS  # The colours the preview is shown in.

    def preview_image(self) -> Image.Image:
        """Return a preview using the measured panel colours."""
        lut = bytes(c for code in self.codes for c in self.inks[code])
        return Image.frombytes("RGB", (WIDTH, HEIGHT), lut)

    def preview_png(self) -> bytes:
        buf = io.BytesIO()
        self.preview_image().save(buf, format="PNG", optimize=True)
        return buf.getvalue()


# How an item's colours become the panel's four inks; each item has its own. classic: the PicPak app's own
# render, byte for byte. better: against inks measured by PAPERBOI (render/photo.py). measured: by the share of each
# ink, from the palette in the panel's profile (render/inks.py). Photos are dithered, text and graphics stay crisp.
COLOUR_STYLES = ("classic", "better", "measured")
# The style new items start with, unless Settings says otherwise. Items without a style of their own stay classic.
NEW_ITEM_STYLE = "measured"
UNKNOWN_STYLE = "Choose measured, better or classic"


def item_colour_style(item: dict | None) -> str:
    """The colour style of an item: its own choice, else classic."""
    style = (item or {}).get("colour_style")
    return style if style in COLOUR_STYLES else "classic"


def quantize(
    rgb: bytes,
    photo: bool,
    style: str = "classic",
    width: int = WIDTH,
    height: int = HEIGHT,
    inks: tuple = PANEL_COLORS,
) -> bytearray:
    """The ink code of each pixel in this colour style: a photo dithered, anything else crisp."""
    if style == "measured":
        from .inks import quantize_graphic_inks, quantize_photo_inks

        return (quantize_photo_inks if photo else quantize_graphic_inks)(rgb, width, height, inks)
    if style == "better":
        from .photo import quantize_flat_inks, quantize_photo

        return (quantize_photo if photo else quantize_flat_inks)(rgb, width, height)
    return (quantize_dither if photo else quantize_flat)(rgb, width, height)


def render_rgb(rgb: bytes, style: str = "classic", inks: tuple = PANEL_COLORS) -> RenderResult:
    """Render a photo, dithered in this colour style."""
    codes = quantize(rgb, True, style, inks=inks)
    return RenderResult(codes, pack(codes), inks)


def render_flat(rgb: bytes, style: str = "classic", inks: tuple = PANEL_COLORS) -> RenderResult:
    """Render crisp text and graphics without error diffusion, in this colour style."""
    codes = quantize(rgb, False, style, inks=inks)
    return RenderResult(codes, pack(codes), inks)


def render_image(source: BinaryIO | Image.Image, mode: str = "cover") -> RenderResult:
    img = source if isinstance(source, Image.Image) else Image.open(source)
    return render_rgb(fit_image(img, mode).tobytes())
