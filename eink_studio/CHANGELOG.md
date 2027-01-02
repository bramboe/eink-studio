# Changelog

## 0.1.76

### Added
- Two frames that hang side by side can be made a group by tapping them against each other. Open *Group screens*, take both in your hands and tap them gently, twice. The app proposes the two, and you say which one hangs on the left. Both frames need firmware 0.1.18; older frames still join with their button.
- A new frame on your Wi-Fi can be added with the button of a frame you already have. Press it once and that frame asks, press again and the new one is added. Home and Screens then offer to group the two.
- A rule can show a waste item only when a bin has to go out: the day before, or on the day itself. A week without a collection stays quiet. After you save a waste item, *When a bin goes out* is the first choice.
- A rule at a time can end at a time you choose, also past midnight. Until now four hours was the most.
- Dates in a waste item can repeat, such as `every Tuesday Organic` or `every 2 weeks from 5-1-2027 Paper`.
- AI can prepare these rules for waste too.
- Firmware 0.1.18 for the frames. A frame that is picked up listens for a tap, when there is another frame in the app, and its light flashes when it felt one.

### Changed
- With one kind of waste there is one large bin and no list. Bins are dark, with a coloured lid and a sign, and on the day itself the header says *Put it out today*.

### Fixed
- Line breaks in a *Text* item and in a notification disappeared, and the words around them stuck together.
- Adding a library file right after another one could fail with "The upload was interrupted".

### Good to know
- Nothing in this version has been on a real frame yet, also not firmware 0.1.18, nor was the waste item tried with a real waste calendar. Update one frame first. What counts as a tap comes from arithmetic and the sensor's data sheet, and may need to change. There is a [short test for two frames](https://github.com/bramboe/eink-studio/blob/main/docs/Tapping%20frames%20together.md#try-it-with-two-real-frames).
- Frames with 0.1.13 or newer can get the firmware over Wi-Fi: use *Update firmware* on the page of the screen. Older frames need one installation by hand first.
- Putting a frame down can look like a tap to it. By itself that changes nothing, but it can cost a visit to the app, three times at most before it stops for a while.
- For 15 minutes after a new frame was set up, or after its button was pressed, each of your other frames asks once at its next press. Frames with a child lock never ask, nor do frames whose button does something in your home.
- Text items that are there already get their line breaks back when you save them again.
- A waste date that repeats every so many weeks needs the year, as in `every 2 weeks from 5-1-2027 Paper`. Without it, it does not repeat.
- Waste items that are there already get the new look when a new day begins, or when you save them again.
- The integration only has a new version number. Home Assistant asks for a restart, but everything keeps working until then.

## 0.1.75

### Added
- *Room temperatures*: how warm it is in every room, on one scale, from Home Assistant. Every room has its own comfort zone in yellow; too warm is red and too cold is black. A new item proposes your rooms, from the top of the house to the bottom, and you can rename, move, add and leave out rooms.
- *Group screens* for frames that hang side by side. Press the button of each frame from left to right, or put them in order by hand. A photo then runs over the group, and the space between the frames, in millimetres, is left out.
- A group goes through a playlist together: the same item, one shuffled order and one moment for the next. Pausing, jumping and the button are for the whole group. In *Change content* you can still choose *Each their own way*.
- AI can make an item with room temperatures. Choosing the sensors needs *Look up your data*.

### Changed
- Saving a playlist no longer gives a screen a new start when it only shows something else for a while.
- AI can move the playlist of a group only when it may control every screen of that group.

### Fixed
- The panel *On this screen* was cut off on the right in a medium window, such as Home Assistant on an ordinary laptop.

### Good to know
- *Room temperatures* needs Home Assistant, and sensors that have an area there. Without areas you add the rooms yourself. Up to nine rooms are easy to read from across the room; twelve is the most.
- The screens of a group can change up to about two minutes apart, because every frame goes by its own clock. A photo that was split over screens before stays as it is until you make a group.
- Room temperatures and groups have not been tried on a real frame yet, nor the rooms with a real Home Assistant.
- There is no new firmware. The integration only has a new version number: Home Assistant asks for a restart, but everything keeps working until then.

## 0.1.74

### Added
- *Adjust crop* for a photo that is split over screens. You see the photo as the screens show it together, with a line where one screen ends and the next begins. Drag to move it, zoom to cut it closer, before the photo goes to the screens or afterwards.
- A small red battery on the image of a frame on Wi-Fi from 20% down, until it is charged.
- *Show status* works on real frames: a press puts the battery, signal and content on the panel for about two minutes.
- Rules for chosen days of the week, for a number that goes above or below a limit, and for persons and switches. A rule can also show its item for 1, 2 or 4 hours.
- Add several photos at once.
- *Settings → Library* saves your items, playlists and rules in one file, and brings such a file in. Bringing in only adds.
- *Undo* for an hour after you delete a playlist or a rule, and a search field when you choose from many items.
- Firmware 0.1.17 for the frames. Three quick blinks tell that a press did not reach the app. After a day without the app, an image gets a small cross in a circle.

### Changed
- Every setting of a screen has one place. *Screen settings* has the name, the area and maintenance; the rest is on the *Display* and *Button* tabs. Options that did nothing on a real frame are gone.
- Windows ask before they drop what you typed. *Cancel* in the photo editor puts the photo back as it was.
- The app says when it does not answer. A frame that stays away is *Out of reach*, with when it was last seen and how full its battery was.
- On a phone, a tap selects one screen. *Select several* is there for more.

### Fixed
- A photo split over screens is no longer stretched. It is cut to the shape of the screens together.
- After the app or Home Assistant was off, a playlist goes on where the frame is. Before, the app went on where it had stopped, and the frame went back to images it had already shown.
- A frame that goes on with its playlist by itself shows each item on time, not half a minute late (firmware 0.1.17).
- *Screen settings* told you to hold the button for 20 seconds to set up Wi-Fi again. It is 10 seconds; 20 seconds brings the original program back.
- A rule without a screen can no longer be switched on, and quiet hours need both a start and an end.

### Good to know
- Playlists without Wi-Fi were tried on a real frame with firmware 0.1.15: every image in the right order, also while the app was off for a quarter of an hour. The rest of this version, and firmware 0.1.16 and 0.1.17, have not been on a real frame yet, so update one frame first.
- Frames with 0.1.13 or newer can get the firmware over Wi-Fi: use *Update firmware* on the page of the screen. Older frames need one installation by hand first.
- A photo that was already split over screens stays stretched until you show it again or adjust its crop. The space between two frames is not left out of the picture yet.
- The integration only has a new version number. Home Assistant asks for a restart, but everything keeps working until then if you restarted it after 0.1.72.

## 0.1.73

### Added
- A child lock for a screen in a child's room: *Lock this button for children*, on the *Button* tab of the screen. Holding the button then does nothing, so nobody starts setup by accident. A short or double press works once a minute; the frame ignores the others, which spares its battery. A thin yellow border on the screen shows that the lock is on.
- Firmware 0.1.16 for the frames.

### Changed
- The page of a screen and Home change by themselves after a check-in, also while a frame updates. An open menu, dialog or form is left alone.
- *Installing firmware* shows from the visit where the frame hears of the update, with a percentage.

### Fixed
- The page of a screen no longer says to tap the button while the frame is already updating.
- An update that stops halfway says so after three minutes, and you can cancel it again.

### Good to know
- The child lock needs firmware 0.1.16. Frames with 0.1.13 or newer can get it over Wi-Fi: use *Update firmware* on the page of the screen. Older frames need one installation by hand first.
- Nobody is locked out: holding works again when the frame is connected to a computer with a USB cable, after a day without the app, and after a restart until the next check-in. The yellow border can still be on the screen then.
- Firmware 0.1.16 has not been tried on a real frame yet, and 0.1.15 hardly. Update one frame first, and try a short press and a hold of 10 seconds before you hang it back.
- The integration only has a new version number. Home Assistant asks for a restart, but everything keeps working until then if you restarted it after 0.1.72.

## 0.1.72

### Added
- *Rain, next 2 hours* for a weather item: a chart per five minutes from Buienradar's radar, with a line such as *Rain from 13:15 to 14:05*. It also works without Home Assistant, after you type your location once under *Settings → Sources → Rain forecast*.
- Severe weather colours the screen: thunder, hail, heavy rain and gusts from 75 km/h. The step it falls in turns red, and the header or the whole poster too when it is there now or within about six hours. *Severe weather* in the item's style changes the colour or turns it off.
- Weather items show gusts from 60 km/h when your weather service gives them.
- Every AI app gets its own key. Make it under *Settings → AI control → Connected AI apps*. It opens E-Ink Studio only, the list shows when it was last used, and you can remove one without touching the others.

### Changed
- AI apps no longer connect with a long-lived access token of Home Assistant. An app you connected in 0.1.70 or 0.1.71 has to connect again with a key. The switches under *AI control* stay as they are.

### Fixed
- A weather item shows the worst weather of every step. It showed the first of three hours, so hail or thunder in the next two stayed off the screen.

### Good to know
- Restart Home Assistant once after this update: the integration has changed.
- Did you make an access token in Home Assistant only for an AI app? Delete it there after you connect the app with a key. It opens all of Home Assistant.
- The colour for severe weather is on for the weather items you already have.
- Buienradar covers the Netherlands and Belgium. It gets your home location rounded to about a kilometre, and only when an item shows this rain. Its data is free for uses that are not commercial.
- The radar says how hard it rains, not whether it is hail. Hail, thunder and gusts show only when your weather service reports them.
- The new weather has not been tried on a real frame or in a real Home Assistant yet. The keys were tried in a temporary Home Assistant, not with an AI app such as Claude itself.

## 0.1.71

