// app_link.c - see app_link.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "app_link.h"
#include "ahead.h"
#include "ble_link.h"
#include "ble_seal.h"
#include "board.h"
#include "config_store.h"
#include "crash.h"
#include "defaults.h"
#include "epd_photo.h"
#include "framebuf.h"
#include "network_box.h"
#include "photo16.h"
#include "picture.h"
#include "power.h"
#include "screens.h"
#include "updater.h"
#include "wifi_credentials.h"
#include "wifi_manager.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "cJSON.h"
#include "driver/usb_serial_jtag.h"
#include "esp_attr.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_timer.h"
#include "lwip/netdb.h"
#include "mbedtls/platform_util.h"

static const char *TAG = "app";
#define JSON_MAX 2048
#define NOBODY   -2   // instead of an HTTP status: nothing there to connect to
static char s_new_etag[CONFIG_ETAG_MAX];
static update_offer_t s_offer;
static bool s_offered;
RTC_DATA_ATTR static uint16_t s_moves, s_jolt_mg;   // since the app last heard
RTC_DATA_ATTR static bool s_no_double;   // kept while the frame sleeps; after any other start it waits
RTC_DATA_ATTR static bool s_lock, s_wants_knocks;
RTC_DATA_ATTR static box_keys_t s_keys;  // for a new network, from when the app has one until it is here
RTC_DATA_ATTR static bool s_keys_made;
RTC_DATA_ATTR static uint32_t s_awake_ms;   // how long the last visit kept the frame awake
static bool s_learned, s_grouping;

typedef struct {
    uint8_t *data;
    size_t len, cap;
    bool too_long;
    bool (*take)(void *to, const uint8_t *data, size_t len);   // instead of `data`
    void *to;
    char etag[CONFIG_ETAG_MAX], ahead[PLAN_NAME];
} answer_t;

static esp_err_t on_http(esp_http_client_event_t *event) {
    answer_t *a = event->user_data;
    if (event->event_id == HTTP_EVENT_ON_HEADER && !strcasecmp(event->header_key, "ETag")) {
        if (strlcpy(a->etag, event->header_value, sizeof a->etag) >= sizeof a->etag) a->etag[0] = '\0';
    } else if (event->event_id == HTTP_EVENT_ON_HEADER && !strcasecmp(event->header_key, "X-Ahead")) {
        if (strlcpy(a->ahead, event->header_value, sizeof a->ahead) >= sizeof a->ahead) a->ahead[0] = '\0';
    } else if (event->event_id == HTTP_EVENT_ON_DATA) {
        if (a->too_long || (size_t)event->data_len > a->cap - a->len) a->too_long = true;
        else if (a->take) {
            // Anything but the image itself, such as the text of an error, is refused by its length and checksum.
            if (a->take(a->to, event->data, (size_t)event->data_len)) a->len += (size_t)event->data_len;
            else a->too_long = true;
        }
        else {
            memcpy(a->data + a->len, event->data, (size_t)event->data_len);
            a->len += (size_t)event->data_len;
        }
    }
    return ESP_OK;
}

