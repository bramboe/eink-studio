// origin.c - see origin.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "origin.h"
#include "config_store.h"

#include <string.h>
#include "esp_app_desc.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"

static const char *TAG = "origin";
#define BAD_STARTS_MAX 4

// The other program on the frame, unless that is a copy of this firmware or nothing at all.
static const esp_partition_t *original(void) {
    const esp_partition_t *other = esp_ota_get_next_update_partition(NULL);
    esp_app_desc_t desc;
    if (!other || esp_ota_get_partition_description(other, &desc) != ESP_OK) return NULL;
    if (!strncmp(desc.project_name, esp_app_get_description()->project_name, sizeof desc.project_name)) return NULL;
    return other;
}

bool origin_present(void) { return original() != NULL; }

void origin_restore(void) {
    const esp_partition_t *other = original();
    if (!other) return;
    esp_err_t err = esp_ota_set_boot_partition(other);   // checks the whole program first
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "the original program cannot start: %s", esp_err_to_name(err));
        return;
    }
    ESP_LOGW(TAG, "back to the original program");
    config_forget();
    esp_restart();
}

void origin_count_start(void) {
    if (config_get_starts() == STARTS_GOOD || !origin_present()) return;
    uint8_t starts = config_get_starts();
    if (starts >= BAD_STARTS_MAX) origin_restore();
    else config_set_starts(starts + 1);
}

void origin_forgive_start(void) {
    if (config_get_starts() != STARTS_GOOD) config_set_starts(0);
}

void origin_start_was_good(void) {
    if (!origin_present()) return;
    // The bootloader the frame was sold with gives a new program one start. Without this, the next restart or
    // wake-up brings the original program back.
    esp_err_t err = esp_ota_mark_app_valid_cancel_rollback();
    if (err != ESP_OK) ESP_LOGE(TAG, "not approved, the original program will return: %s", esp_err_to_name(err));
    config_set_starts(STARTS_GOOD);
}
