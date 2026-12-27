// origin.h - the way back to the program the frame was sold with.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Installed over Bluetooth, this firmware sits next to the original program and shares its settings memory.
// Installed over USB there is no original program on the frame, and nothing here does anything.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_partition.h"

bool origin_present(void);

// The photo storage of the original program, and where in it the place for the copy (vault.h) starts. NULL on a frame
// with our own memory layout.
const esp_partition_t *origin_photos(uint32_t *vault_start);

// An update needs the place the original program is in. This copies it to unused memory first (vault.h), so it can
// still come back. Returns NULL, or the reason it cannot.
const char *origin_put_aside(void);

// Start the original program from now on and forget what this firmware saved. Returns only when that failed.
void origin_restore(void);

// A start counts as good once the frame can be set up. Until then the bootloader of the frame brings the original
// program back at the next restart; the count is for a bootloader that does not.
void origin_count_start(void);
void origin_start_was_good(void);
void origin_forgive_start(void);   // it stopped for another reason