// One request. Returns the HTTP status, -1 when there was no complete answer, or NOBODY.
static int call(const char *server, const char *path, const char *token, const char *etag, const char *body,
                answer_t *answer) {
    char url[CONFIG_SERVER_MAX + 160];
    int n = snprintf(url, sizeof url, "%s%s", server, path);
    if (n < 0 || (size_t)n >= sizeof url) return -1;
    esp_http_client_config_t config = {
        .url = url, .method = body ? HTTP_METHOD_POST : HTTP_METHOD_GET, .timeout_ms = 10000,
        .event_handler = on_http, .user_data = answer, .disable_auto_redirect = true,
    };
    esp_http_client_handle_t http = esp_http_client_init(&config);
    if (!http) return -1;
    char bearer[CONFIG_TOKEN_MAX + 8];
    if (token) {
        snprintf(bearer, sizeof bearer, "Bearer %s", token);
        esp_http_client_set_header(http, "Authorization", bearer);
    }
    if (etag && etag[0]) esp_http_client_set_header(http, "If-None-Match", etag);
    if (body) {
        esp_http_client_set_header(http, "Content-Type", "application/json");
        esp_http_client_set_post_field(http, body, (int)strlen(body));
    }
    esp_err_t err = esp_http_client_perform(http);
    int status = esp_http_client_get_status_code(http);
    // A 401 without a challenge is reported as an error, but it is a real answer.
    if (err != ESP_OK && status != 401 && status != 403) {
        ESP_LOGW(TAG, "%s: %s", path, esp_err_to_name(err));
        status = err == ESP_ERR_HTTP_CONNECT ? NOBODY : -1;
    }
    esp_http_client_cleanup(http);
    return answer->too_long ? -1 : status;
}

static cJSON *call_json(const char *server, const char *path, const char *token, const char *etag, const char *body,
                        int *status, answer_t *headers) {
    static uint8_t buffer[JSON_MAX];
    answer_t answer = {.data = buffer, .cap = sizeof buffer};
    *status = call(server, path, token, etag, body, &answer);
    if (headers) *headers = answer;
    return *status == 200 ? cJSON_ParseWithLength((const char *)buffer, answer.len) : NULL;
}

bool app_link_server_valid(const char *server) {
    if (strncmp(server, "http://", 7) || strlen(server) >= CONFIG_SERVER_MAX) return false;
    const char *host = server + 7;
    if (!*host || *host == ':') return false;
    for (const char *c = host; *c; c++)
        if (!strchr("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_:[]", *c)) return false;
    return true;
}

bool app_link_reachable(const char *server) {
    int status;
    cJSON *json = call_json(server, "/", NULL, NULL, NULL, &status, NULL);
    const cJSON *service = cJSON_GetObjectItemCaseSensitive(json, "service");
    bool ok = cJSON_IsString(service) && !strncmp(service->valuestring, "E-Ink Studio", 12);
    cJSON_Delete(json);
    ESP_LOGI(TAG, "reach the app: %d%s", status, ok ? "" : ", not E-Ink Studio");
    return ok;
}

// Announce this frame. The app answers with a key once someone has added it there.
static link_result_t ask_for_key(const char *server, uint32_t *next_s) {
    uint8_t mac[6];
    if (esp_read_mac(mac, ESP_MAC_BT) != ESP_OK) return LINK_FAILED;
    char body[240], serial[CONFIG_SERIAL_MAX];
    config_get_serial(serial);
    snprintf(body, sizeof body,
             "{\"device_id\":\"picpak-%02x%02x%02x\",\"mac\":\"%02x:%02x:%02x:%02x:%02x:%02x\",\"kind\":\"%s\","
             "\"fw_version\":\"%s\",\"serial\":\"%s\"}",
             mac[3], mac[4], mac[5], mac[0], mac[1], mac[2], mac[3], mac[4], mac[5], DEVICE_KIND, FW_VERSION, serial);
    int status;
    cJSON *json = call_json(server, "/api/v1/device/discover", NULL, NULL, body, &status, NULL);
    const cJSON *id = cJSON_GetObjectItemCaseSensitive(json, "device_id");
    const cJSON *token = cJSON_GetObjectItemCaseSensitive(json, "device_token");
    const cJSON *retry = cJSON_GetObjectItemCaseSensitive(json, "retry_after_s");
    link_result_t result = LINK_FAILED;
    if (cJSON_IsString(id) && cJSON_IsString(token))
        result = config_save_link(id->valuestring, token->valuestring) == ESP_OK ? LINK_SAME : LINK_FAILED;
    else if (cJSON_IsFalse(cJSON_GetObjectItemCaseSensitive(json, "registered"))) {
        result = LINK_UNKNOWN;
        if (cJSON_IsNumber(retry) && retry->valueint > 0) *next_s = (uint32_t)retry->valueint;
    }
    cJSON_Delete(json);
    ESP_LOGI(TAG, "announce: %d -> %d", status, (int)result);
    return result;
}

