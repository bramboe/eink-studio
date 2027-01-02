# E-Ink Studio

[![Sponsor on GitHub](https://img.shields.io/badge/Sponsor-GitHub-EA4AAA?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/bramboe?frequency=one-time) [![Sponsor bunq.me](https://img.shields.io/badge/Sponsor-bunq.me-2E9AD0)](https://bunq.me/bramboe)

E-Ink Studio turns PicPak e-ink frames (4.2-inch, 400×300, black / white / red / yellow) into smart displays you control from Home Assistant, or from a small standalone web app. It finds frames over Bluetooth, adds them in a few taps, and keeps each one showing the right thing: photos, your agenda, a sensor, the weekly menu, a drawing, or a notice when the front door opens.

Everything lives in one app. There is no separate server, firmware download or HACS integration to install: the Home Assistant integration comes bundled.

## Features

### Screens
- **Add a screen like you add a device in Home Assistant.** A new frame shows itself on Home and Screens with an Add button. Once it is on your Wi-Fi you can also add it with the button of a frame you already have: press once and that frame asks, press again and the new one is added. The app then offers to group the two (not yet tried on real frames). Add screen opens a dialog with every PicPak your Bluetooth proxies can hear, the signal in plain words and the proxy that hears it best.
- **Start from the screen:** a screen without content shows a QR code. Scan it with your phone and choose what it shows.
- **Device info read automatically:** model, hardware, firmware, battery and serial number. The case colour (black, white, blue or red) is taken from the serial number.
- **Smart defaults when you set it up:** the name and Home Assistant area come from the proxy that hears the frame best, and you pick what it shows first, with a preview.
- **Identify:** not sure which frame is which? Identify shows a big number, the colour name and the four panel colours on the frame itself.
- **Groups:** 2 to 4 frames that hang side by side become one group. Choose *Group screens* and press the button on each frame from left to right, or put them in order in the app. Two frames with firmware 0.1.18 can also be [tapped against each other](docs/Tapping%20frames%20together.md); not tried on real frames yet. A photo then goes over all of them. Measure the space between two pictures in millimetres and that part is left out, so lines run on from frame to frame. A playlist runs over the group too: the photos change together, other items are whole on every frame, and a press on one frame is for all of them.
- **Simulated screens** for trying everything without hardware. They behave like a real frame, round button included.
- **Screen profiles:** besides the PicPak 4.2″ there is a simulated XIAO 13.3″ with an E Ink Spectra 6 panel (1600 × 1200, six colours, Wi-Fi, no button). Every item is drawn again for each screen's own panel: templates sharp at its resolution, photos from the whole original (longest side up to 2400).
- **Portrait:** a screen can hang in landscape or portrait (set it when adding the screen, or in its Display tab). In portrait, templates are laid out upright at 3:4; text that the app draws is sized to fit the screen in either orientation. Previews in the app show each item the way that screen shows it.
- **Photo framing:** in a photo's editor, drag the photo to choose what shows and zoom to cut closer, separately for landscape and portrait screens. Centre puts it back.
- **Playlists without Wi-Fi:** a frame with firmware 0.1.15 keeps the next images of its playlist and [shows them by itself](docs/Playlists%20without%20Wi-Fi.md), also when the Wi-Fi is down.
- **A new router or address:** type a new Wi-Fi network once in Settings and every frame with firmware 0.1.15 gets it, sealed. When Home Assistant gets another address, frames [find it again by themselves](docs/New%20address%20or%20Wi-Fi.md) (not yet tried on a real frame).
- **Photos in 16 shades (experimental):** a PicPak on Wi-Fi with firmware 0.1.14 can draw photos with real greys, browns and softer reds instead of only four inks. Off by default, per screen, in its Display tab.
- **Passe-partout:** turn on a mat around a photo in white, black, yellow or red (blue and green with a six-colour screen). Choose the photo's shape (as the photo, square, or a fixed ratio such as 4:5 or 16:9), how large it is, and whether it has an edge line; shape and size are set separately for landscape and portrait screens.
- **Drawings:** draw on a landscape or portrait sheet. Drawings are kept at full size, so the 13.3″ screen gets them sharp; a sheet of the other shape is shown whole, centred on its own background. With a six-colour screen, the drawing palette also has blue and green (four-colour screens show them in black).
- **Activity:** each screen has an Activity tab with what happened on it, newest first: what it showed and why (playlist, rule, button, chosen by hand), check-ins, button presses, changed settings. The last 300 events per screen are kept.
- **On this screen:** select a screen to see what it shows, its playlist, the next change, quiet hours and rules that can interrupt it. Change content, show something now, jump ahead or pause, for each screen on its own.
- **Screen settings:** every setting has one place. The *Display* tab of a screen has its orientation, check-in interval, connection (Wi-Fi with Bluetooth as backup, or Bluetooth only), quiet hours and night mode, with what is known about battery life. The *Button* tab has what a press does.
- **Low battery:** from 20% a frame on Wi-Fi shows a small red battery in the corner of its image, until it is charged. A frame that stays away says so in the app, with when it was last seen and how full its battery was.
- **Removing a screen:** keep its last image, or clear it. A cleared screen gets a blank image at its next check-in and is removed then. Until then, *Keep this screen* undoes it.

### The round button
- Single, double and long press each do what you choose: next item, show status, send an event to Home Assistant, or nothing. *Show status* puts the battery, signal and content of the frame on its panel for about two minutes.
- App-wide defaults, overridable per screen. Turn double press off and a single press acts at once.
- **Child lock:** for a screen in a child's room, with firmware 0.1.16. Holding the button does nothing, so nobody starts setup by accident, and a short press works once a minute. A thin yellow border on the screen shows that it is on. Turn it on or off on the *Button* tab of the screen.
- Presses arrive in Home Assistant as an `eink_studio_button` event and an event entity, ready for automations.

### Library
Content is made from items. Every item is rendered into the panel's four colours, with a live preview. The preview uses the ink colours measured on a real PicPak by [GottZ/open-PicPak](https://github.com/GottZ/open-PicPak) (`documentation/device.md`), and new items are mixed from those inks. In the editor you can compare an item without and with that, and choose the style per item.

| Item | What it shows |
| --- | --- |
| Photo | Any photo, dithered for the panel, with adjustments and an original/panel toggle. Can be split across up to four screens, with a crop of its own for those screens together. |
| Drawing | Draw with a finger, mouse or pen. Tools: pen, line, arrow, shapes, text and eraser. Fullscreen on phones and tablets too. |
| Agenda | Upcoming events from a Home Assistant calendar or a direct ICS feed, recurring events included. |
| Weather | The next hours, the day or the week from a Home Assistant weather service, with storm and hail where they fall, in red when it gets severe. Or the rain of the next two hours per five minutes, from Buienradar (the Netherlands and Belgium), also without Home Assistant. |
| Reminders | Open items from a to-do list, such as the shopping list. |
| Weekly menu | Seven days of meals from a to-do list, a calendar, a note in Obsidian or your own text. |
| Countdown | The nights or days until a date, such as a holiday. |
| Birthdays | Who is next, and the age when the year is known. |
| Waste collection | Which bin goes out, from a calendar, an ICS feed or dates you type, such as *every Tuesday Organic*. The day before it says *Put it out tonight*. |
| Electricity prices | The price through the day with the cheapest hours in a row, from a Home Assistant sensor of Nord Pool, ENTSO-e, EPEX Spot, Frank Energie or Zonneplan. |
| Sensor | A live Home Assistant value with its name and area, red for alerts such as a leak. |
| Room temperatures | How warm it is in every room, on one scale, from Home Assistant. Each room has its own comfort zone in yellow; too warm is red and too cold is black. |
| Notification | A short notice for rules and automations. |
| Text | A note in your own words. |

- **A bin:** a deleted item can come back for 30 days, with its rules and its places in playlists.
- **A copy of your library:** *Settings → Library* saves your items, playlists and rules in one file, to keep or to bring into another E-Ink Studio. Bringing one in only adds.
- **In your language:** the words that items add themselves, such as the days and the weather, can be English or Dutch (*Settings → Language*).
- **Never an empty canvas:** new items open already filled in from your own Home Assistant data, such as your outdoor temperature, first calendar or shopping list. A new install starts with example items and an Examples playlist.
- **Styling:** colours per element from the four panel colours, a choice of bundled open-source typefaces, weight, size and header style. Text always fits: it shrinks, then wraps, then shows "+N more".
- **Live refresh:** items from Home Assistant, calendars and ICS update by themselves. A screen only refreshes when something changed. If a source fails, the last good image stays and the app tries again, first after a minute and then less often; after half an hour a strip on the image says since when it was not updated.
- **Photo sources:** upload from a phone or computer, several at once if you like, import a local folder, pick from Immich, or let an iCloud shared album fill one item that moves on to another photo by itself.
- **Obsidian:** a note in your vault says what a screen shows and how, such as the recipes of the week. See [Data sources](docs/Data%20sources.md#obsidian).

### Playlists
- Rotate items on one or more screens, from every few minutes to once a day.
- Quiet hours, pause and resume, and a Demo that plays a playlist on the screen in the app, e-ink refresh flash included.

### Rules
- **When → Show → Then.** When something happens (a time on the days you choose, a Home Assistant entity changing state, or a number going above or below a limit), show an item on chosen screens for a while or until it changes back, then return to the playlist.
- Each rule reads as a sentence, for example "Front door opens · shows *Front door open* until it closes · on Hallway".
- A rule can watch several lights or sensors: one of them turns on, or all of them are off.
- A rule at a time can last until another time, also past midnight. For waste collection it can follow the dates of the item, so the bin is only on the screen when it has to go out.
- **Messages of your own.** Write what the screen should say, such as "The laundry is done". A rule can wait until something has been so for a while, and its message can stay until someone presses the button; then it leaves every screen. `{name}` and `{value}` fill in what it is about: "Still open: Kitchen window".
- New rules can start from an appliance that is done, something left open too long, a value that is too high, or a chore at a fixed time.
- Rules start with an example rule: in Home Assistant it uses your front door, otherwise a morning agenda. It stays off until you switch it on. *Test now* shows a rule right away.

### Home Assistant
- Runs as a Home Assistant app in the sidebar (ingress), in Home Assistant's look and feel, on desktop, phone and in the companion app.
- Every screen is a device in Home Assistant with what it shows, a picture of its panel and its button. A real frame adds its battery, whether it charges, when it was last seen and when it comes back, for example to get a message on your phone when a battery runs low.
- The bundled `eink_studio` integration also adds actions:
  - `eink_studio.show` puts an item on one or more screens;
  - `eink_studio.notify` shows a message for a while; then the screens go back to what they had;
  - `eink_studio.ble_scan` and `eink_studio.ble_probe` find a PicPak and read it, without changing anything.
- Bluetooth goes through Home Assistant's own Bluetooth stack, so ESPHome Bluetooth proxies extend the range across the house.

### AI control
- Let Claude or another AI app make items, playlists and rules and show them on your screens, through a built-in MCP server. It sees a picture of what it made, so it can correct itself.
- Off until you switch it on in Settings. You then choose what AI may do and on which screens. It can never delete anything, install firmware or change these settings.
- Every AI app gets its own key, which opens nothing else in Home Assistant and can be removed at any time.
- In Home Assistant, Assist can show items and send messages too, with its own switch. See [AI control](docs/AI%20control.md).

## How it works

```
 PicPak frame  ──Bluetooth──▶  HA Bluetooth proxy  ──▶  Home Assistant
                                                          │  eink_studio integration
                                                          ▼
                                                   E-Ink Studio app
                                       library · playlists · rules · renderer
```

1. **Discover.** Home Assistant's Bluetooth scanner and proxies report nearby PicPak frames to the integration.
2. **Add.** Add screen reads the frame (read-only), suggests a name, area and colour, and links it.
3. **Compose.** You build items in the library, put them in playlists and add rules.
4. **Render.** The app renders each item into the frame's exact 400×300, four-colour image.
5. **Deliver.** At each check-in the screen gets its next image. Button presses come back as events.
6. **Firmware (experimental).** Stock frames work over Bluetooth. With the [E-Ink Studio firmware](firmware/picpak/README.md) a frame fetches its images over Wi-Fi by itself, with [Bluetooth as a backup](docs/Bluetooth%20check-in.md) or as its only way from firmware 0.1.6 (not yet tried on a real frame); it gets its network from Add screen, [encrypted over Bluetooth](docs/Setup%20protocol.md). It starts on a real frame, but the setup has not been tried there yet. The next stage is installing it from the app, always with a verified backup of the frame first and a one-click restore of the stock firmware.

## Install in Home Assistant

1. Add `https://github.com/bramboe/eink-studio` as a repository in the app store.
2. Install **E-Ink Studio** and start it.
3. When asked, restart Home Assistant to load the bundled integration.
4. Under **Settings → Devices & services → Add integration**, choose **E-Ink Studio**.
5. Open **E-Ink Studio** in the sidebar and choose **Screens → Add screen**.

## Standalone

From `eink_studio/`, install `app/requirements.txt` in a virtual environment and run:

```bash
PYTHONPATH=app python -m eink_studio
```

Open http://127.0.0.1:8099. With Docker, publish the port on loopback only: `-p 127.0.0.1:8099:8099`. Frames on Wi-Fi need a second port that the network can reach: `-p 8766:8766`.

Standalone mode has no login and no Home Assistant data, so items that need Home Assistant are hidden. Keep its data directory private: the ICS feed URL, the Immich API key and the links of iCloud albums are stored there.

## Development

- [Contribution and release workflow](CONTRIBUTING.md)
- [Product decisions](docs/Decisions.md) · [Build plan](docs/Build%20plan.md) · [Project status](docs/Project%20status.md)
- [Changelog](eink_studio/CHANGELOG.md)
- [C6 test-board firmware](firmware/c6_ble_simulator): an ESP32-C6 that speaks the PicPak Bluetooth protocol, for development without a frame.

## License

[AGPL-3.0](LICENSE)
