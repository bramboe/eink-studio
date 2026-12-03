# E-Ink Studio — A Home Assistant Platform for PicPak

29 November 2026

E-Ink Studio is intended to detect stock PicPak e-ink frames (4.2-inch BWRY, 400×300, ESP32-C3), flash compatible firmware, and manage the frames from Home Assistant or as a standalone service. The workflow is detect → flash → use → optionally restore stock firmware. The product follows the one-app pattern of Matter Builder: build, adopt, and update from one place.

## Principles

- **Open source under AGPL-3.0**, shared with the community.
- **One app:** users install E-Ink Studio only, as a Home Assistant app or Docker image. The HA Companion app is simply a way to access Home Assistant, not another required app. No Tesserae service, separate firmware download, or separate HACS integration should be required.
- **Standalone and Home Assistant modes:** the core works independently; Home Assistant adds integrations and data sources.
- **Collaborate without depending on upstream:** cooperate with varanu5 on firmware where useful, while keeping the core, integration, flash route, and protocol under this project's control.

## Desired workflow

All four stages should be accessible from Home Assistant:

1. **Detect:** Home Assistant sees stock PicPak frames through Bluetooth proxies and reports that a PicPak is available.
2. **Flash:** the user chooses to flash for full control and sees a clear warning that the stock PicPak app will stop working. Create and verify the required backup before installing custom firmware.
3. **Use:** the flashed frame appears as a Home Assistant device with entities, designs, and automations.
4. **Restore (optional):** a restore action returns the stock firmware from that specific frame's backup. The PicPak app should then work again; remove the custom device from HA but retain the backup.

The first custom image may use the inactive slot, but a later update could overwrite the remaining stock slot. Restoration must therefore use a verified backup, never assume that stock firmware remains on the device. A verified backup is a hard precondition for flashing.

## Strengths of the approach

- **Backup first:** Tesserae and open-PicPak currently require command-line backup steps. E-Ink Studio should back up the device before flashing and make recovery an actual workflow rather than a promise.
- **One place for the workflow:** discovery, flashing, provisioning, and automations share one interface, without an extra server between Home Assistant and the frame.
- **Two-stage discovery:** distinguish an unmodified stock device from a frame running Builder-compatible firmware, consistent with Home Assistant's device discovery model.

## Design considerations

### 1. Flashing from a browser through Home Assistant

Web Serial requires a secure context (HTTPS or localhost). Chrome does not grant serial access to an HA site opened as `http://homeassistant.local`. Options include:

- enable HTTPS for Home Assistant;
- connect the PicPak to a Proxmox host through USB passthrough and run esptool server-side from the app;
- use a small local flasher on a Mac.

Server-side USB passthrough best fits automatic device detection, but needs validation on the target installation.

### 2. Confirming that a USB device is a PicPak

Over USB, a PicPak reports a generic Espressif identity (VID `0x303A`, PID `0x1001`), shared by ESP32-C3 devices. That alone cannot identify the product. Reading NVS or checking a firmware signature is needed to avoid flashing an unrelated device, such as an Octo bridge.

Stock firmware is BLE-only, so Home Assistant may discover new PicPaks through its Bluetooth proxies before they are connected over USB for flashing.

### 3. The design editor is a major part of the work

The editor belongs in E-Ink Studio rather than Tesserae or Home Assistant dashboards alone. To keep its scope manageable, grow it in stages:

1. **Fill-in templates:** fixed 400×300 four-colour layouts for a photo, photo with clock, weather and calendar, notification, or daily energy. Each field can use an HA entity, calendar, photo folder, or text.
2. **Template customization:** font size, red or yellow accent, field ordering, and user text templates.
3. **Free-form canvas (later):** drag-and-drop positioning, only if the first two levels prove insufficient.

Tesserae is a general dashboard server for several e-ink displays, with Home Assistant as one of its integrations. E-Ink Studio starts with one device family and the complete unpack → flash → use → restore path.

### 4. Battery and device behavior

The frame sleeps most of the time, so Home Assistant cannot push live content over Wi-Fi at any time. Options include queuing content until the next wake interval, or using BLE push while the frame is awake. An expected battery-life estimate should be shown for the selected refresh interval.

### 5. Firewall

If frames are on an IoT VLAN and a “Block IoT to Main LAN” rule is enabled, traffic to Home Assistant may be blocked. The deployment will need to allow the required IoT-to-HA endpoint.

### 6. Licensing

The project is distributed under **AGPL-3.0**. Preserve copyright and license notices for reused code and credit upstream projects. The Tesserae application is AGPL; its surrounding Home Assistant app is MIT. See `AGPL for private use.md` for the project's practical licensing notes.

## Investigating a USB-free first flash

The stock firmware appears to support updates over Bluetooth, without a manufacturer-specific signature check for the image. The open-PicPak sources confirm this for v0.5.0; an older v0.4.1 gist mentions an MD5 check over the complete image. This difference must be resolved before relying on the route. If viable, Home Assistant Bluetooth proxies could deliver the first custom image.

### Current evidence