static bool fetch_image(const char *server, const char *path, size_t size) {
    if (path[0] != '/') return false;   // only ever from the app itself
    answer_t image = {.data = picture_room(size), .cap = size};
    if (!image.data) return false;
    int status = call(server, path, NULL, NULL, NULL, &image);
    if (status == 200 && image.len == size && picture_arrived(size)) return true;
    ESP_LOGW(TAG, "image refused: %d, %u bytes", status, (unsigned)image.len);
    return false;
}

// Does the app say that it does not know this frame? Something else may have its old address by now, so ask who it is.
static bool refused(const char *server, int status) {
    return (status == 401 || status == 403) && app_link_reachable(server);
}

typedef struct {
    bool heard, nobody, refused;   // the press or knock was heard; no connection; it wants no part of us
    char ahead[PLAN_NAME];         // the list of what comes next; empty: there is none
} outcome_t;

static link_result_t get_image(const char *server, const char *id, const char *token, press_t press, outcome_t *how) {
    char path[CONFIG_ID_MAX + 120], etag[CONFIG_ETAG_MAX];
    answer_t headers = {0};
    config_get_etag(etag);
    bool photos = picture_photos();
    int n = snprintf(path, sizeof path, "/api/v1/device/%s/frame?ahead=1%s", id, photos ? "&photo16=1" : "");
    if (press.name)
        snprintf(path + n, sizeof path - (size_t)n, "&button=%s&button_event_id=%lu", press.name,
                 (unsigned long)press.event);
    else if (press.knock.at_us)
        snprintf(path + n, sizeof path - (size_t)n, "&knock_ms=%lu&knock_mg=%u",
                 (unsigned long)((esp_timer_get_time() - press.knock.at_us) / 1000), (unsigned)press.knock.mg);
    int status;
    cJSON *json = call_json(server, path, token, etag, NULL, &status, &headers);
    memcpy(s_new_etag, headers.etag, sizeof s_new_etag);
    memcpy(how->ahead, headers.ahead, sizeof how->ahead);
    link_result_t result = LINK_FAILED;
    how->heard = status == 200 || status == 204 || status == 304;
    how->nobody = status == NOBODY;
    if (status == 304 || status == 204) result = LINK_SAME;
    else if (refused(server, status)) how->refused = true;
    else {
        const cJSON *url = cJSON_GetObjectItemCaseSensitive(json, "url");
        bool photo = photos && cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(json, "photo16"));
        if (cJSON_IsString(url) && fetch_image(server, url->valuestring, photo ? PHOTO16_BYTES : EPD_FB_BYTES))
            result = LINK_NEW_IMAGE;
    }
    cJSON_Delete(json);
    if (photos && !picture_is_photo()) picture_no_photo();   // the radio can use the memory
    ESP_LOGI(TAG, "image: %d -> %d", status, (int)result);
    return result;
}

typedef struct { const char *server, *id, *token; } source_t;

static bool get_ahead(void *with, const char *image, bool (*take)(void *, const uint8_t *, size_t), void *to) {
    const source_t *from = with;
    char path[CONFIG_ID_MAX + 80];
    snprintf(path, sizeof path, "/api/v1/device/%s/ahead/%s", from->id, image);
    answer_t answer = {.take = take, .to = to, .cap = PHOTO16_BYTES};
    return call(from->server, path, from->token, NULL, NULL, &answer) == 200;
}

