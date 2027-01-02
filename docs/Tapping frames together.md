# Tapping two frames against each other

From firmware 0.1.18 two frames that hang side by side can tell the app that they belong together: open *Group screens*, take both in your hands and tap them gently against each other, twice. The app proposes the two, and you say which one hangs on the left, by pressing its button or in the app. Frames with older firmware are still added with their button.

**This has not been tried on real frames yet.** The limits below come from arithmetic and the sensor's data sheet. The [test at the end](#try-it-with-two-real-frames) is there to correct them.

## How it works

1. You pick the frames up. The motion sensor wakes them, as it already did to notice a computer.
2. Each frame now measures 833 times a second instead of 26, with the radio off, for as long as you hold it.
3. Both feel the tap at the same moment. Their light flashes, and each makes one visit to the app.
4. Each frame tells how long ago the tap was, because one of them may need seconds longer to get through. The app puts two taps together when they were at most two seconds apart.

A frame listens only when the app said that there is another frame. Whether the window is open it cannot know without asking, so a tap costs a visit. After three in vain it stops asking; every eight hours gives one back, and a press on the button or a tap the app was waiting for gives back all three.

## What the sensor can tell apart

It is an LSM6DS3TR-C. What differs is how much the force changes within 2.4 ms. From 750 mg the frame takes it for a knock.

| What happens | Taken for a knock? |
|---|---|
| Two frames tapped against each other | Yes |
| A frame put on a table or hung on its nail | Yes: to the sensor that is the same |
| Picked up, turned, carried | No: a hand needs about a tenth of a second for what a knock does in two measurements |
| Shaken hard | No: about 190 mg |
| A door that slams near a frame on the wall | No, as far as an estimate goes: the wall moves, but much less. No measurements of this were found |
| Jolts that go on for more than three seconds, as in a bag | No |

So one frame cannot know that it was tapped against another one. Two frames that feel it at the same moment nearly can, and the person decides. Left and right it cannot tell at all, because nobody says how the frames were held.

## What it costs

| | Sensor |
|---|---|
| Asleep, as before | 14 µA, 26 measurements a second. Most knocks fall between two of them |
| Listening | 150 µA, for 3 to 45 seconds after the frame was picked up. Next to the chip that is awake then, this is nothing |
| Listening all the time | 3.3 mAh a day more, so it is not done |

These figures are from the data sheet. The limits on how long moving keeps a frame awake are the same as before: 45 seconds at a time and two minutes in all, and then it stops feeling for a while. A press on the button ends that.

## What the frame tells

| Field | Meaning |
|---|---|
| `knock_ms`, `knock_mg` | How long ago the knock was, and how hard. In the address of the request for an image, or else in the report. Over Bluetooth it is added when the connection is there |
| `knock` | This version can feel one. Left out of a short report |
| `jolt_mg` | The strongest jolt since the visit before, also when it was no knock |

The app answers with `config.knock`, whether to listen, and with `grouping` while the window is open.

## Try it with two real frames

Both frames need firmware 0.1.18 and then one visit to the app each: press the button on both.

1. Open *Group screens*. The first line should say that you can tap two frames against each other. If it only mentions the button, one of the frames did not check in with the new firmware yet.
2. Take a frame in each hand, wait two seconds, and tap the long sides gently against each other, twice. About a second later the light of both should flash.
3. Wait, up to half a minute. The window should say *… and … were tapped together. Which one hangs on the left?*
4. Press the button on the left one. Both should appear in the right order. Choose *Save*.

Then the other way round: what should **not** look like a tap. Keep the window open, do each of these with one frame, and wait ten seconds in between. The light should stay off.

5. Pick it up and put it back in your other hand, without bumping it.
6. Walk around with it.
7. Hang it up, wait a minute, and slam a door near it.
8. Put it on a table. Here the light may flash: that is a knock too. The window then says that it waits for the other frame, and proposes nothing.

When something goes differently, the log of the app has the numbers. *Felt a knock … of … mg* is how hard a tap was; *the strongest jolt was … mg* also comes when the frame did not take it for one. A tap below 750, or anything in steps 5 to 7 that comes near it, means that the limit in `firmware/picpak/main/knock.h` has to change.
