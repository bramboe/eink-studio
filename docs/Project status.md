# PicPak Builder — Project Status

30 November 2026 · version 0.0.22

## Delivered

- FastAPI core, Home Assistant app, and standalone Docker image.
- BWRY renderer for 400×300 / 30,000 bytes, five design templates, and a software framebuffer simulator.
- Designs, playlists, quiet hours, time/state rules, Home Assistant weather and calendar sources, ICS feeds, local photo folders, Immich import, and a battery-life estimate based on user-supplied measurements.
- Home Assistant integration with config flow, simulator status sensors, `picpak.show`, `picpak.notify`, and BLE diagnostic actions.
- ESP32-C6 GATT smoke test built and flashed. An iPhone running nRF Connect confirmed discovery, connection, read, and write on FF00/FF01.
- Integration uses Home Assistant's shared Bluetooth scanner for FF00 discovery and includes temporary `picpak.ble_read` / `picpak.ble_write` actions.
- Public GitHub repository created with the project source and documentation.
- GitHub Actions passes the full test suite and builds the standalone Docker image; tagged releases publish amd64/aarch64 app images to GHCR.
- Renderer output matches the JavaScript reference byte for byte on five deterministic test charts (`tests/test_render_golden.py`).
- Static inspection of official firmware V1.1.25: ESP32-C3 OTA image of ~1.19 MiB (fits a 1.5 MB stock slot) with on-device Wi-Fi/cloud strings and a device API. See `reference/official-firmware-v1.1.25.md`.

- Validated on a real Home Assistant OS system (30 Nov 2026): app installs from the GHCR image, detects HA app mode, installs the integration; after one restart the config flow defaults to the correct app URL, simulator sensors appear, and `picpak.notify` updates them.

- BLE transport through Home Assistant validated (30 Nov 2026): HA discovered `PICPAK-C6-SIM` through an ESPHome Bluetooth proxy (FF00, connectable, RSSI about -94 dBm), and `picpak.ble_write` + `picpak.ble_read` round-tripped `AA 01 02 FF` on FF01.

- BLE notification echo validated end to end (30 Nov 2026): `picpak.ble_echo_test` through Home Assistant Bluetooth received a correct echo frame for 16 bytes on FF01 (76 ms) and 200 bytes on FF02 (308 ms); the C6 serial log shows the CCCD subscription, the write, `echo … rc=0`, and an ATT MTU of 517.

- V0.5.0 protocol simulator on the C6 validated through Home Assistant (30 Nov 2026): `picpak.ble_protocol_test` uploaded a 30,000-byte Builder frame in 150 packets (≈34 s via the HA Bluetooth path), the MD5 commit matched, read-back was identical, and DISPLAY, a 1,000-byte simulated OTA exchange with per-packet ACKs, and DELETE all succeeded.

## Still to validate

- The C6 simulator implements the documented V0.5.0 protocol, with [sim] layouts where the reference is silent; images live in RAM, OTA is never installed, and V1.1.x compatibility is unknown.
- Target hardware is an ESP32-C3 PicPak. The C6 is only a BLE transport test.
- Frame firmware, verified full flash dump/NVS backup, stage 1, and flash/restore flow require PicPak hardware and a proven recovery path.
- Whether V1.1.x keeps the V0.5.0 BLE service, command framing, and unsigned BLE OTA. Until confirmed, route A (BLE OTA into the stock layout) is unproven for current stock firmware.
- Do not update new frames to official firmware before a full flash dump; note the shipped stock version.
- Renderer output on a physical panel and a week-long test across multiple frames.

See `Build plan.md` for milestone status, dependencies, and the hardware test order.
