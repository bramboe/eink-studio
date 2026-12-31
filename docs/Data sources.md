# E-Ink Studio — Data Sources

30 November 2026

## Home Assistant weather

The editor reads Home Assistant `weather` entities through `GET /api/states`, using the Supervisor token. The selected entity supplies the location, temperature, and condition fields in the weather-and-calendar template. This source is available only when E-Ink Studio runs as a Home Assistant app.

## Home Assistant calendar

The user selects a Home Assistant `calendar` entity. E-Ink Studio requests events for the period chosen under Show (24 hours, three days or a week) through `GET /api/calendars/{entity_id}?start=…&end=…`. An ICS calendar already configured in Home Assistant is therefore available through HA; Home Assistant handles that calendar integration and recurring events.

## Home Assistant to-do list

Reminders and weekly-menu items can refresh from a selected `todo` entity. The app calls the `todo.get_items` service through the Supervisor API and renders open item summaries. Weekly-menu calendar sources render up to seven upcoming event rows. The last good panel frame remains in place if a source request fails.

## Home Assistant sensor

Sensor items can refresh from a selected `sensor` entity. The entity state, friendly name, unit, and device class are copied into the design configuration before the flat-colour template is rendered. The feature is available in Home Assistant app mode.

## Direct ICS feed

Connect the feed once in Settings, under Sources; an agenda item then offers it under "Events from", with or without Home Assistant. The feed is an `https://`, `http://`, or `webcal://` address. The `webcal://` scheme is converted to HTTPS. The feed is tested when connected. An agenda item reads the period chosen under Show and can refresh every 15 minutes to 24 hours. The URL, including any secret query parameter, is stored locally in `ics-source.json` with mode `0600` and is not returned by a status endpoint. Redirects are rejected and responses are limited to 2 MB.

The parser reads `VEVENT`, `DTSTART`, and `SUMMARY`, including folded lines, all-day values, `TZID`, and escaped summaries. Daily, weekly, monthly, and yearly `RRULE` recurrence is expanded, including `INTERVAL`, `COUNT`, `UNTIL`, `BYDAY` (including ordinal weekdays), `BYMONTH`, `BYMONTHDAY`, `BYSETPOS`, `WKST`, `EXDATE`, and `RDATE`. Cancelled individual events are skipped. Moved and cancelled exceptions with `RECURRENCE-ID` are handled. Unsupported options such as `BYWEEKNO` and `BYYEARDAY` are rejected explicitly to avoid silently displaying incorrect events; use a Home Assistant calendar for those feeds. Direct feed fetching is on demand, with optional periodic refresh for saved designs.

## Local photo folder

The browser lets the user choose a local folder and deliberately uploads its files to E-Ink Studio. Each import is limited to 50 images and 100 MB total; each image can be up to 20 MB. Images Pillow cannot open are skipped and reported in the import result.

## Immich

The user provides the base URL and an Immich API key. The connector uses metadata search and thumbnails only; it does not modify Immich. The key is stored in `immich.json` in the app data directory with file mode `0600`, and is not returned in API responses. The UI imports recent images as separate designs.

The current search route is `POST /api/search/metadata`. Previews use `GET /api/assets/{id}/thumbnail?size=preview`. Validate this connector against the deployed server version after Immich upgrades.

## iCloud shared album

One photo item shows the photos of a shared album in turn. The user pastes the album's link; the album must be open to *Anyone with the Link*, or have *Public Website* on if it was made before iOS 27. Nobody signs in, and nothing in the album is changed. Albums for invited people only are refused with an explanation.

Apple documents no API for this. The app asks what the album's own web page asks, so a change by Apple can break it; the last photo then stays on the screen and the item says that it is not updating.

- **Links on `photos.icloud.com/shared/album/`** (iOS 27 and later): `records/resolve` on `ckdatabasews.icloud.com` gives the album's zone, a server and a short-lived anonymous token; `records/query` on that server lists the photos with a download address each.
- **Links on `www.icloud.com/sharedalbum/`** (older): `webstream` lists the photos and names the right server, `webasseturls` gives the address of one photo.

