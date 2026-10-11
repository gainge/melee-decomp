/* Convert every article of one fighter archive with the simulator's generic
 * article converter (article_generic.c). Each stdin line names one article:
 * OFFSET STATES SPECIAL_SIZE FLOAT_COUNT FLOAT_OFFSETS... HOST_SIZE MOVE_COUNT
 * (HOST GUEST CODE)...; a failure is
 * attributed to its article and the next one continues. Writes one JSON
 * object. */
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "projectile_native.h"

bool native_integrated_course = true;
static jmp_buf recover;
static const char* failure;
void native_fail(const char* message) { failure = message; longjmp(recover, 1); }

int main(int argc, char** argv)
{
    if (argc != 4) { fputs("usage: article-survey-test ARCHIVE BODY_OFFSET BODY_SIZE < articles\n", stderr); return 2; }
    FILE* file = fopen(argv[1], "rb");
    if (!file) { perror(argv[1]); return 2; }
    static uint8_t bytes[1 << 22];
    size_t total = fread(bytes, 1, sizeof bytes, file);
    fclose(file);
    unsigned long base = strtoul(argv[2], NULL, 0), size = strtoul(argv[3], NULL, 0);
    if (base > total || size > total - base) { fputs("body outside file\n", stderr); return 2; }
    unsigned offset, states, special, count, first = 1;
    printf("{\"articles\":[");
    while (scanf("%u %u %u %u", &offset, &states, &special, &count) == 4) {
        static uint16_t floats[256];
        if (count > 256) { fputs("too many float words\n", stderr); return 2; }
        for (unsigned i = 0; i < count; ++i) {
            unsigned value;
            if (scanf("%u", &value) != 1) { fputs("truncated float words\n", stderr); return 2; }
            floats[i] = (uint16_t) value;
        }
        static NativeAttributeMove moves[256];
        unsigned host_size, move_count;
        if (scanf("%u %u", &host_size, &move_count) != 2 || move_count > 256) {
            fputs("truncated attribute moves\n", stderr); return 2;
        }
        for (unsigned i = 0; i < move_count; ++i) {
            unsigned host, guest, code;
            if (scanf("%u %u %u", &host, &guest, &code) != 3) { fputs("truncated attribute moves\n", stderr); return 2; }
            moves[i] = (NativeAttributeMove) {(uint16_t) host, (uint16_t) guest, (uint16_t) code};
        }
        unsigned unrelocated;
        if (scanf("%u", &unrelocated) != 1) { fputs("truncated model relocation flag\n", stderr); return 2; }
        native_generic_unrelocated_model = unrelocated != 0;
        /* Sub-word fields change no conversion outcome. */
        NativeGenericLayout layout = {states, special, floats, count, NULL, 0, moves, move_count, host_size};
        Article* article = NULL;
        failure = NULL;
        if (!setjmp(recover))
            article = native_generic_article(bytes + base, (uint32_t) size, offset, &layout);
        printf("%s{\"offset\":%u,\"error\":", first ? "" : ",", offset);
        if (failure) printf("\"%s\"", failure); else printf("null");
        unsigned joints = 0;
        if (article && article->x10_modelDesc)
            joints = article->x10_modelDesc->x4_bone_count;
        printf(",\"bone_count\":%u}", joints);
        first = 0;
    }
    printf("]}\n");
    return 0;
}
