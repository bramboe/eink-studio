"""Entry point: python -m eink_studio --host 0.0.0.0 --port 8099 --frame-port 8766."""

from __future__ import annotations

import argparse
import asyncio
import logging

import uvicorn
from fastapi.responses import PlainTextResponse

from .config import load_settings
from .gate import serve_frames
from .main import create_app


# Where Home Assistant itself calls from: Supervisor (the panel) and Core (the integration).
HOME_ASSISTANT = {"172.30.32.1", "172.30.32.2"}


def only_home_assistant(app):
    """The app has no login: Home Assistant guards it. So nothing else in this container or on its network
    may call it, the process behind the frame port included."""

    async def guarded(scope, receive, send):
        if scope["type"] == "lifespan" or (scope.get("client") or ("",))[0] in HOME_ASSISTANT:
            await app(scope, receive, send)
        elif scope["type"] == "http":
            await PlainTextResponse("Open E-Ink Studio in Home Assistant", 403)(scope, receive, send)

    return guarded


async def _serve(server: uvicorn.Server, frames) -> None:
    """Run the app, with the frame port beside it for as long as the app runs."""
    beside = asyncio.create_task(frames) if frames else None
    try:
        await server.serve()
    finally:
        if beside:
            beside.cancel()
            await asyncio.gather(beside, return_exceptions=True)


def main() -> None:
    parser = argparse.ArgumentParser(prog="eink_studio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--frame-port", type=int, default=0, help="where frames on Wi-Fi call in; 0 is off")
    args = parser.parse_args()

    settings = load_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = create_app(settings)
    frames = serve_frames(app.state.frame_app, args.host, args.frame_port) if args.frame_port else None
    config = uvicorn.Config(
        only_home_assistant(app) if settings.is_ha_app else app,
        host=args.host,
        port=args.port,
        log_level=settings.log_level,
        proxy_headers=False,  # they would let a caller claim another address
    )
    asyncio.run(_serve(uvicorn.Server(config), frames))


if __name__ == "__main__":
    main()
