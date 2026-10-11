#ifndef TARGET_TEST_NATIVE_PACKAGE_H
#define TARGET_TEST_NATIVE_PACKAGE_H

#include "host.h"
#include <stddef.h>

/* Fighter archive (PlXx.dat) data bound; the largest, PlNs.dat, holds 356 KiB. */
#define NATIVE_FIGHTER_ARCHIVE_MAX 0x80000u

static uint32_t read_u32(const unsigned char** cursor, const unsigned char* end)
{
    if ((size_t) (end - *cursor) < 4) {
        native_fail("truncated package");
    }
    const unsigned char* p = *cursor;
    *cursor += 4;
    return (uint32_t) p[0] | ((uint32_t) p[1] << 8) |
           ((uint32_t) p[2] << 16) | ((uint32_t) p[3] << 24);
}

static unsigned read_byte(const unsigned char** p, const unsigned char* end)
{
    if (*p == end) {
        native_fail("truncated animation operand");
    }
    return *(*p)++;
}

static unsigned number_size(unsigned format)
{
    if (!format) {
        return 4;
    }
    if ((format & 31) > 30 || (format >> 5) < 1 || (format >> 5) > 4) {
        native_fail("unsupported animation numeric format");
    }
    return (format >> 5) <= 2 ? 2 : 1;
}

/* The original decoder assumes valid game data. Preflight operands before it
 * executes so a corrupt package cannot overrun a stream or stall the decoder. */
static void validate_stream(const unsigned char* p, unsigned size,
                            unsigned value_format, unsigned slope_format)
{
    const unsigned char* end = p + size;
    unsigned value_size = number_size(value_format);
    unsigned slope_size = number_size(slope_format);
    while (p < end) {
        unsigned header = read_byte(&p, end), op = header & 15;
        if (op < 1 || op > 6) {
            native_fail("unsupported animation opcode");
        }
        unsigned count = ((header >> 4) & 7) + 1, shift = 3;
        while (header & 128) {
            if (shift > 10) {
                native_fail("animation packet count overflow");
            }
            header = read_byte(&p, end);
            count += (header & 127) << shift;
            shift += 7;
        }
        if (count > 65535) {
            native_fail("animation packet exceeds decoder count");
        }
        if (p == end) {
            native_fail("animation packet has no operand");
        }
        for (unsigned i = 0; i < count && p < end; i++) {
            unsigned bytes = op == 5 ? slope_size : value_size;
            if (op == 4) {
                bytes += slope_size;
            }
            if ((size_t) (end - p) < bytes) {
                native_fail("truncated animation value");
            }
            p += bytes;
            if (op != 5 && p < end) {
                unsigned wait = 0;
                shift = 0;
                do {
                    if (shift > 14) {
                        native_fail("animation wait overflow");
                    }
                    header = read_byte(&p, end);
                    wait |= (header & 127) << shift;
                    shift += 7;
                } while (header & 128);
                if (wait > 65535) {
                    native_fail("animation wait exceeds decoder storage");
                }
            }
        }
    }
}

#endif
