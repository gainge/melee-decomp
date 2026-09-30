# Deterministic state and differential oracle

> Historical design and evidence. The [current MVP scope](native-plan.md#scope)
> is unpaused human fighter gameplay and physics. Pause, CPU AI, general item behavior
> and presentation fidelity below create no implementation or acceptance requirements.

Source baseline: `800752fd81d8d6765fc2dc48584e3ded7f353289`. Source observations are not runtime validation. This document specifies experiments and interfaces for an eventual harness; it does not claim a working standalone simulator or complete reference oracle. The ring adapter now has bounded runtime validation, detailed below.

## Correctness target and reference contract

The proposed correctness target is identical gameplay transitions and results for identical valid raw controller inputs, initialized mode/character/stage, executable/assets, and RNG state. Start with exact integer/bitfield and float-bit comparison of gameplay state. A numeric tolerance may be reported as a diagnostic, but must not silently turn a divergent collision or route into a passing test.

Use an original matching executable in a pinned reference runtime as the initial oracle, permitting Dolphin for validation while keeping it outside the intended search-worker runtime. Record the reference revision and CPU backend/settings; reference-repeatability must pass before interpreting host/reference differences. Hardware comparison is a later escalation if reference-runtime behavior is disputed. The isolated Lua backend has since produced repeatable neutral polling in R21L; a coherent completed-tick oracle and hardware capture remain unestablished.

Pin each fixture to source commit, executable hash, asset hashes, game revision, character/stage IDs, costume, full rule configuration, debug level, controller mapping, initial RNG state and input stream. Preserve initialization inputs: VS player setup can inspect held A for Zelda/Sheik selection (`src/melee/gm/gmvs.c:1582`). A label such as “Mario, neutral start” is insufficient to reproduce every engine state.

Frame nomenclature must remain explicit: raw sample index, scene tick count, eligible gameplay tick count, render count, match frame count, and timer seconds/subframes. They are distinct (`src/melee/gm/gmscene.c:271`; `src/melee/gm/gmvs.c:1240`). See [frame-contract.md](frame-contract.md) for sequencing and completion semantics.

## State inventory and isolation risks

The following is a minimum audit inventory, not a proven sufficient serialized state set. “Candidate immutable” requires a write audit before sharing between workers.

| Domain | Observed source anchor | Snapshot/reset requirement |
|---|---|---|
| Scene and match | `src/melee/gm/gmscene.c:26`; `src/melee/gm/types.h:1252` | Counters, timing eligibility, process masks, pause flags, scene state, rule callbacks, result and stock/player state; do not restore only match timer. |
| Controller pipeline | `src/sysdolphin/baselib/controller.c:351`; `:470`; `:509`; `src/melee/gm/gm_1A36.c:106` | Raw queue position/content, master/game/copy history, normalization settings, repeats, controller map, disconnect/error flags. |
| Fighter | `src/melee/ft/types.h:1127`; `src/melee/ft/fighter.c:1777` | Full dynamic fighter state, motion/input/physics/collision callbacks, input history and counters, damage/hitlag, movement, action variables, attack state, owned items and subfighters. |
| Fighter pose/animation | `src/melee/ft/fighter.c:933`; `:2477`; `src/melee/ft/ftcoll.c:3232` | Animation/script cursors, interpolation state, skeleton joints and matrices, capsule bindings and cached positions. Rendering removal does not justify discarding these. |
| Stage and map | `src/melee/gr/types.h:59`; `src/melee/gr/ground.c:2446`; `src/melee/mp/mpcoll.c` | Stage flags/counts, dynamic stage objects, joints, collision transformations, fighter ECB/history, platform/ledge and floor-skip state. |
| Items/projectiles | `src/melee/it/types.h:213`; `src/melee/it/item.c:954`; `src/melee/it/kinds/itmato.c:45` | Object lifecycle, state/animation, owner/victim references, hitlag and damage accumulators, target joint attachment, per-kind variables. |
| Scheduler | `src/sysdolphin/baselib/gobj.c:88`; `src/sysdolphin/baselib/gobjproc.c:10` | GObj/process lists and exact within-priority ordering, masks, flags, visitation marker, creation order and deferred mutation state. |
| Randomness | `src/sysdolphin/baselib/random.c:3` | Both seed storage and redirected `seed_ptr` identity; audit all seed users and other RNG sources before declaring completeness. |
| Resources and allocators | `src/melee/gr/grdatfiles.c:44`; `src/sysdolphin/baselib/gobjproc.c:150` | Live graph topology, allocation IDs/generations and reachable resource bindings; asset data is only candidate immutable until write-audited. |
| Presentation-adjacent services | `src/melee/gm/gmvs.c:2002`; `src/melee/gm/gmscene.c:343` | Audit camera/effects/audio/debug callbacks for gameplay writes, allocations or RNG draws before omitting or replacing them. |

**Observed:** `HSD_Rand` and `HSD_Randf` mutate `*seed_ptr` with the same linear recurrence (`random.c:6`). **Inferred risk:** deleting a nominally visual RNG consumer could alter later gameplay randomness. Whether a specific target course has that coupling is unresolved and must be traced.

**Observed:** targets can follow stage joints (`itmato.c:45`) and fighter map processing writes the skeleton root (`fighter.c:2477`). Hit/hurt geometry binds to joints (`ftcoll.c:3232`). A state checksum of position/velocity alone can match while an attack or ECB is already divergent.

**Proposed initial isolation:** one process per worker with complete deterministic initialization, before claiming multiple independent worlds in one address space. The repository uses process-wide globals for scheduler, controller and stage state; thread-safe multi-world operation is unproven. Snapshot/branching is a separate milestone, not a prerequisite for the first source-port experiment.

Snapshot only at a completed scene-tick boundary when scheduler invocation and deferred mutations are finished. Verify this invariant in the implementation. Mid-callback snapshots are out of the initial contract. Raw memory copying can be used only within an identical address-space model with all mutable reachable memory accounted for; it is not a portable host/reference interchange format.

## Proposed trace interchange

Use versioned JSON Lines initially for debuggability. Large matrix/capsule arrays may later move to a binary sidecar without changing semantic field meanings. This is a research schema proposal, not an existing public API.

- A run header contains fixture provenance and input hash, source/runtime versions, initialization mode, trace schema version and selected phase boundaries.
- Each record contains raw sample index, scene/game/match counters, phase, object stable ID, callback symbol/priority when applicable, and typed field values. Encode floats as hexadecimal IEEE-754 bit patterns plus optional human-readable decimals.
- Identify dynamic objects by creation ordinal and generation within a run. Asset references use asset hash plus symbol/offset; callbacks use source-linked symbol names. Preserve numeric IDs and enum values alongside names. Never compare raw host and PPC pointer values.
- Canonicalize collections by stable object ID for state comparisons, but keep a separate ordered scheduler list. Sorting away invocation order would hide a correctness defect.
- Emit diagnostic events for motion-state changes, spawn/destruction, RNG calls, collision/hit registration, target decrements, stage flags, stock changes, timer updates and scene transitions. Event logging must not itself consume game RNG or perturb engine allocation order.

Capture phase boundaries at minimum: after PAD conditioning, after scene callback, after pre-GObj callback, after each occupied gameplay priority, and end of scene tick. For the first divergent priority, repeat that fixture with per-callback logging. If instrumentation changes reference behavior relative to an uninstrumented replay, fix the instrumentation before using its output as an oracle.

Per-frame comparison fields:

- Rules/mode, scheduler eligibility/mask, timers, outcome, initial/remaining targets and relevant stage flags.
- Every fighter's motion/action frame, position and velocity components, facing, grounded status, jumps, input generations/edges, key counters, damage/hitlag and current collision surfaces.
- ECB vertices/history and active hit/hurt capsule world positions, IDs, enabled state and ownership.
- Every item/projectile/target's kind, state, transform, owner, damage/hitlag and lifecycle; stage dynamic transforms and target binding/position.
- RNG state and draw order; GObj/process list topology and callback identities. Animation/script cursors and joint transforms must be included when resolving geometric divergence.

These selected fields are a diagnostic trace, not evidence of a sufficient snapshot. A complete reset/snapshot proof additionally requires mutable-state coverage and replay tests.

## Test matrix and acceptance gates

| Gate | Bounded experiment | Acceptance |
|---|---|---|
| Reference determinism | Repeat one neutral 600-tick fixture three times from identical initialization | Exact gameplay trace/event equality; explain all omitted nondeterministic diagnostics. |
| Initialization | Capture 240 raw ticks from VS entry with neutral input; repeat with one held input before control begins | Identify countdown/timer/control boundaries and deterministic initial world; preserve meaningful differences. |
| Input conditioning | Press/hold/release; positive/negative raw-axis values around discovered clamp/dead-zone thresholds; analog-trigger edges; C-stick-only | Exact raw-to-game-to-fighter conversion and input edge timing. Threshold values come from pinned settings/assets, not guessed constants. |
| Basic movement | Ground acceleration/stop/turn, short/full jump, aerial drift, landing and platform drop when course allows | Exact state progression and collision surface/ECB agreement for all fixture ticks. |
| Target interactions | A known valid direct hit; projectile hit if selected fighter supports it; two targets struck in one tick if a valid setup exists | Same hit registration, damage callback, destruction order and remaining count. Unavailable setups are explicitly pending. |
| Completion/failure | Known full completion; death; last-target/death boundary where reproducible | Same outcome, target flags, frozen match frame and exported result. Do not infer outcome from zero targets alone. |
| Reset isolation | Run A, reset, run B, reset, run A again | A traces match exactly, including object ordering/RNG; no B contamination. |
| Snapshot branching | Save at completed ticks 30, 60 and 120; resume same suffix twice and compare to uninterrupted run | Exact equality including pending input history, events and object ordering; add snapshot after spawn/target destruction once those fixtures exist. |
| Host/reference fidelity | Replay the accepted fixture corpus in the native candidate | Exact compared gameplay fields and events; every difference localized and dispositioned. No tolerance-based pass for divergent discrete decisions. |

Start with one fighter/stage selected by the stage-complexity audit; these tests do not imply all-character support. Hitlag tests follow baseline correctness for supported attacks. Pause/resume is outside the [current MVP scope](native-plan.md#scope) and creates no acceptance requirement. Snapshot tick choices must fall inside active play; shift them deterministically if a shorter fixture ends earlier and record the actual boundary.

## Next experiments and stop conditions

1. **Trace feasibility spike:** determine reference read/instrumentation hooks at `HSD_GObj_RunProcs`, VS scene callback and item damage callback. Run one neutral fixture and one recorded target hit only. Deliver trace files, hook map, and overhead measurement. Stop claiming trace readiness if symbols/addresses, assets or reproducible initialization are unavailable.
2. **Mutable-state audit:** use source writes and runtime write tracking where available to identify reachable writes during 600 neutral/movement ticks, including presentation callbacks. Deliver a state ownership map; classify each removed service by observed effects. Coverage is evidence for the tested path, not exhaustive proof.
3. **Reset before snapshot:** implement deterministic process initialization in a later harness and run A/B/A. Add snapshots only after reset passes; measure initialization, step and copy costs separately.
4. **First divergence workflow:** compare headers, then counters/input, then scene result, then priority boundaries, then per-callback state. Preserve the shortest failing input prefix and first mismatching field; do not patch physics constants to hide architectural or floating-point mismatches.

No performance target can be substantiated from these sources alone. Benchmark ticks/second, initialization/reset latency, snapshot bytes/copy time, and batch throughput only after the correctness gate for the corresponding corpus passes. A fast divergent rollout is not evidence of useful brute-force capacity.

## Lua adapter qualification before the full oracle

[The supplied Lua resources](lua-reference-review.md) offer a candidate coarse
observation adapter. R21L must establish the relationship between input callbacks,
pad queue slots, scene ticks and completed gameplay before calling samples
frame-end records. Preserve unshifted counters; do not bake the replay helper's
84-tick offset or five-slot assumption into the interchange contract.

Coarse capture may include reachable fighter/item/stage fields and RNG state,
but cannot recover intermediate priority/callback events or RNG draw order from
final values. Keep the deeper phase contract above as an explicit R21 gate. Read
float bits as integers, emit pointer-neutral records, and require exact coverage
labels. Missing analog-trigger/D-pad/raw initialization inputs cannot silently
be treated as neutral or losslessly reconstructed from InputSaver output.

Emulator savestates and Lua control state are separate audit domains. Await
save/load completion, reset or restore replay timing/cursor, pending output,
branch IDs and RNG-helper state, and validate A/B/A plus uninterrupted replay.
Do not assume callbacks from manual loads or Lua VM serialization. Keep InputSaver
and develop-mode frame advance out of the initial normal-mode oracle; each
requires its own perturbation and timing evidence if introduced.

## Executed R21L gate

[R21L qualification](lua-adapter-qualification.md) completed on 2026-09-11 with a
partial decision. Three neutral 600-scene-group projections repeat, and controller,
memory and acknowledged save/load transport work. The last-per-scene selector
mixes completed and next-tick partial state. Earlier observations are not a proven
general boundary either; see [timing analysis](lua-timing-analysis.md). Route,
trace-off/on and broader snapshot tests were deferred at the timing stop gate.
R21 will capture a source-placed preallocated record with sequence/commit marker,
detect missed records and validate nonperturbation before resuming those tests.

## R21 boundary prototype follow-up

[The source-placed prototype](boundary-probe.md) built and delivered 4,502
consecutive records, then rejected one missed publication. R21 remains in
progress: replace single-slot storage with an ordered ring and explicit overflow
detection before gameplay expansion. No gameplay or nonperturbation comparison
passed in this run; the conditional standalone feasibility verdict is unchanged.

## R21 ring iteration

[The ring validation](ring-validation.md) supersedes the single-slot retention
failure: tested records are continuous, three 600-tick neutral branches match,
120-tick jump and A/B/A checks match, and immediate/deferred Lua output agrees.
These are same-build selected-field checks, with the C writer always enabled.
R21 remains in progress. C-writer nonperturbation and unchanged-build comparison
are next, alongside exact input scheduling and target completion. No standalone
simulation fidelity or speedup follows from these results.

## Original-code debugger boundary follow-up

The [modern Dolphin debugger probe](gdb-boundary-validation.md) passes 15
original-DOL startup boundary stops across two fresh processes. This offers
an instruction-placed observation mechanism without relinking the game. It
does not yet qualify Target Test gameplay, exact consumed input or debugger
nonperturbation. Same-runtime original/instrumented comparison remains pending.

## Raw-input follow-up

[The input-consumption probe](gdb-input-validation.md) pairs selected raw queue
entries, conditioned pads and completed ticks. Four fixed-clock connected-neutral
startup runs match recorded state under continue/pause/step/continue controls.
Earlier unfixed-clock/disconnected trials remain capture-only evidence. Active
Target Test and non-neutral input qualification remain open.

## Movie button-edge follow-up

[The button-edge corpus](movie-edge-validation.md) extends startup coverage to
three X press/hold/release cycles, repeated with identical captured state under
added observation pauses. It supports bounded input-conditioning regression
work. Normal Pichu movie navigation remains unqualified after opening/attract
and Classic-route failures; menu-state calibration is the next initialization
gate. No physics, collision or completion parity follows from this corpus.

## Menu calibration follow-up

[Menu-state calibration](menu-calibration.md) resolved the repeated-Start
overshoot and observed normal original-DOL Target Test OnLoad in a configured
JIT trial. This supersedes the earlier menu-navigation blocker, while Pichu
gameplay, restore and interpreter/JIT comparison gates remain open.

## Original-DOL Pichu initialization now observed

[The initial gameplay reference](pichu-initialization.md) supersedes the earlier
CSS initialization blocker: two cold boots produce exactly matching eight-tick
Pichu guest-state captures. The unchanged movie succeeds with a wait long enough
for the measured CSS sequence. Earlier timeouts alone did not demonstrate failed
selection, absent Start input or debugger perturbation; see
[the timing correction](css-calibration.md).

This enables a bounded initial regression corpus. The subsequent
[paired input/state capture](paired-input-validation.md) validates consumed raw
input, all three controller layers and stronger object identity over these eight
ticks. Two cold boots match every sampled field with 0/100 ms observation pauses.
The first neutral tick retains the CSS Start-release history, which a standalone
reset must preserve. Longer observer/cross-core comparisons, timer activation,
non-neutral gameplay and same-runtime restore remain open; R21 and full
simulation fidelity are not complete.

## Executed timer/control follow-up — 2026-09-12

[The transition corpus](transition-validation.md) now measures input-effective
X/KneeBend at completed tick85, JumpF at88, HUD activation at124 and first timer
increment at125 for the tested normal Pichu route. Four neutral240 traces match
all sampled fields; two action160 traces also match under 0/100 ms observation
pauses. These distinct boundaries supersede earlier statements that control and
timer activation were unobserved. First-tick CSS Start history remains preserved.
[Stable-path qualification](stable-dolphin-runtime.md) supplies the reusable
runtime setup; full observer, restore, completion and standalone gates stay open.

## Modern snapshot transport follow-up — 2026-09-12

[The completed100 save/load probe](state-transport-validation.md) found a boundary
failure despite unchanged counters: the UI save waits for CPU work, and its GDB
release serializes at `8037e23c` inside the following performance call instead of
`801a4ff0`. Load acknowledgement confirms that saved PC. Three neutral100 preludes
still match accepted fields, but no gameplay suffix was replayed after this gate.
Saved Movie prefixes match; full payload hashes differ and remain unattributed.
Exact phase alignment, pending queue/history restoration and host transport state
must be verified before branching or snapshot closure can be accepted.


## Completed100 replay follow-up — 2026-09-12

[Phase alignment and bounded replay](phase-replay-validation.md) now pass at
completed100: predecessor save plus explicit boundary checks restore PC/registers,
full raw queue, all pad layers, fighter histories and retained gameplay fields.
Two post-save101–140 repeats match an uninterrupted control, including measured
X press126/release136. This supersedes the direct-request phase blocker for this
checkpoint only. A fresh delayed replay boot, held-input/airborne checkpoint and
broader mutable-state/observer/completion coverage remain required.

## Fresh repeat and held/observer follow-up

[Held replay validation](held-replay-validation.md) accepts a fresh100ms repeat of
checkpoint100 and a held-X/JumpF checkpoint130 with both restored suffixes matching
control. It preserves the prior UI-log race rejection and documents the tested
JSONL fix. [Observer validation](observer-validation.md) adds140 equal common-field
rows with one gameplay stop site versus five. These results do not complete
observer, arbitrary snapshot, successful target completion or simulator gates.

## Natural failure and first-target follow-up — 2026-09-12

[Natural-failure validation](terminal-validation.md) measures death/stock at
completed176, outcome during processing177 (raw counters still176 before
increment), frozen/exported match frame52 and later exit counters290. Equal full
results across trace0/100ms and zero-interior-stop arms support this bounded failure
path. [First-target validation](first-target-validation.md) observes callback10→9
at processing150/raw counters149, with two equal paired traces. The linear route
entry prediction is rejected at126 and preserved; successful full-clear timing and
broader observer/state/physics gates remain open.


## Corrected successful route follow-up — 2026-09-12

[The measured poll mapping](poll-mapping-validation.md) and [target geometry](route-geometry-validation.md)
explain the earlier missed static target. A versioned timing intervention now
produces two equal full traces: all ten targets break, the final flag is set during
processing446/raw counters445, outcome6 is stored during processing447/raw
counters446, and the match timer freezes/exports322. Both complete8840-byte result
objects and all retained fields match under fresh0/100ms observation arms. See
[completion validation](route-completion-validation.md) for subsequent observer
controls and exact commands. This supersedes earlier statements that successful
result timing was unobserved; broader state/observer/physics gates remain open.
