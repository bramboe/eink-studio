// screens.c - see screens.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "screens.h"
#include "board.h"
#include "config_store.h"
#include "crash.h"
#include "defaults.h"
#include "epd_driver.h"
#include "framebuf.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_mac.h"
#include <stdio.h>
#include <string.h>

static const char *TAG = "screens";

extern const uint8_t _binary_screen_setup_bin_start[];
extern const uint8_t _binary_screen_accepted_bin_start[];
extern const uint8_t _binary_screen_ready_bin_start[];
extern const uint8_t _binary_screen_battery_bin_start[];
extern const uint8_t _binary_screen_computer_bin_start[];
extern const uint8_t _binary_screen_charging_bin_start[];
extern const uint8_t _binary_screen_charged_bin_start[];

RTC_DATA_ATTR static char s_value[24];   // stays as long as the panel is left alone
const char *screen_value(void) { return s_value; }

void screen_frame_name(char out[16]) {
    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_BT);
    snprintf(out, 16, "PicPak %02X:%02X", mac[4], mac[5]);
}

static void compose(const uint8_t *base, const char *code) {
    char name[16];
    screen_frame_name(name);
    screen_compose(framebuf(), base, code, name);
}

static esp_err_t paint(splash_t which) {
    // First forget the image: if the power goes during the refresh, the next check brings it back.
    crash_doing(DOING_DRAW);
    esp_err_t err = config_set_splash(SPLASH_UNKNOWN);
    if (err == ESP_OK) err = epd_present(framebuf());
    if (err == ESP_OK) err = config_set_splash(which);
    if (err != ESP_OK) ESP_LOGW(TAG, "screen %d not shown: %s", (int)which, esp_err_to_name(err));
    return err;
}

static esp_err_t show(splash_t which, const uint8_t *base, const char *code) {
    s_value[0] = '\0';
    compose(base, code);
    return paint(which);
}

esp_err_t screen_show_setup(const char code[7]) { return show(SPLASH_SETUP, _binary_screen_setup_bin_start, code); }
esp_err_t screen_show_accepted(const char code[7]) {
    return show(SPLASH_ACCEPTED, _binary_screen_accepted_bin_start, code);
}
esp_err_t screen_show_ready(void) { return show(SPLASH_READY, _binary_screen_ready_bin_start, NULL); }
esp_err_t screen_show_battery(void) { return show(SPLASH_LOW_BATTERY, _binary_screen_battery_bin_start, NULL); }

static esp_err_t show_values(splash_t which, const uint8_t *base, const char *value) {
    strlcpy(s_value, value, sizeof s_value);
    compose(base, NULL);
    screen_fill(framebuf(), value, FW_VERSION);
    return paint(which);
}

static esp_err_t show_percent(splash_t which, const uint8_t *base, int percent) {
    char value[12];
    snprintf(value, sizeof value, "%d%%", percent);
    return show_values(which, base, value);
}

esp_err_t screen_show_computer(int battery_pct) {
    return show_percent(SPLASH_COMPUTER, _binary_screen_computer_bin_start, battery_pct);
}
esp_err_t screen_show_charging(int from_pct) {
    return show_percent(SPLASH_CHARGING, _binary_screen_charging_bin_start, from_pct);
}
esp_err_t screen_show_charged(uint32_t minutes) {
    char value[24];
    screen_minutes(value, sizeof value, minutes);
    return show_values(SPLASH_CHARGED, _binary_screen_charged_bin_start, value);
}
