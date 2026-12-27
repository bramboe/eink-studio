// The power fails at every step of keeping an image. Answers 0 when an image never comes back damaged, the memory
// stays usable and photos of the owner stay; otherwise the number of the check that failed.
#include <stdio.h>
#include <string.h>
#include "board.h"
#include "image_store.h"

static uint8_t s_area[IMAGE_STORE_SIZE], s_before[IMAGE_STORE_SIZE], s_image[EPD_FB_BYTES], s_back[EPD_FB_BYTES];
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
static bool saved(int number) { const char *tag = make(number); return image_store_save(&FLASH, tag, s_image); }
static bool there(int number) {
    const char *tag = make(number);
    return image_store_load(&FLASH, tag, s_back) && !memcmp(s_back, s_image, sizeof s_image);
}

int try_images(void) {
    memset(s_area, 0xFF, sizeof s_area);
    s_steps = -1;
    if (there(1)) return 1;
    for (int n = 1; n < 20; n++)
        if (!saved(n) || !there(n) || there(n - 1)) return 2;
    memcpy(s_before, s_area, sizeof s_area);
    if (!saved(19) || memcmp(s_before, s_area, sizeof s_area)) return 3;   // nothing is written twice
    if (image_store_load(&FLASH, "", s_back)) return 4;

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
