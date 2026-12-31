// power.h — battery ADC, deep sleep, boot button window.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include "button_gesture.h"

void power_measure_battery(void);  // read + cache once (call early, before WiFi/EPD load the rail)
int  power_battery_mv(void);   // cached Li-Po mV (measures on first call if not yet cached)
int  power_battery_pct(int mv); // 0..100 via a Li-Po discharge curve (pass mv from power_battery_mv)

// Pins 0 and 1, measured with the battery: the voltage, and what the pin does when it is pulled down and up a little.
typedef struct { int mv; int level; } spare_pin_t;   // level 0: held low, 3: held high, 2: loose
const spare_pin_t *power_spare_pins(void);           // NULL: not measured

void power_prepare_button(void);  // Restore GPIO2 to digital input after battery measurement.
bool power_button_held(void);     // GPIO2 currently pressed (active-low)

// What the button said at boot; waits until it is released (see button_gesture.h). `may_double`: also wait for a
// second press.
btn_gesture_t power_boot_gesture(bool has_original, bool may_double);

// The same for a press while the frame is awake; waits until it is released.
btn_gesture_t power_press_now(bool has_original, bool may_double);

// Holding does nothing now, unless there is a computer: then the light should not promise anything either.
void power_lock_button(bool locked);

// Watch for a quick second press from the moment the button wakes the frame.
void power_watch_button(bool watch);

// Also wake up when someone moves the frame. Otherwise the sensor is off.
void power_watch_motion(bool watch);
bool power_woken_by_motion(void);
bool power_woken_by_timer(void);

void power_sleep_until_button(void);       // no return
void power_nap(void);                       // a few seconds: a clean start with an idle radio, no return
void power_deep_sleep(uint32_t seconds);   // timer + button wake, no return
uint32_t power_clock_s(void);              // goes on while the frame sleeps
uint32_t power_slept_s(void);              // before this start; 0 when it did not sleep
