// setup.c - see setup.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// The app proves that it knows the code on the panel (SRP6a) without sending it, and everything after that is
// encrypted with a key only this session has (AES-GCM). ESP-IDF's protocomm does both; docs/Setup protocol.md
// describes the messages. Someone listening in cannot work the code out afterwards: guessing needs a new attempt
// at the frame each time, and those are counted here.
#include "setup.h"
#include "app_link.h"
#include "config_store.h"
#include "defaults.h"
#include "led.h"
#include "origin.h"
#include "power.h"
#include "screens.h"
#include "setup_code.h"
#include "setup_guard.h"
#include "setup_wifi.h"
#include "wifi_credentials.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "protocomm.h"
#include "protocomm_ble.h"
#include "protocomm_security2.h"

static const char *TAG = "setup";

// 8f3be100-6c1e-4d52-9a07-e1c55f2d10a0, least significant byte first. Its characteristics are …e101 and …e102.
static const uint8_t SERVICE_UUID[16] = {0xa0, 0x10, 0x2d, 0x5f, 0xc5, 0xe1, 0x07, 0x9a,
                                         0x52, 0x4d, 0x1e, 0x6c, 0x00, 0xe1, 0x3b, 0x8f};
#define ANSWER_MAX 440   // fits one Bluetooth attribute (512) with room for the encryption

typedef enum { IDLE, SCANNING, SCANNED, JOINING, REACHING, DONE, FAILED } step_t;
static const char *const STEP_NAMES[] = {"idle", "scanning", "scanned", "joining", "reaching", "done", "failed"};

// Shared between the Bluetooth task (which only takes requests and reports) and the loop below (which works).
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static struct {
    step_t step;
    const char *error;
    bool want_scan, want_join, told_done, told_networks, connected;
    volatile unsigned wrong;
    int64_t last_activity;
    char ssid[33], password[65], server[CONFIG_SERVER_MAX];
    wifi_network_t networks[WIFI_SCAN_MAX_NETWORKS];
    size_t network_count;
} s;

static void set_step(step_t step, const char *error) {
    taskENTER_CRITICAL(&s_lock);
    s.step = step;
    s.error = error;
    taskEXIT_CRITICAL(&s_lock);
}

static bool cancelled(void) { return power_button_held(); }

static bool copy_text(const cJSON *root, const char *key, char *out, size_t cap) {
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(root, key);
    if (!cJSON_IsString(item) || strlen(item->valuestring) >= cap) return false;
    strlcpy(out, item->valuestring, cap);
    return true;
}

static const char *take_join(const cJSON *root) {
    char ssid[sizeof s.ssid], password[sizeof s.password], server[sizeof s.server];
    const char *problem = NULL;
    if (!copy_text(root, "ssid", ssid, sizeof ssid) || !copy_text(root, "password", password, sizeof password) ||
        !wifi_credentials_valid(ssid, password)) problem = "network";
    else if (!copy_text(root, "server", server, sizeof server) || !app_link_server_valid(server)) problem = "server";
    if (!problem) {
        taskENTER_CRITICAL(&s_lock);
        if (s.step == JOINING || s.step == REACHING || s.step == SCANNING || s.step == DONE) problem = "busy";
        else {
            memcpy(s.ssid, ssid, sizeof ssid);
            memcpy(s.password, password, sizeof password);
            memcpy(s.server, server, sizeof server);
            s.want_join = true;
            s.step = JOINING;
            s.error = NULL;
        }
        taskEXIT_CRITICAL(&s_lock);
    }
    memset(password, 0, sizeof password);
    return problem;
}

static void add_networks(cJSON *root) {
    cJSON *list = cJSON_AddArrayToObject(root, "networks");
    size_t used = 0;
    for (size_t i = 0; i < s.network_count; i++) {
        if (!s.networks[i].ssid[0]) continue;
        bool twice = false;
        for (size_t j = 0; j < i; j++) twice = twice || !strcmp(s.networks[j].ssid, s.networks[i].ssid);
        cJSON *row = twice ? NULL : cJSON_CreateArray();
        if (!row) continue;
        cJSON_AddItemToArray(row, cJSON_CreateString(s.networks[i].ssid));
        cJSON_AddItemToArray(row, cJSON_CreateNumber(s.networks[i].rssi));
        cJSON_AddItemToArray(row, cJSON_CreateNumber(s.networks[i].secure));
        char *text = cJSON_PrintUnformatted(row);
        size_t size = text ? strlen(text) + 1 : ANSWER_MAX;
        free(text);
        if (used + size > ANSWER_MAX - 120) { cJSON_Delete(row); break; }   // strongest first, so the rest is weak
        used += size;
        cJSON_AddItemToArray(list, row);
    }
}

