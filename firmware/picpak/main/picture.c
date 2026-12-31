// picture.c - see picture.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "picture.h"
#include "board.h"
#include "crash.h"
#include "defaults.h"
#include "epd_driver.h"
#include "epd_photo.h"
#include "framebuf.h"
#include "own_image.h"
#include "photo16.h"
#include "power.h"

#include <stdlib.h>
#include "esp_log.h"
#include "esp_system.h"

#define KEEP_FREE 40000u   // bytes, for the visit itself

static uint8_t *s_photo;
static bool s_is_photo;

bool picture_photos(void) {
    int mv = power_battery_mv();
    return mv > 0 && power_battery_pct(mv) >= PHOTO16_MIN_BATTERY && epd_photo_ready() && picture_room(PHOTO16_BYTES);
}

uint8_t *picture_room(size_t size) {
    if (size == EPD_FB_BYTES) return framebuf();
    if (size != PHOTO16_BYTES) return NULL;
    if (!s_photo) s_photo = malloc(PHOTO16_BYTES);
    if (s_photo && esp_get_free_heap_size() < KEEP_FREE) picture_no_photo();   // a visit without photos goes first
    if (!s_photo) ESP_LOGW("picture", "no memory for a photo");
    return s_photo;
}

bool picture_arrived(size_t size) {
    if (size != EPD_FB_BYTES && !photo16_good(s_photo, size)) return false;
    s_is_photo = size == PHOTO16_BYTES;
    if (!s_is_photo) picture_no_photo();
    return true;
}

void picture_no_photo(void) {
    free(s_photo);
    s_photo = NULL;
    s_is_photo = false;
}

bool picture_is_photo(void) { return s_is_photo; }

esp_err_t picture_show(void) {
    crash_doing(DOING_DRAW);
    return s_is_photo ? epd_photo_present(s_photo) : epd_present(framebuf());
}

bool picture_save(const char *etag) {
    crash_doing(DOING_STORE);
    return s_is_photo ? own_image_save(etag, s_photo, PHOTO16_BYTES) : own_image_save(etag, framebuf(), EPD_FB_BYTES);
}

bool picture_load(const char *etag) {
    size_t size = own_image_size(etag);
    if (!size || (size == PHOTO16_BYTES && !picture_photos())) return false;
    uint8_t *room = picture_room(size);
    return room && own_image_load(etag, room, size) && picture_arrived(size);
}
