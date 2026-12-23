// vault.h - keep the original program safe in unused memory, so both program slots are free for updates.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// The area belongs to the photo storage of the original program. It is only used when nothing is in it, and is
// empty again when the original program returns. That program keeps picture n at n * 0x8000, so this is the place of
// pictures 356 to 405. The power may fail at any moment: there is always one complete copy.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define VAULT_HEAD  0x10000u                  // notes about the copy, in a block of its own
#define VAULT_BLOCK 0x10000u

typedef struct {                              // addresses count from the start of the area; 0 is success
    int (*read)(void *at, uint32_t from, void *data, size_t size);
    int (*write)(void *at, uint32_t to, const void *data, size_t size);
    int (*erase)(void *at, uint32_t from, size_t size);   // whole blocks
    void *at;
} vault_flash_t;

typedef enum { VAULT_OK, VAULT_OCCUPIED, VAULT_FAILED } vault_result_t;

bool vault_holds(const vault_flash_t *vault, uint32_t *size);        // is a complete copy noted there?
bool vault_intact(const vault_flash_t *vault);                       // reads and checks the whole copy
vault_result_t vault_store(const vault_flash_t *vault, const vault_flash_t *from, uint32_t size);
bool vault_empty(const vault_flash_t *vault, uint32_t size);         // remove the copy, leave the area blank
