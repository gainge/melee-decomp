#ifndef TARGET_TEST_RUNTIME_SETUP_H
#define TARGET_TEST_RUNTIME_SETUP_H

/* Selection is the CSS identity; fighter is the active internal form. */
typedef struct {
    unsigned selection, fighter, stage, costume, port;
} NativeSetup;

extern NativeSetup native_setup;

typedef struct {
    unsigned kind;
    const char *archive, *symbol, *motion_archive, *costume_archive;
    const char *joint_symbol, *material_symbol;
} NativeFighterAssets;

typedef struct {
    unsigned stage, external_kind;
    const char* archive;
} NativeCourseAssets;

/* Costume package matanim root of a costume row whose material animation
 * name is NULL (no matanim symbol in the costume archive). */
#define NATIVE_COSTUME_NO_MATANIM 0xffffffffu

const NativeFighterAssets* native_fighter_assets(void);
const NativeFighterAssets* native_fighter_assets_kind(unsigned kind);
const NativeCourseAssets* native_course_assets(void);

#endif
