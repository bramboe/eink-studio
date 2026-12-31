// slow_clock.h - the clock that goes on while the frame sleeps. No hardware here, so a computer can try it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// The chip counts on in its sleep, about 136,000 times a second, and measures at every start how long one count
// takes. That differs a little each time. ESP-IDF remembers how far it was in the last 24 bytes of the memory that
// stays on, but the start program of a PicPak, which we leave alone, uses the last 16 of those at every start. ESP-IDF
// then works out all counts since the battery went in again, with the newest length: on a frame that has been on for
// days its clock jumps minutes ahead or back. So the frame remembers it itself, with its other data.
#pragma once
#include <stdint.h>

#define SLOW_CLOCK_BITS 19   // behind the point, in the microseconds of one count

typedef struct { uint64_t counts, us; } slow_clock_t;   // starts as zeros

// Microseconds. Only what was counted since the last time gets the newest length.
static inline uint64_t slow_clock_us(slow_clock_t *c, uint64_t counts, uint32_t us_per_count) {
    uint64_t more = counts > c->counts ? counts - c->counts : 0;   // less: the counter began again
    c->us += (((more & UINT32_MAX) * us_per_count) >> SLOW_CLOCK_BITS) +
             (((more >> 32) * us_per_count) << (32 - SLOW_CLOCK_BITS));
    c->counts = counts;
    return c->us;
}
