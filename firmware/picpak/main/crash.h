// crash.h - notice a restart the frame did not ask for, tell the app, and never stay awake for ever.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdint.h>
#include "crash_core.h"
#include "esp_system.h"

void crash_begin(esp_reset_reason_t reason);   // first thing at a start
void crash_doing(doing_t what);                // from now on
void crash_limit(uint32_t seconds);            // restart if the frame is still awake this long from now; 0: no limit
uint32_t crash_rest_s(void);                   // sleep this long first; 0: go on
void crash_ended_well(void);                   // this wake did what it should
const crash_memory_t *crash_to_tell(void);     // NULL: nothing happened since the app last heard
void crash_told(void);
