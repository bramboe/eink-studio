# Mitigating brownouts during transmission

29 November 2026

A brownout is a power-delivery problem. The supply cannot provide the short current peak during radio transmission, voltage drops, and the chip resets. Limiting transmit power (11–14 dBm) may keep the peak low enough, but physical measurements are required.

## Hardware options

1. **Add a buffer capacitor on the 3.3 V rail near the ESP32-C3.** A low-ESR polymer or tantalum capacitor around 100–470 µF, plus a 10 µF ceramic capacitor, may supply the transient. The enclosure is only about 6 mm thick, so available space must be checked after opening a frame.
2. **Check the regulator.** A weak LDO or large dropout can make the issue worse as the battery discharges. Identify the installed regulator before considering a replacement with lower dropout and greater current capacity; `device.md` does not identify it.
3. **Check the battery and protection circuit.** High internal resistance or a narrow PCB trace could also cause the voltage drop.

These changes apply only to frames that are physically modified. A community release cannot assume that users will solder, so firmware mitigation is still needed.

## Firmware options

- Use adaptive transmit power, initially 11–14 dBm, before the first connection attempt.
- Reconnect quickly by caching the access-point BSSID and channel and using a static IP, reducing repeated connection spikes.
- Consider disabling 802.11b. ESP32 802.11b transmissions may use more power than g/n; allowing only g/n could reduce the peak. This is a hypothesis to test.
- Never transmit during a display refresh. Finish network activity first; a refresh takes about 18.8 seconds.
- Place the frame closer to an access point to reduce required transmit power.

## Measure before deciding

Measurements in `reference/device.md` were taken over USB at weak signal (RSSI ≈ −78 dBm). Battery operation near an access point has not been measured and may behave differently. On frame 1:

- [ ] On battery, near the access point, test 11, 14, 17, and 20 dBm; record resets (reset reason 9).
- [ ] Use a logic analyzer or oscilloscope to measure the 3.3 V rail dip.
- [ ] Decide whether a capacitor is required or software mitigation is sufficient.

Source: [open-PicPak `device.md`, §11 Radio, power & brownout](../reference/device.md).
