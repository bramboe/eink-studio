// power.c — battery ADC, deep sleep, boot button window.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
#include "power.h"
#include "board.h"
#include "defaults.h"
#include "battpct.h"
#include "button_watch.h"
#include "led.h"
#include "motion.h"
#include "slow_clock.h"

#include <stdlib.h>   // qsort
#include "driver/gpio.h"
#include "driver/usb_serial_jtag.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_attr.h"
#include "esp_private/esp_clk.h"
#include "esp_rom_sys.h"
#include "esp_sleep.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "soc/rtc.h"

static const char *TAG = "pwr";

static int cmp_int(const void *a, const void *b) {
    return (*(const int *)a) - (*(const int *)b);
}

// Read a pin of ADC1, curve-fitting calibrated, median of samples for robustness.
static int read_pin_mv(adc_channel_t channel) {
    adc_oneshot_unit_handle_t adc = NULL;
    adc_oneshot_unit_init_cfg_t ucfg = { .unit_id = ADC_UNIT_1 };
    if (adc_oneshot_new_unit(&ucfg, &adc) != ESP_OK) return -1;   // failure sentinel (0 would read as a flat cell)
    adc_oneshot_chan_cfg_t ccfg = { .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT };
    if (adc_oneshot_config_channel(adc, channel, &ccfg) != ESP_OK) {
        adc_oneshot_del_unit(adc);
        return -1;
    }

    enum { N = 20 };
    int s[N], got = 0;
    for (int i = 0; i < N; i++) {
        int r;
        if (adc_oneshot_read(adc, channel, &r) == ESP_OK) s[got++] = r;
    }
    if (!got) { adc_oneshot_del_unit(adc); return -1; }
    qsort(s, got, sizeof(int), cmp_int);
    int raw_med = s[got / 2];

    // Curve-fitting calibration corrects the C3 ADC's nonlinearity -> accurate pin mV.
    int pin_mv = 0;
    adc_cali_handle_t cali = NULL;
    adc_cali_curve_fitting_config_t calcfg = {
        .unit_id  = ADC_UNIT_1,
        .chan     = channel,
        .atten    = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    if (adc_cali_create_scheme_curve_fitting(&calcfg, &cali) == ESP_OK) {
        esp_err_t err = adc_cali_raw_to_voltage(cali, raw_med, &pin_mv);
        adc_cali_delete_scheme_curve_fitting(cali);
        if (err != ESP_OK) {
            adc_oneshot_del_unit(adc);
            return -1;
        }
    } else {
        pin_mv = (int)((raw_med / 4095.0f) * 3100.0f);   // fallback: crude linear
    }
    adc_oneshot_del_unit(adc);

    return pin_mv;
}

// The battery is on GPIO2, behind the board's resistor divider.
static int power_read_mv(void) {
    int pin_mv = read_pin_mv(BATT_ADC_CHANNEL);
    if (pin_mv < 0) return -1;
    int mv = (int)(pin_mv * BATT_DIVIDER);
    ESP_LOGI(TAG, "battery: pin_mv=%d -> mv=%d (BATT_DIVIDER=%.3f)", pin_mv, mv, (double)BATT_DIVIDER);
    return mv;
}

static spare_pin_t s_spare[SPARE_PINS];
static bool s_spare_known;

static void listen_to(int pin, gpio_mode_t mode, bool up, bool down) {
    const gpio_config_t as = {.pin_bit_mask = 1ULL << pin, .mode = mode, .pull_up_en = up, .pull_down_en = down};
    gpio_config(&as);
    esp_rom_delay_us(2000);
}

// The chip's own weak pulls tell a pin that something holds from one that hangs loose. Nothing is ever driven.
static void read_spare_pins(void) {
    for (int pin = 0; pin < SPARE_PINS; pin++) {
        listen_to(pin, GPIO_MODE_INPUT, false, true);
        int level = gpio_get_level(pin);
        listen_to(pin, GPIO_MODE_INPUT, true, false);
        level |= gpio_get_level(pin) << 1;
        listen_to(pin, GPIO_MODE_DISABLE, false, false);
        s_spare[pin] = (spare_pin_t){read_pin_mv((adc_channel_t)pin), level};
        listen_to(pin, GPIO_MODE_DISABLE, false, false);
    }
    s_spare_known = true;
}
const spare_pin_t *power_spare_pins(void) { return s_spare_known ? s_spare : NULL; }

static int s_batt_mv = -1;   // cached reading; <0 = not yet measured this boot (or read failed -> retry)

// Measure once and cache — call early (before WiFi/EPD load the rail) for an accurate value.
void power_measure_battery(void) {
    s_batt_mv = power_read_mv();
    read_spare_pins();
}

int power_battery_mv(void) {
    if (s_batt_mv < 0) {
        s_batt_mv = power_read_mv();
        power_prepare_button();
    }
    return s_batt_mv;
}

// mV -> % via the PhotoPainter Li-Po discharge curve (see battpct.h).
int power_battery_pct(int mv) { return battpct(mv); }

void power_prepare_button(void) {
    const gpio_config_t button = {
        .pin_bit_mask = 1ULL << PIN_BTN,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&button);
}

bool power_button_held(void) {
    return gpio_get_level(PIN_BTN) == 0;   // active-low
}

static bool pressed_again(void) {
    btn_again_t button = {0};
    const int step = pdTICKS_TO_MS(1) > 10 ? pdTICKS_TO_MS(1) : 10;
    for (int waited = 0; waited < BTN_AGAIN_MS; waited += step) {
        vTaskDelay(pdMS_TO_TICKS(step));
        if (!button_again(&button, power_button_held(), (uint16_t)step)) continue;
        return true;
    }
    return false;
}

// Show that the second press was seen. The battery is measured on the same pin next, so the button has to be up again.
static btn_gesture_t double_press(void) {
    ESP_LOGI(TAG, "pressed again: a double press");
    led_set(true);
    int held = 0;
    do {
        vTaskDelay(pdMS_TO_TICKS(100));
        held += 100;
    } while (power_button_held() && held < 3000);
    led_set(false);
    return BTN_GESTURE_DOUBLE;
}

static bool s_locked;
void power_lock_button(bool locked) { s_locked = locked; }

static btn_gesture_t first_press(bool has_original, bool pressed_before) {
    power_prepare_button();
    // A quick tap is over before the frame has started: the wake-up itself tells it was pressed.
    if (!power_button_held()) return pressed_before ? BTN_GESTURE_SINGLE : BTN_GESTURE_NONE;
    // The light tells how long it has been held: off, on (long press at 5 s), blinking fast (setup at 10 s),
    // and on again where the original program can come back (20 s).
    const int longest = (has_original ? BTN_ORIGINAL_HOLD_MS : BTN_SETUP_HOLD_MS) + 3000;
    int waited = 0;
    int64_t started = esp_timer_get_time();
    while (power_button_held()) {
        vTaskDelay(pdMS_TO_TICKS(100));
        waited = (int)((esp_timer_get_time() - started) / 1000);
        if (waited >= longest) break;   // clearly meant, or a stuck button
        if (s_locked && !usb_serial_jtag_is_connected()) led_set(false);
        else if (has_original && waited >= BTN_ORIGINAL_HOLD_MS) led_set(true);
        else if (waited >= BTN_SETUP_HOLD_MS) led_set((waited / 100) % 2 == 0);
        else led_set(waited >= BTN_LONG_HOLD_MS);
    }
    led_set(false);
    btn_gesture_t gesture = button_release_gesture((uint32_t)waited, has_original);
    ESP_LOGI(TAG, "button held %d ms -> gesture %d", waited, (int)gesture);
    return gesture;
}

static btn_gesture_t whole_press(bool has_original, bool may_double, bool pressed_before) {
    btn_gesture_t gesture = first_press(has_original, pressed_before);
    return gesture == BTN_GESTURE_SINGLE && may_double && pressed_again() ? double_press() : gesture;
}

btn_gesture_t power_press_now(bool has_original, bool may_double) {
    return whole_press(has_original, may_double, true);
}

bool power_woken_by_motion(void) {
    uint64_t pins = esp_sleep_get_gpio_wakeup_status();
    return (pins & (1ULL << PIN_MOTION_INT)) && !(pins & (1ULL << PIN_BTN));
}

bool power_woken_by_timer(void) { return esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_TIMER; }

btn_gesture_t power_boot_gesture(bool has_original, bool may_double) {
    bool again_since;
    btn_early_t early = button_watch_result(&again_since);   // before the pin is set up again, which forgets it
    if (early == BTN_EARLY_MOVED) {
        power_prepare_button();
        if (!again_since && !power_button_held()) return BTN_GESTURE_MOVED;
        return whole_press(has_original, may_double, true);   // pressed while the frame was starting
    }
    if (may_double && early != BTN_EARLY_NOTHING) {
        power_prepare_button();
        if (early == BTN_EARLY_TWICE || again_since || power_button_held()) return double_press();
    }
    return whole_press(has_original, may_double, esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO);
}

static bool s_watch, s_motion;
RTC_DATA_ATTR static bool s_motion_on;
RTC_DATA_ATTR static uint32_t s_asleep_s;   // on the clock that goes on while the frame sleeps
void power_watch_button(bool watch) { s_watch = watch; }
void power_watch_motion(bool watch) { s_motion = watch; }

RTC_DATA_ATTR static slow_clock_t s_clock;
_Static_assert(SLOW_CLOCK_BITS == RTC_CLK_CAL_FRACT, "the length of a count has another scale");
uint32_t power_clock_s(void) {
    return (uint32_t)(slow_clock_us(&s_clock, rtc_time_get(), esp_clk_slowclk_cal_get()) / 1000000ULL);
}
uint32_t power_slept_s(void) {
    uint32_t awake = (uint32_t)(esp_timer_get_time() / 1000000), now = power_clock_s();
    return s_asleep_s && now > s_asleep_s + awake ? now - s_asleep_s - awake : 0;
}

static void enter_deep_sleep(uint32_t seconds) {
    // Zero: only the button wakes the frame.
    if (seconds > SLEEP_INTERVAL_MAX_S) seconds = SLEEP_INTERVAL_MAX_S;

    // The wake button (GPIO2) is shared with the battery ADC. A battery read
    // leaves the pin in analog mode, and a held/bouncing press would immediately
    // re-trigger the active-low wake. Restore a clean pulled-up digital input and
    // wait (bounded) for the button to be released before arming the wake source.
    gpio_reset_pin(PIN_BTN);
    gpio_set_direction(PIN_BTN, GPIO_MODE_INPUT);
    gpio_set_pull_mode(PIN_BTN, GPIO_PULLUP_ONLY);
    for (int waited = 0; gpio_get_level(PIN_BTN) == 0 && waited < 3000; waited += 50) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }

    uint64_t timer_us = (uint64_t)seconds * 1000000ULL;
    ESP_LOGI(TAG, "deep sleep %.3f s (button wake armed)", (double)timer_us / 1000000.0);
    esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
    // The watch at the wake-up tells a press from moving, so without it the sensor stays off.
    bool motion = s_motion && motion_arm();
    if (!motion && s_motion_on) motion_off();
    s_motion_on = motion;
    if (timer_us) esp_sleep_enable_timer_wakeup(timer_us);
    esp_deep_sleep_enable_gpio_wakeup(1ULL << PIN_BTN, ESP_GPIO_WAKEUP_GPIO_LOW);
    if ((s_watch || motion) && button_watch_arm(s_watch) && motion)
        esp_deep_sleep_enable_gpio_wakeup(1ULL << PIN_MOTION_INT, ESP_GPIO_WAKEUP_GPIO_HIGH);
    s_asleep_s = power_clock_s();
    esp_deep_sleep_start();
}

void power_sleep_until_button(void) { enter_deep_sleep(0); }
void power_deep_sleep(uint32_t seconds) {
    if (seconds < SLEEP_INTERVAL_MIN_S) seconds = SLEEP_INTERVAL_MIN_S;
    enter_deep_sleep(seconds);
}

void power_nap(void) { enter_deep_sleep(NAP_S); }
