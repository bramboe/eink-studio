"""Screen profiles: what each kind of panel can show, and how a picture becomes its frame bytes.

Every screen has one profile. Items are made once (at the PicPak's 400×300, the library's own size) and
rendered again for a screen whose profile is bigger, from the best source the item has: a photo's original,
or the template drawn sharp at the panel's resolution. That render is kept beside the item until the item
changes.

- picpak_42: the PicPak frame. 400×300, four colours (BWRY), Bluetooth or Wi-Fi, one round button.
- spectra6_133: a Seeed XIAO ePaper kit with a 13.3″ E Ink Spectra 6 panel. 1600×1200, six colours, Wi-Fi,
  no button. Frame bytes are two pixels per byte with the colour codes Spectra 6 controllers use; this has
  not been checked on a real panel yet, and the preview colours are approximate.

`palette` holds the inks as the panel really shows them (sRGB, black and white first), and where they were measured.
The colour styles need it, so a panel without one renders an item one way.
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

from .render import (
    HEIGHT,
    COLOUR_STYLES,
    NEW_ITEM_STYLE,
    PALETTE,
    PANEL_COLORS,
    UNKNOWN_STYLE,
    WIDTH,
    fit_image,
    item_colour_style,
    quantize,
    render_flat,
    render_rgb,
)
from .render import shades
from .render.inks import scale_photo
from .render.templates import create_template
from .storage import _read_json, write_json

DEFAULT_PANEL = "picpak_42"
# Photos keep an original this large, so the biggest panel gets a sharp picture.
SOURCE_SIZE = (1600, 1200)

PANELS: dict[str, dict] = {
    "picpak_42": {
        "id": "picpak_42",
        "name": "PicPak 4.2″",
        "model": "PicPak",
        "size": "4.2″",
        "inches": 4.2,
        "width": 400,
        "height": 300,
        "colours": ["black", "white", "yellow", "red"],
        "colour_label": "4 colours",
        "connections": ["ble", "ble_wifi"],
        "button": True,
        "case_colours": True,
        "palette": {
            "inks": PANEL_COLORS,
            "source": "GottZ/open-PicPak, documentation/device.md",
        },
    },
    "spectra6_133": {
        "id": "spectra6_133",
        "name": "XIAO 13.3″ Spectra 6",
        "model": "XIAO ePaper 13.3″",
        "size": "13.3″",
        "inches": 13.3,
        "width": 1600,
        "height": 1200,
        "colours": ["black", "white", "yellow", "red", "blue", "green"],
        "colour_label": "6 colours",
        "connections": ["wifi"],
        "button": False,
        "case_colours": False,
        "palette": None,  # not measured yet
    },
}

# Spectra 6: logical colours (for choosing), approximate panel colours (preview only) and controller codes.
_SPECTRA_LOGICAL = ((0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0))
_SPECTRA_PREVIEW = (
    (28, 30, 34),
    (226, 226, 220),
    (232, 208, 50),
    (182, 36, 32),
    (40, 82, 170),
    (40, 110, 60),
)
_SPECTRA_CODES = np.array([0x0, 0x1, 0x2, 0x3, 0x5, 0x6], dtype=np.uint8)


def panel_for(device: dict) -> dict:
    return PANELS.get(device.get("panel") or DEFAULT_PANEL, PANELS[DEFAULT_PANEL])


def panel_style(panel: dict, design: dict | None) -> str:
    """The colour style this item gets on this panel: its own where the inks are measured, else the one way."""
    return item_colour_style(design) if panel["palette"] else "classic"


def gap_pixels(panel: dict, millimetres: float) -> int:
    """How many of this panel's pixels go into a space beside it, from the size of the panel in inches."""
    return round(millimetres * math.hypot(panel["width"], panel["height"]) / (panel["inches"] * 25.4))


def public_panels() -> list[dict]:
    return list(PANELS.values())


@dataclass
class PanelRender:
    frame: bytes
    preview: bytes  # PNG


def _palette_image(colours) -> Image.Image:
    flat = [channel for colour in colours for channel in colour]
    image = Image.new("P", (1, 1))
    image.putpalette(flat + list(colours[0]) * (256 - len(colours)))
    return image


ORIENTATIONS = ("landscape", "portrait")


