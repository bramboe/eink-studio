// updater.h - replace this program with a newer one from the app, over Wi-Fi.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include "update_check.h"

// Gets one part of the program into out. Returns its length, or -1.
typedef int (*update_part_t)(void *with, unsigned part, uint8_t *out, size_t cap);
#define UPDATE_PART 28672u      // fits the image buffer; the app sends the same size

// Restarts into the new program. Returns only when that failed, with the reason for the app.
const char *updater_run(const update_offer_t *offer, uint8_t *buffer, update_part_t get, void *with);

// The first start of a new program is a trial: unless it reaches the app, the previous one comes back.
bool updater_on_trial(void);
void updater_approve(void);
void updater_go_back(void);     // returns only when there is nothing to go back to
