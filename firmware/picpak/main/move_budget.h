// How long moving the frame may keep it awake for nothing.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Someone who puts in a cable moves the frame, but so does someone who carries it to the computer first, or takes it
// along in a bag. So the time awake counts, not how often: picking it up costs seconds. When the time is used up, the
// frame stops feeling for a while, and each time for longer. Lying still, a press or a computer gives everything back.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define MOVE_STILL_MS    3000    // this long without moving: nobody is busy with it any more
#define MOVE_LONGEST_MS  45000   // one look
#define MOVE_AWAKE_MS    120000  // all looks together
#define MOVE_PAUSE_S     60      // the first pause; the next one is twice as long
#define MOVE_PAUSE_MAX_S 1800
#define MOVE_QUIET_S     300     // this long without moving, while it was feeling

typedef struct {
    uint32_t awake_ms;
    uint32_t moved_s;    // on the clock that goes on while the frame sleeps, like the next one
    uint32_t pause_s;    // until when it does not feel; 0: it does
    uint8_t pauses;
} move_budget_t;

static inline bool move_is_over(uint32_t awake_ms, uint32_t still_ms) {
    return still_ms >= MOVE_STILL_MS || awake_ms >= MOVE_LONGEST_MS;
}

static inline void move_in_vain(move_budget_t *b, uint32_t now_s, uint32_t awake_ms) {
    if (now_s - awake_ms / 1000 >= b->moved_s + MOVE_QUIET_S) *b = (move_budget_t){0};
    b->awake_ms += awake_ms;
    b->moved_s = now_s;
    if (b->awake_ms < MOVE_AWAKE_MS) return;
    uint32_t pause = b->pauses < 5 ? (uint32_t)MOVE_PAUSE_S << b->pauses : MOVE_PAUSE_MAX_S;
    if (b->pauses < 5) b->pauses++;
    b->pause_s = now_s + pause;
}

// How much longer the frame does not feel. After a pause there is time for one long look.
static inline uint32_t move_pause_left(move_budget_t *b, uint32_t now_s) {
    if (!b->pause_s) return 0;
    if (now_s < b->pause_s) return b->pause_s - now_s;
    b->pause_s = 0;
    b->moved_s = now_s;
    b->awake_ms = MOVE_AWAKE_MS - MOVE_LONGEST_MS;
    return 0;
}
