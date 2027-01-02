// main.c - one wake of an E-Ink Studio frame: listen to the button, visit the app, show what is new, sleep.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
// The hardware side (panel, battery, power, Wi-Fi) is based on work by varanu5 <https://github.com/varanu5>.
//
// The radios and the panel never run at the same time: together they pull the battery below what the board needs.
#include "ahead.h"
#include "app_link.h"
#include "away.h"
#include "button_event.h"
#include "charge.h"
#include "child_lock.h"
#include "config_store.h"
#include "crash.h"
#include "defaults.h"
#include "framebuf.h"
#include "knock.h"
#include "led.h"
#include "link_plan.h"
#include "lowbatt.h"
#include "motion.h"
#include "move_budget.h"
#include "origin.h"
#include "picture.h"
#include "power.h"
#include "screens.h"
#include "setup.h"
#include "updater.h"
#include "wifi_manager.h"

#include <stdio.h>
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "frame";

// Kept while the frame sleeps, empty after any other start.
RTC_DATA_ATTR static uint32_t s_press_number;
RTC_DATA_ATTR static uint8_t s_failed_visits, s_unknown_visits;
RTC_DATA_ATTR static char s_setup_code[7];
RTC_DATA_ATTR static unsigned s_wrong_codes;
RTC_DATA_ATTR static bool s_update_next, s_code_accepted, s_update_without_wifi;
RTC_DATA_ATTR static uint8_t s_wifi_misses, s_bluetooth_misses;
RTC_DATA_ATTR static uint32_t s_wakes;
RTC_DATA_ATTR static bool s_computer_seen;   // its screen was shown, and the cable has not been out since
RTC_DATA_ATTR static move_budget_t s_moving;
RTC_DATA_ATTR static knock_budget_t s_knocks;
RTC_DATA_ATTR static child_lock_t s_lock;
RTC_DATA_ATTR static uint32_t s_visit_due_s;     // when the app expects the frame, on the clock that goes on in sleep
RTC_DATA_ATTR static bool s_short_sleep;         // it only sleeps until something else than the visit
RTC_DATA_ATTR static charge_t s_charge;
RTC_DATA_ATTR static bool s_charge_shown, s_charge_dismissed;   // its screen is on the panel; not again until the cable was out
RTC_DATA_ATTR static char s_behind[CONFIG_ETAG_MAX];            // the image kept for after it
// Survives the restart that ends the setup.
#define JUST_SET_UP 0x53545544u
RTC_NOINIT_ATTR static uint32_t s_just_set_up;

// Paint the image from the frame's own memory that is ready in picture.h. It gets a mark when the app has been out of
// reach for a day. False: the frame no longer counts on having it, so the app sends it again.
static bool paint_kept(const char *etag) {
    bool mark = away_long(s_lock.alone_s, power_clock_s()) && !picture_is_photo();
    if (mark) away_mark(framebuf());
    if (config_set_splash(SPLASH_UNKNOWN) != ESP_OK || picture_show() != ESP_OK) return false;
    return config_image_painted(etag, mark) == ESP_OK;
}

static void new_code(void) {
    snprintf(s_setup_code, sizeof s_setup_code, "%06lu", (unsigned long)(esp_random() % 1000000));
    s_wrong_codes = 0;
}

static void __attribute__((noreturn)) run_setup(void) {
    crash_limit(0);   // it has limits of its own
    crash_doing(DOING_SETUP);
    for (;;) {
        // The code on the panel stays good through a nap, so waking up to go on does not redraw it.
        if (s_code_accepted) {
            s_code_accepted = false;
            if (screen_show_accepted(s_setup_code) != ESP_OK) break;
        }
        bool accepted = config_get_splash() == SPLASH_ACCEPTED;
        if (!s_setup_code[0] || s_wrong_codes >= SETUP_MAX_WRONG_CODES ||
            (!accepted && config_get_splash() != SPLASH_SETUP)) {
            accepted = false;
            new_code();
            if (screen_show_setup(s_setup_code) != ESP_OK) break;   // nobody can read the code
        }
        setup_result_t result = setup_run(s_setup_code, &s_wrong_codes, !accepted);
        if (result == SETUP_ACCEPTED) {
            s_code_accepted = true;
            power_nap();
        }
        if (result == SETUP_NEW_CODE) esp_restart();   // a clean start; it comes back here if still not set up
        if (result == SETUP_SAVED) {
            s_just_set_up = JUST_SET_UP;
            esp_restart();
        }
        break;
    }
    if (config_is_set_up()) esp_restart();   // cancelled a change: carry on as before
    crash_ended_well();
    power_sleep_until_button();
    for (;;) vTaskDelay(portMAX_DELAY);
}

