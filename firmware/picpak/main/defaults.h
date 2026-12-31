// defaults.h - fixed values of the E-Ink Studio frame firmware.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
// Modified for E-Ink Studio.
#pragma once

#ifndef FW_VERSION
#define FW_VERSION                 "0.1.16"
#endif
#define DEVICE_KIND                "picpak_studio"   // how the app recognises this firmware

// Updates are only accepted with a signature from the owner of this key (tools/signing.py).
// New since 0.1.13: the one before it was lost, so older versions refuse what is signed now. When it changes, FIRST
// in the app's frame_updates.py has to follow.
#define UPDATE_KEY                 "04f0fb4680b90d53026245c78419e9e8c8fbf68088501123631a6d7ac012b401c442655a2d4d06fcb5ca6ef24466cce5c106ff0fa469fe8ea1f768a6a3f52655c9"
#define UPDATE_MIN_BATTERY         40                // percent, as for an installation over Bluetooth
#define TRIAL_VISITS               4                 // tries to reach the app before the previous version returns
#define TRIAL_PAUSE_MS             5000
#define NAP_S                      2                 // an update, or a screen during the setup, gets a start of its own

#define PHOTO16_MIN_BATTERY        40                // percent; below it photos are drawn in four inks
#define DEFAULT_WAVEFORM           2                 // the panel's own full-colour refresh

#define SLEEP_INTERVAL_DEFAULT_S   1800
#define SLEEP_INTERVAL_MIN_S       30
#define SLEEP_INTERVAL_MAX_S       (7 * 24 * 60 * 60)
#define UNKNOWN_SLEEP_S            86400             // not in the app for a long time: hardly ever look again
#define UNKNOWN_WAKES              20

#define WIFI_CONNECT_RETRIES       5
#define WIFI_CONNECT_TIMEOUT_MS    15000
#define WIFI_FAST_CONNECT_RETRIES  1                 // reuse the last access point before scanning
#define WIFI_FAST_TIMEOUT_MS       6000              // that works at once, or it is not there any more
#define WIFI_SPARE_RETRIES         2                 // the network the app gave for later
#define WIFI_SPARE_TIMEOUT_MS      8000
#define WIFI_TX_POWER_QDBM         40                // 10 dBm; the board browns out at 13 on a low battery
#define WIFI_SETTLE_MS             250               // let the supply recover before the radio starts
#define BROWNOUT_RECOVERY_SLEEP_S  180

#define BLE_CALL_MS                12000             // nobody connected: no proxy near, or Home Assistant is away
#define BLE_RETURN_MS              30000             // the connection was lost: wait this long for another
#define BLE_VISIT_MS               45000             // whatever happens

#define COMPUTER_SCREEN_S          300               // then the own image returns, also with the cable still in
#define COMPUTER_STEADY_MS         500               // a computer speaks every millisecond
#define COMPUTER_GONE_MS           2000

// Awake for longer than this is not normal: start again. It covers the slowest that can happen, with room to spare.
#define AWAKE_MAX_S                420
#define AWAKE_LONG_S               900               // after setup, on trial, with a computer, going back
#define AWAKE_UPDATE_S             1800

#define AHEAD_FETCH_MS             20000             // for the images of later in one visit; the rest at the next

#define SETUP_TIMEOUT_S            600
#define FIRST_LINK_WAIT_S          240               // right after setup: stay awake while the user adds the frame
#define FIRST_LINK_POLL_MS         3000
#define SETUP_MAX_WRONG_CODES      5                 // then the frame makes a new code
