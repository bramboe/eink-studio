"""Photos in 16 shades: greys, browns, dark reds and an orange-red next to the four inks.

A PicPak with our firmware can give dots a short extra pulse after its normal refresh, in three passes. That makes the
16 shades in shades_a.json, measured on a real frame. docs/Photo mode with 16 shades.md tells how they were chosen.

  1. `tone` fits the photo between the panel's black and white, and draws a little more in the reds;
  2. `offered` gives each dot the few shades that together come closest to its colour;
  3. `aim` drops tints that would only show as loose specks;
  4. shades_search.c places the dots, so that the picture is right as the eye sees it, the shift between
     neighbouring dots and the scatter in the glass included.

Most of this is encode.py of PAPERBOI by tjp (https://github.com/tjp/paperboi, MIT licence, Copyright (c) 2026
Janos P Toth; the licence is in shades_search.c), changed for 16 shades. Our own: the shades, `offered`, and the
handling of reds. In red parts light inks read as specks, so they are left out there, black only comes in deep shadow
and orange-red only in real light.

The search needs C. The app image brings it compiled; on a computer it is compiled when first needed. Without it
`available()` is False and photos stay in four inks.
"""

from __future__ import annotations

import ctypes
import io
import json
import logging
import shutil
import subprocess
import tempfile
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from . import HEIGHT, PALETTE, PANEL_COLORS, WIDTH

_LOGGER = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
# Raise it when the same photo gives another image, so kept images are made again.
VERSION = 1

_TABLE = json.loads((HERE / "shades_a.json").read_text(encoding="utf-8"))
SHADES = tuple((row["ink"], row["name"]) for row in _TABLE["shades"])
LAB = np.array([row["lab"] for row in _TABLE["shades"]], dtype=np.float64)
_BESIDE = np.ascontiguousarray(np.array(_TABLE["beside"], dtype=np.float64) / 1e5)
COUNT = len(SHADES)


def shade(ink: str, name: str = "ink") -> int:
    return SHADES.index((ink, name))


# The number of each plain ink, in the order of PALETTE.
INKS = tuple(shade(ink) for ink in ("black", "white", "yellow", "red"))
BLACK, WHITE, YELLOW, RED = INKS
_GREYS = [
    WHITE,
    BLACK,
    *(shade("white", n) for n in ("W3 24 W3 24 K3 24 K3", "W6 K6")),
    shade("black", "K4 W4"),
]
_LIGHT_BEIGE, _DARK_GREY, _BLUE_GREY = (
    shade("black", "K8 60 W8"),
    shade("black", "K4 W4"),
    shade("white", "W6 K6"),
)
_DARK_RED, _DEEP_RED = shade("red", "W8 L16"), shade("red", "W18 K18")
_BRIGHT_RED, _ORANGE_RED = shade("red", "W4 24 L8"), shade("red", "(W4 L8)x4")

# What the photo's black and white become.
_BLACK_INK, _WHITE_INK = (8.60, 3.15, -1.44), (63.94, -1.84, 2.60)
_SHADOW_END = 15.896257188386045  # L*: below this, shadows bend toward the black ink
# In red parts: extra local contrast, black dots only below this L*, orange-red only above that one.
_DETAIL, _RED_BLACK, _RED_LIGHT, _RED_BRIGHT, _RED_MOST = 1.2, 14, 36, 27, 48

# The glass over the ink: what gets through, what is thrown back inside, and how far that travels, in dots.
_SURFACE, _SCATTER, _GLASS_BLUR = 0.96, 0.7069563733690034, 4.468169500853004
# The eye, at about 17 cm: closer than anyone looks.
_DOTS_PER_DEGREE = 14
_LIGHTNESS_WEIGHT = 131.6 * 11**0.3188 / 100

_RGB_TO_XYZ = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_XYZ_TO_RGB = np.array(
    [
        [3.2404542, -1.5371385, -0.4985314],
        [-0.9692660, 1.8760108, 0.0415560],
        [0.0556434, -0.2040259, 1.0572252],
    ]
)
_D65 = np.array([0.95047, 1.0, 1.08883])


# ---------- colour ----------
# `lab` is CIELAB, `n` is XYZ divided by the white's (1 = all light reflected), `light` is linear sRGB.
def _lab_from_n(n):
    f = np.where(n > 216 / 24389, np.cbrt(np.maximum(n, 1e-9)), (24389 / 27 * n + 16) / 116)
    x, y, z = f[..., 0], f[..., 1], f[..., 2]
    return np.stack([116 * y - 16, 500 * (x - y), 200 * (y - z)], -1)


