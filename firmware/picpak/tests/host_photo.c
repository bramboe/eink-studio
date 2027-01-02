// Draw a photo in 16 shades on a panel made of code, which is strict about what it gets, and let things go wrong at
// every step. Answers 0 when the panel always gets exactly what was tried on a real one, and a frame always finds its
// way back to four inks; otherwise the number of the check that failed.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "board.h"
#include "config_store.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "epd_driver.h"
#include "epd_photo.h"
#include "photo16.h"
#include "photo16_tables.h"

esp_err_t sensor_transfer(spi_transaction_t *t);   // host_motion.c; it is on the same lines

// ---------- the panel ----------
typedef struct { uint8_t reg[256][8]; uint8_t set[256]; bool power, asleep, awake; } panel_t;
static panel_t s_panel_now;
static uint8_t s_dots[EPD_FB_BYTES], s_wave[600], s_cmd, s_id[3] = {6, 1, 1};
static size_t s_dot_count, s_wave_count, s_data_count;
static int s_pins[32], s_refreshes, s_wrong, s_stuck_at = -1, s_fail_in = -1;
static bool s_stuck;
static int64_t s_now;
// Filled at every refresh.
typedef struct { bool own_table, slept; uint8_t dots[EPD_FB_BYTES], wave[600]; size_t waves; } seen_t;
static seen_t s_seen[8];

static void wrong(int why) { if (!s_wrong) s_wrong = why; }

static void refresh(void) {
    static const uint8_t VOLTS[] = {0x07, 0x00, 0x2C, 0x14, 0x78, 0x2C}, OWN[] = {0x07, 0x00};
    panel_t *p = &s_panel_now;
    if (s_refreshes >= 8) { wrong(101); return; }
    seen_t *seen = &s_seen[s_refreshes];
    memset(seen, 0, sizeof *seen);
    if (!p->power || s_dot_count != EPD_FB_BYTES) wrong(102);
    seen->own_table = p->reg[0x00][1] & 0x80;
    if (p->reg[0x00][0] != 0x07 || p->reg[0x00][1] != (seen->own_table ? 0xA9 : 0x29)) wrong(103);
    if (p->reg[0x30][0] != (seen->own_table ? 0x07 : 0x08)) wrong(104);
    if (p->set[0x01] != (seen->own_table ? 6 : 2)) wrong(105);
    if (memcmp(p->reg[0x01], seen->own_table ? VOLTS : OWN, p->set[0x01])) wrong(106);
    if (s_wave_count != (seen->own_table ? 536 : 0)) wrong(107);
    if (p->reg[0x61][0] != 1 || p->reg[0x61][1] != 0x90 || p->reg[0x61][3] != 0x2C || p->reg[0x50][0] != 0x37) wrong(108);
    memcpy(seen->dots, s_dots, sizeof s_dots);
    memcpy(seen->wave, s_wave, sizeof s_wave);
    seen->waves = s_wave_count;
    if (s_refreshes == s_stuck_at) s_stuck = true;
    s_refreshes++;
}

static void get(uint8_t value, bool is_data) {
    panel_t *p = &s_panel_now;
    if (!p->awake || p->asleep) { wrong(110); return; }
    if (!is_data) {
        s_cmd = value; s_data_count = 0;
        if (value == 0x04) p->power = true;
        if (value == 0x10) s_dot_count = 0;
        if (value == 0x20) s_wave_count = 0;
        return;
    }
    if (s_cmd == 0x10) { if (s_dot_count < sizeof s_dots) s_dots[s_dot_count] = value; s_dot_count++; }
    else if (s_cmd == 0x20) { if (s_wave_count < sizeof s_wave) s_wave[s_wave_count] = value; s_wave_count++; }
    else if (s_data_count < 8) { p->reg[s_cmd][s_data_count] = value; p->set[s_cmd] = (uint8_t)(s_data_count + 1); }
    s_data_count++;
    if (s_cmd == 0x12) refresh();
    if (s_cmd == 0x02) p->power = false;
    if (s_cmd == 0x07) {
        if (value != 0xA5 || p->power) wrong(111);
        p->asleep = true;
        if (s_refreshes) s_seen[s_refreshes - 1].slept = true;
    }
}

