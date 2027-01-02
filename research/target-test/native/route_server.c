/* Route server: one course run held at a completed scene-tick boundary, driven
 * by commands on stdin, with fork() as the snapshot.
 *
 * The engine keeps its state in process-wide globals, so a forked child is an
 * exact copy (memory, pointers, object order, RNG) without any state audit.
 * PUSH forks: the child continues as the server and the parent waits as the
 * saved snapshot. POP ends the child, and the parent resumes exactly where it
 * forked. A native stop inside a branch ends only that child; the parent then
 * reports its exit status, so the snapshot survives an unsupported path.
 *
 * Commands and replies alternate strictly, and stdin is read with read(2), so
 * no process ever holds input buffered past its command across a fork.
 *
 *   'S' u32le n, n raw rows (48 bytes)  step n ticks (stops at the outcome)
 *   'T' as S, replied as one binary record: u8 status (0 stepped, 1 the run
 *       had already ended and no tick ran), then the state as the packed
 *       little-endian struct native_route_state_binary writes (build_outcome.py)
 *   'B' u32le count, then count times:   run each branch from here and come back;
 *       u32le n, n raw rows             one 'branch' reply each, after its state
 *   'P'                                 push a snapshot
 *   'Q'                                 pop to the last snapshot
 *   'K' u32le n, n raw rows (n may be 0) keep: a new snapshot server n ticks on
 *   'G'                                 geometry: every collision line as it is now
 *   'I'                                 items: every live item as it is now
 *   'D'                                 detail: the fighter and scene fields a
 *                                       capture row records beyond the state reply
 *   'M' u32le count, then count programs: run each from here and come back;
 *       a program is u32le steps, each a raw row (48 bytes), u16le min,
 *       u16le max, u8 condition, a pad byte and an f32le parameter: the row is
 *       applied at least min ticks, then until the condition holds (checked
 *       before each tick) or max ticks. One 'program' reply each, after its
 *       state and its 'durations' (the ticks each step ran)
 *   'N' as M, but each program starts with u32le steps, budget, flags;
 *       flags bit 0 aborts on a conditional timeout. Budget counts actual ticks.
 *       Bit 1 requests intermediate state replies at input-step boundaries,
 *       motion/contact changes and target breaks, before the final state reply.
 *   'X'                                 exit
 *
 * A kept snapshot is a parked server of its own, so a search can return to any
 * state it kept, not only the last pushed one. It is a grandchild (reparented,
 * so no server waits for it), reached through a connection to the Unix socket
 * BTT_ROUTE_SOCKET names: it connects, says hello with its pid and state, and
 * then takes the same commands there. A native stop while it steps ends it
 * before it connects; the keeping server reports its stderr. Closing its
 * connection ends it, as closing stdin ends the server. Keeping needs the
 * quiet server, since a snapshot's observations would interleave with stdout.
 *
 * Every reply is one JSON line on the connection's channel (the original stdout
 * for the first server). Per-tick observations
 * go there too only with --route-server-observe; otherwise they are not
 * formatted (quiet_output.c) and anything else written to stdout is discarded. */
#include "host.h"
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

bool native_integrated_tick_step(unsigned tick, bool last);
int native_route_state(char* out, size_t size, unsigned tick, bool terminal);
int native_route_state_binary(unsigned char* out, size_t size, unsigned tick, bool terminal);
int native_route_geometry(char* out, size_t size, unsigned tick);
int native_route_items(char* out, size_t size, unsigned tick);
int native_route_fighter(char* out, size_t size, unsigned tick);
int native_route_detail(char* out, size_t size, unsigned tick);
typedef struct { int motion; unsigned broken; int airborne; unsigned walls; } NativeRouteMark;
void native_route_mark(NativeRouteMark* mark);
bool native_route_condition(int condition, float param, const NativeRouteMark* mark);
void native_raw_server_row(unsigned tick, const unsigned char* row);
extern bool native_quiet_output;

#define ROW 48u

static int command_fd, reply_fd;
static unsigned tick, depth;
static bool ended, quiet;

