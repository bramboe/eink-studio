"""Better photos: dither a photo against the colours the PicPak panel really shows.

The classic render (render/__init__.py) matches the PicPak app byte for byte: it treats the four inks as pure
black, white, yellow and red. A real panel is much darker and duller than that: its white reflects about a
third of the light and its red is a dark wine red, so pure-colour maths leaves bright parts washed out, shadows
closed up and dark browns turned red.

This render:
  1. fits the photo into what the panel can show: lightness (CIELAB L*) between the panel's black and white, so
     mid-tones stay as light relative to the panel's white, colours a little softer;
  2. decides per pixel which inks it may use. A tint is written as grey + some yellow + some red; each ink is
     capped at what fits at that lightness (yellow is light, so a dark brown can hold only a little of it, and
     what does not fit is dropped rather than given to red); a tint that needs only a few coloured dots fades to
     grey, because a few dots read as loose specks, not as a tint;
  3. starts from Floyd-Steinberg error diffusion (in linear light, nearest allowed ink in CIELAB);
  4. improves that with Direct Binary Search (Analoui & Allebach 1992): a pixel takes another allowed ink when that
     brings the picture, as the eye sees it at arm's length, closer to the target. Lightness is judged with a
     sharper eye than colour. To run in numpy, pixels far enough apart that they cannot affect each other's
     judgement are tried at the same time. A dot much lighter or darker than what it aims for costs extra, so
     mixes stay calm (yellow with red, not yellow with black).

Pixels that are exactly one of the four logical inks (a passe-partout, a clock face) keep that ink, so they stay one
clean colour.

It needs no new firmware and no change on the frame: the output is the same 30,000-byte four-colour frame.

The ink colours are measured CIELAB values of two PicPak panels, from PAPERBOI by tjp
(https://github.com/tjp/paperboi, MIT licence, frames/A.npz and frames/B.npz, the level-0 shade of each ink),
averaged over both kinds of frame. The approach follows the picpak-color-research notes (toning, ink rules, DBS),
which in turn build on ideas in PAPERBOI's encode.py and search.c; no code of PAPERBOI is included.
"""

from __future__ import annotations

import numpy as np

from . import HEIGHT, PALETTE, WIDTH

# Code -> measured CIELAB of that ink (code order: black, white, yellow, red).
INK_LAB = np.array(
    (
        (7.76, 5.08, -4.57),
        (62.05, -1.31, 0.81),
        (54.62, 22.53, 64.36),
        (20.28, 31.08, 16.76),
    ),
    dtype=np.float64,
)
BLACK, WHITE, YELLOW, RED = range(4)

# How strongly photo colours carry over (1 = as they are).
CHROMA = 0.8
# Photo lightness below SHADOW is the panel's black and above HIGHLIGHT its white, so deep shadows and bright skies
# stay clean instead of getting loose dots of the other ink.
SHADOW, HIGHLIGHT = 0.08, 0.96
# A tint fades out below FADE_FROM of coloured dots (averaged nearby) and is kept in full from FADE_TO.
FADE_FROM, FADE_TO = 0.08, 0.20
# The eye at arm's length, in pixels: how far it blurs lightness and colour.
EYE_LIGHTNESS, EYE_COLOUR = 1.0, 2.0
# A dot more than SPECK_FROM (in L*) lighter or darker than what is aimed for there costs SPECK_COST per L* beyond
# that, squared. Without it a golden yellow is mixed from yellow and black dots, which reads as dirt; with it, from
# yellow, red and white. Dark tones, where black and red are both close, are left alone.
SPECK_COST, SPECK_FROM = 0.2, 20.0
DBS_PASSES = 4

_WHITE_XYZ = np.array((0.95047, 1.0, 1.08883))
_RGB_TO_XYZ = np.array(
    (
        (0.4124564, 0.3575761, 0.1804375),
        (0.2126729, 0.7151522, 0.0721750),
        (0.0193339, 0.1191920, 0.9503041),
    )
)
_XYZ_TO_RGB = np.linalg.inv(_RGB_TO_XYZ)