// Take the list of what comes next, and its images. Whoever pressed the button waits for the panel, so then only the
// images that are here already count.
static void look_ahead(const source_t *from, const char *name, bool hurry) {
    if (!name[0]) { ahead_forget(); return; }
    if (ahead_has(name)) return;
    char path[CONFIG_ID_MAX + 40];
    static uint8_t list[PLAN_BYTES];
    snprintf(path, sizeof path, "/api/v1/device/%s/ahead", from->id);
    answer_t answer = {.data = list, .cap = sizeof list};
    if (call(from->server, path, from->token, NULL, NULL, &answer) != 200) { ahead_forget(); return; }
    ahead_take(name, list, answer.len, hurry ? 0 : AHEAD_FETCH_MS, get_ahead, (void *)from);
}

static bool read_offer(const cJSON *update) {
    const cJSON *version = cJSON_GetObjectItemCaseSensitive(update, "version");
    const cJSON *size = cJSON_GetObjectItemCaseSensitive(update, "size");
    const cJSON *sum = cJSON_GetObjectItemCaseSensitive(update, "sha256");
    const cJSON *signature = cJSON_GetObjectItemCaseSensitive(update, "signature");
    size_t len;
    memset(&s_offer, 0, sizeof s_offer);
    if (!cJSON_IsString(version) || !cJSON_IsNumber(size) || size->valueint <= 0 || !cJSON_IsString(sum) ||
        !cJSON_IsString(signature)) return false;
    s_offer.size = (uint32_t)size->valueint;
    if (strlcpy(s_offer.version, version->valuestring, sizeof s_offer.version) >= sizeof s_offer.version) return false;
    if (!update_from_hex(sum->valuestring, s_offer.sum, sizeof s_offer.sum, &len) || len != sizeof s_offer.sum) return false;
    if (!update_from_hex(signature->valuestring, s_offer.signature, sizeof s_offer.signature, &len)) return false;
    s_offer.signature_len = (uint8_t)len;
    return true;
}

static int s_charging_from = -1;
void app_link_charging(int from_pct) { s_charging_from = from_pct; }

static bool s_screen_stays;
void app_link_screen_stays(bool stays) { s_screen_stays = stays; }

// What is on the panel now. An image that comes with this visit is drawn after it, so the next report tells.
static void add_panel(cJSON *body) {
    char etag[CONFIG_ETAG_MAX];
    config_get_etag(etag);
    if (etag[0]) { cJSON_AddStringToObject(body, "etag", etag); return; }
    cJSON_AddStringToObject(body, "screen", screen_name(config_get_splash()));
    if (screen_value()[0]) cJSON_AddStringToObject(body, "value", screen_value());
    if (s_screen_stays) cJSON_AddTrueToObject(body, "stays");
}

// The network the app gave, and the public key to seal the next one with.
static void add_network(cJSON *body) {
    char used[CONFIG_NET_MAX], spare[CONFIG_NET_MAX], key[2 * BOX_KEY + 1];
    config_get_wifi_names(used, spare);
    if (used[0]) cJSON_AddStringToObject(body, "net", used);
    if (spare[0]) cJSON_AddStringToObject(body, "net_spare", spare);
    if (!s_keys_made) return;
    for (int i = 0; i < BOX_KEY; i++) snprintf(key + 2 * i, 3, "%02x", s_keys.open[i]);
    cJSON_AddStringToObject(body, "net_key", key);
}

static void add_crash(cJSON *body) {
    const crash_memory_t *crash = crash_to_tell();
    cJSON *row = crash ? cJSON_AddObjectToObject(body, "crash") : NULL;
    if (!row) return;
    cJSON_AddStringToObject(row, "why", crash_why(crash));
    cJSON_AddStringToObject(row, "doing", crash_during(crash));
    cJSON_AddNumberToObject(row, "times", crash->times);
}

