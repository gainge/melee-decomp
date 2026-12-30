/* Route arena: the route server's run, with a branch undone in place of forked.
 *
 * The route server (route_server.c) snapshots by fork: a branch is a child
 * process, a kept state a parked one. A search asks for tens of thousands of
 * one-tick branches per tick of its own, from a thousand parked states, and
 * every fork, exit and copy-on-write fault of every process descended from one
 * server takes the same kernel locks: on sixteen cores more than half of a
 * search's time was the kernel's, and a branch cost ten ticks of the game.
 *
 * Here a state is an image: the content of every page of memory that differs
 * from the origin's. Workers (forked once, when the arena starts) each hold one
 * state in their own memory. A worker runs a branch where it stands, asks the
 * kernel which pages were written (userfaultfd write protection, resolved in
 * the kernel, read back through PAGEMAP_SCAN) and copies those back from the
 * image it had loaded. Images live in memory every worker shares, so any worker
 * loads any state, and keeping a state is writing its pages to a slot.
 *
 * A tick writes about seventy pages and a whole run a few hundred, of some ten
 * thousand: an image is a megabyte or two and a branch's undo a few dozen
 * microseconds.
 *
 * What makes the copy exact is that nothing the game can reach is left out:
 * every private writable mapping of the process is tracked, the C library's and
 * the first stack included. The arena's own state is in mappings made for it,
 * which are not tracked, and it runs on a stack of its own, so that a restore
 * cannot move the ground it stands on. After the origin is taken the arena
 * calls nothing that allocates: its bookkeeping would be undone with the game.
 * The heap is grown once beforehand, because a break moved during a branch
 * cannot be put back; if the game outgrows that the arena stops and says so.
 *
 * One thing in tracked memory is the kernel's and not the process's: the area
 * the C library registers for restartable sequences, in the thread's own block,
 * where the kernel writes the processor a thread is on and ends a process whose
 * copy it finds changed. An image holds that area as some worker last had it,
 * so the arena runs only where it is not registered (arena.py starts it with
 * GLIBC_TUNABLES=glibc.pthread.rseq=0).
 *
 * The director's side is arena.py. A worker's channel is a socket: messages
 * are a u32le length and that many bytes, a request then its replies.
 *
 *   request: u8 op, u32le slot (0xFFFFFFFF: the origin), u32le count, then
 *   count items, each run from the slot's state:
 *     'B' u32le n, n raw rows (48 bytes): the state after them
 *     'N' u32le steps, budget, flags, then the steps (as route_server.c 'N')
 *     'K' u32le slot, u32le n, n raw rows: as 'B', the state kept in that slot
 *     'S' as 'B', then a native stop: what a branch that stops leaves behind is
 *         for a test to look at, and the game's own stops are few
 *   reply, per item: u8 status (0 ran, 1 a native stop, 2 the run had ended),
 *     the state record (route.STATE_RECORD less its status byte), and for 'N'
 *     u8 stop (0 complete, 1 terminal, 2 budget, 3 timeout), u16le marks, then
 *     per mark u32le tick, u32le targets broken: the program's checkpoints.
 */
#ifndef __linux__
#include "host.h"

void native_route_arena(void)
{
    native_fail("unsupported route arena on this host");
}
#else
#define _GNU_SOURCE
#include "host.h"
#include <errno.h>
#include <fcntl.h>
#include <fenv.h>
#include <linux/fs.h>
#include <linux/userfaultfd.h>
#include <malloc.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/rseq.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <ucontext.h>
#include <unistd.h>

int native_route_state_binary(unsigned char* out, size_t size, unsigned tick, bool terminal);
typedef struct { int motion; unsigned broken; int airborne; unsigned walls; } NativeRouteMark;
void native_route_mark(NativeRouteMark* mark);
unsigned native_route_now(bool* over);
void native_route_rows(const unsigned char* rows, unsigned count);
const char* native_route_program(const unsigned char* data, unsigned steps, unsigned budget, unsigned flags,
                                 void (*seen)(void));
