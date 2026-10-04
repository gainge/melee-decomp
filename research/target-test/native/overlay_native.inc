/* Host pointer adaptation for the original colour-script interpreter.
 * Guest cells are four bytes; typed CmdUnion cells are host pointer sized.
 * Common loops retain the source stack/count semantics explicitly, because
 * casting the guest overlay to a host CommandInfo is invalid. */
#include <melee/ft/fighter.h>
#include <melee/lb/types.h>
#include <stdint.h>
static union ColorOverlay_x8_t* native_overlay_take(ColorOverlay* co)
{
    union ColorOverlay_x8_t* old=co->x8_ptr1;
    co->x8_ptr1=(union ColorOverlay_x8_t*)((CmdUnion*)old+1);
    return old;
}
static struct { ColorOverlay* owner; CmdUnion* returns[8]; } native_overlay_stacks[16];
static CmdUnion** native_overlay_stack(ColorOverlay* co)
{
    for(unsigned i=0;i<16;++i){
        if(native_overlay_stacks[i].owner==co)return native_overlay_stacks[i].returns;
        if(!native_overlay_stacks[i].owner){native_overlay_stacks[i].owner=co;return native_overlay_stacks[i].returns;}
    }
    native_fail("unsupported overlay owner count");
}
static bool native_overlay_common(ColorOverlay* co,u32 opcode)
{
    CmdUnion* u=(CmdUnion*)co->x8_ptr1;
    CmdUnion** stack=native_overlay_stack(co);
    if(opcode>=10)return false;
    switch(opcode){
    case 0:co->x8_ptr1=NULL;break;
    case 3:
        if(co->xC_loop<0||co->xC_loop>6||!u->Command_03.value)native_fail("unsupported overlay loop stack");
        stack[co->xC_loop++]=u+1;
        stack[co->xC_loop++]=(CmdUnion*)(uintptr_t)u->Command_03.value;
        co->x8_ptr1=(union ColorOverlay_x8_t*)(u+1);break;
    case 4:{
        if(co->xC_loop<2||co->xC_loop>8)native_fail("invalid overlay loop end");
        uintptr_t remaining=(uintptr_t)stack[co->xC_loop-1];
        if(!remaining||remaining>0x3ffffff)native_fail("invalid overlay loop count");
        stack[co->xC_loop-1]=(CmdUnion*)(remaining-1);
        if(remaining!=1)co->x8_ptr1=(union ColorOverlay_x8_t*)stack[co->xC_loop-2];
        else {co->x8_ptr1=(union ColorOverlay_x8_t*)(u+1);co->xC_loop-=2;}
        break;}
    case 5:
        /* Subroutine: return after the target word, as Command_05 does. */
        if(co->xC_loop<0||co->xC_loop>7)native_fail("unsupported overlay subroutine stack");
        stack[co->xC_loop++]=u+2;
        co->x8_ptr1=(union ColorOverlay_x8_t*)u[1].Command_05.ptr;break;
    case 6:
        if(co->xC_loop<1||co->xC_loop>8)native_fail("invalid overlay subroutine return");
        co->x8_ptr1=(union ColorOverlay_x8_t*)stack[--co->xC_loop];break;
    case 7:co->x8_ptr1=(union ColorOverlay_x8_t*)u[1].Command_07.ptr;break;
    default:native_fail("unsupported common overlay opcode");
    }
    return true;
}
static void native_overlay_callback(Fighter_GObj* gobj,ColorOverlay* co,FtCmd2 callback,u32 opcode)
{
    if(opcode<21||opcode>23)native_fail("unsupported overlay callback opcode");
    CommandInfo transport={0};
    transport.x8.u=(CmdUnion*)co->x8_ptr1;
    callback(gobj,&transport,opcode);
    co->x8_ptr1=(union ColorOverlay_x8_t*)transport.x8.u;
}
