# PicPak Builder — UI Redesign Handover

Current product choices are recorded in [Decisions](Decisions.md).

30 November 2026 · for the developer or agent who builds this into the app

This document hands over an approved UI/UX redesign. The design was iterated with the product owner in an interactive demo and is now settled. Your job is to build it into the real app (`picpak_builder/app/picpak/ui/`) on top of the existing FastAPI core, and to extend the backend where the demo shows behaviour the core does not support yet.

## 1. Reference material

| What | Where |
| --- | --- |
| Approved interactive demo (single HTML file, no build step) | `design/ui-redesign/demo.html` |
| Demo photos (Wikimedia Commons, licences in `CREDITS.md`) | `design/ui-redesign/photos/` |
| Current app UI to replace | `picpak_builder/app/picpak/ui/index.html`, `app.js`, `app.css` |
| API and storage | `picpak_builder/app/picpak/main.py`, `schedule.py` |
| Renderer (BWRY, Atkinson) | `picpak_builder/app/picpak/render/__init__.py`, `render/templates.py` |
| Design language it is based on | Matter Builder design system: `bramboe/matter-builder-design-system` (`tokens.css`, `navigation.md`, `cards.md`, `forms.md`) |

Open the demo with a local server so the photos load:

```sh
cd design/ui-redesign && python3 -m http.server 8765
# then open http://127.0.0.1:8765/demo.html
```

Treat the demo as the visual and interaction specification. Its data is mocked in JavaScript; replace every mock with API calls. Port its CSS and markup freely. Its JavaScript is a reference, not production code: it re-renders whole lists and keeps all state in memory.

Do not copy the demo photos into `picpak_builder/`. They are under CC BY / CC BY-SA, not AGPL, and must not ship in the app image.

## 2. Product decisions (settled — do not revisit)

These came out of several rounds of feedback. Each one replaced an earlier attempt the product owner rejected.

1. **Own visual identity, not Tesserae.** Layout and components follow the Matter Builder design system (Home Assistant style). No beige or warm-cream backgrounds anywhere.
2. **Colours.** Primary UI colour is PicPak **blue** `#2a5a96` (dark theme `#8ab8f0`). Red, black, white and yellow appear only as panel/housing colours, plus red for destructive actions and alert tags. Full token list in §4.
3. **Header is light** (card colour with a bottom border), not black. Tabs are underlined in the primary colour.
4. **Home screen is two columns.** Left: the PicPak screens. Right: create new content, then the content library / playlists.
5. **Housing colours.** A PicPak exists in exactly four case colours: black, white, blue, red (last character of the serial: `N`, `W`, `B`, `R`; see `reference/device.md` §9). The front of each housing is **one solid colour** — no black inner bezel, no gradient, **no shadows**. The white housing gets a 1 px inset border so it does not disappear on the light background.
6. **Screens list scrolls on its own** and the page itself does not scroll on desktop. **No visible scrollbar** in the screens list. No 3D/tilt/fade/parallax effects, no colour-dot rail — those were tried and rejected.
7. **Magnetic scroll.** While scrolling, the cards feel *pulled* against a spring and *fall into place* past a threshold (algorithm in §6.4). Plain CSS `scroll-snap` was tried and rejected because it did not feel like this.
8. **No dropdowns in toolbars.** Actions with a choice are a button that opens a menu (`ha-button-menu` pattern). Assigning an item to several groups uses a checkbox menu plus chips. Filtering uses chips above the list. Filled selects only appear inside forms and the editor panel.
9. **Content is more than photos.** One library holds photos, text (typography), agendas, a weekly menu, reminder lists, sensor values and notifications. Text and graphics render **without dithering**; only photos are dithered.
10. **Notifications are rules, not playlist items.** A rule shows a notification or sensor on chosen screens for a while when something happens in Home Assistant, then returns each screen to what it showed before.
11. **Multiple playlists**, each with its own interval, playable on any set of screens, mixing content types.
12. **Never start with an empty canvas** (UX principle, 1 December 2026). Every create flow opens with something on the panel preview that the user can react to:
    - Home Assistant sources are picked for the user: the most useful sensor (an outdoor temperature first, then any temperature, then the highest-ranked live sensor), the first calendar, the shopping list (else the first to-do list). The item is filled from that source, named after it, and live refresh is switched on.
    - Without a source, the item opens with a sample (text, menu, list), never blank fields.
    - An empty library shows one line pointing to the create tiles; it does not repeat them as starter cards (tried in 0.0.34, removed in 0.0.42 because they duplicated the tiles).
    - Sources are chosen with an entity picker (search, area, current value), never by typing an entity ID. Fields that come from the source are read-only and marked *live*.
    - Exception: a new drawing starts on a blank sheet (a date stamp was tried in 0.0.41–0.0.46 and removed on request).
