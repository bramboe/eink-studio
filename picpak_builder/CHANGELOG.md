# Changelog

## 0.0.16

- Replaced the four-tab interface with a responsive Screens and Rules workspace, item editor, original-photo preview, adjustment controls, and a flat-colour renderer for text and graphics.
- Added four simulator screen records, fixed-item and playlist assignments, split-photo preview and ordered assignment across up to four screens.
- Added independently advancing playlists with screen targets, ordering, pause/resume, intervals, and quiet hours.
- Added rule target screens, temporary display durations, immediate testing, and restoration of the previous screen assignment.
- Added scheduled Home Assistant refresh for calendar, to-do, and sensor items while preserving the previous frame if a source fails.
- Preserved `picpak.show` and `picpak.notify`, with optional target screen IDs and all-screen defaults.
- Verified the renderer against the JavaScript reference and passed 52 unit/API tests.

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
