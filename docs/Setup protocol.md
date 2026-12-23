# Setting up a frame over Bluetooth

How E-Ink Studio puts a frame with its own firmware on Wi-Fi. The frame's side is `firmware/picpak/main/setup*.c`; the app's side is `secure_setup.py` and `frame_setup.py` in the integration.

## In short

1. A frame without Wi-Fi, or one whose button was held for 10 seconds, shows a six-digit code and turns Bluetooth on. It turns it off again after 10 minutes without anyone, or at a press.
2. The user picks the frame in Add screen and types the code, then picks a network and types its password. In between, the frame shows that the code was accepted: once the app has the list of networks and hangs up, the frame turns Bluetooth off, draws the screen (about half a minute; radio and panel are never on together) and listens again with the same code. The app keeps trying for 75 seconds when it connects.
3. The frame joins the network and checks that E-Ink Studio answers at the given address. Only then does it save anything.
4. It restarts, calls in over Wi-Fi and gets its own key once it is added (see decision 15).

## Bluetooth

| | UUID |
|---|---|
| Service (advertised) | `8f3be100-6c1e-4d52-9a07-e1c55f2d10a0` |
| Session | `8f3be101-…` |
| Requests | `8f3be102-…` |

Write a request to a characteristic, then read the answer from it. A failed write is a refusal.

## Encryption

ESP-IDF's protocomm "security 2": SRP6a (3072 bits, SHA-512, user name `eink-studio`, the code as password), then AES-256-GCM. The code itself is never sent, and someone listening in cannot find it afterwards. Both sides prove that they know it, so another device cannot pose as the frame.

Two additions, in `setup_guard.c`:

- After 5 failed attempts the frame refuses everyone and shows a new code.
- A public key equal to 0 modulo the prime is refused. ESP-IDF 5.5.2 lets it through, and then no code is needed at all. `firmware/picpak/tests/check_host.py` shows both.

## Requests

JSON, inside the encrypted session.

| Request | Meaning |
|---|---|
| `{"op":"status"}` | How far it is |
| `{"op":"scan"}` | Look for networks |
| `{"op":"join","ssid":…,"password":…,"server":…}` | Connect, check the app and save |

Each answer has `step`: `idle`, `scanning`, `scanned` (with `networks`: name, signal, secured), `joining`, `reaching`, `done` or `failed` (with `error`: `scan`, `password`, `not_found`, `wifi`, `app` or `memory`). `refused` says why a request was not taken: `busy`, `network`, `server` or `unknown`.

## The password

It goes from the browser through the app and Home Assistant to the frame. None of them stores or logs it, and Home Assistant gets it through a web view rather than a service call, because service calls can end up in its history. The frame keeps it in its flash memory, which is not encrypted: someone who opens the frame and reads the chip can find it. Between browser and Home Assistant it is as safe as the connection you use there.