- Stock PicPak exposes BLE OTA through characteristic **0xFF03** in service `0xFF00`, as documented by open-PicPak's `device.md`.
- The documented ESP-IDF flow is START (`AA 10`, size and version string) → `esp_ota_begin`; DATA (`AA 11`, up to 237 bytes per chunk) → `esp_ota_write`; final chunk → `esp_ota_end` → `esp_ota_set_boot_partition` → reboot. The sources report no separate manufacturer signature check.
- The BLE protocol, including OTA, is reported unchanged from v0.3.5 to v0.5.0.
- The OTA path is enabled by a long button press (BLE pairing/update mode).
- Wi-Fi is not linked into stock firmware, though the ESP32-C3 supports it. WPA3 has been demonstrated with custom firmware.
- Stock partition table: 256 KiB NVS at `0x9000`, two 1.5 MiB OTA slots, and 12 MiB storage. Updated devices reportedly have factory firmware in `ota_0` and v0.5.0 in `ota_1`.

### Proposed sequence

1. Home Assistant discovers a stock PicPak through Bluetooth proxies.
2. After user confirmation, HA sends a small stage-1 image through the BLE OTA route.
3. Stage 1 provisions Wi-Fi over BLE (potentially Improv BLE, which HA supports).
4. Stage 1 backs up stock firmware and factory/device data to the Builder app. Continue only after the backup is verified.
5. Install the full firmware through Wi-Fi OTA; later updates also use Wi-Fi.

### Why this could be safer than USB

- OTA writes to the inactive slot. On updated devices, that is reported to be `ota_0`, while v0.5.0 remains in `ota_1`.
- Bootloader, partition table, and NVS are not supposed to be touched by stock OTA. Device-specific values (serial number, RF calibration, bonding keys) are in NVS.
- Stock firmware is reported to be byte-identical between devices. Restoration still requires the correct backup and verified device-specific NVS.

### Checks required before implementation

- [x] Protocol reported unchanged from v0.3.5 to v0.5.0 (`reference/device.md`).
- [x] OTA UUID `0xFF03` confirmed in `device.md`.
- [ ] Confirm stage 1 fits the 1.5 MiB slot and works with the stock table.
- [ ] Measure transfer speed; chunks are at most 237 bytes and acknowledged. Keep stage 1 small.
- [ ] Inspect eFuses on a real frame with `espefuse summary`; confirm Secure Boot and flash encryption state.
- [ ] Resolve the difference between the older gist's MD5 mention and the v0.5.0 source analysis.

### Three-frame approach

1. Frame 1: inspect over USB, dump stock flash, check eFuses, and examine the stock OTA routine.
2. Frame 2: validate the BLE route.
3. Frame 3: keep on stock until restoration is proven.

USB remains a fallback in the app.

