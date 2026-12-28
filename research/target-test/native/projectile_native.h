#ifndef TARGET_TEST_NATIVE_PROJECTILE_H
#define TARGET_TEST_NATIVE_PROJECTILE_H

#include <stdint.h>
#include <melee/it/types.h>

/* The original Item_80268E5C, which article validators forward to. */
void native_original_Item_80268E5C(HSD_GObj*, s32, Item_StateChangeFlags);
/* One field of a special-attribute struct whose archive pointers move its host
 * layout (attribute_layout.relocated_layout): code 0 copies a word, 1 converts
 * a joint tree, 2 leaves a display-only pointer null. */
typedef struct {
    uint16_t host_offset, guest_offset, code;
} NativeAttributeMove;
/* Generated per generic article (build_projectile.py): the states its
 * ItemStateTable indexes, and its special-attribute size (in the archive) and
 * float words. With moves, the floats are archive offsets and the host record
 * is host_size bytes. */
typedef struct {
    unsigned state_count;
    uint32_t special_size;
    const uint16_t* floats;
    unsigned float_count;
    const uint16_t* subwords; /* native_restore_subwords entries */
    unsigned subword_count;
    const NativeAttributeMove* moves;
    unsigned move_count;
    uint32_t host_size;
} NativeGenericLayout;
Article* native_generic_article(const uint8_t*, uint32_t, uint32_t, const NativeGenericLayout*);
/* Set while converting an article whose model joint word the archive leaves
 * an unrelocated -1 (prepare_wait.unrelocated_article_models). */
extern bool native_generic_unrelocated_model;
HSD_GObj* native_generic_spawn(SpawnItem*);
void native_generic_animation(HSD_GObj*, s32, Item_StateChangeFlags);
void native_projectile_emit(void);
void native_projectile_check(void);
void native_projectile_created(const Item* ip);
void native_projectile_collision_record(int kind, void* source,
                                        HitCapsule* hit, Item* target,
                                        HurtCapsule* hurt);

#endif
