"""Name and place the Bluetooth proxy that hears a frame."""

from __future__ import annotations

from homeassistant.helpers import area_registry as ar, device_registry as dr


def _device(devices, entry):
    """The device people know: the proxy itself, not the Bluetooth radio Home Assistant lists apart from it.

    The radio has an address of its own and a technical name, so matching addresses does not find the proxy.
    """
    source = entry.data.get("source_config_entry_id")
    found = dr.async_entries_for_config_entry(devices, source) if source else []
    known = entry.data.get("source_device_id")
    return next(
        (d for d in found if d.id == known),
        next((d for d in found if not d.via_device_id), found[0] if found else None),
    )


def proxy_details(hass, source: str) -> dict:
    """The proxy's name and Home Assistant area, so a new screen can be named and placed."""
    devices, name, area_id = dr.async_get(hass), None, None
    if entry := hass.config_entries.async_entry_for_domain_unique_id("bluetooth", source):
        radio = next(iter(dr.async_entries_for_config_entry(devices, entry.entry_id)), None)
        for device in (_device(devices, entry), radio):
            if device:
                name = name or device.name_by_user or device.name
                area_id = area_id or device.area_id
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return {
        "proxy_name": name,
        "proxy_area": area.id if area else None,
        "proxy_area_name": area.name if area else None,
    }
