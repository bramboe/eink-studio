// motion.c - see motion.h.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// That this sensor can wake a PicPak, and on which pins, was shown by Alexander Kohlhofer's picpak-semiotic (AGPL-3.0).
#include "motion.h"
#include "board.h"

#include <string.h>
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "motion";

// LSM6DS3TR-C registers.
#define FIFO_CTRL3  0x08
#define FIFO_CTRL5  0x0A
#define WHO_AM_I    0x0F
#define CTRL1_XL    0x10
#define CTRL2_G     0x11
#define CTRL6_C     0x15
#define WAKE_UP_SRC 0x1B
#define FIFO_STATUS 0x3A   // four registers: how much there is, and where in x, y, z it begins
#define FIFO_DATA   0x3E   // reading on keeps giving the next measurement
#define TAP_CFG     0x58
#define WAKE_UP_THS 0x5B
#define WAKE_UP_DUR 0x5C
#define MD1_CFG     0x5E
#define IT_IS       0x6A
#define MOVED       0x08

// 26 measurements a second in the low-power mode, 14 uA, so it can watch all the time. The interrupt stays until it is
// read.
static const uint8_t WATCH[][2] = {
    {FIFO_CTRL5, 0x00},    // keep no measurements
    {CTRL6_C, 0x10},       // low power
    {CTRL2_G, 0x00},       // no gyroscope
    {CTRL1_XL, 0x20},      // 26 Hz, 2 g
    {WAKE_UP_THS, 0x04},   // 4 x 31 mg; a first guess, to be tried on real frames
    {WAKE_UP_DUR, 0x00},
    {TAP_CFG, 0x81},       // interrupts on, kept until read
    {MD1_CFG, 0x20},       // movement goes to the pin
};

// 833 a second, which are kept until they are read: enough to see a knock. That takes 150 uA, more than ten times as
// much, so only while the frame is awake. The data sheet wants them in this order.
static const uint8_t LISTEN[][2] = {
    {FIFO_CTRL5, 0x00},
    {CTRL1_XL, 0x7C},      // 833 Hz, 8 g
    {FIFO_CTRL3, 0x01},    // keep the acceleration, every measurement
    {FIFO_CTRL5, 0x3E},    // at 833 Hz; when there is no room the oldest goes
};

static spi_device_handle_t s_sensor;
static bool s_own_bus;

static void unselect(gpio_num_t pin) {
    gpio_set_level(pin, 1);
    gpio_set_direction(pin, GPIO_MODE_OUTPUT);
}

#define MOST_BYTES 60   // without DMA the chip moves 64 at a time; this is ten measurements

static bool transfer(uint8_t first, uint8_t *rest, size_t n) {
    uint8_t out[1 + MOST_BYTES] = {first}, in[1 + MOST_BYTES] = {0};
    memcpy(out + 1, rest, n);
    spi_transaction_t t = {.length = 8 * (1 + n), .tx_buffer = out, .rx_buffer = in};
    if (spi_device_polling_transmit(s_sensor, &t) != ESP_OK) return false;
    memcpy(rest, in + 1, n);
    return true;
}
static bool get_all(uint8_t reg, uint8_t *values, size_t n) { memset(values, 0, n); return transfer(0x80 | reg, values, n); }
static bool get(uint8_t reg, uint8_t *value) { return get_all(reg, value, 1); }
static bool put(uint8_t reg, uint8_t value) { return transfer(reg, &value, 1); }

static void leave(void) {
    if (s_sensor) spi_bus_remove_device(s_sensor);
    s_sensor = NULL;
    if (s_own_bus) spi_bus_free(SPI2_HOST);   // the panel driver sets the lines up for itself
    s_own_bus = false;
    unselect(PIN_MOTION_CS);
}

