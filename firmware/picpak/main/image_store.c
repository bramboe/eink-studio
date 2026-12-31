// image_store.c - see image_store.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "image_store.h"
#include "board.h"
#include "photo16.h"

#include <stdio.h>
#include <stdlib.h>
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

void shelf_look(shelf_t *shelf) {
    note_t note;
    shelf->into = -1;
    for (uint32_t i = 0; i < shelf->places; i++) {
        shelf_row_t *row = &shelf->rows[i];
        memset(row, 0, sizeof *row);
        if (!read_note(&shelf->flash, i, &note) || strlen(note.tag) >= sizeof row->tag) continue;
        strcpy(row->tag, note.tag);
        row->number = note.number;
        row->size = kind_of_note(&note)->size;
    }
}

int shelf_find(const shelf_t *shelf, const char *tag) {
    for (uint32_t i = 0; i < shelf->places; i++)
        if (shelf->rows[i].number && !strcmp(shelf->rows[i].tag, tag)) return (int)i;
    return -1;
}

void shelf_stop(shelf_t *shelf) {
    if (shelf->into < 0) return;
    mbedtls_sha256_free(shelf->sum);
    free(shelf->sum);
    shelf->sum = NULL;
    shelf->into = -1;
}

bool shelf_room(shelf_t *shelf, size_t size, bool (*needed)(const char *tag)) {
    const kind_t *kind = kind_of_size(size);
    shelf_stop(shelf);
    uint32_t from = 0;   // the places are tried from the lowest number up, and in order for the same number
    for (int last = -1; kind;) {
        int best = -1;
        for (uint32_t i = 0; i < shelf->places; i++) {
            uint32_t number = shelf->rows[i].number;
            if (number < from || (number == from && (int)i <= last)) continue;
            if (number && needed(shelf->rows[i].tag)) continue;
            if (best < 0 || number < shelf->rows[best].number) best = (int)i;
        }
        if (best < 0) return false;
        from = shelf->rows[best].number;
        last = best;
        uint32_t place = (uint32_t)best, start = place * IMAGE_PLACE;
        if (!ours(&shelf->flash, place, kind)) continue;
        bool fresh = !kind_of_place(&shelf->flash, place) && blank(&shelf->flash, start, start + MARKS);
        shelf->rows[place].number = 0;
        if (!fresh && !erase(&shelf->flash, place, kind)) return false;
        if (shelf->flash.write(shelf->flash.at, start, kind->started, sizeof kind->started)) return false;
        shelf->sum = calloc(1, sizeof(mbedtls_sha256_context));
        if (!shelf->sum) return false;
        mbedtls_sha256_init(shelf->sum);
        mbedtls_sha256_starts(shelf->sum, 0);
        shelf->into = best;
        shelf->size = (uint32_t)size;
        shelf->done = 0;
        return true;
    }
    return false;
}

bool shelf_add(shelf_t *shelf, const uint8_t *data, size_t len) {
    if (shelf->into < 0 || len > shelf->size - shelf->done) return false;
    uint32_t to = (uint32_t)shelf->into * IMAGE_PLACE + IMAGE_AT + shelf->done;
    if (shelf->flash.write(shelf->flash.at, to, data, len)) return false;
    mbedtls_sha256_update(shelf->sum, data, len);
    shelf->done += (uint32_t)len;
    return true;
}

// The name of an image is the start of its checksum, so it tells whether this is the right one, and undamaged.
bool shelf_keep(shelf_t *shelf, const char *tag) {
    if (shelf->into < 0) return false;
    uint32_t place = (uint32_t)shelf->into, start = place * IMAGE_PLACE, highest = 0;
    note_t note = {0};
    char name[SHELF_TAG_MAX] = "\"";
    uint8_t check[32];
    mbedtls_sha256_finish(shelf->sum, note.sum);
    bool whole = shelf->done == shelf->size;
    shelf_stop(shelf);
    for (int i = 0; i < 16; i++) snprintf(name + 1 + 2 * i, 3, "%02x", note.sum[i]);
    strcat(name, "\"");
    if (!whole || strcmp(name, tag)) return false;
    for (uint32_t i = 0; i < shelf->places; i++) if (shelf->rows[i].number > highest) highest = shelf->rows[i].number;
    memcpy(note.mark, kind_of_size(shelf->size)->done, sizeof note.mark);
    strcpy(note.tag, tag);
    note.number = highest + 1;
    check_of(&note, check);
    memcpy(note.check, check, sizeof note.check);
    if (shelf->flash.write(shelf->flash.at, start + NOTE_AT, &note, sizeof note)) return false;
    shelf->rows[place] = (shelf_row_t){.number = note.number, .size = shelf->size};
    strcpy(shelf->rows[place].tag, tag);
    return true;
}

bool shelf_load(const shelf_t *shelf, int place, uint8_t *image) {
    note_t note;
    uint8_t sum[32];
    const shelf_row_t *row = &shelf->rows[place];
    if (!read_note(&shelf->flash, (uint32_t)place, &note) || strcmp(note.tag, row->tag)) return false;
    if (shelf->flash.read(shelf->flash.at, (uint32_t)place * IMAGE_PLACE + IMAGE_AT, image, row->size)) return false;
    mbedtls_sha256(image, row->size, sum, 0);
    return !memcmp(sum, note.sum, sizeof sum);
}

void shelf_drop(shelf_t *shelf, int place) {
    erase(&shelf->flash, (uint32_t)place, kind_of_size(shelf->rows[place].size));
    shelf->rows[place].number = 0;
}

void image_store_clear(const vault_flash_t *flash) { shelf_clear(flash, IMAGE_PLACES); }

void shelf_clear(const vault_flash_t *flash, uint32_t places) {
    for (uint32_t i = 0; i < places; i++) {
        const kind_t *was = kind_of_place(flash, i);
        if (was || (ours(flash, i, &KINDS[0]) && !blank(flash, i * IMAGE_PLACE, i * IMAGE_PLACE + MARKS)))
            erase(flash, i, &KINDS[0]);
    }
}
