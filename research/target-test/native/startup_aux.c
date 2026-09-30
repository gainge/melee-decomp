/* Asset typing for original startup bookkeeping; no render graph execution. */
#include "host.h"
#include "package.h"
#include <string.h>
#include <stdarg.h>
#include <melee/ty/types.h>
#include <melee/ty/toy.h>
#include <melee/pl/types.h>
#include <melee/gm/types.h>
#include <melee/gm/gmmain_lib.h>
#include <sysdolphin/baselib/archive.h>

u16 Toy_804A284C[302];
HSD_Archive* _Toy_sbss_804D6ED0;
TrophyData* _Toy_sbss_804D6EC4;
TrophyData* _Toy_sbss_804D6EC0;
void* _Toy_sbss_804D6EBC;
void* _Toy_sbss_804D6EB8;
s16* _Toy_sbss_804D6EB4;
TyDspEntry* Toy_sbss_804D6EB0;
TyDspEntry* Toy_sbss_804D6EAC;
static TrophyData trophy_us[294],trophy_diff[6];
static s16 skip_us[2];
static HSD_Archive toy_archive,player_archive;
static const unsigned char* toy_body;
static struct pl_804D6470_t player_common;
static void* player_root=&player_common;
struct pl_804D6470_t* pl_804D6470;
char str_PdPmdat_start_of_data[]="PdPm.dat";
char str_plLoadCommonData[]="plLoadCommonData";
static bool ready;
static unsigned be32(const unsigned char* p)
{return (unsigned)p[0]<<24|(unsigned)p[1]<<16|(unsigned)p[2]<<8|p[3];}
static void decode_trophy(TrophyData* out,const unsigned char* source)
{
    _Static_assert(sizeof(TrophyData)==36,"TrophyData scalar stride changed");
    for(unsigned i=0;i<32;i+=4){unsigned bits=be32(source+i);memcpy((unsigned char*)out+i,&bits,4);}
    memcpy((unsigned char*)out+32,source+32,4);
    for(unsigned i=8;i<32;i+=4){float value;memcpy(&value,(unsigned char*)out+i,4);if(!isfinite(value))native_fail("nonfinite TrophyData scalar");}
}
void native_startup_aux_package(const unsigned char** cursor,const unsigned char* end)
{
    const unsigned char* p=*cursor;
    if((size_t)(end-p)<16 || memcmp(p,"BTTINI1\0",8))native_fail("invalid startup auxiliary footer");
    p+=8;unsigned size=read_u32(&p,end),player_size=read_u32(&p,end);
    if(size!=19144 || player_size!=392 || (size_t)(end-p)<size+player_size)
        native_fail("invalid startup auxiliary size");
    toy_body=p;p+=size;
    for(unsigned i=0;i<294;++i){decode_trophy(&trophy_us[i],toy_body+36*i);
        if(trophy_us[i].id!=(i<293?(s32)i:-1))native_fail("invalid TrophyData main sentinel/ID");}
    for(unsigned i=0;i<6;++i){decode_trophy(&trophy_diff[i],toy_body+10584+36*i);
        if((i==5 && trophy_diff[i].id!=-1) || (i<5 && (trophy_diff[i].id<0 || trophy_diff[i].id>=293)))native_fail("invalid TrophyData different sentinel/ID");}
    skip_us[0]=(s16)((unsigned)toy_body[10800]<<8|toy_body[10801]);
    skip_us[1]=(s16)((unsigned)toy_body[10802]<<8|toy_body[10803]);
    if(skip_us[0]!=277 || skip_us[1]!=-1)native_fail("invalid trophy US exclusion list");
    _Static_assert(sizeof(player_common)==0x184,"player common scalar size changed");
    for(unsigned i=0;i<sizeof(player_common);i+=4){unsigned bits=be32(p+i);memcpy((unsigned char*)&player_common+i,&bits,4);}
    if(be32(p+388))native_fail("PdPm relocated zero root changed");
    p+=player_size;*cursor=p;ready=true;
}
HSD_Archive* native_startup_aux_archive(const char* filename,void* symbols,va_list args)
{
    if(!ready || !filename || !symbols)native_fail("startup auxiliary archive before asset decode");
    if(!strcmp(filename,"PdPm.dat")) {
        const char* name=va_arg(args,const char*);int terminator=va_arg(args,int);
        if(strcmp(name,"plLoadCommonData") || terminator)native_fail("invalid PdPm public request");
        *(void**)symbols=&player_root;return &player_archive;
    }
    if(strcmp(filename,"TyDatai.usd"))native_fail("unsupported startup auxiliary archive");
    const char* names[7]={"tyInitModelTbl","tyInitModelDTbl","tyModelSortTbl","tyExpDifferentTbl","tyNoGetUsTbl","tyDisplayModelTbl","tyDisplayModelUsTbl"};
    void* values[7]={trophy_us,trophy_diff,(void*)(toy_body+10816),(void*)(toy_body+10804),skip_us,(void*)(toy_body+14344),(void*)(toy_body+19064)};
    void** expected[7]={(void**)&_Toy_sbss_804D6EC4,(void**)&_Toy_sbss_804D6EC0,&_Toy_sbss_804D6EBC,&_Toy_sbss_804D6EB8,(void**)&_Toy_sbss_804D6EB4,(void**)&Toy_sbss_804D6EB0,(void**)&Toy_sbss_804D6EAC};
    for(unsigned i=0;i<7;++i){void** output=i?va_arg(args,void**):symbols;const char* name=va_arg(args,const char*);
        if(output!=expected[i] || strcmp(name,names[i]))native_fail("invalid Toy metadata symbol sequence");
        *output=values[i];}
    if(va_arg(args,void*))native_fail("invalid Toy metadata terminator");
    return &toy_archive;
}
void native_startup_aux_verify(void)
{
    if(pl_804D6470!=&player_common || !_Toy_sbss_804D6ED0 || Toy_804A284C[3]!=4 || Toy_804A284C[4])
        native_fail("original startup auxiliary state changed");
    u16* flags=gmMainLib_GetTrophyFlags();u16* categories=gmMainLib_GetTrophyCategoryFlags();
    if(*categories!=4)native_fail("original trophy category write changed");
    for(unsigned i=0;i<293;++i)if(Toy_804A284C[5+i] || flags[i]!=(trophy_us[i].x20==2 && i!=277?0x4000:0))
        native_fail("unsupported non-cold Toy startup flags");
}
