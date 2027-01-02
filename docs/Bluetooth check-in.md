# Checking in over Bluetooth

A frame with E-Ink Studio firmware normally fetches its image over Wi-Fi. From firmware 0.1.6 it can also do that over Bluetooth: as a backup when Wi-Fi fails, or as its only way when that is chosen for the screen. Not yet tried on a real frame; how long it takes and what it costs in battery are unmeasured.

## What happens

1. The frame wakes up and advertises for at most 12 seconds.
2. Home Assistant hears it, directly or through a Bluetooth proxy, and connects if the address belongs to a screen in the app.
3. The frame hands over its report; the app answers with its wishes and, if there is something new, the image.
4. The frame turns Bluetooth off, draws the image and sleeps. The radio and the panel are never on together.

If the connection is lost, the frame can be reached again until 30 seconds after it started. After 45 seconds it stops in any case.

## Which way first

| Choice in the app | Order |
|---|---|
| Wi-Fi, with Bluetooth as backup | Wi-Fi, then Bluetooth. After three visits without Wi-Fi: Bluetooth first, and Wi-Fi first again once in eight wakes |
| Bluetooth only | Bluetooth. After three visits in vain also Wi-Fi, because otherwise the frame could never hear that the choice changed |

The first visit after setup and the first after an update always go over Wi-Fi: that is where the key comes from, and an update must prove that it can fetch the next one. Firmware goes only over Wi-Fi. If that fails, the frame says so at its next visit over Bluetooth.

## Messages

Service `8f3be200-6c1e-4d52-9a07-e1c55f2d10a0`, with `…e201` to read from and `…e202` to write to (with response). The advertisement carries four random bytes, because Home Assistant ignores one that did not change.

| Step | Who | Contents |
|---|---|---|
| 1 | frame | `EB`, version 1, its address (6 bytes), a random number (16 bytes) |
| 2 | app | a random number (16 bytes) |
| 3 | frame | sealed: its report as JSON, at most 460 bytes |
| 4 | app | 4 bytes with the length, then sealed: 2 bytes with the length of the JSON, the JSON, and 30,000 bytes of image or nothing |
| 5 | frame | `01` accepted, `00` refused |

The report says what is on the panel: `etag` for an image from the app, or `screen` for one of the frame's own, with the `value` on it and `stays` when a new image will not replace it yet. Over Wi-Fi it is the same.

From 0.1.15 it also says which network it uses and has in reserve, which [turns of the playlist](Playlists%20without%20Wi-Fi.md) it has (`ahead`), and whether it restarted by itself (`crash`). When all of that does not fit, it leaves out what can wait for a visit over Wi-Fi.

From 0.1.18 it tells of a [knock](Tapping%20frames%20together.md), with `knock_ms` for how long ago it was. That is filled in after step 2, because being connected to can take seconds.

Integers are big-endian. Only after step 5 does the app count the image as shown.

## Security

- Frame and app both know the SHA-256 of the key the frame got when it was added. From that and the two random numbers, HKDF-SHA256 (info `eink-studio bluetooth 1` and the address) makes two AES-256-GCM keys, one for each direction. Each key seals exactly one message, so the nonce is always zero.
- Home Assistant and the proxies carry packets they cannot read or change. A recorded packet is worthless in another visit.
- Anyone near may connect, but gets nothing except a sealed report, and cannot put an image on the frame.
- A stranger that pretends to be the frame learns nothing, but can keep a visit from happening.
- The key travels over the home network once, when the frame is added, without encryption. Someone who recorded that moment can read these visits. This is as it is for visits over Wi-Fi.
- The file with the hashes is therefore as secret as the keys themselves. It stays in the app's data folder.
