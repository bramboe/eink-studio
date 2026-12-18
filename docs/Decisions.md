# Current product decisions

1. **1 December 2026.** English is the product language, including Home Assistant entity names. Use Home Assistant-style form controls.
2. **1 December 2026.** Manage screens from the Screens page. Nearby discovery uses Home Assistant Bluetooth. Standalone mode offers simulated screens.
3. **1 December 2026.** Button mappings have app-wide defaults and per-screen overrides. A ten-second hold is reserved for setup. Stock firmware retains its own button behaviour.
4. **1 December 2026.** Flashing requires a verified full backup. C6 simulation and tests on stock hardware are separate milestones.
5. **1 December 2026.** Sleeping screens apply versioned settings at check-in. Keep unreachable screens visible and show pending work.

6. **2 December 2026.** Selecting a screen opens its playback panel. Content changes apply immediately with ten seconds to undo. Temporary items return to the underlying assignment. Appearance, shared sources and new-screen defaults belong in Settings. Linked C6 screens retain explicit transfer.

7. **12 December 2026.** Live items only touch a screen when their content changed. An item whose source keeps failing says on the screen since when it was not updated, and a screen showing it does not count as up to date. Every problem is shown with its reason and a button to where it can be solved.
8. **12 December 2026.** Sources are connected once, in Settings. An agenda chooses between a Home Assistant calendar, the calendar feed and typed events; the feed also works without Home Assistant.
9. **12 December 2026.** Every page has its own link. The back button closes an open dialog first. Links from outside use `?open=`, because `#` can get lost when signing in to Home Assistant.
10. **12 December 2026.** A screen without content shows a QR code that opens it in the app. It leads to the first address the app was opened at that a phone can use; Settings can change it. Addresses with a Home Assistant session key are never stored or shown.
11. **18 December 2026.** Photos have an app-wide style. *As in the PicPak app* stays the default and matches the app byte for byte. *Richer colours* (experimental) dithers against the inks of real PicPak panels, measured by [PAPERBOI](https://github.com/tjp/paperboi) (MIT): lightness is fitted in L* between the panel's black and white, each ink is capped at what fits at that lightness, tints that would only show as loose specks fade to grey, exact ink colours stay clean, and Direct Binary Search places the dots, with an extra cost for a dot much lighter or darker than its surroundings in a coloured area (so a golden yellow mixes yellow with red, not with black). Where a tint is kept both colour inks may be used, so a smooth gradient has no seam. Both send the normal four-colour frame, so nothing changes on the frame. Custom waveforms (more shades) stay out of scope: they need USB or own firmware and their long-term effect on a panel is unknown.

See the [screen handover](Screens%20and%20button%20handover.md) for the intended hardware behaviour and the [changelog](../eink_studio/CHANGELOG.md) for shipped features.