extern bool native_quiet_output;

enum { PAGE = 4096, ROW = 48, PROGRAM_STEP = ROW + 10, PROGRAM_STEPS = 256, RECORD = 293, REGIONS = 64,
       OWN = 32, MARKS = 64, WORKERS = 256 };
#define ORIGIN 0xFFFFFFFFu
#define RESERVE ((size_t) 16 << 20)     /* heap the game may come to allocate in a run */
#define STACK ((size_t) 8 << 20)
#define MESSAGE ((size_t) 32 << 20)

typedef struct { uintptr_t start, end; unsigned first; } Region;

typedef struct {
    Region regions[REGIONS];            /* every tracked mapping; `first` numbers its first page */
    unsigned region_count, pages, capacity;
    uintptr_t own[OWN][2];              /* the arena's own mappings, which are not tracked */
    unsigned own_count;
    uintptr_t* address;                 /* each tracked page's address */
    unsigned char* shared;
    unsigned char* base;                /* each tracked page as the origin has it */
    unsigned char* slots;               /* the images: u32 count, u32 serial, the page numbers, then the pages */
    unsigned slot_count, slot_pages;
    size_t slot_head, slot_bytes;
    int uffd, pagemap, channel;
    unsigned loaded, serial;            /* the image live memory holds, but for what is open: its slot, its serial */
    unsigned saved, index;              /* images this worker has saved; which worker it is */
    const unsigned char** source;       /* each page's content in that image */
    unsigned* image;                    /* the pages that image has of its own */
    unsigned image_count;
    unsigned* open;                     /* pages written since every page was last protected */
    unsigned open_count;
    unsigned char* is_open;
    unsigned char* marked;
    unsigned* work;
    unsigned char* in;
    unsigned char* out;
    size_t out_used;
    sigjmp_buf stop;
    volatile sig_atomic_t armed;
    unsigned job_milliseconds;
    const char* overruns;               /* BTT_ARENA_OVERRUNS: a folder for the inputs of jobs past their time */
    fenv_t fenv;
    uintptr_t brk;
    unsigned marks[2 * MARKS], mark_count;
    int sockets[WORKERS];
    unsigned workers;
    bool say;
    ucontext_t context;
} Arena;

/* Set before the origin is taken and never after: it is in tracked memory itself. */
static Arena* arena;

/* Memory of the arena's own: whole pages, and listed so that it is not tracked. `a` is the
 * arena, or null for the arena itself. */
static void* chunk(Arena* a, size_t size)
{
    size = (size + PAGE - 1) / PAGE * PAGE;
    void* p = mmap(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) native_fail("route arena memory");
    if (!a) a = p;
    if (a->own_count == OWN) native_fail("route arena memory");
    a->own[a->own_count][0] = (uintptr_t) p;
    a->own[a->own_count++][1] = (uintptr_t) p + size;
    return p;
}

/* A stop with the arena's own work: the worker ends, and the director sees its channel close. */
static void fatal(const char* message)
{
    static const char head[] = "route arena: ";
    if (write(2, head, sizeof head - 1) < 0 || write(2, message, strlen(message)) < 0 || write(2, "\n", 1) < 0) {}
    _exit(3);
}

static void read_all(void* out, size_t size)
{
    size_t done = 0;
    while (done < size) {
        ssize_t n = read(arena->channel, (char*) out + done, size - done);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _exit(0);
        done += (size_t) n;
    }
}

static void write_all(const void* data, size_t size)
{
    size_t done = 0;
    while (done < size) {
        ssize_t n = write(arena->channel, (const char*) data + done, size - done);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _exit(4);
        done += (size_t) n;
    }
}

static unsigned word(const unsigned char* at)
{
    return at[0] | at[1] << 8 | at[2] << 16 | (unsigned) at[3] << 24;
}

