// update_check.c - see update_check.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "update_check.h"

#include <stdio.h>
#include <string.h>
#include "mbedtls/ecdsa.h"
#include "mbedtls/sha256.h"

static int digit(char c) {
    return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
}

bool update_from_hex(const char *text, uint8_t *out, size_t cap, size_t *len) {
    size_t n = strlen(text);
    if (!n || n % 2 || n / 2 > cap) return false;
    for (size_t i = 0; i < n / 2; i++) {
        int high = digit(text[2 * i]), low = digit(text[2 * i + 1]);
        if (high < 0 || low < 0) return false;
        out[i] = (uint8_t)(high << 4 | low);
    }
    *len = n / 2;
    return true;
}

static bool parts_of(const char *version, unsigned out[3]) {
    for (int i = 0; i < 3; i++) {
        unsigned value = 0;
        int digits = 0;
        for (; *version >= '0' && *version <= '9' && digits < 4; version++, digits++)
            value = value * 10 + (unsigned)(*version - '0');
        if (!digits || *version != (i < 2 ? '.' : '\0')) return false;
        if (i < 2) version++;
        out[i] = value;
    }
    return true;
}

bool update_newer(const char *version, const char *than) {
    unsigned a[3], b[3];
    if (!parts_of(version, a) || !parts_of(than, b)) return false;
    for (int i = 0; i < 3; i++) if (a[i] != b[i]) return a[i] > b[i];
    return false;
}

// What is signed says which device, version and program it is, so no part can be swapped. See tools/signing.py.
bool update_signed(const update_offer_t *offer, const char *public_key) {
    char text[160], sum[65];
    uint8_t point[65], hash[32];
    size_t len;
    for (int i = 0; i < 32; i++) snprintf(sum + 2 * i, 3, "%02x", offer->sum[i]);
    int n = snprintf(text, sizeof text, "eink-studio-frame\npicpak\n%s\n%lu\n%s\n", offer->version,
                     (unsigned long)offer->size, sum);
    if (n < 0 || (size_t)n >= sizeof text || !update_from_hex(public_key, point, sizeof point, &len) ||
        len != sizeof point || mbedtls_sha256((const uint8_t *)text, (size_t)n, hash, 0)) return false;
    mbedtls_ecdsa_context key;
    mbedtls_ecdsa_init(&key);
    bool ok = !mbedtls_ecp_group_load(&key.MBEDTLS_PRIVATE(grp), MBEDTLS_ECP_DP_SECP256R1) &&
              !mbedtls_ecp_point_read_binary(&key.MBEDTLS_PRIVATE(grp), &key.MBEDTLS_PRIVATE(Q), point, len) &&
              !mbedtls_ecp_check_pubkey(&key.MBEDTLS_PRIVATE(grp), &key.MBEDTLS_PRIVATE(Q)) &&
              !mbedtls_ecdsa_read_signature(&key, hash, sizeof hash, offer->signature, offer->signature_len);
    mbedtls_ecdsa_free(&key);
    return ok;
}
