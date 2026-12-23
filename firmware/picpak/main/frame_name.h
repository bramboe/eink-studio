#pragma once
#include <stddef.h>
#include <stdint.h>

// The name in the router's client list: "picpak-red-fe3a", or "picpak-fe3a" when the serial number does not
// say the colour. The end is that of the Bluetooth address, which the app shows as well.
void frame_name(char *out, size_t size, const char *serial, const uint8_t bluetooth_mac[6]);
