# Actions review — PicPak Builder v0.0.53 (2 December 2026)

**For:** the implementer (ChatGPT/Codex), with decisions from the product owner. **Status:** implemented in v0.0.54 (PR #2). Library import/export remains a later feature.
**Based on:** `main` at `b7ec9b4` (v0.0.53, after PR #1), walked through in a browser against a simulated Home Assistant.
**Question from the product owner:** what is the difference between *Settings* (top right) and *Add screen*? Settings should be central. The screen cards are too busy. It is unclear what is loaded on a screen, and there is no place to manage that once you tap a screen. Two sections, "Content" and "Content loaded on screen"?

**Short answer:** yes. The app has grown one action at a time, so the same job can now be done in up to five places, each with different rules. This review lists every action, shows the overlaps, and proposes one clear structure: **Settings** for the app, **Screen settings** for one device, an **On this screen** panel for what a screen shows, and the **Content** library for everything that can be shown.

---

## 1. Every action today

| Where | Action | What it does |
|---|---|---|
| **Header** | Search content | Filters the library and playlists |
| | ◐ Light or dark | Toggles the theme |
| | ⚙ Settings | Opens a small dialog: a privacy note, **New screens** (opens the Manage sheet in "defaults" mode), **Add examples** |
| **Screen card** | Click / ⌘-click | Select one / add or remove a screen |
| | ⚙ (hover) | Opens **Manage screen** |
| | ▶ Demo (hover) | Plays a playlist preview on this card |
| | ● round button (simulators) | Simulates a press |
| | Tags | *Simulated*, playlist name (not clickable) |
| **Screens column** | + Add screen | Four-step add flow |
| **Selection bar** | Play playlist ▾ | Assigns a playlist to the selected screens immediately |
| | Clear | Clears the selection |
| | Cancel / Put on screens | Confirms a preview started from a library card |
| **Create area** | Upload a photo | Adds a photo; with a screen selected it also starts a preview |
| | Six create tiles | Open the item editor |
| **Library card** | 👁 | Show the original photo |
| | + Playlist ▾ | Add to or remove from playlists |
| | Show | Preview on the selected screens, confirm in the selection bar |
| | Split | Same, split over 2–4 screens |
| | ✎ / 🗑 | Edit / delete |
| **Playlists tab** | Play on selected | Assigns the playlist immediately |
| | Pause / Resume, Edit, Delete | |
| | + New playlist | |
| **Manage screen sheet** | Overview (name, area), **Content (Showing)**, quiet hours, Button, Behaviour, Connection, Maintenance (check in now, remove) | Save / Cancel |
| **Rules tab** | New rule, Test now, Edit, Delete, on/off | |

---

## 2. What goes wrong

1. **Three kinds of "settings" without names that tell them apart.**
   - *Settings* (header) is app-wide, but holds only a note, "New screens" and "Add examples".
   - "New screens" opens the per-screen Manage sheet with half its sections hidden, so it looks like a screen but is not one.
   - *Manage screen* (⚙ on a card) mixes device settings (button, check-in, connection) with content (Showing, quiet hours).
   - *Add screen* is a device action that sits in the screens column, which is correct, but nothing explains how it differs from Settings.
2. **Putting content on a screen can be done in five places, with three different rules.**
   - Immediate: selection bar *Play playlist*, *Play on selected* in the Playlists tab.
   - Preview, then confirm: library card *Show* and *Split*, and uploading a photo with a screen selected.
   - Save in a sheet: Manage screen → *Showing*.

   Users cannot predict whether a click changes the screen.
3. **Nothing shows what a screen is running.** A selected screen only shows "1 selected · Living room". You can see the current image and a playlist tag. You cannot see what comes next, the playlist order, the interval, quiet hours, or which rules can interrupt it, unless you go to the Playlists tab and work it out.
4. **The screen card does too much.**
   - Interactive: select, ⌘-select, ⚙, Demo and the simulator button.
   - Labels: name, colour word, *Simulated*, playlist tag.

   Two of the buttons only appear on hover, so they are hard to find (the ⚙ in particular), and on touch screens they cover the image.
5. **Library cards carry six actions each** (👁, + Playlist, Show, Split, ✎, 🗑) plus chips. Repeated over many cards, the library reads as a wall of buttons.
6. **Several actions depend on a selection without saying so.** *Show*, *Split* and *Play on selected* do nothing until you select a screen, then show a toast.

---

## 3. Proposed structure

Four places, each with one job:

| Place | Job | Opened from |
|---|---|---|
| **Settings** | Everything that applies to the whole app | ⚙ in the header |
| **Add screen** | Adding a device | + Add screen at the end of the screens column |
| **On this screen** | What the selected screen shows, and changing it | Selecting a screen (opens in the right column) |
| **Screen settings** | How one device behaves: name, area, button, check-in, connection, maintenance | ⚙ inside *On this screen* |
| **Content** | Everything that can be shown: library and playlists | Always in the right column |

### 3.1 Layout

```
┌ Header: PicPak Builder · Screens | Rules ··············· Search ·· ⚙ Settings ┐
├──────────────┬───────────────────────────────────────────────────────────────┤
│ Screens      │  ON THIS SCREEN — Living room          [▶ Demo] [⚙ Screen settings]│
│ ┌──────────┐ │  ┌───────────┐  Playing: Examples · changes every hour        │
│ │ (image)  │ │  │  current  │  Now 1/5 Welcome · next: Temperature (14:00)   │
│ │ Living ▶ │ │  │  image    │  [1][2][3][4][5]  ← order, click to jump        │
│ └──────────┘ │  └───────────┘  Quiet hours 23:00–07:00 · 1 rule can interrupt│
│ ┌──────────┐ │  [Change content]  [Pause]  [Show something now ▾]            │
│ │ Kitchen  │ │ ───────────────────────────────────────────────────────────── │
│ └──────────┘ │  CONTENT                                       Library|Playlists│
│ + Add screen │  Upload · Text · Drawing · Agenda · Weekly menu · Reminders …  │
│              │  [filters]                                                     │
│              │  ┌card┐ ┌card┐ ┌card┐   card primary action follows selection: │
│              │  │    │ │    │ │    │   "Show on Living room" / "Add to Examples"│
└──────────────┴───────────────────────────────────────────────────────────────┘
```

- **No screen selected:** *On this screen* collapses to one line, "Select a screen to see and change what it shows", and the library works as now.
- **Several screens selected:** the panel becomes *On 3 screens*, with what they have in common ("All play Examples" or "Mixed"), and the actions *Change content*, *Split a photo across these screens* and *Demo*.

### 3.2 On this screen (new, replaces the selection bar)

**Shows:**
- the current image, large;
- the source: a fixed item, a playlist, or "Rule active until 14:10";
- for a playlist: the numbered strip with *now* marked and the time of the next change;
- quiet hours;
- how many rules can interrupt this screen (a link to the Rules tab, filtered);
- status (battery, last seen, waiting changes) in one line.

**Actions (all apply immediately, with an Undo toast):**
- **Change content** opens a picker with two tabs, *Items* and *Playlists*. The screen card previews whatever you point at; *Use* applies it. This replaces *Showing* in the Manage sheet, *Play playlist ▾* in the selection bar and *Play on selected* in the Playlists tab.
- **Show something now ▾** shows one item temporarily (until the next playlist change, 1 hour, or until you return it), without leaving the playlist.
- **Pause / Resume** the playlist on this screen only.
- **Jump** by clicking a number in the strip.
- **▶ Demo** moves here from the card.
- **⚙ Screen settings** moves here from the card.
- For simulators: **Press: single · double · long** moves here from the card's round button.

*Content loaded on screen*, as the product owner put it, is exactly this panel. It answers "what is on it, what comes next, and how do I change it" in one place.

### 3.3 Screen card (decluttered)

- **Shows:** the image, the name, and **one** status chip, chosen by priority: *Rule active* › *Out of reach* › *Battery 18%* › *Waiting for screen* › *▶ Examples 2/5* › *Simulated*.
- **Removed from the card:** the colour word (the housing already shows it), the ⚙ and Demo overlays, and the simulator button. They all live in *On this screen*.
- **Click** selects the screen and opens its panel; **⌘/Ctrl-click** adds more screens. Nothing else is clickable, so nothing covers the image on touch screens.

### 3.4 Content library cards (fewer buttons)

- **Primary button** follows the selection:
  - no screen selected: *Edit*;
  - one screen: *Show on Living room*;
  - several screens: *Show on 3 screens*;
  - a playlist open: *Add to Examples*.
- **⋯ menu** for the rest: Edit, Add to playlist…, Split across screens… (photos, needs 2–4 screens), Show original (photos), Duplicate, Delete.
- **Click on the thumbnail** opens the editor. The playlist chips stay as information, not buttons.

### 3.5 Playlists tab

- **Card actions:** *Edit* and a ⋯ menu (Pause everywhere, Duplicate, Delete).
- **Assigning** happens in *Change content* (§3.2), not on the playlist card. The playlist card shows where it plays ("Living room, Kitchen") as chips; clicking one selects that screen.

### 3.6 Screen settings (the current Manage sheet, without content)

Sections, in this order:
1. Name and area
2. Button
3. Behaviour (check-in, night mode, motion, light, upside down)
4. Connection
5. Maintenance (identify, check in now, firmware, remove)

*Content* and *quiet hours* move to *On this screen*. A screen's quiet hours belong to what it shows, and the panel is where people look.

### 3.7 Settings (central, app-wide)

A full side sheet or page with sections. Everything app-wide goes here and nowhere else:

1. **Appearance**: Light, Dark or Follow system (the header ◐ button goes away).
2. **New screens**: the defaults every new screen starts with (button mapping, check-in interval, connection), as normal fields in this sheet, not a disguised screen sheet.
3. **Home Assistant**: connection status, integration version, "Restart Home Assistant to finish the update" when needed, and the entity picker refresh.
4. **Sources**: ICS feeds and Immich (connect, disconnect, status), which today live inside the editors.
5. **Library**: Add examples, and export or import the library (later).
6. **About**: version, links to the changelog and docs, and the privacy note that is now the dialog's only text.

### 3.8 Add screen

Stays where it is (end of the screens column). Its label and the empty state say what it is: "Add a PicPak or a simulated screen". It is the only way to add a device. Settings never adds devices; Screen settings never adds devices.

---

## 4. Old → new

| Today | Proposed |
|---|---|
| Selection bar *Play playlist ▾* | *Change content* in *On this screen* |
| Playlists tab *Play on selected* | *Change content*; playlist card shows where it plays |
| Library *Show* → selection bar *Put on screens* | Library primary button *Show on Living room*, immediate, with Undo |
| Library *Split* | ⋯ menu, or *Split a photo* when 2–4 screens are selected |
| Manage → *Showing*, quiet hours | *On this screen* |
| Card ⚙ | *⚙ Screen settings* in *On this screen* |
| Card ▶ Demo | *▶ Demo* in *On this screen* |
| Card simulator button | *Press: single · double · long* in *On this screen* (simulators) |
| Settings → *New screens* (Manage sheet in disguise) | Settings → *New screens* section with its own fields |
| Header ◐ | Settings → *Appearance* |
| ICS / Immich inside editors | Settings → *Sources* (editors link there) |
| Upload with a screen selected → preview | Upload adds to the library; the new card's primary button *Show on Living room* is one click away |

Net effect:
- **Screen card:** from five interactive elements to one.
- **Library card:** from six buttons to two (primary + ⋯).
- **Assigning content:** from five places with three rules to one place (*Change content*) plus the library shortcut, both immediate with Undo.

---

## 5. Build notes

- **Undo:** keep the previous assignment per screen for 10 seconds after a change. Undo restores it through the existing `POST /api/devices/assign`. No new backend is needed beyond remembering the previous value client-side.
- **"Show something now":** reuse the rule override mechanism (temporary item with a duration), so playlists resume automatically.
- **Playlist strip with now/next:** the scheduler already tracks `playback[playlist].index` and `last_at`. Expose `index`, `next_at` and `position` per screen in `GET /api/devices` (or a new `GET /api/devices/{id}/now`).
- **Rules that can interrupt:** filter rules whose `target_device_ids` include the screen.
- **Modules** (after PR #1): `screens.js` (card and selection), new `on-screen.js` (panel and *Change content* picker), `manage-screen.js` renamed to `screen-settings.js` (content removed), `settings.js` grows into the central settings sheet, `library.js` (primary button and ⋯ menu), `playlists.js` (assign actions removed).
- **Keep:** magnetic scroll, ⌘/Ctrl selection, the e-ink refresh flash, and the "never an empty canvas" rule. The *On this screen* panel for a new screen shows its first content straight away.

## 6. Acceptance checklist

- [x] One place to change what a screen shows (*Change content*), plus the library shortcut. Both act immediately and offer Undo.
- [x] Selecting a screen shows: current image, source, now/next with times, order, quiet hours, interrupting rules, status.
- [x] Screen cards have no overlay buttons; one status chip at most.
- [x] Library cards: one primary button that names its target, plus a ⋯ menu.
- [x] Settings holds all app-wide options in sections; no device or content actions in it. The header has only Search and ⚙.
- [x] Screen settings has no content fields.
- [x] Works on a phone: the panel sits between the screen row and the library.

## 7. Questions for the product owner

1. **Immediate with Undo** instead of preview-then-confirm when putting content on a screen: agreed? (The card still previews while you browse in *Change content*.)
2. **"Show something now"** (temporary item that returns to the playlist): wanted, or is a permanent change enough?
3. **Theme toggle** out of the header and into Settings: fine?
4. **Sources** (ICS, Immich) in central Settings instead of inside the editors: fine?
