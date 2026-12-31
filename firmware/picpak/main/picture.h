// picture.h - the image from the app that the frame works with: four inks, or a photo in 16 shades.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Four inks go in framebuf(). A photo is twice as large, so it gets memory only while there is one.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

bool picture_photos(void);             // the panel, the battery and the memory are good for a photo right now
uint8_t *picture_room(size_t size);    // where an image of `size` bytes goes; NULL: no such image, or no memory
bool picture_arrived(size_t size);     // it is in its room: use it, unless it is damaged
void picture_no_photo(void);           // the room for a photo is not needed after all
bool picture_is_photo(void);

esp_err_t picture_show(void);
bool picture_save(const char *etag);   // keep it on the frame, see own_image.h
bool picture_load(const char *etag);   // false: not there, damaged, or a photo that cannot be drawn now