13. **Home Assistant-only content is hidden outside Home Assistant.** The sensor type needs the Supervisor; in standalone mode its tile, starter and source pickers do not appear.

## 3. Information architecture

Header (sticky, light): logo + "PicPak Builder" · tabs **Screens** and **Rules** (rules tab shows a count chip of enabled rules) · search field ("Search content", only visible on Screens) · theme toggle · Settings gear.

The old **Designs** and **Playback** tabs disappear: designs live in the content library with per-type editors, playback lives in playlists. Battery estimate and power profile move to Settings (gear).

### Screens tab (home)

| Left column (fixed width 300–380 px, own scroll) | Right column (own scroll) |
| --- | --- |
| Heading "Screens" + count chip | **Create**: photo upload drop zone, then five tiles: Text, Agenda, Weekly menu, Reminders, Sensor |
| One-line hint: tap a screen to select it; selected screens show the preview | **Selection bar** (sticky at top of the column) |
| Screen cards (housing + panel + label), magnetic scroll | Heading "Content" with segmented control **Library \| Playlists** |
| "Add screen" dashed card at the end | Library: type filter chips + card grid. Playlists: playlist cards + "New playlist" |

Below 880 px the page scrolls normally, the screens become a horizontal row (same magnetic behaviour on the x-axis), and the right column stacks underneath.

### Rules tab

Single column (max 920 px): page heading and one-sentence explanation, then rule cards. Floating action button bottom-right: **New rule** (Matter Builder "main action of a tab" pattern; only on this tab).

## 4. Design tokens

Use these exact values (they are in the `:root` block of the demo). Light is the default; dark applies under `prefers-color-scheme: dark` unless `data-theme="light"`, and under `data-theme="dark"`.

| Token | Light | Dark |
| --- | --- | --- |
| `--primary` | `#2a5a96` | `#8ab8f0` |
| `--primary-hover` | `#336ab0` | `#a3c8f4` |
| `--on-primary` | `#fff` | `#0d1d33` |
| `--bg` | `#eef0f2` | `#14181c` |
| `--card` | `#fff` | `#20262c` |
| `--fg` | `#141616` | `#f1f3f5` |
| `--mute` | `#566069` | `#bfc9d0` |
| `--line` | `#d8dee3` | `#3b464e` |
| `--fill` | `#eef1f4` | `#2b343b` |
| `--control` | `#6b7680` | `#9baab4` |
| `--chip` | `rgba(42,90,150,.11)` | `rgba(138,184,240,.16)` |
| `--ok` / `--okchip` | `#237038` / `rgba(67,160,71,.14)` | `#8dd6a1` / `rgba(67,160,71,.22)` |
| `--bad` / `--badchip` | `#a52229` / `rgba(219,68,55,.12)` | `#ff9a9e` / `rgba(219,68,55,.22)` |
| `--paper` (e-ink white, panels only) | `#cdcec6` | `#cdcec6` |
| `--radius` | `12px` | `12px` |

Fixed colours (both themes):

- Housings: black `#1d1e20`, white `#e9e9e5`, blue `#2c5891`, red `#b3352c`. Label text on housing: `#f4f5f3` (on white: `#3a3c3a`).
- Panel display palette (as measured, `render/__init__.py` `PANEL_COLORS`): black `#121412`, white `#cdcec6`, yellow `#caae3e`, red `#a43f37`.
- Tags on housings: preview `#2a5a96` on white text; alert `#b3352c` on white text; neutral tag white with dark text.

Type: system UI stack (`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`), 15 px base, headings weight 600. No web fonts — the app runs through HA ingress and must work offline. Icons are inline SVG `<symbol>`s (stroke 2, round caps), one meaning per icon.

