# Divergence causes and where to fix them

Each entry is a failure class an earlier port hit, how it showed up, and the
fix that put it right for every fighter. When a new failure fits none of these,
add it here after fixing it.

## Contents

1. Host layout: 64-bit pointers in motion-variable unions
2. Host layout: `_Bool` fields and parameters holding integer states
3. Host layout: big-endian integer/bit-field unions
4. Shared guards that encode one fighter's values
5. Asset layouts the converters had not seen
6. Display-only data rejected as unsupported
7. Family code compiled twice
8. Numerics
9. Missing code
10. Evidence pipeline errors (the reference is right, the tooling is wrong)
11. Archive records read raw through host structs
12. Decomp matching hacks that misbehave on the host
13. Course assumptions that held for earlier courses
14. Held, thrown and caught articles
15. Sub-fighters created beside the selected fighter

---

## 1. 64-bit pointers in motion-variable unions

**Symptom.** A state reads stale or garbage motion variables. Often it shows up
as a crash in a callback that reads an item or fighter pointer.

**Cause.** `union <Fighter>_MotionVars` overlays several per-state structs. On
the GameCube a pointer is 4 bytes, so `speciallw.x4` aliases `specialhi.x4` at
+4, and the original code relies on that aliasing, sometimes in one function.
On the host the pointer is 8 bytes and every later field moves.

**Fix.** In `whole_units.PATCHES`, redirect each aliased access in that unit to
the struct that owns the state. If a field's width or type must change, add a
`patches` entry for the header to `build_host_headers.HEADERS`, as
`ftPikachu/types.h` has. Every edit asserts its target count and carries a reason.

When the aliasing spans units or structs (Bowser's Koopa Klaw reads `unk1.xC`
as `specials.xC`; Whirling Fortress resets `mv.co.capturekoopa.xC` as
`walk.middle_anim_frame`), make the header word-typed instead: redeclare the
`UNK_T` and `bool` fields of every aliased struct as `s32` so each field keeps
its GameCube offset (`ftKoopa/types.h`, `ftCommon/types.h` capturekoopa; Yoshi's
guard variables, whose `UNK_T x1C` moved the resets of the common guard timers
that `ftCo_Guard.c` and `ftCo_Catch.c` read). The
build fails at `-Werror=pointer-to-int-cast` when original code casts such a
`UNK_T` field to an integer, which is a reliable sign of this case.

**Preflight flag:** "pointer inside a motion-variable union" (including
`UNK_T`), "several motion-variable structs in one unit".

The same applies to any decomp struct that views GameCube data through other
types:
- **Attribute views.** A fighter can read its special-attribute block through
  several structs (Yoshi's `ftYoshiAttributes`, which `LoadSpecialAttrs`
  copies, and `ftYs_DatAttrs`, which the up special reads). An `UNK_T`
  placeholder in any view moves every later field; give it the type another
  view or accessor shows (`ftYoshi/types.h`), or the archive word's own type
  when nothing reads it: read the words before choosing (`ftLink/types.h` holds
  integers, `s32`; Young Link shares `ftLk_DatAttrs`; `ftPurin/types.h` xE8/xEC
  hold 0.25 and 0.2, `float`, so the attribute survey checks them as floats). The converter's layout comes from
  the copied struct, so a range it leaves as `u8 pad[...]` converts as words
  (`attribute_layout._type`): a whole-word byte array is an untyped placeholder,
  and the other view reads those words as floats. Yoshi's egg spawned at a
  garbage position until both were fixed.
- **Casts onto native typed tables.** `S_UNK_YOSHI2` reads a visibility lookup's
  two `TempS` groups as four `s32`; on the host the first group's pointer moves
  the second. Declare the pointer so the struct matches the host table.
- **Item-variable unions.** `Item::xDD4_itemVar` overlays per-item structs the
  same way, and shared item code can write a variant the item's own unit never
  names. `it_8027CE64` (`itzako.c`) stores every Game & Watch article's
  attribute pointer in `gamewatch.attr` after the chef set its sausage index in
  `gamewatchchef.x4`. The GameCube pointer covers only +0; the host pointer
  overwrote the index, and the sausage read an attribute entry far out of
  bounds. Nothing reads `attr`, so `itCommonItems.h` makes it a `u32` and
  `itzako.c`'s store narrows the pointer.

**Preflight flag:** "attribute view" lists every struct the fighter's units read
`dat_attrs` or `ext_attr` through that is not word-typed on the host;
"pointer in an item-variable union" lists each article unit whose item-variable
variants (its own and those its shared callees write) include a pointer field.

## 2. `_Bool` fields and parameters holding integer states

**Symptom.** A comparison such as `== 3` never succeeds, so a state never
changes.

**Cause.** MWCC's `bool` is a 4-byte `int`. The host build uses `<stdbool.h>`,
so storing 3 into a `bool` field stores 1. Example: Pikachu's Thunder-destroyed
state.

**Fix.** Redeclare the field as `s32` through `build_host_headers.HEADERS`.
Never use `whole_units.PATCHES` to redirect a write into a field of another type.

The same applies to `bool` locals that carry a number. `Fighter_procCollResolve`
passes the applied damage through `bool bool1` and `bool damage_bool` to
`ftCommon_CalcHitlag`: on the host a 10-damage hit gave hitlag 4 instead of 9.
`build_skeleton.py` widens both locals with an asserted rewrite.

Bit masks pass through `bool` locals and returns too. Item terrain collision ORs
the floor result with wall (4, 8) and ceiling (2) bits, and callers test them
(`& 0xE` bounces, `& 1` lands): on the host every wall hit became a landing, and
Peach's turnip was destroyed at its first wall bounce. `itgroundcoll.c` and its
header carry the mask in `s32` (`whole_units.TRANSFORMS`, `build_host_headers`),
as does the turnip's collision callback (`whole_units.PATCHES`). MSL's own
`stdbool.h` is `typedef int bool`; switching the whole build to it would need
every native translation unit and probe to share one definition, so the fix
stays per site.

`bool` pairs in a motion-variable struct move each other: `escape {bool x0;
bool x4;}` puts x4 at host +1, inside the float other roll code writes at +0.
Samus's roll (`ftCo_80099564`) reads x4 as her intangibility flag; UBSan
reported a `_Bool` of 255. `ftCommon/types.h` declares both `s32`.

A header patch reaches a unit only through the patched include tree. A unit
compiled from `src/` resolves `#include "types.h"` in its own directory before
any include path, so `ftCo_Escape.c` (and `ftparts.c`, `ftanim.c` for
`ft/types.h`) saw the unpatched header while the units around them saw the
patched one. `build_skeleton.host_include_copy` compiles such units through a
copy whose quoted includes of patched headers are angled.

