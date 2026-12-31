// network_box.h - a new Wi-Fi network from the app, sealed so that nobody else on the network can read the password.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// The frame makes a key pair (X25519) when the app says it has a network, and tells the public half. The app seals
// the name and the password with a pair it uses once. docs/New address or Wi-Fi.md describes it.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BOX_KEY 32
#define BOX_MAX 240   // the text in it: {"ssid":"…","password":"…"}

typedef struct { uint8_t secret[BOX_KEY], open[BOX_KEY]; } box_keys_t;

bool box_make_keys(box_keys_t *keys);   // the radio has to be on, for good random numbers
// `box`: the public key of the app, then the sealed text. `token`: the key this frame has with the app. The text gets
// a zero behind it.
bool box_open(const box_keys_t *keys, const char *token, const uint8_t *box, size_t len, char text[BOX_MAX + 1]);
