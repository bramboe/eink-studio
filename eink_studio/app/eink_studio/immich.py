"""Small, read-only Immich API client for importing photo designs."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_RESPONSE = 20 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIRECT = build_opener(_NoRedirect())


class ImmichError(Exception):
    """Sanitized Immich connection or API error."""


def validate_connection(base_url: str, api_key: str) -> tuple[str, str]:
    """Normalize and validate user supplied Immich connection settings."""
    if not isinstance(base_url, str) or len(base_url) > 500:
        raise ImmichError("Enter a valid Immich URL")
    try:
        parsed = urlsplit(base_url.strip())
        _ = parsed.port
    except ValueError as err:
        raise ImmichError("Enter a valid Immich URL") from err
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ImmichError("Use an http(s) URL without a username or password")
    if parsed.query or parsed.fragment:
        raise ImmichError("The Immich URL cannot contain a query or fragment")
    if not isinstance(api_key, str) or not api_key.strip() or len(api_key) > 512:
        raise ImmichError("Enter a valid Immich API key")
    normalized = urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))
    return normalized, api_key.strip()


def request(base_url: str, api_key: str, endpoint: str, *, payload: dict | None = None) -> Any:
    """Make one API request without following redirects or returning secrets in errors."""
    url = f"{base_url.rstrip('/')}/api/{endpoint.lstrip('/')}"
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Accept": "application/json", "x-api-key": api_key}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with _NO_REDIRECT.open(req, timeout=15) as response:
            body = response.read(MAX_RESPONSE + 1)
            if len(body) > MAX_RESPONSE:
                raise ImmichError("Immich returned an unexpectedly large response")
            content_type = response.headers.get_content_type()
            return (body, content_type) if content_type != "application/json" else json.loads(body)
    except HTTPError as err:
        raise ImmichError(f"Immich API returned HTTP {err.code}") from err
    except URLError as err:
        raise ImmichError("Immich server is unreachable") from err
    except (TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as err:
        raise ImmichError("Immich server returned an invalid response") from err


def load_config(data_dir: Path) -> dict | None:
    try:
        value = json.loads((data_dir / "immich.json").read_text(encoding="utf-8"))
        url, key = validate_connection(value.get("url"), value.get("api_key"))
        return {"url": url, "api_key": key}
    except (OSError, ValueError, AttributeError, ImmichError):
        return None


def save_config(data_dir: Path, base_url: str, api_key: str) -> None:
    url, key = validate_connection(base_url, api_key)
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "immich.json"
    temporary = target.with_suffix(".json.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump({"url": url, "api_key": key}, stream)
    os.chmod(temporary, 0o600)
    temporary.replace(target)


def parse_assets(response: Any) -> list[dict]:
    """Normalize Immich's metadata search response and keep only UI fields."""
    assets = response.get("assets", {}) if isinstance(response, dict) else {}
    items = assets.get("items", []) if isinstance(assets, dict) else []
    if not isinstance(items, list):
        return []
    normalized = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        normalized.append(
            {
                "id": item["id"],
                "name": item.get("originalFileName") or item.get("fileName") or "Immich photo",
                "created_at": item.get("fileCreatedAt"),
                "type": item.get("type", "IMAGE"),
            }
        )
    return normalized
