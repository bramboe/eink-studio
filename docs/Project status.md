# E-Ink Studio — Project Status

1 December 2026

The Add screen wizard can discover and identify C6 test boards through Home Assistant Bluetooth. Joining a board and sending the first frame from the wizard still need a live installation check. The underlying C6 protocol test passed a 30,000-byte upload and byte-identical read-back.

## Delivered

- FastAPI core, Home Assistant app, and standalone Docker image.
- BWRY renderer for 400×300 / 30,000 bytes, photo and flat-colour layouts, and four software simulator screens.
- Mobile-responsive Screens and Rules UI with item editing, photo adjustments, original-photo preview, split-photo preview, screen assignment, independent playlists, quiet hours, and temporary rules.
- Home Assistant calendar, to-do, and sensor sources with scheduled refresh, plus ICS feeds, local photo folders, Immich import, and a battery-life estimate based on user-supplied measurements.
- Home Assistant integration with per-screen status sensors, `eink_studio.show`, `eink_studio.notify`, optional screen targets, BLE diagnostics, notification echo, and V0.5.0 protocol test actions.
- Validated on Home Assistant OS (30 Nov 2026): the app installs from GHCR, detects app mode, installs the integration, and exposes simulator sensors and services after one restart.
- BLE transport validated through Home Assistant and an ESPHome Bluetooth proxy. Notification echo and a 30,000-byte V0.5.0 simulator upload/read-back/display/OTA-simulation/delete round trip succeeded.
- ESP32-C6 GATT smoke test built and flashed; an iPhone running nRF Connect confirmed discovery, connection, read, and write on FF00/FF01.
- [CI](https://github.com/bramboe/eink-studio/actions) reports tests and container builds for each revision.
- Public GitHub repository includes the project source and English documentation.

## Still to validate

- The C6 protocol simulator implements documented V0.5.0 behavior, with simulator-defined layouts where the reference is silent. Its images live in RAM and its OTA path never installs firmware; compatibility with stock V1.1.x is unknown.
- Target hardware is an ESP32-C3 PicPak. The C6 is only a BLE transport and protocol simulation test.
- Frame firmware, a verified full flash dump/NVS backup, stage 1, and flash/restore flow require PicPak hardware and a proven recovery path.
- Renderer output on a physical panel and a week-long test across multiple frames.

See `Build plan.md` for milestone status, dependencies, and the hardware test order.
