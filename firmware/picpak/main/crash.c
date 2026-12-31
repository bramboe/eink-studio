// crash.c - see crash.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "crash.h"

#include <stdlib.h>
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_timer.h"

static const char *TAG = "crash";
RTC_NOINIT_ATTR static crash_memory_t s_memory;
static esp_timer_handle_t s_limit;

static crash_t kind(esp_reset_reason_t reason) {
    switch (reason) {
    case ESP_RST_PANIC: return CRASH_PANIC;
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return CRASH_WATCHDOG;
    case ESP_RST_BROWNOUT: return CRASH_POWER;
    default: return CRASH_NONE;
    }
}

void crash_begin(esp_reset_reason_t reason) {
    crash_started(&s_memory, kind(reason));
    if (kind(reason) != CRASH_NONE)
        ESP_LOGW(TAG, "restarted: %s, during: %s, %u in a row", crash_why(&s_memory), crash_during(&s_memory),
                 (unsigned)s_memory.in_a_row);
}

void crash_doing(doing_t what) { crash_now_doing(&s_memory, what); }

static void too_long(void *arg) {
    (void)arg;
    s_memory.stuck = 1;
    crash_now_doing(&s_memory, s_memory.doing);
    abort();   // not a tidy restart: whatever hangs could keep that from happening
}

void crash_limit(uint32_t seconds) {
    const esp_timer_create_args_t args = {.callback = too_long, .name = "awake"};
    if (!s_limit && esp_timer_create(&args, &s_limit) != ESP_OK) return;
    (void)esp_timer_stop(s_limit);   // not running is fine
    if (seconds) esp_timer_start_once(s_limit, seconds * 1000000ULL);
}

uint32_t crash_rest_s(void) { return crash_rest(&s_memory); }

void crash_ended_well(void) {
    s_memory.in_a_row = 0;
    crash_now_doing(&s_memory, DOING_START);
}

const crash_memory_t *crash_to_tell(void) { return s_memory.times ? &s_memory : NULL; }

void crash_told(void) {
    s_memory.times = 0;
    crash_now_doing(&s_memory, s_memory.doing);
}
