/* Experimental post-GObj/pre-render observer. Included in disposable gmscene.c. */
#include <melee/gm/gm_1A3F.h>
#include <melee/gm/gmvs.h>
#include <melee/gr/ground.h>
#include <melee/pl/player.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/random.h>

/* All record words are volatile and guest big endian. Single producer. */
volatile u32 tt_boundary[64];

static u32 tt_read32(void* base, u32 offset)
{
    return *(volatile u32*) ((u8*) base + offset);
}

static void tt_capture_boundary(void)
{
    u32 sequence = tt_boundary[1] + 2;
    u32 index;
    HSD_GObj* gobj;
    void* fighter;
    void* vs;
    tt_boundary[1] = sequence - 1; /* odd: in progress */
    tt_boundary[0] = 0x54544231; /* TTB1 */
    tt_boundary[2] = 1; /* schema */
    tt_boundary[3] = 64;
    tt_boundary[4] = gm_80479D58.unk_0;
    tt_boundary[5] = gm_80479D58.unk_4;
    tt_boundary[6] = gm_80479D58.unk_8;
    tt_boundary[7] = gm_GetCurrentGameMode();
    tt_boundary[8] = gm_GetCurrentSceneIndex();
    tt_boundary[9] = *seed_ptr;
    for (index = 10; index < 63; index++) tt_boundary[index] = 0;
    for (index = 0; index < 17; index++) {
        tt_boundary[10 + index] = tt_read32(&HSD_PadGameStatus[0], index * 4);
    }
    if (tt_boundary[7] == 15 && tt_boundary[8] == 1) {
        vs = gmVs_GetSceneController();
        tt_boundary[27] = tt_read32(vs, 0x24);
        tt_boundary[28] = tt_read32(vs, 0x28);
        tt_boundary[29] = tt_read32(vs, 0x2C);
        tt_boundary[30] = tt_read32(&stage_info, 0x84);
        tt_boundary[31] = tt_read32(&stage_info, 0x88);
        tt_boundary[32] = tt_read32(&stage_info, 0x6D0);
        tt_boundary[33] = tt_read32(&stage_info, 0x6D4);
        gobj = Player_GetEntity(0);
        if (gobj != NULL && gobj->user_data != NULL) {
            fighter = gobj->user_data;
            tt_boundary[34] = 1;
            tt_boundary[35] = tt_read32(fighter, 4);
            tt_boundary[36] = tt_read32(fighter, 0x10);
            tt_boundary[37] = tt_read32(fighter, 0x894);
            for (index = 0; index < 3; index++) {
                tt_boundary[38 + index] = tt_read32(fighter, 0xB0 + index * 4);
                tt_boundary[41 + index] = tt_read32(fighter, 0x80 + index * 4);
                tt_boundary[44 + index] = tt_read32(fighter, 0x8C + index * 4);
            }
            tt_boundary[47] = tt_read32(fighter, 0x65C);
            tt_boundary[48] = tt_read32(fighter, 0x668);
            tt_boundary[49] = tt_read32(fighter, 0x66C);
        }
    }
    tt_boundary[63] = sequence;
    tt_boundary[1] = sequence; /* even: committed, publish last */
}
