// setup.h - connect the frame to Wi-Fi and the app, from the app, over encrypted Bluetooth.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>

typedef enum { SETUP_SAVED, SETUP_CLOSED, SETUP_NEW_CODE, SETUP_ACCEPTED } setup_result_t;

// Runs until the frame is connected, the button is pressed or nothing happened for SETUP_TIMEOUT_S.
// `code` is the one on the panel; `wrong` counts failed tries with it. NEW_CODE: too many of those.
// ACCEPTED: the app has the code and the list of networks and hung up, so the panel can say so. Only asked for with
// `tell_accepted`; run it again afterwards with the same code.
setup_result_t setup_run(const char code[7], unsigned *wrong, bool tell_accepted);
