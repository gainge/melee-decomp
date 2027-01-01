#include "host.h"
NativeCapabilities native_caps = {.rng_observation_limit=4096, .item_observation_limit=16};
bool native_integrated_course;
bool native_ibg;
bool native_cstick;
bool native_steer;
bool native_rule_landing, native_rule_holding;
NativeSteer native_steered;
unsigned native_fighter_texture_count;
bool native_platform_numeric;

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <sysdolphin/baselib/debug.h>
#include <sysdolphin/baselib/dobj.h>
#include <sysdolphin/baselib/fobj.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/initialize.h>
#include <sysdolphin/baselib/memory.h>
#include <sysdolphin/baselib/robj.h>
#include <sysdolphin/baselib/jobj.h>

/* Weak: the component builds have no controller. */
extern HSD_PadStatus HSD_PadGameStatus[4] __attribute__((weak));

/* The outcome port 1's C-stick asks for, from 0, or -1 (rng_steer.py's _gate). */
static int steer_asked(int options)
{
    if (!HSD_PadGameStatus || HSD_PadGameStatus[0].subStickY != 0) return -1;
    int x = HSD_PadGameStatus[0].subStickX;
    return x >= 1 && x <= options ? x - 1 : -1;
}

static void steer_offer(int site, int options, int drawn)
{
    native_steered.draws++;
    native_steered.site = (unsigned) site;
    native_steered.options = (unsigned) options;
    native_steered.drawn = (unsigned) drawn;
}

int native_steer_index(int site, int options, int drawn)
{
    if (!native_steer) return drawn;
    /* A roll with one outcome and a rest (a misfire in eight) has the rest as its last. */
    steer_offer(site, options, drawn < options ? drawn : options - 1);
    int asked = steer_asked(options);
    return asked < 0 ? drawn : asked;
}

/* Eleven draws the game can make, the least and the greatest among them, evenly between (rng_steer.py's DRAWS). */
static const float draws[11] = {
    0 / 65536.0f, 6554 / 65536.0f, 13107 / 65536.0f, 19660 / 65536.0f, 26214 / 65536.0f, 32768 / 65536.0f,
    39321 / 65536.0f, 45874 / 65536.0f, 52428 / 65536.0f, 58982 / 65536.0f, 65535 / 65536.0f };

/* A flame's two draws, speed and then angle, are one roll of 22: eleven angles at each end of the speeds. */
float native_steer_flame(int angle, float drawn)
{
    if (!native_steer) return drawn;
    /* None of the 22 is what the game rolled, so the drawn outcome is past them. */
    if (!angle) steer_offer(3, 22, 22);
    int asked = steer_asked(22);
    if (asked < 0) return drawn;
    return angle ? draws[asked % 11] : asked < 11 ? draws[0] : draws[10];
}

/* A roll of one angle. None of the eleven is what the game rolled, so the drawn outcome is past them. */
float native_steer_angle(int site, float drawn)
{
    if (!native_steer) return drawn;
    steer_offer(site, 11, 11);
    int asked = steer_asked(11);
    return asked < 0 ? drawn : draws[asked];
}

/* Whether Peach pulls an item (0 is yes), then which of the six chances it is: the stick's X at the pull. */
int native_steer_pull(int item, float stick, int drawn)
{
    if (!native_steer) return drawn;
    if (!item) steer_offer(5, 3, 3);
    if (!(stick > 0.0f)) return drawn;
    return !item ? 0 : stick <= 0.3f ? 0 : stick <= 0.4f ? 3 : 5;
}

/* Whether a thrown item goes on as it first lands (0: destroyed): under the rule it always does. */
int native_steer_landing(int drawn) { return native_rule_landing && !drawn ? 1 : drawn; }

/* Whether a hit knocks a light item from a fighter's hand: under the rule it never does. */
int native_steer_dropped(int drawn) { return native_rule_holding ? 0 : drawn; }

