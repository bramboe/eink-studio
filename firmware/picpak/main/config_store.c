// config_store.c - see config_store.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "config_store.h"
#include "defaults.h"
#include "origin.h"
#include <ctype.h>
#include <string.h>
#include "esp_log.h"
#include "nvs.h"
#include "nvs_flash.h"

static const char *TAG = "config";
#define SPACE "studio"

esp_err_t config_init(void) {
    esp_err_t err = nvs_flash_init();
    // Next to the original program this memory also holds what is unique to the frame: never erase it there.
    if (!origin_present() && (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND)) {
        ESP_LOGW(TAG, "settings unreadable (%s), starting empty", esp_err_to_name(err));
        err = nvs_flash_erase();
        if (err == ESP_OK) err = nvs_flash_init();
    }
    return err;
}

static bool open_ro(nvs_handle_t *h) { return nvs_open(SPACE, NVS_READONLY, h) == ESP_OK; }

static bool read_str(const char *key, char *out, size_t cap) {
    out[0] = '\0';
    nvs_handle_t h;
    if (!open_ro(&h)) return false;
    size_t n = cap;
    bool ok = nvs_get_str(h, key, out, &n) == ESP_OK;
    nvs_close(h);
    if (!ok) out[0] = '\0';
    return ok;
}

static uint8_t read_u8(const char *key, uint8_t fallback) {
    nvs_handle_t h;
    uint8_t v = fallback;
    if (!open_ro(&h)) return fallback;
    if (nvs_get_u8(h, key, &v) != ESP_OK) v = fallback;
    nvs_close(h);
    return v;
}

// Two networks: the one in use, and one from the app for when that is gone. "net" says which place is in use, so
// changing over is a single write. A place that was only half written has no name for the app, so it comes again.
static const char *const SSID[2] = {"ssid", "ssid2"}, *const PASS[2] = {"pass", "pass2"}, *const NAME[2] = {"net_id", "net_id2"};
static int in_use(void) { return read_u8("net", 0) == 1; }

static void drop(nvs_handle_t h, const char *key) { (void)nvs_erase_key(h, key); }   // absent is fine

static esp_err_t finish(nvs_handle_t h, esp_err_t err) {
    if (err == ESP_OK) err = nvs_commit(h);
    nvs_close(h);
    if (err != ESP_OK) ESP_LOGE(TAG, "not saved: %s", esp_err_to_name(err));
    return err;
}

// NVS has no transactions over several keys. "ready" goes first and comes back last, so a power cut
// halfway leaves a frame that asks for setup, never one with half its settings.
esp_err_t config_save_setup(const char *ssid, const char *password, const char *server) {
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    if (err != ESP_OK) return err;
    err = nvs_set_u8(h, "ready", 0);
    if (err == ESP_OK) err = nvs_commit(h);
    if (err == ESP_OK) err = nvs_set_str(h, "ssid", ssid);
    if (err == ESP_OK) err = nvs_set_str(h, "pass", password);
    if (err == ESP_OK) err = nvs_set_str(h, "server", server);
    drop(h, "id"); drop(h, "token"); drop(h, "etag"); drop(h, "ap_bssid"); drop(h, "ap_chan"); drop(h, "conn");
    drop(h, "net"); drop(h, NAME[0]); drop(h, NAME[1]); drop(h, SSID[1]); drop(h, PASS[1]); drop(h, "server2");
    if (err == ESP_OK) err = nvs_commit(h);
    if (err == ESP_OK) err = nvs_set_u8(h, "ready", 1);
    return finish(h, err);
}

bool config_is_set_up(void) { return read_u8("ready", 0) == 1; }

bool config_get_wifi(char *ssid, size_t ssid_sz, char *pass, size_t pass_sz) {
    if (!config_is_set_up()) { ssid[0] = pass[0] = '\0'; return false; }
    int at = in_use();
    return read_str(PASS[at], pass, pass_sz) && read_str(SSID[at], ssid, ssid_sz) && ssid[0];
}