def render_for(
    panel: dict, image: Image.Image, photo: bool, portrait: bool = False, style: str = "classic"
) -> PanelRender:
    """Turn an RGB picture into this panel's frame bytes and preview. Photos are dithered; text stays crisp.

    A portrait screen hangs turned a quarter clockwise: the picture is upright (3:4), the frame is that picture
    turned back to the panel's own landscape rows, and the preview stays upright. `style` is the item's colour
    style on a PicPak (other panels have one way)."""
    if not portrait:
        return _render_native(panel, image, photo, style)
    native = _render_native(panel, image.convert("RGB").rotate(90, expand=True), photo, style)
    upright = Image.open(io.BytesIO(native.preview)).rotate(-90, expand=True)
    buffer = io.BytesIO()
    upright.save(buffer, format="PNG", optimize=True)
    return PanelRender(native.frame, buffer.getvalue())


def _render_native(panel: dict, image: Image.Image, photo: bool, style: str = "classic") -> PanelRender:
    # The colour style is for PicPak panels only: their inks are measured. Other panels ignore it.
    if panel["id"] == "picpak_42":
        small = image if image.size == (WIDTH, HEIGHT) else fit_image(image)
        rgb = small.convert("RGB").tobytes()
        result = (render_rgb if photo else render_flat)(rgb, style, panel["palette"]["inks"])
        return PanelRender(result.frame, result.preview_png())
    size = (panel["width"], panel["height"])
    rgb = image.convert("RGB")
    if rgb.size != size:
        rgb = fit_image(rgb, size=size)
    dither = Image.Dither.FLOYDSTEINBERG if photo else Image.Dither.NONE
    indexed = rgb.quantize(palette=_palette_image(_SPECTRA_LOGICAL), dither=dither)
    indices = np.asarray(indexed, dtype=np.uint8)
    indices = np.where(indices < len(_SPECTRA_LOGICAL), indices, 0)
    codes = _SPECTRA_CODES[indices]
    frame = ((codes[:, 0::2] << 4) | codes[:, 1::2]).astype(np.uint8).tobytes()
    preview = Image.fromarray(indices, mode="L").convert("P")
    preview.putpalette([c for colour in _SPECTRA_PREVIEW for c in colour])
    buffer = io.BytesIO()
    preview.save(buffer, format="PNG", optimize=True)
    return PanelRender(frame, buffer.getvalue())


def frame_bytes(panel: dict) -> int:
    return panel["width"] * panel["height"] // (4 if panel["id"] == "picpak_42" else 2)


# ---------- photo framing: where a photo sits on a landscape and on a portrait screen ----------
SHAPES = {"landscape": 4 / 3, "portrait": 3 / 4}
# One photo over screens side by side is one wide picture, with a framing of its own per number of screens:
# "landscape-2" is what two landscape screens show together.
SPLITS = (2, 3, 4)
WIDE = {f"{shape}-{count}": (shape, count) for shape in SHAPES for count in SPLITS}


def clean_crop(raw) -> dict:
    """{shape: {cx, cy, zoom}}: the centre of the visible part (0–1 of the photo) and how far it is zoomed
    in from filling the screen (1–4). The shape is that of one screen or of several (WIDE). One left out is
    centred."""
    if raw is None:
        return {}
    if not isinstance(raw, dict) or set(raw) - set(SHAPES) - set(WIDE):
        raise ValueError("Choose a landscape or portrait framing")
    clean = {}
    for shape, value in raw.items():
        if value is None:
            continue
        if not isinstance(value, dict) or set(value) - {"cx", "cy", "zoom"}:
            raise ValueError("A framing has cx, cy and zoom")
        try:
            cx, cy, zoom = (
                float(value.get("cx", 0.5)),
                float(value.get("cy", 0.5)),
                float(value.get("zoom", 1)),
            )
        except (TypeError, ValueError) as err:
            raise ValueError("Framing values must be numbers") from err
        if not (0 <= cx <= 1 and 0 <= cy <= 1 and 1 <= zoom <= 4):
            raise ValueError("Framing is outside the photo")
        clean[shape] = {"cx": round(cx, 4), "cy": round(cy, 4), "zoom": round(zoom, 3)}
    return clean


