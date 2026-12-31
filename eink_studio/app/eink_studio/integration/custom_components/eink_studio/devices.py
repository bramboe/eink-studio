"""The device of a screen: what it is, and finding and removing it the way this version of Home Assistant wants.

From 2027.8 Home Assistant only looks a device up together with the config entry that owns it. Versions that do not
know that lookup yet keep the old calls.
"""

from . import DOMAIN


def find_device(registry, entry, screen_id):
    by_entry = getattr(registry, "async_get_device_by_identifier", None)
    if by_entry:
        return by_entry((DOMAIN, screen_id), entry.entry_id)
    return registry.async_get_device(identifiers={(DOMAIN, screen_id)})


def remove_device(registry, entry, screen_id):
    device = find_device(registry, entry, screen_id)
    if device is None:
        return
    if hasattr(registry, "async_get_device_by_identifier"):
        registry.async_remove_device(device.id)
    else:  # here a device can still belong to other integrations as well: only let go of it
        registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


def is_frame(screen):
    """A real frame that checks in by itself, so it measures its battery and can be out of reach."""
    return (screen.get("firmware") or {}).get("mode") == "wifi"


def device_info(screen_id, screen):
    firmware = screen.get("firmware") or {}
    if is_frame(screen) or firmware.get("mode") == "stock":
        model = "PicPak 4.2″"
    else:
        model = "PicPak test board" if screen.get("ble_address") else "Simulated screen"
    return {
        "identifiers": {(DOMAIN, screen_id)},
        "name": screen.get("name", screen_id),
        "manufacturer": "E-Ink Studio",
        "model": model,
        **({"sw_version": firmware["version"]} if firmware.get("version") else {}),
    }


def add_when_ready(entry, coordinator, async_add_entities, makers):
    """Give every screen its entities, each from the moment there is something to tell.

    `makers`: a name, whether a screen has it, and what makes the entity from the ID of the screen."""
    made = set()

    def sync():
        made.intersection_update({(name, id_) for name, *_ in makers for id_ in coordinator.data})
        fresh = [
            (name, make, id_)
            for id_, screen in coordinator.data.items()
            for name, has, make in makers
            if (name, id_) not in made and has(screen)
        ]
        made.update((name, id_) for name, _, id_ in fresh)
        if fresh:
            async_add_entities([make(id_) for _, make, id_ in fresh])

    sync()
    entry.async_on_unload(coordinator.async_add_listener(sync))
