// motion.h - the motion sensor: it wakes the frame when someone moves it, and can then hear a knock (knock.h).
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// It shares its lines with the panel, so never call this while the panel is busy. Each call leaves the lines free.
#pragma once
#include <stdbool.h>
#include <stdint.h>

bool motion_arm(void);     // watch, and forget what was felt so far; false: no sensor
void motion_off(void);
bool motion_felt(void);    // moved since the last time this was asked; not while it listens
// Measure fast, KNOCK_HZ, until motion_arm or motion_off. Then ask for the new measurements at least twice a second;
// 1 g is about 4100. Below zero: that failed, or some were lost.
bool motion_listen(void);
int motion_read(int16_t (*to)[3], int most);
