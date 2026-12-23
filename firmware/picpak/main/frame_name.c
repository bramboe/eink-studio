#include "frame_name.h"
#include <ctype.h>
#include <stdio.h>
#include <string.h>

// D, a digit, four letters or digits, and the colour. The app reads it the same way (colour_from_serial).
static const char *colour(const char *serial) {
    if (strlen(serial) != 7 || serial[0] != 'D' || !isdigit((unsigned char)serial[1])) return NULL;
    for (int i = 2; i < 6; i++)
        if (!isdigit((unsigned char)serial[i]) && !isupper((unsigned char)serial[i])) return NULL;
    switch (serial[6]) {
        case 'N': return "black";
        case 'W': return "white";
        case 'B': return "blue";
        case 'R': return "red";
        default: return NULL;
    }
}

void frame_name(char *out, size_t size, const char *serial, const uint8_t mac[6]) {
    const char *c = colour(serial);
    snprintf(out, size, "picpak-%s%s%02x%02x", c ? c : "", c ? "-" : "", mac[4], mac[5]);
}
