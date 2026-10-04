/* Decode every motion row script of one fighter archive with the simulator's
 * decoder. Rows are first decoded in isolation so each failure is attributed,
 * then together as the simulator loads them. Writes one JSON object. */
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <melee/lb/types.h>

void native_script_image_init(const uint8_t*, uint32_t);
CmdUnion* native_script_decode(uint32_t);
void native_script_image_release(void);
void native_script_image_survey(unsigned[64], uint32_t*, unsigned, unsigned*);

static jmp_buf recover;
static const char* failure;
void native_fail(const char* message) { failure = message; longjmp(recover, 1); }

int main(int argc, char** argv)
{
    if (argc != 4) { fputs("usage: command-decode-test ARCHIVE BODY_OFFSET BODY_SIZE < offsets\n", stderr); return 2; }
    FILE* file = fopen(argv[1], "rb");
    if (!file) { perror(argv[1]); return 2; }
    static uint8_t bytes[1 << 22];
    size_t total = fread(bytes, 1, sizeof bytes, file);
    fclose(file);
    unsigned long base = strtoul(argv[2], NULL, 0), size = strtoul(argv[3], NULL, 0);
    if (base > total || size > total - base) { fputs("body outside file\n", stderr); return 2; }
    static uint32_t offsets[4096], pointers[65536];
    unsigned count = 0, pointer_count = 0, starts[64] = {0};
    while (count < 4096 && scanf("%u", &offsets[count]) == 1) ++count;
    printf("{\"rows\":[");
    for (unsigned i = 0; i < count; ++i) {
        failure = NULL;
        if (!setjmp(recover)) {
            native_script_image_init(bytes + base, (uint32_t) size);
            if (offsets[i]) native_script_decode(offsets[i]);
        }
        printf("%s{\"row\":%u,\"offset\":%u,\"error\":", i ? "," : "", i, offsets[i]);
        if (failure) printf("\"%s\"}", failure); else printf("null}");
        native_script_image_release();
    }
    failure = NULL;
    if (!setjmp(recover)) {
        native_script_image_init(bytes + base, (uint32_t) size);
        for (unsigned i = 0; i < count; ++i)
            if (offsets[i]) native_script_decode(offsets[i]);
        native_script_image_survey(starts, pointers, 65536, &pointer_count);
    }
    printf("],\"combined_error\":");
    if (failure) printf("\"%s\"", failure); else printf("null");
    printf(",\"opcodes\":{");
    for (unsigned op = 0, first = 1; op < 64; ++op)
        if (starts[op]) { printf("%s\"%u\":%u", first ? "" : ",", op, starts[op]); first = 0; }
    printf("},\"pointer_words\":[");
    for (unsigned i = 0; i < pointer_count; ++i) printf("%s%u", i ? "," : "", pointers[i]);
    printf("]}\n");
    return 0;
}