bool config_get_spare_wifi(char *ssid, size_t ssid_sz, char *pass, size_t pass_sz) {
    int at = !in_use();
    return config_is_set_up() && read_str(PASS[at], pass, pass_sz) && read_str(SSID[at], ssid, ssid_sz) && ssid[0];
}

esp_err_t config_set_spare_wifi(const char *ssid, const char *pass, const char *name) {
    int at = !in_use();
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    if (err != ESP_OK) return err;
    drop(h, NAME[at]);
    err = nvs_set_str(h, SSID[at], ssid);
    if (err == ESP_OK) err = nvs_set_str(h, PASS[at], pass);
    if (err == ESP_OK) err = nvs_set_str(h, NAME[at], name);
    return finish(h, err);
}

void config_use_spare_wifi(void) {
    uint8_t next = !in_use();
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) != ESP_OK) return;
    drop(h, "ap_bssid"); drop(h, "ap_chan");
    finish(h, nvs_set_u8(h, "net", next));
}

void config_get_wifi_names(char used[CONFIG_NET_MAX], char spare[CONFIG_NET_MAX]) {
    int at = in_use();
    read_str(NAME[at], used, CONFIG_NET_MAX);
    read_str(NAME[!at], spare, CONFIG_NET_MAX);
}

void config_get_server(char out[CONFIG_SERVER_MAX]) { read_str("server", out, CONFIG_SERVER_MAX); }
bool config_get_spare_server(char out[CONFIG_SERVER_MAX]) { return read_str("server2", out, CONFIG_SERVER_MAX) && out[0]; }

static esp_err_t set_text(const char *key, const char *value) {
    char old[CONFIG_SERVER_MAX];
    if (read_str(key, old, sizeof old) && !strcmp(old, value)) return ESP_OK;
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    return err == ESP_OK ? finish(h, nvs_set_str(h, key, value)) : err;
}
esp_err_t config_set_server(const char *server) { return set_text("server", server); }
esp_err_t config_set_spare_server(const char *server) { return set_text("server2", server); }

void config_get_link(char id[CONFIG_ID_MAX], char token[CONFIG_TOKEN_MAX]) {
    read_str("id", id, CONFIG_ID_MAX);
    read_str("token", token, CONFIG_TOKEN_MAX);
}

esp_err_t config_save_link(const char *id, const char *token) {
    if (!id[0] || strlen(id) >= CONFIG_ID_MAX || !token[0] || strlen(token) >= CONFIG_TOKEN_MAX)
        return ESP_ERR_INVALID_ARG;
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    if (err != ESP_OK) return err;
    err = nvs_set_str(h, "id", id);
    if (err == ESP_OK) err = nvs_set_str(h, "token", token);
    drop(h, "etag");
    return finish(h, err);
}

void config_drop_token(void) {
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) != ESP_OK) return;
    drop(h, "token");
    finish(h, ESP_OK);
}

uint32_t config_get_sleep_s(void) {
    nvs_handle_t h;
    uint32_t v = SLEEP_INTERVAL_DEFAULT_S;
    if (open_ro(&h)) {
        if (nvs_get_u32(h, "sleep_s", &v) != ESP_OK) v = SLEEP_INTERVAL_DEFAULT_S;
        nvs_close(h);
    }
    return v >= SLEEP_INTERVAL_MIN_S && v <= SLEEP_INTERVAL_MAX_S ? v : SLEEP_INTERVAL_DEFAULT_S;
}

void config_set_sleep_s(uint32_t seconds) {
    if (seconds < SLEEP_INTERVAL_MIN_S || seconds > SLEEP_INTERVAL_MAX_S || seconds == config_get_sleep_s()) return;
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) == ESP_OK) finish(h, nvs_set_u32(h, "sleep_s", seconds));
}

bool config_only_bluetooth(void) { return read_u8("conn", 0) == 1; }

void config_set_only_bluetooth(bool only) {
    if (only == config_only_bluetooth()) return;
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) == ESP_OK) finish(h, nvs_set_u8(h, "conn", only));
}

void config_get_etag(char out[CONFIG_ETAG_MAX]) { read_str("etag", out, CONFIG_ETAG_MAX); }

