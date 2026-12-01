# PicPak Builder

An AGPL-3.0 open-source project for detecting, flashing, using, and restoring PicPak e-ink frames (4.2-inch BWRY, ESP32-C3) from Home Assistant or as a standalone application. The goal is for users to install PicPak Builder only.

**Current status — version 0.0.51 (1 December 2026):** PicPak Builder includes a FastAPI core, Home Assistant app, standalone Docker image, BWRY renderer, photo and flat-graphics layouts, and four software simulator screens. The mobile-responsive Screens and Rules workspace supports a shared content library, screen assignment, split-photo preview, independently advancing playlists, quiet hours, temporary rules, testing, and restoration of previous assignments. Home Assistant calendar, to-do, and sensor items can refresh on a schedule; direct ICS feeds, local photo folders, and Immich remain supported. The integration provides per-screen status entities, `picpak.show`, `picpak.notify`, and BLE diagnostic actions. The simulator management release passes 77 unit/API tests. Home Assistant OS app installation and BLE communication through an ESPHome Bluetooth proxy were validated; the C6 simulator completed notification echo and V0.5.0 protocol round trips. Compatibility with the current stock PicPak firmware, physical frame output, and flash/restore remain unvalidated.

After installing the Home Assistant app and restarting Home Assistant once, add **PicPak** through **Settings → Devices & services → Add integration**. The integration defaults to the app’s actual internal Supervisor hostname. For standalone local development, the API is available at `http://127.0.0.1:8099`.

The app copies the custom integration into the Home Assistant configuration directory by default (`install_integration: true`). After the restart, add the integration through the Home Assistant UI.

## Local development

```sh
cd picpak_builder
python3 -m venv .venv
. .venv/bin/activate
pip install -r app/requirements-dev.txt
python -m unittest discover -s tests -v
PYTHONPATH=app python -m picpak --host 127.0.0.1 --port 8099
```

Then open `http://127.0.0.1:8099`. Build the standalone container with `docker build -t picpak-builder picpak_builder`.

Home Assistant services:

- `picpak.show` with `design_id` and optional `target_device_ids`: show a saved item on the selected screens (all screens by default).
- `picpak.notify` with `message`, optional `title`, and optional `target_device_ids`: create and show a notification item (all screens by default).
- `picpak.ble_read` with `address` and optional `characteristic` (default `FF01`): read bytes over Home Assistant Bluetooth; the result is written to the HA log.
- `picpak.ble_write` with `address`, `value_hex`, optional `characteristic` (default `FF01`), and `response`: write raw test bytes over Home Assistant Bluetooth.

Screens are software simulators. The `picpak.ble_echo_test` and `picpak.ble_protocol_test` actions exercise the C6 simulator over Home Assistant Bluetooth. The protocol simulator is limited to the documented V0.5.0 behavior and does not establish compatibility with current stock PicPak firmware.

## Repository contents

- `Review brief.md`: brief for an independent technical review.
- `docs/PicPak Builder.md`: product design, user workflow, and architecture.
- `docs/Build plan.md`: milestones, current progress, risks, and test plan.
- `docs/Project status.md`: delivered work and remaining validation.
- Other `docs/` files: data-source behavior, research findings, and licensing guidance.
- `reference/`: unchanged copies from open-PicPak (MPL-2.0); see `reference/SOURCE.txt`.
- `picpak_builder/`: Home Assistant app, standalone application, integration, tests, and ESP32-C6 BLE simulator.

The project documentation is maintained in English. The Home Assistant integration includes English localization.

## Sources

- open-PicPak: https://github.com/faultoverload/open-PicPak (original: https://github.com/GottZ/open-PicPak)
- picpak-tesserae-client (varanu5): https://github.com/varanu5/picpak-tesserae-client
- PicPak BLE protocol gist (andycopley): https://gist.github.com/andycopley/a44654da2ef9cb0da0ceaa8711afcade
- picpak-ha: https://github.com/PofMagicfingers/picpak-ha
- picpak-ble (akx): https://github.com/akx/picpak-ble
- Tesserae: https://docs.tesserae.ink
