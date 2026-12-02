#pragma once

#include <stdint.h>

/* PicPak V0.5.0 stock BLE protocol simulator (see reference/ble-protocol.md).
 *
 * Frame: AA | type | payload | FF. Characteristic index: 0 = FF01 (control),
 * 1 = FF02 (image), 2 = FF03 (OTA).
 *
 * Responses whose byte layout is not documented in the reference are
 * simulator-defined; they are marked [sim] in picpak_proto.c and in the
 * README. The OTA path only counts and hashes data: it never writes flash
 * and never reboots. */

/* Send a frame to the connected client on characteristic `chr` (0..2).
 * Implemented in main.c (notify or indicate, whichever the client enabled). */
int picpak_send(int chr, const uint8_t *data, uint16_t len);

/* Handle one written value. Returns 1 if it was a PicPak frame (0xAA lead
 * byte), 0 if the caller should treat it as a raw test write. */
int picpak_handle_write(int chr, const uint8_t *data, uint16_t len);

/* Reset per-connection state (staging, OTA session) on disconnect. */
void picpak_on_disconnect(void);

void picpak_init(void);
