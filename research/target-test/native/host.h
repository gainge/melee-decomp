#ifndef TARGET_TEST_NATIVE_HOST_H
#define TARGET_TEST_NATIVE_HOST_H
#include "runtime_setup.h"

unsigned native_scene_fighter_part_count(void);

/* Read host math declarations before placeholder.h defines __fabs. */
#include <math.h>
#include <stdint.h>
#include <sysdolphin/baselib/controller.h>

/* Preserve the original bit while avoiding host C signed-shift UB. */
#undef HSD_PAD_LR
#define HSD_PAD_LR (1U << 31)

/* Diagnostic storage bounds: course runs observe whole courses. */
typedef struct {
    unsigned rng_observation_limit, item_observation_limit;
} NativeCapabilities;
extern NativeCapabilities native_caps;

void native_host_shutdown(void);
void native_scheduler_init(void);
void native_scheduler_init_items(void);
extern bool native_integrated_course;
extern bool native_ibg;
/* The C-stick let through in single-player modes, Target Test among them, by the code 0416B480 60000000. */
extern bool native_cstick;
/* Steered RNG (rng_steer.py): off, a draw passes through. On, every steerable draw is counted and described
 * by the last one, and its result is replaced where port 1 asks for an outcome. */
extern bool native_steer;
/* The rules a steered start was captured with (rng_steer.py's Rule), each a roll with one outcome taken out. */
extern bool native_rule_landing, native_rule_holding;
typedef struct { unsigned draws, site, options, drawn; } NativeSteer;    /* drawn: the outcome the game rolled, from 0 */
extern NativeSteer native_steered;
/* Bytes of a route's binary state (build_outcome.py), which the route server and the arena reply with. */
enum { NATIVE_ROUTE_RECORD = 293 };
int native_steer_index(int site, int options, int drawn);
float native_steer_flame(int angle, float drawn);
float native_steer_angle(int site, float drawn);
int native_steer_pull(int item, float stick, int drawn);
int native_steer_landing(int drawn);
int native_steer_dropped(int drawn);
/* The fighter's costume texture-animation count (ftData x8 x8), set by the
 * scene's fighter decoder; 0 outside the course scene. */
extern unsigned native_fighter_texture_count;
extern bool native_platform_numeric;
void native_scheduler_init_integrated(void);
void native_fail(const char* message);
extern void (*native_stop_hook)(const char* message);

#endif

void native_rng_draw_record(unsigned seed,unsigned kind);
unsigned native_rng_draw_count(void);
unsigned native_scene_fighter_spawn_rng_draws(void);
unsigned native_rng_draw_seed(unsigned index);
unsigned native_rng_draw_kind(unsigned index);
void native_proc_trace_before(HSD_GObj*, unsigned);
void native_proc_trace_after(void);
void native_proc_trace_emit(void);

extern bool native_validation_stream;
void native_stream_begin(unsigned tick);
void native_stream_end(unsigned tick, bool terminal, bool endpoint);
void native_diagnostic_proc(HSD_GObj*, void*, bool);
#ifndef NATIVE_DIAGNOSTIC_BOUND   /* (some units include this header twice) */
#define NATIVE_DIAGNOSTIC_BOUND
/* Whether a procedure is one with diagnostics (native_diagnostic_bind): few of a tick's are. */
extern void* native_diagnostic_callbacks[5];
static inline bool native_diagnostic_bound(const void* callback)
{
    for (unsigned i = 0; i < 5; ++i)
        if (callback == native_diagnostic_callbacks[i]) return true;
    return false;
}
#endif
void native_diagnostic_rng(unsigned, unsigned, unsigned, void*);
void native_diagnostic_context(const char*, bool);
void native_diagnostic_bind_context(void*, void*);

void native_diagnostic_bind(void*,void*,void*);