### Added
- A frame goes on with its playlist by itself: it gets the next items and their images in advance, also when the Wi-Fi or Home Assistant is away. It checks in half as often when nothing else can change the screen.
- A frame finds Home Assistant again when its address changes. For a new Wi-Fi at home you type the name and password once under *Settings*, before you change the router; every frame then changes over by itself.
- A frame tells when it restarted without being asked, and why. *Activity* shows it. A frame that keeps failing rests in between, to spare its battery.
- Photos in 16 shades, with real greys, browns and softer reds. This is an experiment, off by default, and set per screen.
- New items: a countdown, birthdays, waste collection and electricity prices.
- Words that items add by themselves, such as days, months and the weather, can be in Dutch. Choose the language under *Settings*.
- Deleted items go to a bin and can come back for 30 days, with their places in playlists, combinations and rules.
- Home Assistant shows battery, charging, last seen, next check-in, signal and a picture for each screen.
- Firmware 0.1.15 for the frames.

### Fixed
- What is due gets to the panel on time: a frame checks in just after the next change the app knows of, a short rule waits for a sleeping frame, and a time rule that was missed still runs.
- An item you change also changes on screens that play it in a playlist.
- A message from Home Assistant leaves after its time.
- A change or delete is kept when a source answers at the same moment.
- Home Assistant downloads the finished app instead of building it, so an update takes less time.

### Good to know
- Restart Home Assistant once after this update: the integration has changed.
- The first four items under *Added* need firmware 0.1.15. Frames with 0.1.13 can get it over Wi-Fi: use *Update firmware* on the page of the screen. Older frames need one installation by hand first.
- Firmware 0.1.15 has hardly been tried on a real frame. A first try showed that fetching the playlist and the button work, and that the frame's clock jumped while it slept. That is repaired, but the repaired version has only run on a computer. Update one frame first.
- A frame goes back to its old version by itself only when the new one cannot reach the app. Going back later needs a USB cable.
- Pulses for 16 shades were tried on one frame, for one evening. Nobody knows yet what they do to a panel over the years.

## 0.1.70

### Added
- An AI app such as Claude can help with E-Ink Studio: look at your library, make items, playlists and rules, and show them on screens. It is off until you switch it on under *Settings → AI control*.
- You choose how far that goes: a switch for each part (showing, messages, items, playlists, rules, screen settings, looking up data) and one for every screen. They all start off, and the app checks them at every call.
- *Also for Assist* lets a conversation agent in Home Assistant get an overview, show an item or playlist, pause or go on, and send a message, within the same switches.
- The settings list what AI changed last, and the Activity of a screen says *By AI*.

### Good to know
- Restart Home Assistant once after this update: the integration has changed.
- AI has no tools for deleting, firmware, Wi-Fi, passwords, connecting sources, button actions or these settings. A rule that AI saves stays off until you switch it on. An item or playlist that a screen outside its reach also uses cannot be changed.
- What AI looks at goes to the AI app you connect and to the company behind it, including what your items show, such as the appointments in an agenda.
- To connect through Home Assistant an AI app needs a long-lived access token of an administrator. That token opens all of Home Assistant, not only this app. Give it only to an app you trust, and delete it when you stop.
- With *Also for Assist* on, everyone who can talk to that agent can use it, also through a voice device without a login.
- Tried in a real Home Assistant with simulated screens. Assist and real frames have not been tried yet.

## 0.1.69

### Added
- *Save as PNG* on the page of a screen saves what is on its panel as a picture.
- That page says what is on the panel and when the frame reported it. This can differ from what the screen should show: a frame draws after its check-in, and has screens of its own, such as *Charging*.
- Firmware 0.1.13 for the frames: at every check-in a frame tells what is on its panel.

### Changed
- Firmware 0.1.13 is signed with a new key, because the old one was lost. Frames with an older version cannot take it over Wi-Fi and need one more installation by hand; after that, updates arrive over Wi-Fi again. The page of the screen says how.

### Fixed
- *Install firmware on several frames* keeps showing a frame that already has a screen until it is back on Wi-Fi.

### Good to know
- Do not remove the screen before you install 0.1.13. It keeps its name and content, and the frame only has to go back on Wi-Fi.
- Frames keep working on their current firmware. The app then knows only the images it sent, not the frame's own screens.
- The picture is what the frame was told to draw. It does not show real ink colours or traces of an earlier image; those are only on a photo.
- The code that a new frame shows for its setup is left out of the picture.
- Firmware 0.1.13 has not been tried on a real frame yet. Install it on one frame first.

## 0.1.68

### Added
- *Insights* shows how the button is used: per screen how often it got a single, double or long press, and what that press did. A press that is set to do nothing shows as *Does nothing*.

### Fixed
- *Check-ins on time* no longer says "No real frame yet" while there are frames that have not checked in since counting began.

### Good to know
- A frame cannot tell who pressed. Only totals per day are kept, not the time of a press. *Try* in the app does not count.
- Presses that 0.1.67 counted show as *other presses*, because it did not keep the kind.

## 0.1.67

### Added
- *Insights* shows how much your content, playlists, rules, screens, sources and albums are used, over 7, 30 or 90 days: refreshes per day by cause, how often and how long every item was on a screen, check-ins, button presses and measured battery use. On a phone it opens from Home.
- *Worth a look* on that page gives tips once there is enough to go on: a playlist that causes most refreshes of a frame, items not shown for 60 days, a rule that has not run yet, a frame that misses check-ins and a source that often fails.
- The editor of an item says how often and where it was shown, and what uses it.

### Changed
- An item can be deleted while a rule or a combination uses it. The app first says that deleting is permanent and what goes with it: the item leaves its playlists, and rules, combinations and playlists that cannot do without it are deleted too.

### Good to know
- Counting starts with this version; there are no numbers from before. A refresh counts when a frame took the picture.
- Only totals per day are kept, for a year, in the app's own data. They are sent nowhere, and nothing is changed or removed because of a tip.

## 0.1.66

### Added
- Obsidian: today's dish as a poster. Put `design: poster` in a screen note with `eink: today`, and the screen shows a drawing of the dish and its name in large letters instead of a list.
- The drawing and the colours follow the `category` in the recipe note: soup, pasta, rice, curry and dal, beans and vegetables, tofu, wraps and burgers, eggs and pancakes, pies, salad, fish and dessert, also with Dutch and German names. Without a category the name of the dish decides.
- With `time` in the recipe and `dinner: 18:30` in the screen note, the poster says when to start cooking.
- The typeface Outfit, also for your other items.
- Settings → Obsidian has an example to copy: *Dinner poster*.

### Good to know
- `highlight` and `header` in the screen note go before the colours of the category.
- The poster does not show ingredients or tomorrow's dish. Screen notes without `design: poster` stay as they are.

## 0.1.65

### Added
- Add content: with an Obsidian vault connected, *From Obsidian* lists your screen notes, each ready to add.
- Weekly menu: *Note in Obsidian* is a new source. The dishes come from your note for the week, and the look stays the one you set in the app.
- Playlists: every item has an Edit button. The item opens over the playlist, which keeps what you had not saved yet.
- iCloud shared album: *Shuffled, another photo on each screen*. Every screen that shows the item has its own photo, also in a playlist or by a rule.
- iCloud shared album: paste the link of another album in the editor of an item you already have. It keeps its place on screens and in playlists.

### Fixed
- The app's log no longer fills up with every step of the connection to a NAS.

### Good to know
- Two items on one screen, and a photo split over screens, use one shared photo of the album.
- The editor does not show the link an album has now, only its name, because the link opens the album for everyone.
- A photo per screen and changing the album have not been tried with a real album or a real frame yet.

## 0.1.64

### Added
- Obsidian: the app looks for a NAS in your network. Choose yours, then the shared folder, and click to your notes. You can still type an address, for a NAS in another network.

### Changed
- Obsidian: a NAS that lets you in without a password no longer needs one. The app asks for a user name and password only when the NAS does.

## 0.1.63

### Added
- Obsidian: the app can open the folder of your vault on a NAS by itself. Enter the address, a user and the password, then click to the folder. You no longer need to add it to Home Assistant as network storage first.
- Obsidian: sign in with your Obsidian account to use a vault from Obsidian Sync, with a two-step code or the vault's own encryption password if it has one. This needs an Obsidian Sync subscription and uses Obsidian's own sync program, which is in beta. The app downloads that program the first time you sign in.

### Changed
- *Settings → Sources → Obsidian* first asks where your vault is: a NAS, your Obsidian account or a folder of Home Assistant. A folder you connected before keeps working.
- The app is about 55 MB larger, because Obsidian's program needs Node.js.

## 0.1.62

### Changed
- A screen can check in every 5, 10, 15 minutes and so on up to an hour. Every 3 hours is still there. Before, you could only choose 5, 15, 30 or 60 minutes, or 3 hours.

## 0.1.61

### Added
- A rule can watch several lights or sensors: it goes off when one of them changes, or when all of them are in a state. That makes *the first light in the morning* and *all lights off* possible without helpers in Home Assistant. The form now also suggests lights.

### Fixed
- A rule on something in Home Assistant started again every 15 seconds while that lasted. An item for 30 minutes stayed until 30 minutes after the lamp went off, and the activity list filled up. A rule now goes off once, and again only after what it waits for has ended.
- A rule that lasts until something changes comes back after another rule was on its screen for a while.
- An item shown until it changes back leaves when its rule is deleted or switched off.
- Lamps that Home Assistant cannot reach just after a restart no longer set off or end a rule. After five minutes they no longer count.

### Changed
- Quiet hours now count for the whole rule. An item shown until it changes back leaves when they begin. If what a rule waits for still lasts when they end, the rule goes off then.

## 0.1.60

### Added
- Firmware 0.1.12 for the frames: put a frame on a charger and it shows *Charging*, and *Fully charged* when the battery is full, with how long it took. This works without the app. Install it from Home or Screens.
- Your own image comes back when you take the cable out or press the button; *Fully charged* leaves after an hour. Images that arrive while charging are kept and shown afterwards.
- The page of a screen says when a frame is charging, with the percentage from before it was on the charger.

### Good to know
- There is no live percentage while charging. A charger lifts the battery's voltage, so any number would be too high.
- The frame feels that you put in the cable and then measures its battery. If it misses that, it finds out at its next check-in or when you press the button.
- On a computer a frame keeps showing *Connected to a computer*.
- The charging screens follow measurements of two real frames, but firmware 0.1.12 has not been tried on a real frame yet. Update one frame first.

