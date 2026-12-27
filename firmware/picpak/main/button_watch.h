// button_watch.h - see a quick second press while the frame is still waking up.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include "button_gesture.h"

void button_watch_arm(void);   // right before the deep sleep; holds for one sleep

// What was seen since the button woke the frame, once. `again_since`: pressed again while the frame started. Ask
// before the pin is set up again.
btn_early_t button_watch_result(bool *again_since);
