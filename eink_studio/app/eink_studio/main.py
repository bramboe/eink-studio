from __future__ import annotations

from contextlib import asynccontextmanager, suppress
import asyncio

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from . import __version__, add_by_button, frame_network, groups, wifi_frames
from .config import Settings, load_settings
from .frame_server import create_frame_app
from .frame_updates import Updates
from .ha_installer import bundled_version, ensure_integration
from .move import import_moved_data
from .panels import give_items_their_style, public_panels
from .render import words
from .render import FRAME_BYTES, HEIGHT, WIDTH
from .start_screen import app_address
from .devices import (
    list_devices as get_devices,
)

from eink_studio.designs_store import UI_DIR
from eink_studio.scheduler import _run_scheduler


from .routes import groups as group_routes
from .routes import (
    ai,
    albums,
    bluetooth_visits,
    designs,
    devices,
    firmware,
    playlists_rules,
    ha,
    insights,
    sources,
    library,
)


def _integration_status(integration, seen: str | None) -> str:
    if not integration:
        return "pending"
    if integration.status in {"installed", "updated"} and seen and seen == bundled_version():
        return "active"
    return integration.status


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    import_moved_data(settings)
    give_items_their_style(settings)
    words.use_language(words.saved_language(settings))

    @asynccontextmanager
    async def lifespan(app):
        app.state.integration = await asyncio.to_thread(ensure_integration, settings)
        task = asyncio.create_task(_run_scheduler(settings))
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="E-Ink Studio", version=__version__, docs_url="/api/docs", redoc_url=None, lifespan=lifespan
    )
    app.state.settings = settings
    app.state.integration = None
    app.state.integration_seen = None

    @app.middleware("http")
    async def note_integration(request, call_next):
        # The E-Ink Studio integration names its version on every call. Once the bundled version calls in,
        # Home Assistant has been restarted and runs it, so the "restart needed" notice can go.
        seen = request.headers.get("x-eink-studio-integration")
        if seen:
            app.state.integration_seen = seen[:40]
            frame_network.note_address(settings, request.headers.get("x-eink-studio-frames", ""))
        return await call_next(request)

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/info")
    async def info() -> dict:
        integration = app.state.integration
        return {
            "version": __version__,
            "mode": "ha_app" if settings.is_ha_app else "standalone",
            "panel": {"width": WIDTH, "height": HEIGHT, "frame_bytes": FRAME_BYTES},
            "panels": public_panels(),
            "app_address": app_address(settings),
            "integration": {
                "bundled_version": bundled_version(),
                "installed_version": str(integration.installed_version)
                if integration and integration.installed_version
                else None,
                "status": _integration_status(integration, app.state.integration_seen),
                "detail": integration.detail if integration else None,
            },
            "devices": get_devices(settings),
        }

    waiting = wifi_frames.Waiting()
    updates = Updates()
    pairing = groups.Pairing()
    questions = add_by_button.Questions(settings, waiting)
    screens = devices.build_router(settings, waiting, updates, pairing, questions)
    app.include_router(screens)
    app.include_router(group_routes.build_router(settings, pairing, screens.assign_screens))
    for module in (designs, albums, firmware, playlists_rules, ha, sources, library, insights, ai):
        app.include_router(module.build_router(settings))
    # Served on its own port, see __main__: the app itself must not be open to the network.
    app.state.frame_app = create_frame_app(
        settings, waiting, screens.press_on_frame, updates, pairing, questions
    )
    app.include_router(bluetooth_visits.build_router(app.state.frame_app.state.visits))

    @app.get("/")
    async def index() -> Response:
        # Versioned asset URLs, so an update is never hidden behind a cached app.js or app.css.
        html = (UI_DIR / "index.html").read_text(encoding="utf-8")
        for asset in ("ui/app.css", "ui/app.js"):
            html = html.replace(f'"{asset}"', f'"{asset}?v={__version__}"')
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.middleware("http")
    async def _revalidate_ui(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/ui/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
    return app
