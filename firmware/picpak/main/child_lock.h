// child_lock.h - what the button still does on a frame in a child's room. No hardware here, so a computer can try it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Children press often and hold long. Holding would bring the setup, or the original program without any settings, so
// with the lock on it does nothing. A short press counts once a minute; the others cost no radio and no refresh.
//
// Nobody may be locked out for good. A computer on the USB port opens the lock, and so does a day without the app: it
// can then no longer be turned off there. After any other start than from its sleep the frame has no lock until the
// app asks for it again.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "button_gesture.h"

#define LOCK_PRESS_S 60
#define LOCK_ALONE_S 86400

typedef struct {
    bool on;              // the app wants it
    uint32_t pressed_s;   // the last press that counted, on the clock that goes on while the frame sleeps
    uint32_t alone_s;     // since when the app is out of reach; 0: it is not
} child_lock_t;           // starts as zeros

static inline bool child_lock_holds(const child_lock_t *l, uint32_t now_s, bool computer) {
    return l->on && !computer && !(l->alone_s && now_s - l->alone_s >= LOCK_ALONE_S);
}

// What is left of a press: the same, or nothing.
static inline btn_gesture_t child_lock_lets(child_lock_t *l, btn_gesture_t press, uint32_t now_s, bool computer) {
    if (press == BTN_GESTURE_NONE || press == BTN_GESTURE_MOVED || !child_lock_holds(l, now_s, computer)) return press;
    if (press != BTN_GESTURE_SINGLE && press != BTN_GESTURE_DOUBLE) return BTN_GESTURE_NONE;
    if (l->pressed_s && now_s - l->pressed_s < LOCK_PRESS_S) return BTN_GESTURE_NONE;
    l->pressed_s = now_s ? now_s : 1;
    return press;
}

// After every visit, also one that failed.
static inline void child_lock_visited(child_lock_t *l, bool reached, bool wanted, uint32_t now_s) {
    if (reached) {
        l->on = wanted;
        l->alone_s = 0;
    } else if (!l->alone_s) l->alone_s = now_s ? now_s : 1;
}