static void write_all(const char* data, size_t size)
{
    while (size) {
        ssize_t n = write(reply_fd, data, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _exit(4);
        data += n;
        size -= (size_t) n;
    }
}

/* EOF means the client is gone; every process in the stack then exits. */
static void read_all(void* out, size_t size)
{
    unsigned char* data = out;
    while (size) {
        ssize_t n = read(command_fd, data, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) { fflush(stdout); _exit(0); }
        data += n;
        size -= (size_t) n;
    }
}

static void reply(const char* format, ...)
{
    char line[512];
    va_list args;
    va_start(args, format);
    int n = vsnprintf(line, sizeof line, format, args);
    va_end(args);
    if (n < 0 || (size_t) n >= sizeof line) native_fail("route server reply overflow");
    fflush(stdout);
    write_all(line, (size_t) n);
}

static void reply_state(void)
{
    char line[1024];
    int n = native_route_state(line, sizeof line, tick, ended);
    if (n < 0 || (size_t) n >= sizeof line) native_fail("route server state overflow");
    fflush(stdout);
    write_all(line, (size_t) n);
}

static unsigned char* read_rows(unsigned* count, bool allow_empty)
{
    unsigned char size[4];
    read_all(size, 4);
    *count = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
    if ((!*count && !allow_empty) || *count > 10000) native_fail("route server step count");
    /* Static, not heap: the server's own allocations would move the addresses of
     * objects the game allocates later, and those addresses are in the state hash. */
    static unsigned char rows[10000 * ROW];
    read_all(rows, (size_t) *count * ROW);
    return rows;
}

static void run_rows(const unsigned char* rows, unsigned count)
{
    for (unsigned i = 0; i < count && !ended; i++) {
        native_raw_server_row(tick + 1, rows + (size_t) i * ROW);
        ended = native_integrated_tick_step(++tick, false);
    }
}

static void step(void)
{
    unsigned count;
    unsigned char* rows = read_rows(&count, false);
    if (ended) {
        reply("{\"route_server\":\"error\",\"message\":\"run already ended\",\"tick\":%u}\n", tick);
        return;
    }
    run_rows(rows, count);
    reply_state();
}

/* The binary step: a fixed-size reply whatever happened, so the client reads
 * one record without inspecting a kind byte first. */
static void step_binary(void)
{
    unsigned count;
    unsigned char* rows = read_rows(&count, false);
    unsigned char record[1 + NATIVE_ROUTE_RECORD];
    record[0] = ended;
    if (!ended) run_rows(rows, count);
    int n = native_route_state_binary(record + 1, sizeof record - 1, tick, ended);
    if (n < 0) native_fail("route server binary state overflow");
    fflush(stdout);
    write_all((const char*) record, (size_t) n + 1);
}

static void push(void)
{
    fflush(stdout);
    fflush(stderr);
    pid_t child = fork();
    if (child < 0) native_fail("route server fork");
    if (!child) {
        depth++;
        reply("{\"route_server\":\"pushed\",\"depth\":%u,\"tick\":%u}\n", depth, tick);
        return;
    }
    int status;
    while (waitpid(child, &status, 0) < 0)
        if (errno != EINTR) native_fail("route server wait");
    int code = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    reply("{\"route_server\":\"popped\",\"depth\":%u,\"tick\":%u,\"child_status\":%d}\n", depth, tick, code);
}

/* JSON string body for captured stderr: quotes, backslashes and controls escaped. */
static size_t escape(char* out, size_t room, const char* text, size_t size)
{
    size_t n = 0;
    for (size_t i = 0; i < size && n + 7 < room; i++) {
        unsigned char c = (unsigned char) text[i];
        if (c == '"' || c == '\\') { out[n++] = '\\'; out[n++] = (char) c; }
        else if (c < 0x20 || c >= 0x80) n += (size_t) snprintf(out + n, room - n, "\\u%04x", c);
        else out[n++] = (char) c;
    }
    return n;
}

/* Each branch's stderr goes through its own pipe, read to EOF before the wait,
 * so a stop's message belongs to its branch and a long report cannot block. */
static void branches(void)
{
    unsigned char size[4];
    read_all(size, 4);
    unsigned count = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
    if (!count || count > 100000) native_fail("route server branch count");
    if (ended) native_fail("route server branches after the run ended");
    for (unsigned index = 0; index < count; index++) {
        int channel[2];
        fflush(stdout);
        fflush(stderr);
        if (pipe(channel)) native_fail("route server branch pipe");
        pid_t child = fork();
        if (child < 0) native_fail("route server fork");
        if (!child) {
            close(channel[0]);
            dup2(channel[1], 2);
            close(channel[1]);
            depth++;
            step();
            fflush(stdout);
            _exit(0);
        }
        close(channel[1]);
        static char text[1 << 16];
        size_t used = 0;
        for (;;) {
            char chunk[4096];
            ssize_t n = read(channel[0], chunk, sizeof chunk);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            size_t keep = used + (size_t) n > sizeof text ? sizeof text - used : (size_t) n;
            memcpy(text + used, chunk, keep);
            used += keep;
        }
        close(channel[0]);
        int status;
        while (waitpid(child, &status, 0) < 0)
            if (errno != EINTR) native_fail("route server wait");
        int code = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
        static char escaped[6 * (1 << 12) + 1];
        size_t shown = escape(escaped, sizeof escaped, text + (used > 4096 ? used - 4096 : 0), used > 4096 ? 4096 : used);
        char head[128];
        int n = snprintf(head, sizeof head, "{\"route_server\":\"branch\",\"index\":%u,\"child_status\":%d,\"stderr\":\"", index, code);
        fflush(stdout);
        write_all(head, (size_t) n);
        write_all(escaped, shown);
        write_all("\"}\n", 3);
    }
}

/* Reads fd to EOF, keeping the last 4 KiB, and returns it JSON-escaped. */
static const char* drain_escaped(int fd)
{
    static char text[1 << 16];
    static char escaped[6 * (1 << 12) + 1];
    size_t used = 0;
    for (;;) {
        char chunk[4096];
        ssize_t n = read(fd, chunk, sizeof chunk);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        size_t take = used + (size_t) n > sizeof text ? sizeof text - used : (size_t) n;
        memcpy(text + used, chunk, take);
        used += take;
    }
    size_t shown = escape(escaped, sizeof escaped - 1, text + (used > 4096 ? used - 4096 : 0), used > 4096 ? 4096 : used);
    escaped[shown] = 0;
    return escaped;
}

static void keep(void)
{
    unsigned count;
    unsigned char* rows = read_rows(&count, true);
    const char* path = getenv("BTT_ROUTE_SOCKET");
    if (!quiet || !path || strlen(path) >= sizeof(((struct sockaddr_un*) 0)->sun_path)) {
        reply("{\"route_server\":\"error\",\"message\":\"keeping needs the quiet server and BTT_ROUTE_SOCKET\",\"tick\":%u}\n", tick);
        return;
    }
    if (ended && count) {
        reply("{\"route_server\":\"error\",\"message\":\"run already ended\",\"tick\":%u}\n", tick);
        return;
    }
    int errors[2], status[2];
    if (pipe(errors) || pipe(status)) native_fail("route server keep pipe");
    fflush(stdout);
    fflush(stderr);
    pid_t child = fork();
    if (child < 0) native_fail("route server fork");
    if (!child) {
        close(errors[0]);
        close(status[0]);
        pid_t grandchild = fork();
        if (grandchild) _exit(grandchild < 0 ? 3 : 0);
        int saved = dup(2);
        dup2(errors[1], 2);
        close(errors[1]);
        run_rows(rows, count);
        int connection = socket(AF_UNIX, SOCK_STREAM, 0);
        struct sockaddr_un address = {.sun_family = AF_UNIX};
        strcpy(address.sun_path, path);
        if (connection < 0 || connect(connection, (struct sockaddr*) &address, sizeof address))
            native_fail("route snapshot connect");
        fflush(stderr);
        dup2(saved, 2);
        close(saved);
        close(command_fd);
        if (reply_fd != command_fd) close(reply_fd);
        command_fd = reply_fd = connection;
        depth = 0;
        reply("{\"route_server\":\"snapshot\",\"pid\":%d}\n", (int) getpid());
        reply_state();
        unsigned pid = (unsigned) getpid();
        if (write(status[1], &pid, sizeof pid) != sizeof pid) _exit(4);
        close(status[1]);
        return;
    }
    close(errors[1]);
    close(status[1]);
    const char* text = drain_escaped(errors[0]);
    close(errors[0]);
    unsigned pid = 0;
    ssize_t got;
    while ((got = read(status[0], &pid, sizeof pid)) < 0 && errno == EINTR) {}
    close(status[0]);
    if (got != sizeof pid) pid = 0;
    int code;
    while (waitpid(child, &code, 0) < 0)
        if (errno != EINTR) native_fail("route server wait");
    char head[128];
    int n = snprintf(head, sizeof head, "{\"route_server\":\"kept\",\"pid\":%u,\"tick\":%u,\"stderr\":\"", pid, tick);
    fflush(stdout);
    write_all(head, (size_t) n);
    write_all(text, strlen(text));
    write_all("\"}\n", 3);
}

enum { PROGRAM_STEP = ROW + 10, PROGRAM_STEPS = 256, PROGRAM_MOTIONS = 512 };

/* What a program does with a state it comes on along its way (its checkpoints): the
 * arena (route_arena.c) keeps the tick and the targets broken where this replies. */
static void (*checkpoint)(void) = reply_state;

/* One program, in this (forked) process: the ticks each step ran. */
static const char* run_program(const unsigned char* data, unsigned steps, unsigned* durations,
                               unsigned budget, bool abort_timeout, bool checkpoints, unsigned* motions)
{
    unsigned total = 0;
    unsigned last_checkpoint = tick, checkpoint_count = 0;
    memset(durations, 0, steps * sizeof(*durations));
    for (unsigned k = 0; k < steps; k++) {
        if (ended) return "terminal";
        if (total >= budget || tick >= 10000) return "budget";
        const unsigned char* step = data + (size_t) k * PROGRAM_STEP;
        unsigned min = step[ROW] | step[ROW + 1] << 8, max = step[ROW + 2] | step[ROW + 3] << 8;
        int condition = step[ROW + 4];
        float param;
        memcpy(&param, step + ROW + 6, sizeof param);
        NativeRouteMark mark;
        native_route_mark(&mark);
        NativeRouteMark previous = mark;
        unsigned t = 0;
        while (t < max && !ended && total < budget && tick < 10000 &&
               !(t >= min && native_route_condition(condition, param, &mark))) {
            native_raw_server_row(tick + 1, step);
            ended = native_integrated_tick_step(++tick, false);
            t++, total++;
            NativeRouteMark now;
            native_route_mark(&now);
            if (now.motion != previous.motion && now.motion >= 0 && now.motion < PROGRAM_MOTIONS)
                motions[now.motion]++;
            /* These are observations, not saved or injected gameplay states.
             * Bound ordinary output; never suppress a target break. No fighter
             * identifiers, course coordinates or assumed movement heights. */
            bool event = now.motion != previous.motion || now.airborne != previous.airborne ||
                         now.walls != previous.walls || t == max ||
                         (t >= min && native_route_condition(condition, param, &mark));
            if (checkpoints && (now.broken != previous.broken ||
                (event && checkpoint_count < 32 && tick - last_checkpoint >= 4))) {
                checkpoint();
                last_checkpoint = tick;
                checkpoint_count++;
            }
            previous = now;
        }
        durations[k] = t;
        if (ended) return "terminal";
        bool satisfied = t >= min && native_route_condition(condition, param, &mark);
        if (condition && abort_timeout && !satisfied) {
            if (t == max) return "timeout";
            return "budget";
        }
        if (t < max && !satisfied) return "budget";
    }
    return "complete";
}

static void programs(bool bounded)
{
    unsigned char size[4];
    read_all(size, 4);
    unsigned count = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
    if (!count || count > 100000) native_fail("route server program count");
    if (ended) native_fail("route server programs after the run ended");
    static unsigned char data[PROGRAM_STEPS * PROGRAM_STEP];
    for (unsigned index = 0; index < count; index++) {
        read_all(size, 4);
        unsigned steps = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
        if (!steps || steps > PROGRAM_STEPS) native_fail("route server program steps");
        unsigned budget = 10000, flags = 0;
        if (bounded) {
            read_all(size, 4);
            budget = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
            read_all(size, 4);
            flags = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
            if (!budget || budget > 10000 || flags > 3) native_fail("route server program budget");
        }
        read_all(data, (size_t) steps * PROGRAM_STEP);
        int channel[2];
        fflush(stdout);
        fflush(stderr);
        if (pipe(channel)) native_fail("route server program pipe");
        pid_t child = fork();
        if (child < 0) native_fail("route server fork");
        if (!child) {
            close(channel[0]);
            dup2(channel[1], 2);
            close(channel[1]);
            depth++;
            static unsigned durations[PROGRAM_STEPS];
            static unsigned motions[PROGRAM_MOTIONS];
            const char* stop = run_program(data, steps, durations, budget, flags & 1, flags & 2, motions);
            reply_state();
            char line[128 + 8 * PROGRAM_STEPS + 16 * PROGRAM_MOTIONS];
            size_t used = (size_t) snprintf(line, sizeof line, "{\"route_server\":\"durations\",\"ticks\":[");
            for (unsigned k = 0; k < steps; k++)
                used += (size_t) snprintf(line + used, sizeof line - used, "%s%u", k ? "," : "", durations[k]);
            used += (size_t) snprintf(line + used, sizeof line - used, "],\"stop\":\"%s\",\"motions\":{", stop);
            bool comma = false;
            for (unsigned m = 0; m < PROGRAM_MOTIONS; m++) if (motions[m]) {
                used += (size_t) snprintf(line + used, sizeof line - used, "%s\"%u\":%u", comma ? "," : "", m, motions[m]);
                comma = true;
            }
            used += (size_t) snprintf(line + used, sizeof line - used, "}}\n");
            write_all(line, used);
            fflush(stdout);
            _exit(0);
        }
        close(channel[1]);
        const char* text = drain_escaped(channel[0]);
        close(channel[0]);
        int status;
        while (waitpid(child, &status, 0) < 0)
            if (errno != EINTR) native_fail("route server wait");
        int code = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
        char head[128];
        int n = snprintf(head, sizeof head, "{\"route_server\":\"program\",\"index\":%u,\"child_status\":%d,\"stderr\":\"", index, code);
        fflush(stdout);
        write_all(head, (size_t) n);
        write_all(text, strlen(text));
        write_all("\"}\n", 3);
    }
}

static void geometry(void)
{
    static char line[1 << 18];
    int n = native_route_geometry(line, sizeof line, tick);
    if (n < 0 || (size_t) n >= sizeof line) native_fail("route server geometry overflow");
    fflush(stdout);
    write_all(line, (size_t) n);
}

static void items(void)
{
    static char line[1 << 16];
    int n = native_route_items(line, sizeof line, tick);
    if (n < 0 || (size_t) n >= sizeof line) native_fail("route server items overflow");
    fflush(stdout);
    write_all(line, (size_t) n);
}

static void fighter(void)
{
    static char line[1 << 16];
    int n = native_route_fighter(line, sizeof line, tick);
    if (n < 0 || (size_t) n >= sizeof line) native_fail("route server fighter overflow");
    fflush(stdout);
    write_all(line, (size_t) n);
}

static void detail(void)
{
    char line[1024];
    int n = native_route_detail(line, sizeof line, tick);
    if (n < 0 || (size_t) n >= sizeof line) native_fail("route server detail overflow");
    fflush(stdout);
    write_all(line, (size_t) n);
}

/* The run as the arena steps it (route_arena.c): the same ticks, programs and state. */
unsigned native_route_now(bool* over)
{
    *over = ended;
    return tick;
}

void native_route_rows(const unsigned char* rows, unsigned count)
{
    run_rows(rows, count);
}

const char* native_route_program(const unsigned char* data, unsigned steps, unsigned budget, unsigned flags,
                                 void (*seen)(void))
{
    static unsigned durations[PROGRAM_STEPS];
    static unsigned motions[PROGRAM_MOTIONS];
    checkpoint = seen;
    return run_program(data, steps, durations, budget, flags & 1, flags & 2, motions);
}

void native_route_serve(bool observe)
{
    fflush(stdout);
    reply_fd = dup(1);
    if (reply_fd < 0) native_fail("route server reply channel");
    quiet = !observe;
    if (!observe) {
        native_quiet_output = true;
        int null = open("/dev/null", O_WRONLY);
        if (null < 0 || dup2(null, 1) < 0) native_fail("route server observation sink");
        close(null);
    }
    reply_state();
    for (;;) {
        unsigned char op;
        read_all(&op, 1);
        switch (op) {
        case 'S': step(); break;
        case 'T': step_binary(); break;
        case 'B': branches(); break;
        case 'P': push(); break;
        case 'K': keep(); break;
        case 'G': geometry(); break;
        case 'I': items(); break;
        case 'F': fighter(); break;
        case 'D': detail(); break;
        case 'M': programs(false); break;
        case 'N': programs(true); break;
        case 'Q':
            if (!depth) {
                reply("{\"route_server\":\"error\",\"message\":\"no snapshot to pop\",\"tick\":%u}\n", tick);
                break;
            }
            fflush(stdout);
            _exit(0);
        case 'X': fflush(stdout); exit(0);
        default: native_fail("route server command");
        }
    }
}