// How this frame is doing. free() the text. `brief`: leave out what can wait, for Bluetooth.
static char *make_report(press_t press, const char *problem, int rssi, bool brief) {
    char ahead[PLAN_NAME + 4];
    cJSON *body = cJSON_CreateObject();
    int mv = power_battery_mv();
    if (mv > 0) {
        // A charger lifts the voltage, so while it does, only the last percentage without it is true.
        cJSON_AddNumberToObject(body, "battery_pct", s_charging_from >= 0 ? s_charging_from : power_battery_pct(mv));
        cJSON_AddBoolToObject(body, "charging", s_charging_from >= 0);
        cJSON_AddNumberToObject(body, "battery_mv", mv);
    }
    // A computer talks to the frame every millisecond. A plain charger does not; charge.h finds it another way.
    if (!brief) cJSON_AddBoolToObject(body, "usb_host", usb_serial_jtag_is_connected());
    if (!brief) cJSON_AddNumberToObject(body, "moves", s_moves);
    if (s_jolt_mg && !brief) cJSON_AddNumberToObject(body, "jolt_mg", s_jolt_mg);
    const spare_pin_t *spare = brief ? NULL : power_spare_pins();
    if (s_awake_ms && !brief) cJSON_AddNumberToObject(body, "awake_ms", s_awake_ms);
    cJSON *pins = spare ? cJSON_AddArrayToObject(body, "pins") : NULL;
    for (int i = 0; pins && i < SPARE_PINS; i++) {
        cJSON_AddItemToArray(pins, cJSON_CreateNumber(spare[i].mv));
        cJSON_AddItemToArray(pins, cJSON_CreateNumber(spare[i].level));
    }
    if (rssi < 0) cJSON_AddNumberToObject(body, "rssi", rssi);
    add_panel(body);
    cJSON_AddStringToObject(body, "fw_version", FW_VERSION);
    cJSON_AddTrueToObject(body, "bluetooth");   // this version can also visit that way
    cJSON_AddTrueToObject(body, "double_press");   // and knows this press
    cJSON_AddBoolToObject(body, "photo16", epd_photo_known());   // and draws photos in 16 shades on this panel
    if (epd_photo_stopped()) cJSON_AddTrueToObject(body, "photo16_stopped");   // but that kept going wrong
    if (!brief) cJSON_AddTrueToObject(body, "child_lock");   // and can lock its button
    if (!brief) cJSON_AddTrueToObject(body, "knock");   // and feels when it is tapped against another one
    if (problem) cJSON_AddStringToObject(body, "update_error", problem);
    if (ahead_told(ahead)[0]) cJSON_AddStringToObject(body, "ahead", ahead);
    add_network(body);
    add_crash(body);
    if (press.name) {
        cJSON_AddStringToObject(body, "button", press.name);
        cJSON_AddNumberToObject(body, "button_event_id", press.event);
    }
    char *text = cJSON_PrintUnformatted(body);
    cJSON_Delete(body);
    return text;
}

void app_link_moved(void) { if (s_moves < 999) s_moves++; }
void app_link_jolt(uint16_t mg) { if (mg > s_jolt_mg) s_jolt_mg = mg; }
void app_link_awake(uint32_t ms) { s_awake_ms = ms; }
bool app_link_learned(void) { return s_learned; }

// Another address of the app, for when the one in use is gone.
static void take_server(const cJSON *server) {
    char now[CONFIG_SERVER_MAX];
    if (!cJSON_IsString(server) || !app_link_server_valid(server->valuestring)) return;
    config_get_server(now);
    if (!strcmp(now, server->valuestring)) return;
    bool had = config_get_spare_server(now) && !strcmp(now, server->valuestring);
    if (!had && config_set_spare_server(server->valuestring) == ESP_OK) s_learned = true;
}

