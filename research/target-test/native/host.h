#ifndef TARGET_TEST_NATIVE_HOST_H
#define TARGET_TEST_NATIVE_HOST_H
#include "runtime_setup.h"

unsigned native_scene_fighter_joint_count(void);

/* Read host math declarations before placeholder.h defines __fabs. */
#include <math.h>
#include <stdint.h>
#include <sysdolphin/baselib/controller.h>

/* Preserve the original bit while avoiding host C signed-shift UB. */
#undef HSD_PAD_LR
#define HSD_PAD_LR (1U << 31)

typedef struct {
    bool upair;
    bool grounded_jolt;
    bool thunder;
    bool target_completion;
    bool legacy_diagonal_input;
    bool normal_effect_rng;
    bool observe_target_callbacks;
    bool observe_item_generations;
    bool partial_article_diagnostics;
    bool legacy_shoulder_input, observe_l_cancel;
    unsigned rng_observation_limit, item_observation_limit;
} NativeCapabilities;
extern NativeCapabilities native_caps;

void native_host_shutdown(void);
void native_scheduler_init(void);
void native_scheduler_init_items(void);
extern bool native_integrated_start;
extern bool native_integrated_tick;
extern bool native_integrated_landing;
extern bool native_integrated_intro;
extern bool native_integrated_input;
extern bool native_integrated_target;
extern bool native_integrated_fighter_hit;
extern bool native_integrated_course;
extern bool native_integrated_failure;
extern bool native_platform_numeric;
void native_scheduler_init_integrated(void);
void native_fail(const char* message);

#endif

void native_rng_draw_record(unsigned seed,unsigned kind);
unsigned native_rng_draw_count(void);
unsigned native_rng_draw_seed(unsigned index);
unsigned native_rng_draw_kind(unsigned index);
void native_proc_trace_before(HSD_GObj*, unsigned);
void native_proc_trace_after(void);
void native_proc_trace_emit(void);

extern bool native_validation_stream;
void native_stream_begin(unsigned tick);
void native_stream_end(unsigned tick, bool terminal, bool endpoint);
void native_diagnostic_proc(HSD_GObj*, void*, bool);
void native_diagnostic_rng(unsigned, unsigned, unsigned, void*);
void native_diagnostic_context(const char*, bool);
void native_diagnostic_bind_context(void*, void*);

void native_diagnostic_bind(void*,void*,void*);
