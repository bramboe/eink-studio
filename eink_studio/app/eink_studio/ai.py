"""Turn one sentence into a filled-in item: which kind, what it says, which screens, and when.

Two ways to reach a language model:
- In Home Assistant: its AI Task (Settings > AI). The app needs no key of its own.
- Otherwise, or when HA has none: the user's own ChatGPT, Gemini or Claude key, kept in ai.json beside the
  other data (readable by the app only) and never sent back to the browser.

The model only proposes. Everything it returns is checked against the real item types, fields and screens
before the UI opens the editor, where the user sees and saves it.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROVIDERS = {
    "openai": {"name": "ChatGPT (OpenAI)", "model": "gpt-4.1-mini"},
    "gemini": {"name": "Gemini (Google)", "model": "gemini-2.5-flash"},
    "anthropic": {"name": "Claude (Anthropic)", "model": "claude-opus-5-5"},
}
# The kinds a sentence can become, and the fields the model may fill. Style, colours and entity pickers stay
# with the editor.
KINDS = {
    "text": {
        "what": "A short note or message in large type",
        "fields": {"text": "The words, 1 to 4 short lines"},
    },
    "notification": {
        "what": "A notice with a big title, like 'Front door open' or 'Bin day'",
        "fields": {"title": "Short title", "subtitle": "One line of detail"},
    },
    "reminders": {
        "what": "A list with checkboxes, like shopping or chores",
        "fields": {"list": "List name", "items": "One item per line"},
    },
    "weekly_menu": {
        "what": "What we eat each day of the week",
        "fields": {"title": "Title", "days": "Seven lines, Monday to Sunday"},
    },
    "agenda": {
        "what": "Upcoming calendar events (filled from a calendar)",
        "fields": {"calendar": "Title above the events", "show": "today, tomorrow or week"},
    },
    "sensor": {
        "what": "One live value from Home Assistant, like a temperature (filled from a sensor)",
        "fields": {"friendly_name": "Name shown above the value"},
    },
}
WHEN = ("now", "for_now", "daily")
SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "name": {"type": "string"},
        "screens": {"type": "array", "items": {"type": "string"}},
        "when": {"type": "string", "enum": list(WHEN)},
        "at": {"type": "string"},
        "values": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"key": {"type": "string"}, "value": {"type": "string"}},
                "required": ["key", "value"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["kind", "name", "screens", "when", "at", "values"],
    "additionalProperties": False,
}


class AiError(Exception):
    """A user-facing problem with the language model; never contains the key."""


# ---------- the user's own key ----------
def load_config(data_dir: Path) -> dict | None:
    try:
        value = json.loads((data_dir / "ai.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict) or value.get("provider") not in PROVIDERS or not value.get("api_key"):
        return None
    return {
        "provider": value["provider"],
        "api_key": str(value["api_key"]),
        "model": str(value.get("model") or PROVIDERS[value["provider"]]["model"]),
    }


def save_config(data_dir: Path, provider: str, api_key: str | None, model: str | None) -> dict:
    if provider not in PROVIDERS:
        raise AiError("Choose ChatGPT, Gemini or Claude")
    current = load_config(data_dir) or {}
    key = (api_key or "").strip() or (current.get("api_key") if current.get("provider") == provider else "")
    if not key or len(key) > 400 or any(ch.isspace() for ch in key):
        raise AiError("Enter the API key")
    model = (model or "").strip() or PROVIDERS[provider]["model"]
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", model):
        raise AiError("That model name does not look right")
    target = data_dir / "ai.json"
    temporary = target.with_suffix(".json.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump({"provider": provider, "api_key": key, "model": model}, stream)
    os.chmod(temporary, 0o600)
    temporary.replace(target)
    return {"provider": provider, "model": model}


def forget_config(data_dir: Path) -> None:
    (data_dir / "ai.json").unlink(missing_ok=True)


# ---------- the request ----------
def instructions(prompt: str, screens: list[str], kind_hint: str | None, ha: bool, now: datetime) -> str:
    kinds = {k: v for k, v in KINDS.items() if ha or k not in ("sensor",)}
    lines = [
        "You fill in an item for small e-ink screens at home (400 x 300 pixels, black, white, red and yellow).",
        "Read the request and answer with JSON only, matching this shape:",
        '{"kind": one of the kinds below, "name": a short item name, "screens": names from the list (empty if none'
        ' is meant), "when": "now" (show from now on), "for_now" (show for a while, then go back) or "daily" (every'
        ' day at a time), "at": "HH:MM" for daily, otherwise "", "values": [{"key": field, "value": text}]}',
        "Write the item's text in the language of the request. Keep it short: it must fit a small screen.",
        "Kinds and their fields:",
    ]
    for kind, spec in kinds.items():
        fields = "; ".join(f"{key}: {text}" for key, text in spec["fields"].items())
        lines.append(f"- {kind}: {spec['what']}. Fields: {fields}")
    lines.append("Screens: " + (", ".join(screens) if screens else "none yet"))
    if kind_hint in kinds:
        lines.append(
            f"The user picked the kind '{kind_hint}'; use it unless the request clearly asks for another."
        )
    lines.append(f"Now: {now.strftime('%A %d %B %Y, %H:%M')}.")
    lines.append(f"Request: {prompt}")
    return "\n".join(lines)


def _post(url: str, headers: dict, payload: dict, timeout: int = 60) -> dict:
    request = Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(2_000_000))
    except HTTPError as err:
        if err.code in (401, 403):
            raise AiError("The AI service did not accept the key") from err
        if err.code == 429:
            raise AiError("The AI service is busy or the key has no credit left. Try again later") from err
        if err.code == 404:
            raise AiError("The AI service does not know that model") from err
        raise AiError(f"The AI service answered with an error ({err.code})") from err
    except (URLError, TimeoutError, ValueError) as err:
        raise AiError("Could not reach the AI service") from err


def ask_provider(config: dict, text: str) -> str:
    provider, key, model = config["provider"], config["api_key"], config["model"]
    if provider == "openai":
        body = _post(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {key}"},
            {
                "model": model,
                "messages": [{"role": "user", "content": text}],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "item", "schema": SCHEMA, "strict": True},
                },
            },
        )
        try:
            return body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as err:
            raise AiError("The AI service gave no answer") from err
    if provider == "gemini":
        body = _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            {"x-goog-api-key": key},
            {
                "contents": [{"parts": [{"text": text}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
        )
        try:
            return "".join(p.get("text", "") for p in body["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError, TypeError) as err:
            raise AiError("The AI service gave no answer") from err
    body = _post(
        "https://api.anthropic.com/v1/messages",
        {"x-api-key": key, "anthropic-version": "2026-10-21"},
        {
            "model": model,
            "max_tokens": 4000,
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            "messages": [{"role": "user", "content": text}],
        },
    )
    if body.get("stop_reason") == "refusal":
        raise AiError("The AI declined this request")
    return "".join(block.get("text", "") for block in body.get("content", []) if block.get("type") == "text")


def parse_answer(raw, screens: dict[str, str], ha: bool) -> dict:
    """Check the model's proposal and keep only what the app can use."""
    if isinstance(raw, str):
        match = re.search(r"\{.*\}", raw, re.S)
        try:
            raw = json.loads(match.group(0) if match else raw)
        except ValueError as err:
            raise AiError("The AI answer could not be read. Try saying it differently") from err
    if not isinstance(raw, dict):
        raise AiError("The AI answer could not be read. Try saying it differently")
    kind = raw.get("kind")
    if kind not in KINDS or (kind == "sensor" and not ha):
        raise AiError("The AI could not tell what kind of item you meant. Pick a kind and try again")
    allowed = KINDS[kind]["fields"]
    pairs = raw.get("values") or []
    if isinstance(pairs, dict):
        pairs = [{"key": k, "value": v} for k, v in pairs.items()]
    values = {}
    for pair in pairs if isinstance(pairs, list) else []:
        if isinstance(pair, dict) and pair.get("key") in allowed and isinstance(pair.get("value"), str):
            values[pair["key"]] = pair["value"].strip()[:600]
    if kind == "agenda" and values.get("show") not in (None, "today", "tomorrow", "week"):
        values.pop("show")
    by_name = {name.casefold(): device_id for device_id, name in screens.items()}
    ids = []
    for name in raw.get("screens") or []:
        device_id = by_name.get(str(name).strip().casefold())
        if device_id and device_id not in ids:
            ids.append(device_id)
    when = raw.get("when") if raw.get("when") in WHEN else "now"
    at = str(raw.get("at") or "")
    if when == "daily" and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        when, at = "now", ""
    name = str(raw.get("name") or "").strip()[:60] or kind.replace("_", " ").capitalize()
    return {
        "kind": kind,
        "name": name,
        "values": values,
        "screen_ids": ids,
        "when": when,
        "at": at if when == "daily" else "",
    }
