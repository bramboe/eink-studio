// plan_core.h - the next turns of a playlist, as the frame keeps them. No hardware here, so a computer can try it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// From the app: byte 1 (version), the number of turns, two bytes free, four bytes with the seconds after which the
// list starts again (0: it ends), and per turn four bytes with the seconds from now, the 16 bytes that name the image
// and one byte for its kind (0: four inks, 1: a photo in 16 shades). Numbers have their highest byte first.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define PLAN_TURNS  48
#define PLAN_HEAD   8u
#define PLAN_TURN   21u
#define PLAN_BYTES  (PLAN_HEAD + PLAN_TURNS * PLAN_TURN)
#define PLAN_NAME   9    // eight characters
#define PLAN_IMAGE  16
#define PLAN_ETAG   (2 * PLAN_IMAGE + 3)   // as the app writes it, between quotes

typedef struct { uint32_t at_s; uint8_t image[PLAN_IMAGE]; uint8_t photo; } plan_turn_t;
typedef struct {
    char name[PLAN_NAME];
    uint8_t count, next;   // turns, and which one comes first
    uint32_t repeat_s;
    plan_turn_t turns[PLAN_TURNS];
} plan_t;

static inline uint32_t plan_number(const uint8_t *b) {
    return (uint32_t)b[0] << 24 | (uint32_t)b[1] << 16 | (uint32_t)b[2] << 8 | b[3];
}

// False: not a plan. `now` is the clock of the frame that goes on in its sleep.
static inline bool plan_read(plan_t *plan, const char *name, const uint8_t *data, size_t len, uint32_t now) {
    memset(plan, 0, sizeof *plan);
    if (strlen(name) != PLAN_NAME - 1 || len < PLAN_HEAD || data[0] != 1 || data[1] > PLAN_TURNS) return false;
    if (len != PLAN_HEAD + data[1] * PLAN_TURN) return false;
    uint32_t before = 0;
    for (uint8_t i = 0; i < data[1]; i++) {
        const uint8_t *row = data + PLAN_HEAD + i * PLAN_TURN;
        uint32_t wait = plan_number(row);
        if (wait > 366 * 86400u || wait < before || row[20] > 1) return false;
        before = wait;
        plan->turns[i].at_s = now + wait;
        memcpy(plan->turns[i].image, row + 4, PLAN_IMAGE);
        plan->turns[i].photo = row[20];
    }
    uint32_t repeat = plan_number(data + 4);
    if (repeat && data[1] && repeat <= before - plan_number(data + PLAN_HEAD)) return false;   // it would run into itself
    plan->repeat_s = repeat;
    plan->count = data[1];
    memcpy(plan->name, name, PLAN_NAME);
    return true;
}

// Only the first turns have their image here. The list then ends there.
static inline void plan_cut(plan_t *plan, uint8_t count) {
    if (count >= plan->count) return;
    plan->count = count;
    plan->repeat_s = 0;
}

// The turn whose time has come, the last one when there are more. NULL: none. A turn is given once.
static inline const plan_turn_t *plan_due(plan_t *plan, uint32_t now) {
    const plan_turn_t *due = NULL;
    while (plan->next < plan->count && plan->turns[plan->next].at_s <= now) {
        due = &plan->turns[plan->next++];
        if (plan->next < plan->count || !plan->repeat_s) continue;
        for (uint8_t i = 0; i < plan->count; i++) plan->turns[i].at_s += plan->repeat_s;
        plan->next = 0;
    }
    return due;
}

// The timer that wakes the frame ends up to about one percent early, and the frame cannot sleep for less than half a
// minute. So after a sleep a turn that is this close counts as come, or it would be half a minute late and cost a start.
// The app tells every turn later than its own, by ten seconds and one percent (`later` in wifi_frames.py, at most two
// minutes). This stays below that, so the frame never runs ahead of the app.
static inline uint32_t plan_early(uint32_t slept_s) {
    uint32_t more = slept_s / 100;
    return 8 + (more < 110 ? more : 110);
}

// Seconds until the next turn, at least 1; 0: there is none.
static inline uint32_t plan_wait(const plan_t *plan, uint32_t now) {
    if (plan->next >= plan->count) return 0;
    uint32_t at = plan->turns[plan->next].at_s;
    return at > now ? at - now : 1;
}

static inline void plan_etag(const uint8_t image[PLAN_IMAGE], char out[PLAN_ETAG]) {
    out[0] = '"';
    for (int i = 0; i < PLAN_IMAGE; i++) snprintf(out + 1 + 2 * i, 3, "%02x", image[i]);
    memcpy(out + PLAN_ETAG - 2, "\"", 2);
}
