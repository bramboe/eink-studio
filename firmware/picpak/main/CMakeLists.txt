idf_component_register(
    SRCS "main.c" "app_link.c" "config_store.c" "frame_name.c" "origin.c" "setup.c" "setup_code.c" "setup_guard.c" "setup_wifi.c" "wifi_manager.c"
         "screens.c" "screen_compose.c" "framebuf.c" "epd_driver.c" "power.c" "lowbatt.c" "led.c"
    INCLUDE_DIRS "."
    EMBED_FILES "assets/screen_setup.bin" "assets/screen_ready.bin" "assets/screen_battery.bin"
    REQUIRES app_update bt mbedtls protocomm esp_timer esp_event driver nvs_flash esp_wifi esp_netif esp_http_client json
             esp_adc esp_hw_support)
