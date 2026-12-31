// The power fails at every step of keeping an image. Answers 0 when an image never comes back damaged, the memory
// stays usable and photos of the owner stay; otherwise the number of the check that failed.
#include <stdio.h>
#include <string.h>
#include "board.h"
#include "image_store.h"
#include "photo16.h"
#include "mbedtls/sha256.h"

static uint8_t s_area[IMAGE_STORE_SIZE], s_before[IMAGE_STORE_SIZE], s_image[PHOTO16_BYTES], s_back[PHOTO16_BYTES];
static int s_mix;   // 0: four inks, 1: photos in 16 shades, 2 and more: in turn
static int s_steps, s_from_the_end;   // left until the power fails; below 0: never

static int step(size_t *size) {
    if (s_steps < 0 || s_steps-- > 0) return 0;
    s_steps = 0;
    *size /= 2;
    return -1;
}
static int area_read(void *at, uint32_t from, void *data, size_t size) {
    memcpy(data, (uint8_t *)at + from, size);
    return 0;
}
static int area_write(void *at, uint32_t to, const void *data, size_t size) {
    int cut = step(&size);
    for (size_t i = 0; i < size; i++) ((uint8_t *)at)[to + i] &= ((const uint8_t *)data)[i];   // flash only clears bits
    return cut;
}
static int area_erase(void *at, uint32_t from, size_t size) {
    size_t whole = size;
    int cut = step(&size);
    memset((uint8_t *)at + from + (cut && s_from_the_end ? whole - size : 0), 0xFF, size);
    return cut;
}
static const vault_flash_t FLASH = {area_read, area_write, area_erase, s_area};

static const char *make(int number) {
    static char tag[20];
    for (size_t i = 0; i < sizeof s_image; i++) s_image[i] = (uint8_t)(i * 7 + i / 251 + (size_t)number * 31);
    snprintf(tag, sizeof tag, "\"image %d\"", number);
    return tag;
}
static size_t size_of(int number) {
    return s_mix == 1 || (s_mix > 1 && number / (s_mix - 1) % 2) ? PHOTO16_BYTES : EPD_FB_BYTES;
}
static bool saved(int number) {
    const char *tag = make(number);
    return image_store_save(&FLASH, tag, s_image, size_of(number));
}
static bool there(int number) {
    const char *tag = make(number);
    size_t size = size_of(number), other = size == PHOTO16_BYTES ? EPD_FB_BYTES : PHOTO16_BYTES;
    if (image_store_load(&FLASH, tag, s_back, other)) return false;   // never half of it
    return image_store_size(&FLASH, tag) == size && image_store_load(&FLASH, tag, s_back, size) &&
           !memcmp(s_back, s_image, size);
}
static bool all(size_t from, size_t to, uint8_t value) {
    for (size_t i = from; i < to; i++) if (s_area[i] != value) return false;
    return true;
}

static int try_mix(void) {
    memset(s_area, 0xFF, sizeof s_area);
    s_steps = -1;
    if (there(1)) return 1;
    for (int n = 1; n < 20; n++)
        if (!saved(n) || !there(n) || there(n - 1)) return 2;
    memcpy(s_before, s_area, sizeof s_area);
    if (!saved(19) || memcmp(s_before, s_area, sizeof s_area)) return 3;   // nothing is written twice
    if (image_store_load(&FLASH, "", s_back, EPD_FB_BYTES)) return 4;

    for (s_from_the_end = 0; s_from_the_end < 2; s_from_the_end++)
        for (int cut = 0; cut < 6; cut++) {
            memset(s_area, 0xFF, sizeof s_area);
            for (int n = 1; n < 40; n++) {   // more often than there are places, so none may get lost
                s_steps = cut;
                bool ok = saved(n);
                s_steps = -1;
                if (ok != there(n)) return 5;
            }
            if (!saved(50) || !there(50)) return 6;
            image_store_clear(&FLASH);
            for (size_t i = 0; i < sizeof s_area; i++) if (s_area[i] != 0xFF) return 7;
        }

    // A photo of the owner stays, wherever it is, and a store full of photos is left alone.
    for (uint32_t at = 0; at + EPD_FB_BYTES <= IMAGE_STORE_SIZE; at += 0x8000) {
        memset(s_area, 0xFF, sizeof s_area);
        memset(s_area + at, 0x1B, EPD_FB_BYTES);
        for (int n = 1; n < 15; n++) if (!saved(n) || !there(n)) return 8;
        image_store_clear(&FLASH);
        for (size_t i = 0; i < sizeof s_area; i++)
            if (s_area[i] != (i >= at && i < at + EPD_FB_BYTES ? 0x1B : 0xFF)) return 9;
    }
    memset(s_area, 0x1B, sizeof s_area);
    if (saved(1) || there(1)) return 10;
    image_store_clear(&FLASH);
    for (size_t i = 0; i < sizeof s_area; i++) if (s_area[i] != 0x1B) return 11;

    memset(s_area, 0xFF, sizeof s_area);
    saved(1);
    s_area[0x1000 + 9000] ^= 1;
    return there(1) ? 12 : 0;
}

#define SHELF 5u   // fits in the area; a frame has a hundred
static shelf_row_t s_rows[SHELF];
static int s_keep_from, s_keep_to;   // these numbers are still needed

