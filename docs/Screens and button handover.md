# Handover: adding and managing PicPak screens, and the button

Current product choices are recorded in [Decisions](Decisions.md).

**For:** the implementer (ChatGPT/Codex). **Status:** design only, nothing built yet. **Date:** 1 December 2026.
**App version at hand-over:** 0.0.50. **Scope:** only adding screens, managing them, and configuring the round button. Content, playlists, rules, drawing and styling are out of scope; do not change them.

Read first: `docs/UI redesign handover.md` (design system, settled decisions, the "never an empty canvas" principle in §2 item 12), `reference/device.md` (hardware facts, §6 button and wake, §8 identity, §12 BLE), `reference/config-engine.md` (the on-device Berry script), `docs/Build plan.md` (flash routes and backup rules).

---

## 1. Goal

Today a "screen" is a simulator record (`devices.json`, `kind: "simulator"`) with a name and a case colour. The *Add screen* dialog only creates simulators. There is no way to find a real PicPak, see its health, change how it behaves, or remove it.

After this work a user can:

1. **Add** a real PicPak (found over Bluetooth through Home Assistant) or a simulator, in a short guided flow that ends with content on the screen.
2. **See** each screen's health at a glance: battery, last seen, signal, firmware, what is on it, and whether changes are waiting.
3. **Manage** a screen in one place: name, area, content, behaviour, the round button, connection, maintenance, removal.
4. **Configure the round button** per press type (single, double, long press), with actions that work on the device and actions that reach Home Assistant.

---

## 2. Product decisions (settled)

1. **Two firmware modes, one screen model.**
   - *Stock firmware* (as shipped, V0.5.0 or V1.1.x): Builder can only push images over the stock BLE protocol (already simulated and tested, see `ble_protocol_test`). The button keeps its stock behaviour (press = refresh, long press = BLE mode). Button settings are shown but disabled with the reason.
   - *PicPak Builder firmware* (our own, flashed later, milestone M6): everything in this document, including the button.
   - The UI always shows which mode a screen is in, and what upgrading would add.
2. **Never update or flash a frame before a full flash dump exists** (Build plan). The add flow may *offer* the firmware install, but only through the backup-first path, and that path is out of scope to build now (show it as "Coming soon" with the explanation).
3. **The round button is ours to define** once our firmware runs, within hardware limits (§6). One gesture is reserved and cannot be reassigned: **hold 10 seconds = setup mode** (Bluetooth pairing, the same job the stock long press does). This is the escape hatch: a user can never lock themselves out by configuring the button.
4. **Screens sleep most of the time.** Changes made in the app are queued and applied at the next wake. The UI says so plainly ("Applies at the next check-in, in about 12 minutes"), never pretends a change is instant.
5. **Unreachable screens stay in the list** (see UI handover §12.2): status chip, last known image, queued changes. "Out of reach" only after several missed check-ins.
6. **Design language** stays Matter Builder / Home Assistant style as in the UI handover: cards, filled fields, HA-style dropdown menus, swatches, side sheets, no new visual vocabulary. English UI copy.
7. **Never an empty canvas** applies here too: the add flow prefills the name and area, and the new screen gets content straight away (the "Examples" playlist, or whatever the user picks).
8. **Simulators remain** first-class for testing and demos, marked *Simulated*. The simulator implements the same settings, including the button (with on-screen "press" controls), so the whole feature can be built and tested before real frames arrive.

---

## 3. Information architecture

```
Screens page (exists)
└─ Screens column (exists, large screen cards)
   ├─ Screen card  ── status chip, battery, ▶ Demo (exists), ⚙ Manage (new)
   └─ + Add screen (exists → becomes the add flow)

Add screen flow (new, side sheet, 4 steps)
Manage screen sheet (new, side sheet with sections)
```

No new top-level tab. Everything lives on the Screens page, as side sheets like the item editor.

---

## 4. Screen card changes (Screens column)

Keep the card exactly as it is (housing in case colour, panel image, label with name, colour and tags, magnetic scroll, Demo button, click and ⌘/Ctrl selection). Add:

- **Status chip** in the label row, before the existing tags. One of:
  - nothing (healthy and recently seen),
  - `Battery 18%` (red tag, from 20% down),
  - `Charging`,
  - `Waiting for screen` (changes queued),
  - `Out of reach · seen 14:02`,
  - `Setup needed` (found but not finished),
  - `Simulated` (subtle grey).