# ---------- colour ----------
def _srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_lab(linear: np.ndarray) -> np.ndarray:
    xyz = linear @ _RGB_TO_XYZ.T / _WHITE_XYZ
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(np.maximum(xyz, 0)), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack((116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])), -1)


def lab_to_linear(lab: np.ndarray) -> np.ndarray:
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16) / 116
    f = np.stack((fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200), -1)
    xyz = np.where(f > 6 / 29, f**3, 3 * (6 / 29) ** 2 * (f - 4 / 29))
    return (xyz * _WHITE_XYZ) @ _XYZ_TO_RGB.T


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0..255, shape (..., 3)) to CIELAB D65."""
    return linear_to_lab(_srgb_to_linear(rgb))


def _lab_slope(linear: np.ndarray) -> np.ndarray:
    """d CIELAB / d linear RGB at each pixel, (..., 3, 3): errors in the darks then weigh as much as in the lights."""
    xyz = linear @ _RGB_TO_XYZ.T / _WHITE_XYZ
    d = (
        np.where(xyz > (6 / 29) ** 3, np.maximum(xyz, 1e-6) ** (-2 / 3) / 3, 1 / (3 * (6 / 29) ** 2))
        / _WHITE_XYZ
    )
    J = np.zeros(linear.shape[:-1] + (3, 3))
    J[..., 0, 1] = 116 * d[..., 1]
    J[..., 1, 0], J[..., 1, 1] = 500 * d[..., 0], -500 * d[..., 1]
    J[..., 2, 1], J[..., 2, 2] = 200 * d[..., 1], -200 * d[..., 2]
    return J @ _RGB_TO_XYZ


INK_LINEAR = np.clip(lab_to_linear(INK_LAB), 0.0, 1.0)


def _blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur of an (h, w) array, edges mirrored."""
    r = max(1, int(3 * sigma + 0.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = a
    for axis in (0, 1):
        pad = [(0, 0)] * 2
        pad[axis] = (r, r)
        p = np.pad(out, pad, mode="reflect")
        n = out.shape[axis]
        out = sum(k[i] * np.take(p, np.arange(i, i + n), axis=axis) for i in range(2 * r + 1))
    return out


# ---------- 1. what to aim for ----------
def fit_to_panel(lab: np.ndarray) -> np.ndarray:
    """Fit CIELAB colours into the panel's range: lightness between its black and white, neutral greys on the
    line between the black and white inks, colours somewhat softened."""
    black, white = INK_LAB[BLACK], INK_LAB[WHITE]
    t = np.clip((lab[..., 0] / 100.0 - SHADOW) / (HIGHLIGHT - SHADOW), 0.0, 1.0)
    light = black[0] + (white[0] - black[0]) * t
    a = lab[..., 1] * CHROMA + black[1] + (white[1] - black[1]) * t
    b = lab[..., 2] * CHROMA + black[2] + (white[2] - black[2]) * t
    return np.stack((light, a, b), -1)


def ink_rules(target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Which inks each pixel may use, and the colour still worth aiming for.

    -> (target CIELAB with unreachable or speck-sized tints taken out, allowed inks as bits per pixel)."""
    L, ab = target[..., 0], target[..., 1:]
    kb, kw = INK_LAB[BLACK], INK_LAB[WHITE]

    def grey_at(lightness):
        t = np.clip((lightness - kb[0]) / (kw[0] - kb[0]), 0.0, 1.0)[..., None]
        return kb[1:] + t * (kw[1:] - kb[1:])

    grey = grey_at(L)
    yv = INK_LAB[YELLOW, 1:] - grey_at(np.float64(INK_LAB[YELLOW, 0]))
    rv = INK_LAB[RED, 1:] - grey_at(np.float64(INK_LAB[RED, 0]))
    tint = ab - grey
    # tint = wy * yellow + wr * red, neither below 0
    det = yv[0] * rv[1] - yv[1] * rv[0]
    wy = (tint[..., 0] * rv[1] - tint[..., 1] * rv[0]) / det
    wr = (yv[0] * tint[..., 1] - yv[1] * tint[..., 0]) / det
    only_y = np.maximum(tint @ yv / (yv @ yv), 0.0)
    only_r = np.maximum(tint @ rv / (rv @ rv), 0.0)
    wy, wr = (
        np.where(wy < 0, 0.0, np.where(wr < 0, only_y, wy)),
        np.where(wr < 0, 0.0, np.where(wy < 0, only_r, wr)),
    )

    # How much of an ink fits at this lightness? The rest of the dots must be black or white to keep it.
    Y = lab_to_linear(target) @ _RGB_TO_XYZ[1]
    Yb, Yw = (lab_to_linear(INK_LAB[[BLACK, WHITE]]) @ _RGB_TO_XYZ[1]).tolist()

    def fits(ink):
        Yi = float(lab_to_linear(INK_LAB[ink]) @ _RGB_TO_XYZ[1])
        return np.clip(np.minimum((Y - Yb) / max(Yi - Yb, 1e-6), (Yw - Y) / max(Yw - Yi, 1e-6)), 0.0, 1.0)

    wy = np.minimum(np.clip(wy, 0.0, 1.0), fits(YELLOW))
    wr = np.minimum(np.clip(wr, 0.0, 1.0), fits(RED))

    keep = np.clip((_blur(wy + wr, 2.0) - FADE_FROM) / (FADE_TO - FADE_FROM), 0.0, 1.0)
    aim = grey + keep[..., None] * (wy[..., None] * yv + wr[..., None] * rv)
    allow = np.full(L.shape, (1 << BLACK) | (1 << WHITE), dtype=np.uint8)
    # Where a tint is kept, both colour inks may be used: an orange mixes best from yellow and red, and a hard
    # switch between "only yellow" and "yellow and red" would show as a seam across a smooth gradient.
    allow |= np.where(_blur(wy + wr, 2.0) * keep > 0.02, (1 << YELLOW) | (1 << RED), 0).astype(np.uint8)
    return np.concatenate((L[..., None], aim), -1), allow


# ---------- 2. a first pattern: Floyd-Steinberg ----------
def _diffuse(target: np.ndarray, allow: np.ndarray) -> np.ndarray:
    """Serpentine Floyd-Steinberg. Error is passed on in linear light (so the light averages out right) and kept
    within what the inks can reach; each pixel takes the nearest allowed ink in CIELAB."""
    height, width = allow.shape
    lin = np.clip(lab_to_linear(target), 0.0, 1.0)
    lo, hi = INK_LINEAR.min(0).tolist(), INK_LINEAR.max(0).tolist()
    ink_lin = INK_LINEAR.tolist()
    # A pixel's CIELAB from its linear value is too slow per pixel in Python: compare in a cube-root space
    # instead, which ranks the inks almost as CIELAB does.
    ink_f = np.cbrt(INK_LINEAR @ _RGB_TO_XYZ.T / _WHITE_XYZ)
    ink_q = (
        np.stack(
            (116 * ink_f[:, 1], 500 * (ink_f[:, 0] - ink_f[:, 1]), 200 * (ink_f[:, 1] - ink_f[:, 2])), -1
        )
    ).tolist()
    M = (_RGB_TO_XYZ / _WHITE_XYZ[:, None]).tolist()
    rows, masks = lin.tolist(), allow.tolist()
    codes = np.zeros((height, width), dtype=np.uint8)
    out = codes.tolist()
    below = [[0.0, 0.0, 0.0] for _ in range(width + 2)]
    for y in range(height):
        nxt = [[0.0, 0.0, 0.0] for _ in range(width + 2)]
        step = 1 if y % 2 == 0 else -1
        xs = range(width) if step == 1 else range(width - 1, -1, -1)
        cr = cg = cb = 0.0
        row, mask, orow = rows[y], masks[y], out[y]
        for x in xs:
            e = below[x + 1]
            r = min(hi[0], max(lo[0], row[x][0] + cr + e[0]))
            g = min(hi[1], max(lo[1], row[x][1] + cg + e[1]))
            b = min(hi[2], max(lo[2], row[x][2] + cb + e[2]))
            X = (M[0][0] * r + M[0][1] * g + M[0][2] * b) ** (1 / 3)
            Yv = (M[1][0] * r + M[1][1] * g + M[1][2] * b) ** (1 / 3)
            Z = (M[2][0] * r + M[2][1] * g + M[2][2] * b) ** (1 / 3)
            q0, q1, q2 = 116 * Yv, 500 * (X - Yv), 200 * (Yv - Z)
            best, best_d, m = 0, float("inf"), mask[x]
            for k in range(4):
                if m >> k & 1:
                    iq = ink_q[k]
                    d = (q0 - iq[0]) ** 2 + (q1 - iq[1]) ** 2 + (q2 - iq[2]) ** 2
                    if d < best_d:
                        best, best_d = k, d
            orow[x] = best
            il = ink_lin[best]
            er, eg, eb = r - il[0], g - il[1], b - il[2]
            cr, cg, cb = er * 7 / 16, eg * 7 / 16, eb * 7 / 16
            for dx, w in ((-step, 3 / 16), (0, 5 / 16), (step, 1 / 16)):
                cell = nxt[x + 1 + dx]
                cell[0] += er * w
                cell[1] += eg * w
                cell[2] += eb * w
        below = nxt
    return np.array(out, dtype=np.uint8)


# ---------- 3. Direct Binary Search ----------
def _eye(sigma: float) -> tuple[np.ndarray, int]:
    """The eye's blur correlated with itself (a Gaussian sigma x sqrt 2), as a 1-D factor of the 2-D table, and
    its reach R in pixels."""
    s = sigma * np.sqrt(2)
    R = max(1, int(3 * s + 0.5))
    g = np.exp(-(np.arange(-R, R + 1) ** 2) / (2 * s**2)) / np.sqrt(4 * np.pi * sigma**2)
    return g, R


def _dbs(codes: np.ndarray, target: np.ndarray, allow: np.ndarray, passes: int = DBS_PASSES) -> np.ndarray:
    """Improve the pattern in place: a pixel takes another allowed ink when that lowers the error the eye sees.

    The error lives in CIELAB, linearised around each pixel's target. Each channel's error, blurred by the eye
    twice (its autocorrelation K), is kept in `ce`; a change d at one pixel costs d'K(0)d + 2 d'ce there. Pixels
    at least 2R+1 apart cannot see each other's changes, so a whole grid of them is tried at once."""
    height, width = codes.shape
    lin = np.clip(lab_to_linear(target), 1e-4, 1.0)
    J = _lab_slope(lin)
    v = np.einsum("hwij,kj->hwki", J, INK_LINEAR)  # each ink at each pixel, in error space
    t = np.einsum("hwij,hwj->hwi", J, lin)
    eyes = [_eye(EYE_LIGHTNESS), _eye(EYE_COLOUR), _eye(EYE_COLOUR)]
    R = max(r for _, r in eyes)
    S = 2 * R + 1
    ok = (allow[..., None] >> np.arange(4)) & 1 == 1
    # A dot much lighter or darker than what it aims for reads as a speck, even where the average is right. Only
    # where colour inks may be used: there another mix gives nearly the same colour, in a grey there is none.
    off = np.abs(INK_LAB[None, None, :, 0] - target[..., None, 0])  # (h, w, 4)
    tinted = (allow & ((1 << YELLOW) | (1 << RED)) != 0)[..., None]
    speck = np.where(tinted, SPECK_COST * np.maximum(off - SPECK_FROM, 0.0) ** 2, 0.0)

    e = np.take_along_axis(v, codes[..., None, None].astype(np.intp), 2)[..., 0, :] - t
    ce = []
    for c, (g, r) in enumerate(eyes):
        field = np.pad(e[..., c], R)  # zero outside the picture
        for axis in (0, 1):
            n = field.shape[axis]
            p = np.pad(field, [(r, r) if a == axis else (0, 0) for a in (0, 1)])
            field = sum(g[i] * np.take(p, np.arange(i, i + n), axis=axis) for i in range(2 * r + 1))
        ce.append(field)
    patches = [np.outer(g, g) for g, _ in eyes]
    centre = np.array([p[r, r] for p, (_, r) in zip(patches, eyes)])

    # The order in which the grids are tried changes every pass (fixed seed, so a photo always renders the same):
    # in one fixed order the grid's spacing shows through as a faint check pattern.
    rng = np.random.default_rng(0)
    offsets = [(oy, ox) for oy in range(S) for ox in range(S)]
    for _ in range(passes):
        changed = 0
        for k in rng.permutation(len(offsets)):
            oy, ox = offsets[k]
            ys, xs = np.mgrid[oy:height:S, ox:width:S]
            if ys.size == 0:
                continue
            ys, xs = ys.ravel(), xs.ravel()
            cur = codes[ys, xs]
            vp = v[ys, xs]  # (n, 4, 3)
            d = vp - vp[np.arange(len(cur)), cur][:, None, :]  # (n, 4, 3)
            local = np.stack([ce[c][ys + R, xs + R] for c in range(3)], -1)  # (n, 3)
            cost = (d * d * centre).sum(-1) + 2 * (d * local[:, None, :]).sum(-1)
            sp = speck[ys, xs]
            cost += sp - sp[np.arange(len(cur)), cur][:, None]
            cost[~ok[ys, xs]] = np.inf
            best = cost.argmin(1)
            take = cost[np.arange(len(cur)), best] < -1e-12
            if not take.any():
                continue
            ys, xs, best = ys[take], xs[take], best[take]
            dd = d[take, best]  # (m, 3)
            codes[ys, xs] = best
            changed += len(ys)
            for c, (patch, (_, r)) in enumerate(zip(patches, eyes)):
                oyy = ys[:, None, None] + R + np.arange(-r, r + 1)[None, :, None]
                oxx = xs[:, None, None] + R + np.arange(-r, r + 1)[None, None, :]
                ce[c][oyy, oxx] += patch[None] * dd[:, c, None, None]
        if changed == 0:
            break
    return codes


# ---------- the render ----------
def quantize_photo(rgb: bytes, width: int = WIDTH, height: int = HEIGHT) -> bytearray:
    """Return the palette code (0..3) for each pixel, upright, dithered against the measured inks."""
    n = width * height
    if len(rgb) != n * 3:
        raise ValueError(f"expected {n * 3} RGB bytes, got {len(rgb)}")
    pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(height, width, 3)
    target, allow = ink_rules(fit_to_panel(srgb_to_lab(pixels)))
    for code, colour in enumerate(PALETTE):  # exact inks stay that ink
        exact = np.all(pixels == colour, axis=-1)
        allow[exact] = 1 << code
        target[exact] = INK_LAB[code]
    codes = _dbs(_diffuse(target, allow), target, allow)
    return bytearray(codes.tobytes())


# ---------- text and graphics: no dithering, the nearest real ink ----------
def quantize_flat_inks(rgb: bytes, width: int = WIDTH, height: int = HEIGHT) -> bytearray:
    """Each pixel to the ink that looks nearest on a real panel, without dithering, so letters stay crisp. The
    four logical inks stay themselves; in-between colours (an orange, a grey, a soft edge) pick their ink by
    what the panel really shows instead of by pure-RGB maths."""
    n = width * height
    if len(rgb) != n * 3:
        raise ValueError(f"expected {n * 3} RGB bytes, got {len(rgb)}")
    pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(n, 3)
    target = fit_to_panel(srgb_to_lab(pixels))
    codes = np.argmin(((target[:, None, :] - INK_LAB[None, :, :]) ** 2).sum(-1), axis=1).astype(np.uint8)
    for code, colour in enumerate(PALETTE):
        codes[np.all(pixels == colour, axis=-1)] = code
    return bytearray(codes.tobytes())
