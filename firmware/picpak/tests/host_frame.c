// The frame's side of the encrypted setup, on a computer: the same ESP-IDF code, spoken to over stdin.
//   "start CODE LIMIT", "raw" (without our guard), "open", "session HEX", "app HEX", "screen BASE CODE NAME OUT"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "board.h"
#include "frame_name.h"
#include "protocomm_security2.h"
#include "screens.h"
#include "setup_code.h"
#include "setup_guard.h"
#include "update_check.h"

int try_vault(void);   // host_vault.c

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
    protocomm_security_t security;
    protocomm_security_handle_t handle = NULL;
    while (fgets(line, sizeof line, stdin)) {
        char a[64], b[64], c[1024], d[1024];
        unsigned limit;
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
