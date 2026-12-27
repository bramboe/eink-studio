// How often moving the frame may keep it awake for nothing.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Someone who puts in a cable moves the frame, but so does someone who carries it around in a bag. So only a few
// looks in vain are allowed; every visit to the app gives one back, and a press gives them all back.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define MOVE_LOOKS      5
#define MOVE_STILL_MS   3000    // this long without moving: nobody is busy with it any more
#define MOVE_LONGEST_MS 45000

static inline bool move_may_look(uint8_t in_vain) { return in_vain < MOVE_LOOKS; }
static inline uint8_t move_in_vain(uint8_t in_vain) { return in_vain < MOVE_LOOKS ? in_vain + 1 : MOVE_LOOKS; }
static inline uint8_t move_after_visit(uint8_t in_vain, bool pressed) { return pressed || !in_vain ? 0 : in_vain - 1; }

static inline bool move_is_over(uint32_t awake_ms, uint32_t still_ms) {
    return still_ms >= MOVE_STILL_MS || awake_ms >= MOVE_LONGEST_MS;
}
