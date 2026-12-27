"""Find and remove a screen's device, the way this version of Home Assistant wants it.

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