## 0.1.59

### Added
- *Obsidian*: a note in your vault says what a screen shows and how, such as the recipes of the week. Give a note the property `eink` with `week`, `today`, `list` or `note`. *Today* shows tonight's dish, the ingredients from the recipe it links to, and tomorrow. Examples to copy are under *Settings → Sources → Obsidian*, and every property is in [Data sources](https://github.com/bramboe/eink-studio/blob/main/docs/Data%20sources.md#obsidian).
- Choose your own source folder by clicking through the folders of Home Assistant, network storage included. The app keeps a copy of the notes and looks for changes every five minutes, so screens go on when the source is away. It never changes your vault.

### Good to know
- The app now reads the `share` and `media` folders of Home Assistant, read-only.
- Home Assistant cannot open iCloud or Obsidian Sync by itself. A vault on another computer or a NAS can be added in Home Assistant under *Settings → System → Storage*, with *Share* as its use.
- The copy of your notes is part of backups of the app. *Disconnect* deletes it.
- This has not been tried with a real vault in Home Assistant yet.

## 0.1.58

### Changed
- Firmware 0.1.11 for the frames: a frame you carry to the computer still notices the cable. Before, carrying it around could use up its tries, and *Connected to a computer* only came after a press. Install it from Home or Screens.
- A full battery now reads 100%. It used to stop at about 93%, because the frame counted on a higher voltage than a full battery keeps without the cable. This needs firmware 0.1.11.

### Good to know
- *Connected to a computer* and the return of your own image have now worked on a real frame, with firmware 0.1.10.
- A frame that keeps moving without a computer, such as in a bag, stops feeling for a while to spare the battery. Lying still for five minutes or a press ends that.
- What counts as full was measured on one frame. Others may differ a little.
- Frames also report two connections of their chip that nobody has described, to find out whether they tell when a plain charger is connected. The app keeps these with the battery readings and does not show them yet.
- The new behaviour of firmware 0.1.11 has not been tried on a real frame yet. Update one frame first.

## 0.1.57

### Added
- Firmware 0.1.10 for the frames: put a frame on a computer and it shows *Connected to a computer*, with its battery, its firmware and how to open the setup. Its motion sensor notices that you put in the cable. If it did not notice, press the button once. Install it from Home or Screens.
- Your own image comes back when you unplug the frame, press its button, or after five minutes. The frame keeps that image itself, so this also works without the app.
- The app keeps how often moving a frame woke it, to find out how sensitive the sensor should be.

### Changed
- *Wake on motion* is no longer shown for frames on Wi-Fi. It never did anything there.

### Good to know
- A plain charger does not show anything on the frame yet. Charging is still being measured.
- A frame that is carried around looks for a computer at most five times until its next visit or a press, to spare the battery.
- Firmware 0.1.10 has not been tried on a real frame yet, and neither has waking by the motion sensor. Update one frame first.
- Battery voltages from firmware 0.1.9 now arrive from a real frame.

## 0.1.56

### Added
- The app keeps what a frame measures of its battery at every visit, up to 2000 readings per screen. This is the first step towards showing when a frame is charging.
- Firmware 0.1.9 for the frames: it also reports the battery voltage, and whether a computer is on the USB port. The voltage shows beside the percentage on the screen's page. Install it from Home or Screens.

### Good to know
- The app does not show yet whether a frame is charging. First one real charge is measured, to find out what the frame can tell.
- Frames with older firmware keep working; for those only the percentage is kept.
- Firmware 0.1.9 has not been tried on a real frame yet. Update one frame first.
- The quick double press of firmware 0.1.8 now works on a real frame, and so does the long press.

## 0.1.55

### Changed
- Firmware 0.1.8 for the frames: a quick double press counts too. The frame now watches the button from the moment it wakes up, so you should no longer have to wait for the light to flash. Install it from Home or Screens.
- With firmware 0.1.8 a press starts the frame up to 0.7 seconds later. Planned visits are not slower, and a screen whose double press is off does not wait.
- The Button tab explains the double press in the same way for firmware 0.1.7 and 0.1.8.

### Good to know
- The quick double press has not been tried on a real frame yet. Update one frame first.
- With firmware 0.1.7 the double press works on a real frame if you press again after the light has flashed.
- *Show status*, the default for a double press, still does not show anything on a real frame. Choose another action, or use the event in Home Assistant.

## 0.1.54

### Added
- Double press on frames with E-Ink Studio firmware. Press, wait for the light to flash, and press again within a second. Choose what it does per screen under Button; Home Assistant hears it as *double*.
- Firmware 0.1.7 for the frames, needed for the double press. Install it from Home or Screens.

### Changed
- With firmware 0.1.7 a single press acts up to a second later, because the frame waits for a second press. Turn the double press off for a screen and it does not wait.
- The Button tab explains the presses as the firmware knows them now: a long press is about 5 seconds, until the light stays on.
- The integration no longer uses calls that stop working in Home Assistant 2027.8.

### Good to know
- The double press has not been tried on a real frame yet. Update one frame first.
- *Show status*, the default for a double press, does not show anything on a real frame yet. Choose another action, or use the event in Home Assistant.
- The notes of 0.1.53 named the double press too early: frames only know it from firmware 0.1.7.
- The double press works without a restart of Home Assistant if you restarted it after 0.1.53. The change for 2027.8 starts with the next restart.

## 0.1.53

### Fixed
- Presses on a frame's button reach Home Assistant again. Each frame's *Button* entity and the `eink_studio_button` event now work, so automations can react to a single, double or long press. Changing the image with the button already worked.

### Good to know
- Restart Home Assistant once after this update: the fix is in the integration.
- An image has now arrived over Bluetooth on a real frame, in about 7 seconds. Earlier presses on that frame, with a weak signal, did not get through, so *Wi-Fi, with Bluetooth as backup* remains the best choice.
- The fix was checked against the code of Home Assistant 2026.12.3, not yet with a press on a real frame.

## 0.1.52

### Added
- A small *Updating…* label on a frame's own image while it gets new firmware over Wi-Fi. The rest of the image stays, and the label leaves once the new version runs.

### Good to know
- The label comes from the app, so it also works on frames that still have firmware 0.1.5. It costs two extra screen refreshes per update.
- When an update stops, the frame comes back after about a minute for the image without the label.
- Updating a frame from 0.1.5 to 0.1.6 over Wi-Fi has now worked on three real frames. The label itself has not been tried on one yet.
- The integration only has a new version number. Bluetooth keeps working without a restart of Home Assistant if you restarted it after 0.1.51.

## 0.1.51

### Added
- Bluetooth for images. A frame with E-Ink Studio firmware 0.1.6 can now also fetch its image over Bluetooth, through Home Assistant and its Bluetooth proxies. Choose per screen under Display: *Wi-Fi, with Bluetooth as backup* (what every frame starts with) or *Bluetooth only*.
- Firmware 0.1.6 for the frames, needed for Bluetooth. Install it from Home or Screens.
- The screen's details say when its last visit went over Bluetooth.
- Playlist items can have their own days and hours: always, morning, daytime, evening, weekdays, weekend, or your own. An item comes at once when its hours begin and leaves when they end.
- An item can stay longer or shorter than the rest of its playlist.
- Agendas, lists and weekly menus can be skipped while there is nothing on them.
- Playlists can play shuffled: every item once before any comes back.
- The playlist window shows what plays when, per day, and which hours have no item.
- New playlists can start from an example: Family day, Photo frame or Kitchen.

### Changed
- *Connect over* is gone from the defaults for new screens, where it did nothing.
- Home and the screen's settings now estimate battery life in the same way.
- The playlist window lists only the items you chose. Drag them into order, and add others with Add items.
- After a press on the frame's button, the playlist goes on from the item it shows, which gets its full time.

### Good to know
- Restart Home Assistant once after this update: the integration has changed. Without it, frames cannot use Bluetooth.
- Bluetooth has not been tried on a real frame yet, and neither has updating a frame over Wi-Fi. Start with one frame. How long an image takes over Bluetooth and what it costs in battery are not measured.
- What the frame and the app say to each other over Bluetooth is encrypted. Home Assistant and the proxies only pass it on.
- Firmware still goes over Wi-Fi only.
- A frame on *Bluetooth only* tries Wi-Fi after three visits in vain, so it can always find its way back.
- A frame changes when it checks in, so a change in a playlist can come up to one check-in later. When nothing may show, the last image stays.
- The new playlist settings have not been tried on a real frame yet.

## 0.1.50

### Added
- iCloud shared album: paste the link of an album and get one photo item that moves on to another photo by itself, from every hour to every week, shuffled, from old to new, or always the latest. New photos in the album join in. You find it under Add content, and on a phone under the + button.
- In the editor such an item has its order, its pace and a button for the next photo. Passe-partout, brightness, contrast and colours stay; the framing starts centred for each photo.

### Good to know
- The album must be open to *Anyone with the Link* (in albums from before iOS 27: *Public Website*). Everyone who has the link can see it, so use an album with only the photos for your frames. You do not sign in to Apple, and albums for invited people only cannot be used.
- Apple offers no official way to read an album. If it changes something, the last photo stays on the screen and the item says that it is not updating.
- Videos are skipped.
- Home Assistant does not need a restart for this update.

## 0.1.49

### Added
- Update all frames at once. When new firmware is available, Home and Screens show one button for every frame that can update itself. Screens also names the frames that wait, need charging or need one more installation by hand.

### Changed
- The explanation for frames whose firmware was installed over USB no longer points to Add screen, which cannot replace that firmware.

### Fixed
- A frame that was already added and working could still show up under *Discovered*, as ready for another network. Home Assistant remembers a Bluetooth signal for minutes after it stopped. The app now leaves the frame out once it has come by over Wi-Fi again.

### Good to know
- Restart Home Assistant once after this update: the integration has changed.
- Nothing starts without your press. Frames below 40% battery and frames whose last update failed are left alone.
- Updating over Wi-Fi has not been tried on a real frame yet, because there is no firmware newer than 0.1.5.

## 0.1.48

