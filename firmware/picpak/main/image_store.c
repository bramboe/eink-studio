// image_store.c - see image_store.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "image_store.h"
#include "board.h"

#include <string.h>
#include "mbedtls/sha256.h"

#define SECTOR   0x1000u
#define NOTE_AT  256u
#define MARKS    512u         // the mark and the note are in the first bytes
#define IMAGE_AT SECTOR
#define SECTORS  ((EPD_FB_BYTES + SECTOR - 1) / SECTOR)
static const char STARTED[8] = "EISIMAGE", DONE[8] = "EISIMG01";
typedef struct { char mark[8]; uint32_t number; char tag[IMAGE_TAG_MAX]; uint8_t sum[32]; uint8_t check[8]; } note_t;
static uint8_t s_part[512];

static void check_of(const note_t *note, uint8_t out[32]) {
    mbedtls_sha256((const uint8_t *)note, offsetof(note_t, check), out, 0);
}

static bool read_note(const vault_flash_t *flash, uint32_t place, note_t *note) {
    uint8_t check[32];
    if (flash->read(flash->at, place * IMAGE_PLACE + NOTE_AT, note, sizeof *note)) return false;
    if (memcmp(note->mark, DONE, sizeof DONE)) return false;
    check_of(note, check);
    return !memcmp(check, note->check, sizeof note->check) && !note->tag[IMAGE_TAG_MAX - 1];
}

static bool blank(const vault_flash_t *flash, uint32_t from, uint32_t to) {
    for (; from < to; from += sizeof s_part) {
        if (flash->read(flash->at, from, s_part, sizeof s_part)) return false;
        for (size_t i = 0; i < sizeof s_part; i++) if (s_part[i] != 0xFF) return false;
    }
    return true;
}

// Blank, or left by us, also when the power failed halfway. Anything else belongs to the owner.
static bool ours(const vault_flash_t *flash, uint32_t place) {
    uint32_t start = place * IMAGE_PLACE;
    char mark[sizeof STARTED];
    if (flash->read(flash->at, start, mark, sizeof mark)) return false;
    return !memcmp(mark, STARTED, sizeof mark) || blank(flash, start + MARKS, start + IMAGE_AT + SECTORS * SECTOR);
}

// The mark goes last, so whatever is left stays recognisable.
static bool erase(const vault_flash_t *flash, uint32_t place) {
    uint32_t start = place * IMAGE_PLACE;
    return !flash->erase(flash->at, start + IMAGE_AT, SECTORS * SECTOR) && !flash->erase(flash->at, start, SECTOR);
}

static int newest(const vault_flash_t *flash, note_t *note) {
    int found = -1;
    note_t next;
    for (uint32_t i = 0; i < IMAGE_PLACES; i++)
        if (read_note(flash, i, &next) && (found < 0 || next.number > note->number)) {
            *note = next;
            found = (int)i;
        }
    return found;
}

bool image_store_save(const vault_flash_t *flash, const char *tag, const uint8_t *image) {
    note_t last = {0}, note = {0};
    if (!tag[0] || strlen(tag) >= sizeof note.tag) return false;
    int at = newest(flash, &last);
    memcpy(note.mark, DONE, sizeof DONE);
    strcpy(note.tag, tag);
    note.number = last.number + 1;
    mbedtls_sha256(image, EPD_FB_BYTES, note.sum, 0);
    if (at >= 0 && !strcmp(last.tag, tag) && !memcmp(last.sum, note.sum, sizeof note.sum)) return true;
    uint8_t check[32];
    check_of(&note, check);
    memcpy(note.check, check, sizeof note.check);
    for (uint32_t i = 1; i <= IMAGE_PLACES; i++) {
        uint32_t place = (uint32_t)(at + (int)i) % IMAGE_PLACES, start = place * IMAGE_PLACE;
        if (!ours(flash, place)) continue;
        return erase(flash, place) && !flash->write(flash->at, start, STARTED, sizeof STARTED) &&
               !flash->write(flash->at, start + IMAGE_AT, image, EPD_FB_BYTES) &&
               !flash->write(flash->at, start + NOTE_AT, &note, sizeof note);
    }
    return false;
}

bool image_store_load(const vault_flash_t *flash, const char *tag, uint8_t *image) {
    note_t note = {0};
    uint8_t sum[32];
    int at = tag[0] ? newest(flash, &note) : -1;
    if (at < 0 || strcmp(note.tag, tag)) return false;
    if (flash->read(flash->at, (uint32_t)at * IMAGE_PLACE + IMAGE_AT, image, EPD_FB_BYTES)) return false;
    mbedtls_sha256(image, EPD_FB_BYTES, sum, 0);
    return !memcmp(sum, note.sum, sizeof sum);
}

void image_store_clear(const vault_flash_t *flash) {
    for (uint32_t i = 0; i < IMAGE_PLACES; i++) {
        uint32_t start = i * IMAGE_PLACE;
        if (ours(flash, i) && !blank(flash, start, start + IMAGE_AT + SECTORS * SECTOR)) erase(flash, i);
    }
}
