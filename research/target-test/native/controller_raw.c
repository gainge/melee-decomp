/* SDK raw-pad consumption -> original HSD conditioning. No fighter writes.
 * This probe qualifies the selected-queue boundary, not DTM/SI alignment. */
#include "host.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <dolphin/os.h>

static unsigned be32(const unsigned char* p)
{ return (unsigned)p[0]<<24 | (unsigned)p[1]<<16 | (unsigned)p[2]<<8 | p[3]; }
#define fail native_fail
static FILE* input;
static unsigned count, current;
static unsigned char* records;
static HSD_PadData slot;
static void read_exact(void* p, size_t n) { if(fread(p,1,n,input)!=n)fail("truncated raw transport"); }
static void load_status(HSD_PadStatus* status) {
    unsigned char b[68];read_exact(b,68);memset(status,0,sizeof(*status));
    for(unsigned i=0;i<24;i+=4){unsigned v=be32(b+i);memcpy((char*)status+i,&v,4);}
    memcpy((char*)status+24,b+24,8);
    for(unsigned i=32;i<64;i+=4){unsigned v=be32(b+i);memcpy((char*)status+i,&v,4);}
    status->cross_dir=b[64];status->err=(signed char)b[65];
    if((long long)status->repeat_count-count<INT_MIN)fail("raw controller repeat history would overflow");
    for(unsigned i=32;i<64;i+=4){float v;memcpy(&v,(char*)status+i,4);if(!isfinite(v))fail("nonfinite raw controller history");}
}
static void emit_status(HSD_PadStatus* status) {
    for(unsigned p=0;p<4;p++) {
        unsigned char* b=(unsigned char*)&status[p];
        for(unsigned i=0;i<24;i+=4){unsigned v;memcpy(&v,b+i,4);printf("%08x",v);}
        for(unsigned i=24;i<32;i++)printf("%02x",b[i]);
        for(unsigned i=32;i<64;i+=4){unsigned v;memcpy(&v,b+i,4);printf("%08x",v);}
        printf("%02x%02x0000",status[p].cross_dir,(unsigned char)status[p].err);
    }
}
/* Header and startup controller state. The run's tick bound (the header's
 * rows, or a route server's capacity, whose header carries none) is set
 * before the repeat-history check reads it. */
