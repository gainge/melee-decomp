/* Qualified human controller transport; original fighter input owns its history. */
#include "host.h"
#include "package.h"
#include <stdio.h>
#include <string.h>
#include <sysdolphin/baselib/controller.h>
#include <sysdolphin/baselib/memory.h>

typedef struct { unsigned tick,port,buttons; float axes[6]; } ControllerRecord;
PadLibData HSD_PadLibData;
extern void native_controller_condition(HSD_PadStatus*);
/* Course input contract: the face buttons plus R, which the retained routes
 * press for L-cancels, and the one quantized main-stick diagonal they hold. */
#define COURSE_BUTTONS (HSD_PAD_X|HSD_PAD_Y|HSD_PAD_B|HSD_PAD_A|HSD_PAD_R)
static bool course_diagonal(float x,float y){return x==51.f&&y==61.f;}
static ControllerRecord records[256];
static unsigned count,cursor,previous,button,current_tick;
static bool raw_mode;
void native_raw_prepare(FILE*,unsigned);
void native_raw_step(unsigned);
static float axes[6];
void native_controller_prepare(const char* path,unsigned ticks){
    FILE* f=fopen(path,"rb");if(!f)native_fail("controller timeline open failed");
    unsigned char magic[8];if(fread(magic,1,8,f)!=8)native_fail("short controller header");rewind(f);
    if(!memcmp(magic,"BTTRAW1\0",8)){raw_mode=true;native_raw_prepare(f,ticks);fclose(f);return;}
    if(fseek(f,0,SEEK_END))native_fail("controller timeline seek failed");long length=ftell(f);rewind(f);
    if(length<12||length>12+256*36)native_fail("invalid controller timeline size");
    unsigned char* data=HSD_MemAlloc(length);if(fread(data,1,length,f)!=(size_t)length)native_fail("controller timeline read failed");fclose(f);
    const unsigned char* p=data;const unsigned char* end=data+length;
    if(memcmp(p,"BTTINP1\0",8))native_fail("invalid controller timeline magic");p+=8;
    count=read_u32(&p,end);if(count>256||length!=12+count*36)native_fail("invalid controller timeline count");
    for(unsigned i=0;i<count;++i){ControllerRecord* r=&records[i];r->tick=read_u32(&p,end);r->port=read_u32(&p,end);r->buttons=read_u32(&p,end);
        if(!r->tick||r->tick>ticks||(i&&r->tick<=records[i-1].tick))native_fail("invalid controller timeline tick order");
        if(r->port!=0)native_fail("unsupported controller timeline port");
        if(r->buttons&~(native_integrated_course?COURSE_BUTTONS:HSD_PAD_X))native_fail("unsupported controller timeline buttons");
        for(unsigned j=0;j<6;++j){unsigned bits=read_u32(&p,end);memcpy(&r->axes[j],&bits,4);if(!isfinite(r->axes[j])||(!native_integrated_course?r->axes[j]!=0.f:(j>=2?r->axes[j]!=0.f:fabsf(r->axes[j])>1.f)))native_fail("unsupported controller timeline analog input");}
        if(native_integrated_course){
            float x=r->axes[0]*80.f,y=r->axes[1]*80.f;
            if(x!=(int)x||y!=(int)y||(x&&y&&!course_diagonal(x,y)))
                native_fail("unsupported course stick quantization/direction");
            for(unsigned j=0;j<6;++j){
                float canonical=j<2?(float)(int)(r->axes[j]*80.f)/80.f:0.f;
                if(memcmp(&canonical,&r->axes[j],sizeof(canonical)))
                    native_fail("noncanonical course controller axes");
            }
        }
    }
}
void native_raw_server_prepare(FILE*,unsigned);
void native_controller_prepare_server(const char* path,unsigned capacity){
    FILE* f=fopen(path,"rb");if(!f)native_fail("controller timeline open failed");
    raw_mode=true;native_raw_server_prepare(f,capacity);fclose(f);
}
void native_controller_step(unsigned tick){
    if(raw_mode){native_raw_step(tick);cursor=tick;return;}
    if(tick!=current_tick+1)native_fail("nonsequential controller timeline step");current_tick=tick;
    while(cursor<count&&records[cursor].tick==tick){button=records[cursor].buttons;memcpy(axes,records[cursor].axes,sizeof(axes));++cursor;}
    HSD_PadStatus* game=&HSD_PadGameStatus[0];HSD_PadStatus* copy=&HSD_PadCopyStatus[0];
    game->last_button=previous;game->button=button;game->trigger=button&~previous;game->release=previous&~button;game->err=0;
    game->nml_stickX=axes[0];game->nml_stickY=axes[1];game->nml_subStickX=axes[2];game->nml_subStickY=axes[3];game->nml_analogL=axes[4];game->nml_analogR=axes[5];
    if(native_integrated_course){
        HSD_PadLibData.adc_type=0;HSD_PadLibData.adc_th=30;HSD_PadLibData.adc_angle=0;HSD_PadLibData.scale_stick=80;HSD_PadLibData.scale_analogLR=140;HSD_PadLibData.scale_analogAB=255;
        float x=axes[0]*80.f,y=axes[1]*80.f;
        if(x!=(int)x||y!=(int)y||
           (x&&y&&!course_diagonal(x,y)))
            native_fail("unsupported controller stick quantization/direction");
        game->stickX=(int)x;game->stickY=(int)y;
        native_controller_condition(game);
        if(game->nml_stickX!=axes[0]||game->nml_stickY!=axes[1])native_fail("controller normalized stick disagrees with source scale");
        game->last_button=previous;game->trigger=game->button&~previous;game->release=previous&~game->button;
    }
    *copy=*game;previous=game->button;
}
void native_controller_emit(void){printf(",\"controller_button\":%u,\"controller_pressed\":%u,\"controller_released\":%u,\"controller_records_applied\":%u",HSD_PadGameStatus[0].button,HSD_PadGameStatus[0].trigger,HSD_PadGameStatus[0].release,cursor);}
