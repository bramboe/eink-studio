// own_image.c - see own_image.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "own_image.h"
#include "image_store.h"
#include "origin.h"

#include "esp_log.h"
#include "esp_partition.h"

typedef struct { const esp_partition_t *in; uint32_t start; } place_t;

static int flash_read(void *at, uint32_t from, void *data, size_t size) {
    const place_t *p = at;
    return esp_partition_read(p->in, p->start + from, data, size);
}
static int flash_write(void *at, uint32_t to, const void *data, size_t size) {
    const place_t *p = at;
    return esp_partition_write(p->in, p->start + to, data, size);
}
static int flash_erase(void *at, uint32_t from, size_t size) {
    const place_t *p = at;
    return esp_partition_erase_range(p->in, p->start + from, size);
}

// Our own memory layout has a part for it. Next to the original program it goes right before the place of its copy.
static bool find(vault_flash_t *flash, place_t *place) {
    const esp_partition_t *own =
        esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "framestore");
    if (own && own->size >= IMAGE_STORE_SIZE) *place = (place_t){own, 0};
    else {
        uint32_t end;
        const esp_partition_t *photos = origin_photos(&end);
        if (!photos || end < IMAGE_STORE_SIZE) return false;
        *place = (place_t){photos, end - IMAGE_STORE_SIZE};
    }
    *flash = (vault_flash_t){flash_read, flash_write, flash_erase, place};
    return true;
}

bool own_image_save(const char *etag, const uint8_t *image, size_t size) {
    vault_flash_t flash;
    place_t place;
    bool ok = find(&flash, &place) && image_store_save(&flash, etag, image, size);
    if (!ok) ESP_LOGW("image", "not kept on the frame");
    return ok;
}

size_t own_image_size(const char *etag) {
    vault_flash_t flash;
    place_t place;
    return find(&flash, &place) ? image_store_size(&flash, etag) : 0;
}

bool own_image_load(const char *etag, uint8_t *image, size_t size) {
    vault_flash_t flash;
    place_t place;
    return find(&flash, &place) && image_store_load(&flash, etag, image, size);
}

void own_image_forget(void) {
    vault_flash_t flash;
    place_t place;
    if (find(&flash, &place)) image_store_clear(&flash);
}
