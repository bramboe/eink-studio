// Wi-Fi operations owned only by the Bluetooth setup session.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
#pragma once
#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>

#define WIFI_SCAN_MAX_NETWORKS 12
typedef struct { char ssid[33]; int rssi; bool secure; } wifi_network_t;
typedef bool (*setup_wifi_cancelled_t)(void);
esp_err_t setup_wifi_scan(wifi_network_t *out, size_t cap, size_t *count,
                       setup_wifi_cancelled_t cancelled);
esp_err_t setup_wifi_connect(const char *ssid, const char *password,
                          setup_wifi_cancelled_t cancelled);
const char *setup_wifi_failure(void);   // after a failed connect: "password", "not_found" or "wifi"
void setup_wifi_stop(void);