static esp_err_t request(uint32_t session_id, const uint8_t *in, ssize_t in_len, uint8_t **out, ssize_t *out_len,
                         void *priv) {
    (void)session_id; (void)priv;
    cJSON *root = in && in_len > 0 ? cJSON_ParseWithLength((const char *)in, (size_t)in_len) : NULL;
    const cJSON *op = cJSON_GetObjectItemCaseSensitive(root, "op");
    const char *name = cJSON_IsString(op) ? op->valuestring : "";
    const char *problem = NULL;
    s.last_activity = esp_timer_get_time();
    if (!strcmp(name, "scan")) {
        taskENTER_CRITICAL(&s_lock);
        if (s.step == IDLE || s.step == SCANNED || s.step == FAILED) {
            s.want_scan = true; s.step = SCANNING; s.error = NULL;
        } else problem = "busy";
        taskEXIT_CRITICAL(&s_lock);
    } else if (!strcmp(name, "join")) problem = take_join(root);
    else if (strcmp(name, "status")) problem = "unknown";
    cJSON_Delete(root);

    taskENTER_CRITICAL(&s_lock);
    step_t step = s.step;
    const char *error = s.error;
    taskEXIT_CRITICAL(&s_lock);
    cJSON *answer = cJSON_CreateObject();
    if (!answer) return ESP_ERR_NO_MEM;
    cJSON_AddStringToObject(answer, "step", STEP_NAMES[step]);
    if (problem) cJSON_AddStringToObject(answer, "refused", problem);
    if (error) cJSON_AddStringToObject(answer, "error", error);
    if (step == IDLE || step == DONE) {
        cJSON_AddStringToObject(answer, "version", FW_VERSION);
        cJSON_AddNumberToObject(answer, "battery", power_battery_pct(power_battery_mv()));
    }
    if (step == SCANNED) add_networks(answer);
    char *text = cJSON_PrintUnformatted(answer);
    cJSON_Delete(answer);
    if (!text) return ESP_ERR_NO_MEM;
    *out = (uint8_t *)text;   // protocomm frees it
    *out_len = (ssize_t)strlen(text);
    if (step == DONE) s.told_done = true;
    if (step == SCANNED) s.told_networks = true;
    return ESP_OK;
}

static void on_link(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg; (void)base; (void)data;
    s.connected = id == PROTOCOMM_TRANSPORT_BLE_CONNECTED;
    s.last_activity = esp_timer_get_time();
}

static void do_scan(void) {
    size_t count = 0;
    esp_err_t err = setup_wifi_scan(s.networks, WIFI_SCAN_MAX_NETWORKS, &count, cancelled);
    s.network_count = err == ESP_OK ? count : 0;
    ESP_LOGI(TAG, "scan: %u networks (%s)", (unsigned)count, esp_err_to_name(err));
    set_step(err == ESP_OK ? SCANNED : FAILED, err == ESP_OK ? NULL : "scan");
}

static bool do_join(void) {
    // Nothing is saved until the network and the app have both answered, so a typo costs nothing.
    esp_err_t err = setup_wifi_connect(s.ssid, s.password, cancelled);
    if (err != ESP_OK) set_step(FAILED, setup_wifi_failure());
    else {
        set_step(REACHING, NULL);
        if (!app_link_reachable(s.server)) set_step(FAILED, "app");
        else {
            err = config_save_setup(s.ssid, s.password, s.server);
            set_step(err == ESP_OK ? DONE : FAILED, err == ESP_OK ? NULL : "memory");
        }
    }
    memset(s.password, 0, sizeof s.password);
    ESP_LOGI(TAG, "join: %s%s%s", STEP_NAMES[s.step], s.error ? ", " : "", s.error ? s.error : "");
    return s.step == DONE;
}

