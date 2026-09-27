# R21 acceptance audit

R21 remains incomplete. This audit separates the task's explicit requirements
from later native-engine, animation and snapshot milestones. Passing one field
projection or more tooling tests does not close the reference-oracle task.

The authoritative requirements are the R21 packet in [tasks.json](tasks.json),
its [state/oracle input](state-and-oracle.md), and [frame contract](frame-contract.md).
The current corpus index is linked from [harness readiness](r21-harness-readiness.md).
This is a working scope audit, not another runtime pass report.

## Explicit R21 steps and acceptance

| Requirement | Current evidence | Disposition |
| --- | --- | --- |
| Separate user directory and pinned settings | Fresh modern runs archive user/work/temp/config, executable/save/movie identities and host diagnostics | Proven for accepted runs |
| Sequence/commit record, missing-publication detection | Ring tests supersede the rejected single-slot sampler; writer-on/off/on selected endpoints match | Delivery proven within that build; broad source-writer nonperturbation and original/instrumented equivalence remain partial |
| Raw and conditioned inputs | Original-DOL queue selection and master/copy/game/fighter inputs; consumed route and cardinal HSD matrix/history checks with exact observer/delayed repeats | Cardinal connected-port0 HSD and bounded human Target Test fighter conversion/history proven; digital/hitlag/CPU/diagonal/error and broader input cases remain incomplete |
| Pointer-neutral gameplay records | Versioned views retain exact typed values and explicit exclusions; allocation and remembered-address companions add bounded lifetimes | Selected phase records and hurt/ECB bindings now exist on four ticks; field exclusions and limited fixture coverage still prevent a complete gameplay oracle |
| Repeated and instrumented/uninstrumented comparisons | Exact fresh 0/100 ms repeats; reduced-stop comparison; natural-failure and successful-route endpoint controls; added-observer read/hook comparisons | Bounded comparisons pass; endpoint equality is weaker than complete per-tick nonperturbation, and shared observer work remains |
| Keep supplied modern runtime separate | Modern original-DOL records and source-ring records have separate identities/layouts; no cross-build savestate import | Proven separation; not a claim of cross-runtime equivalence |
| First controllable frame measured | Effective X/KneeBend at 85, JumpF at 88; HUD 124 and timer 125 in the accepted Pichu entry | Proven for that entry/input, with explicit scope |
| Completion offset measured | Successful final target 446, outcome 447, exported frame 322; natural failure has separately measured offsets | Proven for the two named paths |
| Stop on divergence; no throughput/subsystem removal | Earlier lost-publication, timing, active-domain and startup-padding rejections are preserved; later passes have separate contracts | Stop discipline preserved; rejected cases are not silently accepted |

## Remaining reference test matrix

The state/oracle input calls out the following gates. The older narrative
follow-ups in that document are historical checkpoints, not current proof that
all of these pass.

| Gate | Evidence and remaining work |
| --- | --- |
| Neutral repeatability | Three neutral source-ring runs and modern repeated neutral captures exist; scope stays tied to their runtime/schema |
| Initialization | Normal Pichu entry, consumed input and control/timer boundaries are measured; initialization history is retained |
| Input conditioning | [Cardinal matrix](conditioning-validation.md) covers both signs around HSD ADC30/clamp80, C-stick-only values, separate trigger clamp140 and independent layer press/hold/repeat/release. [Fighter conversion](fighter-input-validation.md) adds live dead zones, Target Test C-stick suppression, max triggers and before/after history/edges. Digital overrides, hitlag/CPU paths, cross-tick writers/timers, diagonal math, input errors and other settings remain open |
| Basic movement | [Movement route](movement-route-validation.md) now gives all 446 completed states with ECB/surface and source-bound short/full jump evidence, plus exact control and delayed repeats. [Ground movement](ground-movement-validation.md) adds both direction/speed walks, turns and stops with independent controls and exact delayed repeats. WalkMiddle/WalkFast, Run/RunBrake and eligible-floor Pass remain open |
| Target interactions | Direct hits, target lifetimes, complete target route, one-jolt allocation and a corrected two-jolt/recovery/survival fixture exist. [Direct first-jolt hit](projectile-hit-validation.md) now binds source/victim/damage and retirements with exact repeats. Other projectile/simultaneous target and active reused-address collision cases remain separate |
| Completion/failure | Both result paths have repeats and endpoint controls. Last-target/death precedence is not covered by their separate outcomes |
| RNG diagnostics | Seed values are retained, but complete draw ordering and all RNG consumers are not established by seed snapshots |
| Deeper phase contract | [Selected phase companion](gameplay-phases-validation.md) records103 states on four ticks after PAD/scene/pre-GObj/every occupied priority/completed, with exact observer and delayed repeats. Hurt/JObj ECB bindings pass; [Phase-local hitbox provenance](phase-hit-validation.md) now adds44 active hitboxes and20 insertion-proven victim references. [Full target Items](phase-items-validation.md) adds943 Item/root observations and Fixed ECB/damage/owner values. Other item kinds, branches and wider fixtures remain open |
| Reset/snapshot | Bounded replay/checkpoints and earlier A/B/A results exist. Arbitrary mutable-state closure is not established |

