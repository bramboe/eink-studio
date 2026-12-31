// ahead.c - see ahead.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "ahead.h"
#include "board.h"
#include "config_store.h"
#include "own_image.h"
#include "photo16.h"
#include "power.h"

#include "esp_attr.h"
#include "esp_log.h"
#include "esp_timer.h"

RTC_DATA_ATTR static plan_t s_plan;
RTC_DATA_ATTR static bool s_whole;   // nothing was cut off

bool ahead_has(const char *name) { return s_whole && s_plan.name[0] && !strcmp(name, s_plan.name); }

void ahead_forget(void) {
    memset(&s_plan, 0, sizeof s_plan);
    s_whole = false;
}

static char s_on_panel[CONFIG_ETAG_MAX];   // it comes back after the charger, so that one stays too

static bool needed(const char *tag) {
    char etag[PLAN_ETAG];
    if (!strcmp(s_on_panel, tag)) return true;
    for (uint8_t i = 0; i < s_plan.count; i++) {
        plan_etag(s_plan.turns[i].image, etag);
        if (!strcmp(etag, tag)) return true;
    }
    return false;
}

void ahead_take(const char *name, const uint8_t *data, size_t len, uint32_t fetch_ms, ahead_get_t get, void *with) {
    int64_t until = esp_timer_get_time() + fetch_ms * 1000LL;
    if (!plan_read(&s_plan, name, data, len, power_clock_s())) {
        ahead_forget();
        return;
    }
    s_whole = true;
    uint8_t fetched = 0;
    config_get_etag(s_on_panel);
    own_shelf_t *shelf = own_shelf_open();
    for (uint8_t i = 0; i < s_plan.count; i++) {
        char etag[PLAN_ETAG], image[2 * PLAN_IMAGE + 1];
        plan_etag(s_plan.turns[i].image, etag);
        if (own_shelf_has(shelf, etag)) continue;
        memcpy(image, etag + 1, sizeof image - 1);
        image[sizeof image - 1] = '\0';
        bool there = esp_timer_get_time() < until &&
                     own_shelf_room(shelf, s_plan.turns[i].photo ? PHOTO16_BYTES : EPD_FB_BYTES, needed) &&
                     get(with, image, own_shelf_add, shelf) && own_shelf_keep(shelf, etag);
        if (!there) {
            plan_cut(&s_plan, i);
            s_whole = false;
        } else fetched++;
    }
    own_shelf_close(shelf);
    ESP_LOGI("ahead", "%u turns ahead, %u images fetched%s", s_plan.count, fetched, s_whole ? "" : ", more next time");
}

const char *ahead_told(char out[PLAN_NAME + 4]) {
    out[0] = '\0';
    if (s_plan.name[0] && s_plan.count) snprintf(out, PLAN_NAME + 4, "%s:%u", s_plan.name, s_plan.count);
    return out;
}

uint32_t ahead_wait(void) { return plan_wait(&s_plan, power_clock_s()); }

void ahead_passed(uint32_t until_s) { plan_due(&s_plan, until_s); }

bool ahead_due(char etag[PLAN_ETAG]) {
    const plan_turn_t *turn = plan_due(&s_plan, power_clock_s() + plan_early(power_slept_s()));
    if (turn) plan_etag(turn->image, etag);
    return turn != NULL;
}
