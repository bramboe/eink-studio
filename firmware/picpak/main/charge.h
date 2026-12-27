// Is the frame on a charger, and is it full? The board does not tell, so this follows the battery voltage.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Measured on two real frames: at rest the voltage stays within a few mV. A charger lifts it at once, by 180 mV at
// 62% and 30 mV when full. It then climbs to about 4.18 V, and falls to 4.13 V when the charger stops because the
// battery is full, with the cable still in. Taking the cable out also lets it fall, but that moves the frame.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define CHARGE_JUMP_MV   20      // up from rest: a charger
#define CHARGE_FELL_MV   10      // down from the top after moving: the cable is out
#define CHARGE_DONE_MV   15      // the same while nobody touched the frame...
#define CHARGE_FULL_MV   4105    // ...from here: full; below it: the cable is out after all
#define CHARGE_DRAIN_MV  4090    // a full battery that went down this far is no longer on the cable
#define CHARGE_CHECK_S   300     // how often to measure meanwhile
#define CHARGE_REST_S    60      // shorter after the radio or the panel, the voltage is still low
#define CHARGED_SCREEN_S 3600

typedef enum { CHARGE_NO = 0, CHARGE_BUSY, CHARGE_FULL } charge_phase_t;
typedef enum { CHARGE_SAME = 0, CHARGE_STARTED, CHARGE_DONE, CHARGE_GONE } charge_event_t;

typedef struct {
    uint8_t phase;
    uint16_t rest_mv;     // without a charger; 0: not known
    uint16_t top_mv;      // the highest while charging; once full, the last one
    uint32_t since_s;     // when this phase began
    uint32_t took_s;      // how long charging took, once full
} charge_t;               // starts as zeros

static inline charge_event_t charge_end(charge_t *c, uint16_t rest_mv) {
    charge_event_t event = c->phase == CHARGE_NO ? CHARGE_SAME : CHARGE_GONE;
    *c = (charge_t){.rest_mv = rest_mv};
    return event;
}

// Give it every measurement. `moved`: someone moved the frame just before; `rested`: it slept long enough.
static inline charge_event_t charge_measure(charge_t *c, int mv, uint32_t now_s, bool moved, bool rested,
                                            bool computer) {
    if (mv <= 0) return CHARGE_SAME;
    if (computer) return charge_end(c, 0);   // has a screen of its own, and lifts the voltage too
    if (c->phase == CHARGE_BUSY) {
        if (mv > c->top_mv) c->top_mv = (uint16_t)mv;
        int fell = c->top_mv - mv;
        if (moved) return fell >= CHARGE_FELL_MV ? charge_end(c, (uint16_t)mv) : CHARGE_SAME;
        if (fell < CHARGE_DONE_MV) return CHARGE_SAME;
        if (mv < CHARGE_FULL_MV) return charge_end(c, (uint16_t)mv);
        c->phase = CHARGE_FULL;
        c->top_mv = (uint16_t)mv;
        c->took_s = now_s - c->since_s;
        c->since_s = now_s;
        return CHARGE_DONE;
    }
    if (c->phase == CHARGE_FULL) {
        // Moved: the cable is out, or just in again, which the voltage before it tells at the next measurement.
        if (moved || mv <= CHARGE_DRAIN_MV) return charge_end(c, mv < c->top_mv ? (uint16_t)mv : c->top_mv);
        c->top_mv = (uint16_t)mv;
        return CHARGE_SAME;
    }
    if (c->rest_mv && mv >= c->rest_mv + CHARGE_JUMP_MV) {
        c->phase = CHARGE_BUSY;
        c->top_mv = (uint16_t)mv;
        c->since_s = now_s;
        return CHARGE_STARTED;
    }
    if (!c->rest_mv || rested || mv > c->rest_mv) c->rest_mv = (uint16_t)mv;
    return CHARGE_SAME;
}
