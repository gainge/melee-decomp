/* The route arena's page tracking on macOS (route_arena.c says what each part is for): pages are
 * write-protected, and a write to one is a fault that opens it.
 *
 * A fault costs what copying a dozen pages does, and a tick writes much the same pages as the
 * last, so the ones that keep being written are left open and copied back after every branch
 * whether it wrote them or not. Now and then the open ones are looked at, and one that has
 * gone unwritten for long is protected again.
 *
 * What the game can write is the executable's own data and its heap (heap.c): it calls nothing
 * of the system that keeps state for it. The first stack holds the frames of whoever started
 * the arena, which nothing should write to; that is checked and not assumed.
 *
 * The hardware protects 16 KiB at a time, a grain here: four of the arena's pages, opened and
 * protected together. Images still hold only the pages that differ from the origin's. */
#ifndef ROUTE_ARENA_HOST
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <pthread.h>

enum { CLEAN_OPEN = 1, GRAIN = 4 };

typedef struct {
    unsigned char* open;            /* each grain: whether it may be written */
    unsigned char* heat;            /* how many looks more it stays open for */
    unsigned* fault;                /* the load it last had a fault in */
    unsigned* list;                 /* the open ones */
    unsigned count, loads, looks;
    void (*crash)(int, siginfo_t*, void*);
    const unsigned char *frames, *kept;     /* the first stack above the arena's frames, and as it was */
    size_t frames_size;
} Tracking;

void native_heap_bound(size_t room, uintptr_t* from, uintptr_t* to);
#else
enum { HEAT = 32, AGAIN = 8, LOOK = 16 };

/* A run of neighbouring grains is one call, so they are put in order first (they come nearly so). */
static void protect_grains(unsigned* grains, unsigned count, int protection)
{
    Arena* a = arena;
    for (unsigned i = 1; i < count; i++) {
        unsigned grain = grains[i], at = i;
        for (; at && grains[at - 1] > grain; at--) grains[at] = grains[at - 1];
        grains[at] = grain;
    }
    for (unsigned i = 0, n; i < count; i += n) {
        for (n = 1; i + n < count && grains[i + n] == grains[i] + n &&
                    a->address[grains[i + n] * GRAIN] == a->address[grains[i] * GRAIN] + (uintptr_t) n * GRAIN * PAGE; n++) {}
        if (mprotect((void*) a->address[grains[i] * GRAIN], (size_t) n * GRAIN * PAGE, protection)) fatal("page protection");
    }
}

static void opened(unsigned grain)
{
    Arena* a = arena;
    a->tracking.open[grain] = 1;
    a->tracking.list[a->tracking.count++] = grain;
    for (unsigned page = grain * GRAIN; page < (grain + 1) * GRAIN; page++) {
        a->is_open[page] = 1;
        a->open[a->open_count++] = page;
    }
}

static void faulted(int signal, siginfo_t* info, void* context)
{
    Arena* a = arena;
    Tracking* t = &a->tracking;
    uintptr_t at = (uintptr_t) info->si_addr;
    for (unsigned r = 0; r < a->region_count; r++) {
        if (at < a->regions[r].start || at >= a->regions[r].end) continue;
        unsigned grain = (a->regions[r].first + (unsigned) ((at - a->regions[r].start) / PAGE)) / GRAIN;
        if (t->open[grain]) break;
        protect_grains(&grain, 1, PROT_READ | PROT_WRITE);
        if (t->loads - t->fault[grain] <= AGAIN) t->heat[grain] = HEAT;
        t->fault[grain] = t->loads;
        opened(grain);
        return;
    }
    t->crash(signal, info, context);
}

static void scan(bool protect)
{
    Arena* a = arena;
    Tracking* t = &a->tracking;
    if (!protect) {
        /* The faults have kept the list. A look at which of the open grains were written: */
        if (++t->looks % LOOK) return;
        for (unsigned i = 0; i < t->count; i++) {
            unsigned grain = t->list[i];
            if (!t->heat[grain]) continue;
            bool same = true;
            for (unsigned page = grain * GRAIN; same && page < (grain + 1) * GRAIN; page++)
                same = !memcmp((const void*) a->address[page], a->source[page], PAGE);
            t->heat[grain] = same ? t->heat[grain] - 1 : HEAT;
        }
        return;
    }
    unsigned kept = 0, closed = 0;
    a->open_count = 0;
    for (unsigned i = 0; i < t->count; i++) {
        unsigned grain = t->list[i];
        bool hot = t->heat[grain] != 0;
        for (unsigned page = grain * GRAIN; page < (grain + 1) * GRAIN; page++) {
            a->is_open[page] = hot;
            if (hot) a->open[a->open_count++] = page;
        }
        t->open[grain] = hot;
        if (hot) t->list[kept++] = grain;
        else a->work[closed++] = grain;
    }
    t->count = kept;
    t->loads++;
    protect_grains(a->work, closed, PROT_READ);
}

