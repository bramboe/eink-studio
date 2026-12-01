# PicPak Builder

Manage PicPak test screens and prepare four-colour e-ink images in Home Assistant or standalone. The app includes a library, drawing and template editors, playlists, rules, software screens and Bluetooth support for the C6 test board. See the [changelog](picpak_builder/CHANGELOG.md) for delivered features and [project status](docs/Project%20status.md) for hardware validation.

## Install in Home Assistant

Add this repository to the app store, install **PicPak Builder** and start it. When prompted, restart Home Assistant to load the bundled integration. Under **Settings → Devices & services → Add integration**, choose **PicPak**. Open the app and choose **Screens → Add screen**.

## Standalone

From `picpak_builder/`, install `app/requirements.txt` in a virtual environment and run `PYTHONPATH=app python -m picpak`. Open http://127.0.0.1:8099. For Docker, publish the container port on loopback with `-p 127.0.0.1:8099:8099`. Standalone has no login. Keep its data directory private. The ICS feed URL and Immich API key are stored there in plaintext.

## Development

[Build plan](docs/Build%20plan.md) · [Product decisions](docs/Decisions.md) · [Contribution and release workflow](CONTRIBUTING.md) · [C6 simulator firmware](firmware/c6_ble_simulator)
