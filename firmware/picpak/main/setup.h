// setup.h - connect the frame to Wi-Fi and the app, from the app, over encrypted Bluetooth.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once

typedef enum { SETUP_SAVED, SETUP_CLOSED, SETUP_NEW_CODE } setup_result_t;

// Runs until the frame is connected, the button is pressed or nothing happened for SETUP_TIMEOUT_S.
// `code` is the one on the panel; `wrong` counts failed tries with it. NEW_CODE: too many of those.
setup_result_t setup_run(const char code[7], unsigned *wrong);