static esp_err_t start_bluetooth(protocomm_t **out, const char *code, protocomm_security_t *security,
                                 protocomm_security2_params_t *params, setup_secret_t *secret) {
    esp_err_t err = setup_code_secret(code, secret);
    if (err != ESP_OK) return err;
    params->salt = (const char *)secret->salt;
    params->salt_len = sizeof secret->salt;
    params->verifier = (const char *)secret->verifier;
    params->verifier_len = (uint16_t)secret->verifier_len;
    setup_guard(security, &s.wrong, SETUP_MAX_WRONG_CODES);

    protocomm_t *pc = protocomm_new();
    if (!pc) return ESP_ERR_NO_MEM;
    *out = pc;
    static protocomm_ble_name_uuid_t lookup[] = {{"session", 0xe101}, {"studio", 0xe102}};
    protocomm_ble_config_t config = {.nu_lookup = lookup, .nu_lookup_count = 2};
    memcpy(config.service_uuid, SERVICE_UUID, sizeof SERVICE_UUID);
    char name[16];
    screen_frame_name(name);
    strlcpy(config.device_name, name, sizeof config.device_name);
    err = protocomm_ble_start(pc, &config);
    if (err == ESP_OK) err = protocomm_set_security(pc, "session", security, params);
    if (err == ESP_OK) err = protocomm_add_endpoint(pc, "studio", request, NULL);
    return err;
}

setup_result_t setup_run(const char code[7], unsigned *wrong, bool tell_accepted) {
    static protocomm_security_t security;
    static protocomm_security2_params_t params;
    static setup_secret_t secret;
    memset(&s, 0, sizeof s);
    s.wrong = *wrong;
    s.last_activity = esp_timer_get_time();
    power_prepare_button();

    protocomm_t *pc = NULL;
    setup_result_t result = SETUP_CLOSED;
    esp_err_t err = esp_event_loop_create_default();
    if (err == ESP_OK) err = esp_event_handler_register(PROTOCOMM_TRANSPORT_BLE_EVENT, ESP_EVENT_ANY_ID, on_link, NULL);
    if (err == ESP_OK) err = start_bluetooth(&pc, code, &security, &params, &secret);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "could not start: %s", esp_err_to_name(err));
        goto stop;
    }
    ESP_LOGI(TAG, "waiting for the app");
    origin_start_was_good();
    int64_t done_at = 0;
    bool released = !power_button_held();
    for (unsigned tick = 0;; tick++) {
        vTaskDelay(pdMS_TO_TICKS(50));
        int64_t now = esp_timer_get_time();
        led_set(s.connected || tick % 40 == 0);   // a short blink every 2 s: waiting; steady: the app is here
        if (!power_button_held()) released = true;
        else if (released && !done_at) break;     // pressed: stop
        if (s.want_scan) { s.want_scan = false; do_scan(); s.last_activity = esp_timer_get_time(); }
        if (s.want_join) {
            s.want_join = false;
            if (do_join()) { done_at = esp_timer_get_time(); result = SETUP_SAVED; }
            s.last_activity = esp_timer_get_time();
        }
        // Only between two visits of the app: the panel and the radio are never on together.
        if (tell_accepted && s.told_networks && !s.connected && s.step == SCANNED) { result = SETUP_ACCEPTED; break; }
        // Give the app the time to hear that it worked.
        if (done_at && ((s.told_done && !s.connected) || now - done_at > 15 * 1000000LL)) break;
        if (!done_at && s.wrong >= SETUP_MAX_WRONG_CODES) {
            vTaskDelay(pdMS_TO_TICKS(500));       // let the last answer go out
            result = SETUP_NEW_CODE;
            break;
        }
        if (!done_at && now - s.last_activity > SETUP_TIMEOUT_S * 1000000LL) break;
    }
stop:
    led_set(false);
    *wrong = s.wrong;
    if (pc) {
        protocomm_ble_stop(pc);
        protocomm_delete(pc);
    }
    setup_wifi_stop();
    memset(&secret, 0, sizeof secret);
    memset(s.password, 0, sizeof s.password);
    ESP_LOGI(TAG, "closed (%d)", (int)result);
    return result;
}