The state/oracle document explicitly keeps the deeper phase contract as an R21
gate. Its selected per-frame fields are a diagnostic trace, not a proven sufficient
snapshot. Full mutable-state serialization, native fidelity and speed claims
must not be substituted for, or accidentally folded into, these reference checks.

## Priority after the selected gameplay phase repeat

1. Extend beyond the proven target Item damage/owner/Fixed ECB phase records.
   The first projectile hit/hurt/lifetime window now passes; extend movement/ECB
   fixtures and broader hitbox/victim windows. Nonzero
   hitlag and enabled alternate ownership remain separate. Keep other ECB variants,
   inactive capsules, arbitrary stage graphs and animation/script cursors explicit.
2. Build the missing movement/ECB fixture comparisons. The
   corrected standing two-jolt fixture supplies births/recovery and survival; the
   separate first-jolt case now supplies direct hit evidence. Neither is native
   collision reproduction.
3. Continue digital L/R/Z, hitlag/CPU/input-error and diagonal cases, cross-tick
   history/timers, RNG draw ordering and broader observer/reset coverage. Preserve
   every first failing trace and all raw differences.

The part-map/interpolation work closes address and topology exclusions. It does
not by itself compare animation transforms. R24 separately asks for decoded-track
and joint-matrix reproduction; R22 asks for native presentation removal and
fidelity; R23 asks for audited native snapshot/worker correctness and matched-workload
performance. Those tasks remain pending and cannot be marked complete from R21
capture-tooling results.

## Input-matrix preparation

The captured `PadLibData` at completed85 in partmaps-01 uses radial stick clamp
type0, shift1, **minimum0**, maximum80 and normalized scale80. ADC type0 has
threshold30 and angle0. Analog L/R use shift1, minimum0, maximum140 and scale140;
analog A/B use shift0, minimum0, maximum255 and scale255. Repeat delay is45 and
interval8. These are captured settings, not a generic controller dead-zone
assumption. In particular, substituting a conventional dead zone15 would test
the wrong HSD configuration.

The pinned `src/sysdolphin/baselib/controller.c` applies radial clamp, directional
ADC, normalization and cross-direction handling before press/release/repeat
history. A useful initial matrix is cardinal main/C-stick values0, ±1, ±29, ±30,
±31, ±79, ±80, ±81 and signed extrema; separate L/R plateaus0,1,139,140,141,255;
and explicit button press, hold through the45/8 repeat boundaries, and release.
The [completed cardinal fixture](conditioning-validation.md) now executes these
values, centering the other stick for C-stick-only cases. Control and fresh
0/100 ms Trace captures match the source-derived HSD model, consumed order and
entire shared packet stream. The separate [fighter conversion fixture](fighter-input-validation.md)
now binds live ordinary thresholds and directly checks conversion/history at
96 before/after stops in each Trace, with exact observer and delayed repeats.
Diagonal math, digital/CPU/hitlag/error paths, cross-tick history writers and
input timers remain separate gaps. Neither converter pass establishes all
actionable states.

Build the matrix from actual consumed queue entries and qualify a fresh delayed
repeat plus shared-field observer control. Do not transplant a universal
two-polls-per-tick schedule from the route or corrected two-jolt suffix.
