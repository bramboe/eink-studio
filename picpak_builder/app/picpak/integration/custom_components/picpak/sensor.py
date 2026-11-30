"""Sensors exposing PicPak Builder device state."""

from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN
from .coordinator import PicPakCoordinator

DESCRIPTIONS = (
    SensorEntityDescription(key="state", name="Status", icon="mdi:image-frame"),
    SensorEntityDescription(key="current_design", name="Current design", icon="mdi:image"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create sensors for each Builder-managed frame or simulator."""
    coordinator: PicPakCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        PicPakSensor(coordinator, device_id, description)
        for device_id in coordinator.data
        for description in DESCRIPTIONS
    )

    # Subscribe through Home Assistant's shared Bluetooth scanner. This includes
    # ESPHome Bluetooth proxies and avoids starting a competing Bleak scanner.
    ble_entities: dict[str, PicPakBleRssiSensor] = {}

    @callback
    def _async_discovered(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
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
    """Represent one value reported by a PicPak Builder device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PicPakCoordinator,
        device_id: str,
        description: SensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._device_id = device_id
        device = coordinator.data[device_id]
        self._attr_unique_id = f"{device_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device_id)},
            "name": device.get("name", device_id),
            "manufacturer": "PicPak Builder",
            "model": "Software simulator" if device_id == "simulator" else "PicPak",
            "sw_version": "PicPak Builder",
        }

    @property
    def native_value(self) -> str:
        """Return the current in-memory state without network I/O."""
        device = self.coordinator.data.get(self._device_id, {})
        if self.entity_description.key == "current_design":
            design = device.get("current_design")
            return design.get("name", "No design") if design else "No design"
        return str(device.get("state", "unknown"))


class PicPakBleRssiSensor(SensorEntity):
    """Expose a PicPak-compatible BLE advertisement heard by Home Assistant."""

    _attr_has_entity_name = True
    _attr_name = "BLE-signaal"

    def __init__(self, service_info: bluetooth.BluetoothServiceInfoBleak) -> None:
        self._address = service_info.address.upper()
        self._attr_unique_id = f"{self._address.lower()}_ble_rssi"
        self._service_info = service_info
        name = service_info.name or "PicPak BLE"
        self._is_simulator = name.startswith("PICPAK-C6-SIM")
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"ble_{self._address.lower()}")},
            "name": name,
            "manufacturer": "PicPak Builder" if self._is_simulator else "PicPak",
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