def _n_from_lab(lab):
    lab = np.asarray(lab, float)
    y = (lab[..., 0] + 16) / 116
    f = np.stack([y + lab[..., 1] / 500, y, y - lab[..., 2] / 200], -1)
    return np.where(f > 6 / 29, f**3, 3 * (6 / 29) ** 2 * (f - 4 / 29))


def _light_from_n(n):
    return (n * _D65) @ _XYZ_TO_RGB.T


def _n_from_light(light):
    return (light @ np.linalg.inv(_XYZ_TO_RGB).T) / _D65


def _without_glass(n):
    """What the ink itself reflects, from what is seen through the glass."""
    return n / (_SURFACE * (1 - _SCATTER) + _SCATTER * n)


def _through_glass(n):
    return _SURFACE * (1 - _SCATTER) * n / (1 - _SCATTER * n)


# ---------- blurs: the glass and the eye ----------
def _blur(a, sigma):
    """Gaussian blur of (h, w, channels). It wraps around at the edges, hence `_widen`."""
    h, w = a.shape[:2]
    fx, fy = np.fft.rfftfreq(w)[None], np.fft.fftfreq(h)[:, None]
    response = np.exp(-2 * (np.pi * sigma) ** 2 * (fx**2 + fy**2))
    return np.fft.irfft2(np.fft.rfft2(a, axes=(0, 1)) * response[..., None], (h, w), axes=(0, 1))


def _widen(a):
    return np.pad(a, ((24, 26), (24, 24), (0, 0)), mode="edge")


def _unwiden(a):
    return a[24 : 24 + HEIGHT, 24 : 24 + WIDTH]


def _softened(a, sigma):
    """An (h, w) picture, blurred."""
    return _unwiden(_blur(_widen(a[..., None]), sigma))[..., 0]


def _eye(response, most):
    """One eye channel's blur, correlated with itself: a (2R+1, 2R+1) table, and R."""
    cycles = np.hypot(*np.meshgrid(np.fft.fftfreq(256), np.fft.fftfreq(256))) * _DOTS_PER_DEGREE
    spot = np.fft.fftshift(np.real(np.fft.ifft2(response(cycles))))
    faint = np.argmax(spot[128, 128:] / spot[128, 128] < 0.001)
    R = int(min(most, max(2, faint)))
    r = np.hypot(*np.mgrid[-128:128, -128:128])
    spot = np.where(r < R, spot * np.cos(0.5 * np.pi * r / R) ** 2, 0)
    spot /= spot.sum()
    table = np.fft.fftshift(np.real(np.fft.ifft2(np.abs(np.fft.fft2(np.fft.ifftshift(spot))) ** 2)))
    R *= 2
    return np.ascontiguousarray(table[128 - R : 129 + R, 128 - R : 129 + R]), R


@lru_cache(maxsize=1)
def _eyes():
    """Lightness: Nasanen 1984, at 11 cd/m2. Colour: after Mullen 1985, but sharper, or coloured dots clump."""
    return (
        *_eye(lambda f: np.exp(-f / (0.525 * np.log(11) + 3.91)), 13),
        *_eye(lambda f: np.exp(-0.27 * f), 32),
    )


# ---------- 1. what the panel can show of the photo ----------
def _fit(light):
    """The photo's black and white fitted onto the panel's, which reflects only 1 to 33% of the light."""
    black, white = _light_from_n(_n_from_lab([_BLACK_INK, _WHITE_INK]))
    luma = np.array([0.299, 0.587, 0.114])
    lift = (black @ luma) / (white @ luma)
    out = white * (lift + (1 - lift) * light.astype(float))

    def lightness(y):
        return _lab_from_n(np.asarray(y)[..., None].repeat(3, -1))[..., 0]

    L = lightness(np.maximum(out @ _RGB_TO_XYZ[1], 0))
    darkest = lightness(lift * white @ _RGB_TO_XYZ[1])
    fade = np.clip(1 - (L - darkest) / (_SHADOW_END - darkest), 0, 1) ** 2
    return (out + (black - lift * white) * fade[..., None]).astype(np.float32)


