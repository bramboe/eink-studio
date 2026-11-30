# ESP32-C6 BLE smoke-test peripheral

This ESP-IDF project exposes the PicPak service UUID `0xFF00` and characteristics
`0xFF01`–`0xFF03`. It accepts reads and writes, logs writes to the serial console,
and answers every write with an echo notification to a client that enabled notifications on that characteristic.

Echo frame: `EC seq char len payload… xor` — `seq` counts up per echo, `char` is `01`–`03` (FF01–FF03), `len` is the echoed payload length (truncated to the ATT MTU), and `xor` is the XOR of all preceding bytes. Home Assistant can run the full check with `picpak.ble_echo_test`.

This is only a GATT transport smoke test. It does **not** implement PicPak image
storage, image display, battery reporting, device-info responses, or OTA. It is not
compatible with the real PicPak application as a working frame.

## Build and flash

Requires the Espressif ESP-IDF toolchain (the project targets ESP-IDF 5.5 or newer).
The ESP32-C6 test board was erased and flashed with this simulator. Its previous
flash contents were not backed up. The current smoke test has confirmed iPhone discovery, connection,
and characteristic read/write; notification echo still needs explicit verification.

```sh
cd picpak_builder/firmware/c6_ble_simulator
idf.py set-target esp32c6
idf.py build
idf.py -p PORT flash monitor
```

Find the board in a BLE scanner by the name `PICPAK-C6-SIM`, connect, discover
service `0000FF00-0000-1000-8000-00805F9B34FB`, and test a write plus notification on
one of the three characteristics. Replace `PORT` with the serial port that responds
to `python -m esptool --chip esp32c6 -p PORT chip_id`.

## Scope and safety

The simulator never starts an OTA session, processes firmware blocks, writes raw
flash, or changes radio settings. A future hardware-test image can add the protocol
handlers after the GATT link has been verified.