static void put(const void* data, size_t size)
{
    Arena* a = arena;
    if (a->out_used + size > MESSAGE) fatal("reply longer than a message");
    memcpy(a->out + a->out_used, data, size);
    a->out_used += size;
}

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
            long n = ioctl(a->pagemap, PAGEMAP_SCAN, &arg);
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

/* Live memory back to the image it was loaded from. */
static void undo(void)
{
    Arena* a = arena;
    scan(false);
    for (unsigned i = 0; i < a->open_count; i++) {
        unsigned page = a->open[i];
        memcpy((void*) a->address[page], a->source[page], PAGE);
    }
}

static unsigned char* slot_at(unsigned slot)
{
    Arena* a = arena;
    if (slot >= a->slot_count) fatal("slot out of range");
    return a->slots + (size_t) slot * a->slot_bytes;
}

/* Live memory to a slot's image (or the origin). Every page either image has of
 * its own, and every page open, is written; the rest is the origin's in both. */
static void load(unsigned slot)
{
    Arena* a = arena;
    if ((uintptr_t) syscall(SYS_brk, 0) != a->brk) fatal("the game's heap outgrew the arena's reserve");
    /* A slot is used again once its state is let go: the image is the one held only if its serial is. */
    unsigned serial = slot == ORIGIN ? 0 : word(slot_at(slot) + 4);
    if (slot == a->loaded && serial == a->serial) {
        undo();
        return;
    }
    scan(false);
    unsigned n = 0;
    for (unsigned i = 0; i < a->image_count; i++) {
        unsigned page = a->image[i];
        a->source[page] = a->base + (size_t) page * PAGE;
        a->marked[page] = 1;
        a->work[n++] = page;
    }
    for (unsigned i = 0; i < a->open_count; i++)
        if (!a->marked[a->open[i]]) {
            a->marked[a->open[i]] = 1;
            a->work[n++] = a->open[i];
        }
    a->image_count = 0;
    if (slot != ORIGIN) {
        const unsigned char* at = slot_at(slot);
        unsigned count = word(at);
        if (count > a->slot_pages) fatal("image longer than its slot");
        for (unsigned i = 0; i < count; i++) {
            unsigned page = word(at + 8 + 4 * (size_t) i);
            if (page >= a->pages) fatal("image page out of range");
            a->source[page] = at + a->slot_head + (size_t) i * PAGE;
            if (!a->marked[page]) {
                a->marked[page] = 1;
                a->work[n++] = page;
            }
            a->image[i] = page;
        }
        a->image_count = count;
    }
    for (unsigned i = 0; i < n; i++) {
        unsigned page = a->work[i];
        memcpy((void*) a->address[page], a->source[page], PAGE);
        a->marked[page] = 0;
    }
    scan(true);
    a->loaded = slot;
    a->serial = serial;
}

/* Live memory as an image in a slot: the pages the loaded image has, and those written since. */
static void save(unsigned slot)
{
    Arena* a = arena;
    unsigned char* at = slot_at(slot);
    unsigned n = 0;
    scan(false);
    for (unsigned pass = 0; pass < 2; pass++) {
        const unsigned* pages = pass ? a->open : a->image;
        unsigned count = pass ? a->open_count : a->image_count;
        for (unsigned i = 0; i < count; i++) {
            unsigned page = pages[i];
            if (a->marked[page]) continue;
            if (n == a->slot_pages) fatal("a state has more pages of its own than a slot holds");
            a->marked[page] = 1;
            memcpy(at + 8 + 4 * (size_t) n, &page, 4);
            memcpy(at + a->slot_head + (size_t) n * PAGE, (const void*) a->address[page], PAGE);
            n++;
        }
    }
    for (unsigned i = 0; i < a->image_count; i++) a->marked[a->image[i]] = 0;
    for (unsigned i = 0; i < a->open_count; i++) a->marked[a->open[i]] = 0;
    /* No two images ever saved share a serial: the worker's number, then its count of them. */
    unsigned serial = (a->index + 1) << 24 | (++a->saved & 0xFFFFFF);
    memcpy(at, &n, 4);
    memcpy(at + 4, &serial, 4);
}

