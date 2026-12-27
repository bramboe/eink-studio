// motion.h - the motion sensor, only used to wake the frame when someone moves it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// It shares its lines with the panel, so never call this while the panel is busy. Each call leaves the lines free.
#pragma once
#include <stdbool.h>

bool motion_arm(void);     // watch, and forget what was felt so far; false: no sensor
void motion_off(void);
bool motion_felt(void);    // moved since the last time this was asked
