# Divergence causes and where to fix them

Each entry is a failure class an earlier port hit, how it showed up, and the
fix that put it right for every fighter. When a new failure fits none of these,
add it here after fixing it.

## Contents

1. Host layout: 64-bit pointers in motion-variable unions
2. Host layout: `_Bool` fields holding integer states
3. Host layout: big-endian integer/bit-field unions
4. Shared guards that encode one fighter's values
5. Asset layouts the converters had not seen
6. Display-only data rejected as unsupported
7. Family code compiled twice
8. Numerics
9. Missing code
10. Evidence pipeline errors (the reference is right, the tooling is wrong)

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

**Preflight flag:** "pointer inside a motion-variable union", "several
motion-variable structs in one unit".

## 2. `_Bool` fields holding integer states

**Symptom.** A comparison such as `== 3` never succeeds, so a state never
changes.

**Cause.** MWCC's `bool` is a 4-byte `int`. The host build uses `<stdbool.h>`,
so storing 3 into a `bool` field stores 1. Example: Pikachu's Thunder-destroyed
state.

**Fix.** Redeclare the field as `s32` through `build_host_headers.HEADERS`.
Never use `whole_units.PATCHES` to redirect a write into a field of another type.

**Preflight flag:** "integer state stored in a motion variable".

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
- The Thunder guard named `It_Kind_Pichu_Thunder`.

**Fix.** Rewrite the check as the invariant the original code guarantees for
every kind. Derive accepted values from `definitions.py`, `ftdata.c` rows or the
asset itself, never from a list of fighter names. Keep the guard: it should still
catch corruption. If you rename a failure message, update every test that
expects it (`test_scene.py` pins several).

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

**Preflight flag:** "unexpected null root slots" and "exceeds native limit".
The preflight also prints the Wait choices and visibility groups. Limits it
already knows to be exceeded:
- More than 3 idle Wait motions: Zelda, Peach.
- Multi-variant visibility groups against 1: Bowser, Game & Watch, Kirby, Link,
  Marth, Peach, Roy, Samus, Yoshi, Young Link.
- ftData slot 10 present (Kirby, Ness, Jigglypuff), against `prepare_wait.py`'s
  relocation-set check.
- Null article tables: Captain Falcon, Ganondorf, Marth, Roy, Donkey Kong.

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

## 7. Family code compiled twice

**Symptom.** Duplicate symbols at link time, or a builder running twice.

**Cause.** Family members (Pikachu/Pichu, Mario/Dr. Mario, Fox/Falco,
Link/Young Link, Falcon/Ganondorf, Marth/Roy) share kind units, item units and
builders.

**Fix.** List shared units, articles' `item_source` and builders in every
member's registration. The build deduplicates them:
- `whole_units.UNITS`, `build_tick` builders and `build_skeleton` fighter
  functions through `dict.fromkeys`;
- `build_projectile` by item source.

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

## 9. Missing code

**Symptom.** An unsupported path: a trap on an unresolved symbol, or an explicit
`native_fail` at a subsystem boundary.

**Fix.** Port the whole original translation unit, adding 64-bit host patches to
`whole_units.PATCHES` with a reason. Place common engine units in the shared
`UNITS` sections, not under one fighter. Extract single functions only where the
unit cannot compile whole yet, and record why.

## 10. Evidence pipeline errors

The reference is right and the tooling is wrong. Check this before doubting a
recording:

- **Completion time.** The result screen shows `(u8)(99.0f * subframes / 59.0f)`
  centiseconds (`gm_1601.c`), not `subframes * 100 / 60`. `dtm_reference.py`
  uses the original formula.
- **Request location.** The capture runners read the request from
  `local/phase3/<CaseName>/capture-request.json`. Prepare requests there, even
  when the qualified case goes to `local/phase5/`.
- **Rejected imports.** A rejected import leaves an output directory holding only
  `rejection.json`. Import into a fresh directory, and never delete under
  `local/` without asking the user (renaming your own fresh output is fine).