typedef struct {
    unsigned char op;
    const unsigned char* data;
    unsigned count, budget, flags;
    const char* stop;
} Job;

/* A state a program comes on along its way: its tick and the targets broken there. */
static void seen(void)
{
    Arena* a = arena;
    NativeRouteMark mark;
    bool over;
    native_route_mark(&mark);
    if (a->mark_count == MARKS) return;
    a->marks[2 * a->mark_count] = native_route_now(&over);
    a->marks[2 * a->mark_count++ + 1] = mark.broken;
}

/* With BTT_ARENA_STOPS set, what each stop was goes to stderr: a branch's stop is otherwise only its status. */
static void said(const char* message)
{
    if (!arena->say) return;
    if (write(2, "route arena stop: ", 18) < 0 || write(2, message, strlen(message)) < 0 || write(2, "\n", 1) < 0) {}
}

static void stopped(const char* message)
{
    if (!arena || !arena->armed) return;
    said(message);
    siglongjmp(arena->stop, 1);
}

static void crashed(int signal, siginfo_t* info, void* context)
{
    /* Where, for whoever reads the stop: the address faulted on and the instruction, in hex. */
    char text[64] = "signal .. at ................ in ................";
    uintptr_t values[2] = {(uintptr_t) info->si_addr, (uintptr_t) ((ucontext_t*) context)->uc_mcontext.gregs[16]}     /* 16: the instruction pointer, on x86-64 */;
    text[7] = (char) ('0' + signal / 10), text[8] = (char) ('0' + signal % 10);
    for (unsigned v = 0; v < 2; v++)
        for (unsigned digit = 0; digit < 16; digit++)
            text[13 + 20 * v + digit] = "0123456789abcdef"[values[v] >> (60 - 4 * digit) & 15];
    if (!arena->armed) fatal(text);
    said(text);
    siglongjmp(arena->stop, 2);
}

/* A tick the game never finishes is a stop like a crash: collision divides a move into steps of
 * a fixed length, and a state whose move is absurdly long spends hours in one tick. A job's ticks
 * are thousands at most and take well under a second, so this much processor time is no job's
 * (BTT_ARENA_JOB_MS sets another, for tests). */
enum { JOB_MILLISECONDS = 20000 };

const unsigned char* native_raw_history(unsigned* ticks);

static void overran(int signal)
{
    (void) signal;
    if (!arena->armed) return;
    if (arena->say) {
        /* Where the game stood, for whoever reads the stop: the state record in hex. */
        static unsigned char record[RECORD];
        static char text[2 * RECORD + 1];
        bool ended;
        unsigned tick = native_route_now(&ended);
        if (native_route_state_binary(record, RECORD, tick, ended) == RECORD) {
            for (unsigned i = 0; i < RECORD; i++)
                text[2 * i] = "0123456789abcdef"[record[i] >> 4], text[2 * i + 1] = "0123456789abcdef"[record[i] & 15];
            said(text);
        }
    }
    if (arena->overruns) {
        /* The inputs from the origin to the tick that did not end, for a capture to say what the game does there. */
        char name[512];
        unsigned ticks;
        const unsigned char* rows = native_raw_history(&ticks);
        int length = snprintf(name, sizeof name, "%s/overrun-%d-%u.rows", arena->overruns, (int) getpid(), ticks);
        int file = length > 0 && (size_t) length < sizeof name ? open(name, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644) : -1;
        if (file >= 0) {
            if (write(file, rows, (size_t) ticks * ROW) < 0) {}
            close(file);
        }
    }
    said("a job past its time");
    siglongjmp(arena->stop, 2);
}

static void limit(unsigned milliseconds)
{
    struct itimerval timer = {.it_value = {.tv_sec = milliseconds / 1000, .tv_usec = milliseconds % 1000 * 1000}};
    setitimer(ITIMER_VIRTUAL, &timer, 0);
}

