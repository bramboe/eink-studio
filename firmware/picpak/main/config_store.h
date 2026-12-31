// config_store.h - what the frame remembers between wakes.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define CONFIG_SERVER_MAX 128
#define CONFIG_ID_MAX      64
#define CONFIG_TOKEN_MAX   80
#define CONFIG_ETAG_MAX    80
#define CONFIG_SERIAL_MAX  32
#define CONFIG_NET_MAX     12

// What the panel shows when it is not an image from the app.
typedef enum { SPLASH_NONE = 0, SPLASH_SETUP, SPLASH_READY, SPLASH_LOW_BATTERY, SPLASH_ACCEPTED,
               SPLASH_COMPUTER, SPLASH_CHARGING, SPLASH_CHARGED, SPLASH_UNKNOWN = 255 } splash_t;

esp_err_t config_init(void);

// Network and app address, saved together once both have been tried. Drops the key and the image reference.
esp_err_t config_save_setup(const char *ssid, const char *password, const char *server);
bool config_is_set_up(void);
bool config_get_wifi(char *ssid, size_t ssid_sz, char *pass, size_t pass_sz);
void config_get_server(char out[CONFIG_SERVER_MAX]);

// For when the network or the address of the app changes. The app hands these out; they are only used when the first
// ones fail. `name` is what the app calls this network, so it can see who has it.
bool config_get_spare_wifi(char *ssid, size_t ssid_sz, char *pass, size_t pass_sz);
esp_err_t config_set_spare_wifi(const char *ssid, const char *pass, const char *name);
void config_use_spare_wifi(void);   // from now on; the other becomes the spare one
void config_get_wifi_names(char used[CONFIG_NET_MAX], char spare[CONFIG_NET_MAX]);
esp_err_t config_set_server(const char *server);
bool config_get_spare_server(char out[CONFIG_SERVER_MAX]);
esp_err_t config_set_spare_server(const char *server);

// The key this frame got from the app. Empty: not linked.
void config_get_link(char id[CONFIG_ID_MAX], char token[CONFIG_TOKEN_MAX]);
esp_err_t config_save_link(const char *id, const char *token);
void config_drop_token(void);     // the app no longer accepts it

uint32_t config_get_sleep_s(void);
void config_set_sleep_s(uint32_t seconds);

// Chosen in the app: only over Bluetooth, or Wi-Fi with Bluetooth as backup.
bool config_only_bluetooth(void);
void config_set_only_bluetooth(bool only);

// The image on the panel. Empty after a splash, so the next check brings the content back.
void config_get_etag(char out[CONFIG_ETAG_MAX]);
esp_err_t config_image_painted(const char *etag, bool marked);   // `marked`: with the mark of away.h on it
bool config_image_marked(void);
splash_t config_get_splash(void);
esp_err_t config_set_splash(splash_t splash);

// The serial number the frame left the factory with; kept by the installer, or by the original program. Letters and digits, or empty.
void config_get_serial(char out[CONFIG_SERIAL_MAX]);

// Starts of a new installation that did not get far yet, see origin.h.
#define STARTS_GOOD 255
uint8_t config_get_starts(void);
void config_set_starts(uint8_t starts);
void config_forget(void);         // everything this firmware saved

uint8_t config_get_waveform(uint8_t fallback);

// How drawing photos in 16 shades went, see photo16.h.
uint8_t config_get_photo16(void);
esp_err_t config_set_photo16(uint8_t past);

// The last access point, to join it without scanning.
bool config_get_ap_hint(uint8_t bssid[6], uint8_t *chan);
void config_set_ap_hint(const uint8_t bssid[6], uint8_t chan);
void config_clear_ap_hint(void);
