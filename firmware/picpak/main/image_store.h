// image_store.h - keep the last image from the app in unused memory, so the frame can put it back by itself.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Every new image goes to the next of a few places, so the memory wears evenly. A place counts once its note is
// written, which happens last. Like the vault, it only uses memory that is blank or was its own.
// An image is one in four inks, or a photo in 16 shades (photo16.h). That one is larger and has marks of its own: a
// place that held only small images may have something of the owner behind them.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "vault.h"

#define IMAGE_PLACES     6u
#define IMAGE_PLACE      0x10000u               // apart; a photo in 16 shades fills one
#define IMAGE_STORE_SIZE (IMAGE_PLACES * IMAGE_PLACE)
#define IMAGE_TAG_MAX    80
#define SHELF_TAG_MAX    36                     // `"` and 32 characters and `"`

bool image_store_save(const vault_flash_t *flash, const char *tag, const uint8_t *image, size_t size);
size_t image_store_size(const vault_flash_t *flash, const char *tag);   // 0: not there
bool image_store_load(const vault_flash_t *flash, const char *tag, uint8_t *image, size_t size);   // false: or damaged
void image_store_clear(const vault_flash_t *flash);                                   // leaves its places blank

// The shelf: images for later (ahead.h), in more of the same places. Here every image counts, not only the last one,
// and a new one goes where nothing is needed any more, the oldest first.
typedef struct { uint32_t number, size; char tag[SHELF_TAG_MAX]; } shelf_row_t;   // number 0: nothing in this place
typedef struct {
    vault_flash_t flash;
    uint32_t places;
    shelf_row_t *rows;       // room for `places` of them
    int into;                // the place being filled; below 0: none
    uint32_t size, done;
    void *sum;
} shelf_t;

void shelf_look(shelf_t *shelf);                               // fills the rows
int shelf_find(const shelf_t *shelf, const char *tag);         // below 0: not there
bool shelf_room(shelf_t *shelf, size_t size, bool (*needed)(const char *tag));
bool shelf_add(shelf_t *shelf, const uint8_t *data, size_t len);
bool shelf_keep(shelf_t *shelf, const char *tag);              // false: not complete, or not the image of that name
bool shelf_load(const shelf_t *shelf, int place, uint8_t *image);
void shelf_stop(shelf_t *shelf);                               // nothing more comes for the place being filled
void shelf_drop(shelf_t *shelf, int place);                    // it turned out to be damaged
void shelf_clear(const vault_flash_t *flash, uint32_t places);
