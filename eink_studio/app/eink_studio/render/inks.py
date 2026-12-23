"""Colours by ink share: work out how much of each ink gives a colour, then spread those shares over the pixels.

The classic render dithers in RGB towards pure black, white, yellow and red. A panel's real inks are darker and
duller, so that turns orange into red and puts coloured dots in grey. This render:

  1. shrinks a photo in linear light, by area average, and sharpens it lightly (`scale_photo`);
  2. lightens the mid-tones of a photo a little and fits the picture between the panel's own black and white;
  3. finds for each colour the mix of the panel's inks that looks closest, in Oklab. Hue weighs most, then
     lightness, then saturation: what the panel cannot show gets duller, but orange stays orange (`InkMixer`);
  4. dithers those shares with Floyd-Steinberg, back and forth per row. Each pixel takes the ink with the largest
     share. A grey is a mix of black and white only, so it gets next to no coloured dots.

Pixels that are exactly one of the logical inks (a passe-partout, a clock face) keep that ink.

It works for any set of measured inks: the panel's profile (panels.py) names them. The output is the same frame as
always, shown with the panel's own refresh. Oklab is by Björn Ottosson.
"""

from __future__ import annotations

import threading
from functools import lru_cache
from itertools import product

import numpy as np
from PIL import Image

from . import HEIGHT, PALETTE, PANEL_COLORS, WIDTH

# Photos: linear light to this power. A panel is darker than a phone, so mid-tones go up a little.
PHOTO_LIFT = 0.78
SHARPEN = 0.5
# How much a difference in lightness, saturation and hue counts when a colour is out of the panel's reach.
WEIGHT_LIGHTNESS, WEIGHT_CHROMA, WEIGHT_HUE = 0.6, 0.35, 2.5
# Text and graphics take a coloured ink from this share of coloured ink in the mix.
COLOUR_FROM = 0.2
# Colours are looked up in steps of 1/150 in Oklab, so each mix is worked out once.
KEY_STEPS = 150
_KEY_SPAN = 2 * KEY_STEPS + 1

_LMS = np.array(((0.41222, 0.53633, 0.05145), (0.21190, 0.68070, 0.10740), (0.08830, 0.28172, 0.62998)))
_LAB = np.array(((0.21045, 0.79362, -0.00407), (1.97800, -2.42859, 0.45059), (0.02590, 0.78277, -0.80868)))


def _to_linear(value: np.ndarray) -> np.ndarray:
    return np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)


def _to_srgb(value: np.ndarray) -> np.ndarray:
    value = np.maximum(value, 0.0)
    return np.where(value <= 0.0031308, 12.92 * value, 1.055 * value ** (1 / 2.4) - 0.055)


_LINEAR = _to_linear(np.arange(256) / 255)


def oklab(linear: np.ndarray) -> np.ndarray:
    """Linear RGB (0..1, shape (..., 3)) to Oklab."""
    return np.cbrt(np.maximum(linear, 0.0) @ _LMS.T) @ _LAB.T


def ink_light(inks) -> np.ndarray:
    """Measured inks (sRGB, 0..255) in linear light."""
    return _LINEAR[np.asarray(inks, dtype=np.uint8)]


def _cost(mixed: np.ndarray, target: np.ndarray) -> np.ndarray:
    """How different two Oklab colours look here: hue first, then lightness, then saturation."""
    chroma = np.hypot(mixed[..., 1], mixed[..., 2]) - np.hypot(target[..., 1], target[..., 2])
    ab = (mixed[..., 1] - target[..., 1]) ** 2 + (mixed[..., 2] - target[..., 2]) ** 2
    hue = np.maximum(0.0, ab - chroma**2)
    light = (mixed[..., 0] - target[..., 0]) ** 2
    return WEIGHT_LIGHTNESS * light + WEIGHT_CHROMA * chroma**2 + WEIGHT_HUE * hue


