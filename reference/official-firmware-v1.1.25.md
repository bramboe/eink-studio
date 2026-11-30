# PicPak — Official Firmware V1.1.25 Inspection

Inspected 30 November 2026. This note records a static, read-only inspection of
the official `PicPak_V1.1.25-prod_ota.bin` image. It does not include the firmware
binary, device identifiers, or credentials.

## Sources and method

- Official flasher: <https://flash.picpak.tech/>
- Public firmware manifest used by the flasher:
  <https://admin-api.picpak.org/v1/firmware/public/manifest?limit=100>
- Firmware CDN path:
  <https://cdn.picpak.org/firmware/e6c040a1e9344b8bacf701241fc1b42c/PicPak_V1.1.25-prod_ota.bin>
- The downloaded image's SHA-256 matched the checksum published in the manifest.
- `esptool image_info` parsed the image header and app descriptor. Printable strings
  and route literals were extracted locally. No device was connected, flashed, or
  queried during this inspection.

## Confirmed image metadata

| Field | Observation |
|---|---|
| Release | V1.1.25, marked recommended in the public manifest |
| Image type | ESP application/OTA image, not a complete flash dump |
| Target | ESP32-C3, chip ID 5 |
| Image size | 1,242,736 bytes |
| Project | PicPak |
| Build | 12 November 2026, 16:46:23 |
| SDK | ESP-IDF v5.5-1-g6db2b696 |
| Image checks | ESP image checksum and validation hash both pass |

The image header's flash-size field is not a measurement of the frame's physical
flash chip or its complete partition layout.

## Signature block

The image ends directly after the one-byte checksum and the 32-byte SHA-256
validation hash (segments end at 0x12F644; file size 0x12F670). There is no
Secure Boot v2 signature block appended. The production OTA image is therefore
unsigned, which strongly suggests that hardware Secure Boot is disabled on
production frames (a signed-only bootloader would refuse it). `Secure version`
is 0. Confirm with `espefuse summary` on a physical frame; an application-level
check on BLE OTA payloads would still have to be ruled out by the M5 hello-world
test.

## What is newly visible in V1.1.25

These are literals embedded in the image; their presence alone does not prove that
every code path is used on every device.

- The binary contains Wi-Fi and cloud-related markers such as `wifi_enabled`,
  `cloud_sync_enabled`, `saved_wifi_autoconnect`, `wifi_post_connect`,
  `ble_connect`, `ble_reconnect`, `ble_takeover`, `net_ota`, and `ble_ota`.
- It contains the service hosts `https://device.picpak.org` and
  `https://picpak-device-api.autoheart.cc`, plus a private-network development
  endpoint. The development endpoint's purpose and whether it is active are
  unknown; it is not reproduced here.
- It contains a `PicPak-DeviceAPI/1.1` user-agent and these API route strings:

  ```text
  /v1/auth/token
  /v1/auth/refresh
  /v1/devices/activate/challenge
  /v1/devices/activate
  /v1/devices/config
  /v1/devices/config/sync
  /v1/devices/config/applied
  /v1/devices/firmware/check
  /v1/devices/firmware/result
  /v1/devices/images/sync-digest
  /v1/devices/images/presign
  /v1/devices/images/confirm
  /v1/devices/images/sync
  /v1/devices/album-items
  /v1/devices/album-items/ack
  /v1/devices/profile
  /v1/devices/status
  /v1/devices/subscription
  /v1/devices/subscription/applied
  /v1/devices/time-sync
  ```

- Nearby literals describe image download/upload preparation, pre-signed object
  storage uploads, digest-based sync, image IDs and slots, firmware version checks,
  update results, battery percentage/voltage, Wi-Fi state, and subscription state.

## Implications for PicPak Builder

1. The existing `reference/ble-protocol.md` describes V0.5.0. Its detailed GATT
   UUIDs, command framing, image protocol, and BLE OTA behavior must not be assumed
   to apply unchanged to V1.1.25.
2. V1.1.25 appears to add or use a device-side Wi-Fi/cloud path alongside BLE. This
   differs from the V0.5.0 finding that the phone is the cloud gateway and stock
   firmware is BLE-only. Static string evidence supports the change in architecture;
   actual feature enablement and protocol flow remain unverified.
3. The image pipeline references `epd_400x300_1bpp_raw`. This is a format label in
   the firmware, not enough evidence to conclude that V1.1.25 changed the panel's
   four-color image representation. Confirm the payload layout before changing the
   Builder renderer.
4. The public flasher describes writing an OTA application image. It should not be
   treated as a factory image or a full-device backup. The flasher's OTA behavior
   and protection of photos/partitions were reported by its UI, not verified by
   flashing a device in this analysis.
5. The C6 simulator's FF00/FF01 smoke test only demonstrates that the simulator
   advertises and accepts those test GATT operations. It does not verify V1.1.25
   compatibility.

## Still unknown

- Whether V1.1.25 exposes the same BLE service UUIDs and command protocol as V0.5.0.
- Whether Wi-Fi and cloud sync are enabled in the user's unit, and which exact
  requests are made during normal operation.
- The request/response schemas, authentication construction, activation flow,
  firmware download validation, and image object format.
- Whether the private-network endpoint is a dead development string or used in a
  particular build configuration.
- Whether image storage, flash partitions, and NVS layout changed from V0.5.0.

A deeper answer needs a disassembler-capable ESP32-C3 firmware workflow or a
controlled capture from an owned device. The available Binwalk inspection provider
was unavailable on this host because it requires Linux and an explicitly configured
Binwalk executable. This inspection therefore stops at image metadata and static
string evidence; it does not claim decompiled or runtime behavior.