- **⚙ Manage** button: a small round button next to Demo (top-right of the housing), opens the Manage sheet. Same technique as the Demo button: a sibling of the card button, not nested inside it.
- **Battery** as a small icon with percent in the label row when below 50% or charging; hidden otherwise to keep the card calm.

---

## 5. Add screen flow

A side sheet titled *Add screen*, four steps with a step indicator. Back/Next in the sheet footer; Esc or ✕ cancels and leaves nothing half-created.

### Step 1: What are you adding?

Two large choice cards:
- **PicPak nearby** (default in HA mode). Subtitle: "Found over Bluetooth through Home Assistant."
- **Simulated screen** (default standalone, and the only one when not in HA mode). Subtitle: "For trying things out without a frame."

### Step 2a: Find (PicPak nearby)

- Instruction with an illustration of the frame: "Hold the round button for 3 seconds until the light blinks." (That puts a stock frame into BLE mode; our firmware advertises on a short press too, see §6.6.)
- A live list that fills as Home Assistant's Bluetooth integration and proxies report frames. Each row:
  - case colour dot and name from the serial (`PicPak D2AB12 · Black`; colour from the serial suffix N/W/B/R, `reference/device.md` §8),
  - firmware mode (`Stock V1.1.25` or `PicPak Builder 0.x`),
  - signal and the proxy that hears it (`Strong · Kitchen proxy`),
  - **Identify**: on our firmware, flashes the LED and draws a large number on the panel. On stock firmware, uploads an identify image (product decision): a large digit (1, 2, 3… per frame found), the colour name ("Black"), and a strip of the four panel colours along the bottom, so the user sees which frame is which and that all colours work. The UI warns it takes about a minute (~30 s upload plus ~20 s refresh) and replaces the current image; after adding, the chosen content goes on the screen.
  - **Choose**.
- Frames already added are listed greyed with "Already added".
- Empty state after 20 seconds: tips (closer to a Bluetooth proxy, press the button again, which proxies are online) and a **Try again** button. No empty canvas: the tips *are* the content.

### Step 2b: Simulated screen

Name and case colour (the existing dialog fields), nothing else.

### Step 3: Name and place

- **Name** prefilled: the HA area of the proxy that hears the frame best (`Kitchen`), else `PicPak` + the last four serial characters. If the name is taken, add a number.
- **Area**: HA area picker (HA-style select), prefilled the same way. The HA device gets this area.
- **Case colour**: shown as a fixed swatch from the serial. Only editable when the serial is unknown (simulators, or a frame whose NVS has no serial).
- **Firmware** panel (real frames only):
  - Stock: "Works now with images over Bluetooth. Installing PicPak Builder firmware adds the button settings, faster updates, and on-device playlists." Button **Install firmware… (coming soon)**, disabled, with a link to the backup-first explanation.
  - Ours: firmware version, and "Up to date" or an update offer.

### Step 4: First content

- Choice: **Examples** playlist (preselected when it exists), any other playlist, any single item, or "Leave empty for now" (last, not default).
- A live preview of the screen card with that content, so the user sees the result before finishing.
- **Add screen** finishes: the screen appears in the column (scrolled into view and selected), the HA device and entities exist, the content is assigned (queued if the frame is asleep).

---

## 6. The round button

### 6.1 What the hardware allows (facts)

From `reference/device.md`:
- One button on **GPIO2, active low**. It is also the **battery ADC input** (ADC1 channel 2); the firmware switches the pin between button mode and ADC mode. Battery reads must never run while a press is being measured.
- The device **deep-sleeps** and wakes on the button (GPIO2 low), on IMU motion (GPIO5 high, LSM6DS3TR-C), and on the RTC timer.
- One status **LED** on GPIO21.
- The IMU (LSM6DS3TR-C) has hardware tap, double-tap, tilt and wake-up detection. That makes "tap the frame" possible later without the button (§6.7).

So yes: with our own firmware we decide what each press does. With stock firmware we cannot (press = refresh, long press = BLE mode).

### 6.2 Press types

