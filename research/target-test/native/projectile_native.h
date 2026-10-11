#ifndef TARGET_TEST_NATIVE_PROJECTILE_H
#define TARGET_TEST_NATIVE_PROJECTILE_H

#include <stdint.h>
#include <melee/it/types.h>

/* The original Item_80268E5C, which article validators forward to. */
void native_original_Item_80268E5C(HSD_GObj*, s32, Item_StateChangeFlags);
/* Generated per generic article (build_projectile.py): the states its
 * ItemStateTable indexes, and its special-attribute size and float words. */
typedef struct {
    unsigned state_count;
    uint32_t special_size;
    const uint16_t* floats;
    unsigned float_count;
    const uint16_t* subwords; /* native_restore_subwords entries */
    unsigned subword_count;
} NativeGenericLayout;
Article* native_generic_article(const uint8_t*, uint32_t, uint32_t, const NativeGenericLayout*);
HSD_GObj* native_generic_spawn(SpawnItem*);
void native_generic_animation(HSD_GObj*, s32, Item_StateChangeFlags);
void native_projectile_emit(void);
void native_projectile_collision_record(int kind, void* source,
                                        HitCapsule* hit, Item* target,
                                        HurtCapsule* hurt);

#endif
