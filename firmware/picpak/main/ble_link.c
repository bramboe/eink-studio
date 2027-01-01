// ble_link.c - see ble_link.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// Whoever is near may connect. Without the key of this frame they get a sealed report and cannot answer it.
#include "ble_link.h"
#include "ble_seal.h"
#include "board.h"
#include "defaults.h"

#include <stdlib.h>
#include <string.h>
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "services/gap/ble_svc_gap.h"
#include "services/gatt/ble_svc_gatt.h"

static const char *TAG = "bluetooth";
#define ANSWER_MAX (EPD_FB_BYTES + 1024 + SEAL_TAG)
#define PART_MAX   512

// 8f3be200-6c1e-4d52-9a07-e1c55f2d10a0, least significant byte first; …e201 to read from, …e202 to write to.
#define UUID(last) BLE_UUID128_INIT(0xa0, 0x10, 0x2d, 0x5f, 0xc5, 0xe1, 0x07, 0x9a, 0x52, 0x4d, 0x1e, 0x6c, last, 0xe2, 0x3b, 0x8f)
static const ble_uuid128_t SERVICE = UUID(0x00), OUT = UUID(0x01), IN = UUID(0x02);

typedef enum { WANTS_NONCE, WANTS_ANSWER, ACCEPTED, REFUSED } stage_t;
static struct {
    volatile stage_t stage;
    volatile bool connected, was_connected, told;
    bool stopping;
    const char *token;
    char report[BLE_REPORT_MAX + 1];
    knocked_t knock;
    uint8_t mac[6], nonce[SEAL_NONCE], out[BLE_REPORT_MAX + SEAL_TAG], part[PART_MAX];
    size_t out_len, got, size;
    seal_keys_t keys;
    uint8_t *answer;   // four bytes with the length, then the sealed answer
} s;

static void say(uint8_t byte) { s.out[0] = byte; s.out_len = 1; }

static void greet(void) {
    esp_fill_random(s.nonce, sizeof s.nonce);
    memcpy(s.out, "EB\x01", 3);
    memcpy(s.out + 3, s.mac, 6);
    memcpy(s.out + 9, s.nonce, sizeof s.nonce);
    s.out_len = 9 + sizeof s.nonce;
    s.got = s.size = 0;
    s.stage = WANTS_NONCE;
}

static bool take_nonce(size_t len) {
    if (len != SEAL_NONCE) return false;
    if (knock_add(s.report, sizeof s.report, s.knock, esp_timer_get_time())) s.knock.at_us = 0;
    size_t report = strlen(s.report);
    if (!seal_derive(s.token, s.mac, s.nonce, s.part, &s.keys) ||
        !seal_close(s.keys.ours, (const uint8_t *)s.report, report, s.out)) return false;
    s.out_len = report + SEAL_TAG;
    s.stage = WANTS_ANSWER;   // a second nonce would make the same key material seal again, so there is none
    return true;
}

static bool take_answer(size_t len) {
    if (len > 4 + ANSWER_MAX - s.got) return false;
    memcpy(s.answer + s.got, s.part, len);
    s.got += len;
    if (s.got < 4) return true;
    s.size = (size_t)s.answer[0] << 24 | (size_t)s.answer[1] << 16 | (size_t)s.answer[2] << 8 | s.answer[3];
    if (s.size > ANSWER_MAX || s.got - 4 > s.size) return false;
    if (s.got - 4 < s.size) return true;
    bool ok = seal_open(s.keys.theirs, s.answer + 4, &s.size);
    say(ok ? 1 : 0);
    s.stage = ok ? ACCEPTED : REFUSED;
    return true;
}

static int on_access(uint16_t conn, uint16_t attr, struct ble_gatt_access_ctxt *ctxt, void *arg) {
    (void)conn; (void)attr; (void)arg;
    if (ctxt->op == BLE_GATT_ACCESS_OP_READ_CHR) {
        if (s.stage >= ACCEPTED) s.told = true;
        return os_mbuf_append(ctxt->om, s.out, s.out_len) ? BLE_ATT_ERR_INSUFFICIENT_RES : 0;
    }
    uint16_t len = 0;
    if (ctxt->op != BLE_GATT_ACCESS_OP_WRITE_CHR) return BLE_ATT_ERR_UNLIKELY;
    if (ble_hs_mbuf_to_flat(ctxt->om, s.part, sizeof s.part, &len)) return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
    bool ok = s.stage == WANTS_NONCE ? take_nonce(len) : s.stage == WANTS_ANSWER ? take_answer(len) : false;
    if (ok) return 0;
    if (s.stage < ACCEPTED) { say(0); s.stage = REFUSED; }
    return BLE_ATT_ERR_UNLIKELY;
}