## 5. Components

All measurements are in the demo CSS; this section names the parts and their rules.

### 5.1 Screen card

- Button element (`aria-pressed` = selected). Housing: solid case colour, radius 18 px, padding 16/16/36 px. Panel: 4:3, radius 4 px, `--paper` background, a 2 px rim in a 20 % darker shade of the housing colour. No shadows.
- Label inside the housing bottom: screen name (bold), case colour name (regular, 75 % opacity), and right-aligned tags.
- Tags: **Preview** (blue), playlist name with play/pause icon, split part `1/2`, **Notification** (red, bell icon).
- Selected: 3 px gap in `--bg` plus 3 px ring in `--primary`.
- Hover: lift 2 px. Content change: short e-ink "flash" on the panel (steps animation, black/paper/black/paper, 0.55 s). Respect `prefers-reduced-motion`.
- Empty panel text: "Nothing on this screen yet".

### 5.2 Create area

- Upload card: dashed 2 px border, icon in a tinted circle, title "Upload photo", one sentence, primary button "Choose photo". Drag-and-drop highlights the border in primary.
- Five tiles in a grid (5 columns, 3 under 1100 px, 2 under 600 px): icon in tinted circle, label, small descriptor (Typography / Live from HA / What we eat / Lists / Value from HA). Each tile opens the editor panel for a new item of that type.

### 5.3 Selection bar

Sticky card at the top of the right column.

- No preview: chip "n selected", names of selected screens, and a tinted button **Play playlist ▾** that opens a menu of playlists (each shows item count or "already playing") plus **New playlist**. With nothing selected it shows a hint instead.
- Preview active: border turns primary; chip "Preview", "<item> on n screens[, split]", text button **Cancel**, primary button **Put on screen(s)**.

### 5.4 Library card

Grid of cards (min 220 px). Order: thumbnail · header · chips · meta line · playlist row · footer (Matter Builder card order).

- Thumbnail: the panel rendering. Photos only: eye button bottom-right toggles **original ↔ panel version**; when showing the original, a small "Original" flag top-left.
- Header: name; chip "On n" if it is fixed on screens.
- Chips: type chip with icon (Photo, Text, Agenda, Weekly menu, Reminders, Sensor, Notification); green **Live · 30 min** chip for live types; red **In n rules** chip if used by rules.
- Meta line: photos show the credit or "Own photo"; live types show the source (e.g. `Family · calendar.family`).
- Playlist row: blue chips for each playlist containing the item, or "In no playlist"; button **Playlist** opens a checkbox menu (one checkbox per playlist, applied immediately) plus **New playlist with this item**.
- Footer: tinted **Show**, **Split**, and an icon button **Edit** (photos: inline brightness/contrast sliders with live re-dither and **Reset**; other types: the editor panel).
- Previewed card gets a primary border.

### 5.5 Type filter chips

Above the library: **All n**, then one chip per type that has items (with icon and count). Selected chip: tinted, check icon. Search in the header narrows the same list. Empty states name what was searched.

### 5.6 Editor panel (side sheet)

Right-side panel, max 470 px wide (full width on phones), scrim behind it, closes with ✕, Cancel, Escape and a scrim click. Focus moves into the first field and returns to the origin on close.

- Top: live preview — the panel inside a black housing frame. Updates on every input.
- Under the preview: chips. Live types: **Live · refreshes every 30 min** (or "daily at 06:00") and **≈ n refreshes per day** (1440 / interval minutes). Non-live: the type chip.
- Hint line: live types explain that each refresh takes ~19 s and costs battery; text types say letters render without dithering.
- Form fields per type (§7). Segmented controls for 2–4 exclusive options, swatch buttons for colour schemes, filled selects for longer lists.
- Footer: text button **Cancel**, primary **Add** (new) or **Save** (existing).

### 5.7 Playlist card

Editable name (inline input), status chip (Playing / Paused / Not in use), interval select, item count, "On <screens>", a horizontal strip of numbered thumbnails (the one currently showing has a primary border; hover reveals ← → buttons to reorder), primary **Play on selection**, **Pause/Resume** when in use, text button **Add content** (jumps to the library), and a destructive **Delete** that asks for a second click ("Sure?") within 3 s. Last card: dashed **New playlist** button; a new playlist gets focus on its name field.

