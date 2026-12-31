// network_box.c - see network_box.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "network_box.h"
#include "ble_seal.h"

#include <string.h>
#include "esp_random.h"
#include "mbedtls/ecdh.h"
#include "mbedtls/ecp.h"
#include "mbedtls/md.h"
#include "mbedtls/platform_util.h"

static const char INFO[] = "eink-studio network 1";

static int chance(void *with, unsigned char *out, size_t len) {
    (void)with;
    esp_fill_random(out, len);
    return 0;
}

bool box_make_keys(box_keys_t *keys) {
    mbedtls_ecp_group curve;
    mbedtls_ecp_point open;
    mbedtls_mpi secret;
    size_t len = 0;
    mbedtls_ecp_group_init(&curve);
    mbedtls_ecp_point_init(&open);
    mbedtls_mpi_init(&secret);
    bool ok = !mbedtls_ecp_group_load(&curve, MBEDTLS_ECP_DP_CURVE25519) &&
              !mbedtls_ecdh_gen_public(&curve, &secret, &open, chance, NULL) &&
              !mbedtls_mpi_write_binary_le(&secret, keys->secret, BOX_KEY) &&
              !mbedtls_ecp_point_write_binary(&curve, &open, MBEDTLS_ECP_PF_UNCOMPRESSED, &len, keys->open, BOX_KEY) &&
              len == BOX_KEY;
    mbedtls_mpi_free(&secret);
    mbedtls_ecp_point_free(&open);
    mbedtls_ecp_group_free(&curve);
    if (!ok) mbedtls_platform_zeroize(keys, sizeof *keys);
    return ok;
}

static bool agree(const box_keys_t *keys, const uint8_t theirs[BOX_KEY], uint8_t shared[BOX_KEY]) {
    mbedtls_ecp_group curve;
    mbedtls_ecp_point point;
    mbedtls_mpi secret, both;
    mbedtls_ecp_group_init(&curve);
    mbedtls_ecp_point_init(&point);
    mbedtls_mpi_init(&secret);
    mbedtls_mpi_init(&both);
    bool ok = !mbedtls_ecp_group_load(&curve, MBEDTLS_ECP_DP_CURVE25519) &&
              !mbedtls_ecp_point_read_binary(&curve, &point, theirs, BOX_KEY) &&
              !mbedtls_ecp_check_pubkey(&curve, &point) &&   // refuses the few that make the outcome known
              !mbedtls_mpi_read_binary_le(&secret, keys->secret, BOX_KEY) &&
              !mbedtls_ecdh_compute_shared(&curve, &both, &point, &secret, chance, NULL) &&
              !mbedtls_mpi_write_binary_le(&both, shared, BOX_KEY);
    mbedtls_mpi_free(&both);
    mbedtls_mpi_free(&secret);
    mbedtls_ecp_point_free(&point);
    mbedtls_ecp_group_free(&curve);
    return ok;
}

bool box_open(const box_keys_t *keys, const char *token, const uint8_t *box, size_t len, char text[BOX_MAX + 1]) {
    const mbedtls_md_info_t *sha = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    uint8_t both[BOX_KEY + 32], salt[2 * BOX_KEY], root[32], key[SEAL_KEY], info[sizeof INFO], sealed[BOX_MAX + SEAL_TAG];
    text[0] = '\0';
    if (!token[0] || len < BOX_KEY + SEAL_TAG || len - BOX_KEY > sizeof sealed) return false;
    size_t size = len - BOX_KEY;
    memcpy(sealed, box + BOX_KEY, size);
    memcpy(salt, box, BOX_KEY);
    memcpy(salt + BOX_KEY, keys->open, BOX_KEY);
    memcpy(info, INFO, sizeof INFO - 1);
    info[sizeof INFO - 1] = 1;
    // HKDF (RFC 5869) with SHA-256, one block.
    bool ok = sha && agree(keys, box, both) && !mbedtls_md(sha, (const uint8_t *)token, strlen(token), both + BOX_KEY) &&
              !mbedtls_md_hmac(sha, salt, sizeof salt, both, sizeof both, root) &&
              !mbedtls_md_hmac(sha, root, sizeof root, info, sizeof info, key) && seal_open(key, sealed, &size);
    if (ok) {
        memcpy(text, sealed, size);
        text[size] = '\0';
    }
    mbedtls_platform_zeroize(both, sizeof both);
    mbedtls_platform_zeroize(root, sizeof root);
    mbedtls_platform_zeroize(key, sizeof key);
    mbedtls_platform_zeroize(sealed, sizeof sealed);
    return ok;
}
