#include "host.h"
bool native_integrated_start;
bool native_integrated_tick;
bool native_integrated_landing;
bool native_integrated_intro;
bool native_integrated_input;
bool native_integrated_target;
bool native_integrated_fighter_hit;
bool native_integrated_fighter_hit171;
bool native_integrated_route188;
bool native_integrated_route214;
bool native_integrated_route315;
bool native_integrated_route399;
bool native_integrated_route447;
bool native_integrated_course;
bool native_integrated_failure;
bool native_platform_numeric;

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>

#include <sysdolphin/baselib/debug.h>
#include <sysdolphin/baselib/dobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/initialize.h>
#include <sysdolphin/baselib/memory.h>
#include <sysdolphin/baselib/robj.h>
#include <sysdolphin/baselib/jobj.h>

/* Own every backing allocation. HSD's original object pools sit above these. */
static void* allocations[4096];
static size_t allocation_count;
static unsigned proc_events[1024][3],proc_event_count,proc_completed;

void native_fail(const char* message)
{
    fflush(stdout);
    fprintf(stderr, "native: %s\n", message);
    if(native_integrated_tick&&proc_event_count>proc_completed){unsigned* e=proc_events[proc_event_count-1];fprintf(stderr,"native: active proc priority=%u plink=%u classifier=%u\n",e[0],e[1],e[2]);}
    exit(2);
}

void* HSD_MemAlloc(ssize_t size)
{
    if (size <= 0 || allocation_count == 4096) {
        native_fail("invalid allocation or allocation limit reached");
    }
    void* ptr = calloc(1, (size_t) size);
    if (!ptr) {
        native_fail("out of memory");
    }
    allocations[allocation_count++] = ptr;
    return ptr;
}

void HSD_Free(void* ptr)
{
    if (!ptr) {
        return;
    }
    for (size_t i = 0; i < allocation_count; i++) {
        if (allocations[i] == ptr) {
            free(ptr);
            allocations[i] = allocations[--allocation_count];
            return;
        }
    }
    native_fail("free of an unowned allocation");
}

void native_host_shutdown(void)
{
    while (allocation_count) {
        free(allocations[--allocation_count]);
    }
}

void OSReport(char* format, ...)
{
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
}

void __assert(const char* file, u32 line, const char* message)
{
    fprintf(stderr, "%s:%u: %s\n", file, line, message);
    exit(2);
}

void HSD_Panic(const char* file, u32 line, const char* message)
{
    __assert(file, line, message);
}

/* The typed stage/fighter models have no live render objects. Preserve the
 * original null-object behavior while rejecting non-null render animation. */
void HSD_RObjAddAnimAll(HSD_RObj* robj, HSD_RObjAnimJoint* anim)
{
    if (robj || anim) native_fail("unsupported stage RObj animation");
}

void HSD_DObjAddAnimAll(HSD_DObj* dobj, HSD_MatAnim* matanim,
                        HSD_ShapeAnimDObj* shapeanimdobj)
{
    /* Original dobj.c returns before reading either animation pointer when
     * dobj is null; Pichu has a real material animation but no typed DObj. */
    if (dobj)
        native_fail("unsupported stage DObj animation");
    (void) matanim;
    (void) shapeanimdobj;
}

/* Link-time dependencies of HSD_ObjAlloc's unused heap-limit path. */
OSHeapHandle HSD_GetHeap(void)
{
    native_fail("unsupported HSD heap query");
    return -1;
}

long OSCheckHeap(int heap)
{
    (void) heap;
    native_fail("unsupported OS heap query");
    return -1;
}

