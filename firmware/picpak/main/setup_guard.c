// setup_guard.c - see setup_guard.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "setup_guard.h"
#include <string.h>
#include "mbedtls/dhm.h"
#include "protocomm_security2.h"

static const uint8_t PRIME[] = MBEDTLS_DHM_RFC3526_MODP_3072_P_BIN;
static volatile unsigned *s_wrong;
static unsigned s_limit;

// SRP requires refusing a public key that is 0 modulo the prime: the outcome is then known without the code.
// ESP-IDF 5.5.2 does not check that. For a key of 384 bytes only 0 and the prime itself qualify, and the key is one
// stretch of the message, so looking for either in the raw bytes is enough.
static bool rigged(const uint8_t *in, size_t len) {
    size_t zeros = 0;
    for (size_t i = 0; i < len; i++) {
        zeros = in[i] ? 0 : zeros + 1;
        if (zeros >= sizeof PRIME) return true;
        if (len - i >= sizeof PRIME && !memcmp(in + i, PRIME, sizeof PRIME)) return true;
    }
    return false;
}

static esp_err_t session(protocomm_security_handle_t handle, const void *params, uint32_t session_id,
                         const uint8_t *in, ssize_t in_len, uint8_t **out, ssize_t *out_len, void *priv) {
    if (*s_wrong >= s_limit || !in || in_len <= 0) return ESP_ERR_INVALID_STATE;
    // Counted here and not from an event, so the next try cannot overtake the count.
    esp_err_t err = rigged(in, (size_t)in_len) ? ESP_FAIL
        : protocomm_security2.security_req_handler(handle, params, session_id, in, in_len, out, out_len, priv);
    if (err != ESP_OK) (*s_wrong)++;
    return err;
}

void setup_guard(protocomm_security_t *security, volatile unsigned *wrong, unsigned limit) {
    *security = protocomm_security2;
    security->security_req_handler = session;
    s_wrong = wrong;
    s_limit = limit;
}
