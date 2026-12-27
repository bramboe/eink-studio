// defaults.h - fixed values of the E-Ink Studio frame firmware.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
// Modified for E-Ink Studio.
#pragma once

#ifndef FW_VERSION
#define FW_VERSION                 "0.1.12"
#endif
#define DEVICE_KIND                "picpak_studio"   // how the app recognises this firmware

// Updates are only accepted with a signature from the owner of this key (tools/signing.py).
#define UPDATE_KEY                 "043ff691f5d909f2d60f194f70c0296124c81f98d362beb8a5b0081b4315028d178663608d2825cfe62649b490b60b16d6eff2908ef1d75291a29709790de3456e"
#define UPDATE_MIN_BATTERY         40                // percent, as for an installation over Bluetooth
#define TRIAL_VISITS               4                 // tries to reach the app before the previous version returns
#define TRIAL_PAUSE_MS             5000
#define NAP_S                      2                 // an update, or a screen during the setup, gets a start of its own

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

#define BLE_CALL_MS                12000             // nobody connected: no proxy near, or Home Assistant is away
#define BLE_RETURN_MS              30000             // the connection was lost: wait this long for another
#define BLE_VISIT_MS               45000             // whatever happens

#define COMPUTER_SCREEN_S          300               // then the own image returns, also with the cable still in
#define COMPUTER_STEADY_MS         500               // a computer speaks every millisecond
#define COMPUTER_GONE_MS           2000

#define SETUP_TIMEOUT_S            600
#define FIRST_LINK_WAIT_S          240               // right after setup: stay awake while the user adds the frame
#define FIRST_LINK_POLL_MS         3000
#define SETUP_MAX_WRONG_CODES      5                 // then the frame makes a new code