static void battery_gate(btn_gesture_t gesture) {
    // A long press tries once more, also when the frame believes it is empty.
    lowbatt_action_t state = lowbatt_gate(power_battery_mv(), gesture == BTN_GESTURE_LONG);
    if (state == LOWBATT_NORMAL) return;
    ESP_LOGW(TAG, "battery empty (%d mV)", power_battery_mv());
    if (config_get_splash() != SPLASH_LOW_BATTERY) screen_show_battery();
    origin_forgive_start();   // empty is not broken
    power_deep_sleep(lowbatt_wake_s());
}

static link_result_t visit_wifi(press_t press, uint32_t *next_s, bool just_set_up, bool trial) {
    *next_s = 0;
    crash_doing(DOING_WIFI);
    vTaskDelay(pdMS_TO_TICKS(WIFI_SETTLE_MS));
    link_result_t result = wifi_start_sta() == ESP_OK ? app_link_visit(press, next_s) : LINK_FAILED;
    for (int again = 0; trial && result == LINK_FAILED && again < TRIAL_VISITS; again++) {
        vTaskDelay(pdMS_TO_TICKS(TRIAL_PAUSE_MS));   // the app may just be busy
        result = app_link_visit(press, next_s);
    }
    if (just_set_up) {
        // The app is asking for a name right now. Wait for it, so the first image follows at once.
        int64_t until = esp_timer_get_time() + FIRST_LINK_WAIT_S * 1000000LL;
        while (result == LINK_UNKNOWN && esp_timer_get_time() < until) {
            vTaskDelay(pdMS_TO_TICKS(FIRST_LINK_POLL_MS));
            result = app_link_visit(press, next_s);
        }
    }
    if (result != LINK_FAILED) wifi_worked();
    wifi_stop();
    return result;
}

static link_result_t visit_one(via_t via, press_t press, uint32_t *next_s, bool just_set_up, bool trial) {
    uint8_t *misses = via == VIA_WIFI ? &s_wifi_misses : &s_bluetooth_misses;
    link_result_t result;
    if (via == VIA_WIFI) result = visit_wifi(press, next_s, just_set_up, trial);
    else {
        vTaskDelay(pdMS_TO_TICKS(WIFI_SETTLE_MS));
        result = app_link_bluetooth(press, s_update_without_wifi ? "wifi" : NULL, next_s);
    }
    if (result != LINK_FAILED) { *misses = 0; s_update_without_wifi = false; }
    else if (*misses < PLAN_MISSES) (*misses)++;
    if (app_link_learned()) s_wifi_misses = 0;
    return result;
}

static link_result_t visit(press_t press, uint32_t *next_s, bool just_set_up, bool trial) {
    char id[CONFIG_ID_MAX], token[CONFIG_TOKEN_MAX];
    config_get_link(id, token);
    link_plan_t plan = link_plan(config_only_bluetooth(), just_set_up || trial || !token[0], s_wifi_misses,
                                 s_bluetooth_misses, s_wakes++);
    link_result_t result = visit_one(plan.first, press, next_s, just_set_up, trial);
    if (result == LINK_FAILED && plan.second != VIA_NONE)
        result = visit_one(plan.second, press, next_s, just_set_up, trial);
    child_lock_visited(&s_lock, result != LINK_FAILED, result != LINK_UNKNOWN && app_link_wants_lock(), power_clock_s());
    return result;
}

// Nothing else happens in this wake: no image, no panel.
static void __attribute__((noreturn)) update_wake(void) {
    uint32_t next_s = 0;
    s_update_next = false;
    crash_limit(AWAKE_UPDATE_S);
    crash_doing(DOING_WIFI);
    vTaskDelay(pdMS_TO_TICKS(WIFI_SETTLE_MS));
    if (wifi_start_sta() == ESP_OK) app_link_update(&next_s);
    else s_update_without_wifi = true;   // told at the next visit, or this would go on at every one
    wifi_stop();
    crash_ended_well();
    power_deep_sleep(next_s ? next_s : config_get_sleep_s());
    for (;;) vTaskDelay(portMAX_DELAY);
}

