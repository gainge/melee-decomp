/* The game's heap where the system's will not do.
 *
 * A search tells two states apart by a hash that takes in pointers, and the route arena
 * keeps a state by copying what the game can write. Both want the same calls to give the
 * same addresses, and all of them in one known stretch. glibc's heap does so and is left
 * alone. macOS's serves a call from whichever region belongs to the processor it is made
 * on, so there the executable defines the allocator its own units link: the system
 * libraries go on using theirs, and only the game's memory is here.
 *
 * Blocks come off a stretch reserved whole at the first call, each behind a header with
 * its size class; a freed one goes to its class's list and is the next one given. The
 * sanitizers watch the allocator they know, so a sanitized build has the system's. */
#if defined(__APPLE__) && !(__has_feature(address_sanitizer))
#include "host.h"
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#pragma GCC visibility push(hidden)

/* Classes step by a quarter of a power of two, from 16 bytes: a block wastes a fifth at most. */
enum { HEAD = 16, CLASSES = 128 };
#define RESERVED ((size_t) 1 << 30)

typedef struct Block { size_t class; struct Block* next; } Block;

static unsigned char *start, *top, *limit;
static Block* freed[CLASSES];

static size_t class_size(unsigned class)
{
    return class < 4 ? 16 * ((size_t) class + 1) : (size_t) (4 + class % 4 + 1) << (class / 4 + 3);
}

static unsigned class_of(size_t size)
{
    unsigned class = 0;
    if (size > 64) {
        unsigned top_bit = 63 - (unsigned) __builtin_clzll(size - 1);
        class = (top_bit - 5) * 4 + (unsigned) ((size - 1) >> (top_bit - 2) & 3);
    } else if (size > 16)
        class = (unsigned) ((size - 1) / 16);
    return class;
}

/* Everything the heap has given out lies in [*from, *to): `room` bytes past what it has now
 * are taken in, and a call that would need more fails from then on. */
void native_heap_bound(size_t room, uintptr_t* from, uintptr_t* to)
{
    if ((size_t) (limit - top) < room) native_fail("heap reserve");
    limit = (unsigned char*) (((uintptr_t) top + room + 0xFFFF) & ~(uintptr_t) 0xFFFF);
    *from = (uintptr_t) start;
    *to = (uintptr_t) limit;
}

void* malloc(size_t size)
{
    if (size > RESERVED / 2) return NULL;
    unsigned class = class_of(size);
    Block* block = freed[class];
    if (block) {
        freed[class] = block->next;
        return (unsigned char*) block + HEAD;
    }
    if (!start) {
        start = mmap(0, RESERVED, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
        if (start == MAP_FAILED) native_fail("heap reserve");
        top = start;
        limit = start + RESERVED;
    }
    size_t whole = HEAD + class_size(class);
    if ((size_t) (limit - top) < whole) return NULL;
    block = (Block*) top;
    top += whole;
    block->class = class;
    return (unsigned char*) block + HEAD;
}

void free(void* pointer)
{
    if (!pointer) return;
    Block* block = (Block*) ((unsigned char*) pointer - HEAD);
    if ((unsigned char*) block < start || (unsigned char*) block >= top || block->class >= CLASSES)
        native_fail("free of memory that is not the heap's");
    block->next = freed[block->class];
    freed[block->class] = block;
}

void* calloc(size_t count, size_t size)
{
    size_t whole;
    if (__builtin_mul_overflow(count, size, &whole)) return NULL;
    unsigned char* before = top;
    void* pointer = malloc(whole);
    /* What has never been given out is zero already. */
    if (pointer && (unsigned char*) pointer < before) memset(pointer, 0, whole);
    return pointer;
}

void* realloc(void* pointer, size_t size)
{
    if (!pointer) return malloc(size);
    size_t held = class_size((unsigned) ((Block*) ((unsigned char*) pointer - HEAD))->class);
    if (size <= held) return pointer;
    void* moved = malloc(size);
    if (moved) memcpy(moved, pointer, held), free(pointer);
    return moved;
}
#endif
