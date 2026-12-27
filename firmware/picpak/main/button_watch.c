// button_watch.c - see button_watch.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// After the button wakes the chip, the bootloader checks the whole program before it starts it. A quick second press
// is over by then. So a small piece of code watches first, and leaves the pin remembering any press after it.
//
// That code runs before everything else: it may only touch registers and RTC memory, and call nothing in flash. If it
// ever hung, the watchdog would reset the chip, and after a reset it does not run: the frame then starts as usual.
//
// The chip keeps the address of that code, also when another program is put on the frame, which would then wake up in
// the middle of something else. So the address is wiped as soon as it was used, and at every start.
#include "button_watch.h"
#include "board.h"

#include "esp_attr.h"
#include "esp32c3/rom/rtc.h"
#include "esp_private/esp_clk.h"
#include "esp_sleep.h"
#include "hal/rtc_cntl_ll.h"
#include "soc/gpio_reg.h"
#include "soc/io_mux_reg.h"
#include "soc/rtc.h"
#include "soc/rtc_cntl_reg.h"
#include "soc/timer_group_reg.h"

#define BUTTON_BIT  (1u << PIN_BTN)
#define FALLING     2u            // the pin is low while the button is down
#define WDT_KEY     0x50D83AA1u
#define LOOPS_MAX   3000000u      // a clock that stands still must not keep the frame from starting

_Static_assert(PIN_BTN == 2, "GPIO_PIN2_REG is the button's");

RTC_DATA_ATTR static uint32_t s_ticks_per_ms;
RTC_DATA_ATTR static uint32_t s_seen;
RTC_DATA_ATTR static bool s_second;   // a second press matters

__attribute__((always_inline)) static inline void feed(uint32_t protect, uint32_t dog, uint32_t value) {
    uint32_t was = REG_READ(protect);
    REG_WRITE(protect, WDT_KEY);
    REG_WRITE(dog, value);
    REG_WRITE(protect, was);
}

static void RTC_IRAM_ATTR watch(void) {
    REG_WRITE(RTC_ENTRY_ADDR_REG, 0);
    s_seen = BTN_EARLY_NOTHING;
    if (!(rtc_cntl_ll_get_wakeup_cause() & RTC_GPIO_TRIG_EN)) return;   // the timer: nobody is there
    uint32_t pins = rtc_cntl_ll_gpio_get_wakeup_status();
    bool moved = (pins & (1u << PIN_MOTION_INT)) && !(pins & BUTTON_BIT);
    if (!moved && !s_second) return;
    REG_SET_BIT(IO_MUX_GPIO2_REG, FUN_IE);
    btn_watch_t state;
    state.moved = moved;
    state.button.released = false;
    state.button.steady_ms = 0;
    state.waited_ms = 0;
    btn_early_t seen = BTN_EARLY_BUSY;
    uint32_t last = (uint32_t)rtc_cntl_ll_get_rtc_time();
    for (uint32_t loops = 0; seen == BTN_EARLY_BUSY && loops < LOOPS_MAX; loops++) {
        if ((uint32_t)rtc_cntl_ll_get_rtc_time() - last < s_ticks_per_ms) continue;
        last += s_ticks_per_ms;
        feed(RTC_CNTL_WDTWPROTECT_REG, RTC_CNTL_WDTFEED_REG, RTC_CNTL_WDT_FEED);
        feed(TIMG_WDTWPROTECT_REG(0), TIMG_WDTFEED_REG(0), 1);
        seen = button_early(&state, !(REG_READ(GPIO_IN_REG) & BUTTON_BIT));
    }
    if (seen == BTN_EARLY_BUSY) return;
    s_seen = seen;
    if (seen != BTN_EARLY_ONCE && seen != BTN_EARLY_MOVED) return;
    // The contact is steady by now, so the next time the pin goes low is a new press.
    REG_SET_FIELD(GPIO_PIN2_REG, GPIO_PIN2_INT_TYPE, FALLING);
    REG_WRITE(GPIO_STATUS_W1TC_REG, BUTTON_BIT);
}

bool button_watch_arm(bool second) {
    uint32_t us_per_tick = esp_clk_slowclk_cal_get();   // with 19 bits behind the point
    s_ticks_per_ms = us_per_tick ? (uint32_t)((1000ULL << 19) / us_per_tick) : 0;
    if (s_ticks_per_ms < 20 || s_ticks_per_ms > 1000) return false;   // not a clock this can count on
    s_second = second;
    esp_set_deep_sleep_wake_stub(watch);
    return true;
}

btn_early_t button_watch_result(bool *again_since) {
    btn_early_t seen = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO ? (btn_early_t)s_seen : BTN_EARLY_NOTHING;
    s_seen = BTN_EARLY_NOTHING;
    esp_set_deep_sleep_wake_stub(NULL);
    *again_since = (seen == BTN_EARLY_ONCE || seen == BTN_EARLY_MOVED) && (REG_READ(GPIO_STATUS_REG) & BUTTON_BIT);
    return seen;
}
