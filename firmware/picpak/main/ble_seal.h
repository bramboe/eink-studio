// ble_seal.h - sealed messages for a visit over Bluetooth. docs/Bluetooth check-in.md describes them.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SEAL_NONCE 16
#define SEAL_TAG   16
#define SEAL_KEY   32

typedef struct { uint8_t ours[SEAL_KEY], theirs[SEAL_KEY]; } seal_keys_t;   // each for one message, never more

bool seal_derive(const char *token, const uint8_t mac[6], const uint8_t frame_nonce[SEAL_NONCE],
                 const uint8_t app_nonce[SEAL_NONCE], seal_keys_t *keys);
// out gets len + SEAL_TAG bytes.
bool seal_close(const uint8_t key[SEAL_KEY], const uint8_t *in, size_t len, uint8_t *out);
// In place. *len becomes the length without the tag. On false the contents are worthless.
bool seal_open(const uint8_t key[SEAL_KEY], uint8_t *data, size_t *len);
// An opened answer: two bytes with the length of the text, the text, and an image or nothing.
bool seal_split(const uint8_t *data, size_t len, size_t image_size, const char **text, size_t *text_len,
                const uint8_t **image);
