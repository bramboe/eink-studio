/* PicPak V0.5.0 stock BLE protocol simulator.
 *
 * Follows reference/ble-protocol.md for framing, opcodes, the image upload
 * sequence and OTA framing. Layouts the reference does not document are
 * simulator-defined and marked [sim]; a client must not assume a real frame
 * uses them.
 *
 * Images live in RAM only (SLOT_COUNT slots of 30,000 bytes). The OTA path
 * hashes and counts data; it never writes flash and never reboots. */

#include "picpak_proto.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_rom_md5.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define CHR_CONTROL 0
#define CHR_IMAGE 1
#define CHR_OTA 2

#define FRAME_BYTES 30000
#define SLOT_COUNT 4
#define MAX_IMAGE_ID 700
#define MAX_CHUNK 236          /* data_length < 237 */
#define READBACK_CHUNK 200     /* like the vendor app */
#define DISPLAY_BUSY_US (3 * 1000 * 1000)  /* [sim] stock full refresh is ~18.8 s */

/* Parser / dispatcher codes from the reference. */
#define RC_INVALID 1
#define RC_BAD_HEADER 2
#define RC_BAD_TAIL 3
#define RC_BAD_TYPE 4
#define RC_TOO_LARGE 5
#define RC_TOO_SHORT 0x102
#define RC_UNKNOWN_CMD 0x106
/* [sim] codes beyond the reference. */
#define RC_SEQUENCE 0x107
#define RC_NO_IMAGE 0x108

/* [sim] OTA ACK status values. */
#define OTA_OK 0
#define OTA_NO_SESSION 1
#define OTA_SEQUENCE 2
#define OTA_OVERFLOW 3

static const char *TAG = "picpak_proto";

typedef struct {
    uint16_t id;          /* 0 = empty */
    uint16_t len;
    uint8_t md5[16];
    uint8_t *data;
} slot_t;

static slot_t slots[SLOT_COUNT];
static uint8_t *staging;
static uint16_t staging_id;
static uint16_t staging_len;
static uint16_t staging_next_idx;
static bool staging_complete;

static uint16_t displayed_id;
static volatile bool display_busy;
static esp_timer_handle_t display_timer;

static char dev_name[32] = "PICPAK-C6-SIM";
static uint32_t refresh_time;
static uint8_t icebox;
static const char *SERIAL = "SN000000000000";
static const char *HW_VERSION = "C6-SIM";
static const char *SW_VERSION = "V0.5.0-sim";

static struct {
    bool active;
    uint32_t size;
    uint32_t received;
    uint16_t next_index;
    char version[27];
    md5_context_t md5;
} ota;

static const uint8_t ACCEPTED_TYPES[] = {0x01, 0x02, 0x03, 0x04, 0x05, 0x30, 0x32, 0x34, 0x36, 0x38};

static uint16_t le16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static uint32_t le32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }

/* [sim] error frame: AA EE type code(u16 LE) FF on the same characteristic. */
static void send_error(int chr, uint8_t type, uint16_t code)
{
    uint8_t f[] = {0xAA, 0xEE, type, (uint8_t)code, (uint8_t)(code >> 8), 0xFF};
    ESP_LOGW(TAG, "FF%02X type 0x%02X -> error 0x%X", 0x01 + chr, type, code);
    picpak_send(chr, f, sizeof f);
}

static slot_t *find_slot(uint16_t id)
{
    for (int i = 0; i < SLOT_COUNT; i++) {
        if (slots[i].id == id && id != 0) {
            return &slots[i];
        }
    }
    return NULL;
}

static slot_t *slot_for_write(uint16_t id)
{
    slot_t *s = find_slot(id);
    if (s) {
        return s;
    }
    for (int i = 0; i < SLOT_COUNT; i++) {
        if (slots[i].id == 0) {
            return &slots[i];
        }
    }
    /* All RAM slots full: evict the oldest non-displayed slot. */
    for (int i = 0; i < SLOT_COUNT; i++) {
        if (slots[i].id != displayed_id) {
            ESP_LOGI(TAG, "evicting image %u from RAM slot %d", slots[i].id, i);
            return &slots[i];
        }
    }
    return &slots[0];
}

