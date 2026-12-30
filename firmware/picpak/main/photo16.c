// photo16.c - see photo16.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "photo16.h"
#include "photo16_tables.h"

#include <string.h>

static const uint8_t HEAD[8] = {'P', 'P', 'C', '1', 'S', 0, 0, 0};

static uint32_t crc(uint32_t sum, const uint8_t *data, size_t len) {
    static const uint32_t STEP[16] = {
        0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
        0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C,
    };
    for (; len; len--, data++) {
        sum = STEP[(sum ^ *data) & 15] ^ sum >> 4;
        sum = STEP[(sum ^ *data >> 4) & 15] ^ sum >> 4;
    }
    return sum;
}

bool photo16_good(const uint8_t *photo, size_t len) {
    if (!photo || len != PHOTO16_BYTES || memcmp(photo, HEAD, sizeof HEAD)) return false;
    uint32_t sum = ~crc(crc(~0u, HEAD, sizeof HEAD), photo + PHOTO16_DOTS_AT, len - PHOTO16_DOTS_AT);
    const uint8_t *told = photo + sizeof HEAD;
    return sum == ((uint32_t)told[0] | (uint32_t)told[1] << 8 | (uint32_t)told[2] << 16 | (uint32_t)told[3] << 24);
}

static void translate(const uint8_t *photo, const uint8_t to[16], size_t from, uint8_t *out, size_t n) {
    const uint8_t *in = photo + PHOTO16_DOTS_AT + 2 * from;
    for (size_t i = 0; i < n; i++, in += 2)
        out[i] = (uint8_t)(to[in[0] >> 4] << 6 | to[in[0] & 15] << 4 | to[in[1] >> 4] << 2 | to[in[1] & 15]);
}

void photo16_inks(const uint8_t *photo, size_t from, uint8_t *out, size_t n) {
    translate(photo, PHOTO16_INK, from, out, n);
}

void photo16_pulses(const uint8_t *photo, int pass, size_t from, uint8_t *out, size_t n) {
    translate(photo, PHOTO16_PULSE[pass], from, out, n);
}
