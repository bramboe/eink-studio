# PicPak Builder — Project Status

30 November 2026 · version 0.0.16

## Delivered

- FastAPI core, Home Assistant app, and standalone Docker image.
- BWRY renderer for 400×300 / 30,000 bytes, photo and flat-colour layouts, and four software simulator screens.
- Responsive Screens and Rules UI with item editing, photo adjustments, original-photo preview, split-photo preview, screen assignment, independent playlists, quiet hours, and temporary rules.
- Home Assistant calendar, to-do, and sensor sources with scheduled refresh, plus ICS feeds, local photo folders, Immich import, and a battery-life estimate based on user-supplied measurements.
- Home Assistant integration with per-screen status sensors, `picpak.show`, `picpak.notify`, optional screen targets, and BLE diagnostic actions.
- ESP32-C6 GATT smoke test built and flashed. An iPhone running nRF Connect confirmed discovery, connection, read, and write on FF00/FF01.
- Integration uses Home Assistant's shared Bluetooth scanner for FF00 discovery and includes temporary `picpak.ble_read` / `picpak.ble_write` actions.
- Public GitHub repository created with the project source and documentation.

## Still to validate

- BLE notification echo and discovery/GATT read/write through Home Assistant and a Bluetooth proxy.
- All 52 unit/API tests pass, including renderer-reference, screen split, playlist, and rule coverage; verify the release workflow and container build on GitHub Actions.
- Installation and startup on a real Home Assistant OS system.
- The C6 smoke test is not a complete PicPak implementation: image output, storage, battery reporting, and OTA are not implemented.
- Target hardware is an ESP32-C3 PicPak. The C6 is only a BLE transport test.
- Frame firmware, verified full flash dump/NVS backup, stage 1, and flash/restore flow require PicPak hardware and a proven recovery path.
- Week-long test across multiple physical frames.

See `Build plan.md` for milestone status, dependencies, and the hardware test order.
