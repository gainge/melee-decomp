/* The route arena's page tracking on Linux (route_arena.c says what each part is for): userfaultfd
 * write protection resolved in the kernel, read back through PAGEMAP_SCAN. Every private writable
 * mapping of the process is tracked, the C library's and the first stack included, so the arena
 * runs on a stack of its own and a restore cannot move the ground it stands on.
 *
 * One thing in tracked memory is the kernel's and not the process's: the area the C library
 * registers for restartable sequences, in the thread's own block, where the kernel writes the
 * processor a thread is on and ends a process whose copy it finds changed. An image holds that
 * area as some worker last had it, so the arena runs only where it is not registered (arena.py
 * starts it with GLIBC_TUNABLES=glibc.pthread.rseq=0). */
#ifndef ROUTE_ARENA_HOST
#include <linux/fs.h>
#include <linux/userfaultfd.h>
#include <malloc.h>
#include <sys/ioctl.h>
#include <sys/rseq.h>
#include <sys/syscall.h>
#include <ucontext.h>

#define STACK ((size_t) 8 << 20)
enum { CLEAN_OPEN = 0 };

typedef struct {
    int uffd, pagemap;
    uintptr_t brk;
    ucontext_t context;
} Tracking;
#else
/* The pages written since they were last protected join the open ones. With
 * `protect` every page is protected again and none is open: a write to one is
 * then seen by the next scan. */
static void scan(bool protect)
{
    Arena* a = arena;
    struct page_region found[256];
    for (unsigned r = 0; r < a->region_count; r++) {
        const Region* region = &a->regions[r];
        struct pm_scan_arg arg = {.size = sizeof arg, .flags = protect ? PM_SCAN_WP_MATCHING | PM_SCAN_CHECK_WPASYNC : 0,
                                  .start = region->start, .end = region->end,
                                  .vec = (uintptr_t) found, .vec_len = 256,
                                  .category_mask = PAGE_IS_WRITTEN, .return_mask = PAGE_IS_WRITTEN};
        while (arg.start < arg.end) {
            long n = ioctl(a->tracking.pagemap, PAGEMAP_SCAN, &arg);
            if (n < 0) fatal("page scan");
            for (long i = 0; i < n && !protect; i++)
                for (uintptr_t at = found[i].start; at < found[i].end; at += PAGE) {
                    unsigned page = region->first + (unsigned) ((at - region->start) / PAGE);
                    if (!a->is_open[page]) {
                        a->is_open[page] = 1;
                        a->open[a->open_count++] = page;
                    }
                }
            if (!arg.walk_end || arg.walk_end >= arg.end) break;
            arg.start = arg.walk_end;
        }
    }
    if (protect) {
        for (unsigned i = 0; i < a->open_count; i++) a->is_open[a->open[i]] = 0;
        a->open_count = 0;
    }
}

static void host_writable(const unsigned* pages, unsigned count) { (void) pages, (void) count; }

static void host_check(void)
{
    if ((uintptr_t) syscall(SYS_brk, 0) != arena->tracking.brk) fatal("the game's heap outgrew the arena's reserve");
}

static uintptr_t host_instruction(void* context)
{
    return (uintptr_t) ((ucontext_t*) context)->uc_mcontext.gregs[16];     /* 16: the instruction pointer, on x86-64 */
}

static void host_worker(void (*crash)(int, siginfo_t*, void*))
{
    Arena* a = arena;
    (void) crash;
    a->tracking.uffd = (int) syscall(SYS_userfaultfd, O_CLOEXEC | UFFD_USER_MODE_ONLY);
    struct uffdio_api api = {.api = UFFD_API, .features = UFFD_FEATURE_WP_ASYNC | UFFD_FEATURE_WP_UNPOPULATED};
    if (a->tracking.uffd < 0 || ioctl(a->tracking.uffd, UFFDIO_API, &api)) fatal("this kernel has no asynchronous write protection");
    for (unsigned r = 0; r < a->region_count; r++) {
        struct uffdio_register tracked = {.range = {a->regions[r].start, a->regions[r].end - a->regions[r].start},
                                          .mode = UFFDIO_REGISTER_MODE_WP};
        if (ioctl(a->tracking.uffd, UFFDIO_REGISTER, &tracked)) fatal("a mapping cannot be tracked");
    }
    a->tracking.pagemap = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    if (a->tracking.pagemap < 0) fatal("pagemap");
}

#if defined(__x86_64__)
/* A private writable mapping of a file cannot be write-protected by userfaultfd;
 * the same bytes in anonymous memory at the same address can. Nothing may be
 * read from the mapping between the two copies, the C library's own included,
 * so this calls nothing and the system call is made here. */
