// The motion sensor on a computer: one made of code, as its data sheet describes it, read by the frame's own code.
// Answers 0 when every measurement arrives once and in order, also after some were lost, and when the sensor goes
// back to watching in its sleep; otherwise the number of the check that failed.
#include <stdbool.h>
#include <string.h>
#include "board.h"
#include "driver/spi_master.h"
#include "esp_timer.h"
#include "freertos/task.h"
#include "motion.h"

enum { CTRL3 = 0x08, CTRL5 = 0x0A, WHO = 0x0F, XL = 0x10, SRC = 0x1B, STATUS = 0x3A, DATA = 0x3E };
#define ROOM 2046   // numbers it can keep

static uint8_t s_reg[128] = {[WHO] = 0x6A};
static int16_t s_kept[ROOM];
static int s_first, s_count, s_part, s_wrong;   // s_part: which of x, y, z is the oldest one
static bool s_lost;
static int64_t s_since;
static int s_made;   // measurement n is n, -n, 4096: so it shows what is missing or turned around

static void wrong(int why) { if (!s_wrong) s_wrong = why; }

static int16_t take(void) {
    if (!s_count) { wrong(1); return 0; }   // the data sheet forbids it
    int16_t value = s_kept[s_first];
    s_first = (s_first + 1) % ROOM;
    s_count--;
    s_part = (s_part + 1) % 3;
    return value;
}

static void keep(int16_t value) {
    if (s_count == ROOM) { take(); s_lost = true; }
    s_kept[(s_first + s_count++) % ROOM] = value;
}

static void measure(void) {
    int64_t now = esp_timer_get_time();
    if (s_reg[XL] >> 4 != 7) { s_since = now; return; }
    for (; now - s_since >= 1200; s_since += 1200, s_made++) {
        if ((s_reg[CTRL5] & 7) != 6 || (s_reg[CTRL5] >> 3 & 15) != 7 || s_reg[CTRL3] != 1) continue;
        keep((int16_t)s_made); keep((int16_t)-s_made); keep(4096);
    }
}

static void put(uint8_t reg, uint8_t value) {
    if (reg == XL && value != s_reg[XL] && (s_reg[CTRL5] & 7)) wrong(2);   // not while it keeps measurements
    if (reg == CTRL5 && !(value & 7)) { s_count = s_part = 0; s_lost = false; }
    s_reg[reg] = value;
}

esp_err_t sensor_transfer(spi_transaction_t *t) {
    const uint8_t *out = t->tx_buffer;
    uint8_t *in = t->rx_buffer, reg = out[0] & 0x7F;
    size_t n = t->length / 8 - 1;
    if (n > 63) wrong(3);   // no more without DMA
    measure();
    uint8_t status[4] = {(uint8_t)s_count, (uint8_t)(s_count >> 8 | (s_count ? 0 : 0x10) | (s_lost ? 0x40 : 0)),
                         (uint8_t)s_part, 0};
    for (size_t i = 0; i < n; i++) {
        if (!(out[0] & 0x80)) put(reg + i, out[1 + i]);
        else if (reg == DATA) { if (i % 2 == 0) { int16_t v = take(); in[1 + i] = (uint8_t)v; in[2 + i] = (uint8_t)(v >> 8); } }
        else if (reg >= STATUS && reg + i < STATUS + 4) in[1 + i] = status[reg - STATUS + i];
        else in[1 + i] = s_reg[reg + i];
        if (out[0] & 0x80 && reg + i == SRC) s_reg[SRC] = 0;
    }
    if (out[0] & 0x80 && reg == DATA) s_lost = false;
    return ESP_OK;
}

static int16_t s_got[128][3];

// How many measurements there are after this long, if they follow the one before; below zero when they do not.
static int next(uint32_t ms, int most, int *last) {
    vTaskDelay(ms);
    int n = motion_read(s_got, most);
    for (int i = 0; i < n; i++) {
        if (s_got[i][1] != -s_got[i][0] || s_got[i][2] != 4096) return -10;
        if (*last >= 0 && s_got[i][0] != *last + 1) return -11;
        *last = s_got[i][0];
    }
    return n;
}

int try_motion(void) {
    int last = -1, n, sum = 0;
    if (!motion_arm() || s_reg[XL] != 0x20 || s_reg[CTRL5]) return 10;
    s_reg[SRC] = 0x08;
    if (!motion_felt() || motion_felt()) return 11;
    if (!motion_listen() || s_reg[XL] != 0x7C) return 12;
    for (int i = 0; i < 400; i++, sum += n)
        if ((n = next(50, 128, &last)) < 41 || n > 42) return 13;
    if (sum < 16600) return 14;
    // More than fits in one go comes in the next ones.
    if (next(300, 128, &last) != 128 || next(0, 128, &last) < 120 || next(0, 128, &last) > 5) return 15;
    // So long away that the oldest ones are gone: it says so, and what follows is whole again.
    if (next(2000, 128, &last) != -1) return 16;
    last = -1;
    if (next(50, 128, &last) != 128 || next(0, 128, &last) != 128) return 17;
    // It begins in the middle of a measurement.
    for (int gone = 1; gone < 3; gone++) {
        while (next(0, 128, &last) > 0) { }
        vTaskDelay(20);
        measure();
        for (int i = 0; i < gone; i++) take();
        if (motion_read(s_got, 128) != -1) return 18;
        last = -1;
        if (next(50, 128, &last) < 41) return 19;
    }
    if (!motion_arm() || s_reg[XL] != 0x20 || s_reg[CTRL5] || s_count) return 20;
    s_reg[SRC] = 0x08;
    if (!motion_arm() || motion_felt()) return 21;   // what was felt before does not wake the frame
    s_reg[WHO] = 0;
    if (motion_listen() || motion_read(s_got, 128) != -1 || motion_arm()) return 22;
    s_reg[WHO] = 0x6A;
    return s_wrong;
}
