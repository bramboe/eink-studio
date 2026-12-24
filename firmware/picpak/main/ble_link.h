// ble_link.h - one visit to the app over Bluetooth, carried by Home Assistant.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BLE_REPORT_MAX 460   // with the tag it fits one Bluetooth attribute

// Call, wait to be connected to, hand over `report` and take the answer. On true *answer is opened and checked;
// free() it. Bluetooth is off again when this returns, so the panel and Wi-Fi may start. Once per wake.
bool ble_link_visit(const char *token, const char *report, uint8_t **answer, size_t *len);
