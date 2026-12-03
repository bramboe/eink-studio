"""Entry point: python -m eink_studio --host 0.0.0.0 --port 8099."""

from __future__ import annotations

import argparse
import logging

import uvicorn

from .config import load_settings
from .main import create_app


def main() -> None:
    parser = argparse.ArgumentParser(prog="eink_studio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args()

    settings = load_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    uvicorn.run(create_app(settings), host=args.host, port=args.port, log_level=settings.log_level)


if __name__ == "__main__":
    main()