#define LOOK_MS 50
#define HEAR_MOST 128   // measurements in one go; there are about 42 in every look

// Someone moved the frame: maybe to put in a cable, or to tap it against another one. Watch for both as long as it
// moves, with the radio off.
static btn_gesture_t look_around(bool *computer, knocked_t *knocked) {
    static int16_t measured[HEAR_MOST][3];
    int64_t started = esp_timer_get_time(), moved = started;
    int steady = 0, ticks = 0;
    knock_t knock = {0};
    bool listens = app_link_wants_knocks() && knock_may_tell(&s_knocks, power_clock_s()) && motion_listen();
    app_link_moved();
    *computer = false;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(LOOK_MS));
        if (power_button_held()) return power_press_now(origin_present(), app_link_wants_double());
        steady = usb_serial_jtag_is_connected() ? steady + LOOK_MS : 0;
        if (steady >= COMPUTER_STEADY_MS) {
            *computer = !s_computer_seen;
            return BTN_GESTURE_NONE;
        }
        int64_t now = esp_timer_get_time();
        if (listens) {
            uint32_t now_ms = (uint32_t)(now / 1000);
            if (knock_feel(&knock, measured, motion_read(measured, HEAR_MOST), now_ms)) {
                *knocked = (knocked_t){knock.last_ms * 1000LL, knock.row_mg};
                led_ack();   // so whoever did it sees that it was felt
                break;
            }
            if (knock.moved) moved = now;
        } else if (++ticks % 5 == 0 && motion_felt()) moved = now;
        if (move_is_over((uint32_t)((now - started) / 1000), (uint32_t)((now - moved) / 1000))) break;
    }
    app_link_jolt(knock.jolt_mg);
    s_computer_seen = false;
    return BTN_GESTURE_NONE;
}

// Tell that a computer is there, then put the own image back. A press ends it early, but does nothing else unless it
// is held for the setup or the original program. False: the image is not kept here, so the app has to send it.
static bool show_computer(const char *etag, btn_gesture_t *gesture) {
    *gesture = BTN_GESTURE_NONE;
    s_computer_seen = true;
    crash_limit(AWAKE_LONG_S);
    led_ack();
    if (screen_show_computer(power_battery_pct(power_battery_mv())) != ESP_OK) return false;
    power_prepare_button();
    crash_doing(DOING_WAIT);
    for (int shown = 0, gone = 0; shown < COMPUTER_SCREEN_S * 1000; shown += LOOK_MS) {
        vTaskDelay(pdMS_TO_TICKS(LOOK_MS));
        if (power_button_held()) {
            *gesture = power_press_now(origin_present(), false);
            break;
        }
        gone = usb_serial_jtag_is_connected() ? 0 : gone + LOOK_MS;
        if (gone >= COMPUTER_GONE_MS) {
            s_computer_seen = false;
            break;
        }
    }
    if (*gesture == BTN_GESTURE_SETUP || *gesture == BTN_GESTURE_ORIGINAL) return false;
    return picture_load(etag) && paint_kept(etag);
}

// To the original program. Returns only when that failed.
static void go_back(void) {
    crash_limit(AWAKE_LONG_S);
    crash_doing(DOING_UPDATE);
    origin_restore();
}

static void obey_hold(btn_gesture_t gesture) {
    if (gesture == BTN_GESTURE_SETUP) s_charge_shown = false;
    if (gesture == BTN_GESTURE_ORIGINAL) go_back();
    if (gesture == BTN_GESTURE_SETUP) run_setup();
}

static void sleep_and_watch(uint32_t seconds) {
    power_watch_button(app_link_wants_double());
    uint32_t pause = move_pause_left(&s_moving, power_clock_s());
    power_watch_motion(!pause);
    uint32_t until = pause ? pause + 1 : seconds;
    bool follow = s_charge.phase == CHARGE_BUSY || s_charge_shown;
    if (follow && until > CHARGE_CHECK_S) until = CHARGE_CHECK_S;
    uint32_t turn = ahead_wait();
    if (turn && turn < until) until = turn;
    s_visit_due_s = power_clock_s() + seconds;
    s_short_sleep = until + SLEEP_INTERVAL_MIN_S < seconds;
    crash_ended_well();
    power_deep_sleep(s_short_sleep ? until : seconds);
}

