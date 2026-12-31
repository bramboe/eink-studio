// own_image.c - see own_image.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "own_image.h"
#include "image_store.h"
#include "origin.h"

#include <stdlib.h>
#include "esp_log.h"
#include "esp_partition.h"

#define SHELF_PLACES 100u   // of the 125 there are; a frame with the original program has fewer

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
// The shelf is next to it. `places`: how many the shelf has.
static bool find_both(vault_flash_t *flash, place_t *place, place_t *shelf, uint32_t *places) {
    const esp_partition_t *own =
        esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "framestore");
    uint32_t room;
    if (own && own->size >= IMAGE_STORE_SIZE) {
        *place = (place_t){own, 0};
        room = (own->size - IMAGE_STORE_SIZE) / IMAGE_PLACE;
        *places = room < SHELF_PLACES ? room : SHELF_PLACES;
        *shelf = (place_t){own, IMAGE_STORE_SIZE};
    } else {
        uint32_t end;
        const esp_partition_t *photos = origin_photos(&end);
        if (!photos || end < IMAGE_STORE_SIZE) return false;
        *place = (place_t){photos, end - IMAGE_STORE_SIZE};
        room = place->start / IMAGE_PLACE;
        *places = room < SHELF_PLACES ? room : SHELF_PLACES;
        *shelf = (place_t){photos, place->start - *places * IMAGE_PLACE};
    }
    *flash = (vault_flash_t){flash_read, flash_write, flash_erase, place};
    return true;
}

static bool find(vault_flash_t *flash, place_t *place) {
    place_t shelf;
    uint32_t places;
    return find_both(flash, place, &shelf, &places);
}

struct own_shelf { shelf_t shelf; place_t place; shelf_row_t rows[]; };

own_shelf_t *own_shelf_open(void) {
    vault_flash_t flash;
    place_t own, place;
    uint32_t places;
    if (!find_both(&flash, &own, &place, &places) || !places) return NULL;
    own_shelf_t *s = calloc(1, sizeof *s + places * sizeof(shelf_row_t));
    if (!s) return NULL;
    s->place = place;
    s->shelf = (shelf_t){.flash = {flash_read, flash_write, flash_erase, &s->place}, .places = places, .rows = s->rows};
    shelf_look(&s->shelf);
    return s;
}

void own_shelf_close(own_shelf_t *s) {
    if (s) shelf_stop(&s->shelf);
    free(s);
}
bool own_shelf_has(own_shelf_t *s, const char *etag) { return s && shelf_find(&s->shelf, etag) >= 0; }
bool own_shelf_room(own_shelf_t *s, size_t size, bool (*needed)(const char *)) { return s && shelf_room(&s->shelf, size, needed); }
bool own_shelf_add(void *s, const uint8_t *data, size_t len) { return s && shelf_add(&((own_shelf_t *)s)->shelf, data, len); }
bool own_shelf_keep(own_shelf_t *s, const char *etag) { return s && shelf_keep(&s->shelf, etag); }

// The size of an image on the shelf, and with `image` also its content. 0: not there, or damaged.
static size_t from_shelf(const char *etag, uint8_t *image, size_t size) {
    own_shelf_t *s = own_shelf_open();
    int at = s ? shelf_find(&s->shelf, etag) : -1;
    size_t found = at < 0 ? 0 : s->shelf.rows[at].size;
    if (found && image && (found != size || !shelf_load(&s->shelf, at, image))) {
        if (found == size) shelf_drop(&s->shelf, at);
        found = 0;
    }
    own_shelf_close(s);
    return found;
}

bool own_image_save(const char *etag, const uint8_t *image, size_t size) {
    vault_flash_t flash;
    place_t place;
    if (from_shelf(etag, NULL, 0) == size) return true;
    bool ok = find(&flash, &place) && image_store_save(&flash, etag, image, size);
    if (!ok) ESP_LOGW("image", "not kept on the frame");
    return ok;
}

size_t own_image_size(const char *etag) {
    vault_flash_t flash;
    place_t place;
    size_t size = find(&flash, &place) ? image_store_size(&flash, etag) : 0;
    return size ? size : from_shelf(etag, NULL, 0);
}

bool own_image_load(const char *etag, uint8_t *image, size_t size) {
    vault_flash_t flash;
    place_t place;
    if (find(&flash, &place) && image_store_load(&flash, etag, image, size)) return true;
    return from_shelf(etag, image, size) == size;
}

void own_image_forget(void) {
    vault_flash_t flash;
    place_t place, shelf;
    uint32_t places;
    if (!find_both(&flash, &place, &shelf, &places)) return;
    image_store_clear(&flash);
    flash.at = &shelf;
    shelf_clear(&flash, places);
}
