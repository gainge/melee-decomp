# R21 remaining reference-field inventory

This is a working source/capture inventory, not a new runtime qualification.
Use [the V22 corpus](experiments/reference-traces-v22.json) and
[the harness readiness gates](r21-harness-readiness.md) for accepted scope.
The latest victim-reuse companion resolves remembered insertion identity and
address equality in its separate allocation window; it does not replace the full-route V7.

## Selected phase-state companion

[Phase validation](gameplay-phases-validation.md) adds primary/stage JObj stored
transforms and matrices, fighter CollData/ECB history/surfaces, hurt capsules and
other raw fighter ranges at 103 states per arm. The partial view binds all declared
hurt bones and the JObj ECBSource variant to the 46 primary joints. Its unused
hurt entry, None/Fixed ECB variants, phase-local hitbox/victim references and full
item damage/hitlag/owner fields remain outside that view. Existing interpolation
joint transforms and animation-object state remain uncaptured. This is a separate
bounded companion, not a retroactive expansion of V7's compared fields.

## Owner/flag field qualification

Pinned source uses the anonymous union at `HitCapsule +0x134` in different
containing fields:

| Containing field | Source use | Next qualification |
| --- | --- | --- |
| `Fighter.x914[4]`, the primary captured hitboxes | `ftAction_8007121C` writes `hit_grabbed_victim_only`; `ftColl` reads that flag while iterating `x914` | [V6](hit-flag-validation.md) compares the binary-proven flag bit in 45 active fields; residual/inactive bits stay unqualified |
| `Fighter.x1064_thrownHitbox` | `ftAction` checks `.owner`; `ftColl` reads and assigns the grabber GObj | Separate capture and live/retired GObj binding; the primary-hitbox read does not include this object |

The discriminator here is the containing field and its source use, not whether
the raw word resembles an address. Pinned `ft/types.h` lines 1310–1312 keep the
primary, auxiliary and thrown hitboxes separate. `ftaction.c` lines 303–353
select a primary hitbox and write the flag. `ftcoll.c` lines 1724–1744 iterate
primary hitboxes and read it; lines 3395 and 3408–3409 assign/clear the thrown
hitbox's owner. `lb/types.h` lines 81–84 define the union.

Inspection of accepted `allocation-02` geometry finds these words at +0x134:
hitbox 0 `00000000`, hitbox 1 `514a4a4a`, hitbox 2 `00000000`, hitbox 3 `4a6c51c4`.
The same values appear in `invocation-01`. Hitboxes 0 and 1 each have 11 active
observations; 2 and 3 remain disabled. This is capture evidence of retained
bytes, not proof that every bit is initialized or semantically read. Preserve
all raw bytes; do not promote the whole union word to a pointer or flag value.

[The V6 result](hit-flag-validation.md) now binds these source accesses to the
original byte loads, rotate/mask/insert and byte store. It compares mask 80000000
for active primary hitboxes, recovers V5 exactly, matches both repeats and passes
flag-change/residual controls. Residual mask 7fffffff, disabled words and thrown
ownership remain separate. The flag-set path has synthetic controls only.

## Remaining exclusions by kind

Counts below come from the accepted V5 report, per arm. They are occurrences,
not distinct pointers or proof that every excluded value affects gameplay.

| V5 exclusion | Occurrences | Current status / evidence needed |
| --- | ---: | --- |
| Primary/capsule owner-or-flag word | 411 | V6 types 45 active flag bits; 366 disabled words and all residual bits remain excluded |
| Interpolation joint | 4,462 | V7 resolves the 46-node observed graph and roots; transforms/animation objects remain uncaptured |
| Part mapping | 194 | V7 resolves two original-asset slices and descriptor relocation; whole-asset write audit remains separate |
| Disabled hitbox joint | 366 | May be uninitialized or retired; needs initialization/lifetime provenance |
| Victims outside proven windows | 8,200 | New reuse companion covers its own 154–240 window; full-route coverage still separate |
| Process pointers outside scheduler snapshots | 1,402 | Bounded membership/dispatch evidence exists; broader event/window coverage remains open |
| GObj +0x34 | 1,402 | Constructor leaves it untouched; preserve earlier padding rejection and unqualified storage |
| Scheduler owner fields | 1,615 | Several fields share this exclusion; inventory GX/object/userdata references separately |
| Scheduler initialization functions | 4 | Function-table and asset binding not captured |
| Unused hurt joint | 912 | Outside the retained active hurt-capsule count; no active binding inferred |

