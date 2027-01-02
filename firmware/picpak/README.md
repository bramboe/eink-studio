# E-Ink Studio firmware for PicPak

The frame fetches its images from E-Ink Studio over Wi-Fi, or [over Bluetooth](../../docs/Bluetooth%20check-in.md) through Home Assistant, sleeps in between and reports its button and battery. It is set up from the app; it has no web page, cloud or account of its own.

**Experimental.** It starts, draws its screen, reads its battery and connects to Wi-Fi and the app on one real frame; the button and battery life are not tried there yet. Install it from the app: Add screen, choose a frame with stock firmware, *Install firmware*. Over Bluetooth it goes next to the original program, which stays on the frame. Over USB it replaces everything, after a full backup. Never erase the whole flash: it holds data that is unique to each frame.

After a change here, raise `FW_VERSION` in `main/defaults.h`, build, and run `python tools/bundle.py` (Python 3.12) to sign the build and put it into the app. Frames take updates over Wi-Fi only when they are signed with the maker's key (`tools/signing.py`). That key is never in this repository, so keep a copy of it somewhere safe: without it, every frame needs one installation by hand. That happened before 0.1.13, so older versions do not take 0.1.13 over Wi-Fi. If you build your own version, make your own key and put its public half in `UPDATE_KEY`.

To put a backup back by hand, write the first part without flash options: `--flash-size` would change the start of the original firmware.

## Button

| Press | What happens |
|---|---|
| Short | The single press set for this screen in the app. The frame waits about a second for another press, unless the double press is off |
| Twice | The double press set for this screen in the app. Press twice, or press again when the light has flashed |
| About 5 seconds | The long press set for this screen in the app; also tries again when the battery was empty |
| 10 seconds | Set up again, for example for another network |
| 20 seconds | Back to the original program, if this firmware was installed over Bluetooth. The light stops blinking and stays on |

From 0.1.17, three quick blinks after a press mean that it did not reach the app. The frame does not send it again later: press once more when the app is back.

With the *child lock* on, from 0.1.16 (`main/child_lock.h`), holding does nothing and the light stays off. A short press works once a minute; the others cost no radio and no refresh. The app turns the lock on and off at a visit, and then draws a thin yellow border on the image. Holding works again on a computer (USB), after a day without the app, and after a restart until the next visit. **This has not been on a real frame yet.**

## On a computer

Put a data cable in and the frame shows *Connected to a computer* within half a minute, with its battery, firmware and how to open the setup. The motion sensor wakes it; if it did not notice, press the button once. The own image returns when you unplug, press the button, or after five minutes, also without the app. A frame that is moved for a long time without a computer stops feeling for a while, to spare the battery; a press ends that. On a plain charger it shows *Charging* and then *Fully charged*, also without the app; the button brings the own image back.

## Tapped against another frame

From 0.1.18 a frame that is picked up also listens for a knock (`main/knock.h`), when there is another frame in the app. Tap two against each other while *Group screens* is open and the app [proposes them as a group](../../docs/Tapping%20frames%20together.md). The light flashes when a knock was felt. Any knock can cost a visit to the app, so after three in vain the frame stops telling for a while; a press ends that. **This has not been on a real frame yet.**

## What is on the panel

At every visit the frame tells the app what is on its panel, from firmware 0.1.13: the image it has, or one of its own screens, such as *Charging*, with the value on it. The app keeps or draws that picture itself, so the frame sends no image and it costs next to nothing. *Save as PNG* on the page of the screen saves it. The report is about the moment of the visit: a new image is drawn after it and counts as sent until the next one. The setup code is never in the report, so it is missing from that picture.

## Without the app

From 0.1.15 a frame gets the next turns of its playlist in advance (`main/plan_core.h`), with their images (`main/ahead.c`), and [shows them by itself](../../docs/Playlists%20without%20Wi-Fi.md) with the radio off.

From 0.1.17, an image in four inks gets a small cross in a circle in its corner when every visit failed for a day (`main/away.h`), so you see that it may be out of date. That costs one refresh, and one more to take it away when the app is back. A photo in 16 shades is left as it is. **This has not been on a real frame yet.**

## When something goes wrong

From 0.1.15 a frame knows a second network and a second address for the app, for when the first ones [change](../../docs/New%20address%20or%20Wi-Fi.md). It tells the app when it restarted by itself: why, and what it was doing (`main/crash_core.h`). After two such restarts in a row it rests for ten minutes, later for an hour and then six; a press tries at once. A frame that is still awake after seven minutes starts again.

## Photos in 16 shades

From 0.1.14 a frame can draw photos in 16 shades: the panel's own refresh, then three short passes with pulses of our own ([how and why](../../docs/Photo%20mode%20with%2016%20shades.md)). It is off until you choose it in the app. The frame does it only on a panel with the same number as the one it was tried on, and with at least 40% battery; after a failure four inks come first, and after three in a row it stops. **This version has not drawn on a real frame yet.**

The pulses are in `main/photo16_tables.h`, made by `tools/make_photo_tables.py`. Never change them by hand: a wrong pulse can damage a panel for good.

## Build and test

```bash
pio run -e picpak
```

`tools/make_screens.py` prepares the frame's own screens; the app has the code that draws them, in `render/frame_screens.py`. `tests/build_host.sh OUT` builds the encryption, the order of Wi-Fi and Bluetooth, a new network, restarts, the child lock, the mark on an old image, the images it keeps, the next turns of a playlist, what counts as a knock, reading the motion sensor, photos in 16 shades and the screens for a computer, and `tests/check_host.py OUT/host_frame` runs the app's side against it.

## Origin and licence

AGPL-3.0-or-later, like the rest of this repository. The hardware side (panel driver and waveforms, battery, power, Wi-Fi, partition table) comes from the PicPak firmware by [varanu5](https://github.com/varanu5/picpak-tesserae-client), version 0.9.17, AGPL-3.0, with changes. That the motion sensor can wake a PicPak, and on which pins, comes from [picpak-semiotic](https://github.com/kohlhofer/picpak-semiotic) by Alexander Kohlhofer, AGPL-3.0; the code here is our own. Drawing in short passes after a normal refresh comes from [PAPERBOI](https://github.com/tjp/paperboi) by Janos P Toth, MIT, and the layout of the pulse tables from [E-paper LUT research](https://github.com/jonasniesner/epaper-lut-research) by Jonas Niesner, MIT; the pulses are our own. The setup, the screens, the conversation with the app and the wake cycle were written for E-Ink Studio.