/* Own every backing allocation. HSD's original object pools sit above these. */
static void* allocations[4096];
static size_t allocation_count;
extern bool native_quiet_output __attribute__((weak));
static unsigned proc_events[1024][3],proc_event_count,proc_completed;

bool native_validation_stream;
static unsigned validation_tick;
static double stream_started,stream_native_seconds,stream_wait_seconds;
static double stream_clock(void){struct timespec now;clock_gettime(CLOCK_MONOTONIC,&now);return now.tv_sec+now.tv_nsec/1e9;}
void native_stream_begin(unsigned tick)
{
    validation_tick=tick;
    if(native_validation_stream)stream_started=stream_clock();
    if(native_validation_stream && tick==1) {
        puts("{\"stream\":\"btt.native-stream.v1\",\"event\":\"startup\"}");
        fflush(stdout);
    }
}
void native_stream_end(unsigned tick, bool terminal, bool endpoint)
{
    if(!native_validation_stream)return;
    printf("{\"stream\":\"btt.native-stream.v1\",\"event\":\"tick\",\"tick\":%u,\"terminal\":%s,\"endpoint\":%s,\"native_seconds\":%.9g,\"ack_wait_seconds\":%.9g}\n",tick,terminal?"true":"false",endpoint?"true":"false",stream_native_seconds+stream_clock()-stream_started,stream_wait_seconds);
    fflush(stdout);
    stream_native_seconds+=stream_clock()-stream_started;
    double waiting=stream_clock();
    char reply[32],expected[32];
    snprintf(expected,sizeof(expected),"continue %u\n",tick);
    if(!fgets(reply,sizeof(reply),stdin))native_fail("validation acknowledgment EOF");
    stream_wait_seconds+=stream_clock()-waiting;
    if(!strcmp(reply,"stop\n"))exit(0);
    if(strcmp(reply,expected))native_fail("invalid validation acknowledgment");
    if(endpoint){printf("{\"stream\":\"btt.native-stream.v1\",\"event\":\"end\",\"tick\":%u,\"native_seconds\":%.9g,\"ack_wait_seconds\":%.9g}\n",tick,stream_native_seconds,stream_wait_seconds);fflush(stdout);}
}
/* Where a stop goes instead of ending the process, when something is set to take it:
 * the route arena runs branches in its own process and comes back from a stopped one. */
