/* Damage-digit shake shares gameplay RNG. Display transforms are output sinks.
 * Percent-change and shake calculations are extracted from original ifstatus.c.
 */
#include "host.h"
#include <string.h>
#include <melee/if/ifstatus.h>
#include <melee/if/if_2F72.h>
#include <melee/gm/gm_unsplit.h>
#include <melee/gm/gmvs.h>
#include <melee/sc/types.h>
#include <melee/if/types.h>
#include <melee/pl/player.h>
#include <melee/ef/efsync.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjproc.h>
#include <sysdolphin/baselib/jobj.h>

HudIndex ifStatus_HudInfo;
static HSD_JObj output_joints[HUD_PLACE_MAX];
static HSD_GObj* hud_object;
extern void ifStatus_PercentOnDeathAnimationThink(IfDamageState*,s32,IfDamageState*);
static struct ifStock_804A1378 stock_info;
static struct IfStockUserData stock_state;
static HSD_JObj stock_joints[9];

/* ifstock.c:120..182, reached mode0/one-stock update and animation state.
 * Icon material/texture animation is a drawing sink. The real stock-loss
 * particle request remains because its children consume shared RNG. */
static void stock_output(HSD_GObj* gobj)
{
    if(!native_integrated_course||gobj!=stock_info.player[0].x0||
       gobj->user_data!=&stock_state||stock_state.player||stock_state.mode||
       stock_state.flag!=1||stock_state.anim[5]||stock_state.anim[6])
        native_fail("unsupported stock-loss HUD lifecycle");
    HSD_JObj* jobj=gobj->hsd_obj;
    struct ifStock_804A1378* stock=&stock_info;
    struct IfStockUserData* user_data=gobj->user_data;
#line 124 "src/melee/if/ifstock.c"
    stock->player[user_data->player].stocks=Player_GetStocks(user_data->player);
    if(stock->player[user_data->player].stocks>99)
        stock->player[user_data->player].stocks=99;
    if(stock->player[user_data->player].stocks<0)
        stock->player[user_data->player].stocks=1;
    if(stock->player[user_data->player].stocks>1)
        native_fail("unsupported stock-loss HUD stock count");
#line 155 "src/melee/if/ifstock.c"
    HSD_JObjSetFlagsAll(stock->player[user_data->player].x3C,JOBJ_HIDDEN);
    for(int i=0;i<5;++i){
        HSD_JObj* jobj2=stock->player[user_data->player].x4[i+1];
        if(i<stock->player[user_data->player].stocks){
            HSD_JObjClearFlagsAll(jobj2,JOBJ_HIDDEN);
            if(stock_state.flag!=0)stock_state.anim[i]=0;
            else stock_state.anim[i]=10;
        }else{
            if(stock_state.flag==0)stock_state.anim[i]=10;
            if(stock_state.anim[i]==0){
                Vec3 vecA,vecB;
                HSD_JObjGetTranslation2(jobj,&vecA);
                HSD_JObjGetTranslation2(stock->player[user_data->player].x4[i+1],&vecB);
                vecB.x+=vecA.x;vecB.y+=vecA.y;vecB.z+=vecA.z;
                efSync_Spawn(0x474,gobj,&vecB);
            }
#line 135 "src/melee/if/ifstock.c"
            if(stock_state.anim[i]<10)stock_state.anim[i]+=1;
        }
    }
}

static void stock_prepare(void)
{
    StartMeleeRules* rules=gm_GetStartMeleeRules();
    if(Player_GetStocks(0)!=1||(rules->match_kind!=1&&!rules->x4_2))
        native_fail("unsupported stock-loss HUD initialization");
    stock_state.player=0;stock_state.mode=0;stock_state.flag=1;
    for(unsigned i=0;i<9;++i){stock_joints[i].flags=JOBJ_MTX_DIRTY;stock_joints[i].scale=(Vec3){1.f,1.f,1.f};}
    for(unsigned i=0;i<8;++i)stock_info.player[0].x4[i]=&stock_joints[i];
    stock_info.player[0].x3C=&stock_joints[8];
    stock_info.player[0].stocks=Player_GetStocks(0);
    /* Original ifStock_802F98E8 mode0 initializes live/steal icons to0,
     * absent icons to10, and registers a priority17 classifier14/plink15 GObj. */
    for(unsigned i=0;i<7;++i)stock_state.anim[i]=(i<(unsigned)stock_info.player[0].stocks||i>=5)?0:10;
    HSD_GObj* gobj=GObj_Create(14,15,0);
    if(!gobj)native_fail("stock-loss HUD GObj allocation failed");
    gobj->hsd_obj=&stock_joints[0];gobj->user_data=&stock_state;
    stock_info.player[0].x0=gobj;
    HSD_GObj_SetupProc(gobj,stock_output,17);
}

