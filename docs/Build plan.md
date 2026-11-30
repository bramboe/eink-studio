# PicPak Builder — Build Plan

Updated 30 November 2026

## Goal and principles

PicPak Builder aims to turn a stock PicPak (4.2-inch BWRY, ESP32-C3) into a frame managed from Home Assistant or used standalone: detect → flash → use → optionally restore stock firmware. The product design is in `PicPak Builder.md`; this document records implementation order and progress.

Principles:

- **One app:** users install PicPak Builder only, as a Home Assistant app or Docker image.
- **AGPL-3.0 open source.** The project is shared with the community.
- **Standalone and Home Assistant modes:** frames communicate with the Builder core, not directly with Home Assistant.
- **Back up before modifying flash:** obtain and verify a full flash dump before experimenting with firmware or partitions. Keep a separate NVS backup for each device, keyed by MAC address. Restoration must remain possible.
- **Collaborate without depending on upstream:** work with varanu5 where useful while keeping the core, integration, flashing route, and protocol under this project's control.
- **Build software-only parts first.** Work that requires a physical PicPak waits for hardware.

## Components

| Component | Responsibility | Hardware needed? |
| --- | --- | --- |
| Core service and API | Device management, backups, flash/restore workflow, renderer, sources, scheduling, rules, and device-protocol server | No |
| Web UI | Devices, Designs, Playback, and Rules tabs; available through HA ingress or a browser | No |
| Renderer | Template → 400×300 → four colours (BT.601 + Atkinson) → mirror → 30,000 bytes; preview uses measured panel colours | No |
| Home Assistant integration | Device and entities per frame, `picpak.show`, `picpak.notify`; copied into `custom_components` by the app | No |
| BLE layer | Discover/read stock PicPak, send stage 1 over BLE OTA, configure Wi-Fi; use HA Bluetooth/proxies or host Bluetooth | Simulator first |
| Stage-1 firmware | Small image (≤1.5 MB, stock partition table) that receives Wi-Fi credentials, uploads an NVS backup, and installs the full firmware | ESP32-C3 dev board first, then a frame |
| Frame firmware | Use varanu5 Local REST firmware as a starting point, or develop firmware later; core communicates through adapters | PicPak |
| Web flasher | Browser-based USB flashing and recovery (Web Serial) for systems without the BLE route | PicPak |
| Simulator | Emulate stock BLE service FF00–FF03; the available C6 currently tests GATT transport | ESP32-C6 now; C3 for target firmware and flash-route validation |

The core and UI are one Docker image. The Home Assistant app uses the same image with ingress and the bundled integration.

## Repository and technology

The project uses a monorepo so the app, integration, and firmware can be released as a tested combination. Current implementation paths are under `picpak_builder/`.

| Area | Choice | Reason |
| --- | --- | --- |
| Core | Python 3.12 + FastAPI + SQLite | Same language as HA; BLE via Bleak; Pillow/NumPy for rendering |
| UI | Lightweight vanilla JavaScript SPA | Works through ingress or standalone; no Node build step |
| HA integration | Python, config flow, coordinator | Home Assistant conventions; communicates with the core API |
| Firmware | ESP-IDF 5.x (C) | Same ecosystem as stock, varanu5, and open-PicPak |
| Web flasher | esptool-js / esp-web-tools | Runs in Chrome/Edge |
| CI | GitHub Actions | Run tests and build container images for supported architectures |

## Milestones

M0–M4 can progress without a physical PicPak. M5 requires frame 1.

| # | Milestone | Deliverable | Complete when | Needs |
| --- | --- | --- | --- | --- |
| M0 | Foundation | Repository, license, CI, Docker skeleton, HA app definition | Empty image starts as both an HA app and standalone container | — |
| M1 | Renderer and templates | BWRY conversion, preview, five templates | Output matches the JavaScript reference in `reference/image-pipeline.md`; templates follow measured colour rules | — |
| M2 | Core and UI | API, persistence, four tabs, simulated frame, device-protocol server | Simulated frame retrieves a rendered image and displays it in the UI | — |
| M3 | HA integration | App installs integration; config flow, simulator device/sensors, `picpak.show` | After installation, one HA restart, and adding the integration, sensors appear and `picpak.show` controls the simulator | — |
| M4 | BLE and simulator | C6 GATT smoke test (FF00, FF01–FF03, write echo); full protocol simulator and core BLE layer | HA discovers simulator through a Bluetooth proxy, tests GATT traffic, and later sends a test image to the protocol simulator | ESP32-C6; ESP32-C3 for target firmware |
| M5 | Inspect frame 1 | Two matching full dumps, eFuse inspection, brownout and battery measurements, BLE update test with hello-world firmware | Secure Boot state is known, stock accepts a test image over BLE, and stock firmware is restored | Frame 1, USB |
| M6 | Flash and restore | Stage 1, Wi-Fi provisioning, full dump + NVS backup, frame firmware, restore | Frame 2 completes stock → Builder → stock without USB | Frame 2 |
| M7 | Content and playback | HA, Immich, folder, ICS, and weather sources; scheduling, quiet hours, rules, battery estimate | Three frames run their own content for a week | All frames |
| M8 | Release | HA app repository, Docker image, web flasher, docs, compatibility list | Another user installs and flashes using only the docs | — |

After M8: IMU events, local photo cache, triptych mode, MCP for dashboards, OpenDisplay output, and additional colours through custom waveforms.

## Progress as of 30 November 2026

