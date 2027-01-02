// The frame's side of the encrypted setup, on a computer: the same ESP-IDF code, spoken to over stdin.
//   "start CODE LIMIT", "raw" (without our guard), "open", "session HEX", "app HEX", "screen BASE CODE NAME OUT",
//   "filled BASE NAME VALUE VERSION OUT" (_ in the value for a space), "splash NUMBER"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "away.h"
#include "ble_seal.h"
#include "battpct.h"
#include "board.h"
#include "button_gesture.h"
#include "charge.h"
#include "child_lock.h"
#include "crash_core.h"
#include "frame_name.h"
#include "knock.h"
#include "link_plan.h"
#include "move_budget.h"
#include "network_box.h"
#include "plan_core.h"
#include "slow_clock.h"
#include "protocomm_security2.h"
#include "screens.h"
#include "setup_code.h"
#include "setup_guard.h"
#include "update_check.h"

int try_vault(void);   // host_vault.c
int try_images(void);  // host_image.c
int try_motion(void);  // host_motion.c
int try_photo(const char *path), try_photo_panel(const char *path);   // host_photo.c

static void answer(const uint8_t *data, ssize_t len) {
    for (ssize_t i = 0; i < len; i++) printf("%02x", data[i]);
    printf("\n");
    fflush(stdout);
}

static size_t from_hex(const char *text, uint8_t *out) {
    size_t n = 0;
    for (unsigned v; sscanf(text + 2 * n, "%2x", &v) == 1; n++) out[n] = (uint8_t)v;
    return n;
}