class InkMixer:
    """The share of each ink whose average looks closest to a colour. Remembers what it worked out."""

    def __init__(self, inks) -> None:
        self.light = ink_light(inks)
        count, steps = len(self.light), 12
        grid = [c for c in product(range(steps + 1), repeat=count - 1) if sum(c) <= steps]
        self._grid = np.array([(*c, steps - sum(c)) for c in grid], dtype=np.float64) / steps
        self._grid_lab = oklab(self._grid @ self.light)
        self._moves = [(i, j) for i in range(count) for j in range(count) if i != j]
        self._lock = threading.Lock()
        self._keys = np.empty(0, dtype=np.int64)  # sorted
        self._shares = np.empty((0, count))

    def shares(self, lab: np.ndarray) -> np.ndarray:
        """Oklab colours, shape (..., 3), to the share of each ink, shape (..., inks)."""
        key = (
            np.clip(np.rint(lab.reshape(-1, 3) * KEY_STEPS), -KEY_STEPS, KEY_STEPS).astype(np.int64)
            + KEY_STEPS
        )
        packed = (key[:, 0] * _KEY_SPAN + key[:, 1]) * _KEY_SPAN + key[:, 2]
        wanted, where = np.unique(packed, return_inverse=True)
        with self._lock:
            new = np.setdiff1d(wanted, self._keys, assume_unique=True)
            if new.size:
                parts = np.stack((new // _KEY_SPAN**2, new // _KEY_SPAN % _KEY_SPAN, new % _KEY_SPAN), -1)
                targets = (parts - KEY_STEPS) / KEY_STEPS
                found = np.concatenate(
                    [self._solve(targets[i : i + 2048]) for i in range(0, len(targets), 2048)]
                )
                keys = np.concatenate((self._keys, new))
                order = np.argsort(keys)
                self._keys = keys[order]
                self._shares = np.concatenate((self._shares, found))[order]
            result = self._shares[np.searchsorted(self._keys, wanted)]
        return result[where.ravel()].reshape(*lab.shape[:-1], -1)

    def _solve(self, target: np.ndarray) -> np.ndarray:
        """Start from the best mix on a coarse grid, then move ever smaller shares from one ink to another."""
        weights = self._grid[_cost(self._grid_lab[None], target[:, None]).argmin(1)].copy()
        best = _cost(oklab(weights @ self.light), target)
        step = 1 / 24
        while step > 1 / 400:
            busy = np.arange(len(target))
            while busy.size:
                better = np.zeros(busy.size, dtype=bool)
                for i, j in self._moves:
                    trial = weights[busy]
                    can = trial[:, i] >= step
                    trial[:, i] -= step
                    trial[:, j] += step
                    cost = _cost(oklab(trial @ self.light), target[busy])
                    take = can & (cost < best[busy] - 1e-9)
                    weights[busy[take]] = trial[take]
                    best[busy[take]] = cost[take]
                    better |= take
                busy = busy[better]
            step /= 2
        return weights


@lru_cache(maxsize=8)
def mixer_for(inks: tuple) -> InkMixer:
    return InkMixer(inks)


def scale_photo(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """A photo at `size`: averaged by area in linear light, so fine light detail keeps its brightness, and lightly
    sharpened. A photo smaller than `size` is enlarged smoothly instead."""
    pixels = np.asarray(image.convert("RGB"))
    shrink = image.width >= size[0] and image.height >= size[1]
    how = Image.Resampling.BOX if shrink else Image.Resampling.BICUBIC
    table = _LINEAR.astype(np.float32)
    small = np.stack(
        [np.asarray(Image.fromarray(table[pixels[..., c]]).resize(size, how)) for c in range(3)], -1
    )
    srgb = _to_srgb(small.astype(np.float64))
    if shrink:
        edge = np.pad(srgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
        around = (edge[:-2, 1:-1] + edge[2:, 1:-1] + edge[1:-1, :-2] + edge[1:-1, 2:]) / 4
        srgb = srgb + SHARPEN * (srgb - around)
    return Image.fromarray((np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8))


def fit_to_inks(pixels: np.ndarray, inks, lift: float = 1.0) -> np.ndarray:
    """sRGB pixels (0..255) in linear light, between the panel's black and white (its first two inks)."""
    black, white = ink_light(inks)[:2]
    return black + _LINEAR[pixels] ** lift * (white - black)


def _pixels(rgb: bytes, width: int, height: int) -> np.ndarray:
    if len(rgb) != width * height * 3:
        raise ValueError(f"expected {width * height * 3} RGB bytes, got {len(rgb)}")
    return np.frombuffer(rgb, dtype=np.uint8).reshape(height, width, 3)


def _exact_inks(pixels: np.ndarray, logical) -> np.ndarray:
    """The code of each pixel that is exactly a logical ink, -1 elsewhere."""
    exact = np.full(pixels.shape[:2], -1, dtype=np.int64)
    for code, colour in enumerate(logical):
        exact[np.all(pixels == colour, axis=-1)] = code
    return exact


def spread_shares(shares: np.ndarray, exact: np.ndarray | None = None) -> bytearray:
    """Floyd-Steinberg over ink shares (height, width, inks), back and forth per row: the ink with the largest
    share wins and what is left over goes to the neighbours. Pixels with an `exact` code keep it."""
    height, width, count = shares.shape
    # One spare cell on each side, so the error of an edge pixel falls off without a check.
    rows = np.pad(shares, ((0, 1), (1, 1), (0, 0))).transpose(0, 2, 1).tolist()
    fixed = exact.tolist() if exact is not None else [[-1] * width] * height
    out = bytearray(width * height)
    inks = range(count)
    for y in range(height):
        row, below, keep = rows[y], rows[y + 1], fixed[y]
        step = 1 if y % 2 == 0 else -1
        for x in range(1, width + 1) if step == 1 else range(width, 0, -1):
            code = keep[x - 1]
            if code >= 0:
                out[y * width + x - 1] = code
                continue
            code, most = 0, row[0][x]
            for k in inks:
                if row[k][x] > most:
                    code, most = k, row[k][x]
            out[y * width + x - 1] = code
            for k in inks:
                here, under = row[k], below[k]
                left = (here[x] - 1.0 if k == code else here[x]) / 16
                if left:
                    v = here[x + step] + left * 7
                    here[x + step] = 1.4 if v > 1.4 else -0.4 if v < -0.4 else v
                    v = under[x - step] + left * 3
                    under[x - step] = 1.4 if v > 1.4 else -0.4 if v < -0.4 else v
                    v = under[x] + left * 5
                    under[x] = 1.4 if v > 1.4 else -0.4 if v < -0.4 else v
                    v = under[x + step] + left
                    under[x + step] = 1.4 if v > 1.4 else -0.4 if v < -0.4 else v
    return out


def quantize_photo_inks(
    rgb: bytes, width: int = WIDTH, height: int = HEIGHT, inks: tuple = PANEL_COLORS, logical: tuple = PALETTE
) -> bytearray:
    """The ink code of each pixel of a photo, upright, dithered by ink share."""
    pixels = _pixels(rgb, width, height)
    shares = mixer_for(inks).shares(oklab(fit_to_inks(pixels, inks, PHOTO_LIFT)))
    # A pure grey is black and white by definition. The rounded lookup would add a few coloured dots to it.
    grey = (pixels[..., 0] == pixels[..., 1]) & (pixels[..., 1] == pixels[..., 2])
    white = _LINEAR[pixels[grey][:, 0]] ** PHOTO_LIFT
    shares[grey] = 0.0
    shares[grey, 0], shares[grey, 1] = 1 - white, white
    return spread_shares(shares, _exact_inks(pixels, logical))


def quantize_graphic_inks(
    rgb: bytes, width: int = WIDTH, height: int = HEIGHT, inks: tuple = PANEL_COLORS, logical: tuple = PALETTE
) -> bytearray:
    """Text and graphics: each pixel the one ink that looks closest, without dots, so letters stay crisp."""
    pixels = _pixels(rgb, width, height)
    colours, where = np.unique(pixels.reshape(-1, 3), axis=0, return_inverse=True)
    target = oklab(fit_to_inks(colours, inks))
    distance = ((oklab(ink_light(inks))[None] - target[:, None]) ** 2).sum(-1)
    # A mid-grey is as light as red ink, so by distance alone it would turn red: black and white come first, and a
    # coloured ink is only for a colour that needs a real share of it.
    coloured = mixer_for(inks).shares(target)[:, 2:].sum(-1)
    distance[coloured < COLOUR_FROM, 2:] = np.inf
    codes = distance.argmin(1)
    exact = _exact_inks(colours[None], logical)[0]
    codes = np.where(exact >= 0, exact, codes).astype(np.uint8)
    return bytearray(codes[where.ravel()].tobytes())