// The lines, one by one: how the panel is asked who it is.
static uint8_t s_shift;
static int s_bits, s_answer_bit = -1;
esp_err_t gpio_set_level(int pin, uint32_t level) {
    int before = s_pins[pin];
    s_pins[pin] = (int)level;
    if (pin == PIN_EPD_RST && !level) {
        memset(&s_panel_now, 0, sizeof s_panel_now);
        s_stuck = false; s_dot_count = s_wave_count = 0;
    }
    if (pin == PIN_EPD_RST && level && !before) s_panel_now.awake = true;
    if (pin == PIN_EPD_CS) { s_bits = 0; if (level && s_answer_bit > 0) s_answer_bit = -1; }
    if (pin == PIN_EPD_SCLK && level && !before && !s_pins[PIN_EPD_CS]) {
        if (!s_pins[PIN_MOTION_CS]) wrong(112);
        if (s_answer_bit >= 0 && s_pins[PIN_EPD_DC]) {
            s_pins[PIN_EPD_MOSI] = s_answer_bit < 24 ? s_id[s_answer_bit / 8] >> (7 - s_answer_bit % 8) & 1 : 1;
            s_answer_bit++;
        } else {
            s_shift = (uint8_t)(s_shift << 1 | s_pins[PIN_EPD_MOSI]);
            if (++s_bits == 8) {
                if (s_shift == 0x70 && !s_pins[PIN_EPD_DC]) s_answer_bit = 0;
                else get(s_shift, s_pins[PIN_EPD_DC]);
            }
        }
    }
    return ESP_OK;
}
int gpio_get_level(int pin) { return pin == PIN_EPD_BUSY ? !s_stuck : s_pins[pin]; }
esp_err_t gpio_config(const gpio_config_t *config) { (void)config; return ESP_OK; }
esp_err_t gpio_set_direction(int pin, int mode) { (void)pin; (void)mode; return ESP_OK; }
void esp_rom_delay_us(uint32_t us) { s_now += us; }
void vTaskDelay(uint32_t ms) { s_now += ms * 1000LL; }
int64_t esp_timer_get_time(void) { return s_now; }
const char *esp_err_to_name(esp_err_t err) { (void)err; return ""; }
esp_err_t spi_bus_initialize(int host, const spi_bus_config_t *bus, int dma) {
    (void)host; (void)bus; (void)dma; return ESP_OK;
}
esp_err_t spi_bus_add_device(int host, const spi_device_interface_config_t *dev, spi_device_handle_t *out) {
    (void)host; *out = (spi_device_handle_t)(dev->spics_io_num == PIN_MOTION_CS ? 2L : 1L); return ESP_OK;
}
esp_err_t spi_bus_remove_device(spi_device_handle_t device) { (void)device; return ESP_OK; }
esp_err_t spi_bus_free(int host) { (void)host; return ESP_OK; }
esp_err_t spi_device_polling_transmit(spi_device_handle_t device, spi_transaction_t *t) {
    if (device == (spi_device_handle_t)2L) return sensor_transfer(t);
    if (s_fail_in >= 0 && s_fail_in-- == 0) return ESP_FAIL;
    if (t->length > 512 * 8) wrong(113);
    for (size_t i = 0; i < t->length / 8; i++) get(((const uint8_t *)t->tx_buffer)[i], s_pins[PIN_EPD_DC]);
    return ESP_OK;
}

// ---------- what the frame remembers ----------
static uint8_t s_past;
uint8_t config_get_waveform(uint8_t fallback) { return fallback; }
uint8_t config_get_photo16(void) { return s_past; }
esp_err_t config_set_photo16(uint8_t past) { s_past = past; return ESP_OK; }

// ---------- the checks ----------
static uint8_t s_photo[PHOTO16_BYTES], s_four[EPD_FB_BYTES];

static void fresh(void) { s_refreshes = s_wrong = 0; s_stuck_at = s_fail_in = -1; s_stuck = false; }

static int code_at(const uint8_t *dots, size_t dot) { return dots[dot / 4] >> (6 - 2 * (dot % 4)) & 3; }
static int shade_at(size_t dot) {
    uint8_t two = s_photo[PHOTO16_DOTS_AT + dot / 2];
    return dot % 2 ? two & 15 : two >> 4;
}

static int check_drawing(void) {
    fresh();
    if (epd_photo_present(s_photo) != ESP_OK || s_wrong || s_refreshes != 1 + PHOTO16_PASSES || s_past) return 1;
    for (int r = 0; r < s_refreshes; r++) {
        if (s_seen[r].own_table != (r > 0) || !s_seen[r].slept) return 2;
        if (r && memcmp(s_seen[r].wave, PHOTO16_WAVE[r - 1], PHOTO16_TABLE)) return 3;
    }
    for (size_t dot = 0; dot < EPD_W * EPD_H; dot++) {
        int shade = shade_at(dot);
        if (code_at(s_seen[0].dots, dot) != PHOTO16_INK[shade]) return 4;
        int pulses = 0;
        for (int p = 0; p < PHOTO16_PASSES; p++) {
            int pulse = code_at(s_seen[1 + p].dots, dot);
            if (pulse != PHOTO16_PULSE[p][shade]) return 5;
            pulses += pulse != 0;
        }
        if (pulses > 1) return 6;   // a dot is only touched once
    }
    return 0;
}

