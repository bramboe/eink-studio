// crash_core.h - what a frame remembers of restarts it did not ask for. No ESP-IDF here, so it runs on a computer.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Kept in memory that a restart leaves alone, but that says nothing useful after the battery was out.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum { DOING_START, DOING_WIFI, DOING_APP, DOING_BLUETOOTH, DOING_STORE, DOING_DRAW, DOING_UPDATE, DOING_SETUP,
               DOING_WAIT, DOING_COUNT } doing_t;
typedef enum { CRASH_NONE, CRASH_PANIC, CRASH_WATCHDOG, CRASH_STUCK, CRASH_POWER, CRASH_COUNT } crash_t;

typedef struct {
    uint8_t doing;       // right now
    uint8_t why, during; // of the last restart
    uint8_t stuck;       // the limit on the time awake is what restarts it
    uint16_t times;      // since the app last heard
    uint16_t in_a_row;   // without one wake that ended well
    uint32_t check;
} crash_memory_t;

static inline uint32_t crash_check(const crash_memory_t *m) {
    uint32_t sum = 0x45435253u;
    const uint8_t *bytes = (const uint8_t *)m;
    for (size_t i = 0; i < offsetof(crash_memory_t, check); i++) sum = (sum ^ bytes[i]) * 16777619u;
    return sum;
}

static inline void crash_now_doing(crash_memory_t *m, doing_t what) {
    m->doing = (uint8_t)what;
    m->check = crash_check(m);
}

// At every start. `why`: what the chip says about the restart.
static inline void crash_started(crash_memory_t *m, crash_t why) {
    if (m->check != crash_check(m) || m->doing >= DOING_COUNT || m->why >= CRASH_COUNT) *m = (crash_memory_t){0};
    if (why != CRASH_NONE) {
        m->why = m->stuck ? CRASH_STUCK : (uint8_t)why;
        m->during = m->doing;
        if (m->times < 999) m->times++;
        if (m->in_a_row < 999) m->in_a_row++;
    }
    m->stuck = 0;
    crash_now_doing(m, DOING_START);
}

// How long to sleep before trying again: a frame that keeps failing would empty its battery in a day.
static inline uint32_t crash_rest(const crash_memory_t *m) {
    return m->in_a_row < 2 ? 0 : m->in_a_row == 2 ? 600 : m->in_a_row < 6 ? 3600 : 6 * 3600;
}

static inline const char *crash_why(const crash_memory_t *m) {
    static const char *const NAMES[CRASH_COUNT] = {"", "panic", "watchdog", "stuck", "power"};
    return m->why < CRASH_COUNT ? NAMES[m->why] : "";
}

static inline const char *crash_during(const crash_memory_t *m) {
    static const char *const NAMES[DOING_COUNT] = {"start", "wifi", "app", "bluetooth", "store", "draw", "update",
                                                   "setup", "wait"};
    return m->during < DOING_COUNT ? NAMES[m->during] : "";
}
