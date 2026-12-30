// epd_photo.h - draw a photo in 16 shades: the panel's own refresh, and three short passes after it.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

// Is this the panel the pulses were tried on? Asks it once after the power was off, before anything is drawn.
bool epd_photo_known(void);

// The panel, and no trouble with it before.
bool epd_photo_ready(void);
bool epd_photo_stopped(void);    // it went wrong three times in a row
void epd_photo_forgive(void);    // turned off in the app: start counting again

// One whole photo, checked before (photo16_good). ESP_OK only when every pass is done and the panel sleeps. After an
// error the panel shows something half-finished, and epd_photo_ready() stays false until a normal refresh.
esp_err_t epd_photo_present(const uint8_t *photo);
void epd_photo_refreshed(void);  // a normal refresh ended well