// A network for later: {"id", "box"}. The first time there is only the id; the frame then makes the key for the box.
static void take_network(const cJSON *network) {
    const cJSON *id = cJSON_GetObjectItemCaseSensitive(network, "id");
    const cJSON *box = cJSON_GetObjectItemCaseSensitive(network, "box");
    char used[CONFIG_NET_MAX], spare[CONFIG_NET_MAX], frame[CONFIG_ID_MAX], token[CONFIG_TOKEN_MAX], text[BOX_MAX + 1];
    uint8_t sealed[BOX_KEY + BOX_MAX + 16];
    size_t len = 0;
    if (!cJSON_IsString(id) || !id->valuestring[0] || strlen(id->valuestring) >= CONFIG_NET_MAX) return;
    config_get_wifi_names(used, spare);
    if (!strcmp(id->valuestring, used) || !strcmp(id->valuestring, spare)) return;
    if (!s_keys_made) { s_keys_made = box_make_keys(&s_keys); return; }
    if (!cJSON_IsString(box) || !update_from_hex(box->valuestring, sealed, sizeof sealed, &len)) return;
    config_get_link(frame, token);
    cJSON *json = box_open(&s_keys, token, sealed, len, text) ? cJSON_Parse(text) : NULL;
    const cJSON *ssid = cJSON_GetObjectItemCaseSensitive(json, "ssid");
    const cJSON *pass = cJSON_GetObjectItemCaseSensitive(json, "password");
    if (cJSON_IsString(ssid) && cJSON_IsString(pass) && wifi_credentials_valid(ssid->valuestring, pass->valuestring) &&
        config_set_spare_wifi(ssid->valuestring, pass->valuestring, id->valuestring) == ESP_OK) {
        ESP_LOGI(TAG, "there is a network for later");
        s_learned = true;
        s_keys_made = false;
        mbedtls_platform_zeroize(&s_keys, sizeof s_keys);
    } else ESP_LOGW(TAG, "the network for later was not usable");
    if (cJSON_IsString(pass)) mbedtls_platform_zeroize(pass->valuestring, strlen(pass->valuestring));
    mbedtls_platform_zeroize(text, sizeof text);
    mbedtls_platform_zeroize(token, sizeof token);
    cJSON_Delete(json);
}

// What the app wants from this frame. It has read the report by now.
static void take_wishes(const cJSON *json, const char *problem, uint32_t *next_s) {
    const cJSON *config = cJSON_GetObjectItemCaseSensitive(json, "config");
    const cJSON *sleep = cJSON_GetObjectItemCaseSensitive(config, "sleep_interval_s");
    const cJSON *connection = cJSON_GetObjectItemCaseSensitive(config, "connection");
    const cJSON *twice = cJSON_GetObjectItemCaseSensitive(config, "double_press");
    const cJSON *photos = cJSON_GetObjectItemCaseSensitive(config, "photo16");
    const cJSON *next = cJSON_GetObjectItemCaseSensitive(json, "next_poll_s");
    if (cJSON_IsNumber(sleep) && sleep->valueint > 0) config_set_sleep_s((uint32_t)sleep->valueint);
    if (cJSON_IsString(connection)) config_set_only_bluetooth(!strcmp(connection->valuestring, "ble"));
    if (cJSON_IsBool(twice)) s_no_double = cJSON_IsFalse(twice);
    // An app that does not name the lock cannot take it off either.
    if (config) s_lock = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(config, "child_lock"));
    if (config) s_wants_knocks = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(config, "knock"));
    s_grouping = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(json, "grouping"));
    if (cJSON_IsFalse(photos)) epd_photo_forgive();
    if (cJSON_IsNumber(next) && next->valueint > 0) *next_s = (uint32_t)next->valueint;
    if (cJSON_IsFalse(cJSON_GetObjectItemCaseSensitive(json, "ahead"))) ahead_forget();   // something else comes now
    if (json) {
        s_moves = s_jolt_mg = 0;
        crash_told();
        take_server(cJSON_GetObjectItemCaseSensitive(config, "server"));
        take_network(cJSON_GetObjectItemCaseSensitive(config, "network"));
    }
    s_offered = !problem && read_offer(cJSON_GetObjectItemCaseSensitive(json, "update"));
}