### Added
- Weather has ready-made designs in colour. Pick one when you add weather, for the next hours, the day or the week.
- A new colour style for PicPak screens: *True to the panel*. It mixes the four inks as they were measured on a PicPak panel. Orange stays orange, grey stays free of coloured dots and photos get lighter mid-tones.
- Compare an item without and with colour correction in the editor, in the colours of the panel, for landscape and portrait.

### Changed
- New items start with *True to the panel*. *Richer colours* and *As in the PicPak app* are still there, per item and as the default in Settings. An earlier default in Settings moves to the new style once; choose again if you want another one.
- Items you already have keep their own style. Change it in the editor under *Colours on a PicPak*.

### Good to know
- The ink colours were measured on another PicPak by GottZ (open-PicPak), so your frame may look a little different.
- No new firmware is needed. The screen still refreshes in its own built-in way.

## 0.1.47

### Fixed
- A frame that went back to its original firmware was found, but could not be added or installed again. The Bluetooth proxy still remembered what the E-Ink Studio firmware offered. The app now notices this, clears that memory and connects again.

### Good to know
- Restart Home Assistant once after this update: the integration has changed.
- Tested with a simulated frame, not yet with a real frame and proxy.

## 0.1.46

### Added
- **Firmware updates over Wi-Fi.** Frames with E-Ink Studio firmware 0.1.5 or newer update after a press on *Update firmware*, on Home or on the screen's page. The app shows whether the frame is waiting, installing, or what went wrong.
- During the setup, the frame shows **Code accepted** and that Wi-Fi is the next step.

### Changed
- Connecting a frame to Wi-Fi waits while the frame shows that the code was right, so you can type the password right away.

### Good to know
- A frame only accepts firmware signed by the maker, newer than its own, with at least 40% battery. If the new version cannot reach the app, the frame goes back to the one it had.
- The original firmware of a frame installed over Bluetooth is kept. Holding the button for 20 seconds still brings it back.
- Frames with older E-Ink Studio firmware need one more installation by hand; the screen's page says how. This firmware has not been tried on a real frame yet, so start with one.
- Restart Home Assistant once after this update: the integration has changed.

## 0.1.45

### Changed
- Frames are now called `picpak-red-FE:3A` everywhere in the app: the colour of the case and the end of the address. A new screen starts with this name, and you can still change it. While the colour is unknown it is `picpak-FE:3A`.
- The app remembers the colour of each frame, also after you remove it.
- The area of the Bluetooth proxy is only suggested as the area of a new screen, no longer as its name.

### Good to know
- Screens you already added keep their name.
- Your router shows the name without the colon, as `picpak-red-fe3a`, for frames with firmware 0.1.4.
- The new names need no restart of Home Assistant.

## 0.1.44

### Added
- Two or more new frames are now one message on Home and Screens, with *Start adding*. It opens an overview of all of them and what each still needs: firmware, its code and Wi-Fi, or only a name. After each frame you return to the overview, and the last one closes it.
- Add screen has the same overview under *Add several at once*.

### Good to know
- Did you not restart Home Assistant after 0.1.43? Do that once now. Until then only one frame can be installed at a time.
- Firmware stays optional: choose *Add* for a frame to keep its original firmware.
- Adding several frames has not been tried with real frames yet.

## 0.1.43

### Added
- Install E-Ink Studio firmware on several PicPaks in one go. Hold the round button of each frame for about 3 seconds, choose *Install firmware on several frames* in Add screen, and tick them. Two are installed at the same time and the rest follows. This is for frames with their original firmware.
- New frame firmware 0.1.4: your router shows a frame as, for example, `picpak-red-fe3a`, with the colour of its case and the end of its address. Frames that already have E-Ink Studio firmware keep their version and name.

### Changed
- Add screen now asks one thing per step: which firmware, the name and place, and what the screen shows first. For each firmware you see what it gives and what it costs. Installing E-Ink Studio firmware stays optional.
- After an installation the app asks for the code of that frame right away, instead of going back to the list.
- When a frame says the colour of its case, Add screen shows it and no longer asks.

### Fixed
- Add screen shows the name of the Bluetooth proxy and suggests its area.

### Good to know
- Restart Home Assistant once after this update, so it loads the part that installs several frames.
- E-Ink Studio firmware on a frame cannot be updated over Bluetooth or Wi-Fi yet.
- Installing on several frames, the new steps and frame firmware 0.1.4 have not been tried on real frames yet.

## 0.1.42

### Added
- A new PicPak now shows itself on Home and Screens, with a button that goes straight to the next step for that frame. A frame that called in over Wi-Fi shows up there too, and so does a running Bluetooth installation with its percentage. "Not now" hides a frame for a day.
- Before an installation over Bluetooth, the window says whether the battery is full enough. Below 40% it asks you to charge the frame first, and lets you check the battery again afterwards.

### Good to know
- Restart Home Assistant once after this update, so it loads the part that checks the battery on the frame.
- A PicPak with its original firmware can only be found in pairing mode: hold the round button for about 3 seconds.
- Neither has been tried on a real frame yet.

## 0.1.41

### Added
- While firmware goes to a PicPak over Bluetooth, the frame itself now says so, with the E-Ink Studio logo. The percentage stays in the app. Photos on the frame are left alone, and if the picture cannot be shown the installation goes on without it.

### Fixed
- After an installation over Bluetooth, the frame went back to its original firmware at its first restart. The new frame firmware, 0.1.3, approves itself once it is ready to be set up, so it stays.

### Good to know
- Restart Home Assistant once after this update, so it loads the part that shows the new screen.
- Did you install over Bluetooth with 0.1.40? Install again. Frames installed over USB are not affected.
- Sending the firmware over Bluetooth has now worked on one real frame. The new screen and the fix have not been tried on a real frame yet.

## 0.1.40

### Added
- Install E-Ink Studio firmware on a PicPak over Bluetooth, without a cable (experimental). It goes next to the original firmware, which stays on the frame together with its photos. Choose "Install firmware" in Add screen. It takes about 10 to 30 minutes and needs at least 40% battery.
- Go back to the original firmware on such a frame: hold its button for 20 seconds until the light stays on, then let go. The frame also goes back by itself after four starts that do not reach the setup screen.

### Changed
- Installing over USB is still possible, under "Use a USB cable instead".

### Good to know
- Restart Home Assistant once after this update, so it loads the part that sends the firmware.
- Installing over Bluetooth has been tested with a simulated frame only, not on a real one yet. If the firmware crashes very early, only a USB cable can bring the frame back.
- A frame that already has E-Ink Studio firmware cannot be updated from the app yet.

## 0.1.39

### Added
- Weather: the next three hours, the day or the week, from a weather service in Home Assistant.
- Combination: two items from your library on one screen, side by side or above each other. It changes along when one of its items changes.
- Install E-Ink Studio firmware on a PicPak from the app (experimental). Connect the frame by USB to the computer that runs the app, usually your Home Assistant box, and choose "Install firmware" in Add screen. The app first makes a full backup and checks it with the frame.
- "Put the original firmware back" on the page of such a frame, from that backup.

### Changed
- The case colour is also recognised for serial numbers that start with D6. When a frame does not say its colour, the app asks for it instead of choosing one.
- The app now has access to serial devices, for the firmware installation. It only opens the USB port of the frame you chose.

### Fixed
- Long item names made the list in a playlist too wide, and on a phone the Save button fell partly off the screen.

### Good to know
- Installing and putting back firmware has been tested with a simulated frame only, not on a real one yet.
- A frame that already has E-Ink Studio firmware cannot be updated from the app yet.

## 0.1.38

- Port 8766, where frames on Wi-Fi call in, now runs in a process of its own without rights: no files, no Home Assistant token and no way to connect to anything else. If it cannot be shielded, the port stays closed.
- The app answers only Home Assistant itself. Other apps on the same machine can no longer call it directly.

## 0.1.37

- PicPaks can now fetch their images over Wi-Fi, so playlists and the button work by themselves. This needs the new E-Ink Studio firmware on the frame, which is experimental and cannot be installed from the app yet.
- Such a frame is set up in Add screen: type the code it shows, choose your Wi-Fi network and enter the password. It goes to the frame encrypted and is not kept in the app or in Home Assistant.
- Restart Home Assistant once after this update, so it loads the new integration.
- The page of such a frame shows its battery, Wi-Fi signal, firmware and next check-in, and says when it is out of reach.
- Frames call in on their own port, 8766. It gives content only to frames you added. Use it on your home network only: the traffic is not encrypted.

## 0.1.36

### Fixed
- Sending an image to a real PicPak stopped halfway: the app took any message from the frame for a refusal. It now only stops when the frame really answers the upload.

### Changed
- Images go out in smaller packets, the size known to work with real frames. Sending can take longer.
- When sending fails, the message says at which step, and the log holds the details.

## 0.1.35

### Added
- Real PicPaks with their own firmware can be added over Bluetooth. Hold the round button for about 3 seconds and the frame appears in Add screen, with its firmware, battery, serial number and case colour.
- "Send to frame" on a screen's page, shown while the frame does not have the latest content yet. If sending fails, the app says why.
- The photos already on a frame stay: the app uses one free slot and only ever replaces its own image. A full frame is refused.

### Changed
- Frames are recognised by the name they send, so other Bluetooth devices on the same service, such as a battery pack, no longer get a signal sensor.

### Good to know
- A PicPak with its own firmware only listens in pairing mode, so every update needs a press on its button. Playlists do not advance on the frame by themselves.

## 0.1.34

### Changed
- The colour style only applies to PicPak screens, because only PicPak panels have been measured. In an item it is now called "Colours on a PicPak", and in Settings "PicPak colours". Other kinds of screen, such as the Spectra 6, show every item as they always did.
- Without a PicPak among your screens, the choice is not shown. With no screens yet, it is, because new screens are PicPaks unless you choose otherwise.

## 0.1.33