bool config_image_marked(void) { return config_get_splash() == SPLASH_NONE && read_u8("marked", 0) == 1; }

esp_err_t config_image_painted(const char *etag, bool marked) {
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    if (err != ESP_OK) return err;
    err = nvs_set_str(h, "etag", etag);
    if (err == ESP_OK) err = nvs_set_u8(h, "marked", marked);
    if (err == ESP_OK) err = nvs_set_u8(h, "splash", SPLASH_NONE);
    return finish(h, err);
}

splash_t config_get_splash(void) { return (splash_t)read_u8("splash", SPLASH_UNKNOWN); }

esp_err_t config_set_splash(splash_t splash) {
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    if (err != ESP_OK) return err;
    drop(h, "etag");
    return finish(h, nvs_set_u8(h, "splash", (uint8_t)splash));
}

// The original program keeps it as {"serial_number":"..."}.
static void read_original_serial(char out[CONFIG_SERIAL_MAX]) {
    static const char KEY[] = "\"serial_number\":\"";
    char text[96];
    size_t n = sizeof text;
    nvs_handle_t h;
    if (nvs_open("storage", NVS_READONLY, &h) != ESP_OK) return;
    bool ok = nvs_get_str(h, "dev_sn", text, &n) == ESP_OK;
    nvs_close(h);
    const char *start = ok ? strstr(text, KEY) : NULL;
    if (!start) return;
    start += sizeof KEY - 1;
    n = strcspn(start, "\"");
    if (n >= CONFIG_SERIAL_MAX) return;
    memcpy(out, start, n);
    out[n] = '\0';
}

void config_get_serial(char out[CONFIG_SERIAL_MAX]) {
    if (!read_str("serial", out, CONFIG_SERIAL_MAX)) read_original_serial(out);
    for (const char *c = out; *c; c++)
        if (!isalnum((unsigned char)*c)) { out[0] = '\0'; return; }   // it goes into JSON as it is
}

uint8_t config_get_starts(void) { return read_u8("starts", 0); }

void config_set_starts(uint8_t starts) {
    if (starts == config_get_starts()) return;
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) == ESP_OK) finish(h, nvs_set_u8(h, "starts", starts));
}

void config_forget(void) {
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) == ESP_OK) finish(h, nvs_erase_all(h));
}

uint8_t config_get_waveform(uint8_t fallback) { return fallback; }

uint8_t config_get_photo16(void) { return read_u8("photo16", 0); }

esp_err_t config_set_photo16(uint8_t past) {
    if (past == config_get_photo16()) return ESP_OK;
    nvs_handle_t h;
    esp_err_t err = nvs_open(SPACE, NVS_READWRITE, &h);
    return err == ESP_OK ? finish(h, nvs_set_u8(h, "photo16", past)) : err;
}

bool config_get_ap_hint(uint8_t bssid[6], uint8_t *chan) {
    nvs_handle_t h;
    if (!open_ro(&h)) return false;
    size_t n = 6;
    bool ok = nvs_get_blob(h, "ap_bssid", bssid, &n) == ESP_OK && n == 6 &&
              nvs_get_u8(h, "ap_chan", chan) == ESP_OK && *chan >= 1 && *chan <= 14;
    nvs_close(h);
    return ok;
}

void config_set_ap_hint(const uint8_t bssid[6], uint8_t chan) {
    uint8_t old[6], old_chan;
    if (config_get_ap_hint(old, &old_chan) && !memcmp(old, bssid, 6) && old_chan == chan) return;   // spare the flash
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) != ESP_OK) return;
    esp_err_t err = nvs_set_blob(h, "ap_bssid", bssid, 6);
    if (err == ESP_OK) err = nvs_set_u8(h, "ap_chan", chan);
    finish(h, err);
}

void config_clear_ap_hint(void) {
    nvs_handle_t h;
    if (nvs_open(SPACE, NVS_READWRITE, &h) != ESP_OK) return;
    drop(h, "ap_bssid"); drop(h, "ap_chan");
    finish(h, ESP_OK);
}
