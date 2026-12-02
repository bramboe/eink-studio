# Current product decisions

1. **1 December 2026.** English is the product language, including Home Assistant entity names. Use Home Assistant-style form controls.
2. **1 December 2026.** Manage screens from the Screens page. Nearby discovery uses Home Assistant Bluetooth. Standalone mode offers simulated screens.
3. **1 December 2026.** Button mappings have app-wide defaults and per-screen overrides. A ten-second hold is reserved for setup. Stock firmware retains its own button behaviour.
4. **1 December 2026.** Flashing requires a verified full backup. C6 simulation and tests on stock hardware are separate milestones.
5. **1 December 2026.** Sleeping screens apply versioned settings at check-in. Keep unreachable screens visible and show pending work.

6. **2 December 2026.** Selecting a screen opens its playback panel. Content changes apply immediately with ten seconds to undo. Temporary items return to the underlying assignment. Appearance, shared sources and new-screen defaults belong in Settings. Linked C6 screens retain explicit transfer.

See the [screen handover](Screens%20and%20button%20handover.md) for the intended hardware behaviour and the [changelog](../picpak_builder/CHANGELOG.md) for shipped features.