static bool reach(void) {
    // The panel must not listen along. Once its driver is active, that keeps the pin high itself.
    const spi_bus_config_t bus = {
        .mosi_io_num = PIN_EPD_MOSI, .miso_io_num = PIN_EPD_MISO, .sclk_io_num = PIN_EPD_SCLK,
        .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = 64,
    };
    const spi_device_interface_config_t sensor = {
        .clock_speed_hz = 1000000, .mode = 0, .spics_io_num = PIN_MOTION_CS, .queue_size = 1,
    };
    esp_err_t err = spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_DISABLED);
    s_own_bus = err == ESP_OK;
    if (s_own_bus) unselect(PIN_EPD_CS);
    if (err == ESP_OK || err == ESP_ERR_INVALID_STATE) err = spi_bus_add_device(SPI2_HOST, &sensor, &s_sensor);
    uint8_t who = 0;
    if (err == ESP_OK && get(WHO_AM_I, &who) && who == IT_IS) return true;
    ESP_LOGW(TAG, "no sensor (%s, %02x)", esp_err_to_name(err), who);
    leave();
    return false;
}

static bool watching(void) {
    uint8_t value;
    for (size_t i = 0; i < sizeof WATCH / sizeof WATCH[0]; i++)
        if (!get(WATCH[i][0], &value) || value != WATCH[i][1]) return false;
    return true;
}

bool motion_arm(void) {
    if (!reach()) return false;
    uint8_t value;
    bool ok = watching();
    if (!ok) {
        ok = true;
        for (size_t i = 0; i < sizeof WATCH / sizeof WATCH[0]; i++) ok = put(WATCH[i][0], WATCH[i][1]) && ok;
        vTaskDelay(pdMS_TO_TICKS(200));   // the first measurements differ from nothing, which looks like moving
        ok = ok && watching();
    }
    ok = ok && get(WAKE_UP_SRC, &value);
    leave();
    if (ok) {
        const gpio_config_t pin = {.pin_bit_mask = 1ULL << PIN_MOTION_INT, .mode = GPIO_MODE_INPUT,
                                   .pull_down_en = GPIO_PULLDOWN_ENABLE};
        ok = gpio_config(&pin) == ESP_OK;
    }
    return ok;
}

void motion_off(void) {
    if (!reach()) return;
    put(MD1_CFG, 0);
    put(TAP_CFG, 0);
    put(CTRL1_XL, 0);
    leave();
}

bool motion_felt(void) {
    uint8_t value = 0;
    if (!reach()) return false;
    bool ok = get(WAKE_UP_SRC, &value);
    leave();
    return ok && (value & MOVED);
}

bool motion_listen(void) {
    if (!reach()) return false;
    bool ok = true;
    for (size_t i = 0; i < sizeof LISTEN / sizeof LISTEN[0]; i++) ok = put(LISTEN[i][0], LISTEN[i][1]) && ok;
    leave();
    return ok;
}

int motion_read(int16_t (*to)[3], int most) {
    uint8_t has[4], data[MOST_BYTES];
    if (!reach()) return -1;
    bool ok = get_all(FIFO_STATUS, has, sizeof has);
    int numbers = (has[1] & 7) << 8 | has[0], next = ((has[3] & 3) << 8 | has[2]) % 3, got = 0;
    bool lost = has[1] & 0x40;
    if (ok && next && numbers >= 3 - next) {   // in the middle of a measurement: skip the rest of it
        ok = get_all(FIFO_DATA, data, 2 * (size_t)(3 - next));
        numbers -= 3 - next;
        lost = true;
    }
    int there = numbers / 3 < most ? numbers / 3 : most;
    while (ok && got < there) {
        int now = there - got < MOST_BYTES / 6 ? there - got : MOST_BYTES / 6;
        ok = get_all(FIFO_DATA, data, 6 * (size_t)now);
        for (int i = 0; ok && i < 3 * now; i++) to[got + i / 3][i % 3] = (int16_t)(data[2 * i + 1] << 8 | data[2 * i]);
        got += now;
    }
    leave();
    return ok && !lost ? got : -1;
}
