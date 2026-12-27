// image_store.h - keep the last image from the app in unused memory, so the frame can put it back by itself.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Every new image goes to the next of a few places, so the memory wears evenly. A place counts once its note is
// written, which happens last. Like the vault, it only uses memory that is blank or was its own.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "vault.h"

#define IMAGE_PLACES     6u
#define IMAGE_PLACE      0x10000u               // apart; only the first part of each is used
#define IMAGE_STORE_SIZE (IMAGE_PLACES * IMAGE_PLACE)
#define IMAGE_TAG_MAX    80

bool image_store_save(const vault_flash_t *flash, const char *tag, const uint8_t *image);
bool image_store_load(const vault_flash_t *flash, const char *tag, uint8_t *image);   // false: not there, or damaged
void image_store_clear(const vault_flash_t *flash);                                   // leaves its places blank
