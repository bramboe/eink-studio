from __future__ import annotations

import base64
import io
import json
import shutil
import uuid
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Body, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageEnhance
from starlette.background import BackgroundTask

from eink_studio import insights, item_bin, library_file
from eink_studio.config import Settings
from eink_studio.groups import MOST_GAP
from eink_studio.panels import (
    PANELS,
    SHAPES,
    SPLITS,
    WIDE,
    clean_crop,
    clean_mat,
    design_image,
    design_render,
    design_slices,
    draw_template,
    framed,
    gap_pixels,
    default_colour_style,
    photo_picture,
    render_for,
)
from eink_studio.ics import load_url as load_ics_url
from eink_studio.refresh import clear_failure, show_again
from eink_studio.render import (
    HEIGHT,
    COLOUR_STYLES,
    WIDTH,
    fit_image,
    UNKNOWN_STYLE,
    item_colour_style,
    render_flat,
    render_rgb,
)
from eink_studio.render.templates import TEMPLATE_SPECS, create_template, font_catalog

from fastapi import APIRouter
from eink_studio.storage import file_lock, write_json
from eink_studio.designs_store import (
    MAX_UPLOAD,
    _design_path,
    _read_design,
    _parse_values,
    _parse_source_refresh,
    _store_design,
    _save_drawing_canvas,
    photo_pair,
)