def _redness(L, ab):
    """How much each dot belongs to a red part, 0 to 1."""
    chroma, hue = np.hypot(ab[..., 0], ab[..., 1]), np.degrees(np.arctan2(ab[..., 1], ab[..., 0]))
    return _softened(np.clip((chroma - 18) / 10, 0, 1) * np.clip((48 - abs(hue - 12)) / 12, 0, 1), 1.2)


def tone(light):
    lab = _lab_from_n(_n_from_light(_fit(light)))
    L = lab[..., 0]
    red = _redness(L, lab[..., 1:])
    drawn = np.clip(L + (_DETAIL - 1) * red * (L - _softened(L, 7)), 8.7, 63)
    return _light_from_n(_n_from_lab(np.concatenate([drawn[..., None], lab[..., 1:]], -1))).astype(np.float32)


def _toward_red_ink(L, ab):
    """Pinkish reds get the hue of the red ink. Otherwise they need white and grey dots, which show as specks."""
    red = _redness(L, ab)
    ink = ab.copy()
    ink[..., 1] = np.maximum(ink[..., 1], 0.5 * ink[..., 0])
    return red, ab * (1 - red[..., None]) + ink * red[..., None]


# ---------- 2. which shades a dot may take ----------
def _best_mix(want, grain=0.02, steps=150):
    """The share of each shade in the mix that comes closest to each wanted colour, (colours, shades). Shades that
    look very different from the colour cost a little extra. Projected gradient with momentum."""
    ink, goal = _without_glass(_n_from_lab(LAB)), _without_glass(_n_from_lab(want))

    def seen(n):
        return _lab_from_n(_through_glass(n))

    slope, h = np.zeros((len(want), 3, 3)), 1e-4
    for c in range(3):
        slope[:, :, c] = (seen(goal + h * np.eye(3)[c]) - seen(goal - h * np.eye(3)[c])) / 2 / h
    error = np.einsum("nij,npj->npi", slope, ink[None] - goal[:, None])
    square = np.einsum("npi,nqi->npq", error, error)
    extra = grain * ((LAB[None] - want[:, None]) ** 2).sum(-1)
    most = 2.02 * np.linalg.eigvalsh(np.einsum("npi,npj->nij", error, error))[:, -1:] + 1e-9
    share = np.full((len(want), COUNT), 1 / COUNT)
    look, pace, each = share, 1.0, np.arange(len(want))
    ranks = np.arange(1, COUNT + 1)
    for _ in range(steps):
        v = look - (2 * np.einsum("npq,nq->np", square, look) + extra) / most
        falling = -np.sort(-v, 1)
        total = np.cumsum(falling, 1) - 1
        kept = (falling - total / ranks > 0).sum(1)
        new = np.maximum(v - (total[each, kept - 1] / kept)[:, None], 0)
        faster = (1 + np.sqrt(1 + 4 * pace * pace)) / 2
        look = new + (pace - 1) / faster * (new - share)
        share, pace = new, faster
    return share


def _bits(*shades) -> np.uint64:
    return np.uint64(sum(1 << int(i) for i in shades))


def offered(L, ab):
    """The shades each dot may take, as bits: those in the best mix for its colour. Colours are looked up in small
    steps, a little scattered per dot, so that no edge shows where the list changes."""
    red, near = _toward_red_ink(L, ab)
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]

    def scatter(s):
        return 2 * ((52.9829189 * ((0.06711056 * (x + s) + 0.00583715 * (y + 3 * s)) % 1)) % 1) - 1

    step = np.array([1.5, 2, 2.0])
    spread = [L + 1.5 * scatter(0), near[..., 0] + 1.5 * scatter(17), near[..., 1] + 1.5 * scatter(41)]
    colours, where = np.unique(
        np.round(np.stack(spread, -1) / step).astype(int).reshape(-1, 3), axis=0, return_inverse=True
    )
    want = np.maximum(colours * step, [3, -99, -99])
    share = np.concatenate([_best_mix(want[i : i + 4096]) for i in range(0, len(want), 4096)])
    chosen = (share > 0.04) | (share >= np.sort(share, 1)[:, -2:-1])
    bits = (chosen * (np.uint64(1) << np.arange(COUNT, dtype=np.uint64))).sum(1).astype(np.uint64)
    bits = bits[where.ravel()].reshape(HEIGHT, WIDTH)

    inside = (red > 0.5) & (L < _RED_MOST)
    for part, add, drop in (
        (inside, (), (WHITE, YELLOW, _LIGHT_BEIGE)),
        (inside, (_DEEP_RED, _DARK_RED), ()),
        (inside & (L > _RED_BRIGHT), (_BRIGHT_RED,), ()),
        (inside & (L > _RED_LIGHT), (_ORANGE_RED,), ()),
        (inside & (L <= _RED_LIGHT), (), (_ORANGE_RED,)),
        (inside & (L <= _RED_BLACK), (BLACK,), ()),
        (inside & (L > _RED_BLACK), (), (BLACK, _BLUE_GREY, _DARK_GREY)),
    ):
        bits = np.where(part, (bits | _bits(*add)) & ~_bits(*drop), bits)
    return bits