// Sleep for what is left until the visit. Returns when that is due.
static void sleep_on(void) {
    uint32_t now = power_clock_s();
    if (s_visit_due_s > now + SLEEP_INTERVAL_MIN_S) sleep_and_watch(s_visit_due_s - now);
}

static charge_event_t measure_charge(bool moved) {
    power_measure_battery();
    power_prepare_button();
    bool computer = usb_serial_jtag_is_connected();
    charge_event_t event = charge_measure(&s_charge, power_battery_mv(), power_clock_s(), moved,
                                          power_slept_s() >= CHARGE_REST_S, computer);
    if (s_charge.phase == CHARGE_NO) s_charge_dismissed = false;
    app_link_charging(s_charge.phase == CHARGE_BUSY ? power_battery_pct(s_charge.rest_mv) : -1);
    return event;
}

static bool charge_screen_wanted(charge_event_t event) {
    return !s_charge_dismissed && (event == CHARGE_STARTED || event == CHARGE_DONE);
}

// The panel keeps this for as long as it lasts; `behind` is the image that comes after it.
static void show_charge(const char *behind) {
    if (!s_charge_shown) strlcpy(s_behind, behind, sizeof s_behind);
    s_charge_shown = true;
    esp_err_t err = s_charge.phase == CHARGE_FULL
        ? screen_show_charged((s_charge.took_s + 30) / 60)
        : screen_show_charging(power_battery_pct(s_charge.rest_mv));
    if (err != ESP_OK) s_charge_shown = false;   // the next visit brings the image back
}

static bool charge_screen_over(charge_event_t event) {
    if (!s_charge_shown) return false;
    if (event == CHARGE_GONE || s_charge.phase == CHARGE_NO) return true;
    return s_charge.phase == CHARGE_FULL && power_clock_s() - s_charge.since_s >= CHARGED_SCREEN_S;
}

// False: the image is not kept here, so the app has to send it.
static bool hide_charge(void) {
    s_charge_shown = false;
    s_charge_dismissed = s_charge.phase != CHARGE_NO;
    return s_behind[0] && picture_load(s_behind) && paint_kept(s_behind);
}

// What a measurement between two visits brings to the panel. False: a visit has to follow.
static bool follow_charge(charge_event_t event) {
    if (charge_screen_over(event)) return hide_charge();
    if (!charge_screen_wanted(event)) return true;
    char etag[CONFIG_ETAG_MAX];
    config_get_etag(etag);
    show_charge(etag);
    return true;
}

// The next item of the playlist, when its time has come and the frame has it. False: a visit has to bring it.
static bool take_turn(void) {
    char etag[CONFIG_ETAG_MAX], now[CONFIG_ETAG_MAX];
    if (!ahead_due(etag)) return true;
    if (s_charge_shown) {   // it comes after the charger
        strlcpy(s_behind, etag, sizeof s_behind);
        return true;
    }
    config_get_etag(now);
    if (!strcmp(now, etag)) return true;
    battery_gate(BTN_GESTURE_NONE);
    return picture_load(etag) && paint_kept(etag);
}

// The app has been out of reach for a day: say so on the image, once.
static void mark_old_image(void) {
    char etag[CONFIG_ETAG_MAX];
    if (!away_long(s_lock.alone_s, power_clock_s()) || config_get_splash() != SPLASH_NONE || config_image_marked()) return;
    config_get_etag(etag);
    if (picture_load(etag) && !picture_is_photo()) paint_kept(etag);
}

// The app is back and has nothing newer: the same image without the mark. False: the app has to send it.
static bool take_mark_away(const char *etag) {
    if (picture_load(etag)) return paint_kept(etag);
    config_set_splash(SPLASH_UNKNOWN);   // or the app would think that all is well
    return false;
}

