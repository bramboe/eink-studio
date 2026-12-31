// wifi_manager.h - join the saved Wi-Fi network.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 varanu5 <https://github.com/varanu5>
#pragma once
#include "esp_err.h"
#include "esp_netif.h"
#include <stdbool.h>
#include <stddef.h>

esp_err_t wifi_start_sta(void);   // connect with the saved network (blocking, retried)
void      wifi_worked(void);      // the app was there: when this is the spare network, it is the first from now on
void      wifi_stop(void);
bool      wifi_get_sta_ip(char *out, size_t out_sz);
int       wifi_rssi(void);
void      wifi_set_name(esp_netif_t *netif);   // the name the router shows; before Wi-Fi starts