### 5.8 Rule card

Header: bell icon in a tinted circle, rule name, entity friendly name, and an On/Off switch (disabled rules render at 62 % opacity). Body: thumbnail of what it shows, then a definition list — **When** `entity_id` + condition · **Show** item name + type chip · **On** screen chips with housing-colour dots · **For** duration, "then back to what was showing". Footer: tinted **Test now**, **Edit**, destructive **Delete** (second click to confirm).

### 5.9 Menus, toasts

- Menu: anchored under its button, closes on outside click, Escape, scroll and resize; arrow keys move focus; optional uppercase header; checkbox items use `menuitemcheckbox`.
- Toast: bottom centre, 3 s, states what happened ("Holiday is playing on 2 screens").

## 6. Behaviour

### 6.1 Selecting, previewing, applying

1. Tapping a screen toggles its selection. Deselecting the last screen cancels any preview.
2. **Show** on a library item sets a preview: every selected screen immediately renders that item, tagged Preview. Nothing is sent to hardware yet.
3. **Split** needs at least two selected screens. The image is divided into equal vertical slices in the order the screens appear in the list; each screen previews its slice and is tagged `i/n`.
4. **Put on screen(s)** commits: each selected screen gets a fixed assignment `{item, slice}`; this replaces a playlist on that screen. **Cancel** drops the preview.
5. Uploading a photo or adding an item while screens are selected immediately previews it on them.

### 6.2 Playlists

- A screen shows either a fixed item, a playlist, or nothing. Several playlists can be active at once on different screens.
- Playing a playlist on screens (from the selection bar menu or the playlist card) assigns it to all selected screens.
- Each playlist advances on its own interval; all screens on the same playlist show the same item. Pause stops advancing.
- An item can be in any number of playlists. Deleting a playlist clears it from screens that played it.

### 6.3 Rules and notifications

- A rule: name, HA entity, condition (text in the demo; see §8 for the real trigger), item to show, target screens, duration (1 min, 2 min, 10 min, 30 min, until the state changes), enabled.
- When triggered, each target screen shows the item with a red **Notification** tag; it overrides a preview, a fixed item or a playlist. After the duration the screen returns to exactly what it showed before.
- **Test now** triggers the rule immediately, switches to the Screens tab and shows a toast. (The demo shortens the duration to 9 s; in the app use the real duration, or offer a short test duration and say so.)

### 6.4 Magnetic scroll (screens list)

Take over wheel, touch and arrow-key scrolling for the screens list only. Native scrolling stays on the right column and on the page on phones.

- **Stops**: the scroll offset that puts each card (and the "Add screen" card) at the top of the list (minus the 6 px list padding), clamped to the scroll range and de-duplicated.
- **Threshold** `T = clamp(0.2 × card height, 48, 110)` px (card width on the horizontal phone row).
- **Pull**: accumulate input delta `pull`. Displayed offset = `stop[i] + 0.9·T·(1 − e^(−|pull|/T))·sign(pull)` — a spring that gets heavier the further you pull. At the first and last stop, input is damped to 45 % (rubber band).
- **Fall**: when `|pull| > T`, move to the neighbouring stop with ease-out-back (overshoot constant 1.05), duration `min(440, 240 + 0.45 × distance)` ms. Ignore wheel input for 80 % of that duration so trackpad momentum does not fly past several cards.
- **Release under threshold**: 150 ms after the last wheel event, spring back to the current stop with ease-out-cubic (no overshoot).
- **Mouse wheel**: one notch (≈100 px) exceeds `T`, so one notch = one card. `deltaMode` line/page are converted to pixels.
- **Touch**: pull follows the finger (no cooldown); on release a fling faster than 0.45 px/ms moves one card, otherwise settle to the nearest stop. Vertical list: `touch-action: none`. Horizontal phone row: `touch-action: pan-y` so the page still scrolls vertically, and vertical wheel input is left to the page.
- **Keyboard**: the list is focusable; ArrowUp/Down/Left/Right and PageUp/PageDown fall one card.
- Re-rendering the list must preserve the scroll offset. `prefers-reduced-motion`: jump without animation.

## 7. Content types and rendering

### 7.1 Rendering rule