# ---------- 3. which colour to aim for ----------
def _ladder(shades, L):
    """The a*, b* that these shades have at each dot's lightness."""
    t = LAB[shades]
    t = t[np.lexsort(t.T[::-1])]
    return np.stack([np.interp(L, t[:, 0], t[:, c]) for c in (1, 2)], -1)


def aim(L, ab):
    """The photo's a*, b* minus what would only show as specks or as the wrong hue."""
    _, ab = _toward_red_ink(L, ab)
    yellows, reds = ([i for i, (ink, _) in enumerate(SHADES) if ink == name] for name in ("yellow", "red"))

    def dot(p, q):
        return (p * q).sum(-1)

    def cross(p, q):
        return p[..., 0] * q[..., 1] - p[..., 1] * q[..., 0]

    # The colour as grey + wy x yellow + wr x red, neither below 0.
    grey = _ladder(_GREYS, L)
    yellow, red = _ladder(yellows, L) - grey, _ladder(reds, L) - grey
    tint = ab - grey
    det = cross(yellow, red)
    det = np.where(np.abs(det) < 1e-6, 1e-6, det)
    wy, wr = cross(tint, red) / det, cross(yellow, tint) / det
    no_yellow, no_red = wy < 0, wr < 0
    only_yellow = np.maximum(dot(tint, yellow) / dot(yellow, yellow), 0)
    only_red = np.maximum(dot(tint, red) / dot(red, red), 0)
    wy, wr = (
        np.where(no_yellow, 0, np.where(no_red, only_yellow, wy)),
        np.where(no_red, 0, np.where(no_yellow, only_red, wr)),
    )
    # A tint that needs under 20% coloured dots fades out, and is gone at 8%.
    k = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2)
    k /= k.sum()
    share = np.pad(wy + wr, 6, mode="edge")
    for axis in (1, 0):
        share = np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), axis, share)
    keep = np.clip((share - 0.08) / 0.12, 0, 1)
    ab = ab - (1 - keep)[..., None] * (wy[..., None] * yellow + wr[..., None] * red)
    # Red dots are there for redness only: no yellower than yellow and red give at this redness.
    yellow, red = yellow + grey, red + grey
    w = np.clip((ab[..., 0] - yellow[..., 0]) / np.maximum(red[..., 0] - yellow[..., 0], 1e-3), 0, 1)
    most = (1 - w) * yellow[..., 1] + w * red[..., 1]
    return np.stack([ab[..., 0], np.minimum(ab[..., 1], most)], -1)