// Woken by moving. Returns when a visit to the app has to follow, also to tell of a knock.
static btn_gesture_t after_moving(knocked_t *knocked) {
    bool computer;
    btn_gesture_t gesture = look_around(&computer, knocked);
    if (gesture != BTN_GESTURE_NONE) return gesture;
    if (computer) s_moving = (move_budget_t){0};
    else move_in_vain(&s_moving, power_clock_s(), (uint32_t)(esp_timer_get_time() / 1000));
    charge_event_t charge = measure_charge(true);
    if (computer) {
        char etag[CONFIG_ETAG_MAX];
        if (s_charge_shown) strlcpy(etag, s_behind, sizeof etag);
        else config_get_etag(etag);
        s_charge_shown = false;
        bool back = show_computer(etag, &gesture);
        obey_hold(gesture);
        if (!back) return BTN_GESTURE_NONE;
    } else if (!follow_charge(charge) || knocked->at_us) return BTN_GESTURE_NONE;
    sleep_on();
    return BTN_GESTURE_NONE;   // the visit was due anyway
}

static uint32_t sleep_after(link_result_t result, uint32_t asked_s) {
    uint32_t usual = config_get_sleep_s();
    if (result == LINK_FAILED) {
        if (s_failed_visits < 3) s_failed_visits++;
        return s_failed_visits == 1 ? 120 : s_failed_visits == 2 ? 600 : usual > 900 ? usual : 900;
    }
    s_failed_visits = 0;
    if (result == LINK_UNKNOWN) {
        if (s_unknown_visits < UNKNOWN_WAKES) s_unknown_visits++;
        return s_unknown_visits >= UNKNOWN_WAKES ? UNKNOWN_SLEEP_S : asked_s ? asked_s : 900;
    }
    s_unknown_visits = 0;
    return asked_s ? asked_s : usual;
}

