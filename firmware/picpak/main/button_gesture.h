// How long the button was held at boot, and whether a second press follows, decides what the press means.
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
    BTN_GESTURE_MOVED,   // not the button: someone moved the frame
    BTN_GESTURE_SINGLE,
    BTN_GESTURE_DOUBLE,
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

// A second press can come at three moments: right after the wake-up, which button_early watches; while the frame
// starts, which the chip remembers; or after the light has flashed, for which the frame waits this long.
#define BTN_AGAIN_MS  800
#define BTN_STEADY_MS 30   // shorter changes are the contact bouncing

typedef struct { bool released; uint16_t steady_ms; } btn_again_t;   // starts as zeros

// Give it the button every few milliseconds; true once a second press is sure.
// Also runs before the frame has started, from the little memory that is there then: hence always inline.
__attribute__((always_inline)) static inline bool button_again(btn_again_t *b, bool pressed, uint16_t since_ms) {
    if (pressed != b->released) {   // still what it was
        b->steady_ms = 0;
        return false;
    }
    b->steady_ms += since_ms;
    if (b->steady_ms < BTN_STEADY_MS) return false;
    b->steady_ms = 0;
    if (b->released) return true;
    b->released = true;
    return false;
}

#define BTN_EARLY_HELD_MS 400   // still down after this: no quick press, so start the frame
#define BTN_EARLY_WAIT_MS 250   // after letting go
#define BTN_EARLY_DOWN_MS 10    // pressing the button also moves the frame, and the sensor may be first to tell

typedef enum {
    BTN_EARLY_NOTHING = 0,   // not watched, or still down
    BTN_EARLY_ONCE,          // pressed and let go
    BTN_EARLY_TWICE,
    BTN_EARLY_MOVED,         // it was the sensor, and nobody pressed
    BTN_EARLY_BUSY,
} btn_early_t;

typedef struct { btn_again_t button; uint16_t waited_ms; bool moved; } btn_watch_t;   // zeros; moved: woken by the sensor

// Give it the button every millisecond from the wake-up, until it is no longer busy.
__attribute__((always_inline)) static inline btn_early_t button_early(btn_watch_t *w, bool pressed) {
    if (w->moved) {
        w->waited_ms++;
        w->button.steady_ms = pressed ? w->button.steady_ms + 1 : 0;
        if (w->button.steady_ms >= BTN_EARLY_DOWN_MS) {   // a press after all: watch it like any other
            w->moved = false;
            w->button.steady_ms = 0;
            w->waited_ms = 0;
        } else if (w->waited_ms >= BTN_EARLY_WAIT_MS && !pressed) return BTN_EARLY_MOVED;
        return BTN_EARLY_BUSY;
    }
    bool was_released = w->button.released;
    if (button_again(&w->button, pressed, 1)) return BTN_EARLY_TWICE;
    if (w->button.released != was_released) w->waited_ms = 0;
    w->waited_ms++;
    if (!w->button.released) return w->waited_ms >= BTN_EARLY_HELD_MS ? BTN_EARLY_NOTHING : BTN_EARLY_BUSY;
    // Not in the middle of a press that is about to count.
    return w->waited_ms >= BTN_EARLY_WAIT_MS && !pressed ? BTN_EARLY_ONCE : BTN_EARLY_BUSY;
}
