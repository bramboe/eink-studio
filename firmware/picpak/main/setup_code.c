// setup_code.c - see setup_code.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// ESP-IDF has a function for this, but it returns a shortened salt when the first byte happens to be zero, after
// which the right code is refused (1 in 256 times).
#include "setup_code.h"
#include <string.h>
#include "esp_random.h"
#include "mbedtls/bignum.h"
#include "mbedtls/dhm.h"
#include "mbedtls/sha512.h"

static const uint8_t PRIME[] = MBEDTLS_DHM_RFC3526_MODP_3072_P_BIN;   // the SRP group of RFC 5054 is the same

esp_err_t setup_code_secret(const char *code, setup_secret_t *out) {
    uint8_t text[64], digest[16 + 64];
    size_t name = strlen(SETUP_USERNAME), len = strlen(code);
    if (name + 1 + len > sizeof text) return ESP_ERR_INVALID_ARG;
    memcpy(text, SETUP_USERNAME, name);
    text[name] = ':';
    memcpy(text + name + 1, code, len);
    esp_fill_random(out->salt, sizeof out->salt);
    out->salt[0] |= 0x80;

    // x = H(salt | H(name ":" code)), verifier = 5^x mod N
    memcpy(digest, out->salt, 16);
    mbedtls_mpi n, g, x, v;
    mbedtls_mpi_init(&n); mbedtls_mpi_init(&g); mbedtls_mpi_init(&x); mbedtls_mpi_init(&v);
    uint8_t hash[64];
    int rc = mbedtls_sha512(text, name + 1 + len, digest + 16, 0);
    if (!rc) rc = mbedtls_sha512(digest, sizeof digest, hash, 0);
    if (!rc) rc = mbedtls_mpi_read_binary(&n, PRIME, sizeof PRIME);
    if (!rc) rc = mbedtls_mpi_lset(&g, 5);
    if (!rc) rc = mbedtls_mpi_read_binary(&x, hash, sizeof hash);
    if (!rc) rc = mbedtls_mpi_exp_mod(&v, &g, &x, &n, NULL);
    out->verifier_len = rc ? 0 : mbedtls_mpi_size(&v);
    if (!rc) rc = mbedtls_mpi_write_binary(&v, out->verifier, out->verifier_len);
    mbedtls_mpi_free(&n); mbedtls_mpi_free(&g); mbedtls_mpi_free(&x); mbedtls_mpi_free(&v);
    memset(text, 0, sizeof text); memset(digest, 0, sizeof digest); memset(hash, 0, sizeof hash);
    return rc ? ESP_FAIL : ESP_OK;
}