void app_main(void) {
    esp_reset_reason_t reason = esp_reset_reason();
    ESP_LOGI(TAG, "E-Ink Studio frame %s, start reason %d", FW_VERSION, (int)reason);
    crash_begin(reason);
    crash_limit(AWAKE_MAX_S);
    esp_err_t settings = config_init();
    if (settings != ESP_OK) origin_restore();
    ESP_ERROR_CHECK(settings);
    origin_count_start();
    led_init();
    bool between = s_short_sleep && power_woken_by_timer();   // two visits
    s_short_sleep = false;
    if (!power_woken_by_motion() && !between) led_ack();
    bool just_set_up = reason == ESP_RST_SW && s_just_set_up == JUST_SET_UP;
    s_just_set_up = 0;

    power_lock_button(child_lock_holds(&s_lock, power_clock_s(), false));
    btn_gesture_t gesture = power_boot_gesture(origin_present(), app_link_wants_double());
    if (gesture == BTN_GESTURE_NONE && between && follow_charge(measure_charge(false)) && take_turn()) sleep_on();
    press_t press = {0};
    if (gesture == BTN_GESTURE_MOVED) gesture = after_moving(&press.knock);
    btn_gesture_t press_made = gesture;
    gesture = child_lock_lets(&s_lock, gesture, power_clock_s(), usb_serial_jtag_is_connected());
    // As if nobody pressed. A turn of the playlist is not left waiting, or pressing on and on would keep it away.
    if (gesture != press_made && take_turn()) sleep_on();
    if (gesture == BTN_GESTURE_ORIGINAL) go_back();
    if (s_charge_shown && (gesture == BTN_GESTURE_SINGLE || gesture == BTN_GESTURE_DOUBLE || gesture == BTN_GESTURE_LONG)) {
        // A press only takes the charging screen away, like the one of the computer.
        s_moving = (move_budget_t){0};
        gesture = BTN_GESTURE_NONE;
        if (hide_charge()) sleep_on();
    }
    charge_event_t charge = measure_charge(false);
    if (reason == ESP_RST_BROWNOUT) {
        ESP_LOGW(TAG, "the supply dropped; resting first");
        power_deep_sleep(crash_rest_s() > BROWNOUT_RECOVERY_SLEEP_S ? crash_rest_s() : BROWNOUT_RECOVERY_SLEEP_S);
    }
    battery_gate(gesture);
    if (crash_rest_s() && gesture == BTN_GESTURE_NONE && reason != ESP_RST_DEEPSLEEP && config_is_set_up()) {
        ESP_LOGW(TAG, "it keeps going wrong; resting first");
        power_deep_sleep(crash_rest_s());
    }
    if (gesture == BTN_GESTURE_SETUP || s_code_accepted || !config_is_set_up()) {
        s_charge_shown = false;
        run_setup();
    }

    app_link_screen_stays(s_charge_shown && !charge_screen_over(charge));

    bool trial = config_is_set_up() && updater_on_trial();
    if (trial || just_set_up) crash_limit(AWAKE_LONG_S);
    if (s_update_next && gesture == BTN_GESTURE_NONE && !trial) update_wake();

    if (gesture == BTN_GESTURE_SINGLE) press.name = "right";
    if (gesture == BTN_GESTURE_DOUBLE) press.name = "double";
    if (gesture == BTN_GESTURE_LONG) press.name = "refresh";
    if (press.name) {
        press.event = button_event_next(&s_press_number, esp_random());
        s_unknown_visits = 0;   // someone is standing next to it
    }

    uint32_t asked_s;
    link_result_t result = visit(press, &asked_s, just_set_up, trial);
    if (trial) {
        if (result == LINK_FAILED) updater_go_back();
        else updater_approve();
    }
    if (press.name && result == LINK_FAILED) led_missed();
    uint32_t sleep_s = sleep_after(result, asked_s);
    if (!usb_serial_jtag_is_connected()) s_computer_seen = false;
    bool awaited = press.knock.at_us && result != LINK_FAILED && app_link_grouping();
    if (press.knock.at_us || press.name) knock_told(&s_knocks, power_clock_s(), awaited || press.name);
    if (press.name || awaited) s_moving = (move_budget_t){0};

    // Whoever put in a cable without the frame noticing can press the button.
    bool computer = press.name && !s_computer_seen && usb_serial_jtag_is_connected() && !app_link_update_offered();
    char etag[CONFIG_ETAG_MAX];
    if (result == LINK_NEW_IMAGE) strlcpy(etag, app_link_new_etag(), sizeof etag);
    else config_get_etag(etag);
    bool kept = result == LINK_NEW_IMAGE && picture_save(etag);
    if (result == LINK_NEW_IMAGE && s_charge_shown) strlcpy(s_behind, kept ? etag : "", sizeof s_behind);
    bool settled = !trial && !just_set_up && !app_link_update_offered() && result != LINK_UNKNOWN;
    bool over = charge_screen_over(charge);
    if (over && result == LINK_NEW_IMAGE) s_charge_shown = s_charge_dismissed = false;   // painted below

    if (computer && (kept || result == LINK_SAME)) {
        if (!show_computer(etag, &gesture)) {
            obey_hold(gesture);
            sleep_s = SLEEP_INTERVAL_MIN_S;   // the app sends the image again
        }
    } else if (over && result != LINK_NEW_IMAGE) {
        if (!hide_charge()) sleep_s = SLEEP_INTERVAL_MIN_S;
    } else if (settled && charge_screen_wanted(charge)) {
        show_charge(result == LINK_NEW_IMAGE && !kept ? "" : etag);
    } else if (result == LINK_NEW_IMAGE && !s_charge_shown) {
        esp_err_t err = config_set_splash(SPLASH_UNKNOWN);
        if (err == ESP_OK) err = picture_show();
        if (err == ESP_OK) app_link_painted();
        else {
            ESP_LOGW(TAG, "image not shown: %s; trying again next time", esp_err_to_name(err));
            if (picture_is_photo()) sleep_s = SLEEP_INTERVAL_MIN_S;   // it is half-finished; four inks come soon
        }
    } else if (result == LINK_FAILED) {
        take_turn();   // the app is out of reach; the frame goes on by itself
        mark_old_image();
    } else if (result == LINK_SAME && config_image_marked()) {
        if (!take_mark_away(etag)) sleep_s = SLEEP_INTERVAL_MIN_S;
    } else if (result == LINK_UNKNOWN && config_get_splash() != SPLASH_READY) {
        s_charge_shown = false;
        screen_show_ready();
    }
    app_link_awake((uint32_t)(esp_timer_get_time() / 1000));
    s_update_next = app_link_update_offered();
    if (s_update_next) {
        crash_ended_well();
        power_nap();
    }
    sleep_and_watch(sleep_s);
}
