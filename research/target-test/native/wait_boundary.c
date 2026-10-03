/* Host asset handoff for the original Wait selector. */
#include "host.h"
#include <melee/ft/ftanim.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftwaitanim.h>
#include <melee/ft/types.h>
#include <melee/ft/kinds/ftCommon/ftCo_DownSpot.h>
#include <melee/ef/efasync.h>
#include <melee/ft/ftcommon.h>
#include <melee/lb/lbaudio_ax.h>
#include <melee/lb/lb_013B.h>
#include <sysdolphin/baselib/gobjplink.h>

extern FigaTree* native_wait_motion(int anim_id);
extern void native_record_wait_selection(int anim_id);

int lbAudioAx_80023870(int id, int volume, int pan, int track)
{
    /* The original fighter caller has already selected the sound and consumed
     * any RNG. No audio voices exist in the headless runtime; return its
     * existing inactive-voice sentinel for valid P1 output channels. */
    if(native_integrated_target && id>=0 && volume>=0 && volume<=127 &&
       pan>=0 && pan<=127 &&
       (track==30||track==42||track==54||track==66||track==78||track==90||track==114))
        return id==0x83D61 ? 0 : -1;
    if (native_integrated_fighter_hit && pan == 64 && track == 54) {
        /* Original AttackAirF uses channel 54 after its SFX mapping. */
        if (id == 151 && volume == 127) return -1;
        if (native_caps.upair && id == 159 && volume == 127) return -1;
        if (id == 0x83D61 && !volume) return 0;
    }
    if (native_integrated_failure && id == 0x83D61 && !volume && pan == 64) {
        /* Original ft_80088C5C stops both P1 output channels in these groups. */
        static const int death_tracks[] = {54,55,30,31,42,43,66,67,78,79,90,91,114,115};
        for (unsigned i=0;i<sizeof(death_tracks)/sizeof(death_tracks[0]);++i)
            if (track == death_tracks[i]) return 0;
    }
    if (native_integrated_failure && id == 230052 &&
        volume == 127 && pan == 64 && track == 30) return -1;
    if(native_integrated_target&&id==230019&&volume==127&&pan==64&&track==30)return -1;
    if(native_caps.thunder&&id==230043&&volume==127&&pan==64&&track==30)return -1;
    if (id != 0x83D61 || volume != 0 || pan != 0x40 ||
        (track != 0x1E && track != 0x2A && track != 0x42 && track != 0x4E))
        native_fail("unsupported headless audio command in Wait transition");
    return 0;
}

/* lbaudio_ax.c:1233 only queues this target-break sound for the audio
 * scheduler. Its queue/timer has no supported gameplay or RNG consumer. */
void lbAudioAx_80024DC4(int id)
{
    if (native_integrated_failure && (id == 230052 || id == 540000 || id == 0x61))
        return;
    if(!native_integrated_target||id!=0x12F)
        native_fail("unsupported target destruction audio queue");
}

/* lbaudio_ax.c:1797 returns false when its audio-object list is empty.
 * The headless target path creates no audio objects to stop or retire. */
bool lbAudioAx_80026510(HSD_GObj* target)
{
    if(!native_integrated_target||!target||
       HSD_GObjPLinkHead[HSD_GOBJ_PLINK_AUDIO_AX])
        native_fail("unsupported active target audio object cleanup");
    return false;
}

extern void native_original_landing_effect_flush(HSD_GObj*,EF_QueuedEffect**) __attribute__((weak));
void efAsync_QueueFlush(HSD_GObj* gobj, EF_QueuedEffect** head)
{
    if(native_integrated_landing){if(!native_original_landing_effect_flush)native_fail("missing original effects queue body");native_original_landing_effect_flush(gobj,head);return;}
    if (!head || *head) native_fail("unsupported queued effect in Wait transition");
    *head = NULL;
}

extern bool native_original_empty_overlay(Fighter_GObj*,void*,FtCmd2) __attribute__((weak));

bool lb_80014258(Fighter_GObj* gobj, void* overlay, FtCmd2 command)
{
    if (native_integrated_tick) {
        if (!native_original_empty_overlay) native_fail("missing original integrated overlay body");
        return native_original_empty_overlay(gobj,overlay,command);
    }
    /* The original command walker returns false for an empty overlay list.
     * Colored presentation commands require a separate host output boundary. */
    if (!gobj || !overlay || !command || ((ColorOverlay*) overlay)->x8_ptr1)
        native_fail("unsupported active color overlay in Wait transition");
    return false;
}

s32 ftGetParasolStatus(Fighter_GObj* gobj)
{
    if (GET_FIGHTER(gobj)->item_gobj)
        native_fail("unsupported held item in Wait transition");
    return -1;
}

void ftData_80085CD8(Fighter* fp, Fighter* source, int anim_id)
{
    if (fp != source || !native_wait_motion(anim_id))
        native_fail("unsupported Wait asset source or animation id");
    fp->x590 = native_wait_motion(anim_id);
    fp->x5A4 = anim_id;
    native_record_wait_selection(anim_id);
}

void ftCo_8009E7B4(Fighter* fp, u8 (*blend)[2])
{
    if (!blend || fp->dynamics_num || fp->x2227_b6)
        native_fail("unsupported Wait dynamics handoff");
    /* PlPc's flags store FighterKind in the high six bits of a big-endian
     * word. The host bitfield is little-endian, so expose the same subfield. */
    if ((fp->x594.x594_s32 != 0 && fp->x594.x594_s32 != Ft_Kind_Pichu) ||
        (*blend)[0] != (fp->anim_id == 2 ? 6 : 0))
        native_fail("unsupported Wait motion flags or blend");
    if (fp->x594.x594_s32 == Ft_Kind_Pichu)
        fp->x594.x0_1.x597_bits = Ft_Kind_Pichu;
}

void ftCo_DownSpot_Enter(Fighter_GObj* gobj)
{
    native_fail("unsupported stamina-dead Wait transition");
}
