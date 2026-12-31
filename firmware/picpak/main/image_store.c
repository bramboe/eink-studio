// image_store.c - see image_store.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "image_store.h"
#include "board.h"
#include "photo16.h"

#include <string.h>
#include "mbedtls/sha256.h"

#define SECTOR   0x1000u
#define NOTE_AT  256u
#define MARKS    512u         // the mark and the note are in the first bytes
#define IMAGE_AT SECTOR
#define SECTORS(size) (((size) + SECTOR - 1) / SECTOR)
typedef struct { char started[8], done[8]; uint32_t size; } kind_t;
static const kind_t KINDS[] = {
    {"EISIMAGE", "EISIMG01", EPD_FB_BYTES},
    {"EISIMAG2", "EISIMG02", PHOTO16_BYTES},
};
#define KIND_COUNT (sizeof KINDS / sizeof KINDS[0])
_Static_assert(IMAGE_AT + SECTORS(PHOTO16_BYTES) * SECTOR <= IMAGE_PLACE, "a photo has to fit in a place");
typedef struct { char mark[8]; uint32_t number; char tag[IMAGE_TAG_MAX]; uint8_t sum[32]; uint8_t check[8]; } note_t;
static uint8_t s_part[512];

static void check_of(const note_t *note, uint8_t out[32]) {
    mbedtls_sha256((const uint8_t *)note, offsetof(note_t, check), out, 0);
}

static const kind_t *kind_of_size(size_t size) {
    for (size_t i = 0; i < KIND_COUNT; i++) if (KINDS[i].size == size) return &KINDS[i];
    return NULL;
}
static const kind_t *kind_of_note(const note_t *note) {
    for (size_t i = 0; i < KIND_COUNT; i++) if (!memcmp(note->mark, KINDS[i].done, sizeof note->mark)) return &KINDS[i];
    return NULL;
}
// What this place was last used for. NULL: nothing of ours.
static const kind_t *kind_of_place(const vault_flash_t *flash, uint32_t place) {
    char mark[8];
    if (flash->read(flash->at, place * IMAGE_PLACE, mark, sizeof mark)) return NULL;
    for (size_t i = 0; i < KIND_COUNT; i++) if (!memcmp(mark, KINDS[i].started, sizeof mark)) return &KINDS[i];
    return NULL;
}

static bool read_note(const vault_flash_t *flash, uint32_t place, note_t *note) {
    uint8_t check[32];
    if (flash->read(flash->at, place * IMAGE_PLACE + NOTE_AT, note, sizeof *note)) return false;
    if (!kind_of_note(note)) return false;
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

// How far a place is ours, counted from its start: left by us, also when the power failed halfway.
static uint32_t used(const kind_t *kind) { return kind ? IMAGE_AT + SECTORS(kind->size) * SECTOR : 0; }

// Is there room for an image of this kind, all of it blank or ours? Anything else belongs to the owner.
static bool ours(const vault_flash_t *flash, uint32_t place, const kind_t *kind) {
    uint32_t start = place * IMAGE_PLACE, from = used(kind_of_place(flash, place)), to = used(kind);
    return blank(flash, start + (from ? from : MARKS), start + (to > from ? to : from));
}

// The mark goes last, so whatever is left stays recognisable.
static bool erase(const vault_flash_t *flash, uint32_t place, const kind_t *kind) {
    uint32_t start = place * IMAGE_PLACE, before = used(kind_of_place(flash, place)), size = used(kind);
    if (before > size) size = before;
    return !flash->erase(flash->at, start + IMAGE_AT, size - IMAGE_AT) && !flash->erase(flash->at, start, SECTOR);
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

bool image_store_save(const vault_flash_t *flash, const char *tag, const uint8_t *image, size_t size) {
    note_t last = {0}, note = {0};
    const kind_t *kind = kind_of_size(size);
    if (!kind || !tag[0] || strlen(tag) >= sizeof note.tag) return false;
    int at = newest(flash, &last);
    memcpy(note.mark, kind->done, sizeof note.mark);
    strcpy(note.tag, tag);
    note.number = last.number + 1;
    mbedtls_sha256(image, size, note.sum, 0);
    if (at >= 0 && !strcmp(last.tag, tag) && !memcmp(last.sum, note.sum, sizeof note.sum)) return true;
    uint8_t check[32];
    check_of(&note, check);
    memcpy(note.check, check, sizeof note.check);
    for (uint32_t i = 1; i <= IMAGE_PLACES; i++) {
        uint32_t place = (uint32_t)(at + (int)i) % IMAGE_PLACES, start = place * IMAGE_PLACE;
        if (!ours(flash, place, kind)) continue;
        return erase(flash, place, kind) && !flash->write(flash->at, start, kind->started, sizeof kind->started) &&
               !flash->write(flash->at, start + IMAGE_AT, image, size) &&
               !flash->write(flash->at, start + NOTE_AT, &note, sizeof note);
    }
    return false;
}

static int find(const vault_flash_t *flash, const char *tag, note_t *note) {
    int at = tag[0] ? newest(flash, note) : -1;
    return at < 0 || strcmp(note->tag, tag) ? -1 : at;
}

size_t image_store_size(const vault_flash_t *flash, const char *tag) {
    note_t note = {0};
    return find(flash, tag, &note) < 0 ? 0 : kind_of_note(&note)->size;
}

bool image_store_load(const vault_flash_t *flash, const char *tag, uint8_t *image, size_t size) {
    note_t note = {0};
    uint8_t sum[32];
    int at = find(flash, tag, &note);
    if (at < 0 || kind_of_note(&note)->size != size) return false;
    if (flash->read(flash->at, (uint32_t)at * IMAGE_PLACE + IMAGE_AT, image, size)) return false;
    mbedtls_sha256(image, size, sum, 0);
    return !memcmp(sum, note.sum, sizeof sum);
}

void image_store_clear(const vault_flash_t *flash) {
    for (uint32_t i = 0; i < IMAGE_PLACES; i++) {
        const kind_t *was = kind_of_place(flash, i);
        if (was || (ours(flash, i, &KINDS[0]) && !blank(flash, i * IMAGE_PLACE, i * IMAGE_PLACE + MARKS)))
            erase(flash, i, &KINDS[0]);
    }
}
