"""Entry point: python -m eink_studio --host 0.0.0.0 --port 8099 --frame-port 8766."""

from __future__ import annotations

import argparse
import asyncio
import logging

import uvicorn

from .config import load_settings
from .main import create_app


async def _serve(servers: list[uvicorn.Server]) -> None:
    """Run the servers until one stops, then stop the others too."""

    async def run(server):
        try:
            await server.serve()
        finally:
            for other in servers:
                other.should_exit = True

    await asyncio.gather(*(run(server) for server in servers))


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
    common = {"host": args.host, "log_level": settings.log_level}
    servers = [uvicorn.Server(uvicorn.Config(app, port=args.port, **common))]
    if args.frame_port:
        config = uvicorn.Config(app.state.frame_app, port=args.frame_port, limit_concurrency=40, **common)
        servers.append(uvicorn.Server(config))
    asyncio.run(_serve(servers))


if __name__ == "__main__":
    main()
