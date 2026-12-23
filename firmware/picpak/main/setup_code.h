// setup_code.h - what the frame keeps instead of the code itself (SRP6a salt and verifier, 3072 bits, SHA-512).
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include "esp_err.h"
#include <stddef.h>
#include <stdint.h>

#define SETUP_USERNAME "eink-studio"

typedef struct {
    uint8_t salt[16];
    uint8_t verifier[384];
    size_t verifier_len;
} setup_secret_t;

esp_err_t setup_code_secret(const char *code, setup_secret_t *out);
