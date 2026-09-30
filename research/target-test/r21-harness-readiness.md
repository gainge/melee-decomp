# What R21 currently supports for a headless harness

> Historical assessment/evidence: follow the [native implementation plan](native-plan.md)
> for work sequencing as of 2026-09-27. Unfinished reference gates do not block
> the port; the findings below retain their original revision and scope.
> The [current MVP scope](native-plan.md#scope) is unpaused human fighter gameplay
> and physics; ancillary features below create no implementation or acceptance requirements.

The reference corpus now supplies repeated consumed-input/gameplay traces, measured
natural-failure and successful-completion results, and matching endpoint controls.
It supports a harness fixture reader, input interface, comparison logic and failure
reports. It does not yet qualify a standalone gameplay engine.

[The versioned corpus index](experiments/reference-traces-v22.json) links 35 reports
with their acceptance scopes, immutable hashes and retained rejections.
[The adapter contract](reference-adapter.md) describes capture and reproduction.

| Harness concern | Available evidence | Remaining gate |
| --- | --- | --- |
| Per-tick input | All controller layers; corrected route inputs85–446 match all362 intended entries | Movie polls are not a general tick API; broader input/lag coverage |
| Step boundary | Completed801a4ff0; scene callback precedes processing/counter increment | Broader callback/lag and hitlag coverage for supported gameplay; pause modes are outside the MVP |
| Startup/control clock | Effective X85, HUD124, timer125 on tested entry | Other characters/inputs/entry paths |
| Snapshot/replay | Exact retained checkpoints100/130 and matching suffixes | Full mutable-state ownership, arbitrary resets/branches and cross-core/build parity |
| Failure result | Death/stock176, outcome177, frozen/exported frame52; matching endpoint control | Other failure paths and simultaneous death/last-target precedence |
| Successful result | Ten mapped target callbacks; final target446, outcome447, frozen/exported frame322; two equal full traces and endpoint control | Other routes/characters; full uninstrumented equivalence |
| Silent host output | Neutral240 and two successful full-route repeats with added joint reads match original retained fields/results | Full-route changes are a combined intervention; emulated DSP remains enabled |
| Comparison tooling | Exact packet/field/hash checks, partial V7 view, allocation/victim companions, selected phase/hitbox/full target Item views and all-tick route movement/ECB and ground walk/turn/stop; 356 tests pass | General lifetimes, active reuse collisions, other item/ECB variants, remaining references, scheduler closure and native/reference comparison |

[Completion validation](route-completion-validation.md) records the corrected
route and every target identity. The original failed movie remains preserved;
[poll mapping](poll-mapping-validation.md) and [geometry](route-geometry-validation.md)
explain the missed static target and test the separate timing intervention.

Use measured consumed inputs indexed by gameplay tick for a future `step`
interface. Keep input history in state and preserve integer/float bits. Use the
frozen match frame and outcome for results: successful score322 differs from
later scene exit counters560, just as failure score52 differs from exit counters290.

Raw repeated comparisons retain pointers and padding. The
[partial identity projection](reference-projection-validation.md) now matches both
full-route arms and passes synthetic relocation/mutation controls.
[V2 joint bindings](joint-bindings-validation.md) cover 46 primary joints and all
22 active hitbox joint observations in the retained window.
[V3 item lifetimes](item-lifetimes-validation.md) resolve 14 active and 24 disabled
remembered references to targets 202/208 after their observed frees. This covers
completed154–180 without allocation/reuse. [V4 scheduler graphs](scheduler-validation.md)
cover four completed boundaries and twenty process retirements, preserving the
old full-route oracle in two repeats. A separate startup intervention is rejected
on raw padding and remains preserved. [V5 callback order](invocation-validation.md)
adds three complete passes and delayed target destruction after callback return.
The separate [pause/resume fixture](pause-validation.md) qualifies 420 actual mask
skips and 437 resumed calls with exact Control/Trace comparisons. All 140 masked
process identities resume; scene/match counters continue. Epoch/flag skips, other
delayed actions, general allocator coverage, thrown ownership and uncaptured animation/asset
references remain separate gaps. [Allocation/reuse validation](allocation-validation.md)
now distinguishes three new GObj, twelve process and one item lifetimes at reused
addresses, with exact Control/Trace repeats. [Remembered victim references](victim-reuse-validation.md) now preserve the old
insertion identity and equality with the new occupant independently. Six disabled
references alias the live jolt; active collision behavior across reuse remains open.
[V6](hit-flag-validation.md) adds the original-DOL-proven primary hitbox flag bit
for 45 active fields, all zero. Residual/inactive bits and flag-set runtime behavior
remain unqualified. This is not full mutable-state closure. Endpoint controls remove gameplay-interior debugger stops but retain
navigation and common exit reads, so broader observation parity remains open.

[V7 part maps and interpolation](partmaps-validation.md) now bind the two map
slices to the original archive and compare all 46 interpolation joints at 97
boundaries. [The acceptance audit](r21-acceptance-audit.md) prioritizes unfinished
remaining input cases, selected phase-field gaps and fixture coverage before
broader closure claims.

The corrected [two-jolt fixture](two-jolt-validation.md) removes the post-T3 dash,
produces two specials and simultaneous projectiles, and survives through 300. Its
independent Control and fresh 0/100 ms Trace comparisons pass; the separate
260-generation ledger includes the first jolt retirement.

R21 remains in progress. R22's native gameplay pilot and R24's animation/geometry
closure remain pending. The provisional native pilot is still Captain Falcon;
the Pichu reference fixtures do not change that decision. Presentation removal,
physics/collision fidelity and throughput claims require their own checks.
No simulator code or system firewall configuration was changed in this packet.

The [cardinal HSD fixture](conditioning-validation.md) now qualifies connected
port0 clamp/ADC/normalization and independent master/copy/game button histories
through244, with complete consumed-case order and exact Control/Trace repeats.
The [fighter conversion companion](fighter-input-validation.md) now binds live
ordinary dead zones, the Target Test C-stick gate, trigger combination and
input-history/edges at 96 direct before/after stops. Exact Control/Trace and
0/100 ms repeats pass. Digital/hitlag/CPU/error paths, cross-tick history/timers
and broader input cases remain open. The [selected phase companion](gameplay-phases-validation.md)
now records 103 states after PAD/scene/pre-GObj/every occupied priority/completed
on four ticks, with exact old-stream recovery and fresh delayed equality. Its
partial view binds declared fighter hurt capsules and the JObj ECB variant;
missing item/phase-local references and wider fixture/observer coverage remain open.

The [phase-local hitbox companion](phase-hit-validation.md) now binds44 active
hitbox observations and20 insertion-proven victim references (2 live/18 retired)
across all103 selected states. Full target Item/root-joint validation now passes in the separate companion below.

The [full target Item companion](phase-items-validation.md) now adds 943 full
Item/root-joint observations at 103 states per arm. Removing 4,715 added
exchanges recovers the entire accepted phase stream and all old fields; fresh
0/100 ms streams, typed values and prior hitbox provenance match exactly.
The observed Fixed ECB, damage and owner fields remain bounded to target kind209.
Other ECB variants, nonzero hitlag, enabled alternate ownership and projectile
hitboxes require separate fixtures. At that checkpoint, 318 tests passed; V19 preserves 32 reports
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