static const struct ble_gatt_svc_def SERVICES[] = {
    {.type = BLE_GATT_SVC_TYPE_PRIMARY, .uuid = &SERVICE.u,
     .characteristics = (struct ble_gatt_chr_def[]){
         {.uuid = &OUT.u, .access_cb = on_access, .flags = BLE_GATT_CHR_F_READ},
         {.uuid = &IN.u, .access_cb = on_access, .flags = BLE_GATT_CHR_F_WRITE},
         {0}}},
    {0}};

static void call(void);

static int on_gap(struct ble_gap_event *event, void *arg) {
    (void)arg;
    if (event->type == BLE_GAP_EVENT_CONNECT) {
        if (event->connect.status == 0) {
            greet();
            s.connected = s.was_connected = true;
        } else call();
    } else if (event->type == BLE_GAP_EVENT_DISCONNECT) {
        s.connected = false;
        // Home Assistant may come back, for example after it forgot what this frame offered before.
        if (s.stage != ACCEPTED) call();
    }
    return 0;
}

static void call(void) {
    if (s.stopping) return;
    // Home Assistant passes on only what differs from last time, so something has to.
    uint8_t changing[6] = {0xff, 0xff}, address_type;
    esp_fill_random(changing + 2, 4);
    struct ble_hs_adv_fields fields = {
        .flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP,
        .uuids128 = &SERVICE, .num_uuids128 = 1, .uuids128_is_complete = 1,
        .mfg_data = changing, .mfg_data_len = sizeof changing,
    };
    struct ble_gap_adv_params params = {
        .conn_mode = BLE_GAP_CONN_MODE_UND, .disc_mode = BLE_GAP_DISC_MODE_GEN,
        .itvl_min = BLE_GAP_ADV_ITVL_MS(60), .itvl_max = BLE_GAP_ADV_ITVL_MS(90),
    };
    int err = ble_hs_util_ensure_addr(0);
    if (!err) err = ble_hs_id_infer_auto(0, &address_type);
    if (!err) err = ble_gap_adv_set_fields(&fields);
    if (!err) err = ble_gap_adv_start(address_type, NULL, BLE_HS_FOREVER, &params, on_gap, NULL);
    if (err) ESP_LOGW(TAG, "cannot call: %d", err);
}

static void host(void *arg) {
    (void)arg;
    nimble_port_run();
    nimble_port_freertos_deinit();
}

static void wait_for_visit(void) {
    int64_t start = esp_timer_get_time(), ready = 0;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(50));
        int64_t now = esp_timer_get_time(), ms = (now - start) / 1000;
        if (s.stage == ACCEPTED && !ready) ready = now;
        // Give Home Assistant the time to hear that it worked.
        if (ready && (!s.connected || (now - ready) / 1000 > (s.told ? 500 : 3000))) return;
        if (!s.was_connected && ms > BLE_CALL_MS) return;
        if (!s.connected && ms > BLE_RETURN_MS) return;
        if (ms > BLE_VISIT_MS) return;
    }
}

bool ble_link_visit(const char *token, const char *report, knocked_t knock, uint8_t **answer, size_t *len) {
    memset(&s, 0, sizeof s);
    s.token = token;
    s.knock = knock;
    if (strlcpy(s.report, report, sizeof s.report) >= sizeof s.report || esp_read_mac(s.mac, ESP_MAC_BT) != ESP_OK) return false;
    s.answer = malloc(4 + ANSWER_MAX);
    if (!s.answer) return false;
    if (nimble_port_init() != ESP_OK) {
        ESP_LOGE(TAG, "could not start");
        free(s.answer);
        return false;
    }
    ble_hs_cfg.sync_cb = call;
    ble_svc_gap_init();
    ble_svc_gatt_init();
    int err = ble_gatts_count_cfg(SERVICES);
    if (!err) err = ble_gatts_add_svcs(SERVICES);
    if (!err) {
        ble_svc_gap_device_name_set("E-Ink Studio");
        nimble_port_freertos_init(host);
        wait_for_visit();
        s.stopping = true;
        nimble_port_stop();
    } else ESP_LOGE(TAG, "no service: %d", err);
    nimble_port_deinit();
    bool ok = s.stage == ACCEPTED;
    ESP_LOGI(TAG, "visit: %s, %u bytes", ok ? "done" : s.was_connected ? "broken off" : "nobody came", (unsigned)s.got);
    memset(&s.keys, 0, sizeof s.keys);
    if (!ok) { free(s.answer); return false; }
    *len = s.size;
    memmove(s.answer, s.answer + 4, s.size);
    *answer = s.answer;
    return true;
}