static void prepare_startup(FILE* stream,unsigned requested,unsigned server_ticks) {
    input=stream;
    unsigned char header[12],lib[52];read_exact(header,12);
    if(memcmp(header,"BTTRAW1\0",8))fail("invalid raw transport magic");
    count=be32(header+8);
    if(server_ticks){if(count)fail("route server transport carries startup state only");count=server_ticks;}
    else if(!count||count>1000000||requested>count)fail("invalid raw tick limit");
    read_exact(lib,52);memset(&HSD_PadLibData,0,sizeof(HSD_PadLibData));
    PadLibData* p=&HSD_PadLibData;
    p->repeat_start=(int)be32(lib+12);p->repeat_interval=(int)be32(lib+16);
    p->adc_type=lib[20];p->adc_th=lib[21];unsigned angle=be32(lib+24);memcpy(&p->adc_angle,&angle,4);
    p->clamp_stickType=lib[28];p->clamp_stickShift=lib[29];p->clamp_stickMax=lib[30];p->clamp_stickMin=lib[31];
    p->clamp_analogLRShift=lib[32];p->clamp_analogLRMax=lib[33];p->clamp_analogLRMin=lib[34];
    p->clamp_analogABShift=lib[35];p->clamp_analogABMax=lib[36];p->clamp_analogABMin=lib[37];
    p->scale_stick=lib[38];p->scale_analogLR=lib[39];p->scale_analogAB=lib[40];p->cross_dir=lib[41];
    if(p->scale_stick<=0||!p->scale_analogLR||!p->scale_analogAB)fail("invalid controller scale");
    if(p->repeat_start<=0||p->repeat_interval<=0||!isfinite(p->adc_angle))fail("invalid controller parameters");
    for(unsigned i=0;i<4;i++)load_status(&HSD_PadMasterStatus[i]);
    for(unsigned i=0;i<4;i++)load_status(&HSD_PadCopyStatus[i]);
    for(unsigned i=0;i<4;i++)load_status(&HSD_PadGameStatus[i]);
    memset(&slot,0,sizeof(slot));p->queue=&slot;p->qnum=1;
    current=0;
}
void native_raw_prepare(FILE* stream,unsigned requested) {
    prepare_startup(stream,requested,0);
    records=malloc((size_t)count*48);if(!records)fail("raw transport allocation failed");
    read_exact(records,(size_t)count*48);
    if(fgetc(input)!=EOF)fail("trailing raw transport bytes");
}
/* Route server: startup state only; each step command supplies its rows. */
void native_raw_server_prepare(FILE* stream,unsigned capacity) {
    prepare_startup(stream,0,capacity);
    if(fgetc(input)!=EOF)fail("trailing raw transport bytes");
    records=calloc(count,48);if(!records)fail("raw transport allocation failed");
}
void native_raw_server_row(unsigned tick,const unsigned char* row) {
    if(!records||tick!=current+1||tick>count)fail("invalid route server row");
    memcpy(records+(size_t)(tick-1)*48,row,48);
}
void native_place_fighter(float,float,int,float,float,unsigned) __attribute__((weak));
unsigned native_raw_count(void) { return count; }
/* The rows consumed so far, the tick under way included: a route to where the run stands. */
const unsigned char* native_raw_history(unsigned* ticks) { *ticks=current; return records; }
void native_raw_step(unsigned tick) {
    if(tick!=current+1||tick>count)fail("invalid raw transport step");current=tick;
    PadLibData* p=&HSD_PadLibData;
    const unsigned char* raw=records+(size_t)(tick-1)*48;
    /* A placing row: the first port's pad as ever, and in place of the second's a place to put the
     * fighter before the tick (x, y as floats, a facing, how fast across and upward as parts of the
     * fighter's own drift and jump, and a mask of targets nothing is to strike from then on). The other
     * ports are as the tick before. */
    unsigned char placed[48];
    if(!memcmp(raw+12,"PLCE",4)){
        float x,y,drift,rising;unsigned hide;memcpy(&x,raw+16,4);memcpy(&y,raw+20,4);memcpy(&drift,raw+25,4);memcpy(&rising,raw+29,4);memcpy(&hide,raw+33,4);
        if(tick<2||!native_place_fighter)fail("placing row without a fighter to place");
        native_place_fighter(x,y,(signed char)raw[24],drift,rising,hide);
        memcpy(placed,raw,12);memcpy(placed+12,raw-36,36);raw=placed;
    }
    for(unsigned i=0;i<4;i++) {
        const unsigned char* b=raw+12*i;PADStatus* pad=&slot.stat[i];
        pad->button=(unsigned)b[0]<<8|b[1];pad->stickX=b[2];pad->stickY=b[3];
        pad->substickX=b[4];pad->substickY=b[5];pad->triggerLeft=b[6];pad->triggerRight=b[7];
        pad->analogA=b[8];pad->analogB=b[9];pad->err=(signed char)b[10];
    }
    p->qread=0;p->qcount=1;
    HSD_PadRenewMasterStatus();HSD_PadRenewCopyStatus();HSD_PadRenewGameStatus();
}
void native_raw_emit(unsigned tick) {
    printf("{\"tick\":%u,\"master\":\"",tick);emit_status(HSD_PadMasterStatus);
    printf("\",\"copy\":\"");emit_status(HSD_PadCopyStatus);
    printf("\",\"game\":\"");emit_status(HSD_PadGameStatus);puts("\"}");
}
void native_raw_close(void) { free(records);records=NULL; }