static size_t shelf_size(int number) { return number % 3 ? EPD_FB_BYTES : PHOTO16_BYTES; }
static const char *etag(int number) {   // makes the image too, and names it as the app does
    static char tag[SHELF_TAG_MAX];
    uint8_t sum[32];
    make(number);
    mbedtls_sha256(s_image, shelf_size(number), sum, 0);
    tag[0] = '"';
    for (int i = 0; i < 16; i++) snprintf(tag + 1 + 2 * i, 3, "%02x", sum[i]);
    strcat(tag, "\"");
    return tag;
}
static bool still_needed(const char *tag) {
    char wanted[SHELF_TAG_MAX];
    strcpy(wanted, tag);
    for (int n = s_keep_from; n <= s_keep_to; n++) if (!strcmp(etag(n), wanted)) return true;
    return false;
}
static shelf_t look(void) {
    shelf_t shelf = {.flash = FLASH, .places = SHELF, .rows = s_rows};
    shelf_look(&shelf);
    return shelf;
}
static bool put(int number, size_t less) {
    shelf_t shelf = look();
    size_t size = shelf_size(number);
    bool ok = shelf_room(&shelf, size, still_needed);
    const char *tag = etag(number);
    for (size_t at = 0; ok && at < size - less; at += 1436) {   // as the network brings it
        size_t part = size - less - at < 1436 ? size - less - at : 1436;
        ok = shelf_add(&shelf, s_image + at, part);
    }
    ok = ok && shelf_keep(&shelf, tag);
    shelf_stop(&shelf);
    return ok;
}
static bool on_shelf(int number) {
    shelf_t shelf = look();
    int at = shelf_find(&shelf, etag(number));
    return at >= 0 && shelf_load(&shelf, at, s_back) && !memcmp(s_back, s_image, shelf_size(number));
}

static int try_shelf(void) {
    memset(s_area, 0xFF, sizeof s_area);
    s_steps = -1;
    s_keep_from = 1; s_keep_to = 0;
    for (int n = 1; n < 30; n++) {
        if (!put(n, 0)) return 601;
        for (int back = 0; back < (int)SHELF && back < n; back++) if (!on_shelf(n - back)) return 602;   // the oldest goes
    }
    s_keep_from = 25; s_keep_to = 29;
    if (put(30, 0) || !on_shelf(25) || !on_shelf(29)) return 603;   // no room for more than what is needed
    s_keep_from = 28; s_keep_to = 30;
    if (put(30, 1) || on_shelf(30)) return 604;                       // not complete
    if (!put(30, 0) || !on_shelf(28) || !on_shelf(29) || !on_shelf(30)) return 605;
    shelf_t shelf = look();
    int at = shelf_find(&shelf, etag(30));
    s_area[(uint32_t)at * IMAGE_PLACE + 0x1000 + 77] ^= 4;
    if (on_shelf(30)) return 606;                                     // damaged
    shelf_drop(&shelf, at);
    if (on_shelf(30) || !put(30, 0) || !on_shelf(30)) return 607;

    // The power fails at every step: what was there stays, and nothing half-finished ever counts.
    for (s_from_the_end = 0; s_from_the_end < 2; s_from_the_end++)
        for (int cut = 0; cut < 50; cut++) {
            memset(s_area, 0xFF, sizeof s_area);
            for (int n = 1; n < 12; n++) {
                s_keep_from = n - 2; s_keep_to = n - 1;
                s_steps = cut;
                bool ok = put(n, 0);
                s_steps = -1;
                if (ok != on_shelf(n)) return 608;
                if (!ok && !put(n, 0)) return 609;
                if (n > 2 && (!on_shelf(n - 1) || !on_shelf(n - 2))) return 610;
            }
            shelf_clear(&FLASH, SHELF);
            if (!all(0, sizeof s_area, 0xFF)) return 611;
        }

    // Photos of the owner stay, and the places without one are still used.
    memset(s_area + 0x8000, 0x1B, EPD_FB_BYTES);
    memset(s_area + 3 * IMAGE_PLACE, 0x1B, IMAGE_PLACE);
    memcpy(s_before, s_area, sizeof s_area);
    s_keep_from = 1; s_keep_to = 0;
    for (int n = 1; n < 20; n++) if (!put(n, 0) || !on_shelf(n)) return 612;
    shelf_clear(&FLASH, SHELF);
    if (memcmp(s_area, s_before, sizeof s_area)) return 613;
    memset(s_area, 0x1B, sizeof s_area);
    if (put(1, 0) || !all(0, sizeof s_area, 0x1B)) return 614;
    return 0;
}

int try_images(void) {
    for (s_mix = 0; s_mix < 5; s_mix++) {
        int bad = try_mix();
        if (bad) return 100 * s_mix + bad;
    }

    // Behind a place that a version without photos used, there can be something of the owner.
    const size_t behind = 0x9000;
    memset(s_area, 0xFF, sizeof s_area);
    s_mix = 0;
    for (int n = 1; n <= (int)IMAGE_PLACES; n++) if (!saved(n)) return 501;
    for (size_t at = behind; at < sizeof s_area; at += 2 * IMAGE_PLACE) memset(s_area + at, 0x1B, IMAGE_PLACE - behind);
    s_mix = 1;
    for (int n = 10; n < 30; n++) if (!saved(n) || !there(n)) return 502;
    s_mix = 0;
    for (int n = 30; n < 50; n++) if (!saved(n) || !there(n)) return 503;
    image_store_clear(&FLASH);
    for (size_t at = 0; at < sizeof s_area; at += IMAGE_PLACE) {
        bool owned = at / IMAGE_PLACE % 2 == 0;
        if (!all(at, at + behind, 0xFF) || !all(at + behind, at + IMAGE_PLACE, owned ? 0x1B : 0xFF)) return 504;
    }
    return try_shelf();
}
