// screen_compose.c - put the code and the name on a prepared screen.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
#include "screens.h"
#include "screen_glyphs.h"
#include "board.h"
#include <stddef.h>
#include <stdio.h>
#include <string.h>

// Keep in step with the app's render/frame_screens.py, which draws the prepared screens.
#define CODE_LEFT   24
#define CODE_RIGHT  376
#define CODE_TOP    106
#define CODE_BOTTOM 178
#define CODE_GAP    22     // between the two groups of three
#define NAME_X      24
#define NAME_Y      262
#define VALUE_X     130
#define VALUE_Y     116
#define VERSION_Y   142

static void black(uint8_t *fb, int x, int y) {
    if (x < 0 || x >= EPD_W || y < 0 || y >= EPD_H) return;
    fb[(size_t)(EPD_H - 1 - y) * (EPD_W / 4) + x / 4] &= (uint8_t)~(3u << (6 - 2 * (x % 4)));
}

static const screen_glyph_t *find(const screen_glyph_t *font, size_t count, char ch) {
    for (size_t i = 0; i < count; i++)
        if (font[i].ch == ch) return &font[i];
    return NULL;
}

static int put(uint8_t *fb, const screen_glyph_t *g, int x, int y) {
    if (!g) return 0;
    int stride = (g->width + 7) / 8;
    for (int row = 0; row < g->height; row++)
        for (int col = 0; col < g->width; col++)
            if (g->bits[row * stride + col / 8] & (0x80 >> (col % 8))) black(fb, x + col, y + row);
    return g->width;
}

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

static void write_at(uint8_t *fb, int x, int y, const char *text) {
    for (; *text; text++) x += put(fb, find(name_font, COUNT(name_font), *text), x, y);
}

void screen_fill(uint8_t *fb, const char *value, const char *version) {
    write_at(fb, VALUE_X, VALUE_Y, value);
    write_at(fb, VALUE_X, VERSION_Y, version);
}

void screen_minutes(char *out, size_t size, uint32_t minutes) {
    unsigned hours = (unsigned)(minutes / 60), rest = (unsigned)(minutes % 60);
    if (!minutes) out[0] = '\0';
    else if (hours) snprintf(out, size, "%u h %u min", hours, rest);
    else snprintf(out, size, "%u min", rest);
}

void screen_compose(uint8_t *fb, const uint8_t *base, const char *code, const char *name) {
    memcpy(fb, base, EPD_FB_BYTES);
    if (code) {
        int width = CODE_GAP, height = code_font[0].height;
        for (const char *c = code; *c; c++) {
            const screen_glyph_t *g = find(code_font, COUNT(code_font), *c);
            if (g) width += g->width;
        }
        int x = (CODE_LEFT + CODE_RIGHT - width) / 2, y = (CODE_TOP + CODE_BOTTOM - height) / 2;
        for (int i = 0; code[i]; i++) {
            if (i == 3) x += CODE_GAP;
            x += put(fb, find(code_font, COUNT(code_font), code[i]), x, y);
        }
    }
    if (name) write_at(fb, NAME_X, NAME_Y, name);
}