static void shake_output(HSD_GObj* gobj)
{
    IfDamageState* state = &ifStatus_HudInfo.players[0];
    if (gobj != hud_object || state->HUD_parent_entity != gobj ||
        state->player_slot || (!native_integrated_course && state->unk9) ||
        (!native_integrated_course && (state->flags.explode_animation ||
        state->flags.randomize_velocity)) || Player_GetMoreFlagsBit2(0))
        native_fail("unsupported damage-digit lifecycle");

    /* The original callback dispatches death animation before damage output.
     * Its velocity flag consumes four X/Y RNG pairs once, then clears itself. */
    if (state->flags.explode_animation) {
        ifStatus_PercentOnDeathAnimationThink(state,0,state);
        return;
    }
    if (state->flags.randomize_velocity)
        native_fail("damage-digit velocity flag without death animation");

    /* Original ifStatus_802F4EDC's force-trigger and shake tail. Its earlier
     * material/spacing/animation writes have no RNG or supported-state readers.
     * The retained DOL makes eight Randf calls for frames10..2, none at1.
     */
    if (state->flags.force_digit_shake)
        state->frames_of_shake_remaining = 10;
    ifStatus_802F4B84(state, 0);
}

void native_hud_rng_prepare(void)
{
    if (!native_integrated_course || hud_object || !Player_GetEntity(0) ||
        Player_GetMoreFlagsBit2(0))
        native_fail("unsupported damage-digit initialization");
    memset(&ifStatus_HudInfo, 0, sizeof(ifStatus_HudInfo));
    IfDamageState* state = &ifStatus_HudInfo.players[0];
    state->damage_percent = state->old_damage = -1;
    for (unsigned i = 0; i < HUD_PLACE_MAX; ++i) {
        /* Typed, disconnected JObjs consume the original translation writes.
         * They have no display/animation data or link to gameplay transforms.
         */
        output_joints[i].flags = JOBJ_MTX_DIRTY;
        output_joints[i].scale = (Vec3){1.f, 1.f, 1.f};
        state->jobjs[i] = &output_joints[i];
    }
    /* Original ifStatus_802F5EC0 GObj and procedure registration order. */
    hud_object = GObj_Create(0xE, 0xF, 0);
    if (!hud_object)
        native_fail("damage-digit GObj allocation failed");
    state->HUD_parent_entity = hud_object;
    HSD_GObj_SetupProc(hud_object, ifStatus_802F5B48, 0x11);
    HSD_GObj_SetupProc(hud_object, shake_output, 0x11);
    ifStatus_802F5B48(hud_object);
    state->old_damage = !state->damage_percent;
    shake_output(hud_object);
    if(native_integrated_course)stock_prepare();
}

void ifStatus_802F6788(u8 player)
{
    (void)player;
    native_fail("unsupported damage-digit removal");
}

#line 845 "src/melee/if/ifstatus.c"
void ifStatus_802F6948(s32 player_idx)
{
    if(!native_integrated_course||player_idx!=0)native_fail("unsupported damage-digit stock-loss animation");
    IfDamageState* hud_player;
    struct StartMeleeRules* small_thing;
    IfDamageFlags* hud_player_flags;

    small_thing = gm_GetStartMeleeRules();
    hud_player = &ifStatus_GetHUDInfo()->players[player_idx];
    hud_player_flags = &hud_player->flags;
    if (hud_player_flags->explode_animation != 1) {
        hud_player_flags->explode_animation = 1;
        hud_player_flags->randomize_velocity = 1;
        if (small_thing->x2_7 != 0) {
            hud_player->unk9 = 1;
        }
    }
}
#line 863 "src/melee/if/ifstatus.c"
static inline void ifStatus_TriggerStockLoss(s32 player_idx,
                                             void (*callback)(s32))
{
    IfDamageState* hud_player;
    VsSceneController* big_thing;
    struct StartMeleeRules* small_thing;
    IfDamageFlags* hud_player_flags;

    big_thing = gmVs_GetSceneController();
    big_thing->state.unk_D = player_idx;
    small_thing = gm_GetStartMeleeRules();
    hud_player = &ifStatus_GetHUDInfo()->players[player_idx];
    hud_player_flags = &hud_player->flags;
    if (hud_player_flags->explode_animation != 1) {
        hud_player_flags->explode_animation = 1;
        hud_player_flags->randomize_velocity = 1;
        if (small_thing->x2_7 != 0) {
            hud_player->unk9 = 1;
        }
    }
    if ((big_thing->start.is_stock != 0) &&
        ((Player_GetPlayerSlotType(player_idx) == Gm_PKind_Human) ||
         (Player_GetPlayerSlotType(player_idx) == Gm_PKind_Cpu)) &&
        (Player_GetStocks(player_idx) == 0))
    {
        gm_8016B8D4(player_idx, Player_GetPlayerSlotType(player_idx));
    }

    if (big_thing->start.match_kind != 1 && big_thing->start.x2_5 != 0 &&
        callback != NULL)
    {
        callback(player_idx);
    }
}
#line 915 "src/melee/if/ifstatus.c"
void ifStatus_802F6C04(s32 player_idx)
{
    if(!native_integrated_course||player_idx!=0)native_fail("unsupported damage-digit stock-loss animation");
    ifStatus_TriggerStockLoss(player_idx, if_802F7C30);
}
/* A self-credited KO (the fighter's own bomb) reaches the same trigger
 * through Player_UpdateKOsBySlot; only the unreached callback differs. */
#line 925 "src/melee/if/ifstatus.c"
void ifStatus_802F6D10(s32 player_idx)
{
    if(!native_integrated_course||player_idx!=0)native_fail("unsupported damage-digit stock-loss animation");
    ifStatus_TriggerStockLoss(player_idx, if_802F7D08);
}