static void host_writable(const unsigned* pages, unsigned count)
{
    Arena* a = arena;
    unsigned from = a->tracking.count;
    for (unsigned i = 0; i < count; i++)
        if (!a->tracking.open[pages[i] / GRAIN]) opened(pages[i] / GRAIN);
    protect_grains(a->tracking.list + from, a->tracking.count - from, PROT_READ | PROT_WRITE);
}

static void host_check(void)
{
    const Tracking* t = &arena->tracking;
    if (memcmp(t->frames, t->kept, t->frames_size)) fatal("the game wrote to the stack it was started from");
}

static uintptr_t host_instruction(void* context)
{
#ifdef __arm64__
    return (uintptr_t) __darwin_arm_thread_state64_get_pc(((ucontext_t*) context)->uc_mcontext->__ss);
#else
    return (uintptr_t) ((ucontext_t*) context)->uc_mcontext->__ss.__rip;
#endif
}

static void host_worker(void (*crash)(int, siginfo_t*, void*))
{
    Arena* a = arena;
    Tracking* t = &a->tracking;
    unsigned grains = a->pages / GRAIN;
    t->open = chunk(a, grains);
    t->heat = chunk(a, grains);
    t->fault = chunk(a, grains * sizeof *t->fault);
    t->list = chunk(a, grains * sizeof *t->list);
    t->loads = AGAIN + 1;
    t->crash = crash;
    /* (Here and not before the fork, which leaves a word of its own in the loader's frames.) */
    t->kept = memcpy(chunk(a, t->frames_size), t->frames, t->frames_size);
    struct sigaction action = {.sa_sigaction = faulted, .sa_flags = SA_ONSTACK | SA_NODEFER | SA_SIGINFO};
    sigemptyset(&action.sa_mask);
    sigaction(SIGBUS, &action, 0);
    sigaction(SIGSEGV, &action, 0);
    for (unsigned r = 0; r < a->region_count; r++)
        if (mprotect((void*) a->regions[r].start, a->regions[r].end - a->regions[r].start, PROT_READ)) fatal("page protection");
}

static void host_origin(void (*track)(uintptr_t start, uintptr_t end))
{
    const struct mach_header_64* image = (const struct mach_header_64*) _dyld_get_image_header(0);
    uintptr_t slide = (uintptr_t) _dyld_get_image_vmaddr_slide(0), from, to;
    const struct load_command* command = (const struct load_command*) (image + 1);
    if (sysconf(_SC_PAGESIZE) > GRAIN * PAGE) native_fail("route arena page size");
    for (unsigned i = 0; i < image->ncmds; i++, command = (const struct load_command*) ((const char*) command + command->cmdsize)) {
        const struct segment_command_64* segment = (const struct segment_command_64*) command;
        /* (A segment the loader makes read-only once it has bound it is no concern of the game's.) */
        if (command->cmd != LC_SEGMENT_64 || !(segment->initprot & VM_PROT_WRITE) || segment->flags & SG_READ_ONLY) continue;
        from = segment->vmaddr + slide;
        track(from, from + (segment->vmsize + GRAIN * PAGE - 1) / (GRAIN * PAGE) * (GRAIN * PAGE));
    }
    native_heap_bound(RESERVE, &from, &to);
    track(from, to);
}

static void host_prepare(void) {}

__attribute__((noinline)) static void host_begin(void (*run)(void))
{
    Tracking* t = &arena->tracking;
    /* Up from the frame that called the arena: its caller's own variables are the first above it. */
    t->frames = (const unsigned char*) __builtin_frame_address(1) + 2 * sizeof(void*);
    t->frames_size = (size_t) ((const unsigned char*) pthread_get_stackaddr_np(pthread_self()) - t->frames);
    run();
    native_fail("route arena ended");       /* (No tail call: this frame stands under the arena's.) */
}
#endif
