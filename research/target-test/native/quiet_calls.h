/* Quiet emitter calls, for the translation units whose observation emitters
 * run every tick (course.c, course_target.inc).
 *
 * quiet_output.c keeps the contract that a quiet run evaluates every argument
 * of every emitter call, so it stops where an observed run stops. These macros
 * keep that contract at the call site: a quiet call evaluates its arguments,
 * left to right, and makes no call. The emitters make thousands of calls a
 * tick, and the varargs entry of an empty quiet printf was most of their cost.
 * An observed call is the call as written. The course tick's own observation is longer still, and
 * has a quiet path that makes its checks alone (course_tick_check, native_projectile_check).
 *
 * Include after <stdio.h>: the names are function-like macros, and stdio.h
 * declares them. */
#ifndef NATIVE_QUIET_CALLS_H
#define NATIVE_QUIET_CALLS_H
#include <stdbool.h>
#include <stdio.h>

#ifdef __APPLE__
/* The component executables link units that name this without the unit that defines it. ELF forgets such a
 * reference with the unreached function that made it; Mach-O wants it weak wherever it appears. */
__attribute__((weak))
#endif
extern bool native_quiet_output;

#pragma GCC diagnostic ignored "-Wunused-value"
#define printf(...) (native_quiet_output ? ((void) (__VA_ARGS__), 0) : printf(__VA_ARGS__))
#define puts(text) (native_quiet_output ? ((void) (text), 0) : puts(text))
#define putchar(c) (native_quiet_output ? (unsigned char) (c) : putchar(c))
#endif
