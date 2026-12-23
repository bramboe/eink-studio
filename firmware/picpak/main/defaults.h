// defaults.h - fixed values of the E-Ink Studio frame firmware.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
// Modified for E-Ink Studio.
#pragma once

#ifndef FW_VERSION
#define FW_VERSION                 "0.1.4"
#endif
#define DEVICE_KIND                "picpak_studio"   // how the app recognises this firmware

#define DEFAULT_WAVEFORM           2                 // the panel's own full-colour refresh

#define SLEEP_INTERVAL_DEFAULT_S   1800
#define SLEEP_INTERVAL_MIN_S       30
#define SLEEP_INTERVAL_MAX_S       (7 * 24 * 60 * 60)
#define UNKNOWN_SLEEP_S            86400             // not in the app for a long time: hardly ever look again
#define UNKNOWN_WAKES              20

#define WIFI_CONNECT_RETRIES       5
#define WIFI_CONNECT_TIMEOUT_MS    15000
#define WIFI_FAST_CONNECT_RETRIES  1                 // reuse the last access point before scanning
#define WIFI_TX_POWER_QDBM         40                // 10 dBm; the board browns out at 13 on a low battery
#define WIFI_SETTLE_MS             250               // let the supply recover before the radio starts
#define BROWNOUT_RECOVERY_SLEEP_S  180

#define SETUP_TIMEOUT_S            600
#define FIRST_LINK_WAIT_S          240               // right after setup: stay awake while the user adds the frame
#define FIRST_LINK_POLL_MS         3000
#define SETUP_MAX_WRONG_CODES      5                 // then the frame makes a new code
