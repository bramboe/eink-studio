// link_plan.h - which way to the app a wake tries, and in what order.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define PLAN_MISSES     3   // after this many visits in vain, stop counting on that way
#define PLAN_WIFI_AGAIN 8   // then Wi-Fi goes first only once in this many wakes, to spare the battery

typedef enum { VIA_NONE, VIA_WIFI, VIA_BLUETOOTH } via_t;
typedef struct { via_t first, second; } link_plan_t;

// needs_wifi: no key yet, or an update on trial, which must prove that it can fetch the next one.
static inline link_plan_t link_plan(bool only_bluetooth, bool needs_wifi, unsigned wifi_misses,
                                    unsigned bluetooth_misses, uint32_t wake) {
    if (needs_wifi) return (link_plan_t){VIA_WIFI, VIA_NONE};
    // Without a proxy in reach the frame could never hear that it may use Wi-Fi again.
    if (only_bluetooth) return (link_plan_t){VIA_BLUETOOTH, bluetooth_misses >= PLAN_MISSES ? VIA_WIFI : VIA_NONE};
    if (wifi_misses >= PLAN_MISSES && wake % PLAN_WIFI_AGAIN) return (link_plan_t){VIA_BLUETOOTH, VIA_WIFI};
    return (link_plan_t){VIA_WIFI, VIA_BLUETOOTH};
}