### Changed
- Every item has its own colour style, whatever its type: photos, text, agendas, lists and drawings. Choose "As in the PicPak app" or "Richer colours" (experimental) under the preview when you open an item. Changing one item leaves the others as they are.
- In text and graphics nothing is dithered, so letters stay crisp. With "Richer colours" each colour takes the ink that looks nearest on a real PicPak panel. A dark red, a pink or a brown becomes red instead of black or white.
- Settings now calls this section Colours. It picks the style new items start with. Items you already have keep their own.
- After the update, photos keep the style that applied to the whole app in 0.1.32, so none of them changes how it looks.

## 0.1.32

### Added
- Settings has a new Photos section. "As in the PicPak app" stays the default and gives exactly the picture the PicPak app would send.
- "Richer colours" (experimental) works with the colours a real PicPak panel shows, measured on other PicPak frames by the PAPERBOI project:
  - shadows and bright parts keep their detail;
  - browns stay brown, and gradients stay smooth;
  - yellows get no black specks.
- Switching styles prepares every photo in the library again. Both styles send the same normal four-colour picture, so nothing changes on the frame.
- Under the choice, a before and after shows your newest photo (or a sample) in both styles, in the colours the panel really has. Tap a side to choose it.

## 0.1.31

### Added
- Every page has its own link, also each screen and its tabs. The browser's back button, reloading and bookmarks now work, and back closes an open dialog first.
- A screen without content shows a QR code. Scan it with your phone to choose what that screen shows. A linked frame that you add without content gets the code right away.
- Settings, under New screens, shows the address the code leads to, and can change it to the address you have open.

### Fixed
- On a phone, or with many items, the choices under "Change content" no longer collapse into strips without a name.

## 0.1.30

### Added
- An agenda can read your calendar feed (ICS), also without Home Assistant: choose it under "Events from". No feed yet? "Connect a feed" opens Settings on top of the editor, and the events are filled in when you come back.
- Library cards of live items say when they were last updated ("Live · 11 min ago").
- An item whose source has been failing for half an hour says so on the screen: "Not updated since 12 Dec, 14:32".
- The editor asks before it closes with changes you have not saved.

### Changed
- Live items only refresh a screen when something changed or a new day began, which saves battery.
- After a failure the app tries again after one minute, then less and less often, instead of waiting a full interval. Connecting a calendar feed makes the agendas that need it try again right away.
- Home counts a screen as up to date only when it shows something and that item is being updated. Empty screens and items that cannot be updated are listed under Needs attention, with a button to where you can solve it.
- The library shows why an item is not updating in words on the card, instead of "Live" next to "Refresh failed".
- On a phone, the editor keeps a small preview in sight while you scroll, and the + button is the one way to add content.
- "Show" (next 24 hours, 3 days, week) also applies to the calendar feed, and is hidden for events you type yourself.

### Fixed
- A weekly menu from a calendar puts each meal on its own day instead of filling the rows from Monday.
- The weather item shows the weather condition, not only the temperature.
- An agenda with more events than fit always says how many are missing ("+3 more").

## 0.1.29

### Changed
- The editor opens an item in the shape its library card shows: the screen it is on (portrait for a portrait screen), otherwise the shape most screens hang in.

## 0.1.28

### Changed
- Library cards show an item the way a screen shows it: the screen it is on (upright for a portrait screen, with its passe-partout), otherwise the shape most screens hang in. With originals on, the card shows the original laid out the same way, instead of the bare photo.

## 0.1.27

### Changed
- In the screens overview, a portrait screen's housing stands upright around its panel instead of staying landscape.
- "Original" for a photo with a passe-partout shows the passe-partout too, sharp, in the colours that screen can show.

## 0.1.26

### Changed
- The editor's screen frame turns upright with a portrait preview, hugging the panel, instead of staying landscape around it.

## 0.1.25

### Added
- Passe-partout: choose the photo's shape (as the photo, square, 4:3, 3:2, 5:4, 16:9, 3:4, 2:3, 4:5, 9:16), separately for landscape and portrait screens.
- Passe-partout colours yellow and red, and blue and green when a six-colour screen is added (four-colour screens show those in black).
- Edge line around the photo can be turned off; on dark mats it is white.
- Photo size goes down to 30%.

### Fixed
- The passe-partout switch was laid out wrongly in the editor.
- Quick changes to the passe-partout one after another are all saved.

## 0.1.24

### Added
- Passe-partout for photos: turn on a white or black mat in the photo's editor. The photo shows through a window in its own shape (landscape or portrait), a little above the middle as framers do; set how large it is with Photo size, separately for landscape and portrait screens. Drag and zoom still choose what shows in the window. Brightness and contrast change only the photo, so the mat stays clean.

## 0.1.23

### Fixed
- "Original" on a screen's page now shows the item before dithering laid out for that screen, in its own orientation and resolution, instead of the landscape source picture cut off.
- Change content shows upright tiles for a portrait screen, and tiles are no longer cropped.

## 0.1.22

### Added
- Photo framing: in a photo's editor, drag to choose what shows and zoom to cut closer, separately for landscape and portrait screens. Centre puts it back.
- Landscape/portrait switch above the editor preview.

### Changed
- Previews throughout the app (screen page, content list, activity, pickers, add-screen) show an item the way that screen shows it, in its own orientation.
- Text drawn by the energy and photo-with-clock templates is sized to fit any screen.

### Fixed
- Editing a photo with a clock no longer drops the clock.

## 0.1.21

### Added
- Blue and green in the drawing palette. They appear once you have a six-colour screen (the XIAO 13.3″ Spectra 6), and come out as their own colours there. Four-colour screens such as the PicPak show them in black.

## 0.1.20

### Added
- Portrait sheet for drawings: switch the sheet between landscape and portrait in the drawing tools. A new drawing starts in the shape most of your screens hang in. Turning a sheet that has something on it asks first, because it starts the drawing over.

### Fixed
- Drawings on the 13.3″ screen are sharp: the finished drawing is now kept at full size (1200 × 900, or 900 × 1200 in portrait) instead of only at 400 × 300.
- A drawing is never cut off on a screen of the other shape: it is shown whole, centred on its own background colour. Drawings made before this version keep their 400 × 300 picture, but are no longer cropped on portrait screens either.

## 0.1.19

### Added
- Activity tab on each screen: what happened on it, newest first, grouped by day.
- Each item that went onto the screen says why: its playlist, a rule, a button press, turning the screen, a rule that ended, or chosen by hand. A thumbnail shows the item.
- Check-ins in a row are folded into one line ("Checked in 4 times, 14:00–15:30"). Button presses, changed settings (in plain words) and renames are listed too.
- The tab shows how many things happened today. The last 300 events per screen are kept.

## 0.1.18

### Added
- Portrait screens. A screen can hang in landscape or portrait: choose it when adding the screen ("How it hangs"), in its Display tab or in Screen settings.
- In portrait, every template is laid out upright at 3:4: the weekly menu rows fill the height, the agenda shows more events, the clock bar sits at the bottom, and energy and sensor blocks are centred.
- Photos get their own upright crop. Turning a screen redraws what it shows straight away.
- Portrait screens show at 3:4 on Home, the Screens page and the screen's own page.

### Changed
- Photo originals are now kept whole (longest side up to 2400) instead of cropped to 4:3, so landscape and portrait screens can each take their own crop. Photos added earlier keep their 4:3 original.

## 0.1.17

### Added
- Screen profiles. Every screen now has its own panel profile: size, colours, connection and whether it has a button.
- A simulated XIAO 13.3″ screen with an E Ink Spectra 6 panel: 1600 × 1200, six colours (black, white, yellow, red, blue, green), Wi-Fi, no button. Add it under Add screen › Without a frame.
- Items are drawn again for each screen's own panel. Templates are drawn sharp at its resolution, with the same layout. Photos are dithered to its colours.
- The screen page shows the profile: model, panel size, colours, resolution and connection. Screens without a button have no Button tab.

### Changed
- New photos keep an original of up to 1600 × 1200 (never larger than the photo itself), so large screens get a sharp picture. Photos added earlier only have their 400 × 300 version and are enlarged on a large screen.

## 0.1.16

### Added
- Take a photo on your phone and send it straight to a screen, from the Add sheet or the Add content page.
- On a computer, Add content shows a QR code that opens E-Ink Studio on your phone, so you can pick a photo or take one there. Inside Home Assistant it opens the app's panel, so the phone may ask you to sign in to Home Assistant.

## 0.1.15

### Removed
- The "What should your screens show?" box on Home and Settings › AI. Add content works as before.

## 0.1.14

### Added
- Home has a "What should your screens show?" box. Pick a kind (Text, Notice, List, Weekly menu, Agenda, Photo) and a screen, and the editor opens ready to fill in.
- With an AI connected you can say it in your own words, for example "Shopping list: milk, eggs, bread on Kitchen". The AI proposes the item, the screens and the timing. The editor opens filled in, so you check it before anything is shown.
- In Home Assistant the box uses its AI Task (Settings › AI), so no key is needed in the app. Without one, Settings › AI lets you connect your own ChatGPT, Gemini or Claude API key. The key stays on the server and is never shown again.

## 0.1.13

- Every screen has its own page. Open it from a screen card on Home, or with Details in the Screens panel. "Screens" in the breadcrumb takes you back with the screen still selected.
- Overview shows what is on the screen (with the originals toggle), what plays next, which rules can interrupt it, its details and its check-in with the battery estimate.
- Content lists the playlist or item, with Show now per item and Change content.
- Display and Button edit the screen's updates, quiet hours, night mode, status light, orientation and button presses right on the page, with Try for each press.
- Identify and Show something now sit in the page header; ⋯ has Check in now and the full settings.
- Before your first screen, the welcome steps on Home sit beside three frames showing real example items from your library.

## 0.1.12

- Home has a welcome checklist (add a screen, choose what it shows, let it react) that ticks itself off from your real setup. Skip a step or hide it.
- Needs attention rows carry the action that fixes them, plus Later (hidden for a day). A low battery (40% or less) offers Check in hourly with the expected gain; an example rule that is off offers Turn on.
- The sidebar lists your sources (Home Assistant, Immich, ICS feed) with a status dot; a click opens them in Settings.
- Playlists has its own place in the sidebar.
- Screen cards on Home show what they show and when they next check in, plus battery and the kind of screen.