Sources: [PicPak BLE protocol gist](https://gist.github.com/andycopley/a44654da2ef9cb0da0ceaa8711afcade), [open-PicPak](https://github.com/faultoverload/open-PicPak), [picpak-tesserae-client](https://github.com/varanu5/picpak-tesserae-client). Hardware details: [`reference/device.md`](../reference/device.md).

## Features by phase

**MVP** means required for a first usable release; **Later** means an extension.

### 1. Discovery

**MVP:** discover stock frames through HA Bluetooth proxies; guide the user to enter update mode; read name, firmware version, serial number, MAC address, and battery; report tested/untested versions; provide an identify action.

**Later:** set name and room before flashing, manage several frames at once, show signal strength per proxy, and select the best proxy.

### 2. Flashing

**MVP:** show a clear warning and require confirmation; check battery, signal, and backup space; send stage 1 over BLE with progress; provision Wi-Fi through Improv; back up NVS (256 KiB), partition table, and otadata with SHA-256, indexed by MAC address; verify the backup before installing full firmware; report progress on the e-ink display.

**Later:** USB fallback in the same wizard, batch flashing, and per-device keys for signed OTA and API access.

### 3. Use

**MVP:** device entities for battery, signal, last seen, next wake, online state, configurable wake interval, and firmware update; short/long/double button events; `eink_studio.show` for an image, URL, media source, camera snapshot, or text; per-frame notification entity; photos from folders or Immich, HA dashboard screenshots, text/template cards; preview in four colours before sending.

**Later:** IMU events and rotation, 12 MiB local photo cache (about 400 frames of 30 KiB), quiet hours and schedules, multi-frame groups/triptychs, and blueprints for doorbell snapshots, washer completion, and morning weather.

### 4. Restore

**MVP:** restore action on the device page; restore identical stock firmware plus that device's NVS after checking MAC and SHA; never restore another frame's NVS because RF calibration is MAC-bound; restore via Wi-Fi OTA and set otadata correctly; verify that the frame advertises as stock over BLE; remove it from HA but keep the backup.

**Later:** download backups, USB recovery if the frame will not boot, and a shortcut to reflash without rediscovery.

### Across all phases

Firmware update entity, diagnostic downloads and per-frame logs, and a compatibility list for stock versions and hardware revisions.

## Architecture

The core runs without Home Assistant; HA is an optional layer, similar to ESPHome Device Builder plus its HA integration. Frames communicate with the core, not directly with HA.

### Standalone core

One service with a UI and API, distributed as Docker, LXC, or a Home Assistant app (same container through ingress). It handles discovery, flashing, backups and restore, BWRY rendering, firmware OTA, and pluggable sources such as folders, Immich, ICS, weather, and HA.

The current UI has two sections:

1. **Screens:** select simulator screens, upload photos, create text, agenda, weekly-menu, reminder, or sensor items, edit previews, assign fixed items, and manage playlists. Photo assignments can be previewed as two to four ordered slices before sending.
2. **Rules:** show an item on selected screens when a time or Home Assistant entity state matches. A rule can be tested immediately and restores the previous screen assignment after its duration.

The software simulator currently has four seeded screens. Physical PicPak discovery, screen output, battery telemetry, flashing, and restore remain future hardware work.

### Home Assistant integration

Create a device with battery, online state, next wake, button/IMU events, a notification entity, `eink_studio.show`, and a content selector. Build automations in Home Assistant rather than in a separate automation editor. The integration discovers the core and makes HA entities, cameras, and dashboards available as content sources.

**Installation decision:** the HA app copies integration files into `custom_components` and asks for one HA restart. This keeps setup to one app while providing real entities and services. MQTT discovery is a fallback; an official HA integration is a longer-term option.

### Standalone vs. Home Assistant

| Capability | Standalone | Home Assistant |
| --- | --- | --- |
| Discovery | Host Bluetooth or Web Bluetooth in Chrome | Also through Bluetooth proxies across the home |
| Flash and restore | Full workflow | Full workflow |
| Content | Photos (folder/Immich), clock, weather, ICS calendar, text | Also HA entities, cameras, and dashboards |
| Playback and rules | Schedules, rotation, quiet hours | Also HA triggers such as doorbell, washer, and presence |
| Remote control | API and webhooks | Entities, `eink_studio.show`, notifications, blueprints |

Standalone mode cannot use HA Bluetooth proxies. Web Bluetooth in Chrome requires HTTPS or localhost. Store backups in the app data directory; for the HA app this directory is included in HA backups.

### Firmware and collaboration

- Keep one documented device contract for registration, status, image retrieval, and OTA. Tesserae's device API is a candidate because varanu5 firmware supports it in “Local REST” mode. The Builder core could implement the server side without requiring Tesserae. Confirm how fully the API is documented and whether the firmware requires Tesserae-specific claim-code or cloud steps.
- Bundle a tested firmware version and flash it over BLE or USB.
- Handle BLE setup in the app (Wi-Fi provisioning and registration), not through the Tesserae Companion app.
- Keep firmware adapters in the core: Tesserae client firmware, project firmware, and possibly stock BLE. Changing firmware should not require redesigning the rest of the app.
- Contribute small upstream PRs, pin tested versions in the wizard, and define fork criteria in advance (long-unanswered PR, incompatible direction, or abandoned upstream).

### Custom firmware constraints

Build on proven work: panel driver and pin map from existing projects; preserve factory NVS; use signed OTA; support IMU wake-on-pickup; use the 12 MiB storage partition for a local photo cache. Never write above 16 MiB: the chip reports 32 MB, but the upper half mirrors the lower half and writing there may damage boot behavior.

Constraints documented in `reference/device.md`:

- **Adaptive transmit power, 11–14 dBm.** At 15 dBm the supply droops during transmission and the chip resets (brownout). Set the ceiling before the first connection attempt.
- **Stage 1 must fit in 1.5 MiB** and work with the stock partition table.
- **Full refresh takes about 18.8 seconds; no partial refresh.** Each notification requires a full refresh; do not transmit during refresh.
- **Static or cached IP** can avoid DHCP on every wake.
- **IMU: LSM6DS3TR-C, INT1 on GPIO5**, wake-capable; stock firmware uses it for “icebox” mode.

## MVP order

1. **Inspect frame 1 over USB:** dump stock, inspect eFuses, verify BLE OTA behavior.
2. **Discover:** BLE discovery in HA, read device details, version check, identify action.
3. **Flash:** stage 1 over BLE, Improv Wi-Fi, verified backup, then full firmware.
4. **Basic use:** show one image with battery, button, and wake interval; connect `eink_studio.show` and notifications.
5. **Restore:** end-to-end restore from backup on frame 2 before flashing frame 3.
6. **Content:** photos, dashboard screenshots, and four-colour preview.
7. **Later features:** IMU, local cache, triptych, and blueprints.

Keep one of the three frames on stock until restoration has been proven.

## Community release requirements

The Tesserae Reddit thread about PicPak (606 upvotes) suggests demand for frames that do more than the stock app and that flashing is a major barrier. A public release needs:

- easy installation through an HA app repository and a Docker image with web flasher for non-HA users;
- a reliable recovery route that does not depend on someone pressing a button remotely;
- clear warnings for untested stock versions and hardware revisions;
- beginner-friendly documentation.
