// ahead.h - the frame goes on with its playlist by itself, without the radio.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// At a visit the app gives the next turns of the playlist (plan_core.h). The frame fetches the images it does not have
// yet, keeps them (image_store.h) and shows each at its time. The app only does this when it knows what comes.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "plan_core.h"

// Fetch this image from the app and hand over its bytes as they come. False: that failed.
typedef bool (*ahead_get_t)(void *with, const char *image, bool (*take)(void *to, const uint8_t *data, size_t len), void *to);

bool ahead_has(const char *name);          // this very list, with all its images
void ahead_forget(void);
// A list from the app. Fetches what is missing until `fetch_ms` have passed (0: nothing) and keeps the turns before the
// first image that is still missing.
void ahead_take(const char *name, const uint8_t *data, size_t len, uint32_t fetch_ms, ahead_get_t get, void *with);
const char *ahead_told(char out[PLAN_NAME + 4]);   // "name:turns" for the report; empty: no list
uint32_t ahead_wait(void);                 // seconds until the next turn; 0: none
bool ahead_due(char etag[PLAN_ETAG]);      // a turn has come, or does in a moment; it is given once
// The app has told what is on the panel, asked at this moment of power_clock_s(). It had every turn until then. One that
// came during the visit stays, or the frame would skip it.
void ahead_passed(uint32_t until_s);
