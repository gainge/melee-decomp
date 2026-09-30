/* First native component: original FObj evaluation through original GObj procs.
 * Node IDs here index the motion table, NOT resolved fighter skeleton parts. */
#include "host.h"
#include "package.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/memory.h>

enum { MAX_NODES = 140, MAX_TRACKS = 4096, MAX_PACKAGE = 2 * 1024 * 1024 };
typedef struct {
    HSD_FObj* animation;
    HSD_GObj* object;
    unsigned index;
} Node;

static Node nodes[MAX_NODES];
static unsigned tick, callbacks;
static uint64_t digest = UINT64_C(14695981039346656037);
static bool trace;

static void hash_u32(uint32_t value)
{
    for (unsigned i = 0; i < 4; i++) {
        digest ^= (value >> (8 * i)) & 255;
        digest *= UINT64_C(1099511628211);
    }
}

static void update(void* object, enum_t channel, HSD_ObjData* value)
{
    Node* node = object;
    uint32_t bits;
    if (!isfinite(value->fv)) {
        native_fail("nonfinite animation output");
    }
    memcpy(&bits, &value->fv, 4);
    hash_u32(tick);
    hash_u32(node->index);
    hash_u32(channel);
    hash_u32(bits);
    callbacks++;
    if (trace) {
        printf("{\"tick\":%u,\"node\":%u,\"channel\":%d,\"bits\":%u}\n",
               tick, node->index, channel, bits);
    }
}

static void animate(HSD_GObj* object)
{
    Node* node = object->user_data;
    /* Sample frame zero first, then one animation frame per scheduler pass. */
    HSD_FObjInterpretAnimAll(node->animation, node, update, tick ? 1.f : 0.f);
}

int main(int argc, char** argv)
{
    if (argc < 3 || argc > 4 || (argc == 4 && strcmp(argv[3], "--trace"))) {
        native_fail("usage: animation PACKAGE TICKS [--trace]");
    }
    char* number_end;
    unsigned long ticks = strtoul(argv[2], &number_end, 10);
    if (!*argv[2] || *number_end || ticks < 1 || ticks > 10000) {
        native_fail("ticks must be in [1,10000]");
    }
    trace = argc == 4;
    FILE* file = fopen(argv[1], "rb");
    if (!file) {
        native_fail("cannot open asset package");
    }
    if (fseek(file, 0, SEEK_END)) {
        native_fail("cannot seek asset package");
    }
    long size = ftell(file);
    if (size < 20 || size > MAX_PACKAGE || fseek(file, 0, SEEK_SET)) {
        native_fail("invalid asset package size");
    }
    unsigned char* package = HSD_MemAlloc(size);
    if (fread(package, 1, size, file) != (size_t) size || fclose(file)) {
        native_fail("cannot read asset package");
    }
    if (memcmp(package, "BTTANM1\0", 8)) {
        native_fail("invalid asset package magic");
    }
    const unsigned char *p = package + 8, *end = package + size;
    unsigned node_count = read_u32(&p, end), track_count = read_u32(&p, end);
    uint32_t duration_bits = read_u32(&p, end);
    float duration;
    memcpy(&duration, &duration_bits, 4);
    if (!node_count || node_count > MAX_NODES || !track_count || track_count > MAX_TRACKS ||
        !isfinite(duration) || duration <= 0 || duration > 10000 || ticks > duration + 1) {
        native_fail("invalid counts, duration, or ticks beyond this nonlooping motion");
    }
    HSD_FObjDesc* descs = HSD_MemAlloc(track_count * sizeof(*descs));
    HSD_FObjDesc* heads[MAX_NODES] = { 0 };
    HSD_FObjDesc* tails[MAX_NODES] = { 0 };
    for (unsigned i = 0; i < track_count; i++) {
        unsigned node = read_u32(&p, end), formats = read_u32(&p, end);
        unsigned length = read_u32(&p, end), start = read_u32(&p, end);
        if (node >= node_count || formats >> 24 || !length || length > 65535 ||
            start > 32767 || (size_t) (end - p) < length) {
            native_fail("invalid track descriptor");
        }
        HSD_FObjDesc* desc = &descs[i];
        desc->length = length;
        desc->startframe = start;
        desc->type = formats & 255;
        desc->frac_value = (formats >> 8) & 255;
        desc->frac_slope = (formats >> 16) & 255;
        desc->ad = (u8*) p;
        validate_stream(p, length, desc->frac_value, desc->frac_slope);
        p += length;
        if (tails[node]) {
            tails[node]->next = desc;
        } else {
            heads[node] = desc;
        }
        tails[node] = desc;
    }
    if (p != end) {
        native_fail("trailing asset package data");
    }
    native_scheduler_init();
    for (unsigned i = 0; i < node_count; i++) {
        if (!heads[i]) {
            continue;
        }
        Node* node = &nodes[i];
        node->index = i;
        node->animation = HSD_FObjLoadDesc(heads[i]);
        HSD_FObjReqAnimAll(node->animation, 0.f);
        node->object = GObj_Create(0, 0, 0);
        if (!node->object) {
            native_fail("GObj allocation failed");
        }
        node->object->user_data = node;
        HSD_GObj_SetupProc(node->object, animate, 0);
    }
    for (tick = 0; tick < ticks; tick++) {
        HSD_GObj_RunProcs();
    }
    for (unsigned i = 0; i < node_count; i++) {
        if (nodes[i].object) {
            HSD_GObjFree(nodes[i].object);
            HSD_FObjRemoveAll(nodes[i].animation);
        }
    }
    if (gobj_alloc_data.used || gobjproc_alloc_data.used || HSD_FObjGetAllocData()->used) {
        native_fail("live objects remain after teardown");
    }
    printf("{\"scope\":\"native_animation_component\",\"ticks\":%lu,"
           "\"nodes\":%u,\"tracks\":%u,\"callbacks\":%u,\"digest\":\"%016llx\","
           "\"live_objects_after_teardown\":0}\n",
           ticks, node_count, track_count, callbacks, (unsigned long long) digest);
    native_host_shutdown();
    return 0;
}
