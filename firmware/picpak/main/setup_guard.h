// setup_guard.h - ESP-IDF's encrypted session, with the two checks a short code needs.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include "protocomm_security.h"

// Fills in `security`; failed tries are added to *wrong, and at `limit` nobody gets in any more.
void setup_guard(protocomm_security_t *security, volatile unsigned *wrong, unsigned limit);