- **Photos**: resize/crop to 400 × 300, then BT.601 nearest colour + Atkinson dithering exactly as `render_rgb` does now (byte-for-byte parity is tested in `tests/test_render_golden.py` — keep it passing).
- **Everything else** (text, agenda, weekly menu, reminders, sensor, notification): draw in the four logical colours, then map each pixel to the nearest palette colour **without error diffusion**. This keeps letters crisp. Add a `render_flat(rgb)` next to `render_rgb` and a golden test for it.
- The preview PNG shows panel colours (`PANEL_COLORS`); the frame stays 30,000 bytes, flipped and packed as today.

### 7.2 Types, editor fields and layouts

The demo's `RENDER` object draws each layout at 400 × 300; port those layouts to Pillow in `render/templates.py`. Header bars are 56 px; body text 19–21 px; times and labels bold.

| Type | Live | Editor fields | Layout |
| --- | --- | --- | --- |
| Photo | no | name; inline brightness (−80…80) and contrast (−60…90) | Dithered photo; original kept for the eye toggle and re-dithering |
| Text | no | name, text (≤140 chars), typeface (Clean sans / Classic serif / Mono), size (S/M/L/XL = 30/42/58/80 px), alignment, colour scheme (black on white, red on white, white on black, white on red, black on yellow, yellow on black) | Word-wrapped, vertically centred, clipped to the panel |
| Agenda | yes | name, HA calendar entity, show (today / today and tomorrow), header colour (red/black), refresh interval | Header bar with weekday + date and calendar name; rows "time · title"; optional "TOMORROW" section |
| Weekly menu | yes | name, source, highlight today (yes/no), refresh interval | Black header "Weekly menu · week N"; seven rows Mo–Su; today on a yellow band with the day in red |
| Reminders | yes | name, list, show max (4/6), refresh interval | Red header with list name and open count; rows with an empty checkbox square |
| Sensor | yes | name, HA entity, refresh interval | Entity name, huge value, unit in red, one sub-line, "updated HH:MM"; an alert state inverts to white on red |
| Notification | no | name, title, subtitle | Red bar with "!" badge and "NOTIFICATION", big title (≤3 lines), subtitle, time |

Refresh intervals: 15 min, 30 min, 1 hour, 3 hours, daily at 06:00.

The existing templates map as follows: `photo` → Photo; `notification` → Notification; `weather_calendar` → split into Agenda (and a later Weather type); `energy` → Sensor; `photo_clock` stays available but is not in the create tiles yet.

### 7.3 Data sources (be honest about these)

The demo's sources are illustrative. Build on what Home Assistant actually offers:

| Type | v1 source | Notes |
| --- | --- | --- |
| Agenda | HA `calendar.*` entities (already supported: `/api/home-assistant/calendars/{id}/events`) and the existing direct ICS feed | |
| Reminders | HA `todo.*` entities (`todo.get_items` service) | Covers HA shopping list, Local To-do, and synced reminder integrations |
| Sensor | Any HA entity state + `unit_of_measurement` + `friendly_name` | Let the user pick an attribute later |
| Weekly menu | A HA `todo.*` or `calendar.*` the user picks, or manual entry of seven lines | Picnic/AH recipe sources are a later integration; do not promise them in the UI until they exist |
| Rules trigger | HA state change of an entity | Extend the existing `state` trigger (§8) |

Live items re-render on their interval through the existing scheduled refresh (`_refresh_dynamic_designs` in `main.py`), generalised from `weather_calendar` to every live type. On a source error keep the last good frame and show the error on the card (as today).

## 8. Backend changes

### 8.1 What exists

- One software **simulator** device (`/api/devices`, `/api/devices/simulator/show|preview|frame`).
- **Designs**: stored as `frame.bin` + `preview.png` + `design.json` (template id and values, optional `source_refresh`). The original image is **not** kept.
- **Playlists**: `design_ids`, `interval_seconds`, quiet hours, `enabled`; **only one enabled at a time**, hard-wired to `device_id: "simulator"`.
- **Rules**: trigger `time` or `state` (`entity_id`, `to_state`), one `design_id`, quiet hours, `enabled`; they act on the simulator.
- Sources: HA weather/calendar entities, ICS, Immich, local folder import.

### 8.2 What the redesign needs

