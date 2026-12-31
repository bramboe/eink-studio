// own_image.h - the last image from the app, kept on the frame (see image_store.h for how).
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

bool own_image_save(const char *etag, const uint8_t *image, size_t size);
size_t own_image_size(const char *etag);   // 0: not kept
bool own_image_load(const char *etag, uint8_t *image, size_t size);
void own_image_forget(void);   // before the original program returns
