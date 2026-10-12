#ifndef TARGET_TEST_NATIVE_FIGHTER_H
#define TARGET_TEST_NATIVE_FIGHTER_H
/* Per-kind fighter and article tables that build_setup.py generates from
 * definitions.py and the original ftdata.c tables. Shared native code
 * dispatches through them instead of naming fighters. */
#include <stddef.h>
#include <stdint.h>
#include <melee/ft/forward.h>
#include <melee/it/types.h>

typedef Article* (*NativeArticleConverter)(const uint8_t* body, uint32_t size, uint32_t offset);
typedef HSD_GObj* (*NativeArticleSpawn)(SpawnItem*);
typedef void (*NativeArticleAnimation)(HSD_GObj*, s32, Item_StateChangeFlags);

/* Item observations: full hit/hurt capsules, or only hitbox states where the
 * article's later capsule payload has no retained oracle. */
enum { NATIVE_OBSERVE_NONE, NATIVE_OBSERVE_FULL, NATIVE_OBSERVE_STATES,
       NATIVE_OBSERVE_STATES_NO_HURT };

typedef struct {
    unsigned slot;
    int item_kind;
    NativeArticleConverter converter; /* NULL keeps the raw archive pointer */
    NativeArticleSpawn spawn;
    NativeArticleAnimation animation;
    int observe;
} NativeArticle;

/* Largest fighter article table the native holds (Ness's has 11 slots); the
 * generated rows assert each registered fighter fits. */
#define NATIVE_ARTICLE_SLOTS_MAX 16
/* Largest special-attribute struct (Kirby's holds every copy ability's). */
#define NATIVE_ATTRIBUTES_MAX 0x800

typedef struct {
    size_t attributes_size; /* special attributes are big-endian 32-bit words */
    const uint16_t* attribute_floats; /* byte offsets of its float words */
    unsigned attribute_float_count;
    const uint16_t* attribute_subwords; /* native_restore_subwords entries */
    unsigned attribute_subword_count;
    unsigned article_slots;
    unsigned article_count;
    const NativeArticle* articles;
    /* Article-table slots holding a bare HSD_Joint tree (Link's equipment
     * joint), as a bit mask; each converts with native_generic_joint. */
    uint32_t joint_slot_mask;
    /* NULL, with bank -1, for a kind without a fighter effect bank. */
    const char* effect_section;
    int effect_bank;
} NativeFighter;

extern const NativeFighter* const native_fighters[Ft_Kind_Max];
extern HSD_GObjEvent native_original_OnLoad[Ft_Kind_Max];
extern HSD_GObjEvent native_original_OnDeath[Ft_Kind_Max];
extern HSD_GObjEvent native_original_CalcIndiviParam[Ft_Kind_Max];
/* Original ftchangeparam.c dispatch table; every registered kind maps to
 * native_calc_indivi_param, which checks the call and forwards. */
extern HSD_GObjEvent ftKindCalcIndiviParamTable[Ft_Kind_Max];
void native_calc_indivi_param(HSD_GObj*);
/* Float-word offsets of the common attribute blocks (attribute_layout.py). */
extern const uint16_t native_common_attribute_floats[], native_pickup_attribute_floats[],
    native_vec2_attribute_floats[];
extern const unsigned native_common_attribute_float_count, native_pickup_attribute_float_count,
    native_vec2_attribute_float_count;
/* A bare archive joint tree, converted as an article model's joints. */
HSD_Joint* native_generic_joint(const uint8_t* body, uint32_t size, uint32_t offset);
/* The registered fighter article or common item for an item kind, or NULL. */
const NativeArticle* native_article_for_item(int item_kind);
/* Whether a common item kind is in scope (definitions.COMMON_ITEMS). */
bool native_common_item(int item_kind);
/* Whether an item kind is a stage-object item (definitions.STAGE_ITEMS). */
bool native_stage_item(int item_kind);
/* Attribute blocks are converted one big-endian word at a time; this puts
 * back the 8- and 16-bit scalars inside those words from the archive bytes.
 * Each entry is a byte offset << 1, plus 1 for a 16-bit field
 * (attribute_layout.subword_codes). */
void native_restore_subwords(void* host, const uint8_t* guest, const uint16_t* fields,
                             unsigned count);
/* The selected fighter's row; fails for an unregistered fighter. */
const NativeFighter* native_fighter(void);
/* A loaded kind's row: the selected fighter's or its sub-fighter's. */
const NativeFighter* native_fighter_kind(unsigned kind);

#endif