def build_router(settings: Settings):
    router = APIRouter()

    @router.post("/api/render/preview")
    def render_preview(file: UploadFile | None = File(None), shape: str = Form("landscape")) -> Response:
        """Convert an upload to the panel format and return a PNG preview (landscape or portrait)."""
        if shape not in SHAPES:
            raise HTTPException(422, "Choose landscape or portrait")
        if file is None:
            raise HTTPException(
                400, "The photo did not arrive. Try again, or save the photo to your device first."
            )
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Image exceeds 20 MB")
        try:
            portrait, panel = shape == "portrait", PANELS["picpak_42"]
            size, style = (HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT), default_colour_style(settings)
            if style == "measured":
                upright = photo_picture(photo_pair(data)[1], shape, {}, size, panel["colours"], style)
            else:
                upright = fit_image(Image.open(io.BytesIO(data)), size=size)
            result = render_for(panel, upright, True, portrait, style)
        except Exception as err:  # noqa: BLE001 - onbekende of kapotte image
            raise HTTPException(400, f"Could not read image: {err}") from err
        return Response(content=result.preview, media_type="image/png")

    @router.get("/api/fonts")
    def list_fonts() -> dict:
        """Typefaces installed in the app image, and which family 'sans', 'serif' and 'mono' resolve to."""
        return font_catalog()

    @router.get("/api/templates")
    def list_templates() -> list[dict]:
        """Return the built-in layout catalog and its editable fields."""
        return list(TEMPLATE_SPECS)

    @router.post("/api/templates/{template_id}/preview")
    def template_preview(
        template_id: str,
        values: str = Form("{}"),
        file: UploadFile | None = File(None),
        shape: str = Form("landscape"),
        style: str | None = Form(None),
    ) -> Response:
        """Render a template preview in measured panel colors, laid out for a landscape or portrait screen, in this
        colour style (else the one new items start with)."""
        if shape not in SHAPES:
            raise HTTPException(422, "Choose landscape or portrait")
        if style is not None and style not in COLOUR_STYLES:
            raise HTTPException(422, UNKNOWN_STYLE)
        source = None
        if file:
            data = file.file.read(MAX_UPLOAD + 1)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, "Image exceeds 20 MB")
            try:
                source = fit_image(Image.open(io.BytesIO(data)))
            except Exception as err:  # noqa: BLE001 - bad upload
                raise HTTPException(400, f"Could not read image: {err}") from err
        portrait = shape == "portrait"
        try:
            template = draw_template(
                settings.data_dir / "designs", template_id, _parse_values(values), source, portrait=portrait
            )
            spec = next((item for item in TEMPLATE_SPECS if item["id"] == template_id), None)
            photo = bool(spec and spec.get("type") == "photo")
            style = style or default_colour_style(settings)
            result = render_for(PANELS["picpak_42"], template, photo, portrait, style)
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        return Response(content=result.preview, media_type="image/png")

    @router.post("/api/designs/template", status_code=201)
    def save_template_design(
        name: str = Form(...),
        template_id: str = Form(...),
        values: str = Form("{}"),
        source_refresh: str = Form("{}"),
        file: UploadFile | None = File(None),
        layer: UploadFile | None = File(None),
    ) -> dict:
        """Render and persist a named built-in template design.

        For a drawing, `file` is the finished picture and `layer` the pen strokes without the movable shapes."""
        clean_name = " ".join(name.split()).strip()
        if not clean_name or len(clean_name) > 80:
            raise HTTPException(422, "Enter a name of up to 80 characters")
        source = None
        if file:
            data = file.file.read(MAX_UPLOAD + 1)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, "Image exceeds 20 MB")
            try:
                source = photo_pair(data)[1]
            except Exception as err:  # noqa: BLE001 - bad upload
                raise HTTPException(400, f"Could not read image: {err}") from err
        template_values = _parse_values(values)
        dynamic_sources = _parse_source_refresh(source_refresh, template_id)
        if dynamic_sources:
            if (
                dynamic_sources.get("weather_entity")
                or dynamic_sources.get("calendar_entity")
                or dynamic_sources.get("rooms")
            ) and not settings.supervisor_token:
                raise HTTPException(
                    422, "Home Assistant entities for refresh are available only in HA app mode"
                )
            if dynamic_sources.get("ics") and not load_ics_url(settings.data_dir):
                raise HTTPException(422, "Connect an ICS feed before enabling automatic refresh")
        try:
            image = draw_template(settings.data_dir / "designs", template_id, template_values, source)
            spec = next((item for item in TEMPLATE_SPECS if item["id"] == template_id), None)
            design_type = spec.get("type", "photo") if spec else "photo"
            result = (render_rgb if design_type == "photo" else render_flat)(image.tobytes())
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        stored = _store_design(
            settings,
            clean_name,
            result,
            source_filename=file.filename if file else None,
            template_id=template_id,
            template_values=template_values,
            source_refresh=dynamic_sources,
            source_image=image,
            original_image=source if design_type == "photo" else None,
            design_type=design_type,
        )
        if template_id == "drawing" and file:
            # The finished picture at full size, so big and portrait screens get it sharp.
            source.convert("RGB").save(
                _design_path(settings, stored["id"]) / "full.png", format="PNG", optimize=True
            )
            layer_data = layer.file.read(MAX_UPLOAD + 1) if layer else b""
            _save_drawing_canvas(
                _design_path(settings, stored["id"]),
                layer_data if layer_data and len(layer_data) <= MAX_UPLOAD else data,
            )
        return stored

    @router.post("/api/designs", status_code=201)
    def save_design(name: str | None = Form(None), file: UploadFile | None = File(None)) -> dict:
        """Render and save both the panel preview and the exact BWRY frame bytes."""
        if file is None:
            raise HTTPException(
                400, "The photo did not arrive. Try again, or save the photo to your device first."
            )
        clean_name = " ".join((name or file.filename or "Photo").split()).strip()
        if not clean_name or len(clean_name) > 80:
            raise HTTPException(422, "Enter a name of up to 80 characters")
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Image exceeds 20 MB")
        try:
            original, large = photo_pair(data)
            result = render_rgb(original.tobytes())
        except Exception as err:  # noqa: BLE001 - onbekende of kapotte image
            raise HTTPException(400, f"Could not read image: {err}") from err

        return _store_design(
            settings,
            clean_name,
            result,
            source_filename=file.filename or "upload",
            template_id="photo",
            template_values={},
            source_image=original,
            original_image=large,
            design_type="photo",
        )

    @router.post("/api/designs/import-folder", status_code=201)
    def import_folder(files: list[UploadFile] = File(...)) -> dict:
        """Import up to 50 browser-selected local photos as saved designs."""
        if not files or len(files) > 50:
            raise HTTPException(422, "Select between 1 and 50 images")
        total = 0
        imported: list[dict] = []
        rejected: list[dict] = []
        for file in files:
            data = file.file.read(MAX_UPLOAD + 1)
            total += len(data)
            if len(data) > MAX_UPLOAD or total > 100 * 1024 * 1024:
                raise HTTPException(413, "Folder import is limited to 100 MB total and 20 MB per image")
            if not data:
                rejected.append({"name": Path(file.filename or "image").name, "reason": "empty file"})
                continue
            try:
                original, large = photo_pair(data)
                result = render_rgb(original.tobytes())
            except Exception as err:  # noqa: BLE001 - skip unsupported or damaged files
                rejected.append({"name": Path(file.filename or "image").name, "reason": str(err)[:160]})
                continue
            name = Path(file.filename or "Image").stem[:70] or "Image"
            imported.append(
                _store_design(
                    settings,
                    name,
                    result,
                    source_filename=file.filename or "upload",
                    template_id="photo",
                    template_values={},
                    source_image=original,
                    original_image=large,
                    design_type="photo",
                )
            )
        return {"imported": imported, "rejected": rejected}

    @router.get("/api/designs/{design_id}")
    def get_design(design_id: str) -> dict:
        return _read_design(_design_path(settings, design_id))

    @router.get("/api/designs/{design_id}/frame")
    def download_frame(design_id: str) -> Response:
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        return FileResponse(
            path / "frame.bin", media_type="application/octet-stream", filename=f"{metadata['name']}.bin"
        )

    @router.get("/api/designs/{design_id}/preview")
    def get_preview(
        design_id: str,
        shape: str = "landscape",
        panel: str = "picpak_42",
        gap: float = Query(0, ge=0, le=MOST_GAP),
    ) -> Response:
        """The item as a screen of this kind and shape shows it (by default the library's own picture). A shape
        such as `landscape-2` is what that many screens show together, `gap` millimetres apart."""
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        if shape not in (*SHAPES, *WIDE) or panel not in PANELS:
            raise HTTPException(422, "Choose a kind of screen and landscape or portrait")
        if shape in WIDE:
            one, count = WIDE[shape]
            parts = [
                Image.open(io.BytesIO(part.preview))
                for part in design_slices(path, metadata, PANELS[panel], count, one, gap_mm=gap)
            ]
            step, buffer = parts[0].width + gap_pixels(PANELS[panel], gap), io.BytesIO()
            # What falls between two screens is left open.
            together = Image.new(
                "RGBA" if gap else "RGB", (step * (count - 1) + parts[0].width, parts[0].height)
            )
            for index, part in enumerate(parts):
                together.paste(part, (index * step, 0))
            together.save(buffer, format="PNG")
            return Response(buffer.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})
        if shape == "landscape" and panel == "picpak_42":
            return FileResponse(path / "preview.png", media_type="image/png")
        rendered = design_render(path, metadata, PANELS[panel], shape)
        return Response(rendered.preview, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/designs/{design_id}/source")
    def get_source(design_id: str) -> Response:
        """The item's full-colour source image (a drawing's own pixels), used to keep editing a drawing."""
        path = _design_path(settings, design_id)
        source = path / "drawing.png" if (path / "drawing.png").is_file() else path / "source.png"
        if not source.is_file():
            raise HTTPException(404, "This item has no source image")
        return FileResponse(source, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/designs/{design_id}/original")
    def get_original(design_id: str, shape: str | None = None, panel: str = "picpak_42") -> Response:
        """The original picture. With `shape`: the item before dithering, as a screen of that shape (and
        kind) lays it out: a photo cut the way it is framed, anything the app draws laid out again."""
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        photo = metadata.get("type") == "photo"
        original = path / ("original.png" if photo else "source.png")
        if not original.is_file():
            raise HTTPException(404, "This item has no original image")
        if shape is None:
            return FileResponse(original, media_type="image/png", headers={"Cache-Control": "no-store"})
        if shape not in SHAPES or panel not in PANELS:
            raise HTTPException(422, "Choose a kind of screen and landscape or portrait")
        buffer = io.BytesIO()
        if photo and metadata.get("template") in (None, "photo") and not metadata.get("mat"):
            image = framed(Image.open(original).convert("RGB"), shape, metadata)
            image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            image.save(buffer, format="JPEG", quality=88)
            return Response(buffer.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        if photo and metadata.get("template") in (None, "photo"):
            # In its passe-partout, sharp: at 1200 px on the long side, in the colours that screen can show.
            size = (900, 1200) if shape == "portrait" else (1200, 900)
            image = photo_picture(Image.open(original), shape, metadata, size, PANELS[panel]["colours"])
            image.save(buffer, format="JPEG", quality=90)
            return Response(buffer.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        image, _ = design_image(path, metadata, PANELS[panel], shape == "portrait")
        image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        image.save(buffer, format="PNG")
        return Response(buffer.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/designs/{design_id}/preview-slice")
    def preview_slice(
        design_id: str,
        index: int,
        count: int,
        shape: str = "landscape",
        panel: str = "picpak_42",
        gap: float = Query(0, ge=0, le=MOST_GAP),
    ) -> Response:
        """What one of the screens shows of an item split over them, exactly as it would be sent."""
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        if count not in SPLITS or index < 0 or index >= count:
            raise HTTPException(422, "Choose a valid slice of 2 to 4 screens")
        if shape not in SHAPES or panel not in PANELS:
            raise HTTPException(422, "Choose a kind of screen and landscape or portrait")
        part = design_slices(path, metadata, PANELS[panel], count, shape, only=index, gap_mm=gap)[0]
        return Response(part.preview, media_type="image/png")

    @router.put("/api/designs/{design_id}")
    def update_design(design_id: str, payload: dict = Body(...)) -> dict:
        path = _design_path(settings, design_id)
        with file_lock(path / "design.json"):  # its source may bring news at the same moment
            return change_design(path, design_id, payload)

    def change_design(path: Path, design_id: str, payload: dict) -> dict:
        metadata = _read_design(path)
        name = payload.get("name", metadata.get("name"))
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise HTTPException(422, "Enter a name of up to 80 characters")
        config = payload.get("config", metadata.get("config", metadata.get("template_values", {})))
        if not isinstance(config, dict):
            raise HTTPException(422, "Item configuration must be an object")
        template_id = metadata.get("template")
        if template_id == "notification":  # what a rule filled in, which the editor does not know of
            filled = {
                key: value for key, value in (metadata.get("config") or {}).items() if key[:6] == "about_"
            }
            config = {**filled, **config}
        raw_refresh = payload.get("source_refresh", metadata.get("source_refresh") or {"enabled": False})
        try:
            source_refresh = (
                _parse_source_refresh(json.dumps(raw_refresh), template_id) if template_id else None
            )
        except (TypeError, ValueError) as err:
            raise HTTPException(422, "Refresh settings must be valid JSON") from err
        if (
            source_refresh
            and (
                source_refresh.get("weather_entity")
                or source_refresh.get("calendar_entity")
                or source_refresh.get("sensor_entity")
                or source_refresh.get("todo_entity")
                or source_refresh.get("rooms")
            )
            and not settings.supervisor_token
        ):
            raise HTTPException(422, "Home Assistant entities for refresh are available only in HA app mode")
        if source_refresh and source_refresh.get("ics") and not load_ics_url(settings.data_dir):
            raise HTTPException(422, "Connect an ICS feed before enabling automatic refresh")
        if source_refresh != metadata.get("source_refresh"):
            clear_failure(metadata)  # another source, or none: the old one's trouble no longer counts
        elif metadata.get("source_refresh_error"):
            metadata.pop("source_refresh_attempt_at", None)  # saved by hand: try again right away
        source_path = path / "source.png"
        source = Image.open(source_path).convert("RGB") if source_path.is_file() else None
        item_type = metadata.get("type", "photo")
        image_data = payload.get("image")
        if image_data is not None:
            if template_id != "drawing" or not isinstance(image_data, str) or "," not in image_data:
                raise HTTPException(422, "Only drawings accept a new image")
            try:
                raw = base64.b64decode(image_data.split(",", 1)[1], validate=True)
                if len(raw) > MAX_UPLOAD:
                    raise HTTPException(413, "Image exceeds 20 MB")
                source = photo_pair(raw)[1]
                source.save(path / "full.png", format="PNG", optimize=True)
                layer_data = payload.get("layer")
                layer_raw = (
                    base64.b64decode(layer_data.split(",", 1)[1], validate=True)
                    if isinstance(layer_data, str) and "," in layer_data
                    else raw
                )
                if len(layer_raw) > MAX_UPLOAD:
                    raise HTTPException(413, "Image exceeds 20 MB")
                _save_drawing_canvas(path, layer_raw)
            except HTTPException:
                raise
            except Exception as err:  # noqa: BLE001 - bad image data
                raise HTTPException(400, f"Could not read the drawing: {err}") from err
        if "colour_style" in payload:
            if payload["colour_style"] not in COLOUR_STYLES:
                raise HTTPException(422, UNKNOWN_STYLE)
            metadata["colour_style"] = payload["colour_style"]
        if item_type == "photo":
            original_path = path / "original.png"
            if not original_path.is_file():
                raise HTTPException(409, "This photo predates original-image storage and cannot be re-edited")
            adjustment = payload.get("adjust", metadata.get("adjust", {}))
            if not isinstance(adjustment, dict):
                raise HTTPException(422, "Photo adjustments must be an object")
            try:
                brightness = float(adjustment.get("brightness", 0))
                contrast = float(adjustment.get("contrast", 0))
            except (TypeError, ValueError) as err:
                raise HTTPException(422, "Brightness and contrast must be numbers") from err
            if not -80 <= brightness <= 80 or not -60 <= contrast <= 90:
                raise HTTPException(422, "Brightness or contrast is outside the supported range")
            try:
                crop = {**(metadata.get("crop") or {}), **clean_crop(payload.get("crop"))}
            except ValueError as err:
                raise HTTPException(422, str(err)) from err
            for shape, value in (payload.get("crop") or {}).items():
                if value is None:
                    crop.pop(shape, None)  # back to centred
            metadata["crop"] = crop
            metadata["adjust"] = {"brightness": brightness, "contrast": contrast}
            if "mat" in payload:
                if template_id not in (None, "photo"):
                    raise HTTPException(422, "A passe-partout is for plain photos")
                try:
                    mat = clean_mat(payload["mat"], metadata.get("mat"))
                except ValueError as err:
                    raise HTTPException(422, str(err)) from err
                if mat:
                    metadata["mat"] = mat
                else:
                    metadata.pop("mat", None)
            if template_id in (None, "photo"):
                adjusted = photo_picture(
                    Image.open(original_path),
                    "landscape",
                    metadata,
                    (400, 300),
                    PANELS["picpak_42"]["colours"],
                    item_colour_style(metadata),
                )
            else:
                original = fit_image(framed(Image.open(original_path).convert("RGB"), "landscape", metadata))
                adjusted = ImageEnhance.Brightness(original).enhance(max(0.1, 1 + brightness / 100))
                adjusted = ImageEnhance.Contrast(adjusted).enhance(max(0.1, 1 + contrast / 100))
            source = adjusted
            if template_id and template_id != "photo":
                # A photo template (photo with clock): draw it again on the framed photo.
                try:
                    adjusted = create_template(template_id, config, adjusted)
                except ValueError as err:
                    raise HTTPException(422, str(err)) from err
                metadata["template_values"] = config
                metadata["config"] = config
            result = render_rgb(adjusted.tobytes(), item_colour_style(metadata))
            metadata["adjust"] = {"brightness": brightness, "contrast": contrast}
            metadata["source_filename"] = metadata.get("source_filename")
            adjusted.save(source_path, format="PNG", optimize=True)
        else:
            try:
                rendered = draw_template(
                    path.parent, template_id, config, source, stale_since=metadata.get("stale_since")
                )
                result = (
                    render_rgb(rendered.tobytes(), item_colour_style(metadata))
                    if item_type == "photo"
                    else render_flat(rendered.tobytes(), item_colour_style(metadata))
                )
            except ValueError as err:
                raise HTTPException(422, str(err)) from err
            rendered.save(source_path, format="PNG", optimize=True)
            metadata["template_values"] = config
            metadata["config"] = config
        metadata["name"] = name.strip()
        metadata["source_refresh"] = source_refresh
        metadata["updated_at"] = datetime.now(timezone.utc).isoformat()
        (path / "frame.bin").write_bytes(result.frame)
        (path / "preview.png").write_bytes(result.preview_png())
        write_json(path / "design.json", metadata)
        insights.edited(settings, "items", design_id)
        show_again(settings, metadata)
        return metadata

    @router.post("/api/designs/{design_id}/duplicate", status_code=201)
    def duplicate_design(design_id: str):
        source = _design_path(settings, design_id)
        metadata = _read_design(source)
        new_id = uuid.uuid4().hex
        metadata.update(
            id=new_id,
            name=(metadata["name"][:73] + " (copy)"),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        with tempfile.TemporaryDirectory(dir=settings.data_dir) as temp:
            clone = Path(temp) / new_id
            shutil.copytree(source, clone)
            (clone / "design.json").write_text(json.dumps(metadata), encoding="utf-8")
            clone.rename(source.parent / new_id)
        return metadata

    @router.delete("/api/designs/{design_id}", status_code=204)
    def delete_design(design_id: str) -> Response:
        """Move an item to the bin, with what cannot do without it; the app names all of it before asking."""
        item_bin.delete_item(settings, design_id)
        return Response(status_code=204)

    @router.get("/api/library/export")
    def export_library() -> FileResponse:
        """All items, playlists and rules in one file."""
        folder = library_file.export_folder(settings)
        away = BackgroundTask(shutil.rmtree, folder, ignore_errors=True)
        try:
            library_file.write(settings, folder / "library.zip")
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        name = f"eink-studio-library-{datetime.now():%Y-%m-%d}.zip"
        return FileResponse(
            folder / "library.zip", media_type="application/zip", filename=name, background=away
        )

    bringing_in = library_file.Import(settings)

    @router.put("/api/library/import")
    async def receive_library(request: Request, offset: int = 0) -> dict:
        """One part of a library file; the parts come in order."""
        data = b""
        async for chunk in request.stream():
            data += chunk
            if len(data) > library_file.PART:
                raise HTTPException(413, "This part is too large")
        return {"received": bringing_in.take(offset, data)}

    @router.post("/api/library/import", status_code=202)
    def import_library() -> dict:
        """Add what is in the file that was sent. It goes on in the background."""
        return bringing_in.start(change_design)

    @router.get("/api/library/import")
    def library_import_state() -> dict:
        return bringing_in.now

    return router
