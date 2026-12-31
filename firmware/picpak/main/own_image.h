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

// Images for later, for ahead.h. An image from here can be loaded like the last one.
typedef struct own_shelf own_shelf_t;
own_shelf_t *own_shelf_open(void);   // NULL: there is no place for it; the others then do nothing
void own_shelf_close(own_shelf_t *shelf);
bool own_shelf_has(own_shelf_t *shelf, const char *etag);
bool own_shelf_room(own_shelf_t *shelf, size_t size, bool (*needed)(const char *etag));
bool own_shelf_add(void *shelf, const uint8_t *data, size_t len);
bool own_shelf_keep(own_shelf_t *shelf, const char *etag);
