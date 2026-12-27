// screens.h - what the frame shows when it has no image from the app.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include "esp_err.h"
#include <stdint.h>

// Compose into a 30,000-byte buffer; no hardware involved (tested on a computer).
void screen_compose(uint8_t *fb, const uint8_t *base, const char *code, const char *name);

// Write a short value, such as "0.1.10", at a place the prepared screen keeps free.
void screen_put(uint8_t *fb, int x, int y, const char *text);

// "PicPak 33:9E": the end of the Bluetooth address, the same name the app uses.
void screen_frame_name(char out[16]);

// Paint one. Only call with the radios off. Remembers what the panel shows.
esp_err_t screen_show_setup(const char code[7]);
esp_err_t screen_show_accepted(const char code[7]);
esp_err_t screen_show_ready(void);
esp_err_t screen_show_battery(void);
esp_err_t screen_show_computer(int battery_pct);