## 0.1.11

- Show originals now also works for text, agenda, menus and other illustrated items: you see the clean version before dithering, shown smooth instead of as panel pixels. A live refresh keeps it current.
- Colour across the app, from the panel's own inks: each content type has its own coloured icon (Add content, Library filters and item labels), a four-colour logo, coloured stat dots and attention marks on Home, and coloured steps on Rules. Works in light and dark.

## 0.1.10

- Change content never dead-ends: the picker starts with New item and Upload photo, and the Playlists tab with New playlist. After you make or upload something, the show-on step has the screen already selected, and you come back to Screens. A new playlist made from the picker plays on that screen straight away.

## 0.1.9

- Screens always has a screen selected: the first one, unless you pick another. No more empty panel.
- Library has a New item button next to Upload, to make text, a drawing, an agenda and more.

## 0.1.8

- Screens and Library are now separate. Screens shows your screens and what is on them; Change content opens the picker. Library is where you manage items and playlists.
- In Library, the ⋯ menu on an item has Show on…, to put it on one screen or all of them.
- Library has an Upload button, and you can drop a photo anywhere on the Library page.

## 0.1.7

- Library is now its own page: your library at full width, without the screens column. Showing something on a screen still happens from Screens.
- The screen chips on a playlist no longer show the browser's default button border, and clicking one opens that screen on Screens.

## 0.1.6

- Settings › Appearance now lets you choose the sidebar view: Full or Icons only. It stays in sync with the menu button in the sidebar.

## 0.1.5

- The space between Add content and the section icons in the collapsed sidebar now matches the expanded sidebar.

## 0.1.4

- The collapse button now works like the Home Assistant sidebar: a menu icon in front of the logo. When collapsed, only the menu icon and the section icons are shown.

## 0.1.3

- When the sidebar is collapsed, the counts for Screens, Library and Rules show as small round badges on the icons.
- More space between the collapse button and the menu icons.

## 0.1.2

- The sidebar can collapse to icons only with the button next to the name. Labels show as tooltips and stay readable for screen readers. The choice is remembered in this browser. The mobile layout is unchanged.

## 0.1.1

- The button that switches between originals and the screen version now sits at the far right of the library header and of "Your screens" on Home, with a thin outline, so it is easier to find.

## 0.1.0

PicPak Builder is now **E-Ink Studio**, with new technical names.

- Name: E-Ink Studio in the app, the Home Assistant sidebar and the integration. PicPak stays the name of the frames.
- New technical names: the Home Assistant app `eink_studio`, the integration `eink_studio` (actions `eink_studio.show`, `eink_studio.notify`, `eink_studio.ble_scan`, …, event `eink_studio_button`), the Python package `eink_studio`, the repository `bramboe/eink-studio`.
- Moving over: E-Ink Studio is a new Home Assistant app. On its first start it takes over the data that PicPak Builder 0.0.66 copied to the config folder (library, screens, playlists, rules, settings). It also removes the old `picpak` integration files; add the E-Ink Studio integration once after the restart, and delete the old PicPak entry.

## 0.0.66

Prepares the move to E-Ink Studio, the app's new name.

- On every start the app copies its data (library, screens, playlists, rules, settings) to `.eink_studio_move` in the Home Assistant config folder. E-Ink Studio is a new Home Assistant app and takes this copy over on its first start.

## 0.0.65

Fixes for phones and for the restart notice.

- Phones: the end of every page is no longer hidden behind the tab bar; the page now grows with its content. Toasts sit above the tab bar, and the selection bar on Screens stays below the top bar.
- Home on a phone: screens show two per row, and the tiles and lists are a bit more compact.
- "Restart Home Assistant" no longer stays on Home and in Settings after the restart. The PicPak integration now names its version when it calls the app; once the new version calls in, the notice goes.

## 0.0.64

A new home and an easier way to add content, built from the UI concept.

- New layout: a sidebar on desktop (Home, Screens, Library, Rules, with counts, and an Add content button) and a top bar with a tab bar on phones. The + in the tab bar opens a short sheet: a photo, make something, or add a screen.
- Home: a greeting, four tiles from your own data (screens up to date, lowest battery, next check-in, rules), your screens as small cards (click one to open it on the Screens page), and "Needs attention" with the action that fixes each row: Keep a screen that is being removed, open a screen with a low battery or out of reach, edit an item that could not refresh, restart Home Assistant after an integration update. "All good" when there is nothing.
- Add content is its own page: drop a photo, "Ready from Home Assistant" (agenda, weekly menu, reminders, sensor; in the Home Assistant app) and "Or make something".
- Where and when: after you save a new item or upload a photo you choose when it shows (from now on, for a while, in a playlist, or every day at a time as a rule) and on which screens, with a sentence that says what will happen. The done step says per screen when it changes (at its next check-in, or now for a simulated screen) and has Undo.
- One switch for originals: an icon button on Home and in the library shows photos as the original instead of as the screen shows them, everywhere, also on the screen cards. In the editor the "Show original" checkbox is now the same icon button.
- Restyle: black and white with hairline cards, so colour comes from the screens and your content. Dark mode follows.
- Search moved into the library header.

## 0.0.63

Completes the product owner's decisions in the screens and button handover (§12).

- Identify: a frame can show an identify image (a big number, its colour name and the four panel colours), also on stock firmware. In Add screen every discovered frame has Identify, which asks first because it replaces what the frame shows and takes about a minute. Screen settings has Identify for every screen; a simulator shows the image on its card for 15 seconds.
- Case colour from the serial number: a stock serial (D2 + unit id + N/W/B/R) sets the colour by itself.
- Add screen, setup step: the name comes from the area of the proxy that hears the frame best (else PicPak + the unit id), there is a Home Assistant area picker prefilled with that area, and a firmware panel (stock: works now over Bluetooth, PicPak Builder firmware "coming soon", backup first). The list says which proxy hears a frame by name.
- Removing with "Clear the screen" now waits for the screen: it gets a blank image at its next check-in (at once for a linked frame in reach) and is removed then. Until that it shows "Removing… (waiting for screen)" with Keep this screen, which brings its content and rules back. The dialog explains both choices.
- Battery impact next to Check in every and Connect over, in Screen settings and in the defaults for new screens: relative to the default, updated live, with why. Estimate until measured on a frame.
- The double-press row offers "No double press (single press acts at once)".
- Check-in intervals of an hour or more read as hours.

## 0.0.62

- Discovered frames: a placeholder serial number made of zeros (as the C6 test board sends) is no longer shown, and a serial that already starts with "SN" is not shown as "SN SN…".

## 0.0.61

- Adding a photo from a phone works again. Some phone browsers and the Home Assistant app sent a picked photo without its contents, so the server answered "Field required". The app now makes an in-memory copy of the photo first, scaled to at most 2400 px, which always uploads and is much smaller.
- If a photo still does not arrive, the message says so plainly instead of showing technical field errors.

## 0.0.60

- Add screen reads each discovered frame by itself, one at a time and read-only: model, firmware, battery, serial number, and whatever the frame offers in the standard Bluetooth Device Information service (manufacturer, model, serial, hardware, firmware). The list shows "Reading device info…" and then the details.
- When the frame names its case colour (in its model, name or serial), that colour is preselected. The known PicPak protocol has no colour field, so otherwise you still choose it.
- Add goes straight to setup when the info is already read, and never opens a second Bluetooth connection while a read is running.
- Screen settings has a new "Device info" section for real frames: model, manufacturer, serial number, hardware, firmware and Bluetooth address.

## 0.0.59

- Add screen works like adding a device in Home Assistant: a centred dialog instead of a side sheet, with no "step x of 4".
- It opens on what was found: a "Discovered" list that updates by itself (signal in words, which proxy, Add or Added), and "Simulated screen" under "Without a frame".
- Choosing a frame shows a connecting step, then one setup step with the frame's identity (hardware, firmware, battery), a name, the case colour and what to show first with a preview. Finish adds it.
- Clear messages when the search or the connection fails, with Try again or Back to the list. On a phone the dialog fills the screen.

## 0.0.58

- Rules never start empty: one example rule is added, switched off so it never takes over a screen by itself. In Home Assistant it uses your front door (door opens, show a notice until it closes); otherwise a morning agenda at 07:30. Try it with Test now. An empty Rules page offers "Add an example rule".
- Rules are easier to read: a three-step explainer (When, Show, Then), and each rule card reads as a sentence: "Front door opens", "shows … until it changes back", on which screens, then back to the playlist.
- Rule editor in the same three steps, with entity suggestions from Home Assistant, the entity's current state, and on/off explained. Standalone only offers time rules.
- Deleting an item that only an example rule uses also removes that example rule.
- Library cards: no grey edge around the preview, and the buttons line up at the bottom even when a name takes two lines.

## 0.0.57

- Settings: one spacing rhythm throughout. Group labels get room above them, fields sit 8 px under their label, and the Save row is set apart by a divider.
- Settings: removed the divider pressed under every card's description; cards and source rows have even inner padding.

## 0.0.56

- On this screen is reorganised so different kinds of actions no longer look the same:
  - The header holds what concerns the screen itself: its status, Preview playlist, Screen settings (gear) and Close.
  - The facts read as a list (showing, playlist, next, order, quiet hours, rules, status). Quiet hours and rules have small inline Edit/View links instead of buttons.
  - One action bar for changing what it shows: Change content (primary), Show something now, Pause.
  - Simulated screens get a separate "Round button" strip for single, double and long presses.
- Change content, Show something now and Split a photo use a picker with thumbnails, clear Items/Playlists tabs, a selected state and a short explanation. Double-click a choice to use it.
- Settings is rebuilt as cards with a purpose line and a section bar: a segmented theme choice, round-button defaults and behaviour in the app's field style with a saved/unsaved state, a Home Assistant status chip with a restart banner when needed, and sources as rows whose connect form opens only when needed.
- Quiet hours open in a small dialog with "Turn off". Library card buttons keep one height.

## 0.0.55