| Press | Detection | Notes |
|---|---|---|
| **Single press** | released before 700 ms, no second press within the double-press window | Default window 400 ms. If no double-press action is set, act on release with no waiting. |
| **Double press** | second press starts within 400 ms of the first release | Only listened for when an action is set; otherwise single presses would be delayed for nothing. |
| **Long press** | held 1–5 s | Fires on reaching 1 s (with LED feedback), not on release, so it feels responsive. |
| **Hold 10 s** | held ≥ 10 s | **Reserved: setup mode** (BLE pairing/advertising for Builder). Not configurable. LED pattern changes at 10 s so the user knows to let go. |
| Hold 30 s while plugged in | — | Reserved for a future factory reset. Do not implement now; keep the slot free. |

The thresholds are firmware constants for now, exposed later as "Advanced" if needed. Debounce 30 ms.

### 6.3 Waking from sleep (firmware notes)

The first press usually *wakes* the chip, so press timing starts before the app code runs:
- Read GPIO2 at the very start of `app_main` (before Wi-Fi, BLE, EPD, Berry). If it is still low, the press is ongoing: measure from wake time (`esp_sleep_get_wakeup_cause()` = GPIO, and the RTC timestamp of wake) to release.
- Measure the real boot-to-`app_main` latency on a frame. If it exceeds the double-press window, raise the window for presses that started from sleep, or document that a double press from deep sleep needs a slightly slower rhythm.
- Resolve the press type first, then do the battery read (ADC mode), then the action.
- Ignore presses while the e-paper is refreshing (a full BWRY refresh takes roughly 15–20 s, to be measured), except the reserved 10 s hold. Give LED feedback for an ignored press (one short blink).

### 6.4 Actions

Each press type maps to one action. The list is grouped in the dropdown:

**On the screen (work without a connection; need our firmware)**
- *Next item* (in the screen's playlist)
- *Previous item*
- *Show a specific item…* (item picker)
- *Switch to playlist…* (playlist picker)
- *Pause or resume the playlist*
- *Show status* (battery, signal, firmware, last sync, on the panel for 30 s, then back)
- *Refresh from Builder now* (wake the radio, fetch queued changes and the newest version of live items)

**In Home Assistant (need a connection; sent immediately if possible, else at the next check-in with the original press time)**
- *Send to Home Assistant* — fires an event that HA automations use (see §7). This is the generic, powerful option: a button press can toggle a light, start a scene, or anything else in HA.
- *Run a script…* (HA script picker; the app calls it when the event arrives, so no HA automation is needed for simple cases)

**Other**
- *Do nothing*

Defaults for a new screen (our firmware): **single = Next item**, **double = Show status**, **long = Send to Home Assistant**. Double press is on by default; the ~400 ms wait it adds to a single press is accepted (product decision). Every press type is still sent to HA as an event, whatever its action, so HA can react to all presses (see §7). The UI states this.

The user chooses all of this (product decision):
- **App Settings → "New screens"**: the default button mapping that every newly added screen starts with (same three rows as §6.5, plus "No double press" as an option for the double row to remove the wait). Changing it does not touch existing screens.
- **Per screen** in the Manage sheet (§6.5): overrides for that screen. A "Use defaults" link resets a screen to the app-wide mapping.

"On the screen" actions are fast only if the frames are already on the device. Our firmware keeps the frames of the screen's current playlist cached in the storage partition (stock layout has ~12 MB storage; a frame is 30,000 bytes), so next/previous needs no radio. Builder pushes the cache when the playlist changes.

Even a cached frame takes a full e-paper refresh (~15–20 s). The UI copy says so: "The screen takes about 20 seconds to change."

### 6.5 Button settings UI (in the Manage sheet, §8)

```
Button                                                    [Test ▸]
┌──────────────────────────────────────────────────────────────┐
│ ● Single press      [ Next item                       ▾ ]    │
│ ●● Double press     [ Show status                     ▾ ]    │
│ ━ Long press        [ Send to Home Assistant          ▾ ]    │
│ Hold 10 seconds     Setup mode (always)                       │
└──────────────────────────────────────────────────────────────┘
Every press is also sent to Home Assistant as an event.
```

- Each row: an icon for the press type, the label, and an HA-style select. Choosing an action with a parameter (*Show a specific item…*, *Switch to playlist…*, *Run a script…*) opens the matching picker inline below the row; the row then reads "Show item · Weekly menu".
- **Test**: per row a small "Try" button that runs the action now, from the app, on that screen, as if pressed. On a simulator it also animates the button on the housing.
- **Simulator:** the housing in the Screens column gets a small round button drawn at the real button's position. Click = single, double-click = double, hold 1 s = long. It runs the configured action and fires the HA event, exactly like a frame would.
- **Stock firmware:** the section is shown read-only: "Single press refreshes, long press starts Bluetooth mode. Install PicPak Builder firmware to choose what the button does."
- Pending state: after a change, the section shows "Applies at the next check-in (about 12 min)" until the frame confirms the new config version.

### 6.6 How the setting reaches the frame

- The button map is part of the screen's **device settings** (§9), versioned (`settings_version`).
- On each check-in the frame reports the version it runs; Builder sends the newer settings if needed. On the frame, the settings become part of the Berry policy script (`reference/config-engine.md`): button events are named triggers firing named actions, which is what that engine is for.
- Our firmware advertises over BLE for a short time after any button press (configurable later), so a press is also a "come and talk to me now" signal. That makes "Refresh from Builder now" and "Send to Home Assistant" quick when a proxy is near.

### 6.7 Later (not now)

- Motion and tap gestures from the IMU (double-tap the frame, lift the frame) as extra triggers with the same action list.
- Triple press.
- Per-time-of-day mappings ("at night, single press shows the agenda").

---

## 7. Home Assistant integration

Per screen, one HA device (already partly there for simulators). Add or adjust:

| Entity | Type | Notes |
|---|---|---|
| Button | **`event`** entity | Event types `single`, `double`, `long`. Attributes: `action` (what the screen did), `pressed_at`. Fires for every press. Usable directly in the HA automation editor's device triggers. |
| Battery | sensor (%, device class battery) | |
| Charging | binary sensor | |
| Last seen | sensor (timestamp) | |
| Signal | sensor (dBm), with the proxy as attribute | exists for the C6 (`BLE-signaal`); rename to `Signal` |
| Showing | sensor | current item name (exists as `Current design`; rename to `Showing`) |
| Playlist | select | choose the screen's playlist, or "None" |
| Refresh now | button entity | queues a refresh |
| Identify | button entity | flashes the LED (draws a number on our firmware) |
| Firmware | `update` entity (later) | only once firmware updates exist |

Also fire a bus event `picpak_button` with `device_id`, `screen_id`, `press`, `action`, `pressed_at`, so YAML users and Node-RED can listen without the entity.

Discovery: add a `bluetooth` matcher to the integration's `manifest.json` (service UUID `0000ff00-0000-1000-8000-00805f9b34fb`, and our firmware's own service UUID once defined), so HA's Bluetooth integration reports frames to Builder. Builder's add flow reads that list through a new app endpoint (§9), not by scanning itself: the app has no Bluetooth of its own and relies on HA's proxies (as `ble_protocol_test` already does).