static bool report(const char *server, const char *id, const char *token, press_t press, const char *problem,
                   uint32_t *next_s, outcome_t *how) {
    char path[CONFIG_ID_MAX + 40];
    snprintf(path, sizeof path, "/api/v1/device/%s/status", id);
    char *text = make_report(press, problem, wifi_rssi(), false);
    if (!text) return false;
    if (press.knock.at_us) {
        size_t room = strlen(text) + KNOCK_TEXT + 1;
        char *more = realloc(text, room);
        if (more && knock_add(more, room, press.knock, esp_timer_get_time())) ESP_LOGI(TAG, "with the knock");
        if (more) text = more;
    }
    int status;
    cJSON *json = call_json(server, path, token, NULL, text, &status, NULL);
    free(text);
    take_wishes(json, problem, next_s);
    cJSON_Delete(json);
    if (how) how->refused = refused(server, status);
    ESP_LOGI(TAG, "report: %d, next in %lu s", status, (unsigned long)*next_s);
    return status == 200;
}

static link_result_t visit_at(const char *server, press_t press, uint32_t *next_s, outcome_t *how) {
    char id[CONFIG_ID_MAX], token[CONFIG_TOKEN_MAX];
    *next_s = 0;
    *how = (outcome_t){0};
    s_new_etag[0] = '\0';
    config_get_link(id, token);
    if (!token[0]) {
        ahead_forget();
        link_result_t asked = ask_for_key(server, next_s);
        if (asked != LINK_SAME) return asked;
        config_get_link(id, token);
    }
    uint32_t began = power_clock_s();
    link_result_t result = get_image(server, id, token, press, how);
    if (how->refused || how->nobody) return LINK_FAILED;
    if (how->heard) ahead_passed(began);
    if (how->heard) look_ahead(&(source_t){server, id, token}, how->ahead, press.name || press.knock.at_us);
    if (how->heard) press = (press_t){0};   // otherwise the report carries it, a press under the same number
    bool reported = report(server, id, token, press, NULL, next_s, how);
    return result == LINK_FAILED && reported ? LINK_SAME : result;
}

// The app was found by its name, so it has a new number. Use that from now on: it is quicker, and works where names
// do not. The name stays the spare address.
static void found_at(const char *server) {
    char host[CONFIG_SERVER_MAX], number[CONFIG_SERVER_MAX];
    strlcpy(host, server + 7, sizeof host);   // behind http://
    char *port = strchr(host, ':');
    if (port) *port++ = '\0';
    const struct addrinfo want = {.ai_family = AF_INET, .ai_socktype = SOCK_STREAM};
    struct addrinfo *found = NULL;
    if (getaddrinfo(host, NULL, &want, &found) || !found) return;
    uint32_t ip = ntohl(((struct sockaddr_in *)found->ai_addr)->sin_addr.s_addr);
    freeaddrinfo(found);
    snprintf(number, sizeof number, "http://%u.%u.%u.%u%s%s", (unsigned)(ip >> 24), (unsigned)(ip >> 16 & 255),
             (unsigned)(ip >> 8 & 255), (unsigned)(ip & 255), port ? ":" : "", port ? port : "");
    config_set_server(number);
}

link_result_t app_link_visit(press_t press, uint32_t *next_s) {
    char server[CONFIG_SERVER_MAX], other[CONFIG_SERVER_MAX];
    outcome_t how, there;
    crash_doing(DOING_APP);
    config_get_server(server);
    link_result_t result = visit_at(server, press, next_s, &how);
    if (result != LINK_FAILED && !how.refused) return result;
    if (config_get_spare_server(other) && strcmp(server, other)) {
        char etag[CONFIG_ETAG_MAX];
        strlcpy(etag, s_new_etag, sizeof etag);
        uint32_t next = 0;
        if (how.heard) press = (press_t){0};
        link_result_t instead = visit_at(other, press, &next, &there);
        ESP_LOGI(TAG, "at the other address: %d", (int)instead);
        if (instead != LINK_FAILED && !there.refused) {
            found_at(other);
            *next_s = next;
            return instead;
        }
        strlcpy(s_new_etag, etag, sizeof s_new_etag);
    }
    if (!how.refused) return result;
    ESP_LOGW(TAG, "the app does not know this frame any more");
    config_drop_token();
    ahead_forget();
    return LINK_UNKNOWN;
}

