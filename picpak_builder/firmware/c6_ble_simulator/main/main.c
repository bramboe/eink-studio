#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "esp_err.h"
#include "esp_log.h"
#include "nvs_flash.h"

#include "host/ble_hs.h"
#include "host/ble_uuid.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "services/gap/ble_svc_gap.h"
#include "services/gatt/ble_svc_gatt.h"

#include "picpak_proto.h"

#define MAX_VALUE_LEN 256

/* Echo frame sent as a notification after every write:
 *   0xEC  seq  char_lo  len  payload[len]  xor
 * seq increments per echo, char_lo is 0x01..0x03 (FF01..FF03), len is the
 * echoed payload length (truncated to fit the ATT MTU), xor covers all
 * preceding bytes. A client can tell a real notification from a read because
 * reads return the raw written value without this header. */
#define ECHO_MAGIC 0xEC
#define ECHO_HEADER_LEN 4

static const char *TAG = "picpak_c6_sim";
static const char *DEVICE_NAME = "PICPAK-C6-SIM";

static const ble_uuid16_t service_uuid = BLE_UUID16_INIT(0xFF00);
static const ble_uuid16_t ff01_uuid = BLE_UUID16_INIT(0xFF01);
static const ble_uuid16_t ff02_uuid = BLE_UUID16_INIT(0xFF02);
static const ble_uuid16_t ff03_uuid = BLE_UUID16_INIT(0xFF03);

static uint8_t values[3][MAX_VALUE_LEN];
static uint16_t value_lengths[3];
static uint16_t value_handles[3];
static uint8_t own_addr_type;
static uint8_t echo_seq;
/* CCCD state per characteristic: notify enabled by the current client. */
static bool notify_enabled[3];
static bool indicate_enabled[3];
static uint16_t current_conn = BLE_HS_CONN_HANDLE_NONE;

int picpak_send(int chr, const uint8_t *data, uint16_t len)
{
    if (current_conn == BLE_HS_CONN_HANDLE_NONE || chr < 0 || chr > 2) {
        return BLE_HS_ENOTCONN;
    }
    if (!notify_enabled[chr] && !indicate_enabled[chr]) {
        ESP_LOGI(TAG, "response on FF%02X dropped: client has not subscribed", 0x01 + chr);
        return 0;
    }
    struct os_mbuf *om = ble_hs_mbuf_from_flat(data, len);
    if (om == NULL) {
        return BLE_HS_ENOMEM;
    }
    /* Prefer notify (no confirm round-trip); the stock device indicates. */
    if (notify_enabled[chr]) {
        return ble_gatts_notify_custom(current_conn, value_handles[chr], om);
    }
    return ble_gatts_indicate_custom(current_conn, value_handles[chr], om);
}

static int characteristic_access(uint16_t conn_handle, uint16_t attr_handle,
                                struct ble_gatt_access_ctxt *ctxt, void *arg);
static int gap_event(struct ble_gap_event *event, void *arg);

static struct ble_gatt_svc_def services[] = {
    {
        .type = BLE_GATT_SVC_TYPE_PRIMARY,
        .uuid = &service_uuid.u,
        .characteristics = (struct ble_gatt_chr_def[]) {
            {
                .uuid = &ff01_uuid.u,
                .access_cb = characteristic_access,
                .flags = BLE_GATT_CHR_F_READ | BLE_GATT_CHR_F_WRITE |
                         BLE_GATT_CHR_F_WRITE_NO_RSP | BLE_GATT_CHR_F_NOTIFY |
                         BLE_GATT_CHR_F_INDICATE,
                .val_handle = &value_handles[0],
            },
            {
                .uuid = &ff02_uuid.u,
                .access_cb = characteristic_access,
                .flags = BLE_GATT_CHR_F_READ | BLE_GATT_CHR_F_WRITE |
                         BLE_GATT_CHR_F_WRITE_NO_RSP | BLE_GATT_CHR_F_NOTIFY |
                         BLE_GATT_CHR_F_INDICATE,
                .val_handle = &value_handles[1],
            },
            {
                .uuid = &ff03_uuid.u,
                .access_cb = characteristic_access,
                .flags = BLE_GATT_CHR_F_READ | BLE_GATT_CHR_F_WRITE |
                         BLE_GATT_CHR_F_WRITE_NO_RSP | BLE_GATT_CHR_F_NOTIFY |
                         BLE_GATT_CHR_F_INDICATE,
                .val_handle = &value_handles[2],
            },
            { 0 },
        },
    },
    { 0 },
};