static void md5_of(const uint8_t *data, uint32_t len, uint8_t out[16])
{
    md5_context_t ctx;
    esp_rom_md5_init(&ctx);
    esp_rom_md5_update(&ctx, data, len);
    esp_rom_md5_final(out, &ctx);
}

static void display_done(void *arg)
{
    (void)arg;
    display_busy = false;
    ESP_LOGI(TAG, "display refresh finished (image %u)", displayed_id);
}

/* ---------- image read-back (0x03) runs in its own task ---------- */

static void readback_task(void *arg)
{
    uint16_t id = (uint16_t)(uintptr_t)arg;
    slot_t *s = find_slot(id);
    if (s == NULL) {
        vTaskDelete(NULL);
        return;
    }
    uint16_t total = s->len;
    uint16_t off = 0;
    uint8_t idx = 0;
    uint8_t f[9 + READBACK_CHUNK];
    while (off < total) {
        uint16_t n = total - off > READBACK_CHUNK ? READBACK_CHUNK : total - off;
        bool last = off + n >= total;
        f[0] = 0xAA;
        f[1] = 0x02;                    /* READ: device -> app data */
        f[2] = (uint8_t)id;
        f[3] = (uint8_t)(id >> 8);
        f[4] = idx;
        f[5] = last ? 1 : 0;
        f[6] = (uint8_t)n;
        f[7] = (uint8_t)(n >> 8);
        memcpy(&f[8], s->data + off, n);
        f[8 + n] = 0xFF;
        int tries = 0;
        while (picpak_send(CHR_IMAGE, f, 9 + n) != 0) {
            if (++tries > 100) {
                ESP_LOGW(TAG, "read-back of image %u aborted at packet %u", id, idx);
                vTaskDelete(NULL);
                return;
            }
            vTaskDelay(pdMS_TO_TICKS(10));
        }
        off += n;
        idx++;
        vTaskDelay(pdMS_TO_TICKS(5));
    }
    ESP_LOGI(TAG, "read-back of image %u done: %u bytes in %u packets", id, total, idx);
    vTaskDelete(NULL);
}

/* ---------- image path (FF01 + FF02) ---------- */

