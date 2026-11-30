# GitHub findings — 30 November 2026

This note summarizes repositories and discussions relevant to PicPak Builder. Repository findings do not prove that every hardware revision behaves identically; results from an individual frame must be verified on that unit.

## varanu5 firmware

- The [picpak-tesserae-client repository](https://github.com/varanu5/picpak-tesserae-client) lists release **v0.9.16**, published on 28 November 2026. Its changelog describes Bluetooth maintenance pairing with a one-time code. The client also supports Local REST, cloud/relay, MQTT, and manual Bluetooth photo mode.
- The repository documents a layout newer than the earlier discussion of one 2 MiB factory slot: two 4 MiB app slots, a 64 KiB diagnostics partition, and about 7.8125 MiB for photos. Its NVS partition is described as `0x6000`.
- [Issue #6 on signed OTA](https://github.com/varanu5/picpak-tesserae-client/issues/6) describes an older layout and is a proposal/discussion, not evidence of the current layout or an implemented signed-OTA route. The precise firmware image size is not established by a release artifact measurement; measure the actual image before drawing conclusions.
- Project documentation describes OTA downloads as not yet implemented. Builder must not assume Tesserae firmware can be installed on a stock frame through OTA.

## Backup and flash recovery

The repository documents a full stock backup through `esptool`, not the browser flasher: two reads of the 16 MiB flash with `--no-stub` and no reset, followed by SHA-256 comparison. Each read may take about 1.5–2 hours. The documentation warns against `erase_flash`.

The repository reports a restore test on one device with hardware revision v0.0.1 and stock firmware 1.1.11; Secure Boot and flash-encryption fuses were unset on that unit. This is useful evidence, not a compatibility guarantee for our frames or other revisions. Keep two backup concepts separate:

1. **Full raw flash dump:** recovery anchor before changing bootloader, partition table, or firmware.
2. **Per-device NVS backup keyed by MAC:** device-specific configuration preserved by the stage-1/firmware workflow.

The project status previously mentioned only NVS; the build plan also requires a verified full dump before flashing. They are not substitutes. The device workflow must handle both explicitly when frames are available.

## BLE and Home Assistant

The [picpak-ha changelog](https://github.com/PofMagicfingers/picpak-ha/blob/main/CHANGELOG.md) describes BLE bonding/SMP issues and a maintenance mode where the device must be put into pairing mode for each BLE operation. Its implementation uses Home Assistant's BLE scanner cache. Running an independent Bleak scan may conflict with HA's Bluetooth central scanner.

For Builder: route discovery through Home Assistant, use scanner observations including advertising-only devices and Bluetooth proxies, and make pairing/maintenance an explicit user action. Do not assume persistent BLE bonding or a continuous connection.

## Colour and waveform experiments

[Issue #10](https://github.com/varanu5/picpak-tesserae-client/issues/10) discusses custom waveforms as an experimental way to obtain additional colours. Results are described as unstable or inconsistent, with ghosting as a concern. Keep custom waveforms out of the first reliable renderer and user promise. The current implementation targets the measured BWRY panel.

## Build-plan implications

- Keep initial frame firmware within the stock partition table if measurements show it is feasible. Do not install the Tesserae layout over BLE without an explicit partition-table procedure.
- Treat the current repository README as the primary source for the latest layout; mark the older issue as historical context.
- Make full flash backup and NVS backup separate steps in the design, storage, and recovery procedure.
- Base the first BLE layer on HA scanner data and a temporary maintenance mode; test with the simulator, then validate each hardware revision.
- Keep the first renderer on BWRY; defer custom waveforms until repeatable measurements exist.

## Sources

- [varanu5/picpak-tesserae-client README](https://github.com/varanu5/picpak-tesserae-client)
- [varanu5/picpak-tesserae-client changelog](https://github.com/varanu5/picpak-tesserae-client/blob/main/CHANGELOG.md)
- [Issue #1: backup/restore](https://github.com/varanu5/picpak-tesserae-client/issues/1)
- [Issue #6: signed OTA](https://github.com/varanu5/picpak-tesserae-client/issues/6)
- [Issue #10: custom waveforms](https://github.com/varanu5/picpak-tesserae-client/issues/10)
- [PofMagicfingers/picpak-ha changelog](https://github.com/PofMagicfingers/picpak-ha/blob/main/CHANGELOG.md)