/* A job run where the worker stands: nonzero if the game stopped in it. Its
 * writes, a stop's included, are undone by the caller. */
static int run(Job* job)
{
    Arena* a = arena;
    Job* volatile held = job;
    int stop = sigsetjmp(a->stop, 1);
    if (!stop) {
        a->armed = 1;
        limit(a->job_milliseconds);
        if (held->op == 'N')
            held->stop = native_route_program(held->data, held->count, held->budget, held->flags, seen);
        else
            native_route_rows(held->data, held->count);
        if (held->op == 'S') native_fail("a stop asked of the route arena");
    }
    limit(0);
    a->armed = 0;
    if (stop) fesetenv(&a->fenv);
    return stop;
}

static const unsigned char* request(const unsigned char* at, const unsigned char* end)
{
    Arena* a = arena;
    if (end - at < 9) fatal("short request");
    unsigned char op = at[0];
    unsigned slot = word(at + 1), count = word(at + 5);
    at += 9;
    load(slot);
    bool over;
    native_route_now(&over);
    for (unsigned index = 0; index < count; index++) {
        Job job = {.op = op};
        unsigned keep = 0;
        if (op == 'B' || op == 'K' || op == 'S') {
            if (end - at < (op == 'K' ? 8 : 4)) fatal("short item");
            if (op == 'K') {
                keep = word(at);
                at += 4;
            }
            job.count = word(at);
            job.data = at + 4;
            if (job.count > 10000 || (size_t) (end - job.data) < (size_t) job.count * ROW) fatal("item rows");
            at = job.data + (size_t) job.count * ROW;
        } else if (op == 'N') {
            if (end - at < 12) fatal("short program");
            job.count = word(at), job.budget = word(at + 4), job.flags = word(at + 8);
            job.data = at + 12;
            if (!job.count || job.count > PROGRAM_STEPS || !job.budget || job.budget > 10000 || job.flags > 3 ||
                (size_t) (end - job.data) < (size_t) job.count * PROGRAM_STEP)
                fatal("program");
            at = job.data + (size_t) job.count * PROGRAM_STEP;
        } else
            fatal("request");
        unsigned char reply[1 + RECORD] = {0};
        a->mark_count = 0;
        if (over && (job.count || op == 'N'))
            reply[0] = 2;
        else if ((job.count || op == 'S') && run(&job))
            reply[0] = 1;
        else {
            bool ended;
            unsigned tick = native_route_now(&ended);
            if (native_route_state_binary(reply + 1, RECORD, tick, ended) != RECORD) fatal("state record");
            if (op == 'K') save(keep);
        }
        put(reply, sizeof reply);
        if (op == 'N') {
            const char* stop = reply[0] ? "" : job.stop;
            unsigned char tail[3] = {stop[0] == 'c' ? 0 : stop[0] == 'b' ? 2 : stop[0] == 't' && stop[1] == 'e' ? 1 : 3,
                                     (unsigned char) a->mark_count, 0};
            put(tail, 3);
            put(a->marks, (size_t) a->mark_count * 8);
        }
        undo();
    }
    return at;
}

static void serve(void)
{
    Arena* a = arena;
    for (;;) {
        unsigned char size[4];
        read_all(size, 4);
        unsigned length = word(size);
        if (length > MESSAGE) fatal("message too long");
        read_all(a->in, length);
        a->out_used = 4;
        for (const unsigned char* at = a->in; at < a->in + length;) at = request(at, a->in + length);
        unsigned replied = (unsigned) (a->out_used - 4);
        memcpy(a->out, &replied, 4);
        write_all(a->out, a->out_used);
    }
}

