// away.h - the mark on an image that may be out of date. No hardware here, so a computer can try it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// E-ink looks the same when nobody updates it. After a day in which every visit failed, the image gets a small cross
// in a circle. It looks the same whichever way the frame hangs. It costs one refresh, and one more to take it away.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "board.h"

#define AWAY_S      86400
#define AWAY_RADIUS 12
#define AWAY_EDGE   8    // from the edge, so the border of the child lock fits beside it
#define AWAY_BLACK  0u   // colours of the panel
#define AWAY_WHITE  1u

// `alone_s`: since when the app is out of reach, on the clock that goes on while the frame sleeps; 0: it is not.
static inline bool away_long(uint32_t alone_s, uint32_t now_s) { return alone_s && now_s - alone_s >= AWAY_S; }

static inline void away_dot(uint8_t *fb, int x, int y, unsigned colour) {
    uint8_t *four = &fb[(size_t)(EPD_H - 1 - y) * (EPD_W / 4) + (size_t)x / 4];
    int shift = 6 - 2 * (x % 4);
    *four = (uint8_t)((*four & ~(3u << shift)) | colour << shift);
}

// On an image in four inks. The white around it keeps it readable on a dark image.
static inline void away_mark(uint8_t *fb) {
    const int mx = EPD_W - 1 - AWAY_EDGE - AWAY_RADIUS, my = EPD_H - 1 - AWAY_EDGE - AWAY_RADIUS;
    for (int dy = -AWAY_RADIUS; dy <= AWAY_RADIUS; dy++) {
        for (int dx = -AWAY_RADIUS; dx <= AWAY_RADIUS; dx++) {
            int far = dx * dx + dy * dy, ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
            if (far > AWAY_RADIUS * AWAY_RADIUS + 6) continue;
            bool ring = far >= 72 && far <= 110, cross = ax <= 4 && ay <= 4 && ax - ay <= 1 && ay - ax <= 1;
            away_dot(fb, mx + dx, my + dy, ring || cross ? AWAY_BLACK : AWAY_WHITE);
        }
    }
}
