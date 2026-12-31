from __future__ import annotations

import asyncio
import re
from functools import partial
from urllib.parse import urlencode

from fastapi import Body, HTTPException
from fastapi.responses import Response

from eink_studio import ha_client, rain, vault
from eink_studio.config import Settings
from eink_studio.battery import (
    BatteryProfileError,
    estimate as estimate_battery,
    validate_profile as validate_battery_profile,
)
from eink_studio.ics import (
    IcsError,
    fetch as fetch_ics,
    load_url as load_ics_url,
    parse_events as parse_ics_events,
    save_url as save_ics_url,
    validate_url as validate_ics_url,
)
from eink_studio.immich import (
    ImmichError,
    load_config as load_immich_config,
    parse_assets,
    request as immich_request,
    save_config as save_immich_config,
)
from eink_studio.refresh import retry_feed_items
from eink_studio.render import render_rgb
from eink_studio.vault_sources import Account
from eink_studio.schedule import (
    _write as _write_schedule,
)

from fastapi import APIRouter
from eink_studio.designs_store import _store_design, photo_pair
from eink_studio.storage import _read_json


IMMICH_ASSET_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def build_router(settings: Settings):
    router = APIRouter()

    @router.post("/api/sources/ics/connect")
    async def connect_ics(payload: dict = Body(...)) -> dict:
        """Verify a user-selected ICS URL and save it privately for later refreshes."""
        try:
            url = validate_ics_url(payload.get("url"))
        except IcsError as err:
            raise HTTPException(422, str(err)) from err
        try:
            content = await asyncio.to_thread(fetch_ics, url)
            events = await asyncio.to_thread(parse_ics_events, content, days=3)
        except IcsError as err:
            raise HTTPException(502, str(err)) from err
        await asyncio.to_thread(save_ics_url, settings.data_dir, url)
        retry_feed_items(settings)
        return {"connected": True, "upcoming_events": len(events)}

    @router.get("/api/sources/ics/status")
    async def ics_status() -> dict:
        return {"connected": load_ics_url(settings.data_dir) is not None}

    @router.get("/api/sources/ics/events")
    async def ics_events(days: int = 3) -> list[dict]:
        if not 1 <= days <= 14:
            raise HTTPException(422, "Choose a period of 1 to 14 days")
        url = load_ics_url(settings.data_dir)
        if not url:
            raise HTTPException(409, "Connect an ICS feed first")
        try:
            content = await asyncio.to_thread(fetch_ics, url)
            return await asyncio.to_thread(parse_ics_events, content, days=days)
        except IcsError as err:
            raise HTTPException(502, str(err)) from err

    @router.delete("/api/sources/ics", status_code=204)
    async def disconnect_ics() -> Response:
        (settings.data_dir / "ics-source.json").unlink(missing_ok=True)
        return Response(status_code=204)

    @router.post("/api/sources/rain/connect")
    async def connect_rain(payload: dict = Body(...)) -> dict:
        """The place to show the rain for, without Home Assistant. Buienradar is asked whether it covers it."""
        if settings.supervisor_token:
            raise HTTPException(409, "The location comes from Home Assistant: Settings, System, General")
        try:
            place = rain.parse_place(payload.get("location"))
            await asyncio.to_thread(rain.fetch, place)
        except rain.RainError as err:
            raise HTTPException(422, str(err)) from err
        await asyncio.to_thread(rain.save_place, settings.data_dir, place)
        retry_feed_items(settings, "rain")
        return {"connected": True, "location": f"{place[0]}, {place[1]}"}

    @router.get("/api/sources/rain/status")
    async def rain_status() -> dict:
        """Whether there is a place to ask the rain for. In Home Assistant that is its home location."""
        try:
            place = await ha_client.rain_place(settings)
        except (rain.RainError, HTTPException):
            return {"connected": False}
        return {"connected": True, "location": f"{place[0]}, {place[1]}"}

    @router.delete("/api/sources/rain", status_code=204)
    async def disconnect_rain() -> Response:
        rain.forget_place(settings.data_dir)
        return Response(status_code=204)

    def ask_vault(function, *args):
        try:
            return function(*args)
        except vault.VaultError as err:
            raise HTTPException(422, str(err)) from err

    @router.get("/api/sources/obsidian/status")
    def obsidian_status() -> dict:
        return vault.status(settings.data_dir)

    @router.get("/api/sources/obsidian/browse")
    def browse_obsidian(folder: str = "") -> dict:
        """Folders of Home Assistant to choose the vault from."""
        return ask_vault(vault.browse, folder)

    @router.get("/api/sources/obsidian/nas")
    def find_nas() -> list[dict]:
        """Computers in the network of Home Assistant that share folders."""
        return ask_vault(vault.find_nas, settings.supervisor_token)

    @router.post("/api/sources/obsidian/nas/browse")
    def browse_nas(payload: dict = Body(...)) -> dict:
        """Folders of a NAS to choose the vault from."""
        return ask_vault(vault.browse_nas, settings.data_dir, payload)

    @router.get("/api/sources/obsidian/account")
    def obsidian_account() -> dict:
        """Whether someone can sign in to Obsidian here, and already did."""
        account = Account(settings.data_dir)
        return {"available": account.available(), "signed_in": account.signed_in}

    @router.post("/api/sources/obsidian/account")
    def sign_in_to_obsidian(payload: dict = Body(...)) -> dict:
        """Sign in with Obsidian's own program. The password is passed on and not kept."""
        account = Account(settings.data_dir)
        done = ask_vault(account.sign_in, payload.get("email"), payload.get("password"), payload.get("code"))
        return {"signed_in": done, "needs": None if done else "code"}

    @router.delete("/api/sources/obsidian/account", status_code=204)
    def cancel_obsidian_sign_in() -> Response:
        Account(settings.data_dir).cancel()
        return Response(status_code=204)

    @router.get("/api/sources/obsidian/account/vaults")
    def obsidian_vaults() -> list[dict]:
        return ask_vault(Account(settings.data_dir).vaults)

    @router.post("/api/sources/obsidian/connect")
    def connect_obsidian(payload: dict = Body(...)) -> dict:
        """Copy the notes from this source, now and whenever they change. Nothing in it is ever changed."""
        retry = partial(retry_feed_items, settings, "obsidian")
        return ask_vault(vault.connect, settings.data_dir, payload, retry)

    @router.post("/api/sources/obsidian/sync")
    def sync_obsidian() -> dict:
        """Look for changes now."""
        vault.sync(settings.data_dir)
        return vault.status(settings.data_dir)

    @router.delete("/api/sources/obsidian", status_code=204)
    def disconnect_obsidian() -> Response:
        vault.disconnect(settings.data_dir)
        return Response(status_code=204)

    @router.get("/api/sources/obsidian/screens")
    def obsidian_screens() -> list[dict]:
        """The notes in the vault that describe a screen."""
        if not vault.status(settings.data_dir)["connected"]:
            raise HTTPException(409, "Connect your Obsidian vault first")
        try:
            return vault.open_vault(settings.data_dir).screens()
        except vault.VaultError as err:
            raise HTTPException(502, str(err)) from err

    @router.get("/api/sources/obsidian/examples")
    def obsidian_examples() -> list[dict]:
        """Screen notes to copy into Obsidian."""
        return vault.EXAMPLES

    @router.get("/api/power-profile")
    async def get_power_profile() -> dict:
        profile = _read_json(settings.data_dir / "power-profile.json", None)
        return {"profile": profile if isinstance(profile, dict) else None}

    @router.put("/api/power-profile")
    async def save_power_profile(payload: dict = Body(...)) -> dict:
        try:
            profile = validate_battery_profile(payload)
        except BatteryProfileError as err:
            raise HTTPException(422, str(err)) from err
        _write_schedule(settings.data_dir / "power-profile.json", profile)
        return {"profile": profile}

    @router.get("/api/power-estimate")
    async def power_estimate(interval_minutes: int = 60) -> dict:
        profile = _read_json(settings.data_dir / "power-profile.json", None)
        if not isinstance(profile, dict):
            raise HTTPException(409, "Enter measured battery values first")
        try:
            result = estimate_battery(profile, interval_minutes)
        except BatteryProfileError as err:
            raise HTTPException(422, str(err)) from err
        return {"estimate": result, "basis": "User-provided measurements; not measured by E-Ink Studio"}

    @router.post("/api/sources/immich/connect")
    async def connect_immich(payload: dict = Body(...)) -> dict:
        """Validate an Immich API key and store it in the private app data folder."""
        base_url, api_key = payload.get("url"), payload.get("api_key")
        try:
            from eink_studio.immich import validate_connection

            url, key = validate_connection(base_url, api_key)
            result = await asyncio.to_thread(
                immich_request, url, key, "search/metadata", payload={"page": 1, "size": 1}
            )
            if not isinstance(result, dict):
                raise ImmichError("Immich returned no metadata results")
            await asyncio.to_thread(save_immich_config, settings.data_dir, url, key)
        except (ImmichError, ValueError) as err:
            raise HTTPException(422, str(err)) from err
        return {"connected": True, "url": url, "sample_count": len(parse_assets(result))}

    @router.delete("/api/sources/immich", status_code=204)
    def disconnect_immich():
        (settings.data_dir / "immich.json").unlink(missing_ok=True)
        return Response(status_code=204)

    @router.get("/api/sources/immich/status")
    async def immich_status() -> dict:
        config = load_immich_config(settings.data_dir)
        return {"connected": bool(config), "url": config["url"] if config else None}

    @router.get("/api/sources/immich/assets")
    async def immich_assets(limit: int = 24) -> list[dict]:
        if not 1 <= limit <= 50:
            raise HTTPException(422, "Choose between 1 and 50 photos")
        config = load_immich_config(settings.data_dir)
        if not config:
            raise HTTPException(409, "Connect to Immich first")
        try:
            result = await asyncio.to_thread(
                immich_request,
                config["url"],
                config["api_key"],
                "search/metadata",
                payload={"page": 1, "size": limit},
            )
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        return [asset for asset in parse_assets(result) if asset["type"] == "IMAGE"]

    @router.get("/api/sources/immich/assets/{asset_id}/thumbnail")
    async def immich_thumbnail(asset_id: str) -> Response:
        if not IMMICH_ASSET_ID.fullmatch(asset_id):
            raise HTTPException(422, "Invalid Immich asset ID")
        config = load_immich_config(settings.data_dir)
        if not config:
            raise HTTPException(409, "Connect to Immich first")
        try:
            body, media_type = await asyncio.to_thread(
                immich_request,
                config["url"],
                config["api_key"],
                f"assets/{asset_id}/thumbnail?{urlencode({'size': 'preview'})}",
            )
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        if not isinstance(body, bytes) or not media_type.startswith("image/"):
            raise HTTPException(502, "Immich did not return an image preview")
        return Response(body, media_type=media_type, headers={"Cache-Control": "private, max-age=300"})

    @router.post("/api/designs/immich/{asset_id}", status_code=201)
    async def import_immich_asset(asset_id: str) -> dict:
        if not IMMICH_ASSET_ID.fullmatch(asset_id):
            raise HTTPException(422, "Invalid Immich asset ID")
        config = load_immich_config(settings.data_dir)
        if not config:
            raise HTTPException(409, "Connect to Immich first")
        try:
            data, media_type = await asyncio.to_thread(
                immich_request,
                config["url"],
                config["api_key"],
                f"assets/{asset_id}/thumbnail?{urlencode({'size': 'preview'})}",
            )
            if not isinstance(data, bytes) or not media_type.startswith("image/"):
                raise ImmichError("Immich did not return an image preview")
            original, large = photo_pair(data)
            result = render_rgb(original.tobytes())
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        except Exception as err:  # noqa: BLE001 - reject unsupported image data
            raise HTTPException(422, "Could not process the Immich image") from err
        return _store_design(
            settings,
            f"Immich {asset_id[:8]}",
            result,
            source_filename=f"{asset_id}.jpg",
            template_id="photo",
            template_values={"immich_asset_id": asset_id},
            source_image=original,
            original_image=large,
            design_type="photo",
        )

    return router