- New Home Assistant actions for a real PicPak, safe to use before any backup:
  - `picpak.ble_scan` lists Bluetooth devices that look like a PicPak (FF00 service or "picpak" in the name), with signal, proxy and advertisement data. It changes nothing.
  - `picpak.ble_probe` connects once and reads the GATT layout, every readable characteristic, and the stock getters (capability, device version, state, image list, display state). It returns the raw bytes, plus a parsed view where the simulator layout fits. Every command passes a read-only allowlist; uploads, deletes, renames, config writes and OTA data are refused in code and in tests.
- Fixed: a screen without an image yet (newly added, or right after the first start) collapsed to a small pill in the screens column.
- `picpak.ble_protocol_test` now stops after the device-version step unless the device reports hardware `C6-SIM`, because it uploads, deletes and sends OTA data. Use `ble_probe` on a real frame.

## 0.0.54

- Select a screen to see its current content, playlist order, next change, quiet hours and interrupting rules. Change content, jump, pause or show a temporary item independently on each screen.
- Screen cards now have one selection button. Screen settings, demos and simulated presses live in the selected screen panel. Library shortcuts can assign content immediately with Undo.
- Manage appearance, defaults for new screens, Home Assistant entity lists, ICS and Immich connections in Settings.

## 0.0.53

- Screens use large add choices, registered Home Assistant areas, and mobile layouts with two create tiles per row. Try a button action before saving its mapping.
- Split the HTTP API and browser UI by feature, centralise atomic storage and move the C6 sources outside the image context.
- Add version checks, linting and browser regression coverage to the release workflow.

## 0.0.52

- In Home Assistant, choose **Add screen → PicPak nearby · C6 test board**. Identify the board by reading its hardware and firmware version and link it without typing a Bluetooth address.
- Choose first content to transfer it to the board. Use **Manage → Send current preview to C6** for later transfers or retries. The C6 confirms the display command and keeps the image in RAM.
- Restart Home Assistant after the updated bundled integration is installed to load its new discovery and transfer actions.

## 0.0.51

- Add simulated screens with a name, case colour and initial content. Manage, reorder and remove screens from the Screens page.
- Set default and per-screen actions for single, double and long presses. Try them from the management sheet or use the simulated round button. Settings take effect at the next simulated check-in.
- The bundled Home Assistant integration exposes a Button event entity and emits picpak_button events. Physical discovery, stock frame identification and device firmware are scheduled separately.

## 0.0.50

- Every screen has a Demo button. It plays the screen's own playlist (or else the first playlist) right there in the app, one item every few seconds with the e-ink refresh flash, so you see how it will look. After one round the screen shows its real content again; Stop ends it early. Nothing is sent to the screen.

## 0.0.49

- A new installation also gets an "Examples" playlist with the example items (notifications stay out; they belong in rules). It plays on every screen that shows nothing yet, changing every hour, so there is content straight away. Examples added later via Settings get the playlist too, without taking over any screen.
- Deleting an item now also takes it out of its playlists (a playlist left empty is removed), instead of refusing. Items used by a rule still need the rule removed first.
- Selecting screens: a click selects just that screen; hold ⌘ or Ctrl (or Shift) to add or remove more. Clicking the only selected screen again clears the selection. On phones and tablets a tap still adds or removes, as they have no such key.

## 0.0.48

- Example items. The first time the library is empty, it is filled for you:
  - In Home Assistant, from your own data: a welcome note with your home's name, your most useful sensor (an outdoor temperature first), your first calendar and your shopping list, all kept up to date, plus a weekly menu (from a to-do list with "menu", "eten" or "meal" in its name, otherwise a sample). Missing sources are skipped.
  - Standalone: a note, an agenda, a shopping list, a weekly menu and a notification.
- It happens once: deleted examples do not come back. "Add examples" in Settings, or in an empty library, adds them again.
- New API: `POST /api/library/examples`.

## 0.0.47

- Drawing opens in the editor again; fullscreen is your choice, and fullscreen is always landscape (on an upright phone the drawing area turns a quarter).
- Leave fullscreen with a round X in the top-right corner. The fullscreen button in the tool bar hides while you are in fullscreen.
- Picked shapes and text get handles: drag a corner to resize (text scales its letters), the round handle above to rotate (Shift snaps to 15°), and each end of a line or arrow to move that end. Handles are sized for fingers.
- A new drawing starts on a blank sheet, without the date.

## 0.0.46

- Drawing always opens in fullscreen, with Save in the tool bar. On a phone held upright the drawing area turns a quarter so you draw in landscape; where the device allows it (browser fullscreen with orientation lock) the screen turns instead.
- Shapes and text are now movable objects on top of the pen drawing. The new Move tool picks one up (dashed outline) to drag it; while picked, the colour, size, fill and lettering buttons change it and Delete removes it (also the Delete key). Tap text with the Text tool to edit it. Today's date on a new drawing is a movable text object too.
- Objects stay movable after saving: the pen layer and the objects are stored next to the finished picture.

## 0.0.45

- Drawing tools: pen, line, arrow, rectangle, ellipse, text and eraser in one tool bar. Rectangles and ellipses can be outlined or filled; hold Shift for straight 45° lines, squares and circles. "Fill" is now called Background.
- Sharper drawing: the canvas works at three times the panel resolution (1200×900), so lines and text stay crisp in fullscreen. The panel still receives 400×300; a sharp working copy is kept so a drawing stays crisp when you edit it again.

## 0.0.44

- Drawing has a text tool. Tap Text, tap the canvas and type; Enter places the text (Shift+Enter for a new line), tapping elsewhere places it and starts a new one, Esc cancels. The pen colour and the three sizes apply, with Sans, Serif or Mono lettering. Undo removes placed text. The text box stays on its spot when the canvas changes size, for example in fullscreen.

## 0.0.43

- Drawing has a fullscreen mode: the canvas fills the screen on a dark stage with the tools along the bottom. It works inside the Home Assistant companion app too (no browser fullscreen permission needed). Leave it with the button or Esc; on a phone, turn it sideways for the largest canvas.

## 0.0.42

- The empty library no longer repeats the create tiles as starter cards; it shows one line pointing to the tiles, which open filled in.
- Maths, symbol and emoji fonts are left out of the typeface list.

## 0.0.41

