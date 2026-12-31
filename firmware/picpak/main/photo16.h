// photo16.h - a photo in 16 shades: what is in the image, and when to draw one.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
// The image has the layout of PPC1 of picpak-tesserae-client by varanu5: "PPC1", the letter of the set of shades,
// three zeros, a CRC-32 (little-endian) of those eight bytes and the dots, then two dots a byte, the left one first,
// from the bottom row up. The app makes it, see render/shades.py there.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "board.h"

#define PHOTO16_DOTS_AT 12u
#define PHOTO16_BYTES   (PHOTO16_DOTS_AT + 2u * EPD_FB_BYTES)

bool photo16_good(const uint8_t *photo, size_t len);   // ours, whole and undamaged

// `n` bytes for the panel, four dots each, from byte `from` of the EPD_FB_BYTES it wants.
void photo16_inks(const uint8_t *photo, size_t from, uint8_t *out, size_t n);               // what a dot starts from
void photo16_pulses(const uint8_t *photo, int pass, size_t from, uint8_t *out, size_t n);   // its pulse in this pass

// How drawing went, in one byte that is kept while the frame is off: a failure can also be a restart. It is written
// before the first pulse and cleared after the last one.
#define PHOTO16_TRIES 3
#define PHOTO16_BUSY  0x80   // it began and did not end, so the panel needs its normal refresh first
static inline uint8_t photo16_failures(uint8_t past) { return past & 0x7F; }
static inline bool photo16_stopped(uint8_t past) { return photo16_failures(past) >= PHOTO16_TRIES; }
static inline bool photo16_may(uint8_t past) { return !(past & PHOTO16_BUSY) && !photo16_stopped(past); }
static inline uint8_t photo16_begun(uint8_t past) { return PHOTO16_BUSY | (uint8_t)(photo16_failures(past) + 1); }
static inline uint8_t photo16_refreshed(uint8_t past) { return photo16_failures(past); }   // the normal one, well done
static inline uint8_t photo16_forgiven(uint8_t past) { return past & PHOTO16_BUSY; }       // turned off in the app
