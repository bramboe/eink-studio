// app_link.h - talk to E-Ink Studio on the home network.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "knock.h"

typedef enum {
    LINK_FAILED,     // no usable answer
    LINK_UNKNOWN,    // the app answered, but this frame is not added there (any more)
    LINK_SAME,       // nothing new to show
    LINK_NEW_IMAGE,  // there is a new image, see picture.h; call app_link_painted() once it is on the panel
} link_result_t;

// What someone did with the frame. name NULL: no press.
typedef struct { const char *name; uint32_t event; knocked_t knock; } press_t;

bool app_link_server_valid(const char *server);
bool app_link_reachable(const char *server);     // is it E-Ink Studio that answers there?
// One visit. Sets *next_s to when the app wants to see the frame again, 0 when it did not say.
link_result_t app_link_visit(press_t press, uint32_t *next_s);
bool app_link_wants_double(void);   // false: a single press need not wait for a second one
bool app_link_wants_lock(void);     // the button is for children, see child_lock.h
void app_link_charging(int from_pct);   // on a charger, and what the battery was before it; -1: not charging
void app_link_screen_stays(bool stays);   // the frame's own screen is on the panel, and a new image will not replace it
void app_link_moved(void);          // someone moved the frame; counted for the next report
void app_link_jolt(uint16_t mg);    // the strongest that was felt while it moved; also for the next report
bool app_link_wants_knocks(void);   // there is another frame to knock against
bool app_link_grouping(void);       // at the last visit someone was making a group in the app
void app_link_awake(uint32_t ms);   // how long this visit kept the frame awake; also for the next report
bool app_link_learned(void);        // this visit brought another network or address, so Wi-Fi may work again
// The same over Bluetooth, for a frame that has its key. `problem`: why the last update did not happen, or NULL.
link_result_t app_link_bluetooth(press_t press, const char *problem, uint32_t *next_s);
void app_link_painted(void);
const char *app_link_new_etag(void);   // of the image that came last

// The app offered a newer version of this program at the last visit.
bool app_link_update_offered(void);
// Report, take the offer and install it. Restarts into the new version; returns when nothing came of it.
link_result_t app_link_update(uint32_t *next_s);