def crop_box(size: tuple[int, int], aspect: float, framing: dict | None) -> tuple[int, int, int, int]:
    """The part of a photo of `size` shown on a screen of `aspect` (width / height), kept inside the photo."""
    width, height = size
    framing = framing or {}
    zoom = max(1.0, float(framing.get("zoom", 1)))
    box_w, box_h = (height * aspect, height) if width / height > aspect else (width, width / aspect)
    box_w, box_h = box_w / zoom, box_h / zoom
    cx = min(max(float(framing.get("cx", 0.5)) * width, box_w / 2), width - box_w / 2)
    cy = min(max(float(framing.get("cy", 0.5)) * height, box_h / 2), height - box_h / 2)
    return (round(cx - box_w / 2), round(cy - box_h / 2), round(cx + box_w / 2), round(cy + box_h / 2))


def framed(image: Image.Image, shape: str, design: dict) -> Image.Image:
    """The photo cut to this shape the way the user framed it (centred when they did not)."""
    framing = (design.get("crop") or {}).get(shape)
    return image.crop(crop_box(image.size, SHAPES[shape], framing))


# ---------- passe-partout: a mat around the photo, drawn into the picture ----------
# Pure ink colours, so a mat is one clean colour on the panel (blue and green only on six-colour screens).
MAT_COLOURS = {
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "yellow": (255, 255, 0),
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "green": (0, 255, 0),
}
# The window's shape: the photo's own, or a fixed ratio (width:height).
MAT_RATIOS = {"photo": None, "1:1": 1, "4:5": 4 / 5, "5:4": 5 / 4, "3:4": 3 / 4, "4:3": 4 / 3}
MAT_RATIOS |= {"2:3": 2 / 3, "3:2": 3 / 2, "9:16": 9 / 16, "16:9": 16 / 9}
MAT_SIZE = (0.3, 0.95)  # how much of the screen the photo's window may fill
MAT_DEFAULT_SIZE = 0.8


def clean_mat(raw, current: dict | None = None) -> dict | None:
    """{colour, line, size: {shape: 0.3–0.95}, ratio: {shape: ratio}}, merged into the current mat; None turns
    the mat off."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"colour", "line", "size", "ratio"}:
        raise ValueError("A passe-partout has a colour, an edge line, a size and a shape")
    current = current or {}
    mat = {
        "colour": current.get("colour", "white"),
        "line": current.get("line", True),
        "size": dict(current.get("size") or {}),
        "ratio": dict(current.get("ratio") or {}),
    }
    if "colour" in raw:
        if raw["colour"] not in MAT_COLOURS:
            raise ValueError("Choose a passe-partout colour the screens can show")
        mat["colour"] = raw["colour"]
    if "line" in raw:
        if not isinstance(raw["line"], bool):
            raise ValueError("The edge line is on or off")
        mat["line"] = raw["line"]
    sizes, ratios = raw.get("size") or {}, raw.get("ratio") or {}
    if (
        not isinstance(sizes, dict)
        or not isinstance(ratios, dict)
        or (set(sizes) | set(ratios)) - set(SHAPES)
    ):
        raise ValueError("Choose a landscape or portrait setting")
    for shape, value in sizes.items():
        try:
            value = float(value)
        except (TypeError, ValueError) as err:
            raise ValueError("The passe-partout size must be a number") from err
        if not MAT_SIZE[0] <= value <= MAT_SIZE[1]:
            raise ValueError("The passe-partout size is outside the supported range")
        mat["size"][shape] = round(value, 3)
    for shape, value in ratios.items():
        if value not in MAT_RATIOS:
            raise ValueError("Choose a photo shape from the list")
        mat["ratio"][shape] = value
    return mat


def mat_aspect(mat: dict, shape: str, photo_aspect: float) -> float:
    """The window's width / height for this screen shape."""
    return MAT_RATIOS.get((mat.get("ratio") or {}).get(shape, "photo")) or photo_aspect


def mat_window(size: tuple[int, int], aspect: float, scale: float) -> tuple[int, int, int, int]:
    """Where the photo shows through the mat: a window of `aspect`, as large as `scale` of the largest that
    fits the screen, centred left to right and a little above the middle (a wider bottom, as framers do)."""
    width, height = size
    fit_w, fit_h = (width, width / aspect) if aspect > width / height else (height * aspect, height)
    win_w, win_h = max(1, round(fit_w * scale)), max(1, round(fit_h * scale))
    left = (width - win_w) // 2
    top = round((height - win_h) * 0.45)
    return (left, top, left + win_w, top + win_h)