- Full styling freedom. Every item has a Style section:
  - Colours per element, from the four panel colours: header, header text, background, text, and per type extras (day names, today's row and its text, checkboxes, dividers, sensor value, alert background and text, energy bar). "Automatic" picks a readable text colour; dividers can be off.
  - Typeface from the fonts installed in the app, weight (regular or bold; bold is simulated for families without a bold file), text size (small, medium, large) for lists, and header letters (UPPERCASE or as typed) for the weekly menu, which also gets an editable title.
- The app image now includes open-source fonts: DejaVu, Liberation, Inter, Roboto, Open Sans, Montserrat, Merriweather and JetBrains Mono. Before, "serif" and "mono" fell back to Pillow's built-in font. Existing items keep working: sans, serif and mono map to the best installed family.
- New Drawing item: draw with a finger, mouse or pen (works in the Home Assistant companion app) in black, white, yellow and red, with three pen sizes, eraser, background fill, undo and clear. It starts with today's date in the corner, and you can keep drawing on a saved drawing. Drawings render without dithering.
- New API: `GET /api/fonts` and `GET /api/designs/{id}/source`; `PUT /api/designs/{id}` accepts a new image for drawings.

## 0.0.40

- Fixed: after an update the browser could keep using the old app.js and app.css, so new features (such as the colour swatches from 0.0.39) did not appear. The page now links versioned asset URLs and tells the browser to revalidate the UI files.

## 0.0.39

- Colours are chosen with swatches of the four panel colours instead of fixed combinations. Any pairing is allowed, yellow on yellow included.
  - Text: text colour and background colour.
  - Agenda, weekly menu and reminders: header colour and header text colour. Header text "Automatic" picks white on black or red, and black on white or yellow.

## 0.0.38

- A second line also means smaller type. Rows in agendas and reminders stay 18 px on one line and switch to 15 px (down to 13 px) when they wrap. Headers shrink a little on one line, then use two lines at 16 px (down to 13 px). Sensor titles and weekly-menu rows follow the same rule.

## 0.0.37

- Long lines wrap instead of ending in "…". Headers shrink first (down to 15 px), then use a second line (down to 13 px). List rows in agendas and reminders wrap onto a second line and the list flows on; when it no longer fits, the panel shows "+N more". In the weekly menu only the long row wraps and shrinks; short rows stay full size. "…" is now only a last resort.

## 0.0.36

- Text always fits the panel. Every template shrinks the font first, then wraps (where there is room), and only then ends with "…". Lists use one size for all rows so they stay even. Applies to text notes, sensors, agendas, weekly menus, reminders and notifications.
- Sensor titles are shortened from long Home Assistant names: "Aqara - Temperature - Attic - Bedroom Temperature" becomes "Temperature", with "Attic Bedroom" on the detail line. The library name becomes "Temperature · Attic Bedroom".

## 0.0.35

- Suggested sensors prefer real climate sensors: temperatures reported by window or door contacts, leak sensors, kettles or CPUs rank lower, and living-room sensors rank higher.

## 0.0.34

- New UX principle: never start with an empty canvas. New items open filled in:
  - Sensor: the most useful Home Assistant sensor is picked (outdoor temperature first), with its name, value, unit and area, and live refresh every 15 minutes.
  - Agenda: your first calendar with its upcoming events. Reminders: your shopping list (or first to-do list) with its open items. Weekly menu: a sample, or a to-do list or calendar you choose.
  - An empty library shows starters instead of an empty message.
- Entity picker in Home Assistant style: search, area, current value and entity ID, with suggested sensors first. Replaces typing entity IDs; fields that come from Home Assistant are read-only and marked live.
- Sensors include binary sensors, shown as words (Open/Closed, Wet/Dry); timestamps are formatted. "Red alert screen" can be Automatic: red for problems such as leaks or smoke.
- The Sensor type only appears when PicPak Builder runs as a Home Assistant app.
- New API: `GET /api/home-assistant/sensors` and `POST /api/home-assistant/fill`. Live refresh and the editor now share one fill routine.
- Fixed: the Home Assistant calendar events endpoint failed because it did not pass its settings.
- The panel preview retries once when the connection drops.

## 0.0.33

- Form fields now follow the Home Assistant (Material) filled style: the label sits inside the field and turns blue on focus, with a 2px blue bottom line. This replaces the 0.0.32 field tweaks.
- Dropdowns open a Home Assistant-style menu instead of the browser's native list, with the current choice highlighted; template choices read as words ("Black / white", "Center").
- Sliders, file pickers and checkboxes use the app's primary colour.

## 0.0.32

- Refined form fields to match Home Assistant's filled controls, including hover, focus, placeholder, and disabled states.

## 0.0.31

- The Screens page and header now use the full window width instead of stopping at 1360 px.

## 0.0.30

- Rebuilt the interface after the approved design in `design/ui-redesign/demo.html`:
  - Screens are shown large, in their case colour, in a column with magnetic scroll (pull against a spring, the next screen falls into place); a row on phones.
  - Tap screens, then Show or Split an item: the selected screens preview it before you put it on them. Play a playlist on selected screens from the selection bar.
  - Compact photo upload with drag and drop, five create tiles, filter chips by type, library cards with an original-photo toggle, playlist membership menu and delete.
  - Playlists show their items as a numbered strip; rules show a card with preview, target screens and an on/off switch. Adding a screen uses a dialog with case colours.

## 0.0.29

- Restored the 0.0.24 app and integration (screens-and-rules interface with the first mobile layouts). Releases 0.0.25 to 0.0.28 are withdrawn.

## 0.0.24

- Improved mobile layouts across navigation, screen selection, upload, content creation, library cards, playlists, rules, and editors.
- Added safe-area spacing for notched phones, larger touch targets, mobile-sized form text, and a compact selection bar that stays within narrow screens.
- Prevented the upload controls and screen carousel from forcing horizontal page overflow on small phones.

## 0.0.23

- Replaced the four-tab interface with a responsive Screens and Rules workspace, item editor, original-photo preview, adjustment controls, and a flat-colour renderer for text and graphics.
- Added four simulator screen records, fixed-item and playlist assignments, split-photo preview and ordered assignment across up to four screens.
- Added independently advancing playlists with screen targets, ordering, pause/resume, intervals, and quiet hours.
- Added rule target screens, temporary display durations, immediate testing, and restoration of the previous screen assignment.
- Added scheduled Home Assistant refresh for calendar, to-do, and sensor items while preserving the previous frame if a source fails.
- Preserved `picpak.show` and `picpak.notify`, with optional target screen IDs and all-screen defaults.
- Passed all 52 unit/API tests, including renderer-reference, screen split, playlist, and rule coverage.

## 0.0.22

- Added `services.yaml` so Home Assistant documents the PicPak actions and stops logging an error at startup.
- Documented the V0.5.0 protocol simulator and its validated round trip.

## 0.0.21

- Requests without arguments (capability, GET-ALL, display state) now carry one `00` byte; the stock parser rejects frames shorter than 4 bytes, and the simulator enforces this.

## 0.0.20

- C6 firmware now simulates the PicPak V0.5.0 stock BLE protocol (`AA … FF` frames): capability, device version, name/config, image upload with MD5 commit, read-back, GET-ALL, DISPLAY, display state, delete, and OTA framing with per-packet ACKs. Images are kept in four RAM slots; the OTA path only counts and hashes data and never writes flash or reboots. Responses the reference does not document use simulator-defined layouts, marked [sim].
- Added `protocol.py` with V0.5.0 frame builders/parsers and unit tests.
- Added the `picpak.ble_protocol_test` diagnostic action: uploads the software simulator's current 30,000-byte frame over BLE, verifies it by reading it back, displays it, runs a simulated OTA exchange, deletes it, and returns a per-step report.

## 0.0.19

- C6 simulator firmware sends an explicit echo notification after every write: `EC seq char len payload xor`, only when the client has enabled notifications. A read never returns this header, so a received echo proves the notify path.
- Added the `picpak.ble_echo_test` diagnostic action (returns a response): subscribes to notifications, writes random bytes, waits for the echo frame, and reports success, latency, sequence number and any mismatch.

## 0.0.18

- Fixed Home Assistant app mode never being detected. The HA base image starts the app under s6-overlay, which does not pass `SUPERVISOR_TOKEN` to the start script; `run.sh` now loads the s6 container environment. This affected HA weather/calendar sources, HA-state rules, the restart notice and the integration URL default.

## 0.0.17

- The integration's config flow now defaults to the app's real internal URL. The app records its Supervisor hostname (for example `c05fdcf4-picpak-builder`, which depends on the repository) next to the installed integration; the old fixed `local-picpak-builder` default only worked for local installs.

## 0.0.16

- Home Assistant now pulls prebuilt images from GHCR (`ghcr.io/bramboe/{arch}-picpak-builder`) instead of building the app locally. A new workflow publishes amd64 and aarch64 images on every `v*` tag.
- Added a byte-for-byte renderer parity test against the JavaScript reference in `reference/image-pipeline.md`; all five test charts match exactly.
- Added the static inspection of official firmware V1.1.25 (`reference/official-firmware-v1.1.25.md`). The V0.5.0 BLE protocol notes are no longer assumed to apply to current stock firmware.
- Fixed an ICS API test that depended on today's date.

## 0.0.15

- Added Home Assistant Bluetooth discovery for connectable devices advertising the PicPak FF00 service, using HA's shared scanner so Bluetooth proxies can report RSSI and advertisement metadata.
- Added temporary `picpak.ble_read` and `picpak.ble_write` diagnostic actions. They resolve devices through Home Assistant Bluetooth and open a fresh GATT connection for each operation.
- ESP32-C6 GATT smoke test was built, flashed, and verified from an iPhone for discovery, connection, read, and write. Notification echo and HA-proxy discovery remain to be verified.

## 0.0.14

- `BYSETPOS` is applied to daily, weekly, monthly, and yearly recurrence periods, for example to select the last weekday of a month.
- Added a test for `BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1`.

## 0.0.13

- ICS exceptions with UID and RECURRENCE-ID are applied: moved events replace the original occurrence and cancelled occurrences are removed.
- Added tests for moved and cancelled instances in recurring events.

## 0.0.12

- Direct ICS feeds expand DAILY, WEEKLY, MONTHLY, and YEARLY recurrence, including ordinal BYDAY, BYMONTH, BYMONTHDAY, WKST, EXDATE, and RDATE.
- Cancelled single events are skipped; unsupported options and moved RECURRENCE-ID exceptions return an explicit error.
- Added tests for month-end, last Friday, leap day, yearly weekday, and exceptions.

## 0.0.11

- Direct ICS feeds expand daily and weekly RRULE events, with INTERVAL, COUNT, UNTIL, BYDAY, EXDATE, and RDATE.
- Unsupported recurrence frequencies or options return a clear error; events are not silently scheduled incorrectly.
- Added ICS tests for recurrence, exceptions, end boundaries, and unsupported rules.

## 0.0.10

- Saved designs now show whether automatic source refresh is enabled and flag a failed latest refresh.

## 0.0.9

- Added battery-life estimates based on user-measured capacity, sleep current, refresh charge and reserve.
- Estimate follows the playlist refresh interval and clearly labels its input basis; no default device consumption values are invented.
- Added pure formula tests and API tests for profile persistence and interval validation.

## 0.0.8

- Weather/calendar designs can opt into automatic source refresh every 15 minutes to 24 hours.
- Refresh supports one HA weather entity and one calendar source (HA calendar or direct ICS).
- Updated designs are re-rendered and the active simulator display is refreshed; source failures keep the last good frame.
- Added API coverage for refresh validation and the ICS refresh path.

## 0.0.7

- Direct ICS feed URL can be tested, stored privately and refreshed into the calendar template.
- `webcal://` links are normalized to HTTPS; redirects are rejected and feed responses are limited to 2 MB.
- Upcoming basic VEVENT summaries and dates are parsed; recurrence expansion remains delegated to Home Assistant calendars.
- Added ICS parser, private URL storage and connector API tests.

## 0.0.6

- Added a read-only Immich connector: test the connection, list recent photos, preview, and import a selected image.
- Immich API key is stored in the app data directory with owner-only file permissions and is never returned by the API.
- Added tests for Immich connection validation, secret storage, asset parsing and API import flow.

## 0.0.5

- Home Assistant weather entities can fill the weather template.
- Home Assistant calendar events can fill the calendar template, including ICS calendars already configured in HA.
- Browser-based local photo folder import creates saved BWRY designs (50 files, 100 MB total).
- New and deleted designs refresh playlist and rule selectors.
- Input tests added for local folder import and HA source validation.

## 0.0.4

- Added five BWRY templates with preview and save-as-design support.
- Added playlists with rotation intervals and quiet hours, plus time and HA entity rules.
- Added the Home Assistant service `picpak.notify` alongside `picpak.show`.
- Design deletion is rejected while a playlist or rule references it.
- CI runs unit and API tests and builds the standalone container.

## 0.0.3

- Added a Home Assistant integration config flow for the Builder API URL.
- Added status and current-design sensors for the software simulator.
- Added the `picpak.show` service to display a saved design on the simulator.
- Made the design ID visible in the UI so the HA service can use it.

## 0.0.2

- Save designs with a preview and the exact 30,000-byte BWRY framebuffer.
- List saved designs, download them as `.bin`, and delete them.
- Added a software PicPak simulator with current status, preview, and an action to display a design.
- Added dated GitHub research notes; full flash dumps and NVS backups are documented as separate backups.
- Added `python-multipart` for FastAPI upload and form endpoints.

## 0.0.1

- Initial skeleton: HA app with ingress panel, core health/info endpoints, and renderer for PicPak BWRY format.
# Unreleased

- Translate remaining application errors, UI fallbacks, and test fixtures into English.
- Keep the Immich API test isolated from external network access.
- Correct the recurrence error-message assertion. GitHub Actions now passes all 35 tests and builds the standalone Docker image.
