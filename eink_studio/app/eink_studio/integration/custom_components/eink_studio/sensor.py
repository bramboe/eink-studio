"""Sensors exposing E-Ink Studio device state."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components import bluetooth
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .coordinator import PicPakCoordinator
from .devices import add_when_ready, device_info, find_device, is_frame, remove_device
from .nearby import kind_of
from .protocol import stock_name


@dataclass(frozen=True, kw_only=True)
class ScreenSensorDescription(SensorEntityDescription):
    """What to read from a screen, and which screens have it."""

    value: Callable[[dict], str | int | datetime | None]
    has: Callable[[dict], bool] = lambda screen: True


def _moment(key: str) -> Callable[[dict], datetime | None]:
    return lambda screen: dt_util.parse_datetime(screen[key]) if screen.get(key) else None


DESCRIPTIONS = (
    ScreenSensorDescription(
        key="state",
        name="Status",
        icon="mdi:image-frame",
        value=lambda screen: str(screen.get("state", "unknown")),
    ),
    ScreenSensorDescription(
        key="current_design",
        name="Showing",
        icon="mdi:image",
        value=lambda screen: (screen.get("current_design") or {}).get("name", "No design"),
    ),
    ScreenSensorDescription(
        key="battery",
        name="Battery",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda screen: screen.get("battery_percent"),
        has=lambda screen: is_frame(screen) and screen.get("battery_percent") is not None,
    ),
    ScreenSensorDescription(
        key="last_seen",
        name="Last seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_moment("last_seen"),
        has=is_frame,
    ),
    ScreenSensorDescription(
        key="next_checkin",
        name="Next check-in",
        icon="mdi:clock-outline",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_moment("next_checkin"),
        has=is_frame,
    ),
    ScreenSensorDescription(
        key="signal",
        name="Wi-Fi signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value=lambda screen: screen.get("rssi"),
        has=is_frame,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create sensors for each Builder-managed frame or simulator."""
    coordinator: PicPakCoordinator = hass.data[DOMAIN][entry.entry_id]
    known = {}

    @callback
    def sync_screens():
        registry = dr.async_get(hass)
        for device_id in known.keys() - coordinator.data.keys():
            remove_device(registry, entry, device_id)
            del known[device_id]
        for device_id, screen in coordinator.data.items():
            info, area = device_info(device_id, screen), screen.get("area_id")
            told = {key: info.get(key) for key in ("name", "model", "sw_version")}
            before = known.get(device_id)
            if before != (told, area):
                device = find_device(registry, entry, device_id)
                if device:
                    registry.async_update_device(
                        device.id, **told, **({"area_id": area} if area or (before and before[1]) else {})
                    )
                    known[device_id] = (told, area)
                else:
                    known[device_id] = (told, None)

    def maker(description):
        return lambda device_id: PicPakSensor(coordinator, device_id, description)

    add_when_ready(entry, coordinator, async_add_entities, [(d.key, d.has, maker(d)) for d in DESCRIPTIONS])
    sync_screens()
    entry.async_on_unload(coordinator.async_add_listener(sync_screens))

    # Subscribe through Home Assistant's shared Bluetooth scanner. This includes
    # ESPHome Bluetooth proxies and avoids starting a competing Bleak scanner.
    ble_entities: dict[str, PicPakBleRssiSensor] = {}

    @callback
    def _async_discovered(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        if kind_of(service_info) in (None, "studio"):
            return  # not a PicPak, or one that only uses Bluetooth while it is set up
        address = service_info.address.upper()
        entity = ble_entities.get(address)
        if entity is None:
            entity = PicPakBleRssiSensor(service_info)
            ble_entities[address] = entity
            async_add_entities([entity])
            return
        entity.update_from(service_info)

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _async_discovered,
            {
                "service_uuid": "0000ff00-0000-1000-8000-00805f9b34fb",
                "connectable": True,
            },
            bluetooth.BluetoothScanningMode.ACTIVE,
        )
    )


class PicPakSensor(CoordinatorEntity[PicPakCoordinator], SensorEntity):
    """Represent one value reported by a E-Ink Studio device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PicPakCoordinator,
        device_id: str,
        description: ScreenSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._device_id = device_id
        self._attr_unique_id = f"{device_id}_{description.key}"
        self._attr_device_info = device_info(device_id, coordinator.data[device_id])

    @property
    def native_value(self) -> str | int | datetime | None:
        """Return the current in-memory state without network I/O."""
        return self.entity_description.value(self.coordinator.data.get(self._device_id, {}))


class PicPakBleRssiSensor(SensorEntity):
    """Expose a PicPak-compatible BLE advertisement heard by Home Assistant."""

    _attr_has_entity_name = True
    _attr_name = "Signal"

    def __init__(self, service_info: bluetooth.BluetoothServiceInfoBleak) -> None:
        self._address = service_info.address.upper()
        self._attr_unique_id = f"{self._address.lower()}_ble_rssi"
        self._service_info = service_info
        self._is_simulator = kind_of(service_info) == "simulator"
        name = service_info.name if self._is_simulator else stock_name(self._address)
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"ble_{self._address.lower()}")},
            "name": name,
            "manufacturer": "E-Ink Studio" if self._is_simulator else "PicPak",
            "model": "ESP32-C6 BLE-simulator" if self._is_simulator else "PicPak BLE device",
        }

    @property
    def native_value(self) -> int:
        """Return the latest RSSI reported by Home Assistant's scanner."""
        return self._service_info.rssi

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Expose advertisement metadata useful while validating proxy coverage."""
        return {
            "advertised_name": self._service_info.name,
            "address": self._address,
            "source": self._service_info.source,
            "connectable": self._service_info.connectable,
            "service_uuids": list(self._service_info.service_uuids),
        }

    @callback
    def update_from(self, service_info: bluetooth.BluetoothServiceInfoBleak) -> None:
        """Update the reading when a new advertisement is reported."""
        self._service_info = service_info
        self.async_write_ha_state()