| Area | Change |
| --- | --- |
| Devices | A device list. Each device: `id`, `name`, `case_color` (`black`/`white`/`blue`/`red`, from the serial suffix when a real frame is known), `order`, `kind` (`simulator` now, `picpak` later), and an `assignment`: `null`, `{type:"item", item_id, slice:{index,count}\|null}` or `{type:"playlist", playlist_id}`. Seed several simulated devices for development; keep one simulator per device rendering its framebuffer. |
| Items | Rename the concept "design" to **item** in the UI (API can keep `designs`, add `type`). Store `type`, `name`, `config` (the editor fields), `adjust` (brightness/contrast for photos), and for photos the cropped **original** (`original.png`, 400×300) so the eye toggle and re-dithering work. |
| Rendering | `render_flat` for non-photo types (§7.1). Re-render on edit and on live refresh. Endpoints: `GET /api/designs/{id}/original` (photos), `PUT /api/designs/{id}` (name/config/adjust → re-render). |
| Split | Slicing happens per device at send time: crop the 400×300 item into `count` equal vertical strips, scale each strip back to 400×300 before the 30,000-byte pack. |
| Playlists | Allow many enabled playlists. Remove the "only one enabled" rule and the fixed `device_id`; devices point to playlists instead. Keep quiet hours. Add `position` (current index) per playlist. |
| Rules | Add `target_device_ids`, `duration` (`60`, `120`, `600`, `1800` seconds or `"until_change"`), and keep `design_id` + `trigger`. On trigger, store an override per device `{item_id, until, rule_id}`; when it ends, restore the previous assignment. Add `POST /api/rules/{id}/test`. |
| Preview | Preview is UI-only state; nothing is sent until **Put on screen(s)**. |
| HA integration | Expose one sensor/entity per device (current item, assignment) instead of only the simulator; keep `picpak.show` / `picpak.notify` working (target device optional, default all). |

Keep all paths relative so HA ingress keeps working, keep the vanilla-JS/no-build-step UI (`docs/Build plan.md`), and keep tests green.

## 9. Copy and language

The app UI and repository documentation are in **English**; the demo copy is Dutch because it was reviewed in Dutch. Use English strings in the app, translated from the demo's wording (examples below), and structure them so a Dutch translation can be added later.

| Demo (NL) | App (EN) |
| --- | --- |
| Schermen / Regels | Screens / Rules |
| Foto uploaden · Kies foto | Upload photo · Choose photo |
| Tekst · Agenda · Weekmenu · Herinneringen · Sensor | Text · Agenda · Weekly menu · Reminders · Sensor |
| Inhoud · Bibliotheek · Afspeellijsten | Content · Library · Playlists |
| Tonen · Splitsen · Bewerken | Show · Split · Edit |
| Op schermen zetten · Annuleren | Put on screens · Cancel |
| Afspeellijst afspelen | Play playlist |
| In geen afspeellijst | In no playlist |
| Live · elke 30 min · ≈ 48 verversingen per dag | Live · every 30 min · ≈ 48 refreshes per day |
| Nu testen · Nieuwe regel | Test now · New rule |
| Melding | Notification |

Error and empty states follow the Matter Builder rules: say what happened and how to fix it; empty states have an icon, a title, one sentence and an action.

## 10. Implementation plan

Ship in small releases (bump version in `config.yaml`, `app/picpak/__init__.py`, the integration `manifest.json`; tag `vX.Y.Z`; CI publishes GHCR images).

| Step | Scope | Done when |
| --- | --- | --- |
| 1 | Tokens, header with Screens/Rules tabs, two-column layout, own column scrolling, Settings holds battery/power profile | Layout matches the demo in light and dark, desktop and 400 px phone width |
| 2 | Device model + several simulated devices, housing cards with case colours, selection, magnetic scroll | Scroll behaviour matches §6.4 with wheel, trackpad, touch and keys |
| 3 | Items: keep originals, eye toggle, inline photo edit with re-dither, library cards, type chips, search | Existing designs migrate (missing original → toggle hidden) |
| 4 | Preview / apply / split per device | Split across 2–3 screens previews and commits per slice |
| 5 | `render_flat` + Text and Notification editors in the side panel | Golden test for flat rendering passes |
| 6 | Live types: Agenda (HA calendar/ICS), Reminders (HA todo), Sensor (HA entity), Weekly menu (todo/calendar/manual); generalised scheduled refresh | Live chip, refresh estimate and source errors visible on cards |
| 7 | Multiple playlists, checkbox menu, playlist cards, play on selection | Two playlists run on different screens at their own intervals |
| 8 | Rules with targets, duration, override/restore, Test now, FAB | A test notification shows on its screens and restores after the duration |
| 9 | HA integration per device | Entities per device in HA; `picpak.show`/`notify` accept an optional target |