static void handle_image_op(int chr, const uint8_t *p, uint16_t n)
{
    uint8_t type = p[1];
    switch (type) {
    case 0x01: { /* WRITE: id(u16) idx(u8) last(u8) len(u16) data FF */
        if (n < 9) {
            send_error(chr, type, RC_TOO_SHORT);
            return;
        }
        uint16_t id = le16(&p[2]);
        uint8_t idx = p[4];
        uint8_t last = p[5];
        uint16_t dlen = le16(&p[6]);
        if (dlen > MAX_CHUNK || n != dlen + 9) {
            send_error(chr, type, RC_TOO_LARGE);
            return;
        }
        if (id == 0 || id > MAX_IMAGE_ID) {
            send_error(chr, type, RC_INVALID);
            return;
        }
        if (idx == 0) {
            staging_id = id;
            staging_len = 0;
            staging_next_idx = 0;
            staging_complete = false;
        }
        if (id != staging_id || idx != (uint8_t)staging_next_idx || staging_complete) {
            send_error(chr, type, RC_SEQUENCE);
            return;
        }
        if (staging_len + dlen > FRAME_BYTES) {
            send_error(chr, type, RC_TOO_LARGE);
            return;
        }
        memcpy(staging + staging_len, &p[8], dlen);
        staging_len += dlen;
        staging_next_idx++;
        if (last) {
            staging_complete = true;
            ESP_LOGI(TAG, "image %u staged: %u bytes in %u packets", id, staging_len, staging_next_idx);
        }
        return;
    }
    case 0x04: { /* MD5: id(u16) 00 md5[16] FF -> [sim] AA 04 id status FF */
        if (n != 22) {
            send_error(chr, type, RC_TOO_SHORT);
            return;
        }
        uint16_t id = le16(&p[2]);
        uint8_t status;
        if (!staging_complete || id != staging_id) {
            status = 2;
        } else {
            uint8_t md5[16];
            md5_of(staging, staging_len, md5);
            if (memcmp(md5, &p[5], 16) != 0) {
                status = 1;
            } else {
                slot_t *s = slot_for_write(id);
                memcpy(s->data, staging, staging_len);
                s->len = staging_len;
                s->id = id;
                memcpy(s->md5, md5, 16);
                status = 0;
                staging_complete = false;
            }
        }
        ESP_LOGI(TAG, "MD5 commit image %u -> status %u", id, status);
        uint8_t f[] = {0xAA, 0x04, (uint8_t)id, (uint8_t)(id >> 8), status, 0xFF};
        picpak_send(CHR_IMAGE, f, sizeof f);
        return;
    }
    case 0x03: { /* READ-REQUEST: id(u16) FF -> stream type 0x02 frames on FF02 */
        if (n < 5) {
            send_error(chr, type, RC_TOO_SHORT);
            return;
        }
        uint16_t id = le16(&p[2]);
        if (find_slot(id) == NULL) {
            send_error(chr, type, RC_NO_IMAGE);
            return;
        }
        xTaskCreate(readback_task, "readback", 4096, (void *)(uintptr_t)id, 5, NULL);
        return;
    }
    case 0x30: { /* GET STATE -> [sim] AA 30 count(u16) displayed(u16) busy FF */
        uint16_t count = 0;
        for (int i = 0; i < SLOT_COUNT; i++) {
            count += slots[i].id != 0;
        }
        uint8_t f[] = {0xAA, 0x30, (uint8_t)count, (uint8_t)(count >> 8),
                       (uint8_t)displayed_id, (uint8_t)(displayed_id >> 8), display_busy, 0xFF};
        picpak_send(CHR_IMAGE, f, sizeof f);
        return;
    }
    case 0x32: { /* DELETE id -> 6-byte response on FF01: [sim] AA 32 id status FF */
        if (n < 5) {
            send_error(chr, type, RC_TOO_SHORT);
            return;
        }
        uint16_t id = le16(&p[2]);
        slot_t *s = find_slot(id);
        uint8_t status = s ? 0 : 1;
        if (s) {
            s->id = 0;
            s->len = 0;
            if (displayed_id == id) {
                displayed_id = 0;
            }
        }
        uint8_t f[] = {0xAA, 0x32, (uint8_t)id, (uint8_t)(id >> 8), status, 0xFF};
        picpak_send(CHR_CONTROL, f, sizeof f);
        return;
    }
    case 0x34: { /* GET-ALL -> [sim] AA 34 bitmap[88] FF, bit (id-1), LSB first */
        uint8_t f[2 + 88 + 1] = {0xAA, 0x34};
        for (int i = 0; i < SLOT_COUNT; i++) {
            if (slots[i].id) {
                uint16_t b = slots[i].id - 1;
                f[2 + b / 8] |= (uint8_t)(1u << (b % 8));
            }
        }
        f[sizeof f - 1] = 0xFF;
        picpak_send(CHR_IMAGE, f, sizeof f);
        return;
    }
    case 0x36: { /* DISPLAY id: start a simulated full refresh */
        if (n < 5) {
            send_error(chr, type, RC_TOO_SHORT);
            return;
        }
        uint16_t id = le16(&p[2]);
        if (find_slot(id) == NULL) {
            send_error(chr, type, RC_NO_IMAGE);
            return;
        }
        displayed_id = id;
        display_busy = true;
        esp_timer_stop(display_timer);
        esp_timer_start_once(display_timer, DISPLAY_BUSY_US);
        ESP_LOGI(TAG, "display image %u (simulated refresh)", id);
        return;
    }
    case 0x38: { /* GET DISPLAY-STATE -> 7 bytes: [sim] AA 38 id(u16) busy present FF */
        uint8_t f[] = {0xAA, 0x38, (uint8_t)displayed_id, (uint8_t)(displayed_id >> 8),
                       display_busy, displayed_id != 0, 0xFF};
        picpak_send(CHR_IMAGE, f, sizeof f);
        return;
    }
    default:
        send_error(chr, type, RC_UNKNOWN_CMD);
        return;
    }
}

