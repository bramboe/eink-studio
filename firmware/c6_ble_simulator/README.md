# ESP32-C6 BLE smoke-test peripheral

This ESP-IDF project exposes the PicPak service UUID `0xFF00` and characteristics
`0xFF01`–`0xFF03`. It accepts reads and writes, logs writes to the serial console,
and answers every write with an echo notification to a client that enabled notifications on that characteristic.

Echo frame: `EC seq char len payload… xor` — `seq` counts up per echo, `char` is `01`–`03` (FF01–FF03), `len` is the echoed payload length (truncated to the ATT MTU), and `xor` is the XOR of all preceding bytes. Home Assistant can run the full check with `picpak.ble_echo_test`.

## V0.5.0 protocol simulator

Writes that start with `0xAA` are handled as PicPak V0.5.0 stock frames (`reference/ble-protocol.md`); anything else is echoed as above.

| Opcode | Characteristic | Behaviour |
|---|---|---|
| `0x01` WRITE | FF01/FF02 | Stage an image (`id`, sequential `idx`, `is_last`, ≤236 bytes per packet) |
| `0x04` MD5 | FF01/FF02 | Compare MD5 of the staged image; on match store it. Reply [sim] `AA 04 id status FF` on FF02 |
| `0x03` READ-REQUEST | FF01/FF02 | Stream the image back as type `0x02` frames (upload layout) on FF02 |
| `0x30` GET STATE | FF01/FF02 | [sim] `AA 30 count displayed busy FF` on FF02 |
| `0x32` DELETE | FF01/FF02 | 6-byte reply on FF01: [sim] `AA 32 id status FF` |
| `0x34` GET-ALL | FF01/FF02 | [sim] `AA 34 bitmap[88] FF`, bit `id-1`, LSB first |
| `0x36` DISPLAY | FF01/FF02 | Simulated full refresh: busy for 3 s (stock ≈18.8 s) |
| `0x38` DISPLAY-STATE | FF01/FF02 | 7 bytes: [sim] `AA 38 id busy present FF` |
| `0x06` NAME | FF01 | [sim] `pkt[2]=1` writes the name; replies with the name |
| `0x07` CONFIG | FF01 | `refresh_time` (u32 LE) and icebox flag at `pkt[7]` |
| `0x08` DEVICE VERSION | FF01 | `cmd 2` → [sim] `AA 08 mv pct hw sw serial FF` on FF02 |
| `0x09` CAPABILITY | FF01 | 14 bytes on FF02: legacy 3, max 500, att 700, flags 0x202 ([sim] field order) |
| `0x10`/`0x11` OTA | FF03 | START/DATA framing; [sim] ACK `AA 1F index status FF` per DATA. **Never writes flash or reboots.** |

Frames shorter than 4 bytes, with a bad tail, or with a type outside the accepted set get a [sim] error frame `AA EE type code(u16 LE) FF` using the reference's parser codes. Images are held in four RAM slots and are lost on reset.

**[sim]** marks layouts the reference does not document. They are this simulator's choice and must be confirmed on a real frame (V0.5.0) before a client relies on them. Current stock firmware (V1.1.x) may differ; see `reference/official-firmware-v1.1.25.md`.

`picpak.ble_protocol_test` in Home Assistant runs the full sequence: capability, device version, upload of the software simulator's current frame, GET-ALL, read-back with byte compare, DISPLAY, a simulated OTA exchange and DELETE.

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
