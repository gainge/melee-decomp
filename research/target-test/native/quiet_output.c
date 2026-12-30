/* Quiet observation output for the route server.
 *
 * The executable defines the stdio entry points its observation emitters link
 * (fortified and plain printf, puts, putchar, putc), so they take precedence over
 * libc's. A quiet run still evaluates every argument of every emitter call,
 * including the consistency checks some emitters carry, and so stops exactly where
 * an observed run stops; it skips only the formatting, about two thirds of a tick.
 * The per-tick emitters skip the call itself as well (quiet_calls.h).
 *
 * No glibc <stdio.h> here: with _FORTIFY_SOURCE it defines printf as an inline wrapper. */
#include <stdarg.h>
#include <stdbool.h>

#ifdef __APPLE__
#include <stdio.h>
#undef putc
#undef putchar
/* The sanitizers look puts up by name to see that they intercept libc's; exported, this one would answer. */
#pragma GCC visibility push(hidden)
#else
typedef struct _IO_FILE FILE;
extern FILE* stdout;
int vfprintf(FILE*, const char*, va_list);
int __vfprintf_chk(FILE*, int, const char*, va_list);
int fputs(const char*, FILE*);
int fputc(int, FILE*);
#endif

bool native_quiet_output;

int printf(const char* format, ...)
{
    if (native_quiet_output) return 0;
    va_list args;
    va_start(args, format);
    int n = vfprintf(stdout, format, args);
    va_end(args);
    return n;
}

#ifndef __APPLE__   /* glibc's fortified entry */
int __printf_chk(int flag, const char* format, ...)
{
    if (native_quiet_output) return 0;
    va_list args;
    va_start(args, format);
    int n = __vfprintf_chk(stdout, flag, format, args);
    va_end(args);
    return n;
}

#endif

int puts(const char* text)
{
    if (native_quiet_output) return 0;
    return fputs(text, stdout) < 0 || fputc('\n', stdout) < 0 ? -1 : 1;
}

int putchar(int c)
{
    return native_quiet_output ? (unsigned char) c : fputc(c, stdout);
}

int putc(int c, FILE* stream)
{
    return native_quiet_output && stream == stdout ? (unsigned char) c : fputc(c, stream);
}

#ifdef __APPLE__
#pragma GCC visibility pop
#endif