/* ---------- control-only opcodes (FF01) ---------- */

static void handle_control_op(const uint8_t *p, uint16_t n)
{
    uint8_t type = p[1];
    switch (type) {
    case 0x06: { /* NAME: [sim] pkt[2]=1 write name bytes, pkt[2]=0 read */
        if (p[2] == 1 && n > 4) {
            uint16_t len = n - 4;
            if (len >= sizeof dev_name) {
                len = sizeof dev_name - 1;
            }
            memcpy(dev_name, &p[3], len);
            dev_name[len] = 0;
            ESP_LOGI(TAG, "name set to '%s' (GAP name unchanged in the simulator)", dev_name);
        }
        uint8_t f[2 + sizeof dev_name + 1] = {0xAA, 0x06};
        uint16_t len = strlen(dev_name);
        memcpy(&f[2], dev_name, len);
        f[2 + len] = 0xFF;
        picpak_send(CHR_CONTROL, f, 3 + len);
        return;
    }
    case 0x07: /* CONFIG: refresh_time(u32 LE) at pkt[2..5], icebox at pkt[7] */
        if (n < 9) {
            send_error(CHR_CONTROL, type, RC_TOO_SHORT);
            return;
        }
        refresh_time = le32(&p[2]);
        icebox = p[7];
        ESP_LOGI(TAG, "config: refresh_time=%lu icebox=%u", (unsigned long)refresh_time, icebox);
        return;
    case 0x08: { /* DEVICE VERSION (cmd 2) -> [sim] on FF02:
                  * AA 08 bat_mv(u16) pct hwlen hw swlen sw snlen sn FF */
        if (p[2] != 2) {
            send_error(CHR_CONTROL, type, RC_UNKNOWN_CMD);
            return;
        }
        uint8_t f[96];
        uint16_t o = 0;
        f[o++] = 0xAA;
        f[o++] = 0x08;
        f[o++] = (uint8_t)3900;
        f[o++] = (uint8_t)(3900 >> 8);
        f[o++] = 87;
        const char *fields[] = {HW_VERSION, SW_VERSION, SERIAL};
        for (int i = 0; i < 3; i++) {
            uint8_t len = (uint8_t)strlen(fields[i]);
            f[o++] = len;
            memcpy(&f[o], fields[i], len);
            o += len;
        }
        f[o++] = 0xFF;
        picpak_send(CHR_IMAGE, f, o);
        return;
    }
    case 0x09: { /* CAPABILITY -> 14 bytes on FF02. Values from the reference;
                  * [sim] field order: legacy(u8) max(u16) att(u16) flags(u16) pad */
        uint8_t f[14] = {0xAA, 0x09, 3, 0xF4, 0x01, 0xBC, 0x02, 0x02, 0x02, 0, 0, 0, 0, 0xFF};
        picpak_send(CHR_IMAGE, f, sizeof f);
        return;
    }
    default:
        handle_image_op(CHR_CONTROL, p, n);
        return;
    }
}

/* ---------- OTA (FF03): simulated, never touches flash ---------- */

/* [sim] ACK: AA 1F index(u16 LE) status FF */
static void ota_ack(uint16_t index, uint8_t status)
{
    uint8_t f[] = {0xAA, 0x1F, (uint8_t)index, (uint8_t)(index >> 8), status, 0xFF};
    picpak_send(CHR_OTA, f, sizeof f);
}

