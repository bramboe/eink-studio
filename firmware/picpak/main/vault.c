// vault.c - see vault.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "vault.h"

#include <string.h>
#include "mbedtls/sha256.h"

#define DONE_AT 256u
#define MARKS   512u          // both marks are in the first bytes
static const char STARTED[8] = "EISVAULT", DONE[8] = "EISSAFE1";
typedef struct { char mark[8]; uint32_t size; uint8_t sum[32]; uint8_t check[8]; } done_t;
static uint8_t s_part[4096];

static void check_of(const done_t *done, uint8_t out[32]) {
    mbedtls_sha256((const uint8_t *)done, offsetof(done_t, check), out, 0);
}

static bool read_done(const vault_flash_t *vault, done_t *done) {
    uint8_t check[32];
    if (vault->read(vault->at, DONE_AT, done, sizeof *done) || memcmp(done->mark, DONE, sizeof DONE)) return false;
    check_of(done, check);
    return !memcmp(check, done->check, sizeof done->check);
}

bool vault_holds(const vault_flash_t *vault, uint32_t *size) {
    done_t done;
    if (!read_done(vault, &done)) return false;
    if (size) *size = done.size;
    return true;
}

static bool blank(const uint8_t *data, size_t size) {
    for (size_t i = 0; i < size; i++) if (data[i] != 0xFF) return false;
    return true;
}

static bool area_blank(const vault_flash_t *flash, uint32_t from, uint32_t size) {
    for (uint32_t done = 0; done < size; done += sizeof s_part)
        if (flash->read(flash->at, from + done, s_part, sizeof s_part) || !blank(s_part, sizeof s_part)) return false;
    return true;
}

static bool sum_of(const vault_flash_t *flash, uint32_t from, uint32_t size, uint8_t out[32]) {
    mbedtls_sha256_context sum;
    mbedtls_sha256_init(&sum);
    bool ok = !mbedtls_sha256_starts(&sum, 0);
    for (uint32_t done = 0; ok && done < size; done += sizeof s_part)
        ok = !flash->read(flash->at, from + done, s_part, sizeof s_part) &&
             !mbedtls_sha256_update(&sum, s_part, sizeof s_part);
    ok = ok && !mbedtls_sha256_finish(&sum, out);
    mbedtls_sha256_free(&sum);
    return ok;
}

bool vault_intact(const vault_flash_t *vault) {
    done_t done;
    uint8_t sum[32];
    return read_done(vault, &done) && sum_of(vault, VAULT_HEAD, done.size, sum) && !memcmp(sum, done.sum, sizeof sum);
}

static bool erase(const vault_flash_t *flash, uint32_t from, uint32_t size) {
    for (uint32_t done = 0; done < size; done += VAULT_BLOCK)
        if (flash->erase(flash->at, from + done, VAULT_BLOCK)) return false;
    return true;
}

// Is what is there an attempt of ours that was cut off? Then it may go. Anything else is a photo of the owner.
static bool ours(const vault_flash_t *vault, uint32_t size) {
    char mark[sizeof STARTED];
    if (vault->read(vault->at, 0, mark, sizeof mark)) return false;
    if (!memcmp(mark, STARTED, sizeof mark)) return true;
    // The power may also fail while the marks are written or erased. A photo is much longer than they are.
    if (!area_blank(vault, VAULT_HEAD, size)) return false;
    for (uint32_t at = 0; at < VAULT_HEAD; at += sizeof s_part) {
        uint32_t skip = at ? 0 : MARKS;
        if (vault->read(vault->at, at, s_part, sizeof s_part) || !blank(s_part + skip, sizeof s_part - skip)) return false;
    }
    return true;
}

vault_result_t vault_store(const vault_flash_t *vault, const vault_flash_t *from, uint32_t size) {
    if (!size || size % VAULT_BLOCK) return VAULT_FAILED;
    if (vault_intact(vault)) return VAULT_OK;
    if (!ours(vault, size)) return VAULT_OCCUPIED;
    // The copy goes first and the mark last, so a cut never leaves something that looks like a photo.
    if (!erase(vault, VAULT_HEAD, size) || !erase(vault, 0, VAULT_HEAD)) return VAULT_FAILED;
    if (vault->write(vault->at, 0, STARTED, sizeof STARTED)) return VAULT_FAILED;
    for (uint32_t done = 0; done < size; done += sizeof s_part) {
        if (from->read(from->at, done, s_part, sizeof s_part)) return VAULT_FAILED;
        if (!blank(s_part, sizeof s_part) && vault->write(vault->at, VAULT_HEAD + done, s_part, sizeof s_part))
            return VAULT_FAILED;
    }
    done_t note = {.size = size};
    uint8_t copy[32], check[32];
    memcpy(note.mark, DONE, sizeof DONE);
    if (!sum_of(from, 0, size, note.sum) || !sum_of(vault, VAULT_HEAD, size, copy) ||
        memcmp(note.sum, copy, sizeof copy)) return VAULT_FAILED;
    check_of(&note, check);
    memcpy(note.check, check, sizeof note.check);
    if (vault->write(vault->at, DONE_AT, &note, sizeof note)) return VAULT_FAILED;
    return vault_holds(vault, NULL) ? VAULT_OK : VAULT_FAILED;
}

bool vault_empty(const vault_flash_t *vault, uint32_t size) {
    static const uint8_t NOTHING[sizeof(done_t)];
    // Zeros can be written over anything: first the copy stops counting, then it goes.
    return !vault->write(vault->at, DONE_AT, NOTHING, sizeof NOTHING) && erase(vault, VAULT_HEAD, size) &&
           erase(vault, 0, VAULT_HEAD);
}