# ---------- 4. the search ----------
def _compiled() -> Path | None:
    """The search as this app image brings it, or compiled now where there is a C compiler."""
    ready = HERE / "shades_search.so"
    if ready.is_file():
        return ready
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        return None
    built = Path(tempfile.mkdtemp(prefix="eink-studio-")) / "shades_search.so"
    # Without contraction every processor rounds alike.
    flags = ["-O3", "-ffp-contract=off", "-shared", "-fPIC"]
    subprocess.run(
        [compiler, *flags, "-o", built, HERE / "shades_search.c"],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return built


@lru_cache(maxsize=1)
def _library():
    try:
        path = _compiled()
        search = ctypes.CDLL(str(path)).search if path else None
    except (OSError, AttributeError, subprocess.SubprocessError) as err:
        _LOGGER.warning("Photos stay in four inks: the search does not start (%s)", err)
        return None
    if search is None:
        _LOGGER.info("Photos stay in four inks: there is no C compiler here")
        return None

    def array(kind):
        return np.ctypeslib.ndpointer(kind, flags="C")

    doubles, integer = array(np.float64), ctypes.c_int
    pattern, order, allowed = array(np.uint8), array(np.int32), array(np.uint64)
    search.argtypes = [doubles, doubles, integer]  # shade, beside, how many shades
    search.argtypes += [pattern, order, integer, integer]  # the pattern, the visiting order, height, width
    search.argtypes += [doubles, integer, doubles, integer]  # the eye: lightness, colour
    search.argtypes += [integer, allowed, doubles, doubles]  # rounds, shades allowed, error's slope, goal
    search.restype = integer
    return search


def available() -> bool:
    return _library() is not None


def _lab_slope(light):
    """For each dot, how a small change of its light changes lightness and colour: (dots, 3, 3)."""
    x = light @ _RGB_TO_XYZ.T / _D65
    d = np.where(x > 0.008856, np.maximum(x, 1e-12) ** (-2 / 3) / 3, 7.787) / _D65
    J = np.zeros((len(light), 3, 3))
    J[:, 0, 1] = 116 * _LIGHTNESS_WEIGHT * d[:, 1]
    J[:, 1, 0], J[:, 1, 1] = 500 * d[:, 0], -500 * d[:, 1]
    J[:, 2, 1], J[:, 2, 2] = 200 * d[:, 1], -200 * d[:, 2]
    return J @ _RGB_TO_XYZ


def _glass_gain(reflected):
    """What each dot shows through the glass, per unit of light it reflects: light bounces between ink and
    surface, and spreads."""
    R = _widen(reflected)
    bounce = total = R
    for _ in range(3):
        last, bounce = bounce, R * _SCATTER * _blur(bounce, _GLASS_BLUR)
        total = total + bounce
    q = np.clip(bounce / np.maximum(last, 1e-12), 0, 0.95)  # the bounces after the third, summed as a series
    return _SURFACE * (1 - _SCATTER) * _unwiden((total + bounce * q / (1 - q)) / R)


def shades_of(light: np.ndarray, exact: np.ndarray | None = None) -> np.ndarray:
    """(300, 400, 3) linear sRGB to the shade number of each dot. `exact`: the ink (0..3) a dot must be, else -1."""
    search = _library()
    if search is None:
        raise RuntimeError("The search for 16 shades is not available here")
    size = HEIGHT * WIDTH
    ink = _without_glass(_n_from_lab(LAB))
    target = _lab_from_n(_n_from_light(tone(light)))
    L, ab = target[..., 0], target[..., 1:]
    bits = offered(L, ab)
    wanted = np.concatenate([L[..., None], aim(L, ab)], -1)
    if exact is not None:
        for code, number in enumerate(INKS):
            here = exact == code
            bits[here], wanted[here] = _bits(number), LAB[number]
    # Fixed seeds: a photo always gives the same image.
    order = np.random.default_rng(20260809).permutation(size).astype(np.int32)
    noise = np.random.default_rng(1).normal(0, 4, (HEIGHT, WIDTH, 1)) * [1, 0, 0]

    def reflected(s):
        """What every dot reflects, the shift from its 4 neighbours included."""
        q = np.pad(s, 1, mode="edge")
        sides = q[:-2, 1:-1], q[2:, 1:-1], q[1:-1, :-2], q[1:-1, 2:]
        return np.clip(ink[s] + sum(_BESIDE[s, side] for side in sides), 1e-4, 1)

    def place():
        start = wanted + noise
        distance = [
            np.where(bits >> np.uint64(i) & np.uint64(1), ((start - LAB[i]) ** 2).sum(-1), np.inf)
            for i in range(COUNT)
        ]
        s = np.stack(distance, -1).argmin(-1).astype(np.uint8)
        goal_light = _light_from_n(_n_from_lab(wanted)).astype(np.float32).astype(float).reshape(-1, 3)
        slope = _lab_slope(goal_light)
        goal = np.einsum("nij,nj->ni", slope, goal_light)
        for _ in range(3):  # the glass depends on the pattern, so look again each time
            gain = _glass_gain(reflected(s)).reshape(-1, 3)
            M = np.ascontiguousarray(np.einsum("nij,jk,nk->nik", slope, _XYZ_TO_RGB * _D65, gain))
            allowed = np.ascontiguousarray(bits.reshape(-1))
            if search(ink, _BESIDE, COUNT, s, order, HEIGHT, WIDTH, *_eyes(), 6, allowed, M, goal) < 0:
                raise MemoryError("Not enough memory for a photo in 16 shades")
        return s

    s = place()
    # The search trades a little redness for less grain. So once more, asking for what is missing.
    shown = _lab_from_n(_through_glass(_unwiden(_blur(_widen(reflected(s)), 4))))
    asked = _lab_from_n(_unwiden(_blur(_widen(_n_from_lab(wanted)), 4)))
    wanted[..., 1] += np.clip(asked[..., 1] - shown[..., 1], 0, 12)
    return place()


def _linear(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float32) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def scale_photo_linear(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """A photo at `size`, resampled in linear light, as in the trials on a frame."""
    light = _linear(np.asarray(image.convert("RGB")))
    small = [
        np.asarray(
            Image.fromarray(np.ascontiguousarray(light[..., c])).resize(size, Image.Resampling.LANCZOS)
        )
        for c in range(3)
    ]
    x = np.clip(np.stack(small, -1), 0, 1)
    srgb = np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)
    return Image.fromarray((srgb * 255 + 0.5).astype(np.uint8))


def quantize_shades(rgb: bytes) -> np.ndarray:
    """The shade of each pixel of a 400 x 300 photo. Pixels that are exactly an ink, as in a passe-partout, stay it."""
    if len(rgb) != WIDTH * HEIGHT * 3:
        raise ValueError(f"expected {WIDTH * HEIGHT * 3} RGB bytes, got {len(rgb)}")
    pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)
    exact = np.full((HEIGHT, WIDTH), -1)
    for code, colour in enumerate(PALETTE):
        exact[np.all(pixels == colour, axis=-1)] = code
    return shades_of(_linear(pixels), exact)


