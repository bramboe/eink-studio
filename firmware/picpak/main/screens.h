// screens.h - what the frame shows when it has no image from the app.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include "config_store.h"
#include "esp_err.h"
#include <stddef.h>
#include <stdint.h>

// Compose into a 30,000-byte buffer; no hardware involved (tested on a computer).
void screen_compose(uint8_t *fb, const uint8_t *base, const char *code, const char *name);

// The two values, such as "45%" and "0.1.10", at the places a prepared screen keeps free.
void screen_fill(uint8_t *fb, const char *value, const char *version);

// "55 min", "1 h 5 min"; empty for 0.
void screen_minutes(char *out, size_t size, uint32_t minutes);

// "PicPak 33:9E": the end of the Bluetooth address, the same name the app uses.
void screen_frame_name(char out[16]);

// What the app calls them in a report; SCREENS in the app's render/frame_screens.py has the same names.
static inline const char *screen_name(splash_t which) {
    switch (which) {
    case SPLASH_SETUP:       return "setup";
    case SPLASH_READY:       return "ready";
    case SPLASH_LOW_BATTERY: return "battery";
    case SPLASH_ACCEPTED:    return "accepted";
    case SPLASH_COMPUTER:    return "computer";
    case SPLASH_CHARGING:    return "charging";
    case SPLASH_CHARGED:     return "charged";
    default:                 return "unknown";   // a refresh that did not finish
    }
}

// What is filled in on the one that was painted last, such as "45%". Empty: nothing, or forgotten by a restart.
const char *screen_value(void);

// Paint one. Only call with the radios off. Remembers what the panel shows.
esp_err_t screen_show_setup(const char code[7]);
esp_err_t screen_show_accepted(const char code[7]);
esp_err_t screen_show_ready(void);
esp_err_t screen_show_battery(void);
esp_err_t screen_show_computer(int battery_pct);
esp_err_t screen_show_charging(int from_pct);        // what it was before the charger lifted the voltage
esp_err_t screen_show_charged(uint32_t minutes);     // 0: not known, left empty
