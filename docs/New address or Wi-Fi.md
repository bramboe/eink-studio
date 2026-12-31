# When the address or the Wi-Fi at home changes

A frame remembers the network and the address of the app from when it was set up. When one of them changed, it was lost until someone set it up again. From firmware 0.1.15 a frame can know a second one of each. It uses them only when the first ones fail, and goes on with what worked. Not yet tried on a real frame.

## Another address

Nothing to do. Home Assistant answers to a name of its own on the home network (`<its id>.local`, over mDNS), which stays the same when the router gives it another number. The integration tells the app that name, and the app passes it on to each frame. When the number no longer works, the frame asks for the name, checks in there, and remembers the new number, because that is quicker and also works where names do not.

- The name also moves along to other hardware when Home Assistant is restored from a backup.
- It does not work when the router keeps multicast away from Wi-Fi, or when the app runs on another computer than Home Assistant. Then a frame needs a new setup, as before.

One Home Assistant on a real home network answered this question 12 out of 12 times, sometimes only the second time it was asked; the frame asks up to four times.

## Another network or password

*Settings*, *New Wi-Fi for your frames*. Best while the old network still works: every frame then gets it at its next check-in. A frame that already lost its Wi-Fi can still get it over Bluetooth, when a proxy hears it. The page shows which frames have it and which use it.

## Order at a check-in

| Step | What the frame tries |
|---|---|
| 1 | The network in use: first its last access point, then a full scan |
| 2 | The other network, if it has one |
| 3 | The address in use |
| 4 | The other address, if it has one |
| 5 | Bluetooth, as [described there](Bluetooth%20check-in.md) |

A network counts as working only when the app answered there. A frame keeps its key when something else than E-Ink Studio lives at the old address and refuses it.

## Security

- The password never goes over the network readable. The frame makes a key pair (X25519) and tells the public half in its report; the app makes one for this one message. HKDF-SHA256 over what both agree on and the key of the frame gives the AES-256-GCM key that seals the network.
- Someone who recorded the traffic learns nothing. Someone who is on the network *and* has recorded the key of a frame can pretend to be that frame and ask for the new network. If someone unwanted is on your network, set your frames up again instead; that goes over Bluetooth with the code on the panel.
- The app keeps the password in its data folder until every frame has it, and then forgets it. It never shows it again.
- The address is only taken when it is a name of a Home Assistant, and only used when the app answers there.
