// The power fails at every single step of keeping the original program, halfway that step. Answers 0 when it is
// always recoverable, otherwise the number of the check that failed.
#include <string.h>
#include "vault.h"

#define SIZE (2 * VAULT_BLOCK)
#define AREA (VAULT_HEAD + SIZE)
static uint8_t s_area[AREA], s_slot[SIZE], s_before[AREA];
static int s_steps;   // left until the power fails; below 0: never

static int step(size_t *size) {
    if (s_steps < 0) return 0;
    if (s_steps-- > 0) return 0;
    s_steps = 0;
    *size /= 2;
    return -1;
}
static int area_read(void *at, uint32_t from, void *data, size_t size) {
    memcpy(data, (uint8_t *)at + from, size);
    return 0;
}
static int area_write(void *at, uint32_t to, const void *data, size_t size) {
    int cut = step(&size);
    for (size_t i = 0; i < size; i++) ((uint8_t *)at)[to + i] &= ((const uint8_t *)data)[i];   // flash only clears bits
    return cut;
}
static int s_from_the_end;
static int area_erase(void *at, uint32_t from, size_t size) {
    size_t whole = size;
    int cut = step(&size);
    memset((uint8_t *)at + from + (cut && s_from_the_end ? whole - size : 0), 0xFF, size);
    return cut;
}

int try_vault(void) {
    const vault_flash_t vault = {area_read, area_write, area_erase, s_area}, slot = {area_read, NULL, NULL, s_slot};
    uint32_t size;
    for (size_t i = 0; i < SIZE; i++) s_slot[i] = i < SIZE / 2 + 5000 ? (uint8_t)(i * 7 + i / 251) : 0xFF;

    for (s_from_the_end = 0; s_from_the_end < 2; s_from_the_end++) {
        for (int cut = 0;; cut++) {   // while the copy is made, twice in a row at the same step
            memset(s_area, 0xFF, AREA);
            vault_result_t result = VAULT_FAILED;
            for (int turn = 0; turn < 2; turn++) {
                s_steps = cut;
                result = vault_store(&vault, &slot, SIZE);
                if (result == VAULT_OCCUPIED) return 1;
                if (result != VAULT_OK && vault_holds(&vault, NULL) && !vault_intact(&vault)) return 2;
            }
            bool never_cut = result == VAULT_OK && s_steps > 0;
            s_steps = -1;
            if (vault_store(&vault, &slot, SIZE) != VAULT_OK || !vault_holds(&vault, &size) || size != SIZE) return 3;
            if (!vault_intact(&vault) || memcmp(s_area + VAULT_HEAD, s_slot, SIZE)) return 4;
            if (never_cut) break;
            if (cut > 1000) return 5;
        }
        for (int cut = 0;; cut++) {   // while it is removed again: it counts completely or not at all
            s_steps = -1;
            memset(s_area, 0xFF, AREA);
            if (vault_store(&vault, &slot, SIZE) != VAULT_OK) return 6;
            s_steps = cut;
            bool gone = vault_empty(&vault, SIZE);
            s_steps = -1;
            if (vault_holds(&vault, NULL) && !vault_intact(&vault)) return 7;
            if (gone) {
                for (size_t i = 0; i < AREA; i++) if (s_area[i] != 0xFF) return 8;
                break;
            }
            if (vault_store(&vault, &slot, SIZE) != VAULT_OK) return 9;
            if (cut > 1000) return 10;
        }
    }
    // Photos of the owner stay, wherever they are.
    for (uint32_t at = 0; at < AREA; at += 30000) {
        memset(s_area, 0xFF, AREA);
        memset(s_area + at, 0x1B, at + 30000 < AREA ? 30000 : AREA - at);
        memcpy(s_before, s_area, AREA);
        if (vault_store(&vault, &slot, SIZE) != VAULT_OCCUPIED) return 11;
        if (memcmp(s_before, s_area, AREA)) return 12;
    }
    // A copy that went bad is noticed.
    memset(s_area, 0xFF, AREA);
    vault_store(&vault, &slot, SIZE);
    s_area[VAULT_HEAD + 9000] ^= 1;
    return vault_intact(&vault) ? 13 : 0;
}