SHADES = "shades"  # not a colour style to choose: how a photo is made for a frame that draws 16 shades


def _scaled(image: Image.Image, size: tuple[int, int], style: str) -> Image.Image:
    """A photo already cut to the shape of `size`, at that size."""
    if style == "measured":
        return scale_photo(image, size)
    if style == SHADES:
        return shades.scale_photo_linear(image, size)
    return fit_image(image, size=size)


def photo_picture(
    image: Image.Image,
    shape: str,
    design: dict,
    size: tuple[int, int],
    inks: tuple[str, ...] | list[str] = (),
    style: str = "classic",
    across: int = 1,
) -> Image.Image:
    """A photo for a screen of `size` and `shape` with these `inks`: framed the way the user chose, adjusted,
    and, with a passe-partout, set in a mat (the mat itself is never adjusted, so it stays one clean colour).
    The measured colour style and the 16 shades have their own way to shrink a photo. `across` is how many
    screens show it together; `size` is then that of all of them, with the space between them."""
    image = image.convert("RGB")
    framing = (design.get("crop") or {}).get(f"{shape}-{across}" if across > 1 else shape)
    aspect = size[0] / size[1] if across > 1 else SHAPES[shape]
    mat = design.get("mat")
    if not mat:
        return _adjusted(
            _scaled(image.crop(crop_box(image.size, aspect, framing)), size, style),
            design.get("adjust"),
        )
    scale = float((mat.get("size") or {}).get(shape, MAT_DEFAULT_SIZE))
    left, top, right, bottom = mat_window(size, mat_aspect(mat, shape, image.width / image.height), scale)
    window = (right - left, bottom - top)
    photo = image.crop(crop_box(image.size, window[0] / window[1], framing))
    if style in ("measured", SHADES):
        photo = _scaled(photo, window, style)
    else:
        photo = photo.resize(window, Image.Resampling.LANCZOS)
    colour = mat.get("colour", "white") if mat.get("colour") in MAT_COLOURS else "white"
    if inks and colour not in inks:
        colour = "black"  # blue or green on a four-colour screen, as drawings do
    canvas = Image.new("RGB", size, MAT_COLOURS[colour])
    canvas.paste(_adjusted(photo, design.get("adjust")), (left, top))
    if mat.get("line", True):
        # The cut edge of the mat: a fine line, dark on a light mat and white on a dark one.
        line = max(1, size[0] // 400)
        ink = (0, 0, 0) if colour in ("white", "yellow") else (255, 255, 255)
        ImageDraw.Draw(canvas).rectangle(
            (left - line, top - line, right + line - 1, bottom + line - 1), outline=ink, width=line
        )
    return canvas


# ---------- an item, at a panel's resolution ----------
def _upscaled(folder: Path, size: tuple[int, int]) -> Image.Image:
    path = folder / "source.png"
    if not path.is_file():
        path = folder / "preview.png"
    return fit_image(Image.open(path), size=size)


def _adjusted(image: Image.Image, adjust: dict | None) -> Image.Image:
    adjust = adjust or {}
    brightness, contrast = float(adjust.get("brightness", 0)), float(adjust.get("contrast", 0))
    if brightness:
        image = ImageEnhance.Brightness(image).enhance(max(0.1, 1 + brightness / 100))
    if contrast:
        image = ImageEnhance.Contrast(image).enhance(max(0.1, 1 + contrast / 100))
    return image


def design_image(folder: Path, design: dict, panel: dict, portrait: bool = False) -> tuple[Image.Image, bool]:
    """The item as an upright RGB picture at the panel's size (turned to 3:4 for a portrait screen), and
    whether it is a photo (dithered)."""
    size = (panel["height"], panel["width"]) if portrait else (panel["width"], panel["height"])
    template = design.get("template")
    photo = design.get("type", "photo") == "photo"
    original = folder / "original.png"
    shape = "portrait" if portrait else "landscape"
    if photo and template in (None, "photo") and original.is_file():
        style = panel_style(panel, design)
        return photo_picture(Image.open(original), shape, design, size, panel["colours"], style), True
    if template == "combo":
        values = design.get("config") or design.get("template_values") or {}
        return combo_image(folder.parent, values, panel, portrait), False
    scale = max(1, panel["width"] // WIDTH)
    if template == "drawing":
        # The finished drawing at full size (older drawings: their 400×300 picture), fitted to this screen.
        for name in ("full.png", "source.png", "preview.png"):
            if (folder / name).is_file():
                drawing = Image.open(folder / name).convert("RGB")
                image = create_template("drawing", {}, drawing, resolution=scale, portrait=portrait)
                return (image if image.size == size else fit_image(image, size=size)), photo
    if template and template != "drawing":
        source = Image.open(original).convert("RGB") if original.is_file() else None
        if source is not None and photo:
            source = _adjusted(framed(source, shape, design), design.get("adjust"))
        try:
            image = create_template(
                template,
                design.get("config") or design.get("template_values") or {},
                source,
                resolution=scale,
                portrait=portrait,
                stale_since=design.get("stale_since"),
            )
            return (image if image.size == size else fit_image(image, size=size)), photo
        except ValueError:
            pass
    # Drawings and older items: their 400×300 picture, enlarged.
    return _upscaled(folder, size), photo


# ---------- two items on one screen ----------
COMBO_LAYOUTS = ("side", "stacked")
COMBO_SPLITS = {"even": 0.5, "first": 0.6, "second": 0.4}


def combo_ids(values: dict | None) -> list[str]:
    return [str((values or {}).get(key) or "") for key in ("first", "second")]


def check_combo(root: Path, values: dict) -> None:
    """Both items exist and are not combinations themselves; else ValueError."""
    if values.get("layout", "side") not in COMBO_LAYOUTS or values.get("split", "even") not in COMBO_SPLITS:
        raise ValueError("Choose how the two items are placed")
    for design_id in combo_ids(values):
        design = _combo_part(root, design_id)
        if design is None:
            raise ValueError("Choose two items from your library")
        if design.get("template") == "combo":
            raise ValueError("A combination cannot hold another combination")


def _combo_part(root: Path, design_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{32}", design_id):
        return None
    design = _read_json(root / design_id / "design.json", None)
    return design if isinstance(design, dict) else None


def combo_image(root: Path, values: dict, panel: dict, portrait: bool = False) -> Image.Image:
    """Two items laid out again for their part of the screen, in pure inks: a photo is dithered here, in its
    own colour style, so the text beside it stays crisp. A portrait screen always puts them above each other."""
    scale = max(1, panel["width"] // WIDTH)
    width, height = (HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT)
    share = COMBO_SPLITS.get(values.get("split", "even"), 0.5)
    side = values.get("layout", "side") == "side" and not portrait
    cut = round((width if side else height) * share)
    boxes = (
        ((0, 0, cut, height), (cut, 0, width, height))
        if side
        else ((0, 0, width, cut), (0, cut, width, height))
    )
    canvas = Image.new("RGB", (width * scale, height * scale), (255, 255, 255))
    for design_id, (left, top, right, bottom) in zip(combo_ids(values), boxes):
        design = _combo_part(root, design_id)
        if design is None or design.get("template") == "combo":
            continue
        picture = _part_image(root / design_id, design, panel, (right - left, bottom - top), scale)
        photo = design.get("type", "photo") == "photo"
        canvas.paste(_in_inks(panel, picture, photo, item_colour_style(design)), (left * scale, top * scale))
    line = (cut - 1, 0, cut, height) if side else (0, cut - 1, width, cut)
    ends = (line[2] + 1, line[3]) if side else (line[2], line[3] + 1)
    ImageDraw.Draw(canvas).rectangle(
        (line[0] * scale, line[1] * scale, ends[0] * scale - 1, ends[1] * scale - 1), fill=(0, 0, 0)
    )
    return canvas


def _part_image(folder: Path, design: dict, panel: dict, layout: tuple[int, int], scale: int) -> Image.Image:
    size = (layout[0] * scale, layout[1] * scale)
    template, original = design.get("template"), folder / "original.png"
    shape = "landscape" if size[0] >= size[1] else "portrait"
    if template in (None, "photo") and original.is_file():
        image = Image.open(original).convert("RGB")
        if design.get("mat"):
            return photo_picture(image, shape, design, size, panel["colours"], panel_style(panel, design))
        box = crop_box(image.size, size[0] / size[1], (design.get("crop") or {}).get(shape))
        return _adjusted(_scaled(image.crop(box), size, panel_style(panel, design)), design.get("adjust"))
    values, source = design.get("config") or design.get("template_values") or {}, None
    if template == "drawing":
        values = {}
        found = next((folder / n for n in ("full.png", "source.png") if (folder / n).is_file()), None)
        source = Image.open(found).convert("RGB") if found else None
    elif original.is_file():
        source = _adjusted(Image.open(original).convert("RGB"), design.get("adjust"))
    if template:
        try:
            return create_template(
                template,
                values,
                source,
                resolution=scale,
                layout=layout,
                stale_since=design.get("stale_since"),
            )
        except ValueError:
            pass
    return _upscaled(folder, size)


def _in_inks(panel: dict, image: Image.Image, photo: bool, style: str) -> Image.Image:
    """The picture in this panel's pure inks, which a later flat render leaves exactly as they are."""
    image = image.convert("RGB")
    if panel["id"] != DEFAULT_PANEL:
        dither = Image.Dither.FLOYDSTEINBERG if photo else Image.Dither.NONE
        return image.quantize(palette=_palette_image(_SPECTRA_LOGICAL), dither=dither).convert("RGB")
    codes = quantize(image.tobytes(), photo, style, image.width, image.height, panel["palette"]["inks"])
    return Image.frombytes("RGB", image.size, bytes(c for code in codes for c in PALETTE[code]))


def draw_template(
    root: Path,
    template_id: str,
    values: dict | None,
    source: Image.Image | None = None,
    *,
    portrait: bool = False,
    stale_since: str | None = None,
) -> Image.Image:
    """An item at the library's own size. `root` is the folder of all items: a combination draws two of them."""
    if template_id == "combo":
        check_combo(root, values or {})
        return combo_image(root, values or {}, PANELS[DEFAULT_PANEL], portrait)
    return create_template(template_id, values, source, portrait=portrait, stale_since=stale_since)


# Where an album item keeps the photo of each screen, when every screen has its own.
PER_SCREEN = "shuffle_per_screen"


def screen_photo(folder: Path, design: dict, device_id: str) -> Path | None:
    """The folder with this screen's own photo of an album item; None when it shows the item's shared picture."""
    own = folder / "screens" / device_id
    per_screen = (design.get("album") or {}).get("order") == PER_SCREEN
    return own if per_screen and (own / "original.png").is_file() else None


def design_render(folder: Path, design: dict, panel: dict, orientation: str = "landscape") -> PanelRender:
    """The item rendered for this panel and orientation, kept beside the item until the item changes."""
    portrait = orientation == "portrait"
    if panel["id"] == DEFAULT_PANEL and not portrait and (folder / "frame.bin").is_file():
        return PanelRender((folder / "frame.bin").read_bytes(), (folder / "preview.png").read_bytes())
    key = f"panel-{panel['id']}" + ("-portrait" if portrait else "")
    stamp_path = folder / f"{key}.json"
    frame_path, preview_path = folder / f"{key}.bin", folder / f"{key}.png"
    stamp = _read_json(stamp_path, None)
    if (
        isinstance(stamp, dict)
        and stamp.get("updated_at") == design.get("updated_at")
        and frame_path.is_file()
        and preview_path.is_file()
    ):
        return PanelRender(frame_path.read_bytes(), preview_path.read_bytes())
    image, photo = design_image(folder, design, panel, portrait)
    result = render_for(panel, image, photo, portrait, item_colour_style(design))
    frame_path.write_bytes(result.frame)
    preview_path.write_bytes(result.preview)
    write_json(stamp_path, {"updated_at": design.get("updated_at")})
    return result


def design_shades(folder: Path, design: dict, orientation: str = "landscape") -> PanelRender | None:
    """A photo in the 16 shades of a PicPak, kept beside the item until its picture changes. None for all else."""
    original = folder / "original.png"
    photo = design.get("type", "photo") == "photo" and design.get("template") in (None, "photo")
    if not photo or not original.is_file():
        return None
    portrait = orientation == "portrait"
    size = (HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT)
    inks = PANELS[DEFAULT_PANEL]["colours"]
    picture = photo_picture(Image.open(original), orientation, design, size, inks, SHADES)
    rgb = (picture.rotate(90, expand=True) if portrait else picture).tobytes()
    stamp = {"version": shades.VERSION, "picture": hashlib.sha256(rgb).hexdigest()}
    files = [folder / f"shades-{orientation}{end}" for end in (".bin", ".png", ".json")]
    if _read_json(files[2], None) == stamp and files[0].is_file() and files[1].is_file():
        return PanelRender(files[0].read_bytes(), files[1].read_bytes())
    dots = shades.quantize_shades(rgb)
    result = PanelRender(shades.pack_shades(dots), shades.preview_shades(dots, portrait))
    files[2].unlink(missing_ok=True)  # it goes last, so half a pair never counts
    files[0].write_bytes(result.frame)
    files[1].write_bytes(result.preview)
    write_json(files[2], stamp)
    return result


def wide_image(
    folder: Path, design: dict, panel: dict, count: int, orientation: str = "landscape", gap: int = 0
) -> tuple[Image.Image, bool]:
    """The item as one picture over `count` screens side by side, and whether it is a photo (dithered). A photo
    is cut to that shape, the way the user framed it for this many screens; it is never stretched. Between two
    screens is `gap` pixels of the picture that nobody sees."""
    portrait = orientation == "portrait"
    width, height = (panel["height"], panel["width"]) if portrait else (panel["width"], panel["height"])
    size = (width * count + gap * (count - 1), height)
    template, original = design.get("template"), folder / "original.png"
    if design.get("type", "photo") == "photo" and original.is_file():
        source = Image.open(original).convert("RGB")
        if template in (None, "photo"):
            style = panel_style(panel, design)
            picture = photo_picture(source, orientation, design, size, panel["colours"], style, across=count)
            return picture, True
        # A photo with a clock: one bar below the whole picture.
        scale = max(1, panel["width"] // WIDTH)
        values = design.get("config") or design.get("template_values") or {}
        source = _adjusted(source, design.get("adjust"))
        layout = (size[0] // scale, size[1] // scale)
        return create_template(template, values, source, resolution=scale, layout=layout), True
    image, photo = design_image(folder, design, panel, portrait)
    if photo:  # from before the originals were kept
        image = image.crop(crop_box(image.size, size[0] / size[1], None))
    return image.resize(size, Image.Resampling.LANCZOS), photo


def design_slices(
    folder: Path,
    design: dict,
    panel: dict,
    count: int,
    orientation: str = "landscape",
    only: int | None = None,
    gap_mm: float = 0,
) -> list[PanelRender]:
    """What each of `count` screens shows of an item split over them, from left to right; or `only` that one.
    With `gap_mm` of space between two pictures, that part is left out, so lines run on from frame to frame."""
    gap = gap_pixels(panel, gap_mm)
    image, photo = wide_image(folder, design, panel, count, orientation, gap)
    width, style = (image.width + gap) // count - gap, item_colour_style(design)
    return [
        render_for(
            panel,
            image.crop((index * (width + gap), 0, index * (width + gap) + width, image.height)),
            photo,
            orientation == "portrait",
            style,
        )
        for index in (range(count) if only is None else (only,))
    ]


# ---------- colour style: each item has its own; Settings picks the one new items start with ----------
def _photo_style_file(settings) -> Path:
    return settings.data_dir / "photos.json"


def default_colour_style(settings) -> str:
    """The colour style a new item starts with: the one chosen in Settings, else NEW_ITEM_STYLE."""
    saved = _read_json(_photo_style_file(settings), {})
    # "chosen" is new since the measured style. Every older setting moves on to it once.
    if not isinstance(saved, dict) or not saved.get("chosen") or saved.get("style") not in COLOUR_STYLES:
        return NEW_ITEM_STYLE
    return saved["style"]


def save_default_colour_style(settings, style: str) -> None:
    if style not in COLOUR_STYLES:
        raise ValueError(UNKNOWN_STYLE)
    saved = _read_json(_photo_style_file(settings), {})
    saved = saved if isinstance(saved, dict) else {}
    write_json(_photo_style_file(settings), {**saved, "style": style, "chosen": True})


def give_items_their_style(settings) -> int:
    """Once: version 0.1.32 had one photo style for the whole app, and other items were always classic. Every
    photo without a style of its own gets that one, so nothing changes how it looks. Returns how many got one."""
    saved = _read_json(_photo_style_file(settings), {})
    if not isinstance(saved, dict) or saved.get("per_item"):
        return 0
    style = item_colour_style({"colour_style": saved.get("style")})
    count = 0
    root = settings.data_dir / "designs"
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        design = _read_json(folder / "design.json", None)
        if not isinstance(design, dict) or design.get("type", "photo") != "photo" or "colour_style" in design:
            continue
        design["colour_style"] = style
        write_json(folder / "design.json", design)
        count += 1
    write_json(_photo_style_file(settings), {"style": style, "per_item": True})
    return count


# ---------- photo style: before and after, for the Photos setting ----------
_compare_cache: dict[tuple, bytes] = {}


def _sample_picture() -> Image.Image:
    """A built-in picture for when the library has no photo yet: a grey ramp, colour ramps and skin tones."""
    picture = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(picture)
    for x in range(WIDTH):
        v = round(255 * x / (WIDTH - 1))
        draw.line([(x, 0), (x, 59)], fill=(v, v, v))
        hue = Image.new("HSV", (1, 1), (round(255 * x / WIDTH), 255, 255)).convert("RGB").getpixel((0, 0))
        draw.line([(x, 60), (x, 119)], fill=hue)
        soft = tuple(round(c * 0.55 + 255 * 0.25) for c in hue)
        draw.line([(x, 120), (x, 179)], fill=soft)
    tones = [
        (250, 218, 192),
        (222, 171, 135),
        (166, 115, 82),
        (108, 69, 46),
        (64, 38, 26),
        (146, 166, 204),
        (90, 140, 77),
        (205, 50, 40),
    ]
    width = WIDTH // len(tones)
    for i, colour in enumerate(tones):
        draw.rectangle([i * width, 180, (i + 1) * width - 1, HEIGHT - 1], fill=colour)
    return picture


def _latest_photo(settings) -> dict | None:
    """The most recently changed photo in the library that still has a readable original."""
    root = settings.data_dir / "designs"
    found = []
    for folder in root.iterdir() if root.is_dir() else []:
        design = _read_json(folder / "design.json", None)
        if not isinstance(design, dict) or design.get("type", "photo") != "photo":
            continue
        if design.get("template") not in (None, "photo") or not (folder / "original.png").is_file():
            continue
        found.append({**design, "id": folder.name})
    for design in sorted(found, key=lambda d: str(d.get("updated_at") or ""), reverse=True):
        try:
            Image.open(root / design["id"] / "original.png").verify()
        except (OSError, SyntaxError, ValueError):
            continue
        return design
    return None


def photo_style_compare(
    settings, style: str, design_id: str | None = None, orientation: str = "landscape"
) -> bytes:
    """How an item looks on a PicPak in a colour style, as PNG in the colours the panel really has: that item, or
    else the newest photo in the library (or a built-in sample). Nothing is saved, so styles can be compared."""
    if style not in COLOUR_STYLES:
        raise ValueError(UNKNOWN_STYLE)
    panel, portrait = PANELS[DEFAULT_PANEL], orientation == "portrait"
    root = settings.data_dir / "designs"
    if design_id:
        design = _read_json(root / design_id / "design.json", None)
        if not isinstance(design, dict):
            raise FileNotFoundError(design_id)
    else:
        design = _latest_photo(settings)
    key = (f"{design['id']}:{design.get('updated_at')}" if design else "sample", style, orientation)
    if key in _compare_cache:
        return _compare_cache[key]
    if design:
        image, photo = design_image(root / design["id"], {**design, "colour_style": style}, panel, portrait)
    else:
        image, photo = _sample_picture(), True
    preview = render_for(panel, image, photo, portrait, style).preview
    if len(_compare_cache) > 8:
        _compare_cache.clear()
    _compare_cache[key] = preview
    return preview