static void handle_ota(const uint8_t *p, uint16_t n)
{
    uint8_t type = p[1];
    if (type == 0x10) { /* START: binsize(u32) version[26], 33 bytes */
        if (n != 33) {
            send_error(CHR_OTA, type, RC_TOO_SHORT);
            return;
        }
        if (ota.active) {
            ESP_LOGW(TAG, "Previous OTA session not finished, aborting (simulated)");
        }
        memset(&ota, 0, sizeof ota);
        ota.active = true;
        ota.size = le32(&p[2]);
        memcpy(ota.version, &p[6], 26);
        esp_rom_md5_init(&ota.md5);
        ESP_LOGI(TAG, "OTA START (simulated, no flash writes): size=%lu version='%s'",
                 (unsigned long)ota.size, ota.version);
        return; /* stock: START succeeds when no fail-ACK arrives */
    }
    if (type == 0x11) { /* DATA: index(u16) last(u8) datalen(u8) data */
        if (n < 8) {
            send_error(CHR_OTA, type, RC_TOO_SHORT);
            return;
        }
        uint16_t index = le16(&p[2]);
        uint8_t last = p[4];
        uint8_t dlen = p[5];
        if (n != dlen + 7 || dlen > 237) {
            send_error(CHR_OTA, type, RC_TOO_LARGE);
            return;
        }
        if (!ota.active) {
            ESP_LOGW(TAG, "Received DATA before START, ignoring");
            ota_ack(index, OTA_NO_SESSION);
            return;
        }
        if (index != ota.next_index) {
            ota_ack(index, OTA_SEQUENCE);
            return;
        }
        if (ota.received + dlen > ota.size) {
            ota_ack(index, OTA_OVERFLOW);
            ota.active = false;
            return;
        }
        esp_rom_md5_update(&ota.md5, &p[6], dlen);
        ota.received += dlen;
        ota.next_index++;
        ota_ack(index, OTA_OK);
        if (last) {
            uint8_t md5[16];
            char hex[33];
            esp_rom_md5_final(md5, &ota.md5);
            for (int i = 0; i < 16; i++) {
                sprintf(&hex[i * 2], "%02x", md5[i]);
            }
            ESP_LOGI(TAG, "OTA complete (simulated, not installed, no reboot): %lu/%lu bytes md5=%s",
                     (unsigned long)ota.received, (unsigned long)ota.size, hex);
            ota.active = false;
        }
        return;
    }
    ESP_LOGW(TAG, "Unknown OTA packet type: 0x%02X", type);
    send_error(CHR_OTA, type, RC_UNKNOWN_CMD);
}

/* ---------- entry points ---------- */

int picpak_handle_write(int chr, const uint8_t *data, uint16_t len)
{
    if (len == 0 || data[0] != 0xAA) {
        return 0;
    }
    if (len < 4) {
        send_error(chr, len > 1 ? data[1] : 0, RC_TOO_SHORT);
        return 1;
    }
    if (data[len - 1] != 0xFF) {
        send_error(chr, data[1], RC_BAD_TAIL);
        return 1;
    }
    uint8_t type = data[1];
    if (chr == CHR_OTA) {
        handle_ota(data, len);
        return 1;
    }
    if (chr == CHR_CONTROL && type >= 0x06 && type <= 0x09) {
        handle_control_op(data, len);
        return 1;
    }
    bool accepted = false;
    for (size_t i = 0; i < sizeof ACCEPTED_TYPES; i++) {
        accepted |= ACCEPTED_TYPES[i] == type;
    }
    if (!accepted) {
        send_error(chr, type, RC_BAD_TYPE);
        return 1;
    }
    handle_image_op(chr, data, len);
    return 1;
}

void picpak_on_disconnect(void)
{
    staging_complete = false;
    staging_len = 0;
    staging_next_idx = 0;
    if (ota.active) {
        ESP_LOGW(TAG, "OTA session dropped on disconnect (simulated)");
        ota.active = false;
    }
}

void picpak_init(void)
{
    staging = heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_8BIT);
    for (int i = 0; i < SLOT_COUNT; i++) {
        slots[i].data = heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_8BIT);
    }
    if (staging == NULL || slots[SLOT_COUNT - 1].data == NULL) {
        ESP_LOGE(TAG, "not enough RAM for image slots");
        abort();
    }
    const esp_timer_create_args_t args = {.callback = display_done, .name = "display"};
    ESP_ERROR_CHECK(esp_timer_create(&args, &display_timer));
    ESP_LOGI(TAG, "V0.5.0 protocol simulator ready: %d RAM slots, free heap %u",
             SLOT_COUNT, (unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT));
}
