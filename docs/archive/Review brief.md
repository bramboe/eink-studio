# PicPak Builder — Independent Review Brief

## Task

Review the PicPak Builder design and build plan for factual accuracy and feasibility. Use only the sources listed below. Mark claims that cannot be verified from those sources as **not verifiable**; do not fill gaps from general knowledge.

PicPak Builder is an AGPL-3.0 open-source project that aims to detect stock PicPak frames (4.2-inch BWRY e-ink, ESP32-C3), flash them, make them usable from Home Assistant or standalone, and restore stock firmware. Requirement: users install PicPak Builder only.

## Materials in this repository

- `docs/PicPak Builder.md`: product design, principles, phased features, and architecture.
- `docs/Build plan.md`: components, milestones, partition-table risk, test plan, and open decisions.
- `docs/Collaboration with varanu5.md`, `docs/AGPL for private use.md`.
- `docs/Lessons from the Tesserae Reddit thread.md`, `docs/Transmit brownout mitigation.md`, `docs/Project status.md`.
- `reference/device.md`, `reference/ble-protocol.md`, `reference/image-pipeline.md`, `reference/config-engine.md` (copies from open-PicPak).

External sources:

- open-PicPak: https://github.com/faultoverload/open-PicPak (original: https://github.com/GottZ/open-PicPak)
- varanu5/picpak-tesserae-client: https://github.com/varanu5/picpak-tesserae-client (README, CHANGELOG, issues #1, #6, #10)
- PicPak BLE protocol gist (v0.4.1): https://gist.github.com/andycopley/a44654da2ef9cb0da0ceaa8711afcade
- PofMagicfingers/picpak-ha: https://github.com/PofMagicfingers/picpak-ha (CHANGELOG 0.1.17–0.1.21)
- akx/picpak-ble: https://github.com/akx/picpak-ble
- Tesserae: https://github.com/dmellok/tesserae and https://docs.tesserae.ink
- OpenDisplay: https://opendisplay.org

## Claims to check

For each claim, give one of: **correct / incorrect / partly correct / not verifiable**, with a source (URL and section) and any correction needed.

1. **Stock firmware BLE update:** characteristic `0xFF03` (service `0xFF00`), START `AA 10`, DATA `AA 11` (up to 237 bytes), standard `esp_ota_*`, with no manufacturer code-signing. What does the v0.4.1 gist say about MD5 validation, and what do `device.md` / `ble-protocol.md` say for v0.5.0? Are they inconsistent?
2. **Protocol stability:** BLE protocol, including OTA, is unchanged from v0.3.5 to v0.5.0. Is there evidence of newer stock versions (varanu5 mentions “official firmware v1.1.11”)? Is that a firmware version or app version?
3. **Partition layout:** stock has 256 KiB NVS at `0x9000`, two 1.5 MiB OTA slots, and 12 MiB storage at `0x350000`. What layout does varanu5 firmware actually use (README: two 4 MiB slots; issue #6: one 2 MiB factory app)? What is the actual firmware image size, and can it fit in 1.5 MiB?
4. **Flash memory:** the chip reports 32 MB, but the upper half mirrors the lower half; never write above 16 MiB.
5. **NVS and identity:** serial number, MAC-bound RF calibration, and bonding keys are only in NVS; OTA does not touch NVS; MAC is the reliable device identifier; never restore one device's NVS to another.
6. **Backup tip:** two identical full dumps require `--after no-reset` / `--before no-reset` (varanu5 issue #1).
7. **Brownout:** Wi-Fi connection resets at 15 dBm and works up to 14 dBm; use adaptive 11→14 dBm before the first connection. Measurements were over USB at RSSI ≈ −78 dBm; battery operation was not tested.
8. **Panel:** full refresh takes about 18.8 seconds; no partial refresh; palette is black/white/yellow/red with measured panel colours.
9. **IMU:** LSM6DS3TR-C, INT1 on GPIO5, can wake from deep sleep; stock firmware uses it for “icebox” mode.
10. **BLE bonding:** stock firmware rejects BLE bonding (SMP), so picpak-ha requires pairing mode for each operation.
11. **varanu5 Local REST:** does its firmware in Local REST mode speak Tesserae's device API? Is that API public and fully documented (registration, status, frame retrieval, OTA)? Are claim-code or cloud steps required?
12. **Wi-Fi provisioning over BLE (varanu5):** which settings are available over the BLE maintenance protocol (Wi-Fi, server URL, pairing code), does it work without cloud, and is there a separate setup portal?
13. **Licensing:** varanu5 and Semiotic are AGPL-3.0; Tesserae is AGPL (only its HA app is MIT); open-PicPak is MPL-2.0; akx and picpak-ha are MIT; Lab271 and inkstudio are Apache-2.0. Can MIT, Apache-2.0, and MPL-2.0 code be combined in an AGPL-3.0 project? Do AGPL obligations apply to purely private use?
14. **Installing an HA integration through an app:** can an HA app/add-on write files into `/config/custom_components`, and is this a common and permitted approach?
15. **Web Bluetooth/Web Serial:** supported only in Chrome/Edge and only over HTTPS or localhost; unavailable on iOS, including the HA Companion app.

## Feasibility assessment

- Is route A (adapt frame firmware to the stock partition table) realistic? What would you change?
- Are any risks missing from the build plan?
- Is the M0–M8 milestone order sensible?

## Expected output

1. A table with claim number, verdict, source, and correction.
2. Concrete changes for `docs/Build plan.md` and `docs/PicPak Builder.md`.
3. A short list of open questions that require a physical PicPak to answer.
