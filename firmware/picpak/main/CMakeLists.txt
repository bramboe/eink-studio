idf_component_register(
    SRCS "main.c" "ahead.c" "app_link.c" "ble_link.c" "ble_seal.c" "config_store.c" "crash.c" "network_box.c" "frame_name.c" "origin.c" "own_image.c" "image_store.c" "picture.c" "photo16.c" "epd_photo.c" "motion.c" "vault.c" "update_check.c" "updater.c" "setup.c" "setup_code.c" "setup_guard.c" "setup_wifi.c" "wifi_manager.c"
         "screens.c" "screen_compose.c" "framebuf.c" "epd_driver.c" "power.c" "button_watch.c" "lowbatt.c" "led.c"
    INCLUDE_DIRS "."
    EMBED_FILES "assets/screen_setup.bin" "assets/screen_accepted.bin" "assets/screen_ready.bin" "assets/screen_battery.bin" "assets/screen_computer.bin" "assets/screen_charging.bin" "assets/screen_charged.bin"
    REQUIRES app_update bootloader_support esp_partition bt mbedtls protocomm esp_timer esp_event driver nvs_flash esp_wifi esp_netif esp_http_client json
             esp_adc esp_hw_support)
