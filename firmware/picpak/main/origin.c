// origin.c - see origin.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "origin.h"
#include "config_store.h"
#include "led.h"
#include "own_image.h"
#include "vault.h"

#include <string.h>
#include "esp_app_desc.h"
#include "esp_flash_partitions.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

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

// ---- the copy in the photo storage of the original program ----
#define VAULT_END 0x1000000u   // the end of the memory this chip can reach
typedef struct { const esp_partition_t *in; uint32_t start; } place_t;

static int flash_read(void *at, uint32_t from, void *data, size_t size) {
    const place_t *p = at;
    return esp_partition_read(p->in, p->start + from, data, size);
}
static int flash_write(void *at, uint32_t to, const void *data, size_t size) {
    const place_t *p = at;
    return esp_partition_write(p->in, p->start + to, data, size);
}
static int flash_erase(void *at, uint32_t from, size_t size) {
    const place_t *p = at;
    vTaskDelay(1);
    return esp_partition_erase_range(p->in, p->start + from, size);
}

// Only on a frame that still has the memory layout it was sold with.
const esp_partition_t *origin_photos(uint32_t *vault_start) {
    const esp_partition_t *slot = esp_ota_get_next_update_partition(NULL);
    const esp_partition_t *photos = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "storage");
    if (!slot || !photos) return NULL;
    uint32_t start = VAULT_END - VAULT_HEAD - slot->size;
    if (start < photos->address || photos->address + photos->size < VAULT_END) return NULL;
    *vault_start = start - photos->address;
    return photos;
}

static bool find_vault(vault_flash_t *vault, place_t *place) {
    uint32_t start;
    const esp_partition_t *photos = origin_photos(&start);
    if (!photos) return false;
    *place = (place_t){photos, start};
    *vault = (vault_flash_t){flash_read, flash_write, flash_erase, place};
    return true;
}

static bool put_aside(void) {
    vault_flash_t vault;
    place_t place;
    return find_vault(&vault, &place) && vault_holds(&vault, NULL);
}

bool origin_present(void) {
    static int8_t present = -1;   // asked often, and it does not change while the frame is awake
    if (present < 0) present = original() || put_aside();
    return present;
}

const char *origin_put_aside(void) {
    const esp_partition_t *other = original();
    if (!other) return NULL;      // already done, or there never was one
    vault_flash_t vault;
    place_t to, from = {other, 0};
    vault_flash_t slot = {flash_read, NULL, NULL, &from};
    if (!find_vault(&vault, &to)) return "space";
    ESP_LOGI(TAG, "keeping the original program at the end of the memory");
    vault_result_t result = vault_store(&vault, &slot, other->size);
    return result == VAULT_OK ? NULL : result == VAULT_OCCUPIED ? "photos" : "flash";
}

// Bring the copy back into a program slot. The copy only goes once the slot holds a complete program again.
static const esp_partition_t *take_back(void) {
    static uint8_t part[4096];
    const esp_partition_t *slot = esp_ota_get_next_update_partition(NULL);
    vault_flash_t vault;
    place_t place;
    uint32_t size;
    if (!find_vault(&vault, &place) || !vault_holds(&vault, &size) || size > slot->size || !vault_intact(&vault)) return NULL;
    led_set(true);   // this takes a while
    esp_ota_mark_app_valid_cancel_rollback();   // during a trial nothing may be written
    esp_ota_handle_t ota;
    esp_err_t err = esp_ota_begin(slot, OTA_WITH_SEQUENTIAL_WRITES, &ota);
    if (err != ESP_OK) return NULL;
    for (uint32_t done = 0; err == ESP_OK && done < size; done += sizeof part) {
        err = vault.read(vault.at, VAULT_HEAD + done, part, sizeof part);
        if (err == ESP_OK) err = esp_ota_write(ota, part, sizeof part);
    }
    if (err != ESP_OK) esp_ota_abort(ota);
    else err = esp_ota_end(ota);
    if (err != ESP_OK || !original()) return NULL;
    if (!vault_empty(&vault, size)) ESP_LOGW(TAG, "the copy could not be removed");
    return slot;
}

// The original program is known to work, so it does not get a trial start like an update.
static void trust_next_start(void) {
    const esp_partition_t *data = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_OTA, NULL);
    esp_ota_select_entry_t entry[2];
    if (!data) return;
    for (int i = 0; i < 2; i++)
        if (esp_partition_read(data, i * data->erase_size, &entry[i], sizeof entry[i]) != ESP_OK) return;
    int next = entry[1].ota_seq != UINT32_MAX && (entry[0].ota_seq == UINT32_MAX || entry[1].ota_seq > entry[0].ota_seq);
    if (entry[next].ota_state != ESP_OTA_IMG_NEW) return;
    entry[next].ota_state = ESP_OTA_IMG_VALID;   // its checksum only covers the number
    if (esp_partition_erase_range(data, next * data->erase_size, data->erase_size) == ESP_OK)
        esp_partition_write(data, next * data->erase_size, &entry[next], sizeof entry[next]);
}

void origin_restore(void) {
    const esp_partition_t *other = original();
    if (!other) other = take_back();
    if (!other) return;
    esp_err_t err = esp_ota_set_boot_partition(other);   // checks the whole program first
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "the original program cannot start: %s", esp_err_to_name(err));
        return;
    }
    ESP_LOGW(TAG, "back to the original program");
    trust_next_start();
    own_image_forget();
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
