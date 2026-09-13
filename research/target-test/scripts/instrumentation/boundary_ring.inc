/* Experimental post-GObj/pre-render observer. Included in disposable gmscene.c. */
#include <melee/gm/gm_1A3F.h>
#include <melee/gm/gmvs.h>
#include <melee/gr/ground.h>
#include <melee/pl/player.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/random.h>

/* All record words are volatile and guest big endian. Single producer. */
#define TT_RING_CAPACITY 64
volatile u32 tt_ring_control[4]; /* magic, latest even sequence, capacity, schema */
volatile u32 tt_boundary[TT_RING_CAPACITY][64];

static u32 tt_read32(void* base, u32 offset)
{
    return *(volatile u32*) ((u8*) base + offset);
}

static void tt_capture_boundary(void)
{
    u32 sequence = tt_ring_control[1] + 2;
    volatile u32* record = tt_boundary[(sequence / 2) % TT_RING_CAPACITY];
    u32 index;
    HSD_GObj* gobj;
    void* fighter;
    void* vs;
    void* player;
    u32 transformed;
    record[1] = sequence - 1; /* odd: in progress */
    record[0] = 0x54544232; /* TTB2 */
    record[2] = 2; /* schema */
    record[3] = 64;
    record[4] = gm_80479D58.unk_0;
    record[5] = gm_80479D58.unk_4;
    record[6] = gm_80479D58.unk_8;
    record[7] = gm_GetCurrentGameMode();
    record[8] = gm_GetCurrentSceneIndex();
    record[9] = *seed_ptr;
    for (index = 10; index < 63; index++) record[index] = 0;
    for (index = 0; index < 17; index++) {
        record[10 + index] = tt_read32(&HSD_PadGameStatus[0], index * 4);
    }
    if (record[7] == 15 && record[8] == 1) {
        vs = gmVs_GetSceneController();
        record[27] = tt_read32(vs, 0x24);
        record[28] = tt_read32(vs, 0x28);
        record[29] = *(volatile u16*) ((u8*) vs + 0x2C);
        record[30] = tt_read32(&stage_info, 0x84);
        record[31] = tt_read32(&stage_info, 0x88);
        record[32] = *(volatile u16*) ((u8*) &stage_info + 0x6D2);
        record[33] = *(volatile u16*) ((u8*) &stage_info + 0x6D4);
        record[50] = *(volatile u8*) vs;
        record[51] = *((volatile u8*) vs + 8);
        record[52] = *((volatile u8*) vs + 0xE);
        record[53] = tt_read32(vs, 0x254);
        /* Pilot only: primary Pichu entity; alternate forms are not qualified. */
        player = Player_GetPtrForSlot(0);
        transformed = *((volatile u8*) player + 0xC);
        gobj = transformed <= 1 ? (HSD_GObj*) tt_read32(player, 0xB0 + 4 * transformed) : NULL;
        record[54] = transformed;
        if (gobj != NULL && (u32) gobj >= 0x80000000 &&
            (u32) gobj <= 0x817FFFC8 && ((u32) gobj & 3) == 0 &&
            gobj->classifier == 4 && gobj->user_data_kind == 4 &&
            (u32) gobj->user_data >= 0x80000000 &&
            (u32) gobj->user_data <= 0x817FDC14 &&
            ((u32) gobj->user_data & 3) == 0 &&
            tt_read32(gobj->user_data, 0) == (u32) gobj &&
            *((volatile u8*) gobj->user_data + 0xC) == 0) {
            fighter = gobj->user_data;
            record[34] = 1;
            record[35] = tt_read32(fighter, 4);
            record[36] = tt_read32(fighter, 0x10);
            record[37] = tt_read32(fighter, 0x894);
            for (index = 0; index < 3; index++) {
                record[38 + index] = tt_read32(fighter, 0xB0 + index * 4);
                record[41 + index] = tt_read32(fighter, 0x80 + index * 4);
                record[44 + index] = tt_read32(fighter, 0x8C + index * 4);
            }
            record[47] = tt_read32(fighter, 0x65C);
            record[48] = tt_read32(fighter, 0x668);
            record[49] = tt_read32(fighter, 0x66C);
        }
    }
    record[63] = sequence;
    record[1] = sequence; /* even: this slot committed */
    tt_ring_control[2] = TT_RING_CAPACITY;
    tt_ring_control[3] = 2;
    tt_ring_control[1] = sequence; /* publish only after slot commit */
    tt_ring_control[0] = 0x54545232; /* TTR2: first publication now available */
}