static void send_echo(uint16_t conn_handle, int index, const uint8_t *data, uint16_t len)
{
    if (!notify_enabled[index]) {
        ESP_LOGI(TAG, "echo FF%02X skipped: client has not enabled notifications", 0x01 + index);
        return;
    }
    uint16_t mtu = ble_att_mtu(conn_handle);
    uint16_t room = mtu > 3 + ECHO_HEADER_LEN + 1 ? mtu - 3 - ECHO_HEADER_LEN - 1 : 0;
    uint16_t n = len < room ? len : room;
    if (n > 255) {
        n = 255;
    }

    uint8_t frame[ECHO_HEADER_LEN + 255 + 1];
    frame[0] = ECHO_MAGIC;
    frame[1] = echo_seq++;
    frame[2] = (uint8_t)(0x01 + index);
    frame[3] = (uint8_t)n;
    memcpy(&frame[ECHO_HEADER_LEN], data, n);
    uint8_t x = 0;
    for (uint16_t i = 0; i < ECHO_HEADER_LEN + n; i++) {
        x ^= frame[i];
    }
    frame[ECHO_HEADER_LEN + n] = x;

    struct os_mbuf *om = ble_hs_mbuf_from_flat(frame, ECHO_HEADER_LEN + n + 1);
    if (om == NULL) {
        ESP_LOGW(TAG, "echo FF%02X: no mbuf", 0x01 + index);
        return;
    }
    int rc = ble_gatts_notify_custom(conn_handle, value_handles[index], om);
    ESP_LOGI(TAG, "echo FF%02X seq=%u len=%u (mtu=%u) rc=%d",
             0x01 + index, frame[1], n, mtu, rc);
}

static int value_index(uint16_t attr_handle)
{
    for (int i = 0; i < 3; i++) {
        if (value_handles[i] == attr_handle) {
            return i;
        }
    }
    return -1;
}

static int characteristic_access(uint16_t conn_handle, uint16_t attr_handle,
                                 struct ble_gatt_access_ctxt *ctxt, void *arg)
{
    (void)arg;
    int index = value_index(attr_handle);
    if (index < 0) {
        return BLE_ATT_ERR_UNLIKELY;
    }

    if (ctxt->op == BLE_GATT_ACCESS_OP_READ_CHR) {
        int rc = os_mbuf_append(ctxt->om, values[index], value_lengths[index]);
        return rc == 0 ? 0 : BLE_ATT_ERR_INSUFFICIENT_RES;
    }

    if (ctxt->op == BLE_GATT_ACCESS_OP_WRITE_CHR) {
        uint16_t incoming_len = OS_MBUF_PKTLEN(ctxt->om);
        if (incoming_len > MAX_VALUE_LEN) {
            return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
        }
        if (os_mbuf_copydata(ctxt->om, 0, incoming_len, values[index]) != 0) {
            return BLE_ATT_ERR_UNLIKELY;
        }
        value_lengths[index] = incoming_len;
        ESP_LOGI(TAG, "write FF%02X: %u bytes", 0x01 + index, incoming_len);
        ESP_LOG_BUFFER_HEXDUMP(TAG, values[index], incoming_len, ESP_LOG_DEBUG);

        /* PicPak frames (0xAA ... 0xFF) go to the V0.5.0 protocol simulator;
         * anything else is echoed for the GATT transport test. */
        if (!picpak_handle_write(index, values[index], incoming_len)) {
            send_echo(conn_handle, index, values[index], incoming_len);
        }
        return 0;
    }

