#ifndef TARGET_TEST_NATIVE_PROJECTILE_H
#define TARGET_TEST_NATIVE_PROJECTILE_H

#include <stdint.h>
#include <melee/it/types.h>

Article* native_projectile_article(const uint8_t* body, uint32_t size,
                                    uint32_t raw_article);
bool native_projectile_article_owns(const Article* article);
Article* native_projectile_linked_article(const uint8_t* body,uint32_t size,uint32_t raw_article);
bool native_projectile_linked_article_owns(const Article* article);
HSD_GObj* native_projectile_linked_spawn(SpawnItem* spawn);
HSD_GObj* native_projectile_spawn(SpawnItem* spawn);
Article* native_thunder_article(const uint8_t*,uint32_t,uint32_t);
bool native_thunder_article_owns(const Article*);
HSD_GObj* native_thunder_spawn(SpawnItem*);
void native_decode_item_hitbox(const uint8_t*,CmdUnion[7]);
Article* native_mario_article(const uint8_t*,uint32_t,uint32_t);
bool native_mario_article_owns(const Article*);
HSD_GObj* native_mario_spawn(SpawnItem*);
/* Per-article Item_80268E5C validators; each forwards to the original. */
void native_original_Item_80268E5C(HSD_GObj*, s32, Item_StateChangeFlags);
void native_projectile_animation(HSD_GObj*, s32, Item_StateChangeFlags);
void native_projectile_linked_animation(HSD_GObj*, s32, Item_StateChangeFlags);
void native_thunder_animation(HSD_GObj*, s32, Item_StateChangeFlags);
void native_mario_animation(HSD_GObj*, s32, Item_StateChangeFlags);
HSD_GObj* native_generic_spawn(SpawnItem*);
void native_generic_animation(HSD_GObj*, s32, Item_StateChangeFlags);
void native_projectile_emit(void);
void native_projectile_collision_record(int kind, void* source,
                                        HitCapsule* hit, Item* target,
                                        HurtCapsule* hurt);

#endif
