# A playlist goes on without Wi-Fi

From firmware 0.1.15 a frame knows what comes next in its playlist, and has the images for it. It shows each at its time with the radio off. So a photo frame goes on when the Wi-Fi, the app or Home Assistant is away, and it needs fewer visits. Nothing to switch on.

## How it works

At a visit over Wi-Fi the app gives the frame a list: at most 48 turns, each with a time and the name of an image. The frame fetches the images it does not have yet, for at most 20 seconds per visit; the rest follows at the next one. After a press on the button it fetches nothing extra, because someone is waiting. It keeps up to 100 images, and replaces the oldest it no longer needs.

The app makes the same choices the frame will: the turns of a playlist count from the moment they were due. So both show the same, and the app does not have to ask. At its next visit the frame tells what is on its panel.

The app gives each turn a little late: ten seconds and one percent, at most two minutes. The timer that wakes the frame ends up to about one percent early, and a frame cannot sleep for less than half a minute. So a turn that comes in a few seconds is shown at once, but never before the app has it.

When the app was away, it first works out how far the frame went on by itself, and goes on from there. What the frame did not have yet comes next, also when its time has passed. A frame without a list waited, so there the playlist goes on with the next item.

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

## Frames in a group

Frames that hang side by side and play a playlist together get the same turns, at the same times, each with its own part of the photo. Nothing goes from frame to frame: the app keeps one place in the playlist for all of them, and each frame goes on by its own clock. So the list is the same whenever a frame visits.

- The frames can differ by up to about two minutes, because of the margin above. It is a few seconds when they visited shortly before the change.
- All of them rest in the quiet hours and the night of each. The playlist goes no faster than the frame that checks in least often.
- After a press on one frame, the others still have their old list. They show the next photo at their own time, at their next visit, or when you press their button. From that visit on they have the same times again.
- When the app was away, it goes on from the frame that got farthest.

## Over Bluetooth

A visit over Bluetooth is too slow for a list. The frame says which one it has; if something else comes next by now, the app says so and the frame forgets it.

## On the frame

The images are in the memory for photos, in places of 64 KB next to the last image of the app. Only memory that is empty or was already used for this is touched, so photos of the original program stay. When that program returns, everything is wiped. The name of an image is the start of its SHA-256 checksum, so a damaged or half-finished one is never shown. A test cuts the power at every step of storing one (`firmware/picpak/tests/host_image.c`).

The list is lost when the battery is empty or taken out; the next visit brings it back.

## Tried on a real frame

A group of frames has only been tried on a computer, with two imitated frames. One frame was tried for real on 31 December 2026: firmware 0.1.15, four numbered images, one every five minutes, followed over USB. In three quarters of an hour every image came in the right order, none twice and none left out, also while the app was off for a quarter of an hour. The clock of the frame was 0 to 3 seconds off per sleep of 1 to 5 minutes. Two things were wrong, and are repaired in version 0.1.74 with firmware 0.1.17: five turns came half a minute late, because the frame woke just before them and went to sleep again, and after its quarter of an hour the app took the frame two images back. The repair itself has only been tried on a computer.