`bool` parameters narrow the same way, and the value can come from fighter data
rather than code. The colour-animation script command passes its 18-bit lifetime
into `ftCo_800BFFD0`'s `bool`, which hands it on as the overlay's frame count
(`lb_800144C8`'s `x4_pri`). On the host every script colour animation lasted one
frame. That is invisible for colour-only overlays, but Roy's Blazer starts one
whose script spawns his sword flame every third frame (GFX 0x413 on the
`ftData` x54 effect bones), so the second flame and its RNG draws never
happened. `ftcolanim.c` and `ftcolanim.h` declare it `int`. The same rewrite
covers the roll's PlCo `x324` (5) passed through `ftCo_800992A8`, the
item-visibility command value (`ftCommon_8007F5CC`), and `grAnime`'s animation
and joint indices. A shared unit compiled from `src/` (`build_skeleton` EXTRA)
takes its `whole_units.PATCHES` through `host_include_copy` as well.

**Preflight flags:** "integer state stored in a motion variable" and "bool
parameter carrying a number". The second flags any script command field,
arithmetic or indexed value passed into a `bool` parameter, and any `bool`
parameter used as a number, in the fighter's units and the shared compiled
sources. It does not trace data fields such as PlCo's `x324`.

## 3. Big-endian integer/bit-field unions

**Symptom.** A flag- or attack-ID-dependent branch goes the wrong way. Pikachu's
`ftPk_SpecialLw_CheckProperty` returned true where the GameCube returned false.

**Cause.** A union pairs an `int`/`u32` with a struct of bit-fields, and the
integer comes from source constants (motion-table `x4_flags`, `FtMoveId << 24`),
from archive data, or from a pointer cast of another `int`. MWCC lays bytes out
big-endian and bit-fields MSB-first; GCC on x86 does the opposite, so the host
reads different bits.

**Fix.** Add the bit-field struct to its header's `reverse_bitfields` in
`build_host_headers.HEADERS`, with the reason the integer reaches it. The build
redeclares the struct with its bytes, and each byte's bit-fields, in reverse, so
a host `int` decodes exactly as on the GameCube, including through pointer casts.
`test_host_headers.py` checks every listed struct against the original layout.
Do not use GCC's `scalar_storage_order` attribute: it breaks
`*(union X*)&int_value`.

**Status.** `Struct2070_x0` and `MotionState_x8_x0` are reversed. Every other
union of this shape in `ft/types.h` is unaudited (roadmap item 4). If a fighter's
divergence touches one, list it in the table, which fixes it for every fighter.

**Preflight flag:** "integer/bit-field union" (the fighter's own `types.h`).

## 4. Shared guards that encode one fighter's values

**Symptom.** `native_fail` at startup or at first use, quoting a check that held
for the fighters registered so far. Examples:
- "OnLoad capability" required `can_walljump`, which Pikachu never sets.
- "OnDeath visibility index" expected Pichu's visibility pattern.
- The initial-Fall check required the row's flags to be the loop bit and kind,
  with zero blend frames; Peach's Fall row also sets b4 (per-motion dynamics)
  and blends over 10 frames, so the motion binds to the animation skeleton.
  The check accepts both bone-dynamics bits `ftCo_8009E7B4` reads, b4 and b3.
- The idle selector accepted only Wait and its idle ids 2..4. Wait, SquatWait
  and other looping states call it, and while an item is held it repeats the
  current submotion (the item-holding Wait or SquatWait).

- `lbAudioAx_80024DC4` accepted only the sound IDs earlier fighters queued.
- The spawn reset check required `fp->x40 == 0`. Popo's OnLoad sets it (his
  spawn offset); `Fighter_UnkInitReset_80067C98` adds it to the spawn position
  and `Fighter_Spawn` clears it afterwards, so the check now only verifies the
  position the original computes.
- The startup attribute modifier check rejected `x2222_b0`, which Donkey Kong's
  OnLoad sets for his cargo carry; `ftCo_800D105C` only rescales its attributes
  at a scale other than 1.
- The startup hurtbox check expected no bone-dynamics colliders (Donkey Kong's
  tie avoids his body); it now verifies their bone bindings.
- The hitbox observer required every active hitbox to ride a bone;
  `ftColl_8007B8A8` places one in world space (Hand Slap), bone index -1.
- The startup modifier check also rejected `fp->x2D0`, which a multi-jump
  fighter's OnLoad points at its attributes (Kirby); `ftCo_800D0CBC` scales its
  jump impulses by 1 at the Target Test scale.
- The startup RNG check expected exactly 12 draws; Kirby's OnDeath draws his
  copy-hat roll (`HSD_Randi(5)`) at spawn. The check adds the draws the
  fighter's own OnDeath makes, counted around the original call.

**Fix.** Rewrite the check as the invariant the original code guarantees for
every kind. Derive accepted values from `definitions.py`, `ftdata.c` rows or the
asset itself, never from a list of fighter names. Keep the guard: it should still
catch corruption. If you rename a failure message, update every test that
expects it (`test_scene.py` pins several).

Fighter part slots past the skeleton are real: `fp->parts` holds
`MAX_FT_PARTS` entries, and Samus's Grapple Beam binds its tip joint to
`parts[0x8B]` (`it_802B7E34`), which the grab and AirCatch hitboxes name. The
hitbox guard (`whole_units.PATCHES`, ftaction.c) and the hit observation
(`course_target.inc`) bound bones by `MAX_FT_PARTS`; a slot past the skeleton
must have a bound joint.

## 5. Asset layouts the converters had not seen

**Symptom.** The Python package build fails with "expected pointer slot absent",
"relocation set changed" or a similar `ValueError`, or a native `invalid ...`
footer check fails.

**Cause.** An original table that is legally null or shorter for this fighter.
Pikachu's ftData slot 9, the Wait choice table, is null: `ftCo_8008A7A8` handles
a null table by repeating Wait1.

**Fix.**
- Read the original consumer to learn what the null or short case means.
- Encode that case in the package (for example, zero choices) and teach both
  readers: the converter and the native decoder (`skeleton.c`, `scene_plco.c`).
- Accept the shape only when the archive is unambiguous: an unrelocated slot
  whose value is zero.
- Bound loops by the decoded count, not by constants.

Layouts other fighters' data broke, now accepted generically:
- Stage spawn joints flagged `JOBJ_CLASSICAL_SCALE` (GrTDr.dat): with unit
  scale along the chain the world translation is unchanged
  (`prepare_stage.py`, `skeleton.c`).
- ftData slot 11 bone dynamics (Dr. Mario's coat tails): decoded in
  `scene_plco.c`, set up and simulated by the original `ftdynamics.c` and
  `lb_00F9.c`. The per-motion chain table (`x10`, Peach; also Donkey Kong,
  Ganondorf, Marth, Mewtwo, Roy and Zelda) has no stored length: it is indexed
  by a motion's blend slot (ftData x10 byte 1) for motions with flag b4, so
  `decode_fighter_dynamic_motions` decodes exactly the slots those motions
  name. Bones a chain drives take no motion track. A zero hit-record count
  leaves the hit pointer unread (Peach's points at data anyway).
- Four idle motions (Peach; ids 2..5): `prepare_wait.py` and `skeleton.c`
  accept consecutive ids from Wait1 up to `WAIT_CHOICE_ROWS_MAX` rows, rows
  with flag b4 or b3 (b3 turns bone dynamics off for the motion, Fox's Wait2),
  and any Wait1 blend bytes (Peach's are 30 frames, slot 44). The preflight
  reports any other idle flag bit.
- Up to 11 visibility models (`ftParts_8007487C`'s bound; Peach has 7).
- Article attributes holding lists of animation trees (`HSD_AnimJoint**`,
  Samus's Grapple Beam): item units read only the first entry, so the generic
  converter decodes it into a one-entry host list (`attribute_layout`
  `anim-list`); material and shape animation lists are display-only and convert
  to null.
- A costume row with no material animation name (Captain Falcon, Ganondorf,
  Samus) loads none, even when the costume archive has one (PlSsNr.dat).
- Costume string tables naming their strings `str_Pl*` (Peach) instead of with
  the fighter prefix; `build_skeleton.py` copies the strings the table names.
- OnLoad reading motion lengths (`ftData_80085E50`, Peach's float fall
  starts): the lookups run before the five startup lookups and take the typed
  any-motion path.
- Joints with render-pass flags (`JOBJ_ROOT_XLU`, per-joint XLU, bits 18-20 and
  28-30): display only; `ftParts_80074194` copies them for the metal-box swap.
- A fighter's costume joint chain with a tiny offset (Peach's 1e-6 z): the
  translated-joint check composes the chain's translations.
- A costume tree whose first child joint is a leaf (Mewtwo's): costume joint 2
  is then the root's second child, not its grandchild, so the translated-joint
  check (`scene_plco.c find_costume_joint`) follows joint 2's real ancestor path.
- An effect table with no particle or texture bank (EfPeData.dat, model
  effects only): `efAsync_LoadSync` skips `psInitDataBankLoad`, and so does
  `native_effect_bank`.
- Motion archives up to 2.2 MB (PlPeAJ.dat; the largest is PlZdAJ.dat).
- Course spawn joints with their own scale (GrTPe.dat's spawn joint has scale
  10): a joint's own rotation and scale leave its origin in place, so only its
  ancestors need identity transforms. A course map object's `x14` (GrTPe.dat)
  has no original reader.
- Visibility lookup slot 3 present: the dirty bit is derived from the lookup.
- Arrays without a stored length: the ftData x1C part-animation table (two to
  five slots) and each slot's AnimJoint list, and the course `yakumono_param` hit
  records. A run of relocated words ends at the next word another pointer
  targets; `prepare_wait.part_anim_counts` packages the counts (`BTTPAN1`).
- Wait scripts with part animations (opcode 41, Falco's Wait2 and blink
  subroutine): `prepare_wait.py` and `skeleton.c` accept any blink of animation
  commands and waits ending in a return.
- Wait scripts with the rumble command (opcode 43, Luigi's Wait2,
  `ftAction_800728F8`): typed as `struct unk10`; the original handler runs and
  stops at the rumble-output patch in `ftcommon.c`. A Wait opcode is the fighter
  table index plus 10 (`ftAction_803C06E8[op - 10]`).
- Wait scripts with any other command (Bowser's Wait2 spawns an effect, opcode
  10, and picks a random sound, opcode 38; both draw shared RNG).
  `prepare_wait.wait_script_commands` walks each script by the original command
  lengths (a command's data word can be zero, so the first zero word is not the
  terminator) and copies it raw. The course scene runs every Wait row through
  the generic decoder (`scene_plco.c`); only the standalone Wait probes decode
  the typed scripts, so `skeleton.c` skips that decode for integrated runs.
- Visibility lookups with several variants per model (Bowser; also Game &
  Watch, Kirby, Link, Marth, Peach, Roy, Samus, Yoshi, Young Link): a lookup's
  `x4` points to `x0` contiguous `{index_count, indices}` variants
  (`ftParts_80074B6C`). `scene_plco.c` decodes up to `NATIVE_VIS_VARIANT_MAX`.
  Motion scripts switch variants in game (opcode 31, `ftAction_80071D40` ->
  `ftParts_80074B0C`), so the `ftParts_80074D7C` boundary accepts calls outside
  the parts setup and derives the fighter from the visibility state.
- More hurtboxes than earlier fighters (Bowser has 15): the decode is sized to
  the original `Fighter.hurt_capsules` array.
- Article attribute structs declared inside the item unit (`itkoopaflame.c`):
  `build_projectile.generic_layout` resolves them from the unit's own typedef.
- Unused motion rows with flags but no symbol, motion or script (Falco).
- Item state arrays longer than the header's 8 (Falco's blaster has 9):
  `article_generic.c` allocates the `ItemStateTable` extent.
- Course animation NODE/BRANCH tracks (GrTFc.dat): they hide joints, and mpLib
  disables a hidden collision joint's lines, so they are gameplay.
- Fighter archives over 256 KiB (PlYs.dat is 287 KiB; PlNs.dat, the largest,
  356 KiB): `package.h` `NATIVE_FIGHTER_ARCHIVE_MAX` is 512 KiB.
- FigaTrees of type 0 (Yoshi's aerials and their landings): bit 0 of the type
  only selects `JOBJ_CLASSICAL_SCALE` for the animated joints
  (`lbAnim_8001E6D8`), so those joints take `HSD_JObjMakeMatrix`'s
  parent-scale path, original code.
- Wait blink subroutines that wait just before returning (Yoshi).
- An article whose state table names no animation (Yoshi's egg lay; every
  anim id is -1): the generic converter reads no state descriptor.
- A null article table (Donkey Kong): `prepare_wait.py` and `scene_plco.c`
  accept slot 18 null exactly when the fighter registers no article slots, and
  `ftData.x48_items` stays null as in the original.
- A part-animation list that abuts the ftData root (Donkey Kong): no relocation
  targets the root, so `prepare_wait.part_anim_counts` also stops at public
  symbols.
- Negative FigaTrack start frames (Donkey Kong's down tilt, squat and landings):
  the original copies the `u16` into the `s16` `HSD_FObj.startframe`, so
  0x8000.. are negative starts, not corruption.
- Bone-dynamics collider records (`ftDynamics.x4`/`x8`, Donkey Kong's tie):
  decoded with the chains and copied by `ftColl_8007B320`; see §12 for the
  collider struct.
- Idle scripts without a blink subroutine (Captain Falcon): the Wait package
  carries zero subroutines.
- No costume texture animations (Captain Falcon, Ganondorf: ftData x8 x8 is
  0): `ftAnim_80070200` binds that many TObjs, so `scene_plco.c` sizes the
  index row and every startup texture check from the archive count
  (`native_fighter_texture_count`, at most the five `CostumeTObjList` slots).
- A costume without a material animation tree (Captain Falcon, Ganondorf): the
  original costume row names it NULL, so `ftData_80085820` loads only the
  joint and leaves `x4` NULL. The joint and matanim names come from the source
  costume row (`build_setup.costume_strings`), and the costume package marks
  the absent tree with `NATIVE_COSTUME_NO_MATANIM`.
- Costume string tables with unprefixed, file-static names (Captain Falcon's
  `static char nr_dat[]`): the generated fighter-data unit emits them under the
  fighter prefix, since every fighter's strings share it.
- Course damaging surfaces: a `StageData` `on_touch_line` callback
  (`grTFalco_80220ACC`) returning `yakumono_param` hit records, applied by
  `ftCo_800C0B20`. `course.c` decodes the records into typed storage. The
  record count is per course (Falco four, Ganondorf three, with no floor
  record, Mewtwo eight: four line kinds for each of two collision joints,
  `grTMewtwo_802224B4`) and not stored, so the pointer run ends at the first
  unrelocated word. `course.c YAKU_HIT_COUNT` bounds it and fails on more; the
  preflight reports the count against it.
- Course map procs that switch collision joints each frame (Jigglypuff's
  object 2, `grTPurin_80223388`: a joint left of x=130 joins the collision
  joint list, any other is removed): the procs run as original code, and each
  ground lookup they call (`Ground_801C32D4`) is an extraction in
  `build_skeleton.course_extract`.
- An article table slot holding non-article data (Jigglypuff's slot 1, her
  hat model's visibility data, read only for a hatted costume): an unregistered
  non-null slot fails `scene_plco.c`'s article check, so `article_slots` stops
  before it when no registered costume reads it, and the slot stays null.
- Course bounds (Ganondorf): the generated stage table is sized from the
  registered courses (his GrKind is 0x41); a map object may animate one track
  per joint animation type on each joint; and target joints can hang under any
  map object, not only object 2.
- Visibility variants listing many DObjs (Ganondorf's body names 67): the bound
  is the original DObj list (124 slots, `ftParts_80074194`; 32 for the metal
  list), not the largest count seen so far.

- ftData slot 10, the SquatWait choice table (Ness, Kirby, Jigglypuff;
  `ftCo_SquatWait_Anim` passes it to `ftCo_8008A7A8`): the Wait table's row
  shape, so SquatWait draws `HSD_Randi(100)` for these fighters when its
  motion ends. `scene_plco.c` decodes it into typed rows (the host
  `WaitStruct` holds a pointer union); a null slot repeats the motion.
- Article special attributes that hold archive pointers (the Yo-Yo's string
  and Yo-Yo joints and material animation tree, `itYoyoAttributes`): the host
  layout moves every later field. `attribute_layout.relocated_layout` lays the
  struct out for the host and for clang's `powerpc-unknown-eabi` target and
  emits field moves; `article_generic.c` converts joint trees (their identity
  can be gameplay: the Yo-Yo joint selects the smash hitbox position) and
  leaves display-only trees null (`POINTER_FIELDS`).
- A one-row `ItemStateTable` whose row braces are elided (the PK Fire pillar):
  `build_projectile.generic_layout` reads its first element as the anim id.
  An `it_3F2F.c` logic row can name only its state table (the four PK Thunder
  trails share `itnesspkthundertrail.c`); `test_article_survey.item_sources`
  finds the owning unit by the array definition too.
- Article tables longer than 8 slots (Ness has 11): `NATIVE_ARTICLE_SLOTS_MAX`,
  checked per fighter by the generated rows.
- A course map object render joint list (`UnkStageDat_x8_t` `x2C`/`x30`,
  GrTNs.dat object 2): `Ground_GetStageGObj` marks those joints' DObj
  materials (display), and `course.c` decodes the list so the original loop
  runs.
- A map object's joint and material animation tables (`x4`, `x8`) are
  NULL-terminated lists of sets, and `x28` holds one loop flag per set:
  `grAnime_801C7C1C` indexes all three by set (the Ice Climbers' course binds
  material set 1 to joint 69). Decoding only set 0 let the optimized build read
  past the array unnoticed; the sanitized build caught it. Tracks may start
  before frame 0 (the FObj start frame is an `s16` offset), and the material
  tree mirrors the joint tree, so it shares the tree bound.
- A whole-word byte array in an attribute struct that also holds pointers (the
  belay string's `pad_10`) converts as words, as in the word-typed layout.
- An unrelocated -1 where the struct has a pointer (the belay string's
  `ItemModelDesc` joint). The original would dereference it if the item were
  constructed; it never is solo. Only the archive's relocation table tells it
  from a corrupted pointer, so `prepare_wait.unrelocated_article_models` records
  it in an optional package section (`BTTAUM1`, absent for every other fighter,
  so pinned packages keep their bytes), the converter accepts it only for a
  marked slot, and the spawn hook stops if that article is ever constructed. The
  retained corruption tests still reject a -1 written over a relocated pointer.
- Reserved fighter parts (`ftLoadCommonData` x14, `Fighter_804D6540`: Kirby
  13, Link and Young Link 1): part indices kept for accessory joints (copy hats,
  held equipment) that the costume tree has no joint for. `ftParts_80074110`
  leaves them unbound and binds each joint to the next part, `ftAnim` skips them
  until an accessory is attached, and a motion animates the other parts. The
  native separates the part count (bone indices, PlCo's table) from the costume
  joint count (traversal, motion nodes, metal tree): `scene_plco.c` decodes the
  table into typed storage and every part loop skips reserved parts, and
  `prepare_skeleton.reserved_parts` checks it against the costume tree.
- A part-animation list (ftData x1C) can start with an unrelocated -1 entry
  (Kirby's hand and mouth lists); only item-hold paths select it, so the list
  count includes it and the native decodes it as null.
- A visibility variant can list no DObjs (Kirby's low-poly lookup), with a null
  index list.
- An item-touch point (ftData x38) can have radius 0 (Kirby's second point).
- Special attributes larger than the native buffer (Kirby's 1060 bytes hold
  every copy ability's): `NATIVE_ATTRIBUTES_MAX`, asserted per fighter by the
  generated rows.
- A course map object with more joints than the course decoder held (Kirby's
  course, 167): `course.c` `COURSE_TREE_LIMIT`, which the preflight reads.
- An article-table slot holding a bare `HSD_Joint` instead of an `Article`
  (Link's slot 6: OnLoad attaches it to his reserved part with
  `ftParts_800753D4`). List it in `FighterRuntime.joint_slots`; the scene
  converts it with the article joint converter (`native_generic_joint`). The
  attached part is then bound with `flags_b2`, which `ftAnim` skips, so the
  startup checks accept a reserved part that is either unbound or carries an
  accessory. Young Link has the same slot. Fighter code can also read a slot
  past OnLoad's registrations directly: Sheik's chain poses her arm from the
  bare joint trees in slots 4 and 5 (`ftSk_SpecialS_80110610` reads them as
  `HSD_Joint**`), so with 4 registered slots the read was null and the chain
  crashed. The preflight lists every slot fighter code reads
  (`test_article_survey.article_slot_reads`) and flags one past the registered
  count; a slot read into an `HSD_Joint` belongs in `joint_slots`.
- Item attributes pointing straight at an animation tree (`AnimBundle.anim`,
  the boomerang's trail jobjs) rather than at a list of them:
  `attribute_layout.POINTER_FIELDS` maps `HSD_AnimJoint` to a converted tree,
  and a direct `HSD_ShapeAnimJoint` to display data.
- Item attributes read as an untyped pointer array (`void** attr =
  ...->x4_specialAttributes`, every Game & Watch article). `build_projectile`
  sizes the array from the constant indices read, following the view into an
  item inline it is passed to (`Item_AttachGameWatchArticle` reads
  `attributes[0]`), and converts each `void` pointer to null: its only consumer
  stores it where nothing reads it.
- An item attribute struct declaring a one-entry placeholder for a table the
  unit indexes at run time (`itGamewatchchefAttributes.entries[1]`, indexed by
  sausage kind 0..4). The converter sizes the attribute block from the struct,
  so the host header gives the real count (`build_host_headers.HEADERS`).
- An article state descriptor whose animation-joint word is an unrelocated -1
  (Game & Watch's Sparky, state 1). The converter records it, and
  `native_generic_animation` stops if a state change would bind it.
- No fighter effect bank (`ftData_UnkBytePerCharacter` -1, Game & Watch):
  `efAsync_LoadSync` returns for that index, so `FighterRuntime` names no effect
  archive and the effect package carries no fighter section.

**Preflight flag:** "unexpected null root slots" and "exceeds native limit".
The preflight also prints the Wait and SquatWait choices and visibility
groups, and the article slots OnLoad attaches as bare joints. A null Wait choice table (slot 9), SquatWait choice table (slot 10) or
article table (slot 18) is supported and not flagged. The asset line also prints the costume texture-animation count
and whether the default costume has a material animation tree; both are
supported either way, and a count above five is flagged.

**Item script commands.** `command_native.c` converts each item command word's
fields into host bit-field order, from layouts `build_commands.item_layout`
generates from the handlers' `CmdUnion` reads. A handler that reads its words
raw (`it_8027978C`, opcode 16, whose length depends on a sub-opcode) still needs
its first word's opcode field converted, because `it_802799E4` dispatches on it.
Without that field, the cell reads as opcode 0 and the script ends there: Din's
Fire's explosion played a sound before creating its hitbox, so it never hit.

## 6. Display-only data rejected as unsupported

**Symptom.** An article or model converter rejects a field (for example "shape
animation").

**Fix.** If the field only drives rendering (DObj, material, shape animation,
textures) and the converter already drops the objects it would attach to, drop
it after a bounds check, and say why in a comment. The
[HUD boundary](../../../../research/target-test/native-plan.md#hud-boundary) and
the dependency table in `native-plan.md` set the scope. If a "display" path
writes gameplay state, gates timing or draws RNG, it is not display-only: keep
the narrowest equivalent.

Fighter code can walk a display structure the native omits. Yoshi's OnLoad and
shield states time the shield egg's material animation by walking DObj indices
of `fp->dobj_list`, which the typed costume leaves empty. A host patch in
`whole_units.PATCHES` keeps the index bound and skips the material work. The
patch applies to the functions extracted from `ftyoshi.c` too: an extraction
from a unit that is not compiled whole carries that unit's patches
(`build_tick.append`).

Display code can also write gameplay state: the particle display-group sort
relinks the particle lists the next frame's effect passes walk (§8, effect
list order). Before dropping a display routine, check what it writes.

A trap at a display boundary should cover only the cases the original leaves
undefined. The afterimage sampler (`ftCo_800C2FD8`) samples a sword trail that
only the afterimage drawing reads. It reads a sword's attributes per kind
(Link's `ftLk_DatAttrs` x64) and an uninitialized pointer for kinds without
one; the build traps those switch cases only, so Link's sword swings run the
original sampler. Likewise the bonus-statistics writer `pl_8003EB30` accepts a
hit by a fighter's own article (Link's bomb), which the original skips as
attacker == victim. A thrown article carries its thrower's attack id, so the same
self-hit runs `pl_80038144`'s fighter-on-fighter statistics (Young Link's bomb);
their callees are bonus-only stubs (§9).

Material colour walks (`ftMaterial_800BFB4C` from Game & Watch's OnLoad,
`it_80278574` for his articles) set each MObj's diffuse colour. The native
fighter and article trees have no DObjs, so the original bodies are extracted
as they are rather than stubbed.

Original code also reports on its debug console and carries on: `ftCo_09F7.c`
reports a gfx id its effect switch has no case for (Zelda's forward tilt names
1082) and spawns nothing. `host.c` writes each `OSReport` as one `osreport: `
line on stderr. `course_replay.py` keeps those lines in `CourseResult.console`
and fails a run only for other stderr output, and `smoke.py` prints them.

## 7. Family code compiled twice

**Symptom.** Duplicate symbols at link time, or a builder running twice.

**Cause.** Family members (Pikachu/Pichu, Mario/Dr. Mario, Fox/Falco,
Link/Young Link, Falcon/Ganondorf, Marth/Roy) share kind units, item units and
builders.

**Fix.** List shared units, articles' `item_source` and builders in every
member's registration. The build deduplicates them:
- `whole_units.UNITS`, `build_tick` builders and extractions, and
  `build_skeleton` fighter functions through `dict.fromkeys`;
- `build_projectile` by item source.

A helper in one member's main unit that the shared family code calls (Fox's
Blaster callbacks in `ftfox.c`) is an extraction in every member's
registration; the other member's build would otherwise link it as a trap
(Falco's Blaster damage callback was one).

If you add a new aggregation point, deduplicate it the same way. Never drop a
unit from one member to avoid the duplicate: that couples the member to the other
member's registration.

## 8. Numerics

**Symptom.** A one-ulp float difference in position or velocity, often several
ticks before a logic divergence.

**Fix.** Use the original fused multiply-adds (the contraction record in
`coverage/fma-contraction.json`), MSL square roots and Melee trig.
`numeric_audit` must pass with no new allowlist entries. See the numeric section
of `native-plan.md`.

New units, and any patch to a contracted function, need the record re-derived.
Derive from an uncontracted build, never from a gate build: the gate compiles
contracted `.i` copies, and a derive over those silently drops most of the record.

```sh
BTT_NO_FMA_CONTRACTION=1 .venv/bin/python -B research/target-test/native/build_skeleton.py --out build/<fighter>-NN/native-nofma
.venv/bin/python -B research/target-test/native/fma_contraction.py derive --build-dir build/<fighter>-NN/native-nofma --accept-ambiguous
```

Then check that the diff only adds entries or refreshes the digests you expect.
A build that stops with "contraction evidence is stale" is asking for this.

The contraction rule follows MWCC's arithmetic: a product of two constants
(`2 * M_PI`) folds into one literal-pool constant and is no site, and a compound
assignment fuses in its operands' common type (`float += double * x` is a double
`fmadd` followed by a rounding store). The numeric audit counts an inlined
helper's calls once per caller, but prunes `if (p)` branches on a parameter the
caller passes as a literal, since MWCC drops them (Yoshi's wall-bounce helper
calls `atan2f` once per side).

A site in a `static inline` helper is verified in each caller it is inlined
into. The original reads the helper's pointed-to fields at the caller's offsets
(`Vec2_Interpolate(t, &coll->ecb.top, ...)` loads `coll` +164), so the site
trace rebases each pointer parameter by its call argument's field offset, and
treats a parameter bound to anything else as unknown. Allowlisted "debt-fused"
functions are often such helpers; when one becomes verified, the numeric audit
reports its allowlist entry as stale, so remove the entry.

**Paired-single SDK stand-ins.** `sdk_math.py` replaces the SDK's paired-single
assembly with C. A stand-in that is not an emulation of the original lanes
(allowlist class `debt-sdk-c-alternative`) rounds differently, and nothing shows it
until a fighter's data reaches it. Bowser's animation sets `JOBJ_USE_QUATERNION` on
a joint, so `HSD_MtxSRTQuat` reached `PSMTXQuat`. Its C stand-in divides where the
original uses the Gekko `fres` estimate and one Newton step. The joint matrix
differed by ulps, the ECB built from joint world positions followed, and the first
compared field to differ was a wall-push position 375 ticks in. When a rounding
difference sits downstream of joints, run the skeleton diagnostic family
(`validate_case.py diagnose --families skeleton`, probe `dtm-diagnostics-v4`). It
records every joint and the ECB at each joint-sourced ECB load, and the first
joint whose local transform matches but whose matrix differs names the routine.
Then emulate the routine lane by lane, using Dolphin's semantics (the reference is
Dolphin), and keep the captured values as a bit oracle beside the emulation's test.

MWCC inlines one level of a self-recursive function and keeps the inner
recursive call (`ftCo_CalcYScaledKnockback`, into itself and its callers), so
the original still calls the symbol. The numeric audit accepts that expansion as
an alternative explanation only when it reproduces every original count.

MWCC also auto-inlines a non-static function into the later callers in its
unit, and can contract the inlined copies while the out-of-line symbol stays
unfused. Link's hookshot chain normalize `it_802A3C98` is unfused out of line
(Ness's, the Ice Climbers' and Samus's articles call it) but fused, as
`fma(z, z, fma(y, y, x*x))`, in each of the nine hookshot callers it is inlined
into. The audit shows it as extra estimates, fused and fused-double counts in
every caller, matching whole copies of the callee. `whole_units.PATCHES` adds a
`static inline` copy after the definition and redirects the later calls with a
`#define`, so the derive covers the copy in its callers and the out-of-line
symbol keeps its own record.

A site whose operands are loads through a variable index (the arrow's
`lookup_table[8] * rand + lookup_table[0]`, `lookup_table = &table[i]`) is fused
in the original, but the trace cannot pair it ("every site unmatched"). Write
it as an explicit `fmaf` patch.

MWCC also fuses across an inline boundary: `HSD_JObjAddRotationY(j, -k * q)`
compiles to one `fnmsubs` (the product in the argument, the add inside the
inline), which no source expression shows, so the contraction record cannot
reach it. Write the fused form as a unit patch (`ft_800CB6EC`, Kirby's
multi-jump turn: its root yaw drifted two ulps, and a wall push four ticks later
was the first compared field to differ). Allowlisted `debt-fused` entries with
`[1, 0]` are often this.
Estimate tables come from the pinned Dolphin executable: `frsqrte` at file offset
15983472, `fres` at 15983728. The remaining C stand-ins are `PSMTXRotAxisRad`,
`PSVECCrossProduct` and `PSVECDotProduct`.

**Effect list order.** The order of the generator and particle lists decides
which generator or particle each shared draw feeds. Reordering them can leave
the RNG caller stream unchanged for ticks: only the values move, and the
divergence shows when an emission comes early or late. `hsd_8039D9C8` inserts
a generator relative to the cursor the last list walk left (`hsd_804D78F8`).
Rendering also reorders particles: `psDispParticles`' first draw pass of each
link sorts it into display groups (`particleSort`, by kind bits 25..27 and
TexEdge), relinking `hsd_804D0908`. The native runs that sort after each
frame's procs (`native_particle_display_order`). Samus's recording diverged
at tick 396 without it: a Super Missile's explosion, a target's break and her
own jump effects first shared a list then. When an effects-profile RNG
diagnostic shows the same callers in a different arrangement, capture the
`generators` family (`dtm-diagnostics-v5`): it snapshots the generator list,
its cursor and every particle list at entry to each effect pass, with
pointers as list indices, and names the first pass whose lists differ. Its
particle kinds differ in `DispTexture` (0x400), which the native texture stub
never sets and only drawing reads; compare the other fields.

## 9. Missing code

**Symptom.** An unsupported path: a trap on an unresolved symbol, or an explicit
`native_fail` at a subsystem boundary.

**Fix.** Port the whole original translation unit, adding 64-bit host patches to
`whole_units.PATCHES` with a reason. Place common engine units in the shared
`UNITS` sections, not under one fighter. Extract single functions only where the
unit cannot compile whole yet, and record why.

An article's item unit can call into another fighter's item unit: Ness's
Yo-Yo runs its string on the ItemLink chains in Link's hookshot unit
(`itlinkhookshot.c`, which Sheik's chain also uses). Prefer compiling such a
library unit whole in the shared `UNITS` section. Compiled whole, the
hookshot unit failed the numeric audit in hookshot-only functions that MWCC
inlined the chain helpers into, so the helpers the Yo-Yo calls were a closed
extraction (`definitions.ITEM_LINK_HELPERS`; Samus's Grapple Beam adds four,
`GRAPPLE_LINK_HELPERS`). Link's port compiles the unit whole as his hookshot's
item unit, after fixing those inlined sites (§8). A unit compiled whole removes
extractions from it: `whole_units.py` for shared units, and `build_tick.py`
for an article's item unit, so the extraction lists stay as a record of what
each article needs. Run the numeric audit before choosing: a unit that
compiles is not necessarily one that passes.

An extraction carries its unit's prototypes for functions another unit
defines (`ftnana.c` calls `ftNn_Init_801232A4` in `ftnanaspecialhi.c`, declared
only at the top of `ftnana.c`); list a static helper before its callers.

An extraction list can name a unit's data and types as well as functions: an
initialized or tentative definition, or a `typedef struct ... Name;`, in source
order before their users (Kirby's copy tables and `ft_80459B88` in
`ftkirby.c`). The fighter's string units (`*strings.c`, or the unit defining
`ft<code>_Init_DatFilename`, Kirby's `ftkirbydata.c`) are emitted by the shared
build, so never compile them whole; extract their other tables, and the
extraction declares the strings they name.

A unit compiled whole must also link in the sanitized build, which keeps every
function (the optimized build garbage-collects sections). `grmaterial.c`'s
material-class rendering needs display data symbols (`hsdMObj`, `tobj_*`), so
only its joint and stage-object helpers are extracted; `granime.c` and
`itzako.c` compile whole. When a whole unit replaces a native stand-in (the
course's one-command `grAnime_801C752C`), delete the stand-in.

Small scene services an article reaches for the first time (the PK Thunder
ball's `Stage_80225194` stage-kind read and `Camera_800290D4` camera-subject
release; the course's `Ground_801C3FA4`) show as "unsupported scene service".
Add them to the matching extraction list in `build_skeleton.py` beside their
siblings.

**Preflight flag:** "article item units call into ...", from the item units of
the articles the fighter's OnLoad registers by kind name.

Bonus-statistic writers (`pl_8003*`/`pl_8004*` that only update the stale-move
extension table or bonus flags read by `plbonus.c`) become documented no-ops in
`build_tick.py`, beside the existing ones. Check every field the callee writes
for readers outside `plbonuslib.c`/`plbonus.c` first; the stale-move extension's
`xCA0`..`xCB0` share names with unrelated `Item` fields.

The frontier's presence check reads symbols plus DWARF inline records, so a
static helper GCC inlined everywhere counts as present. A kind table that only
`ftdemo.c` reads is demo-excluded whatever its name (`ftData_803C24EC`).

## 10. Evidence pipeline errors

The reference is right and the tooling is wrong. Check this before doubting a
recording:

- **Completion time.** The result screen shows `(u8)(99.0f * subframes / 59.0f)`
  centiseconds (`gm_1601.c`), not `subframes * 100 / 60`. `dtm_reference.py`
  uses the original formula.
- **Request location.** The capture runners read the request from
  `local/phase3/<CaseName>/capture-request.json`. Prepare requests there, even
  when the qualified case goes to `local/phase5/`.
- **Wrong character in capture.** The random pick depends on the boot seed,
  which shifts with the Dolphin environment: each extra Gecko code delays it.
  Recordings must be made with only the runner's "Boot to Break the Targets"
  code, and `inject_clock.py` writes a clock that selects one character for
  every startup offset from 0 to 261. A recording made otherwise can select
  another character (dr-mario20_20 replayed as Roy) or diverge wherever
  gameplay depends on RNG outcomes. `recording.py` rejects offset-sensitive
  clocks.
- **Stale objects.** The native object cache records each object's included
  headers. A host header override added after an object was cached shadows the
  original header that object recorded, so the recorded inputs alone still
  verify. The cache key includes every generated include tree
  (`iteration_cache.compiler_cache`). A crash that comes and goes between cold
  starts (ASLR changes a misread pointer's low bits) is a sign of a misread
  layout.
- **ENOMEM reading `local/` (WSL host only).** There `local/` is the Windows
  checkout, which WSL mounts over 9p (`/mnt/c`, `msize=65536`). Each 9p read
  takes a contiguous 64 KiB kernel buffer (an order-4 `GFP_NOFS` allocation).
  After a build has filled the page cache, that allocation can fail with
  gigabytes free, and the read returns `OSError: [Errno 12] Cannot allocate
  memory`; `dmesg` shows `page allocation failure: order:4` under
  `p9_client_read`. The test that read a reference fails, not the native code.
  Run the gate with `--jobs 8`, and on an ENOMEM traceback in a file read
  rerun the same build with `--skip-build` rather than treating it as a
  regression.
- **Rejected imports.** A rejected import leaves an output directory holding only
  `rejection.json`. Import into a fresh directory, and never delete under
  `local/` without asking the user (renaming your own fresh output is fine).
- **Reused item storage in victim lists.** "ambiguous active primary Item
  victim generation" is the observation refusing to guess, not a gameplay
  divergence. `HSD_ObjAlloc`'s free list hands a freed item's storage to the
  next item, and a hitbox's victim entries are raw pointers, so an entry for a
  destroyed target can match the next item, exactly as in the original. The
  observation binds each owner's victim entries to the generation its hit
  struck (`course_target.inc` `bind_victim`) and names victims by that binding;
  it still stops on an active entry no observed hit bound.
- **Forms selected by a held button.** Sheik is Zelda's selection with A held
  through stage load (`fn_8016D8AC`). Her recordings extend `sheik_boot.dtm`
  (`marth_boot.dtm` with the selection A held), whose prefix runs through the A
  release, and storage maps the Zelda clock to her (`recording.HELD_A_FORMS`).
  The capture checks the swapped character kind (19) and her course (Zelda's).

## 11. Archive records read raw through host structs

**Symptom.** A crash, a misaligned-access report under the sanitizer, or an
out-of-range RNG draw, in a move no recording has reached yet.

**Cause.** The decoder installs every relocated ftData/PlCo slot as a raw
pointer into the big-endian archive body, and typed decoding happens per
record. A record nothing reached yet is still raw, so the first original
reader sees GameCube bytes through a 64-bit host struct. Found this way: the
FtSFX voice tables (`HSD_Randi(num)` draws shared RNG), the smash-charge and
grab-mash shake tables, the shield pose joint tree, the PlCo item throw table
(`Fighter_804D6550`, velocity and angle per throw state; the first thrown item
produced a 2^50 trig argument) and the swing speed table (`Fighter_804D654C`,
first read by a Beam Sword swing).

Sub-word scalars inside a converted attribute block are a related case: the
block is converted one big-endian word at a time, which reverses a `u8` or
`u16` within its word (`ReflectDesc.x20_behavior` in Mario's and Falco's
attributes, the Beam Sword's afterimage bytes). `attribute_layout.layout`
lists those fields and `native_restore_subwords` copies them back from the
archive bytes, for fighter special attributes and generic articles alike.
Attribute fields the decomp types as pointers but the archive holds as
integers (the Beam Sword's `UNK_T x0..x8`) are retyped in
`build_host_headers.HEADERS`; `attribute_layout` reads the host overrides.

A related layout case: original code that indexes past one DOL global into the
next (`efLib_AnimQueue[16 + i]` is `efLib_ParamTable[i]`). Name the object the
address really is, with an asserted rewrite, instead of relying on host global
placement.

**Fix.** Decode the record into typed host storage in `scene_plco.c`, with
bounds and finiteness checks, then point the slot at it.

**How to find them early.** Run `scripts/smoke.py` on a sanitized build before
the first reference: it exercises the whole moveset natively.

An object can be read through another object's struct: `it_802A2428` reads
an item's owner as an `Item` for its scale, and the Grapple Beam's owner is a
fighter, whose GameCube `+0x38` (Item `scl`) is `x34_scale.y`. On the host the
read landed on `facing_dir`, so the beam's scale became -1 when Samus faced
left (`whole_units.PATCHES`, `itlinkhookshot.c`).

## 12. Decomp matching hacks that misbehave on the host

**Symptom.** A sanitizer report inside a matched original unit, in a move no
recording has reached yet; the optimized build may silently corrupt a
neighbouring local instead.

**Cause.** Source written to match the original's code generation can depend on
the GameCube's memory or stack layout:
- Stack-padding statements such as `GET_FIGHTER(0);` read `user_data` through a
  null GObj and discard the result (`ftCo_800C18A8`, the wall-bounce effect).
  The GameCube reads low memory harmlessly; the host faults.
- A store aimed before a local array at a neighbouring stack slot
  (`sqrtf_store(x, sqrt_tmp - 4)` in `mpLib_80056C54`, reached by Donkey Kong's
  Hand Slap; `lbColl_800077A0`). On the GameCube that slot is dead scratch; on
  the host the write lands outside the array.
- A padded struct standing in for a record that holds a pointer: `lb_00F9.c`'s
  `lb_Collider` (`pad_00[0x0C]`, radius, `pad_10[0x08]`, position) is the
  fighter `Fighter_x1670_t` and item `xB6C_t` collider record, whose
  `HSD_JObj*` moves the position and the stride on the host.
- A padded layout struct cast over a data table to read the next definition at
  its GameCube offset (`ftKb_Init_803CB490_layout`: Kirby's Stone reads
  `ftKb_Init_803CB4EC.vec` 0x74 past a `bool` table).
- A store past a scalar local (`*(&y + 6)` in the hookshot's
  `it_802A4BFC_sqrtf_offset`, reached by Link's grab). The volatile store and
  reload only round to `f32`; store to the local itself.
- A scalar view over a table at an offset: the stuck arrow's wobble
  (`itLinkarrow_UnkMotion4_Anim`) reads `it_803F6A84` as
  `((f32*) &it_803F6A28 + i)[23]`, 0x5C past the arrow's 0x50-byte state table.
  The host table holds pointers, so the read lands inside it and is usually a
  NaN. Nothing faults: the NaN surfaced as the trig trap when Young Link's
  course flippers built the stuck arrow's hurtbox matrix. Index the neighbouring
  definition directly.
- The attribute block read through a `Fighter*`: Link's aerial spin attack
  passes `fp->facing_dir1`, where `fp` is `dat_attrs`, as its landing lag
  (GameCube Fighter +0x30, `ftLk_DatAttrs` x30). On the host it read a
  different field, and the landing animation ran about 48 times too fast. Read the field
  through the attribute struct.

**Fix.** `whole_units.apply_patches` removes `GET_FIGHTER(0|NULL);` statements
from every whole unit. The other cases are `whole_units.PATCHES` entries: point
the store into the array, declare the padded struct's real fields, and point a
layout cast at the field it reads. A changed
body needs its contraction digest refreshed (the digest is of the preprocessed
definition).

**Preflight flag:** "store before a local array", "store past a local" and
"scalar view over a table at an offset", over the fighter's units, every shared
whole unit and the item units that branch on the fighter's item kinds, as compiled; "padded layout cast
over a data table" and "attribute block read as a Fighter" over the fighter's
units.

A source can also be inconsistent in a way MWCC accepts and the host compiler
rejects: `grtzelda.c` declared `grTZelda_OnDemoInit(bool)` and defined it with
`int`, which is one type under MWCC. Make the declaration agree with the
definition (and with `StageData`) in the source; the generated code does not
change.

## 13. Course assumptions that held for earlier courses

**Symptom.** A native guard in `course.c`, `item.c` or the observation code
fails before or soon after the first tick, before any fighter-specific code.

**Cause.** Each fighter brings its own course, and native guards encoded what
the earlier courses happened to do. Luigi's course broke three:
- **Animated targets.** Every target rides an animated joint. `itMato` samples
  the joint during item physics, and the map animates later in the frame, so at
  emit time a target's position trails its parent. Observations check the parent
  identity only; the reference checks the sampled position.
- **Collision joints bound by several map objects.** Objects 1 and 2 both bind
  collision joint 0. `Ground_InitTargetStage` creates objects 0..2 in order and
  each `Ground_InitMapColl` rebinds, so the last binding wins.
- **Course items.** `Ground_801C42AC` spawns stage-fixed flippers at semantic
  slots 0xFC..0x103 (Luigi, Bowser). Flippers are in `definitions.COMMON_ITEMS`.
  The build compiles `itflipper.c` whole and generates `it_803F1418`/`it_803F14C4`
  with only the common items' rows. `item.c`'s general-item boundary admits those
  kinds. `item_native.c` converts their ItCo Articles with the generic converter
  and decodes the item colour table from the whole ItCo body, which integrated
  packages carry. Their hits on the fighter reach `ftColl_80078998` and the item
  stale-move table.

The Ice Climbers' course broke more:
- **Stage-object items.** Map object 2's OnInit makes each of 40 breakable ice
  blocks an item through `it_802E6AEC` (`ityaku.c`): kind `It_PKind_Random`, the
  last character-range kind, whose Article is ItCo.dat's RandomPokemon entry with
  `ALDYakuAll`'s states. They are `definitions.STAGE_ITEMS`: the build emits their
  `it_803F3100` logic rows and compiles their unit whole, a dedicated spawn hook
  admits only ownerless pre-fighter course spawns, and the damage observer accepts
  them. A hit runs the course callback, which hides the joint (disabling its
  collision lines) and destroys the item.
- **Creation serials.** The blocks are created first, so the targets carry
  serials 40..49. Observations record each target's serial at creation instead
  of assuming serial = slot index.

Young Link's course has flippers too, and they hit his articles: an arrow
stuck in a wall builds its hurtbox matrix for the flipper's hit check, which
runs code no flipper-free course reaches (§12). A clone's shared article code
can still break on the clone's course.

Zelda's course has zero-length collision lines. The original `mpLibLoad`
prunes them (`mpPruneEmptyLines`), and integrated courses run it on the packaged
geometry, so `prepare_stage` rejects them only for the legacy Pichu runtime.

Game & Watch's course puts the spawn point within 10 units of floor, so the spawn
floor query (`ft_80082A68`) hits: `Fighter_Spawn` grounds him
(`ftCommon_8007D6A4`), and `ftCommon_8007D92C` enters Wait instead of Fall. The
native startup checks had pinned the airborne branch and a staged Fall entry;
they now follow whichever branch the original takes (`scene_plco.c`
`initial_Wait`), and the grounded Wait runs the general motion paths. His OnLoad
also sets `x34_scale.z` to his width, which `Fighter_UpdateModelScale`,
`Fighter_UnkApplyTransformation_8006C0F0` and the hurtbox checks read; the spawn
checks compare against the value OnLoad leaves rather than 1.

**Fix.** Read the original order of operations and encode it rather than the
earlier course's shape. Read the course's semantic slots
(`manifests/course-assets.json`: target, flipper, spawn and camera slots) and
its `StageData` and stage callbacks before the first run. The preflight reports
flipper slots.

## 14. Held, thrown and caught articles

**Symptom.** Traps or guards in item terrain collision, throw states, the Wait
selector or player bonus helpers once a fighter holds its own article (Peach's
turnips).

**Cause.** Earlier articles were projectiles that never entered a hand. Holding
an article runs the shared pickup, hold and throw code (`ftpickupitem.c`,
`ftCo_ItemThrow.c`, `item.c`), throwing reads the PlCo item throw table, a thrown
article collides with terrain (`itgroundcoll.c`, compiled whole) and spawns the
terrain-hit effect (`itmaplib.c` -> `it_80278800`, effect 0x405), and a throw
copies the player's stale-move id into the thrower (`pl_8003E978`). A rebounding
turnip can be caught again in mid air (`pl_8003E854`). The terrain result is a bit
mask kept in MWCC-int bools (§2).

**Fix.** Compile the shared item units whole and type the tables they read. A
fighter article spawn that can produce a general item (Peach's down special
pulls a Bob-omb, Mr. Saturn or Beam Sword at 1 in 128) registers those items in
`definitions.COMMON_ITEMS` with `native_pulled_item_spawn`; the Beam Sword's
swing states stay open in `state-reachability.json`.

**Native coverage.** `smoke.py`'s per-fighter branches throw the held article in
each direction and in the air, and crouch while holding it. The course controller
has no Z, so there is no drop branch. Pulls of the general items need the shared
RNG at a particular value, and sweeping the pull tick reaches too few states (one
LCG stream, a few hundred positions). Their branches instead carry an initial
seed, computed by stepping the LCG to the pull's draw (the 14th from a cold start)
until `HSD_Randi(128)` is 0 and the kind draw selects the item. A held Beam
Sword's swings sample its afterimage trail, a display-only path the native now
runs for item trails.

## 15. Sub-fighters created beside the selected fighter

**Symptom.** A scene request for another fighter's archive ("unsupported scene
character archive request") at tick 0, or a shared-RNG mismatch from the first
tick.

**Cause.** `Player_80031AD0` creates the second kind of the selection's
`ftMapping_list` row (`player.c`) after the selected fighter. For Zelda that is
Sheik (and for Sheik, Zelda), created with `has_transformation`, so `Fighter_Create` puts her to sleep
(`ftCo_800BFD04`). Every per-frame fighter proc skips a sleeping fighter, but her
creation is a whole fighter spawn: her archive, costume and motion headers load,
her OnLoad registers her articles, a spawn colour reset calls her
`ftData_UnkMotionStates4` hook, and `Fighter_Spawn` draws two shared RNG values
(`ftCo_800A101C`). Leaving her out shifts every later draw. The Ice Climbers do
not hit this: Target Test selects solo Popo, whose row has no second kind.

**Fix.** Register a sub-fighter no selection reaches in `definitions.SUB_FIGHTERS`
(a selectable one, as Zelda and Sheik are for each other, keeps its own
`FIGHTERS` row), give it a
`FIGHTER_RUNTIME` row for the static data creation reads (extract only the kind
hooks creation reaches; its motion states stay traps), and name it as the
selected fighter's `FighterRuntime.sub_fighter`. A sub-fighter registered only
as one keeps raw archive pointers for its articles (`converter` None), since a
sleeping fighter spawns none; a selectable one converts them as when selected. The startup
package then carries its section (`prepare_wait.sub_fighter_section`), and
`scene_plco.c` decodes it into the second `struct scene_fighter`. A
`Fighter_Create` wrapper selects which entry the spawn boundaries check; the
sub-fighter takes the next camera subject, the next spawn number and only the
Sleep entry. The selected fighter's command image is the only one decoded,
because a sleeping fighter enters no motion with a script.
`test_fighter_definitions` checks the sub-fighter against `ftMapping_list`, and
the preflight reports it.

Transformation itself is excluded: its entries are explicit traps
(`EXPECTED_TRAPS` in `smoke.py`). Sheik's port is the mirror image, with
Zelda asleep.

