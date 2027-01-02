#!/bin/bash
# Build host_frame with the ESP-IDF sources PlatformIO downloaded: build_host.sh OUT_DIR
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$1
idf=${IDF_PATH:-$HOME/.platformio/packages/framework-espidf}/components
mkdir -p "$out/stub" "$out/o"
cat > "$out/stub/esp_err.h" <<'H'
#pragma once
#include <stdint.h>
#include <sys/types.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_NO_MEM 0x101
#define ESP_ERR_INVALID_ARG 0x102
#define ESP_ERR_INVALID_STATE 0x103
#define ESP_ERR_TIMEOUT 0x107
const char *esp_err_to_name(esp_err_t err);
H
cat > "$out/stub/esp_log.h" <<'H'
#pragma once
#define ESP_LOG_DEBUG 4
#define ESP_LOGE(t, ...) ((void)(t))
#define ESP_LOGW(t, ...) ((void)(t))
#define ESP_LOGI(t, ...) ((void)(t))
#define ESP_LOGD(t, ...) ((void)(t))
#define ESP_LOG_BUFFER_HEX_LEVEL(t, b, l, v) ((void)(t))
H
cat > "$out/stub/esp_check.h" <<'H'
#pragma once
#define ESP_RETURN_ON_FALSE(a, err, tag, ...) do { if (!(a)) return err; } while (0)
H
cat > "$out/stub/esp_event.h" <<'H'
#pragma once
#include <stddef.h>
#define portMAX_DELAY 0
typedef const char *esp_event_base_t;
#define ESP_EVENT_DECLARE_BASE(x) extern esp_event_base_t const x
#define ESP_EVENT_DEFINE_BASE(x) esp_event_base_t const x = #x
static inline int esp_event_post(esp_event_base_t b, int i, const void *d, size_t n, int w) {
    (void)b; (void)i; (void)d; (void)n; (void)w; return 0;
}
H
cat > "$out/stub/esp_random.h" <<'H'
#pragma once
#include <stdlib.h>
static inline void esp_fill_random(void *b, size_t n) { arc4random_buf(b, n); }
H
cat > "$out/stub/endian.h" <<'H'
#pragma once
#define htobe32(x) __builtin_bswap32(x)
#define be32toh(x) __builtin_bswap32(x)
H
# The panel of host_photo.c.
mkdir -p "$out/stub/driver" "$out/stub/freertos"
cat > "$out/stub/driver/gpio.h" <<'H'
#pragma once
#include <stdint.h>
#include "esp_err.h"
typedef int gpio_num_t;
typedef struct { uint64_t pin_bit_mask; int mode, pull_down_en; } gpio_config_t;
enum { GPIO_MODE_INPUT, GPIO_MODE_OUTPUT, GPIO_PULLDOWN_ENABLE };
esp_err_t gpio_config(const gpio_config_t *config);
esp_err_t gpio_set_level(int pin, uint32_t level);
esp_err_t gpio_set_direction(int pin, int mode);
int gpio_get_level(int pin);
H
cat > "$out/stub/driver/spi_master.h" <<'H'
#pragma once
#include <stddef.h>
#include "esp_err.h"
typedef void *spi_device_handle_t;
typedef struct { size_t length; const void *tx_buffer; void *rx_buffer; } spi_transaction_t;
typedef struct { int mosi_io_num, miso_io_num, sclk_io_num, quadwp_io_num, quadhd_io_num, max_transfer_sz; } spi_bus_config_t;
typedef struct { int clock_speed_hz, mode, spics_io_num, queue_size; } spi_device_interface_config_t;
enum { SPI2_HOST, SPI_DMA_CH_AUTO, SPI_DMA_DISABLED };
esp_err_t spi_bus_initialize(int host, const spi_bus_config_t *bus, int dma);
esp_err_t spi_bus_add_device(int host, const spi_device_interface_config_t *dev, spi_device_handle_t *out);
esp_err_t spi_bus_remove_device(spi_device_handle_t device);
esp_err_t spi_bus_free(int host);
esp_err_t spi_device_polling_transmit(spi_device_handle_t device, spi_transaction_t *t);
H
cat > "$out/stub/freertos/FreeRTOS.h" <<'H'
#pragma once
#include <stdint.h>
typedef uint32_t TickType_t;
#define pdMS_TO_TICKS(ms) (ms)
H
printf '#pragma once\n#include <stdint.h>\nvoid vTaskDelay(uint32_t ms);\n' > "$out/stub/freertos/task.h"
printf '#pragma once\n#include <stdint.h>\nint64_t esp_timer_get_time(void);\n' > "$out/stub/esp_timer.h"
printf '#pragma once\n#include <stdint.h>\nvoid esp_rom_delay_us(uint32_t us);\n' > "$out/stub/esp_rom_sys.h"
printf '#pragma once\n#define RTC_DATA_ATTR\n' > "$out/stub/esp_attr.h"
pc=$idf/protocomm
inc=(-I"$out/stub" -I"$here/../main" -I"$pc/include/security" -I"$pc/include/crypto/srp6a" -I"$pc/include/common"
     -I"$pc/proto-c" -I"$pc/src/crypto/srp6a" -I"$idf/protobuf-c/protobuf-c" -I"$idf/mbedtls/mbedtls/include")
sources=("$here/host_frame.c" "$here/../main/setup_code.c" "$here/../main/frame_name.c" "$here/../main/setup_guard.c" "$here/../main/vault.c" "$here/../main/ble_seal.c" "$here/../main/network_box.c" "$here/../main/update_check.c" "$here/host_vault.c" "$here/../main/image_store.c" "$here/host_image.c" "$here/../main/photo16.c" "$here/../main/epd_photo.c" "$here/../main/epd_driver.c" "$here/host_photo.c" "$here/../main/motion.c" "$here/host_motion.c" "$here/../main/screen_compose.c"
         "$pc/src/security/security2.c" "$pc"/src/crypto/srp6a/*.c "$pc/proto-c/session.pb-c.c" "$pc/proto-c/sec0.pb-c.c"
         "$pc/proto-c/sec1.pb-c.c" "$pc/proto-c/sec2.pb-c.c" "$pc/proto-c/constants.pb-c.c"
         "$idf/protobuf-c/protobuf-c/protobuf-c/protobuf-c.c" "$idf"/mbedtls/mbedtls/library/*.c)
export out; export INC="${inc[*]}"
i=0
for s in "${sources[@]}"; do i=$((i + 1)); printf '%s\0%s\0' "$s" "$out/o/$i.o"; done |
    xargs -0 -n 2 -P 4 sh -c 'cc -w -O1 -DCONFIG_ESP_PROTOCOMM_SUPPORT_SECURITY_VERSION_2=1 -std=gnu11 '"$(printf '"%s" ' "${inc[@]}")"' -c "$0" -o "$1"'
cc "$out"/o/*.o -o "$out/host_frame"
