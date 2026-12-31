# A playlist goes on without Wi-Fi

From firmware 0.1.15 a frame knows what comes next in its playlist, and has the images for it. It shows each at its time with the radio off. So a photo frame goes on when the Wi-Fi, the app or Home Assistant is away, and it needs fewer visits. Nothing to switch on. Not yet tried on a real frame.

## How it works

At a visit over Wi-Fi the app gives the frame a list: at most 48 turns, each with a time and the name of an image. The frame fetches the images it does not have yet, for at most 20 seconds per visit; the rest follows at the next one. After a press on the button it fetches nothing extra, because someone is waiting. It keeps up to 100 images, and replaces the oldest it no longer needs.

The app makes the same choices the frame will: the turns of a playlist count from the moment they were due. So both show the same, and the app does not have to ask. At its next visit the frame tells what is on its panel.

## Where the list ends

| What comes | What happens |
|---|---|
| An item with live content, a combination, an album or a date | The frame visits when its turn comes |
| A rule with a time | The list ends there; the frame visits |
| A rule on a lamp, door or sensor | The frame keeps its check-in interval, because nobody knows when it comes |
| Quiet hours, or the night of the frame | Left out |
| More than 48 turns | A visit brings the next ones |

When the list has only such items, and no hours, night or time rules play a part, it starts again when the app stays away. Otherwise the last image stays.

When nothing else can change the screen, the frame leaves out every other visit. A change you make in the app then takes up to two check-in intervals to show. A press on the button always visits at once.

A playlist that goes faster than the check-in interval does not refresh the panel more often than that, with or without this.

## Over Bluetooth

A visit over Bluetooth is too slow for a list. The frame says which one it has; if something else comes next by now, the app says so and the frame forgets it.

## On the frame

The images are in the memory for photos, in places of 64 KB next to the last image of the app. Only memory that is empty or was already used for this is touched, so photos of the original program stay. When that program returns, everything is wiped. The name of an image is the start of its SHA-256 checksum, so a damaged or half-finished one is never shown. A test cuts the power at every step of storing one (`firmware/picpak/tests/host_image.c`).

The list is lost when the battery is empty or taken out; the next visit brings it back.
