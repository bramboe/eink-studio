# E-Ink Studio firmware for PicPak

The frame fetches its images from E-Ink Studio over Wi-Fi, sleeps in between and reports its button and battery. It is set up from the app; it has no web page, cloud or account of its own.

**Experimental.** It starts, draws its screen and reads its battery on one real frame; Wi-Fi setup, the button and battery life are not tried there yet. Make and verify a full backup first. Never erase the whole flash: it holds data that is unique to each frame.

## Button

| Press | What happens |
|---|---|
| Short | The single press set for this screen in the app |
| About 5 seconds | The long press set for this screen in the app; also tries again when the battery was empty |
| 10 seconds | Set up again, for example for another network |

## Build and test

```bash
pio run -e picpak
```

`tools/make_screens.py` draws the frame's own screens. `tests/build_host.sh OUT` builds the encryption and the screens for a computer, and `tests/check_host.py OUT/host_frame` runs the app's side against it.

## Origin and licence

AGPL-3.0-or-later, like the rest of this repository. The hardware side (panel driver and waveforms, battery, power, Wi-Fi, partition table) comes from the PicPak firmware by [varanu5](https://github.com/varanu5/picpak-tesserae-client), version 0.9.17, AGPL-3.0, with changes. The setup, the screens, the conversation with the app and the wake cycle were written for E-Ink Studio.