# ---------- what the frame gets, and what the app shows ----------
# The layout is PPC1 of picpak-tesserae-client by varanu5: a name, the letter of a set of shades, three zeros, the
# CRC-32 of those eight bytes and the dots, then two dots a byte, the left one first, from the bottom row up.
# "S" is our set. Its numbers mean something else than those of varanu5's sets A and B.
HEAD = b"PPC1" + b"S" + bytes(3)
DOTS_AT = len(HEAD) + 4
SHADE_BYTES = DOTS_AT + WIDTH * HEIGHT // 2


def _sealed(dots: bytes) -> bytes:
    return HEAD + zlib.crc32(HEAD + dots).to_bytes(4, "little") + dots


def pack_shades(shades: np.ndarray) -> bytes:
    rows = np.asarray(shades, dtype=np.uint8)[::-1]
    return _sealed((rows[:, 0::2] << 4 | rows[:, 1::2]).tobytes())


def unpack_shades(data: bytes) -> np.ndarray:
    if not is_shades(data) or int.from_bytes(data[8:12], "little") != zlib.crc32(data[:8] + data[DOTS_AT:]):
        raise ValueError("This is not an image in 16 shades")
    dots = np.frombuffer(data, np.uint8, offset=DOTS_AT).reshape(HEIGHT, WIDTH // 2)
    return np.stack([dots >> 4, dots & 15], -1).reshape(HEIGHT, WIDTH)[::-1]


def is_shades(data: bytes) -> bool:
    return len(data) == SHADE_BYTES and data.startswith(HEAD)


_SWAPPED = bytes((b & 15) << 4 | b >> 4 for b in range(256))


def shades_upside_down(data: bytes) -> bytes:
    return _sealed(data[DOTS_AT:][::-1].translate(_SWAPPED))


def _preview_colours() -> np.ndarray:
    """The shades on a monitor, as much lighter than measured as the white of the other previews."""
    light = _light_from_n(_n_from_lab(LAB))
    white = _linear(np.array(PANEL_COLORS[1], dtype=np.uint8)) @ _RGB_TO_XYZ[1]
    v = np.clip(light * white / (light[WHITE] @ _RGB_TO_XYZ[1]), 0, 1)
    return (np.where(v > 0.0031308, 1.055 * v ** (1 / 2.4) - 0.055, 12.92 * v) * 255 + 0.5).astype(np.uint8)


PREVIEW_COLOURS = _preview_colours()


def shades_picture(shades: np.ndarray) -> Image.Image:
    """The dots as a picture for a monitor."""
    picture = Image.fromarray(np.ascontiguousarray(shades, dtype=np.uint8), mode="L").convert("P")
    picture.putpalette(PREVIEW_COLOURS.reshape(-1).tolist() + [0] * (768 - 3 * COUNT))
    return picture


def preview_shades(shades: np.ndarray, portrait: bool = False) -> bytes:
    """The image as PNG, upright."""
    picture = shades_picture(shades)
    if portrait:
        picture = picture.rotate(-90, expand=True)
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
