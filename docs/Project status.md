# PicPak Builder — Project Status

30 November 2026 · version 0.0.15

## Delivered

- FastAPI core, Home Assistant app, and standalone Docker image.
- BWRY renderer for 400×300 / 30,000 bytes, five design templates, and a software framebuffer simulator.
- Designs, playlists, quiet hours, time/state rules, Home Assistant weather and calendar sources, ICS feeds, local photo folders, Immich import, and a battery-life estimate based on user-supplied measurements.
- Home Assistant integration with config flow, simulator status sensors, `picpak.show`, `picpak.notify`, and BLE diagnostic actions.
- ESP32-C6 GATT smoke test built and flashed. An iPhone running nRF Connect confirmed discovery, connection, read, and write on FF00/FF01.
- Integration uses Home Assistant's shared Bluetooth scanner for FF00 discovery and includes temporary `picpak.ble_read` / `picpak.ble_write` actions.
- Public GitHub repository created with the project source and documentation.

## Still to validate

- BLE notification echo and discovery/GATT read/write through Home Assistant and a Bluetooth proxy.
- The latest completed GitHub Actions run exposed two test issues: an unmocked Immich network request and a stale Dutch error-message expectation. Both are fixed in the current update; Actions must rerun before CI and the container build can be marked as passing.
- Installation on a real Home Assistant OS system.
- The C6 smoke test is not a complete PicPak implementation: image output, storage, battery reporting, and OTA are not implemented.
- Target hardware is an ESP32-C3 PicPak. The C6 is only a BLE transport test.
- Frame firmware, verified full flash dump/NVS backup, stage 1, and flash/restore flow require PicPak hardware and a proven recovery path.
- Byte-for-byte renderer comparison against the JavaScript reference and a week-long test across multiple frames.

See `Build plan.md` for milestone status, dependencies, and the hardware test order.
