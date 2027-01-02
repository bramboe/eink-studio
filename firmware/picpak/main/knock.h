// knock.h - which movement is a knock, and how often one may start the radio. No hardware here, so a computer can try it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Two frames that are tapped against each other both stop within a few thousandths of a second, and both feel it at
// the same moment. The app puts two of those together; one frame alone cannot know what it was.
//
// What the sensor can tell apart is how abruptly the force changes. A hand that picks a frame up or shakes it needs
// a tenth of a second for what a knock does in two measurements, and a door that slams moves a wall far less. But
// putting a frame on a table is a knock too. While the frame sleeps the sensor measures 26 times a second and mostly
// misses a knock, so it only feels one after moving has woken it: whoever taps two frames has picked them up first.
//
// The limits come from arithmetic and the data sheet, not from a real frame. It tells how hard a knock was, so that
// real ones can correct them.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define KNOCK_HZ         833     // measurements a second while it listens, with 8 g as the most
#define KNOCK_MG(raw)    ((raw) * 244 / 1000)
#define KNOCK_JOLT_MG    750     // this much change within two measurements, 2.4 ms
#define KNOCK_SETTLE     25      // the first measurements come from nothing, which looks like a jolt
#define KNOCK_QUIET_MS   700     // this long without a jolt: that was the last one
#define KNOCK_LONGEST_MS 3000    // jolts that go on for longer are no knocking: a bag, a bicycle
// One in so many, 26 a second, tells moving from lying still. Finer than the 250 mg that wakes the frame: a hand that
// holds it trembles, and it should not fall asleep again just before the knock. move_budget.h ends it in any case.
#define KNOCK_MOVED_EACH 32
#define KNOCK_MOVED_MG   50

typedef struct { int64_t at_us; uint16_t mg; } knocked_t;   // when, on esp_timer, and how hard; zeros: there was none

typedef struct {
    int16_t before[2][3], still[3];
    uint32_t count, first_ms, last_ms;
    uint16_t row_mg, jolt_mg;   // the strongest: of these jolts, and of everything
    bool in_row, moved;         // moved: since the time before
} knock_t;                      // starts as zeros

static inline int knock_change(const int16_t a[3], const int16_t b[3]) {
    int most = 0;
    for (int i = 0; i < 3; i++) {
        int change = a[i] > b[i] ? a[i] - b[i] : b[i] - a[i];
        if (change > most) most = change;
    }
    return KNOCK_MG(most);
}

// Give it the new measurements, the last one from now; below zero: some were lost. True once somebody knocked and
// then stopped. Of several knocks the last one counts, at last_ms: the first may have come while one of the two
// frames was still starting, and then they would tell about different ones.
static inline bool knock_feel(knock_t *k, const int16_t (*measured)[3], int n, uint32_t now_ms) {
    k->moved = false;
    if (n < 0) k->count = 0;
    for (int i = 0; i < n; i++, k->count++) {
        const int16_t *m = measured[i];
        int jolt = k->count >= KNOCK_SETTLE ? knock_change(m, k->before[1]) : 0;
        if (jolt > k->jolt_mg) k->jolt_mg = (uint16_t)jolt;
        if (jolt >= KNOCK_JOLT_MG) {
            k->last_ms = now_ms - (uint32_t)(n - 1 - i) * 1000 / KNOCK_HZ;
            if (!k->in_row) { k->in_row = true; k->first_ms = k->last_ms; k->row_mg = 0; }
            if (jolt > k->row_mg) k->row_mg = (uint16_t)jolt;
        }
        if (k->count % KNOCK_MOVED_EACH == KNOCK_SETTLE) {
            if (k->count > KNOCK_SETTLE && knock_change(m, k->still) > KNOCK_MOVED_MG) k->moved = true;
            memcpy(k->still, m, sizeof k->still);
        }
        memcpy(k->before[1], k->before[0], sizeof k->before[1]);
        memcpy(k->before[0], m, sizeof k->before[0]);
    }
    if (!k->in_row || now_ms - k->last_ms < KNOCK_QUIET_MS) return false;
    k->in_row = false;
    return k->last_ms - k->first_ms <= KNOCK_LONGEST_MS;
}

// A frame cannot know whether someone is making a group in the app, so it has to ask, and that costs a visit. After
// three of those in vain it only watches for a computer, as before. Every eight hours gives one back; a press, or a
// knock the app was waiting for, gives back all of them.
#define KNOCK_IN_VAIN 3
#define KNOCK_BACK_S  28800

typedef struct { uint8_t in_vain; uint32_t since_s; } knock_budget_t;   // starts as zeros

static inline bool knock_may_tell(knock_budget_t *b, uint32_t now_s) {
    while (b->in_vain && now_s - b->since_s >= KNOCK_BACK_S) {
        b->in_vain--;
        b->since_s += KNOCK_BACK_S;
    }
    return b->in_vain < KNOCK_IN_VAIN;
}

static inline void knock_told(knock_budget_t *b, uint32_t now_s, bool awaited) {
    if (awaited) *b = (knock_budget_t){0};
    else if (!b->in_vain++) b->since_s = now_s;
}

// Put it in a report that is ready, as late as possible: the app only knows when a report arrives, so it has to hear
// how long ago the knock was. False, and the same report: no room.
#define KNOCK_TEXT 40   // what it adds at most

static inline bool knock_add(char *report, size_t room, knocked_t knock, int64_t now_us) {
    size_t n = strlen(report);
    if (!knock.at_us || n < 2 || n + KNOCK_TEXT >= room) return false;
    snprintf(report + n - 1, room - n + 1, ",\"knock_ms\":%lu,\"knock_mg\":%u}",
             (unsigned long)((now_us - knock.at_us) / 1000), (unsigned)knock.mg);
    return true;
}
