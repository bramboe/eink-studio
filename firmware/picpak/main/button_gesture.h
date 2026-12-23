// How long the button was held at boot decides what the press means.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
// Modified for E-Ink Studio: one setup gesture instead of two, and a way back.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define BTN_LONG_HOLD_MS   5000
#define BTN_SETUP_HOLD_MS 10000
#define BTN_ORIGINAL_HOLD_MS 20000   // only where the original program is still on the frame

typedef enum {
    BTN_GESTURE_NONE = 0,
    BTN_GESTURE_SINGLE,
    BTN_GESTURE_LONG,
    BTN_GESTURE_SETUP,
    BTN_GESTURE_ORIGINAL,
} btn_gesture_t;

static inline btn_gesture_t button_release_gesture(uint32_t held_ms, bool has_original) {
    if (has_original && held_ms >= BTN_ORIGINAL_HOLD_MS) return BTN_GESTURE_ORIGINAL;
    if (held_ms >= BTN_SETUP_HOLD_MS) return BTN_GESTURE_SETUP;
    if (held_ms >= BTN_LONG_HOLD_MS) return BTN_GESTURE_LONG;
    return BTN_GESTURE_SINGLE;
}