int main(void) {
    static char line[8192];
    static uint8_t in[4096], base[EPD_FB_BYTES], fb[EPD_FB_BYTES];
    static setup_secret_t secret;
    static protocomm_security2_params_t params;
    static volatile unsigned wrong;
    unsigned plan[5];
    static plan_t ahead;
    protocomm_security_t security;
    protocomm_security_handle_t handle = NULL;
    while (fgets(line, sizeof line, stdin)) {
        char a[64], b[64], c[1024], d[1024], version[20], sign;
        unsigned limit;
        unsigned long long counts;
        uint8_t *out = NULL;
        ssize_t out_len = 0;
        if (sscanf(line, "start %63s %u", a, &limit) == 2) {
            wrong = 0;
            if (setup_code_secret(a, &secret)) return 1;
            params = (protocomm_security2_params_t){(char *)secret.salt, 16, (char *)secret.verifier,
                                                    (uint16_t)secret.verifier_len};
            setup_guard(&security, &wrong, limit);
            security.init(&handle);
            printf("ok\n"); fflush(stdout);
        } else if (sscanf(line, "name %63s %63s", a, b) == 2) {   // "-" is no serial number
            char name[33];
            from_hex(b, in);
            frame_name(name, sizeof name, strcmp(a, "-") ? a : "", in);
            printf("%s\n", name); fflush(stdout);
        } else if (!strncmp(line, "vault", 5)) {
            printf("%d\n", try_vault()); fflush(stdout);
        } else if (sscanf(line, "photo %1023s", c) == 1) {   // both ask the panel who it is, so each needs a new process
            printf("%d\n", try_photo_panel(c)); fflush(stdout);
        } else if (sscanf(line, "other %1023s", c) == 1) {
            printf("%d\n", try_photo(c)); fflush(stdout);
        } else if (!strncmp(line, "images", 6)) {
            printf("%d\n", try_images()); fflush(stdout);
        } else if (sscanf(line, "moves %1023s", c) == 1) {   // SLEPT:AWAKE, both in seconds, for every look in vain
            move_budget_t budget = {0};   // answers the pause after each look; a look during a pause is skipped as "-"
            uint32_t now = 1000, slept, awake;
            for (char *s = strtok(c, ","); s; s = strtok(NULL, ",")) {
                if (sscanf(s, "%u:%u", &slept, &awake) != 2) return 8;
                now += slept;
                if (move_pause_left(&budget, now)) { printf("- "); continue; }
                now += awake;
                move_in_vain(&budget, now, awake * 1000);
                printf("%u ", move_pause_left(&budget, now));
            }
            printf("\n"); fflush(stdout);
        } else if (!strncmp(line, "motion", 6)) {
            printf("%d\n", try_motion()); fflush(stdout);
        } else if (sscanf(line, "feel %1023s", c) == 1) {
            // A file with measurements, read every 50 ms from the first one on. Answers every knock as MS:MG, then how
            // many of the looks saw it move, and the strongest jolt. A look that begins with the lowest numbers was lost.
            static int16_t measured[200000][3];
            FILE *f = fopen(c, "rb");
            int n = f ? (int)fread(measured, sizeof measured[0], 200000, f) : 0, looks = 0, moved = 0;
            if (f) fclose(f);
            knock_t knock = {0};
            for (int at = 0; at < n; looks++) {
                int now = (looks + 1) * 50 * KNOCK_HZ / 1000;
                if (now > n) now = n;
                const int16_t *m = measured[at];
                bool lost = m[0] == INT16_MIN && m[1] == INT16_MIN && m[2] == INT16_MIN;
                if (knock_feel(&knock, measured + at, lost ? -1 : now - at, (uint32_t)now * 1000 / KNOCK_HZ))
                    printf("%u:%u ", knock.last_ms, knock.row_mg);
                moved += knock.moved;
                at = now;
            }
            printf("%d/%d %u\n", moved, looks, knock.jolt_mg); fflush(stdout);
        } else if (sscanf(line, "asks %1023s", c) == 1) {   // SECONDS and a sign: does a knock reach the app?
            knock_budget_t budget = {0};   // v: nobody waited for it; a: someone did, or a press
            uint32_t now = 1000, later;
            for (char *s = strtok(c, ","); s; s = strtok(NULL, ",")) {
                if (sscanf(s, "%u%c", &later, &sign) != 2) return 12;
                now += later;
                bool may = sign == 'a' || knock_may_tell(&budget, now);
                if (may) knock_told(&budget, now, sign == 'a');
                putchar(may ? '1' : '0');
            }
            printf("\n"); fflush(stdout);
        } else if (sscanf(line, "adds %u %u %u %1023s", &plan[0], &plan[1], &plan[2], c) == 4) {   // ROOM AGO_MS MG REPORT
            knock_add(c, plan[0], (knocked_t){5000, (uint16_t)plan[2]}, 5000 + plan[1] * 1000LL);
            printf("%s\n", c); fflush(stdout);
        } else if (sscanf(line, "charge %1023s", c) == 1) {   // MINUTES:MV and signs: m moved, c computer, r not rested
            charge_t charge = {0};
            uint32_t now = 1000;
            for (char *s = strtok(c, ","); s; s = strtok(NULL, ",")) {
                unsigned minutes, mv;
                char signs[8] = "";
                if (sscanf(s, "%u:%u%7s", &minutes, &mv, signs) < 2) return 9;
                now += minutes * 60;
                charge_event_t event = charge_measure(&charge, (int)mv, now, strchr(signs, 'm') != NULL,
                                                      !strchr(signs, 'r'), strchr(signs, 'c') != NULL);
                putchar(".SDG"[event]);
                if (event == CHARGE_DONE) printf("%u", (unsigned)(charge.took_s / 60));
            }
            printf("\n"); fflush(stdout);
        } else if (sscanf(line, "box %63s", a) == 1) {   // answers a public key; the next line is the box for it
            box_keys_t keys;
            char text[BOX_MAX + 1];
            if (!box_make_keys(&keys)) return 10;
            answer(keys.open, BOX_KEY);
            if (!fgets(line, sizeof line, stdin)) return 11;
            size_t n = from_hex(line, in);
            printf("%s\n", box_open(&keys, a, in, n, text) ? text : "refused"); fflush(stdout);
        } else if (sscanf(line, "crash %1023s", c) == 1) {   // what happens one after the other, see below
            static crash_memory_t memory;   // whatever was there; the battery was out
            memset(&memory, 0xA5, sizeof memory);
            crash_started(&memory, CRASH_NONE);
            for (char *s = c; *s; s++) {
                if (*s >= '0' && *s <= '8') crash_now_doing(&memory, (doing_t)(*s - '0'));
                else if (*s == 't') { memory.times = 0; crash_now_doing(&memory, memory.doing); }
                else if (*s == '.') { memory.in_a_row = 0; crash_now_doing(&memory, DOING_START); }
                else if (*s == 's') { memory.stuck = 1; crash_now_doing(&memory, memory.doing); crash_started(&memory, CRASH_PANIC); }
                else if (*s == 'o') { memory.doing ^= 1; crash_started(&memory, CRASH_PANIC); }   // damaged
                else crash_started(&memory, *s == 'p' ? CRASH_PANIC : *s == 'w' ? CRASH_WATCHDOG : *s == 'b' ? CRASH_POWER : CRASH_NONE);
            }
            printf("%s %s %u %u\n", memory.times ? crash_why(&memory) : "-", crash_during(&memory), memory.times,
                   (unsigned)crash_rest(&memory));
            fflush(stdout);
        } else if (sscanf(line, "clock %llu %u", &counts, &limit) == 2) {   // 0: a frame that was just started
            static slow_clock_t clock;
            if (!counts) clock = (slow_clock_t){0};
            printf("%llu\n", (unsigned long long)slow_clock_us(&clock, counts, limit)); fflush(stdout);
        } else if (sscanf(line, "lock %c %u %u %u", &sign, &plan[0], &plan[1], &plan[2]) == 4) {
            // "v REACHED WANTED NOW": a visit; "p GESTURE CABLE NOW": what is left of a press; "h 0 CABLE NOW": does it hold
            static child_lock_t lock;
            if (!plan[2]) lock = (child_lock_t){0};   // a frame that was just started
            if (sign == 'v') child_lock_visited(&lock, plan[0], plan[1], plan[2]);
            printf("%d\n", sign == 'p' ? (int)child_lock_lets(&lock, (btn_gesture_t)plan[0], plan[2], plan[1])
                                        : child_lock_holds(&lock, plan[2], plan[1] && sign == 'h'));
            fflush(stdout);
        } else if (sscanf(line, "away %u %u", &plan[0], &plan[1]) == 2) {   // SINCE NOW
            printf("%d\n", away_long(plan[0], plan[1])); fflush(stdout);
        } else if (sscanf(line, "mark %u", &limit) == 1) {   // on an image of this byte
            memset(fb, (int)limit, sizeof fb);
            away_mark(fb);
            answer(fb, sizeof fb);
        } else if (sscanf(line, "minutes %u", &limit) == 1) {
            char text[24];
            screen_minutes(text, sizeof text, limit);
            printf("%s\n", text); fflush(stdout);
        } else if (sscanf(line, "battery %u", &limit) == 1) {
            printf("%d\n", battpct((int)limit)); fflush(stdout);
        } else if (sscanf(line, "newer %63s %63s", a, b) == 2) {
            printf("%d\n", update_newer(a, b)); fflush(stdout);
        } else if (!strncmp(line, "signed ", 7)) {   // KEY VERSION SIZE SUM SIGNATURE
            char sum[80], signature[200];
            update_offer_t offer = {0};
            size_t n = 0;
            bool ok = sscanf(line + 7, "%1023s %19s %u %79s %199s", c, offer.version, &limit, sum, signature) == 5 &&
                      update_from_hex(sum, offer.sum, sizeof offer.sum, &n) && n == sizeof offer.sum &&
                      update_from_hex(signature, offer.signature, sizeof offer.signature, &n);
            offer.size = limit;
            offer.signature_len = (uint8_t)n;
            printf("%d\n", ok && update_signed(&offer, c)); fflush(stdout);
        } else if (sscanf(line, "plan %u %u %u", &plan[0], &plan[1], &plan[2]) == 3 &&
                   sscanf(line, "plan %*u %*u %*u %u %u", &plan[3], &plan[4]) == 2) {
            link_plan_t way = link_plan(plan[0], plan[1], plan[2], plan[3], plan[4]);
            printf("%d%d\n", way.first, way.second); fflush(stdout);
        } else if (sscanf(line, "again %1023s", c) == 1) {   // the button every 10 ms after the first press: # is down
            btn_again_t button = {0};
            int at = -1;
            for (int i = 0; c[i] && at < 0; i++)
                if (button_again(&button, c[i] == '#', 10)) at = i;
            printf("%d\n", at); fflush(stdout);
        } else if (sscanf(line, "early %1023s", c) == 1 || sscanf(line, "moved %1023s", c) == 1) {
            // the same from the wake-up on, 10 ms a sign; "moved": the motion sensor woke the frame
            btn_watch_t watch = {.moved = line[0] == 'm'};
            btn_early_t seen = BTN_EARLY_BUSY;
            for (int i = 0; c[i] && seen == BTN_EARLY_BUSY; i++)
                for (int ms = 0; ms < 10 && seen == BTN_EARLY_BUSY; ms++) seen = button_early(&watch, c[i] == '#');
            printf("%d\n", seen); fflush(stdout);
        } else if (!strncmp(line, "visit ", 6)) {   // TOKEN MAC NONCES REPORT ANSWER_FILE: seals one, opens the other
            static uint8_t sealed[EPD_FB_BYTES + 2048];
            uint8_t mac[32], nonces[64], report[600];
            seal_keys_t keys;
            if (sscanf(line + 6, "%63s %63s %1023s %1023s", a, b, c, d) != 4) return 4;
            from_hex(b, mac); from_hex(c, nonces);
            size_t n = from_hex(d, in);
            if (!seal_derive(a, mac, nonces, nonces + SEAL_NONCE, &keys) || !seal_close(keys.ours, in, n, report)) return 5;
            answer(report, (ssize_t)n + SEAL_TAG);
            if (!fgets(line, sizeof line, stdin)) return 6;
            line[strcspn(line, "\n")] = 0;
            FILE *f = fopen(line, "rb");
            if (!f) return 7;
            n = fread(sealed, 1, sizeof sealed, f);
            fclose(f);
            const char *text; size_t text_len; const uint8_t *image;
            if (!seal_open(keys.theirs, sealed, &n) || !seal_split(sealed, n, EPD_FB_BYTES, &text, &text_len, &image)) {
                printf("refused\n"); fflush(stdout);
                continue;
            }
            printf("%d %d %.*s\n", image ? image[0] : -1, image ? image[EPD_FB_BYTES - 1] : -1, (int)text_len, text);
            fflush(stdout);
        } else if (sscanf(line, "plan %63s %u %1023s", a, &limit, c) == 3) {   // NAME NOW HEX
            printf("%s\n", plan_read(&ahead, a, in, from_hex(strrchr(line, ' ') + 1, in), limit) ? "ok" : "refused");
            fflush(stdout);
        } else if (sscanf(line, "cut %u", &limit) == 1) {
            plan_cut(&ahead, (uint8_t)limit);
            printf("%u\n", ahead.count); fflush(stdout);
        } else if (sscanf(line, "soon %u", &limit) == 1) {
            printf("%u\n", plan_early(limit)); fflush(stdout);
        } else if (sscanf(line, "turn %u", &limit) == 1) {   // NOW: the image whose time has come, and the wait for the next
            const plan_turn_t *turn = plan_due(&ahead, limit);
            char etag[PLAN_ETAG] = "-";
            if (turn) plan_etag(turn->image, etag);
            printf("%s %u\n", etag, plan_wait(&ahead, limit)); fflush(stdout);
        } else if (!strncmp(line, "raw", 3)) {
            security = protocomm_security2;
            printf("ok\n"); fflush(stdout);
        } else if (!strncmp(line, "open", 4)) {
            security.close_transport_session(handle, 1);
            printf("%d\n", security.new_transport_session(handle, 1)); fflush(stdout);
        } else if (!strncmp(line, "session ", 8)) {
            size_t n = from_hex(line + 8, in);
            if (security.security_req_handler(handle, &params, 1, in, (ssize_t)n, &out, &out_len, NULL)) printf("refused\n"), fflush(stdout);
            else answer(out, out_len);
        } else if (!strncmp(line, "app ", 4)) {   // answers with what it received, encrypted again
            size_t n = from_hex(line + 4, in);
            uint8_t *plain = NULL;
            ssize_t plain_len = 0;
            if (security.decrypt(handle, 1, in, (ssize_t)n, &plain, &plain_len) ||
                security.encrypt(handle, 1, plain, plain_len, &out, &out_len)) printf("refused\n"), fflush(stdout);
            else answer(out, out_len);
        } else if (sscanf(line, "splash %u", &limit) == 1) {
            printf("%s\n", screen_name((splash_t)limit)); fflush(stdout);
        } else if (sscanf(line, "filled %1023s %63s %63s %19s %1023s", c, b, a, version, d) == 5) {
            FILE *f = fopen(c, "rb");
            if (!f || fread(base, 1, sizeof base, f) != sizeof base) return 2;
            fclose(f);
            char name[80];
            snprintf(name, sizeof name, "PicPak %s", b);
            for (char *s = a; *s; s++) if (*s == '_') *s = ' ';
            screen_compose(fb, base, NULL, name);
            screen_fill(fb, a, version);
            f = fopen(d, "wb");
            if (!f || fwrite(fb, 1, sizeof fb, f) != sizeof fb) return 3;
            fclose(f);
            printf("ok\n"); fflush(stdout);
        } else if (sscanf(line, "screen %1023s %63s %63s %1023s", c, a, b, d) == 4) {
            FILE *f = fopen(c, "rb");
            if (!f || fread(base, 1, sizeof base, f) != sizeof base) return 2;
            fclose(f);
            char name[80];
            snprintf(name, sizeof name, "PicPak %s", b);
            screen_compose(fb, base, strcmp(a, "-") ? a : NULL, name);
            f = fopen(d, "wb");
            if (!f || fwrite(fb, 1, sizeof fb, f) != sizeof fb) return 3;
            fclose(f);
            printf("ok\n"); fflush(stdout);
        }
    }
    return 0;
}