void (*native_stop_hook)(const char* message);
void native_fail(const char* message)
{
    if(native_stop_hook)native_stop_hook(message);
    if(native_validation_stream) {
        /* A failure can interrupt a partially printed record; start the
         * envelope on its own line so the harness can still read it. */
        printf("\n{\"stream\":\"btt.native-stream.v1\",\"event\":\"failure\",\"tick\":%u,\"unsupported\":%s}\n",validation_tick,strstr(message,"unsupported")?"true":"false");
    }
    fflush(stdout);
    fprintf(stderr, "native: %s\n", message);
    if(native_integrated_course&&proc_event_count>proc_completed){unsigned* e=proc_events[proc_event_count-1];fprintf(stderr,"native: active proc priority=%u plink=%u classifier=%u\n",e[0],e[1],e[2]);}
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

/* The original's debug console. Gameplay paths report through it and carry
 * on (ftCo_09F7.c names a gfx id its switch has no effect for), so each
 * report is one tagged stderr line that course_replay.py keeps apart from
 * native errors. */
void OSReport(char* format, ...)
{
    char report[512];
    va_list args;
    va_start(args, format);
    vsnprintf(report, sizeof(report), format, args);
    va_end(args);
    for (char* c = report; *c; ++c)
        if (*c == '\n') *c = ' ';
    fprintf(stderr, "osreport: %s\n", report);
}

void __assert(const char* file, u32 line, const char* message)
{
    if(native_stop_hook)native_stop_hook(message);
    fprintf(stderr, "%s:%u: %s\n", file, line, message);
    exit(2);
}

void HSD_Panic(const char* file, u32 line, const char* message)
{
    __assert(file, line, message);
}

void HSD_DObjAddAnimAll(HSD_DObj* dobj, HSD_MatAnim* matanim,
                        HSD_ShapeAnimDObj* shapeanimdobj)
{
    /* Original dobj.c returns before reading either animation pointer when
     * dobj is null; the course stage has a material animation but no typed DObj. */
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
    unsigned priorities=native_integrated_course?25:23;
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
/* Retained routes keep their bounded trace sizes; course and DTM runs count
 * every draw of a full recording up to their limit. Only the first draws are
 * kept: readers ask for the startup draws and the count. Storage for the whole
 * limit was most of the process's static memory, and the route arena scans
 * every tracked page on every branch. This storage records original draws and
 * never supplies or changes the gameplay RNG state. */
enum { RNG_TRACE_STORED = 4096 };
static unsigned startup_rng_seed[RNG_TRACE_STORED],startup_rng_kind[RNG_TRACE_STORED],startup_rng_count;
void native_rng_draw_record(unsigned seed,unsigned kind)
{
    if(!native_integrated_course)return;
    if(startup_rng_count>=native_caps.rng_observation_limit)native_fail("RNG diagnostic storage exhausted");
    if(startup_rng_count<RNG_TRACE_STORED){startup_rng_seed[startup_rng_count]=seed;startup_rng_kind[startup_rng_count]=kind;}
    ++startup_rng_count;
}
unsigned native_rng_draw_count(void){return startup_rng_count;}
static void rng_trace_readable(unsigned index)
{
    if(index>=startup_rng_count)native_fail("invalid RNG trace index");
    if(index>=RNG_TRACE_STORED)native_fail("RNG trace index past the draws kept");
}
unsigned native_rng_draw_seed(unsigned index){rng_trace_readable(index);return startup_rng_seed[index];}
unsigned native_rng_draw_kind(unsigned index){rng_trace_readable(index);return startup_rng_kind[index];}
void native_proc_trace_before(HSD_GObj* gobj,unsigned priority){if(!native_integrated_course)return;if(proc_event_count==1024)native_fail("procedure diagnostic storage exhausted");if(&native_quiet_output&&native_quiet_output){++proc_event_count;return;}unsigned* e=proc_events[proc_event_count++];e[0]=priority;e[1]=gobj->p_link;e[2]=gobj->classifier;}
void native_proc_trace_after(void){if(native_integrated_course)++proc_completed;}
void native_proc_trace_emit(void){if(proc_completed!=proc_event_count)native_fail("incomplete scheduler invocation");if(&native_quiet_output&&native_quiet_output){proc_event_count=proc_completed=0;return;}printf("{\"proc_order\":[");for(unsigned i=0;i<proc_event_count;++i)printf("%s[%u,%u,%u]",i?",":"",proc_events[i][0],proc_events[i][1],proc_events[i][2]);printf("]}\n");proc_event_count=proc_completed=0;}

/* Read-only, selected gameplay diagnostics. No lazy matrix evaluation here. */
#include <melee/ft/fighter.h>
#include <melee/ft/types.h>
#include <sysdolphin/baselib/generator.h>
#include <sysdolphin/baselib/particle.h>
#include <sysdolphin/baselib/psstructs.h>
/* Component executables link no effect runtime; the generators family runs
 * only in the scene executable, which defines these. */
extern HSD_Particle* hsd_804D0908[16] __attribute__((weak));
extern HSD_Generator* hsd_804D78FC __attribute__((weak));
void* native_diagnostic_callbacks[5];
void native_diagnostic_bind(void* anim,void* collpos,void* resolve)
{native_diagnostic_callbacks[0]=anim;native_diagnostic_callbacks[1]=collpos;native_diagnostic_callbacks[2]=resolve;}
void native_diagnostic_bind_context(void* main,void* aux)
{native_diagnostic_callbacks[3]=main;native_diagnostic_callbacks[4]=aux;}
static unsigned diagnostic_first,diagnostic_last,diagnostic_mask,diagnostic_ordinal;
static bool diagnostic_configured,diagnostic_effect_context;
/* Enclosing hooked calls, innermost last, as the capture runner tracks them. */
static const char* diagnostic_stack[16];
static unsigned diagnostic_depth;
static void diagnostic_push(const char* symbol)
{if(diagnostic_depth==16)native_fail("diagnostic context stack exhausted");diagnostic_stack[diagnostic_depth++]=symbol;}
static void diagnostic_pop(const char* symbol)
{if(!diagnostic_depth||diagnostic_stack[diagnostic_depth-1]!=symbol)native_fail("unbalanced diagnostic context");--diagnostic_depth;}
static void diagnostic_config(void)
{
    if(diagnostic_configured)return;
    diagnostic_configured=true;
    const char* window=getenv("BTT_DIAGNOSTIC_WINDOW");
    const char* mask=getenv("BTT_DIAGNOSTIC_MASK");
    diagnostic_effect_context=getenv("BTT_DIAGNOSTIC_CONTEXT")!=NULL;
    if(!window&&!mask)return;
    char extra;
    if(!window||!mask||sscanf(window,"%u:%u%c",&diagnostic_first,&diagnostic_last,&extra)!=2||
       !diagnostic_first||diagnostic_last<diagnostic_first||diagnostic_last>10000||
       sscanf(mask,"%u%c",&diagnostic_mask,&extra)!=1||!diagnostic_mask||diagnostic_mask>63)
        native_fail("invalid diagnostic configuration");
}
static bool diagnostic_active(unsigned bit)
{
    diagnostic_config();
    return (diagnostic_mask&bit)&&validation_tick>=diagnostic_first&&validation_tick<=diagnostic_last;
}
static void diagnostic_header(const char* family,const char* phase,const char* symbol)
{
    printf("{\"diagnostic\":\"btt.diagnostic-event.v1\",\"tick\":%u,\"ordinal\":%u,\"family\":\"%s\",\"phase\":\"%s\",\"symbol\":\"%s\"",
           validation_tick,++diagnostic_ordinal,family,phase,symbol);
}
static void diagnostic_floats(const f32* values,unsigned count)
{
    printf("[");
    for(unsigned i=0;i<count;++i){u32 bits;memcpy(&bits,&values[i],4);printf("%s\"%08x\"",i?",":"",bits);}
    printf("]");
}
/* Generators family: at entry to an effect pass, the generator list in order
 * (with the insertion cursor as a list index) and every particle list.
 * Pointers are reported as list indices: -1 for one outside the list. */
HSD_Generator* native_generator_cursor(void) __attribute__((weak));
static int diagnostic_generator_index(HSD_Generator* const* list,unsigned count,const HSD_Generator* gen)
{for(unsigned i=0;i<count;++i)if(list[i]==gen)return (int)i;return -1;}
static void diagnostic_generator_pointer(const char* key,HSD_Generator* const* list,unsigned count,const HSD_Generator* gen)
{if(gen)printf(",\"%s\":%d",key,diagnostic_generator_index(list,count,gen));else printf(",\"%s\":null",key);}
static void diagnostic_generators(const char* symbol)
{
    if(!&hsd_804D78FC||!hsd_804D0908||!native_generator_cursor)native_fail("generator diagnostics need the effect runtime");
    static HSD_Generator* list[512];unsigned count=0;
    for(HSD_Generator* gen=hsd_804D78FC;gen;gen=gen->next){
        if(count==512)native_fail("diagnostic generator list exceeds 512");
        list[count]=gen;
        diagnostic_header("generators","entry",symbol);
        printf(",\"entity\":\"generator:%u\",\"kind\":%u,\"random\":",count,gen->kind);
        u32 bits;memcpy(&bits,&gen->random,4);printf("\"%08x\",\"count\":",bits);
        memcpy(&bits,&gen->count,4);printf("\"%08x\",\"has_jobj\":%s",bits,gen->jobj?"true":"false");
        printf(",\"gen_life\":%u,\"type\":%u,\"bank\":%u,\"link\":%u,\"idnum\":%u,\"life\":%u,\"num_child\":%u}\n",
               gen->genLife,gen->type,gen->bank,gen->linkNo,gen->idnum,gen->life,gen->numChild);
        ++count;
    }
    diagnostic_header("generators","entry",symbol);
    printf(",\"entity\":\"generator_cursor\",\"generators\":%u",count);
    diagnostic_generator_pointer("cursor",list,count,native_generator_cursor());puts("}");
    for(unsigned link=0;link<16;++link){
        unsigned n=0;
        for(HSD_Particle* pp=hsd_804D0908[link];pp;pp=pp->next,++n){
            if(n==1024)native_fail("diagnostic particle list exceeds 1024");
            diagnostic_header("generators","entry",symbol);
            printf(",\"entity\":\"particle:%u/%u\",\"kind\":%u,\"bank\":%u,\"idnum\":%u,\"cmd_ptr\":%u,\"life\":%u",
                   link,n,pp->kind,pp->bank,pp->idnum,pp->cmdPtr,pp->life);
            diagnostic_generator_pointer("generator",list,count,pp->gen);puts("}");
        }
    }
}
/* Effects profile: effect passes bracket the RNG draws they enclose. */
void native_diagnostic_context(const char* symbol,bool after)
{
    diagnostic_config();
    if(!diagnostic_effect_context)return;
    if(after)diagnostic_pop(symbol);
    if(diagnostic_active(1)){
        diagnostic_header("callbacks",after?"exit":"entry",symbol);
        printf(",\"entity\":\"context\"}\n");
    }
    if(!after&&diagnostic_active(32)&&strcmp(symbol,"efAsync_QueueProcessDeferred"))diagnostic_generators(symbol);
    if(!after)diagnostic_push(symbol);
}
void native_diagnostic_proc(HSD_GObj* gobj,void* callback,bool after)
{
    if(callback&&callback==native_diagnostic_callbacks[3]){native_diagnostic_context("efLib_particles_proc_main",after);return;}
    if(callback&&callback==native_diagnostic_callbacks[4]){native_diagnostic_context("efLib_particles_proc_aux",after);return;}
    const char* symbol=callback==native_diagnostic_callbacks[0]?"Fighter_procAnim":
        callback==native_diagnostic_callbacks[1]?"Fighter_procCollPos":
        callback==native_diagnostic_callbacks[2]?"Fighter_procCollResolve":NULL;
    if(!symbol||!gobj||gobj->classifier!=4||gobj->p_link!=8)return;
    Fighter* fp=gobj->user_data;
    const char* phase=after?"exit":"entry";
    if(after)diagnostic_pop(symbol);
    if(diagnostic_active(1)){
        diagnostic_header("callbacks",phase,symbol);
        printf(",\"entity\":\"fighter:%u\",\"action\":%d}\n",fp->player_idx,fp->motion_id);
    }
    if(diagnostic_active(2)&&callback!=native_diagnostic_callbacks[0]){
        diagnostic_header("collision",phase,symbol);
        printf(",\"entity\":\"fighter:%u\",\"action\":%d,\"position\":",fp->player_idx,fp->motion_id);
        diagnostic_floats(&fp->cur_pos.x,3);printf(",\"velocity\":");diagnostic_floats(&fp->self_vel.x,3);
        printf(",\"floor\":%d,\"flags\":%u,\"floor_flags\":%u,\"normal\":",fp->coll_data.floor.index,fp->coll_data.env_flags,fp->coll_data.floor.flags);
        diagnostic_floats(&fp->coll_data.floor.normal.x,3);puts("}");
    }
    if(diagnostic_active(4)){
        HSD_JObj* joint=gobj->hsd_obj;
        if(!joint)native_fail("diagnostic fighter root missing");
        diagnostic_header("joints",phase,symbol);
        printf(",\"entity\":\"fighter:%u/root\",\"flags\":%u,\"rotation\":",fp->player_idx,joint->flags);
        diagnostic_floats(&joint->rotate.x,4);printf(",\"scale\":");diagnostic_floats(&joint->scale.x,3);
        printf(",\"translation\":");diagnostic_floats(&joint->translate.x,3);
        printf(",\"matrix\":");diagnostic_floats(&joint->mtx[0][0],12);puts("}");
    }
    if(!after)diagnostic_push(symbol);
}
/* Skeleton family: the joint-sourced ECB load (mpColl_LoadECB_JObj) for the
 * observed fighter, with every joint of its tree in depth-first order. Matrices
 * are read as stored; the load itself evaluates the ECB joints it reads. */
static void diagnostic_skeleton(CollData* coll,bool after)
{
    if(!diagnostic_active(16))return;
    HSD_GObj* gobj=coll->x0_gobj;
    if(!gobj||gobj->classifier!=4||gobj->p_link!=8)return;
    Fighter* fp=gobj->user_data;
    if(&fp->coll_data!=coll)return;
    const char* phase=after?"exit":"entry";
    diagnostic_header("skeleton",phase,"mpColl_LoadECB_JObj");
    printf(",\"entity\":\"fighter:%u/ecb\",\"position\":",fp->player_idx);
    diagnostic_floats(&coll->cur_pos.x,3);printf(",\"desired_ecb\":");
    diagnostic_floats(&coll->desired_ecb.top.x,8);printf(",\"ecb\":");
    diagnostic_floats(&coll->ecb.top.x,8);puts("}");
    HSD_JObj* stack[256];unsigned depth=0,index=0;
    HSD_JObj* joint=gobj->hsd_obj;
    if(!joint)native_fail("diagnostic fighter root missing");
    while(joint){
        if(index==256)native_fail("diagnostic skeleton exceeds 256 joints");
        diagnostic_header("skeleton",phase,"mpColl_LoadECB_JObj");
        printf(",\"entity\":\"fighter:%u/joint:%u\",\"flags\":%u,\"rotation\":",fp->player_idx,index++,joint->flags);
        diagnostic_floats(&joint->rotate.x,4);printf(",\"scale\":");diagnostic_floats(&joint->scale.x,3);
        printf(",\"translation\":");diagnostic_floats(&joint->translate.x,3);
        printf(",\"matrix\":");diagnostic_floats(&joint->mtx[0][0],12);puts("}");
        if(joint->child){if(joint->next)stack[depth++]=joint->next;joint=joint->child;}
        else if(joint->next)joint=joint->next;
        else joint=depth?stack[--depth]:NULL;
    }
}
void native_scene_original_mpColl_LoadECB_JObj(CollData*,u32);
void mpColl_LoadECB_JObj(CollData* coll,u32 flags)
{
    diagnostic_skeleton(coll,false);
    native_scene_original_mpColl_LoadECB_JObj(coll,flags);
    diagnostic_skeleton(coll,true);
}
void native_diagnostic_rng(unsigned before,unsigned after,unsigned kind,void* caller)
{
    if(!diagnostic_active(8))return;
    diagnostic_header("rng","draw",kind==1?"HSD_Rand":"HSD_Randf");
    printf(",\"entity\":\"shared_rng\",\"seed_before\":%u,\"seed_after\":%u,\"value\":",before,after);
    if(kind==1)printf("%u",after>>16);else {f32 value=(f32)(after>>16)/65536;diagnostic_floats(&value,1);}
    printf(",\"callback\":");if(diagnostic_depth)printf("\"%s\"",diagnostic_stack[diagnostic_depth-1]);else printf("null");
    /* Offset from a known host function; the harness names the caller. */
    printf(",\"caller_offset\":%lld}\n",(long long)((intptr_t)caller-(intptr_t)(void*)native_diagnostic_rng));
}
