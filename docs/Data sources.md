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