Standalone mode (no HA): only simulators can be added. The "PicPak nearby" card is hidden, as are HA areas, HA events and the "In Home Assistant" actions (HA-only content is hidden outside HA, UI handover §2 item 13).

---

## 8. Manage screen sheet

Opened from ⚙ on a card (and from the screen's name in the selection bar). A side sheet, title = screen name (editable inline), subtitle = colour · area · firmware mode. Sections in this order, each a card:

1. **Overview**: large status line ("Showing *Weekly menu* · battery 64% · seen 3 min ago · next check-in ~14:30"), signal with proxy name, firmware mode and version, a small battery history spark line (last 7 days) when there is data.
2. **Content**: what plays here (item or playlist, with a change button using the same pickers as the content library), quiet hours for this screen (overrides the playlist's).
3. **Button**: §6.5.
4. **Behaviour** (our firmware; read-only text for stock):
   - *Check in every*: 5 / 15 / 30 / 60 min, 3 h. The user chooses (product decision; default 30 min). Next to the choice, show the battery impact (see "Battery impact" below).
   - *Night mode*: no check-ins between two times.
   - *Wake on motion*: on/off (IMU).
   - *Status light*: on press only / off.
   - *Mounted upside down*: rotates all content 180°.
5. **Connection**: proxy that hears it best, signal over time, and **Connect over**: *Bluetooth* (default) or *Bluetooth and Wi-Fi*. The user chooses (product decision), with the battery impact shown. Wi-Fi needs the network name and password once (provisioning method still open in the Build plan: Improv-BLE or varanu5's BLE provisioning; pick one in phase 4).
6. **Maintenance**: Identify, Refresh now, Download backup (when one exists), Firmware (stock: "Install… coming soon"), **Remove screen**.

Every change in sections 2–4 is queued for a sleeping frame and shown as pending in the section and on the card ("Waiting for screen").

**Battery impact** (for *Check in every* and *Connect over*). Show it as an estimated runtime next to the choice ("about 5 months on a charge"), and update it live while the user changes the setting. Explain in one line why:
- **Check-in interval**: every check-in wakes the radio. Shorter intervals mean fresher content but more wake-ups: 5 minutes uses roughly 12 times as many check-ins as 60 minutes. A new image costs far more than a check-in, because an e-paper refresh (~15–20 s) is the most expensive thing the screen does; a check-in with nothing new costs little.
- **Bluetooth vs Wi-Fi**: Bluetooth through a proxy draws little current and connects quickly, but sends slowly (~1 KB/s, ~30 s for a full image). Wi-Fi sends an image in about a second but needs a much higher current while associating, and this board browns out at high Wi-Fi transmit power (`reference/device.md` §11). Rule of thumb for the copy: Wi-Fi suits screens that change often or are far from a proxy; Bluetooth gives the longest battery life.
- The numbers come from the existing battery estimator (`/api/power-estimate`) with the measured power profile. Until a frame has been measured, show the estimate as relative ("about twice as long as 15 minutes") rather than in months, with "Estimate, not yet measured on your frame".

**Remove screen**: a confirm dialog with the screen name. It asks one question (product decision):
- *What should the screen show afterwards?*
  - **Keep the last image** (default): nothing is sent; the frame keeps its image and its firmware.
  - **Clear the screen**: the frame gets a blank (white) image at its next check-in, then stops checking in. Until then the screen stays listed as "Removing… (waiting for screen)" and can be cancelled. Only offered for frames on our firmware or reachable stock frames.

The HA device is removed once the removal completes. Playlists keep their other screens. (Restoring stock firmware is a separate, later maintenance action.)

**Reorder**: drag screens in the column (pointer and keyboard: grab with Space, move with the arrow keys). The order is saved and shown everywhere screens are listed.

---

## 9. Data model and API

### 9.1 Screen record (`devices.json`)

Keep current fields (`id`, `name`, `case_color`, `order`, `kind`, `assignment`). Add:

```jsonc
{
  "kind": "simulator" | "picpak",
  "serial": "D2AB12N",              // from NVS dev_sn; null for simulators
  "ble_address": "B0:A6:04:00:11:23", // BT MAC (base + 1); id for real frames = "picpak-" + serial or MAC
  "area_id": "kitchen",              // HA area, optional
  "firmware": { "mode": "stock" | "builder" | "simulator", "version": "1.1.25" },
  "settings": {
    "version": 3,
    "button": {
      "single": { "action": "next_item" },
      "double": { "action": "show_status" },
      "long":   { "action": "send_to_ha" }
      // actions: next_item, previous_item, show_item {item_id}, switch_playlist {playlist_id},
      //          toggle_pause, show_status, refresh_now, send_to_ha, run_script {entity_id}, none
    },
    "checkin_minutes": 30,
    "connection": "ble" | "ble_wifi",
    "night": { "from": "23:00", "to": "06:30" } | null,
    "wake_on_motion": false,
    "led": "on_press" | "off",
    "rotate_180": false,
    "quiet": { "from": null, "to": null }
  },
  "applied_settings_version": 2,     // reported by the frame; < settings.version = pending
  "status": { "battery_percent": 64, "charging": false, "last_seen": "…", "rssi": -61, "proxy": "Kitchen proxy" },
  "pending": [ { "kind": "settings" | "content", "since": "…" } ]
}
```

The status fields match the UI handover §12 "device status fields"; reuse those names.

### 9.2 Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/devices` | exists; returns the new fields |
| POST | `/api/devices` | exists (simulator); extend with `kind: "picpak"` + discovery token |
| PATCH | `/api/devices/{id}` | exists (rename only); extend to name, area, order |
| DELETE | `/api/devices/{id}` | new: remove a screen |
| GET | `/api/devices/discovered` | new: frames HA's Bluetooth reports that are not added yet (serial, colour, firmware mode, rssi, proxy) |
| POST | `/api/devices/{id}/identify` | new |
| POST | `/api/devices/{id}/refresh` | new: queue a refresh |
| PUT | `/api/devices/{id}/settings` | new: whole settings object, validated, bumps `version` |
| POST | `/api/devices/{id}/press` | new: `{ "press": "single" \| "double" \| "long" }`; runs the configured action (the Test buttons and the simulator button use this) |
| PUT | `/api/devices/order` | new: list of ids |
| GET/PUT | `/api/settings/new-screens` | new: app-wide defaults for new screens (button mapping, check-in interval, connection) |
| DELETE | `/api/devices/{id}?clear=true` | the remove dialog's "Clear the screen" choice; without `clear`, keep the last image |

Validation: action names from the fixed list; referenced items, playlists and scripts must exist; `checkin_minutes` from the allowed set; times as `HH:MM`. Reject the reserved 10 s hold in any payload.

The integration gets the device list from `/api/devices` (exists via the coordinator) and creates/updates entities per screen. Button presses from real frames arrive at the integration first (BLE). The integration forwards them to the app (`POST /api/devices/{id}/press` with `source: "device"`) and fires the HA event. Presses from the app's Test button go the other way.

---

## 10. Build order

Each phase ends releasable and tested. Follow the repo release flow (bump the version in the five places, CHANGELOG, tag, image build, HA update, `gh release create --latest`), and `git fetch` before choosing a version number.

1. **Model and Manage sheet, simulators only.**
   - Extend the screen record, the settings endpoint with validation, delete, reorder, and rename/area.
   - Build the Manage sheet with all sections; Behaviour and Connection show real values for simulators.
   - Add the card status chip and the ⚙ button.
2. **Button on simulators, end to end.**
   - Settings UI, `/press`, the simulator's housing button, all "on the screen" actions working on simulators.
   - HA `event` entity plus the `picpak_button` bus event for simulators, and *Run a script…*.
   - Unit tests for action validation and the press-to-action mapping.
3. **Add flow with discovery.**
   - Integration Bluetooth matcher, `/api/devices/discovered`, the four-step sheet, Identify (LED over the stock protocol if possible; otherwise only for our firmware).
   - Test with the ESP32-C6 test board: give its simulator firmware the PicPak service UUID and a fake serial, so it shows up as "PicPak nearby".
   - Stock frames show in the list and can be added in stock mode (images over BLE).
4. **Firmware button handling** (needs our firmware, after M6).
   - GPIO2 press detection as in §6.3, the settings version handshake, cached frames for next/previous, LED feedback, reserved hold, press events to the integration.
   - Prototype the press detection first on the C6 board's BOOT button, so timings are tuned before frames arrive.

Phases 1 and 2 need no hardware at all. Phase 3 needs only the C6 board. Phase 4 waits for frames and M6.

---

## 11. Acceptance checklist

- [ ] Add a simulator in under 20 seconds; it shows content immediately (Examples playlist preselected).
- [ ] With HA, a C6 board advertising as a PicPak appears in "PicPak nearby" within 10 s of a press, with colour, firmware mode and proxy; Identify works; adding it creates the HA device in the chosen area.
- [ ] Manage sheet: every section works on a simulator; changes on a "sleeping" simulator show as pending until applied.
- [ ] Button: each press type can be set to each action; Test runs it; the simulator's housing button triggers it; every press fires the HA event with the right type; the 10 s hold is never assignable; stock screens show the section read-only with the reason.
- [ ] Remove a screen: gone from the column, the playlists and HA; other screens unaffected.
- [ ] Reorder by drag and by keyboard; order persists.
- [ ] Standalone mode: no HA-only options anywhere.
- [ ] All copy in English; HA-style controls only; no layout regressions in the Screens column (magnetic scroll, Demo, selection).
- [ ] Tests for the new endpoints and validation; the existing 74 tests still pass.

---

## 12. Decisions by the product owner (1 December 2026)

1. **Button mapping**: the user chooses, app-wide for new screens in Settings and per screen in the Manage sheet. Defaults: single = next item, double = show status, long = send to HA (§6.4).
2. **Double press**: on by default; the ~400 ms delay on single presses is accepted.
3. **Wi-Fi**: the user chooses per screen (Bluetooth, or Bluetooth and Wi-Fi), with the battery impact explained next to it (§8).
4. **Check-in interval**: the user chooses per screen, with the battery impact explained; default 30 minutes (§8).
5. **Removing a screen**: ask in the remove dialog: keep the last image (default) or clear the screen (§8).
6. **Identify on stock firmware**: yes, with an identify image: big digit, colour name, four-colour strip (§5 step 2a).

Still open, not for this phase: the Wi-Fi provisioning method (Improv-BLE or varanu5) and the exact press thresholds after measuring wake latency on a frame.