## 11. Acceptance checklist

- [ ] No beige; primary is blue; header is light; housings are solid, shadowless, four colours only.
- [ ] Desktop: page does not scroll; screens column and right column scroll independently; no scrollbar in the screens list.
- [ ] Magnetic scroll: pulling resists, passing ~20 % of a card drops the next one into place with a small overshoot, releasing early springs back; one wheel notch = one card; trackpad momentum does not skip several cards.
- [ ] No toolbar dropdowns; playlist choice and membership use menus; type filtering uses chips.
- [ ] Photos are dithered; all other types are crisp (flat).
- [ ] Original/panel toggle works for photos; editing re-dithers live.
- [ ] Split previews and commits per slice in list order.
- [ ] Several playlists can play at once; an item can be in several playlists.
- [ ] A rule test shows the notification on its screens with the red tag and restores afterwards.
- [ ] Keyboard: all controls reachable, visible focus, menus and the side panel close with Escape and return focus.
- [ ] `prefers-reduced-motion` disables the flash and scroll animations.
- [ ] Works inside HA ingress (relative URLs) and standalone; no external network requests from the UI.
- [ ] Existing tests pass; new golden test for flat rendering; API tests for devices, multi-playlist and rules with targets.

## 12. Later — do not build yet, but keep the device model ready

These ideas are approved for a later release. Do not build their UI now, but include the device status fields below in the step 2 device model so they can be added without a migration.

Device status fields: `battery_percent` (last reported, nullable), `charging` (bool, nullable), `last_seen` (timestamp), `expected_checkin_seconds`, `status` (`ok` / `sleeping` / `unreachable` / `battery_empty`), `shown_item` (what was last delivered successfully) and a `pending` queue of assignments not yet delivered.

### 12.1 Low-battery icon on top of the image

- When a screen's battery drops to about **20 %**, the Builder composites a small **battery-charging icon** (≈28 px, red on a white plate, top-right corner) onto every frame it sends to that screen, on top of whatever item or playlist it shows. It stays until the battery is above **30 %** or the screen reports charging (hysteresis, so it does not flicker).
- It is an overlay at send time, never baked into the item. E-ink keeps the image without power, so the warning remains visible on the wall even after the battery dies.
- Prefer adding it with the next scheduled refresh; send one extra refresh only if the next one is far away. Do not wait until 5 %: a full refresh takes ~19 s and can fail on an almost empty battery (see `docs/Transmit brownout mitigation.md`). Optionally lengthen that screen's refresh interval while low.
- Battery comes from the device: V0.5.0 device-info (`0x08`) reports voltage and percentage; V1.1.x has `battery_percent`. Store it on every contact.

### 12.2 Unavailable screens: show status, do not deactivate

- Do **not** grey out, hide or remove an unreachable screen from playlists. It stays in the list and stays selectable.
- Show a text status chip on the screen card (not colour alone): **Battery empty**, **Out of range · last seen 14:02**. The panel shows `shown_item`, i.e. what the screen really displays.
- Assignments made while it is unreachable are queued and marked **Waiting for screen**; they are delivered when it returns. Playlists keep running for other screens; a returning screen jumps to the playlist's current item.
- Disable only actions that need live contact, with an explanation (for example a rule test: "Hall is out of range; the notification shows when it is back").
- A PicPak **sleeps** most of the time; that is normal. Mark a screen unreachable only after it misses several expected check-ins, and mark battery empty from the last battery reading plus missed check-ins, never from a single missed contact.

## 13. Open points for the product owner

- Weekly menu source beyond manual/todo/calendar (Picnic, AH) — a later integration.
- Whether quiet hours stay per playlist/rule or move to per device.
- A Dutch UI translation after the English strings are in place.
