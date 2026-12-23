// updater.c - see updater.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "updater.h"
#include "defaults.h"
#include "origin.h"
#include "power.h"

#include <string.h>
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/sha256.h"

static const char *TAG = "update";

static const char *write_program(const update_offer_t *offer, esp_ota_handle_t ota, uint8_t *buffer,
                                 update_part_t get, void *with) {
    mbedtls_sha256_context sum;
    uint8_t got[32];
    mbedtls_sha256_init(&sum);
    const char *problem = mbedtls_sha256_starts(&sum, 0) ? "flash" : NULL;
    for (uint32_t done = 0; !problem && done < offer->size;) {
        uint32_t want = offer->size - done < UPDATE_PART ? offer->size - done : UPDATE_PART;
        int len = -1;
        for (int attempt = 0; attempt < 4 && len != (int)want; attempt++) {
            if (attempt) vTaskDelay(pdMS_TO_TICKS(1500 * attempt));
            len = get(with, done / UPDATE_PART, buffer, UPDATE_PART);
        }
        if (len != (int)want) problem = "download";
        else if (mbedtls_sha256_update(&sum, buffer, want) || esp_ota_write(ota, buffer, want) != ESP_OK) problem = "flash";
        done += want;
        vTaskDelay(1);
    }
    if (!problem && (mbedtls_sha256_finish(&sum, got) || memcmp(got, offer->sum, sizeof got))) problem = "damaged";
    mbedtls_sha256_free(&sum);
    return problem;
}

const char *updater_run(const update_offer_t *offer, uint8_t *buffer, update_part_t get, void *with) {
    if (!update_newer(offer->version, FW_VERSION)) return "version";
    if (!update_signed(offer, UPDATE_KEY)) return "signature";
    int mv = power_battery_mv();
    if (mv <= 0 || power_battery_pct(mv) < UPDATE_MIN_BATTERY) return "battery";
    const esp_partition_t *slot = esp_ota_get_next_update_partition(NULL);
    if (!slot || !offer->size || offer->size > slot->size) return "space";
    const char *problem = origin_put_aside();
    if (problem) return problem;

    ESP_LOGI(TAG, "%s -> %s, %lu bytes", FW_VERSION, offer->version, (unsigned long)offer->size);
    esp_ota_handle_t ota;
    if (esp_ota_begin(slot, OTA_WITH_SEQUENTIAL_WRITES, &ota) != ESP_OK) return "flash";
    problem = write_program(offer, ota, buffer, get, with);
    if (problem) {
        esp_ota_abort(ota);
        return problem;
    }
    if (esp_ota_end(ota) != ESP_OK) return "damaged";
    if (esp_ota_set_boot_partition(slot) != ESP_OK) return "flash";
    esp_restart();
}

bool updater_on_trial(void) {
    esp_ota_img_states_t state;
    return esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
           state == ESP_OTA_IMG_PENDING_VERIFY;
}

void updater_approve(void) {
    esp_err_t err = esp_ota_mark_app_valid_cancel_rollback();
    ESP_LOGI(TAG, "this version works: %s", esp_err_to_name(err));
}

void updater_go_back(void) {
    ESP_LOGW(TAG, "this version does not reach the app, going back");
    esp_ota_mark_app_invalid_rollback_and_reboot();
}