    (void)conn_handle;
    return BLE_ATT_ERR_UNLIKELY;
}

static void start_advertising(void)
{
    struct ble_hs_adv_fields fields = {0};
    fields.flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP;
    fields.name = (uint8_t *)DEVICE_NAME;
    fields.name_len = strlen(DEVICE_NAME);
    fields.name_is_complete = 1;
    fields.uuids16 = &service_uuid;
    fields.num_uuids16 = 1;
    fields.uuids16_is_complete = 1;

    int rc = ble_gap_adv_set_fields(&fields);
    if (rc != 0) {
        ESP_LOGE(TAG, "advertising fields failed: %d", rc);
        return;
    }

    struct ble_gap_adv_params params = {0};
    params.conn_mode = BLE_GAP_CONN_MODE_UND;
    params.disc_mode = BLE_GAP_DISC_MODE_GEN;
    rc = ble_gap_adv_start(own_addr_type, NULL, BLE_HS_FOREVER, &params, gap_event, NULL);
    if (rc != 0) {
        ESP_LOGE(TAG, "advertising start failed: %d", rc);
        return;
    }
    ESP_LOGI(TAG, "advertising as %s; service 0xFF00", DEVICE_NAME);
}

static int gap_event(struct ble_gap_event *event, void *arg)
{
    (void)arg;
    switch (event->type) {
    case BLE_GAP_EVENT_CONNECT:
        if (event->connect.status == 0) {
            ESP_LOGI(TAG, "BLE client connected");
            current_conn = event->connect.conn_handle;
        } else {
            ESP_LOGW(TAG, "BLE connection failed: %d", event->connect.status);
            start_advertising();
        }
        return 0;
    case BLE_GAP_EVENT_DISCONNECT:
        ESP_LOGI(TAG, "BLE client disconnected: %d", event->disconnect.reason);
        memset(notify_enabled, 0, sizeof(notify_enabled));
        memset(indicate_enabled, 0, sizeof(indicate_enabled));
        current_conn = BLE_HS_CONN_HANDLE_NONE;
        picpak_on_disconnect();
        start_advertising();
        return 0;
    case BLE_GAP_EVENT_SUBSCRIBE:
        ESP_LOGI(TAG, "subscription handle=%u notify=%u indicate=%u",
                 event->subscribe.attr_handle, event->subscribe.cur_notify,
                 event->subscribe.cur_indicate);
        {
            int idx = value_index(event->subscribe.attr_handle);
            if (idx >= 0) {
                notify_enabled[idx] = event->subscribe.cur_notify;
                indicate_enabled[idx] = event->subscribe.cur_indicate;
            }
        }
        return 0;
    default:
        return 0;
    }
}

static void on_sync(void)
{
    int rc = ble_hs_id_infer_auto(0, &own_addr_type);
    if (rc != 0) {
        ESP_LOGE(TAG, "BLE address setup failed: %d", rc);
        return;
    }
    start_advertising();
}

static void nimble_host_task(void *param)
{
    (void)param;
    nimble_port_run();
    nimble_port_freertos_deinit();
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    picpak_init();
    ESP_ERROR_CHECK(nimble_port_init());
    ble_svc_gap_init();
    ble_svc_gatt_init();
    ESP_ERROR_CHECK(ble_gatts_count_cfg(services));
    ESP_ERROR_CHECK(ble_gatts_add_svcs(services));
    ESP_ERROR_CHECK(ble_svc_gap_device_name_set(DEVICE_NAME));

    ble_hs_cfg.sync_cb = on_sync;
    nimble_port_freertos_init(nimble_host_task);
}