static void worker(unsigned index)
{
    Arena* a = arena;
    for (unsigned i = 0; i < a->workers; i++)
        if (i != index) close(a->sockets[i]);
    a->channel = a->sockets[index];
    a->index = index;
    a->uffd = (int) syscall(SYS_userfaultfd, O_CLOEXEC | UFFD_USER_MODE_ONLY);
    struct uffdio_api api = {.api = UFFD_API, .features = UFFD_FEATURE_WP_ASYNC | UFFD_FEATURE_WP_UNPOPULATED};
    if (a->uffd < 0 || ioctl(a->uffd, UFFDIO_API, &api)) fatal("this kernel has no asynchronous write protection");
    for (unsigned r = 0; r < a->region_count; r++) {
        struct uffdio_register tracked = {.range = {a->regions[r].start, a->regions[r].end - a->regions[r].start},
                                          .mode = UFFDIO_REGISTER_MODE_WP};
        if (ioctl(a->uffd, UFFDIO_REGISTER, &tracked)) fatal("a mapping cannot be tracked");
    }
    a->pagemap = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    if (a->pagemap < 0) fatal("pagemap");
    stack_t other = {.ss_sp = chunk(a, 1 << 16), .ss_size = 1 << 16};
    struct sigaction action = {.sa_sigaction = crashed, .sa_flags = SA_ONSTACK | SA_NODEFER | SA_SIGINFO};
    sigemptyset(&action.sa_mask);
    if (sigaltstack(&other, 0)) fatal("signal stack");
    for (int signal = 1; signal < 32; signal++)
        if (signal == SIGSEGV || signal == SIGBUS || signal == SIGFPE || signal == SIGILL || signal == SIGABRT)
            sigaction(signal, &action, 0);
    struct sigaction late = {.sa_handler = overran, .sa_flags = SA_ONSTACK | SA_NODEFER};
    sigemptyset(&late.sa_mask);
    sigaction(SIGVTALRM, &late, 0);
    fegetenv(&a->fenv);
    /* The fork itself wrote to this process's memory (the C library's, at least): the origin again. */
    for (unsigned page = 0; page < a->pages; page++) {
        a->source[page] = a->base + (size_t) page * PAGE;
        if (memcmp((const void*) a->address[page], a->source[page], PAGE))
            memcpy((void*) a->address[page], a->source[page], PAGE);
    }
    a->loaded = ORIGIN;
    a->serial = 0;
    scan(true);
    unsigned hello[2] = {0x41545442u, a->pages};
    write_all(hello, sizeof hello);
    serve();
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

static void track(uintptr_t start, uintptr_t end, bool file)
{
    Arena* a = arena;
    if (file) native_fail("route arena file mapping left");
    unsigned count = (unsigned) ((end - start) / PAGE);
    if (a->region_count == REGIONS || a->pages + count > a->capacity) native_fail("route arena has too much to track");
    a->regions[a->region_count++] = (Region) {start, end, a->pages};
    for (unsigned i = 0; i < count; i++) a->address[a->pages++] = start + (uintptr_t) i * PAGE;
}

/* On the arena's stack: the origin taken, the workers forked, and then only their end waited for. */
static void begin(void)
{
    Arena* a = arena;
    mappings(make_anonymous);
    mappings(track);
    for (unsigned page = 0; page < a->pages; page++)
        memcpy(a->base + (size_t) page * PAGE, (const void*) a->address[page], PAGE);
    unsigned header[4] = {0x41545442u, a->pages, a->slot_count, a->slot_pages};
    memcpy(a->shared, header, sizeof header);
    a->brk = (uintptr_t) syscall(SYS_brk, 0);
    for (unsigned i = 0; i < a->workers; i++) {
        pid_t child = fork();
        if (child < 0) native_fail("route arena fork");
        if (!child) worker(i);
    }
    for (unsigned i = 0; i < a->workers; i++) close(a->sockets[i]);
    while (wait(0) > 0 || errno == EINTR) {}
    _exit(0);
}

static unsigned long setting(const char* name)
{
    const char* text = getenv(name);
    if (!text) native_fail("route arena settings");
    return strtoul(text, 0, 10);
}

/* BTT_ARENA_SHM is the shared memory's descriptor: a header page, BTT_ARENA_BASE_PAGES
 * for the origin, then BTT_ARENA_SLOTS slots of BTT_ARENA_SLOT_PAGES pages each behind
 * their page numbers. BTT_ARENA_SOCKETS lists one descriptor per worker. */
void native_route_arena(void)
{
    if (__rseq_size) native_fail("the route arena needs GLIBC_TUNABLES=glibc.pthread.rseq=0");
    fflush(stdout);
    native_quiet_output = true;
    int null = open("/dev/null", O_WRONLY);
    if (null < 0 || dup2(null, 1) < 0) native_fail("route arena observation sink");
    close(null);
    /* The heap the game may come to want, had now, and never given back or taken elsewhere. */
    mallopt(M_MMAP_MAX, 0);
    mallopt(M_TRIM_THRESHOLD, 1 << 30);
    /* Through a pointer the compiler cannot see through: an allocation freed unused is one it removes. */
    void* (*volatile allocate)(size_t) = malloc;
    void* reserve = allocate(RESERVE);
    if (!reserve) native_fail("route arena heap reserve");
    free(reserve);
    Arena* a = chunk(0, sizeof *a);
    int shm = (int) setting("BTT_ARENA_SHM");
    unsigned long base_pages = setting("BTT_ARENA_BASE_PAGES");
    a->slot_count = (unsigned) setting("BTT_ARENA_SLOTS");
    a->slot_pages = (unsigned) setting("BTT_ARENA_SLOT_PAGES");
    a->slot_head = (8 + 4 * (size_t) a->slot_pages + PAGE - 1) / PAGE * PAGE;
    a->slot_bytes = a->slot_head + (size_t) a->slot_pages * PAGE;
    size_t size = (1 + base_pages) * PAGE + (size_t) a->slot_count * a->slot_bytes;
    struct stat held;
    if (fstat(shm, &held) || (size_t) held.st_size < size) native_fail("route arena shared memory is too small");
    a->shared = mmap(0, size, PROT_READ | PROT_WRITE, MAP_SHARED, shm, 0);
    if (a->shared == MAP_FAILED) native_fail("route arena shared memory");
    a->base = a->shared + PAGE;
    a->slots = a->base + base_pages * PAGE;
    a->capacity = (unsigned) base_pages;
    a->address = chunk(a, a->capacity * sizeof *a->address);
    a->source = chunk(a, a->capacity * sizeof *a->source);
    a->image = chunk(a, a->capacity * sizeof *a->image);
    a->open = chunk(a, a->capacity * sizeof *a->open);
    a->work = chunk(a, a->capacity * sizeof *a->work);
    a->is_open = chunk(a, a->capacity);
    a->marked = chunk(a, a->capacity);
    a->in = chunk(a, MESSAGE);
    a->out = chunk(a, MESSAGE);
    char* list = getenv("BTT_ARENA_SOCKETS");
    if (!list) native_fail("route arena settings");
    for (char* at = list; *at && a->workers < WORKERS;) {
        a->sockets[a->workers++] = (int) strtol(at, &at, 10);
        if (*at == ',') at++;
    }
    if (!a->workers) native_fail("route arena has no workers");
    a->say = getenv("BTT_ARENA_STOPS") != 0;
    a->overruns = getenv("BTT_ARENA_OVERRUNS");
    a->job_milliseconds = getenv("BTT_ARENA_JOB_MS") ? (unsigned) atoi(getenv("BTT_ARENA_JOB_MS")) : JOB_MILLISECONDS;
    arena = a;
    native_stop_hook = stopped;
    if (getcontext(&a->context)) native_fail("route arena context");
    a->context.uc_stack.ss_sp = chunk(a, STACK);
    a->context.uc_stack.ss_size = STACK;
    a->context.uc_link = 0;
    makecontext(&a->context, begin, 0);
    setcontext(&a->context);
    native_fail("route arena context switch");
}
#endif