The order can be shuffled, from old to new, or always the latest photo. With *Shuffled, another photo on each screen* every screen that shows the item, itself, in a playlist or by a rule, has its own photo and its own round through the album. Photos on different screens differ while the album has enough of them. They all change at the same pace. A screen that gets the item shows the item's own photo until its first one is there, at the next look, within half a minute. A combination and a picture split over screens always use the item's own photo.

To use another album, paste its link in the item's editor. The item keeps its place on screens and in playlists, and the old album stays when the new one cannot be read. The app does not show the current link, only the name of the album.

Videos and copies that are only HEIC are skipped. Of each photo the smallest JPEG or PNG of at least 1600 pixels is used. Requests only go to Apple's own hosts, without following redirects. The link opens the album for whoever has it, so it is kept in `album.json` in the item's folder with file mode `0600`, and is not in API responses, errors or the log.

How the newer albums answer was learned from [ha-haus-visualisierung](https://github.com/T-abr/ha-haus-visualisierung) and [icloud-shared-album-go](https://github.com/Shogoki/icloud-shared-album-go); the code here is our own.

## Obsidian

An *Obsidian* item shows what a note in your vault tells it to show. Both the content and the look are set in Obsidian; in the app you only choose the note and how often it is read. Once a vault is connected, *Add content* lists its screen notes under *From Obsidian*.

A *Weekly menu* can take its dishes from a screen note with `eink: week`: choose *Note in Obsidian* as its source. It then keeps the look and the title you give it in the app, and shows the dishes only, without the notes beside them. A week without a menu has empty days.

**The source.** Under *Settings → Sources → Obsidian* you choose where your vault is. The app only reads it.

- **NAS.** The app opens a shared folder over SMB, as your computer does. It looks for computers in your network that share folders; choose yours, then the shared folder, and click to your notes. It opens a folder without a password when the NAS allows that, and asks for a user otherwise. You can also type an address, such as `192.168.1.20` or `192.168.1.20/notes`: needed for a NAS in another network, or one that does not say which folders it shares. An IP address works best, because names such as `nas.local` often do not work inside Home Assistant. Give the app a user that can only read. Its password is kept in the app's private data folder, so it is also in backups of the app. Without a password nothing on the connection is signed, so use that only in a network you trust. The search runs only when you open this form: it tries the port for shared folders on the 254 addresses around Home Assistant, and tries no passwords.
- **Obsidian account.** For vaults in [Obsidian Sync](https://obsidian.md/help/sync/headless), which needs a paid subscription. Obsidian has no sign-in for other apps, but it does have its own sync program without a window, Obsidian Headless, in beta. The app downloads that from Obsidian's npm package the first time you sign in, and runs it so that it only downloads. Your password goes to that program and is not kept; what stays is the key it gets back, and for a vault with its own encryption password, the key made from that. *Disconnect* signs out and removes both. The program has no choice for notes alone, so PDFs in the vault are downloaded too. Standalone this needs Node.js 22 or later, which the standalone image does not have.
- **Home Assistant folder.** Anything in `share` or `media`, including network storage you added in Home Assistant with *Share* as its use. These folders are mounted read-only.

A vault that is only in iCloud cannot be reached.

**The copy.** The app copies the notes (`.md` files up to 1 MB) to its own data folder and looks for changes every five minutes, or right away with *Check now*. Only new and changed notes are copied, and notes you delete leave the copy too. Screens always read the copy, so they go on when the source is away; nothing is dropped from the copy until the source can be read again. Hidden folders such as `.obsidian` and `.trash` and links that lead out of the vault are skipped; on a NAS all links are. *Disconnect* deletes the copy, and so does connecting another source once that one is read. The copy is part of backups of the app.

Standalone, `EINK_STUDIO_VAULTS` names the folder to choose from.

**A screen note** is any note with the property `eink`. Settings has examples to copy. This one shows the recipes of the week:

```yaml
---
eink: week
title: Week menu
from: Recipes/Week menu/{{year}}-W{{week}}*
section: Meals
columns: [Day, Recipe, Note]
header: black
highlight: yellow
---
```

| Property | What it does |
| --- | --- |
| `eink` | The layout: `week` (seven days, today marked), `today` (today's line large, and tomorrow's), `list` (a list, tasks or table rows) or `note` (the text as a page) |
| `title` | The title on the screen. Left out: the name of the note |
| `from` | The note to read, by path or name. `*` stands for anything; when several notes match, the last by name is used. Left out: the text of the screen note itself |
| `section` | Only what is under this heading |
| `columns` | Which columns of the table: the day, what is large, and what is small |
| `show` | With `today`: the heading in each linked note whose list is shown too, such as *Ingredients* |
| `design` | With `today`: `poster` shows a drawing of the dish instead of a list, see below |
| `dinner` | With `design: poster`: when you eat, such as `18:30` |
| `done` | With `list`: `show` keeps finished tasks |
| `header`, `header-text`, `background`, `text`, `highlight` | Colours: `black`, `white`, `yellow` or `red` |
| `font`, `weight`, `size` | `sans`, `serif` or `mono`; `regular` or `bold`; `s`, `m` or `l` |
| `language` | The words the screen adds, such as the days: `en`, `nl` or `de`. Left out: the language chosen in *Settings → Language* |

In `from`, `title` and `section`, `{{year}}`, `{{week}}`, `{{month}}`, `{{day}}` and `{{date}}` stand for today. Weeks are ISO weeks, and beside `{{week}}` the year is the year of that week. Days are recognised in English, Dutch and German, or as a date (`2026-12-30`), in a table, as `- Monday: …`, or as headings.

**The poster.** With `eink: today` and `design: poster` the screen shows today's dish with a drawing. Two properties of the recipe the dish links to fill it:

- `category` (or `categorie`, `kategorie`) chooses the drawing: soup, pasta, rice, curry and dal, beans and vegetables, tofu, wraps and burgers, eggs and pancakes, pies, salad, fish or dessert. English, Dutch and German names work. Without a category the name of the dish decides, then `course` (or `gang`) and `tags`; when nothing fits there is a plate.
- `time` (or `tijd`, `bereidingstijd`, `zeit`, `duration`) is how long it takes: `45`, `45 min`, `1:35` or `1 hour 35`. With `dinner` in the screen note the poster says when to start, otherwise how long it takes. With several recipes for one day the longest counts.

Each category also has its own two colours, such as red and black for soup. `highlight` (behind the drawing) and `header` (the band with the name) in the screen note go before them; leave both out for the colours of the category. The typeface is Outfit in bold, unless you set `font` or `weight`. The poster does not show the list of `show` or tomorrow's dish.

When there is no note yet for this week, the screen says so instead of keeping last week's menu. When the screen note has a mistake, the last image stays and Home says what is wrong.

Pictures, plug-in queries (such as Dataview) and emoji are left out.

## Battery-life estimate

The battery-estimate API accepts battery capacity, sleep current, measured charge per full refresh, and a reserve percentage. The estimate uses:

```text
average current = sleep current + (refresh charge × 60 / interval in minutes)
estimated hours = capacity × (1 − reserve percentage / 100) / average current
```

The app does not fill in default current or capacity values. Accuracy depends on user measurements; actual battery life still needs validation on physical frames. The redesign does not include a battery-estimate screen.

## Official PicPak firmware

The official V1.1.25 ESP32-C3 OTA image was checked against the public firmware manifest and inspected locally without flashing a device. The static findings and their limits are recorded in [`Official firmware V1.1.25 inspection`](../reference/official-firmware-v1.1.25.md). The firmware image itself and device-specific identifiers are not included in this repository.

## Remaining M7 validation

- Run a week-long test on three physical frames.

## Primary API documentation

- Home Assistant REST API: https://developers.home-assistant.io/docs/api/rest/
- Home Assistant calendar entity: https://developers.home-assistant.io/docs/core/entity/calendar/
- Immich API: https://api.immich.app/
- Immich API v3 migration and current search route: https://immich.app/blog/v3-migration
