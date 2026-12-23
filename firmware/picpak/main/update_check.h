// update_check.h - is this update really from the maker of this firmware, and newer?
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    char version[20];
    uint32_t size;
    uint8_t sum[32];           // SHA-256 of the program
    uint8_t signature[80];     // ECDSA P-256, DER
    uint8_t signature_len;
} update_offer_t;

bool update_from_hex(const char *text, uint8_t *out, size_t cap, size_t *len);
bool update_newer(const char *version, const char *than);        // both exactly N.N.N
bool update_signed(const update_offer_t *offer, const char *public_key);   // hex of the uncompressed point
