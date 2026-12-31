// epd_photo.c - see epd_photo.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// The way of drawing is that of PAPERBOI by tjp (MIT, Copyright (c) 2026 Janos P Toth, https://github.com/tjp/paperboi),
// firmware/main/oneshot.c: a table of our own in the panel's working memory, one set of pulses each time. Nothing in
// the panel is changed for good: every pass starts with a reset, and so does the next normal refresh.
#include "epd_photo.h"
#include "board.h"
#include "config_store.h"
#include "epd_driver.h"
#include "photo16.h"
#include "photo16_tables.h"

#include <string.h>
#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_rom_sys.h"

static const char *TAG = "photo";
static const uint8_t KNOWN[3] = {0x06, 0x01, 0x01};
typedef enum { PANEL_UNKNOWN = 0, PANEL_KNOWN, PANEL_OTHER } panel_t;
RTC_DATA_ATTR static uint8_t s_panel;   // kept while the frame sleeps

#define TRY(call) do { esp_err_t err_ = (call); if (err_ != ESP_OK) return err_; } while (0)

static void send_by_hand(uint8_t value, int is_data) {
    gpio_set_level(PIN_EPD_DC, is_data);
    gpio_set_level(PIN_EPD_CS, 0);
    for (int bit = 7; bit >= 0; bit--) {
        gpio_set_level(PIN_EPD_MOSI, value >> bit & 1);
        esp_rom_delay_us(1);
        gpio_set_level(PIN_EPD_SCLK, 1);
        esp_rom_delay_us(1);
        gpio_set_level(PIN_EPD_SCLK, 0);
    }
    gpio_set_level(PIN_EPD_CS, 1);
}

static void read_by_hand(uint8_t *out, int n) {
    gpio_set_direction(PIN_EPD_MOSI, GPIO_MODE_INPUT);   // the panel answers on the line it listens to
    gpio_set_level(PIN_EPD_DC, 1);
    gpio_set_level(PIN_EPD_CS, 0);
    esp_rom_delay_us(2);
    for (int i = 0; i < n; i++) {
        out[i] = 0;
        for (int bit = 0; bit < 8; bit++) {
            gpio_set_level(PIN_EPD_SCLK, 1);
            esp_rom_delay_us(2);
            out[i] = (uint8_t)(out[i] << 1 | gpio_get_level(PIN_EPD_MOSI));
            gpio_set_level(PIN_EPD_SCLK, 0);
            esp_rom_delay_us(2);
        }
    }
    gpio_set_level(PIN_EPD_CS, 1);
    gpio_set_direction(PIN_EPD_MOSI, GPIO_MODE_OUTPUT);
}

// Only before the panel's driver has the lines: that cannot read.
static panel_t ask_panel(void) {
    if (epd_awake() || epd_wake_by_hand() != ESP_OK) return PANEL_UNKNOWN;
    uint8_t id[2][3];
    for (int i = 0; i < 2; i++) {
        send_by_hand(0x70, 0);
        read_by_hand(id[i], sizeof id[i]);
    }
    send_by_hand(0x07, 0);   // back to sleep
    send_by_hand(0xA5, 1);
    ESP_LOGI(TAG, "panel %02x %02x %02x", id[0][0], id[0][1], id[0][2]);
    if (memcmp(id[0], id[1], sizeof id[0])) return PANEL_UNKNOWN;   // noise: ask again at the next wake
    return memcmp(id[0], KNOWN, sizeof KNOWN) ? PANEL_OTHER : PANEL_KNOWN;
}

bool epd_photo_known(void) {
    if (s_panel == PANEL_UNKNOWN) s_panel = (uint8_t)ask_panel();
    return s_panel == PANEL_KNOWN;
}

bool epd_photo_ready(void) { return photo16_may(config_get_photo16()) && epd_photo_known(); }
bool epd_photo_stopped(void) { return photo16_stopped(config_get_photo16()); }
void epd_photo_forgive(void) { config_set_photo16(photo16_forgiven(config_get_photo16())); }
void epd_photo_refreshed(void) { config_set_photo16(photo16_refreshed(config_get_photo16())); }

// `pass` below 0: the ink every dot starts from. Otherwise the pulse it gets.
static esp_err_t send_dots(const uint8_t *photo, int pass) {
    uint8_t part[500];
    TRY(epd_send(0x10, NULL, 0));
    for (size_t from = 0; from < EPD_FB_BYTES; from += sizeof part) {
        if (pass < 0) photo16_inks(photo, from, part, sizeof part);
        else photo16_pulses(photo, pass, from, part, sizeof part);
        TRY(epd_send_more(part, sizeof part));
    }
    return ESP_OK;
}

static esp_err_t run_pass(const uint8_t *photo, int pass) {
    TRY(epd_start_native());
    TRY(epd_send(0x00, (const uint8_t[]){0x07, 0xA9}, 2));   // our table instead of the panel's own
    TRY(epd_send(0x30, (const uint8_t[]){PHOTO16_CLOCK}, 1));
    TRY(epd_send(0x01, (const uint8_t[]){0x07, 0x00, 0x2C, 0x14, 0x78, 0x2C}, 6));   // the voltages
    TRY(send_dots(photo, pass));
    TRY(epd_send(0x20, PHOTO16_WAVE[pass], PHOTO16_TABLE));
    TRY(epd_refresh());
    return epd_sleep();   // the power goes off between two passes
}

static esp_err_t draw(const uint8_t *photo) {
    TRY(epd_start_native());
    TRY(send_dots(photo, -1));
    TRY(epd_refresh());
    TRY(epd_sleep());
    for (int pass = 0; pass < PHOTO16_PASSES; pass++) TRY(run_pass(photo, pass));
    return ESP_OK;
}

esp_err_t epd_photo_present(const uint8_t *photo) {
    if (!photo16_good(photo, PHOTO16_BYTES)) return ESP_ERR_INVALID_ARG;
    if (!epd_photo_ready()) return ESP_ERR_INVALID_STATE;
    // First the note: when the power fails halfway, the next start knows.
    uint8_t past = config_get_photo16();
    TRY(config_set_photo16(photo16_begun(past)));
    esp_err_t err = draw(photo);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "not finished: %s", esp_err_to_name(err));
        epd_recover();
        return err;
    }
    return config_set_photo16(0);
}
