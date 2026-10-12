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
 *   'B' u32le count, then count times:   run each branch from here and come back;
 *       u32le n, n raw rows             one 'branch' reply each, after its state
 *   'P'                                 push a snapshot
 *   'Q'                                 pop to the last snapshot
 *   'X'                                 exit
 *
 * Every reply is one JSON line on the original stdout. Per-tick observations
 * go there too only with --route-server-observe; otherwise they are not
 * formatted (quiet_output.c) and anything else written to stdout is discarded. */
#include "host.h"
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

bool native_integrated_tick_step(unsigned tick, bool last);
int native_route_state(char* out, size_t size, unsigned tick, bool terminal);
void native_raw_server_row(unsigned tick, const unsigned char* row);
extern bool native_quiet_output;

#define ROW 48u

static int reply_fd;
static unsigned tick, depth;
static bool ended;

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
        ssize_t n = read(0, data, size);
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

static void step(void)
{
    unsigned char size[4];
    read_all(size, 4);
    unsigned count = size[0] | size[1] << 8 | size[2] << 16 | (unsigned) size[3] << 24;
    if (!count || count > 10000) native_fail("route server step count");
    unsigned char* rows = malloc((size_t) count * ROW);
    if (!rows) native_fail("route server step allocation");
    read_all(rows, (size_t) count * ROW);
    if (ended) {
        free(rows);
        reply("{\"route_server\":\"error\",\"message\":\"run already ended\",\"tick\":%u}\n", tick);
        return;
    }
    for (unsigned i = 0; i < count && !ended; i++) {
        native_raw_server_row(tick + 1, rows + (size_t) i * ROW);
        ended = native_integrated_tick_step(++tick, false);
    }
    free(rows);
    reply_state();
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

void native_route_serve(bool observe)
{
    fflush(stdout);
    reply_fd = dup(1);
    if (reply_fd < 0) native_fail("route server reply channel");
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
        case 'B': branches(); break;
        case 'P': push(); break;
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
