// ble_seal.c - see ble_seal.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "ble_seal.h"

#include <string.h>
#include "mbedtls/gcm.h"
#include "mbedtls/md.h"
#include "mbedtls/platform_util.h"

static const uint8_t ONCE[12];   // every key seals one message, so this may always be the same
static const char INFO[] = "eink-studio bluetooth 1";

// HKDF (RFC 5869) with SHA-256, for the two blocks needed here.
bool seal_derive(const char *token, const uint8_t mac[6], const uint8_t frame_nonce[SEAL_NONCE],
                 const uint8_t app_nonce[SEAL_NONCE], seal_keys_t *keys) {
    const mbedtls_md_info_t *sha = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    uint8_t secret[32], salt[2 * SEAL_NONCE], root[32], text[32 + sizeof INFO - 1 + 6 + 1];
    const size_t info = sizeof INFO - 1 + 6;
    memcpy(salt, frame_nonce, SEAL_NONCE);
    memcpy(salt + SEAL_NONCE, app_nonce, SEAL_NONCE);
    bool ok = sha && token[0] && !mbedtls_md(sha, (const uint8_t *)token, strlen(token), secret) &&
              !mbedtls_md_hmac(sha, salt, sizeof salt, secret, sizeof secret, root);
    memcpy(text + 32, INFO, sizeof INFO - 1);
    memcpy(text + 32 + sizeof INFO - 1, mac, 6);
    text[32 + info] = 1;
    ok = ok && !mbedtls_md_hmac(sha, root, sizeof root, text + 32, info + 1, keys->ours);
    memcpy(text, keys->ours, 32);
    text[32 + info] = 2;
    ok = ok && !mbedtls_md_hmac(sha, root, sizeof root, text, 32 + info + 1, keys->theirs);
    mbedtls_platform_zeroize(secret, sizeof secret);
    mbedtls_platform_zeroize(root, sizeof root);
    mbedtls_platform_zeroize(text, sizeof text);
    if (!ok) mbedtls_platform_zeroize(keys, sizeof *keys);
    return ok;
}

bool seal_close(const uint8_t key[SEAL_KEY], const uint8_t *in, size_t len, uint8_t *out) {
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    bool ok = !mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, key, 8 * SEAL_KEY) &&
              !mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, len, ONCE, sizeof ONCE, NULL, 0, in, out, SEAL_TAG,
                                         out + len);
    mbedtls_gcm_free(&gcm);
    return ok;
}

bool seal_open(const uint8_t key[SEAL_KEY], uint8_t *data, size_t *len) {
    if (*len < SEAL_TAG) return false;
    size_t plain = *len - SEAL_TAG;
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    bool ok = !mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, key, 8 * SEAL_KEY) &&
              !mbedtls_gcm_auth_decrypt(&gcm, plain, ONCE, sizeof ONCE, NULL, 0, data + plain, SEAL_TAG, data, data);
    mbedtls_gcm_free(&gcm);
    if (ok) *len = plain;
    return ok;
}

bool seal_split(const uint8_t *data, size_t len, size_t image_size, const char **text, size_t *text_len,
                const uint8_t **image) {
    if (len < 2) return false;
    size_t size = (size_t)data[0] << 8 | data[1], rest = len - 2;
    if (size > rest || (rest - size != 0 && rest - size != image_size)) return false;
    *text = (const char *)data + 2;
    *text_len = size;
    *image = rest - size ? data + 2 + size : NULL;
    return true;
}