Scratch registers, inactive delayed-action arguments, packet offsets, and
unrelated lifecycle capsules have separate exclusions. Packet offsets are
provenance rather than gameplay; do not treat every exclusion as a missing
semantic pointer. Conversely, resolving this inventory alone would not prove
complete mutable state or full uninstrumented equivalence. Those remain R21 gates.

## Source identity

All source interpretation above uses commit
`800752fd81d8d6765fc2dc48584e3ded7f353289`, read with `git show`.

```json
{
  "src/melee/lb/types.h": "156c7b4a597db5913674322f54cbe584f0fdb80c21be93c89e579068282c317a",
  "src/melee/ft/types.h": "22f1b70ff7d0d8894cebad888baca66c4e9026b66ea6032bebc2b8f705aaccab",
  "src/melee/ft/ftaction.c": "386bcce423905e980a3497be2e71eebd8659a337371b253b36e6670d24c589b0",
  "src/melee/ft/ftcoll.c": "67ba1daccefe06d54015dedc5a55e6d6a2a263351f402c0cbde561ea4bfe636c"
}
```

The [phase-local hitbox companion](phase-hit-validation.md) now binds44 active
hitbox observations and20 insertion-proven victim references (2 live/18 retired)
across all103 selected states. Full target Item/root-joint validation now passes in the separate companion below.

The [full target Item companion](phase-items-validation.md) now adds 943 full
Item/root-joint observations at 103 states per arm. Removing 4,715 added
exchanges recovers the entire accepted phase stream and all old fields; fresh
0/100 ms streams, typed values and prior hitbox provenance match exactly.
The observed Fixed ECB, damage and owner fields remain bounded to target kind209.
Other ECB variants, nonzero hitlag, enabled alternate ownership and projectile
hitboxes require separate fixtures. All 318 tests pass; V19 preserves 32 reports
and 2,117 overlapping evidence hashes. R21 remains in progress.

The [direct projectile-hit companion](projectile-hit-validation.md) now binds
jolt kind 91 / serial 10, hitbox 0, to target slot 199 / serial 0, hurt capsule 0,
at tick 150. It records damage 10 and retirement of the target followed by the
jolt. Full control recovery and exact 0/100 ms repeats pass. All 329 tests pass;
V20 preserves 33 reports and 2,213 overlapping evidence hashes. Movement/ECB,
broader input/RNG, observer and reset coverage remain open.

The [movement route companion](movement-route-validation.md) now records movement,
ECB history and collision surfaces at all 446 completed route ticks. Full jumps
at 188/270 and a short hop at 399 bind to live flags and attributes. Complete
control recovery and exact 0/100 ms repeats pass. All 345 tests pass; V21 preserves
34 reports and 2,310 overlapping evidence hashes. Walking/stopping and an
eligible-floor Pass fixture remain open, along with broader input/RNG/observer/reset
coverage. R21 remains in progress.

The [ground movement fixtures](ground-movement-validation.md) now qualify walking
in both directions at two stick magnitudes, completed turns, acceleration and
neutral stops on the moving floor. Each variant passes independent Control
recovery and exact fresh 0/100 ms movement/ECB repeats through tick 160.
The first fixture's missing-walk rejection remains preserved. All 356 tests pass;
V22 preserves 35 reports and 2,507 overlapping evidence hashes. WalkMiddle/
WalkFast, Run/RunBrake,
eligible-floor Pass and broader input/RNG/observer/reset gates remain open.
R21 remains in progress.