| Milestone | Status | Delivered | Remaining work |
| --- | --- | --- | --- |
| M0 | Implemented; tests and standalone image build pass | App/container skeleton, repository metadata, CI workflow | Install and start the Home Assistant app on a real Home Assistant OS system |
| M1 | Implemented; byte-for-byte parity with the JavaScript reference | BWRY renderer, previews, five editable templates, golden test on five charts | Validate on a physical panel |
| M2 | Software simulator implemented | Four UI tabs, designs, playlists, quiet hours, time/HA-state rules, virtual framebuffer | Simulator runs in software; it is not ESP32-C3 firmware |
| M3 | Implemented; real HA installation unverified | Config flow, status entities, `picpak.show`, `picpak.notify`; CI includes API tests | Install and operate on a real Home Assistant instance |
| M4 | GATT transport tested on hardware; HA/protocol validation open | C6 GATT smoke test built and flashed. iPhone nRF Connect discovered `PICPAK-C6-SIM`, connected to FF00, and read/wrote FF01. HA integration has Bluetooth-scanner discovery and diagnostic `picpak.ble_read` / `picpak.ble_write` actions. | Validate discovery and GATT read/write through HA with a Bluetooth proxy; verify notification echo in serial/app logs; build full PicPak protocol simulator. C3 board still needed for target-like firmware and flashing tests. |
| M5 | Blocked | Research and test procedure documented | PicPak hardware, USB access, measurement equipment, and verified dump/eFuse results |
| M6 | Blocked | No hardware-changing flash/restore implementation | M5 evidence and a second frame |
| M7 | Partially implemented | Playlist engine, quiet hours, time/HA-state rules, HA weather/calendar, direct ICS with recurrence expansion, scheduled source refresh, folder and read-only Immich imports, input-based battery estimate | Week-long test on three physical frames; collect actual battery measurements |
| M8 | English source published; CI passing; release validation open | Public GitHub repository, passing test suite, standalone image build, and installation/development documentation | Publish release images, implement web flasher, and validate installation with an external user |

The software can be developed and demonstrated using its simulator without a physical frame. Firmware flashing, real device discovery, and restore are not considered implemented until tested on hardware.

## Update: official firmware V1.1.25

A static inspection of the current stock image (`reference/official-firmware-v1.1.25.md`) shows on-device Wi-Fi/cloud support and a device API that V0.5.0 did not have. Consequences:

- M4: do not build the protocol simulator from `reference/ble-protocol.md` (V0.5.0) alone; first establish the V1.1.x BLE service.
- M5: record the shipped stock version, check eFuses, and test whether V1.1.x BLE OTA still accepts an unsigned hello-world image. If it does not, route C becomes the primary route.
- Do not let new frames update before a verified full dump. The official flasher writes an app slot only and is not a backup.
- The ~1.19 MiB stock image still fits a 1.5 MB slot, which is consistent with, but does not prove, the stock partition layout.

## Main technical risk: partition table

The stock BLE update writes an application slot; it does not replace the partition table or bootloader. The stock layout has two 1.5 MB OTA slots and 12 MB storage. The varanu5 firmware uses a different layout: its README describes two 4 MiB slots, while issue #6 describes a single 2 MiB factory app. These sources conflict, and either layout differs from stock. Do not assume that firmware built for the varanu5 layout can be installed on a stock frame through BLE OTA.

| Route | Method | Benefit | Risk / cost |
| --- | --- | --- | --- |
| **A. Keep stock layout** | Build frame firmware for stock partitions (≤1.5 MB per slot, storage at `0x350000`) | No partition-table rewrite; restoration can use a normal update | May require adapting varanu5 firmware or writing new firmware; size limit must be measured |
| **B. Stage 1 rewrites the table** | After backup, stage 1 writes a new partition table and installs frame firmware | Supports any firmware layout | Power loss during the write may require USB recovery |
| **C. First install over USB** | Use a web flasher once, then update over Wi-Fi | Known approach, similar to varanu5's current process | Requires a cable; not iPhone-only |

Target route: **A**, with C as a fallback. Consider B only if A proves infeasible, with battery checks, post-write verification, and a clear warning. M5 must measure the varanu5 image, confirm its actual partition layout, and determine whether photo storage can move to `0x350000` (12 MB).

## Three-frame test plan

| Frame | Role | Procedure |
| --- | --- | --- |
| Frame 1 | USB research | Two full 16 MiB dumps with `--after no-reset` / `--before no-reset`; compare SHA-256, inspect eFuses/partitions/stock version, measure brownout and battery, test BLE update with hello-world, restore stock |
| Frame 2 | Cable-free flash route | BLE discovery, stage 1, Wi-Fi, NVS backup, frame firmware, operation, and restore; repeat end-to-end |
| Frame 3 | Control | Keep on stock until frame 2 has completed a verified round trip; then use as a third M7 test frame |

Before every physical-frame test:

- [ ] Battery above 50%.
- [ ] Full dump for that frame saved with SHA-256.
- [ ] USB cable and web flasher available as recovery fallback.
- [ ] Record outcome and stock version in the compatibility list.

## Open decisions

- [x] Python + FastAPI core; lightweight vanilla-JS UI, with no Node build step.
- [ ] Adapt varanu5 firmware to stock partitions (route A), or build on open-PicPak.
- [ ] Adopt the Tesserae device API (used by varanu5 Local REST) or define a project-owned protocol; first confirm how completely the API is documented.
- [ ] Provision Wi-Fi after flashing through varanu5's BLE maintenance protocol or Improv-BLE in stage 1.
- [ ] Obtain an ESP32-C3 dev board for simulator/stage-1 work; consider a separate 4.2-inch BWRY panel (GDEY042F51) for driver validation.
- [ ] Decide when/how to propose the BLE update route to varanu5.
- [ ] Decide whether to keep the Tesserae HA app as a temporary path or remove it as PicPak Builder matures.