__attribute__((noinline, optimize("no-tree-loop-distribute-patterns")))
static bool anonymous(uintptr_t start, size_t size, unsigned char* spare)
{
    const unsigned char* from = (const unsigned char*) start;
    for (size_t i = 0; i < size; i++) spare[i] = from[i];
    long got;
    register long flags __asm__("r10") = MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED;
    register long fd __asm__("r8") = -1;
    register long offset __asm__("r9") = 0;
    __asm__ volatile("syscall" : "=a"(got)
                     : "a"((long) SYS_mmap), "D"(start), "S"(size), "d"((long) (PROT_READ | PROT_WRITE)),
                       "r"(flags), "r"(fd), "r"(offset)
                     : "rcx", "r11", "memory");
    if ((uintptr_t) got != start) return false;
    unsigned char* to = (unsigned char*) start;
    for (size_t i = 0; i < size; i++) to[i] = spare[i];
    return true;
}
#endif

/* Every private writable stretch of memory but the arena's own, as `use` wants it. */
static void mappings(void (*use)(uintptr_t start, uintptr_t end, bool file))
{
    /* Read whole before any is used: using one changes the list being read. */
    static char text[1 << 16];
    int fd = open("/proc/self/maps", O_RDONLY);
    size_t used = 0;
    for (ssize_t n; fd >= 0 && (n = read(fd, text + used, sizeof text - 1 - used)) > 0;) used += (size_t) n;
    if (fd < 0 || used == sizeof text - 1) native_fail("route arena mappings");
    close(fd);
    text[used] = 0;
    for (char* line = text; *line;) {
        char* next = strchr(line, '\n');
        if (next) *next++ = 0;
        unsigned long start, end;
        char perms[8] = "";
        int name = 0;
        if (sscanf(line, "%lx-%lx %7s %*s %*s %*s %n", &start, &end, perms, &name) >= 3 &&
            perms[0] == 'r' && perms[1] == 'w' && perms[3] == 'p') {
            /* The parts of it that are not the arena's: a mapping of the arena's made next to one
             * of the game's is one mapping with it, as the kernel lists them. */
            for (uintptr_t at = start; at < end;) {
                uintptr_t from = end, to = end;
                for (unsigned i = 0; i < arena->own_count; i++)
                    if (arena->own[i][1] > at && arena->own[i][0] < from) from = arena->own[i][0], to = arena->own[i][1];
                if (from > at) use(at, from < end ? from : end, name && line[name] == '/');
                at = to;
            }
        }
        if (!next) break;
        line = next;
    }
}

static void make_anonymous(uintptr_t start, uintptr_t end, bool file)
{
    if (!file) return;
#if defined(__x86_64__)
    size_t size = end - start;
    unsigned char* spare = mmap(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (spare == MAP_FAILED || !anonymous(start, size, spare)) native_fail("route arena mapping copy");
    munmap(spare, size);
#else
    native_fail("the route arena is for x86-64");
#endif
}

static void (*host_track)(uintptr_t start, uintptr_t end);

static void track_anonymous(uintptr_t start, uintptr_t end, bool file)
{
    if (file) native_fail("route arena file mapping left");
    host_track(start, end);
}

static void host_origin(void (*track)(uintptr_t start, uintptr_t end))
{
    host_track = track;
    mappings(make_anonymous);
    mappings(track_anonymous);
    arena->tracking.brk = (uintptr_t) syscall(SYS_brk, 0);
}

static void host_prepare(void)
{
    if (__rseq_size) native_fail("the route arena needs GLIBC_TUNABLES=glibc.pthread.rseq=0");
    /* The heap the game may come to want, had now, and never given back or taken elsewhere. */
    mallopt(M_MMAP_MAX, 0);
    mallopt(M_TRIM_THRESHOLD, 1 << 30);
    /* Through a pointer the compiler cannot see through: an allocation freed unused is one it removes. */
    void* (*volatile allocate)(size_t) = malloc;
    void* reserve = allocate(RESERVE);
    if (!reserve) native_fail("route arena heap reserve");
    free(reserve);
}

static void host_begin(void (*run)(void))
{
    Arena* a = arena;
    if (getcontext(&a->tracking.context)) native_fail("route arena context");
    a->tracking.context.uc_stack.ss_sp = chunk(a, STACK);
    a->tracking.context.uc_stack.ss_size = STACK;
    a->tracking.context.uc_link = 0;
    makecontext(&a->tracking.context, run, 0);
    setcontext(&a->tracking.context);
    native_fail("route arena context switch");
}
#endif