int try_photo(const char *path) {
    FILE *in = fopen(path, "rb");
    size_t n = in ? fread(s_photo, 1, sizeof s_photo, in) : 0;
    if (in) fclose(in);
    memset(s_four, 0x1B, sizeof s_four);
    if (n != sizeof s_photo || !photo16_good(s_photo, n)) return 10;

    // Another panel, or a line that answers nonsense, never gets a pulse.
    fresh();
    s_id[1] = 2;
    if (epd_photo_known() || epd_photo_present(s_photo) != ESP_ERR_INVALID_STATE || s_refreshes || s_wrong) return 11;
    return 0;
}

// Run in a new process: the frame asks its panel once, and remembers.
int try_photo_panel(const char *path) {
    s_id[1] = 1;
    FILE *in = fopen(path, "rb");
    size_t n = in ? fread(s_photo, 1, sizeof s_photo, in) : 0;
    if (in) fclose(in);
    if (!photo16_good(s_photo, n)) return 20;
    memset(s_four, 0x1B, sizeof s_four);
    fresh();
    if (!epd_photo_known() || !s_panel_now.asleep || s_wrong) return 21;
    int bad = check_drawing();
    if (bad) return bad;

    // Damage anywhere is refused before the panel hears of it.
    fresh();
    for (size_t at = 0; at < sizeof s_photo; at += at < 20 ? 1 : 997) {
        s_photo[at] ^= 0x10;
        if (photo16_good(s_photo, sizeof s_photo) || epd_photo_present(s_photo) == ESP_OK || s_past) return 22;
        s_photo[at] ^= 0x10;
    }
    if (photo16_good(s_photo, sizeof s_photo - 1) || photo16_good(NULL, sizeof s_photo) || s_refreshes) return 23;

    // The panel hangs in any of the refreshes: first the normal one, before another photo.
    for (int at = 0; at <= PHOTO16_PASSES; at++) {
        fresh();
        s_stuck_at = at;
        if (epd_photo_present(s_photo) == ESP_OK || s_wrong || s_refreshes != at + 1) return 24;
        if (!s_panel_now.asleep || s_panel_now.power) return 25;
        if (epd_photo_ready() || epd_photo_present(s_photo) != ESP_ERR_INVALID_STATE) return 26;
        fresh();
        if (epd_present(s_four) != ESP_OK || s_wrong || s_seen[0].own_table) return 27;
        if (memcmp(s_seen[0].dots, s_four, sizeof s_four) || !epd_photo_ready() || epd_photo_stopped()) return 28;
        bad = check_drawing();   // and a good one takes the failure away
        if (bad) return 30 + bad;
    }

    // A transfer fails, at every moment there is one.
    for (int at = 0, whole = 0; !whole; at += at < 60 ? 1 : 37) {
        fresh();
        s_fail_in = at;
        whole = epd_photo_present(s_photo) == ESP_OK;
        if (whole != (s_fail_in >= 0) || (s_past != 0) == whole || epd_photo_ready() != whole) return 40;
        if (!whole && !s_panel_now.asleep) return 41;
        fresh();
        if (epd_present(s_four) != ESP_OK || !epd_photo_ready()) return 42;
        s_past = 0;
    }

    // The power fails: nothing is left but the note.
    s_past = photo16_begun(0);
    if (epd_photo_ready()) return 50;

    // Three times in a row is enough, whatever happens in between.
    s_past = 0;
    for (int time = 1; time <= PHOTO16_TRIES; time++) {
        fresh();
        s_stuck_at = 2;
        if (epd_photo_present(s_photo) == ESP_OK || photo16_failures(s_past) != time) return 51;
        fresh();
        if (epd_present(s_four) != ESP_OK || epd_photo_ready() == (time == PHOTO16_TRIES)) return 52;
    }
    if (!epd_photo_stopped()) return 53;
    fresh();
    if (epd_photo_present(s_photo) == ESP_OK || s_refreshes) return 54;
    epd_photo_forgive();
    if (epd_photo_stopped() || !epd_photo_ready()) return 55;
    // Forgiving does not skip the normal refresh.
    s_past = photo16_begun(0);
    epd_photo_forgive();
    if (epd_photo_ready() || epd_photo_stopped()) return 56;
    return 0;
}