link_result_t app_link_bluetooth(press_t press, const char *problem, uint32_t *next_s) {
    char id[CONFIG_ID_MAX], token[CONFIG_TOKEN_MAX];
    *next_s = 0;
    s_new_etag[0] = '\0';
    config_get_link(id, token);
    if (!token[0]) return LINK_FAILED;
    crash_doing(DOING_BLUETOOTH);
    uint32_t began = power_clock_s();
    char *text = make_report(press, problem, 0, false);
    if (text && strlen(text) + (press.knock.at_us ? KNOCK_TEXT : 0) > BLE_REPORT_MAX) {
        free(text);
        text = make_report(press, problem, 0, true);
    }
    if (!text) return LINK_FAILED;
    uint8_t *answer = NULL;
    const uint8_t *image = NULL;
    const char *wishes;
    size_t len = 0, wishes_len = 0;
    bool ok = ble_link_visit(token, text, press.knock, &answer, &len);
    free(text);
    memset(token, 0, sizeof token);
    cJSON *json = ok && seal_split(answer, len, EPD_FB_BYTES, &wishes, &wishes_len, &image)
                      ? cJSON_ParseWithLength(wishes, wishes_len) : NULL;
    link_result_t result = json ? LINK_SAME : LINK_FAILED;
    if (json) {
        ahead_passed(began);
        take_wishes(json, problem, next_s);
        const cJSON *shown = cJSON_GetObjectItemCaseSensitive(json, "etag");
        if (image && cJSON_IsString(shown) && strlen(shown->valuestring) < sizeof s_new_etag) {
            strlcpy(s_new_etag, shown->valuestring, sizeof s_new_etag);
            memcpy(picture_room(EPD_FB_BYTES), image, EPD_FB_BYTES);
            if (picture_arrived(EPD_FB_BYTES)) result = LINK_NEW_IMAGE;
        }
    }
    cJSON_Delete(json);
    free(answer);
    ESP_LOGI(TAG, "over Bluetooth: %d, next in %lu s", (int)result, (unsigned long)*next_s);
    return result;
}

static int get_part(void *with, unsigned part, uint8_t *out, size_t cap) {
    const source_t *from = with;
    char path[CONFIG_ID_MAX + 60];
    snprintf(path, sizeof path, "/api/v1/device/%s/firmware?part=%u", from->id, part);
    answer_t answer = {.data = out, .cap = cap};
    return call(from->server, path, from->token, NULL, NULL, &answer) == 200 ? (int)answer.len : -1;
}

bool app_link_wants_double(void) { return !s_no_double; }
bool app_link_wants_lock(void) { return s_lock; }
bool app_link_wants_knocks(void) { return s_wants_knocks; }
bool app_link_grouping(void) { return s_grouping; }

bool app_link_update_offered(void) { return s_offered; }

link_result_t app_link_update(uint32_t *next_s) {
    char server[CONFIG_SERVER_MAX], id[CONFIG_ID_MAX], token[CONFIG_TOKEN_MAX];
    const press_t none = {0};
    config_get_server(server);
    config_get_link(id, token);
    crash_doing(DOING_UPDATE);
    if (!token[0] || !report(server, id, token, none, NULL, next_s, NULL)) return LINK_FAILED;
    if (!s_offered) return LINK_SAME;   // no longer wanted
    source_t from = {server, id, token};
    const char *problem = updater_run(&s_offer, framebuf(), get_part, &from);
    ESP_LOGW(TAG, "not updated: %s", problem);
    report(server, id, token, none, problem, next_s, NULL);
    return LINK_SAME;
}

const char *app_link_new_etag(void) { return s_new_etag; }

void app_link_painted(void) { config_image_painted(s_new_etag, false); }
