#ifndef TARGET_TEST_NATIVE_HOST_H
#define TARGET_TEST_NATIVE_HOST_H

/* Read host math declarations before placeholder.h defines __fabs. */
#include <math.h>
#include <stdint.h>
#include <sysdolphin/baselib/controller.h>

/* Preserve the original bit while avoiding host C signed-shift UB. */
#undef HSD_PAD_LR
#define HSD_PAD_LR (1U << 31)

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
extern bool native_integrated_fighter_hit171;
extern bool native_integrated_route188;
extern bool native_integrated_route214;
extern bool native_integrated_route315;
extern bool native_integrated_route399;
extern bool native_integrated_route447;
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