static void scheduler_init(unsigned plink_count)
{
    /* Component bootstrap, not HSD_GObjInit or game scene initialization.
     * No render-object destructor table is needed for these bare GObjs. */
    unsigned priorities=native_integrated_tick?25:23;
    HSD_GObjLibInitData = (HSD_GObjLibInitDataType) { plink_count - 1, 63, priorities-1, NULL, NULL };
    HSD_GObjPLinkHead = HSD_MemAlloc(plink_count * sizeof(HSD_GObj*));
    plinklow_gobjs = HSD_MemAlloc(plink_count * sizeof(HSD_GObj*));
    HSD_GObjGXLinkHead = HSD_MemAlloc(65 * sizeof(HSD_GObj*));
    HSD_GObj_804D7820 = HSD_MemAlloc(65 * sizeof(HSD_GObj*));
    HSD_GObj_ProcList = HSD_MemAlloc(priorities * plink_count * sizeof(HSD_GObjProc*));
    HSD_GObj_GObjProcHead = HSD_MemAlloc(priorities * sizeof(HSD_GObjProc*));
    HSD_ObjAllocInit(&gobj_alloc_data, sizeof(HSD_GObj), _Alignof(HSD_GObj));
    HSD_ObjAllocInit(&gobjproc_alloc_data, sizeof(HSD_GObjProc), _Alignof(HSD_GObjProc));
    HSD_FObjInitAllocData();
}

void native_scheduler_init(void) { scheduler_init(9); }
void native_scheduler_init_items(void) { scheduler_init(10); }
extern u64* native_scene_proc_mask(void);
static void unsupported_object_remove(HSD_Obj* object){(void)object;native_fail("unsupported GObj object destructor kind");}
static void joint_object_remove(HSD_Obj* object){HSD_JObjRemoveAll((HSD_JObj*)object);}
void native_scheduler_init_integrated(void)
{
    scheduler_init(64); /* original defaults, gmscene overrides priority max24 */
    HSD_GObj_804D7810=HSD_MemAlloc(3*sizeof(GObjFunc));
    HSD_GObj_804D7810[0]=unsupported_object_remove;
    HSD_GObj_804D7810[1]=unsupported_object_remove;
    HSD_GObj_804D7810[2]=joint_object_remove;
    HSD_GObjLibInitData.unk_2=native_scene_proc_mask();
}

/* Diagnostic-only observer inserted after original RNG state writes. */
/* The longer retained route needs more trace entries; this storage records
 * original draws and never supplies or changes the gameplay RNG state. */
static unsigned startup_rng_seed[8192],startup_rng_kind[8192],startup_rng_count;
void native_rng_draw_record(unsigned seed,unsigned kind)
{
    if(!native_integrated_start)return;
    if(startup_rng_count>=(native_integrated_route315?8192:4096))native_fail("RNG diagnostic storage exhausted");
    startup_rng_seed[startup_rng_count]=seed;startup_rng_kind[startup_rng_count++]=kind;
}
unsigned native_rng_draw_count(void){return startup_rng_count;}
unsigned native_rng_draw_seed(unsigned index){if(index>=startup_rng_count)native_fail("invalid RNG trace index");return startup_rng_seed[index];}
unsigned native_rng_draw_kind(unsigned index){if(index>=startup_rng_count)native_fail("invalid RNG trace index");return startup_rng_kind[index];}
void native_proc_trace_before(HSD_GObj* gobj,unsigned priority){if(!native_integrated_tick)return;if(proc_event_count==1024)native_fail("procedure diagnostic storage exhausted");unsigned* e=proc_events[proc_event_count++];e[0]=priority;e[1]=gobj->p_link;e[2]=gobj->classifier;}
void native_proc_trace_after(void){if(native_integrated_tick)++proc_completed;}
void native_proc_trace_emit(void){if(proc_completed!=proc_event_count)native_fail("incomplete scheduler invocation");printf("{\"proc_order\":[");for(unsigned i=0;i<proc_event_count;++i)printf("%s[%u,%u,%u]",i?",":"",proc_events[i][0],proc_events[i][1],proc_events[i][2]);printf("]}\n");proc_event_count=proc_completed=0;}
