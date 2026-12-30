"""Make main/photo16_tables.h: the short pulses that turn the four inks into 16 shades.

    python firmware/picpak/tools/make_photo_tables.py

A pulse moves the ink a little and then back, so that the panel is left without a charge: that is what keeps it from
wearing out. `check` refuses a table that does not do so, and one that is not the table that was tried on a real
frame. Never loosen either to get a new pulse in: try it on a frame first, as in docs/Photo mode with 16 shades.md.

How the panel wants its table was worked out by Jonas Niesner. `encode` and `decode` are after "E-paper LUT research",
https://github.com/jonasniesner/epaper-lut-research, epdlut/bwry.py and s6.py:

  Copyright (c) 2026 Jonas Niesner

  Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
  documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
  rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
  permit persons to whom the Software is furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
  Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
  WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
  COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
  OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SHADES = ROOT / "eink_studio/app/eink_studio/render/shades_a.json"
HEADER = Path(__file__).resolve().parents[1] / "main/photo16_tables.h"

# W pushes to white with 15 V, K to black with 15 V, L to black with 7.3 V; "0" rests. The number counts frames of
# 8.38 ms. Three pulses a pass, because the panel knows four treatments a refresh and one is "leave it".
PASSES = (
    ("K4 W4", "W6 K6", "W18 K18"),
    ("W8 L16", "W4 024 L8", "W4 L8 W4 L8 W4 L8 W4 L8"),
    ("K8 060 W8", "W10 060 K10", "W3 024 W3 024 K3 024 K3"),
)
CLOCK = 0x07
VOLTS = {"W": -15.0, "K": 15.0, "L": 2.975 + 0.0991 * 0x2C, "0": 0.0}
RAILS = bytes([0x00, 0x2C, 0x78, 0x14, 0x2C, 0x00, CLOCK])
MOST_CHARGE, MOST_FRAMES = 15.0, 48  # volts x frames left over by a pulse; frames under voltage in it
# The tables that drew the test photos on 30 December 2026.
TRIED = "bd76c03aed107ffec02ef01e97624192e27f71ef5634c82779dc0ba6e63d7316"

SIZE, BLOCKS, ROWS, PAD = 535, 6, 8, 0xEF
WEIGHT = {4: 1, 7: 2, 6: 4, 1: 8, 0: 16, 3: 32, 2: 64, 5: 128}  # what each bit of a time counts for; 0 is on
FIELDS = ((5, 2), (3, 0), (1, 6))  # the bits for "white" and "black" of the three steps in a half row
LEVELS = {"0": (0, 0), "W": (1, 0), "K": (0, 1), "L": (1, 1)}


def parse(pulse: str) -> list[tuple[str, int]]:
    return [(part[0], int(part[1:])) for part in pulse.split()]


def _time(value: int) -> int:
    return 0xFF & ~sum(1 << bit for bit, weight in WEIGHT.items() if value & weight)


def _row(steps: list[tuple[str, int]]) -> list[int]:
    """Up to six steps, without the last byte: that one belongs to the next row."""
    steps = steps + [("0", 0)] * (6 - len(steps))
    out = []
    for half in (steps[:3], steps[3:]):
        level = 0xFF
        for bits, (name, _) in zip(FIELDS, half):
            for bit, on in zip(bits, LEVELS[name]):
                level &= ~(on << bit)
        out.append((level & 0xFF, [_time(n) for _, n in half], _time(1 if any(n for _, n in half) else 0)))
    (a, times_a, repeat_a), (b, times_b, repeat_b) = out
    return [a, b, *times_a, repeat_a, *times_b, repeat_b]


def encode(pulses: tuple[str, ...]) -> bytes:
    """The table for "leave it" and three pulses, which all end together."""
    steps = [parse(pulse) for pulse in pulses]
    length = max(sum(n for _, n in pulse) for pulse in steps)
    blocks = [[("0", length + 1)] for _ in range(BLOCKS)]
    for i, pulse in enumerate(steps):
        wait = length - sum(n for _, n in pulse)
        blocks[2 + i] = ([("0", wait)] if wait else []) + pulse + [("0", 1)]
    out = list(RAILS) + [_time(1)]
    for number, block in enumerate(blocks):
        rows = [block[i : i + 6] for i in range(0, len(block), 6)]
        assert len(rows) < ROWS and all(n < 128 for _, n in block)
        for i in range(ROWS):
            follows = _time(1 if i + 1 < len(rows) else 0)
            if i == ROWS - 1:
                follows = _time(1) if number < BLOCKS - 1 else PAD
            out += _row(rows[i] if i < len(rows) else []) + [follows]
    return bytes(out[:SIZE])


def decode(table: bytes) -> list[list[tuple[str, int]]]:
    """What each of the six blocks does, read back from the bytes alone."""

    def value(byte: int, short: bool = False) -> int:
        return sum(w for bit, w in WEIGHT.items() if not byte >> bit & 1 and not (short and bit == 5))

    table = table + bytes([PAD])
    names = {bits: name for name, bits in LEVELS.items()}
    blocks = []
    for number in range(BLOCKS):
        steps: list[tuple[str, int]] = []
        for row in range(ROWS):
            at = 8 + 88 * number + 11 * row
            repeat = value(table[at - 1])
            if not repeat:
                break
            once = []
            for level, times, again in ((0, 2, 5), (1, 6, 9)):
                for field, (white, black) in enumerate(FIELDS):
                    bits = (1 - (table[at + level] >> white & 1), 1 - (table[at + level] >> black & 1))
                    frames = value(table[at + times + field], short=field == 2)
                    once += [(names[bits], frames)] * (value(table[at + again]) if frames else 0)
            steps += once * repeat
        else:
            raise ValueError("a block without an end: the panel would stay busy")
        blocks.append(steps)
    return blocks


def check(tables: list[bytes]) -> None:
    for table, pulses in zip(tables, PASSES, strict=True):
        blocks = decode(table)
        lengths = {sum(n for _, n in block) for block in blocks}
        if len(table) != SIZE or len(lengths) != 1:
            raise ValueError("the blocks do not end together")
        for quiet in (0, 1, 5):
            if any(level != "0" for level, _ in blocks[quiet]):
                raise ValueError("a block that has to rest does something")
        for block, pulse in zip(blocks[2:5], pulses, strict=True):
            driven = [(level, n) for level, n in block if level != "0"]
            if driven != [step for step in parse(pulse) if step[0] != "0"]:
                raise ValueError(f"{pulse} came out differently")
            if abs(sum(VOLTS[level] * n for level, n in block)) > MOST_CHARGE:
                raise ValueError(f"{pulse} leaves a charge behind")
            if sum(n for _, n in driven) > MOST_FRAMES or block[-1][0] != "0":
                raise ValueError(f"{pulse} is too long, or does not end at rest")
    if hashlib.sha256(b"".join(tables)).hexdigest() != TRIED:
        raise ValueError("these are not the tables that were tried on a frame")


def shades() -> list[dict]:
    rows = json.loads(SHADES.read_text(encoding="utf-8"))["shades"]
    named = [None, *(pulse for group in PASSES for pulse in group)]
    for row in rows:
        plain = " ".join(part.lstrip("0") for part in (named[row["pulse"]] or "ink").split())
        if plain != row["name"].replace("(W4 L8)x4", "W4 L8 W4 L8 W4 L8 W4 L8"):
            raise ValueError(f"{SHADES.name} names another pulse: {row}")
    return rows


def header() -> str:
    tables = [encode(pulses) for pulses in PASSES]
    check(tables)
    rows = shades()

    def numbers(values, width=16) -> str:
        values = [str(v) for v in values]
        return ",\n".join("     " + ", ".join(values[i : i + width]) for i in range(0, len(values), width))

    inks = [("black", "white", "yellow", "red").index(row["ink"]) for row in rows]
    groups = [
        [row["pulse"] - 3 * p if 0 < row["pulse"] - 3 * p < 4 else 0 for row in rows]
        for p in range(len(PASSES))
    ]
    named = "\n".join(f"//   pass {i + 1}: {' | '.join(pulses)}" for i, pulses in enumerate(PASSES))
    return f"""// photo16_tables.h - made by tools/make_photo_tables.py, which also checks it. Do not change it here.
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 bramboe <https://github.com/bramboe>
//
{named}
// W: 15 V to white, K: 15 V to black, L: 7.3 V to black, 0: rest; in frames of 8.38 ms.
#pragma once
#include <stdint.h>

#define PHOTO16_PASSES 3
#define PHOTO16_TABLE  536
#define PHOTO16_CLOCK  0x{CLOCK:02X}

// The ink each shade starts from, as in a four-ink image.
static const uint8_t PHOTO16_INK[16] = {{{", ".join(map(str, inks))}}};
// Which pulse of the pass it then gets; 0 leaves it alone.
static const uint8_t PHOTO16_PULSE[PHOTO16_PASSES][16] = {{
{chr(10).join("    {" + ", ".join(map(str, g)) + "}," for g in groups)}
}};
static const uint8_t PHOTO16_WAVE[PHOTO16_PASSES][PHOTO16_TABLE] = {{
{chr(10).join("    {" + chr(10) + numbers([f"0x{b:02X}" for b in t + bytes([0xFF])]) + "}," for t in tables)}
}};
"""


if __name__ == "__main__":
    HEADER.write_text(header(), encoding="utf-8")
    print("wrote", HEADER)
