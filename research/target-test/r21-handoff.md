# R21 agent handoff — 2026-09-13

> Historical assessment/evidence: follow the [native implementation plan](native-plan.md)
> for work sequencing as of 2026-09-27. Unfinished reference gates do not block
> the port; the findings below retain their original revision and scope.
> The [current MVP scope](native-plan.md#scope) is unpaused human fighter gameplay
> and physics; ancillary features below create no implementation or acceptance requirements.

## Work paused at user request — 2026-09-13

Pause requested after the V22 ground-movement milestone. Do not start another
R21 investigation or capture until the user resumes work. R21 is unfinished;
its task status remains `in_progress`, which is not an instruction to resume.
No new capture or runner was started during the following source inspection.
All six ground-movement launcher completion records report exit code 0/no error,
and all six result records report `runtime_closed: true`; these were rechecked
when recording this pause. No owned capture is awaiting polling or cleanup.

### Current evidence

- [V22 corpus](experiments/reference-traces-v22.json): 35 reports and 2,507
  overlapping evidence entries; the post-document hash check passed.
- [Ground movement](ground-movement-validation.md): both directions at stick
  magnitudes 32 and 48, completed turns, acceleration, zero-ground-velocity Wait
  recovery and survival through tick 160. Six runs supply independent Controls
  and exact 0/100 ms Trace repeats. Eighteen corruption/value controls pass.
  Both magnitudes select WalkSlow15; higher walking actions are not proven.
- [Successful route movement](movement-route-validation.md): all 446 completed
  states, stored ECB/contact/joint values, full jumps at 188/270 and short hop399.
  The route completes at target446/outcome447/exported frame322.
- [Corrected two-jolt sequence](two-jolt-validation.md): no post-T3 dash; B178
  and B238 start from Wait, produce distinct jolts and recover/survive through300.
  [Direct first-jolt collision](projectile-hit-validation.md) separately binds
  the source, victim, damage and retirement ordering at tick150.
- Earlier input conditioning/conversion, phase records, allocation/lifetimes,
  scheduler/pause and observer comparisons remain in the corpus with their
  explicit limits and preserved rejections.
- Last full tooling suite: 356 tests passed. Final research checks passed for
  14 task packets, 25 normal/26 mapped courses, 587 source anchors and document
  links. `git diff --check` passed. No commits or game-source changes were made
  in this work; preserve the existing worktree and immutable report dependencies.

### Resume point and next steps

1. Re-read [acceptance audit](r21-acceptance-audit.md), the R21 packet in
   [tasks.json](tasks.json), and [Run/RunBrake preparation](run-brake-preparation.md).
   Preserve the full R21 requirements; V22 is a bounded milestone.
2. The latest source inspection identified a useful next capture: live stage
   collision bounds/flags, to qualify a Run/RunBrake runway and a reachable
   eligible floor for Pass. Current observations contain fighter contact data
   and target-slot joints, not the complete live collision map. This capture is
   proposed only: no new runner, movie, registration or capture was created.
3. Prepare and audit a versioned observer on an accepted input fixture. Bind
   every added read, strip it to recover the full independent control, and
   require a fresh delayed repeat before treating the geometry as qualified.
   Then use the measured bounds and action gates for changed-input movement
   fixtures: WalkMiddle/WalkFast, Run/RunBrake and valid platform Pass.
4. Continue the remaining input/history, RNG draw-order, observer/reset and
   phase-coverage gates. Native R22/R24/R23 remain separate and pending.

Source inspection notes for the proposed observer (not a runtime or binary pass):
[mp types](../../src/melee/mp/types.h) and
[map functions](../../src/melee/mp/mplib.c) identify global pointers
`804d64b4` (MapCollData), `804d64b8` (CollVtx), `804d64bc` (CollLine), and
`804d64c0` (CollJoint). CollLine records are 8 bytes and reference 16-byte
MapLine records. `mpLineGetV0Pos`/`mpLineGetV1Pos` resolve endpoint indices into
24-byte CollVtx records and return their `pos` at +8; `mpLineGetFlags` returns
MapLine `lo_flags` at +14. Capture and validate roots, counts, bounds and pointer
associations before projecting values. Authored coordinates/flags and cached
fighter SurfaceData are insufficient substitutes for this live mapping.
Run entry also needs the currently omitted fighter command variables at +0x2200,
relevant live common thresholds, and action-scoped motion variables. These gaps
are recorded in the existing Run/RunBrake preparation.


## Ground walk/turn/stop fixtures — bounded pass (2026-09-13)

The [ground movement fixtures](ground-movement-validation.md) now qualify walking
in both directions at two stick magnitudes, completed turns, acceleration and
neutral stops on the moving floor. Each variant passes independent Control
recovery and exact fresh 0/100 ms movement/ECB repeats through tick 160.
The first fixture's missing-walk rejection remains preserved. All 356 tests pass;
V22 preserves 35 reports and 2,507 overlapping evidence hashes. WalkMiddle/
WalkFast, Run/RunBrake,
eligible-floor Pass and broader input/RNG/observer/reset gates remain open.
R21 remains in progress.

All six captures and stable launchers closed; no R21 capture is live.
Preserve ground-movement-v1/v2 and every accepted or rejected dependency.
The initial diagnostic remains a rejection. The accepted V2 pair uses slow
stick ±32 and faster ±48 in separate 160-tick movies, each with Control/Trace0/
Trace100. Every Trace adds 4960 pairs, 1120 ECB joint
reads and 1600 target-slot joint reads. All controls pass.

Read [Run/RunBrake preparation](run-brake-preparation.md) for the preserved source
requirements and current command-variable observation gap. Next qualify missing
movement cases, starting with Run/RunBrake or a reachable
eligible live platform Pass setup. Live MapLine flags and the input/timer
predicate must establish drop eligibility; movement of a solid floor is not
evidence that it permits Pass. Preserve the corrected standing two-jolt timing
and its survival evidence. Broader input, RNG, observer/reset gates remain open.

## All-tick route movement — bounded pass (2026-09-13)

The [movement route companion](movement-route-validation.md) now records movement,
ECB history and collision surfaces at all 446 completed route ticks. Full jumps
at 188/270 and a short hop at 399 bind to live flags and attributes. Complete
control recovery and exact 0/100 ms repeats pass. All 345 tests pass; V21 preserves
34 reports and 2,310 overlapping evidence hashes. Walking/stopping and an
eligible-floor Pass fixture remain open, along with broader input/RNG/observer/reset
coverage. R21 remains in progress.

Both movement-route-01/02 runtimes and stable launchers closed successfully.
No R21 capture is live. Preserve movement-route-v1 and all accepted dependencies.
The audit accounts for 13,826 added pairs per arm, 3,122 ECB joints and 4,460
target-slot joints, with exact whole-stream/field/value repeats. Nine controls
pass; the previous 33 reports / 2,213 entries remain unchanged.

Ground walking/turning/stopping has since passed the V22 fixtures above.

Platform Pass needs a separately reachable eligible live floor. Authored line 16
has the platform flag; this route only stands on lines 1, 2 and 3. Live MapLine flags can
change. Do not label a down press on an ineligible floor as a Pass test.

## Direct first-jolt hit — bounded pass (2026-09-13)

The [direct projectile-hit companion](projectile-hit-validation.md) now binds
jolt kind 91 / serial 10, hitbox 0, to target slot 199 / serial 0, hurt capsule 0,
at tick 150. It records damage 10 and retirement of the target followed by the
jolt. Full control recovery and exact 0/100 ms repeats pass. All 329 tests pass;
V20 preserves 33 reports and 2,213 overlapping evidence hashes. Movement/ECB,
broader input/RNG, observer and reset coverage remain open.

Both projectile-hit-01/02 runtimes and launchers closed successfully. No R21
capture is currently live. Preserve the registered/executed projectile-hit-v1
runner and all accepted dependencies. The initial causal-model diagnostic and
archived decoder remain unchanged; live userdata tags must not be required after
the destructor has cleared them.

Each arm has 22 wrappers/67 hooks/101 full Items and roots/10 active-hit joint reads,
plus six ordered retirement events. Removing 2,579 new exchanges recovers the entire
partmaps-01 stream and old fields. Ten controls pass, including 134 scoped userdata
relocations. The source/caller contract and pre/post wrapper state establish the
hit independently of positions or disappearance. The full course still completes
at tick 446, with outcome 447 and exported frame 322.

Next address the movement/ECB matrix, using the existing route where it supplies
the required action and separate changed-input fixtures for missing actions.
Capture exact per-tick surface/ECB state and preserve all remaining input, RNG,
observer/reset gates. Native R22/R24/R23 remain pending.

## Full target Item phase state — bounded pass (2026-09-13)

The [full target Item companion](phase-items-validation.md) now adds 943 full
Item/root-joint observations at 103 states per arm. Removing 4,715 added
exchanges recovers the entire accepted phase stream and all old fields; fresh
0/100 ms streams, typed values and prior hitbox provenance match exactly.
The observed Fixed ECB, damage and owner fields remain bounded to target kind209.
Other ECB variants, nonzero hitlag, enabled alternate ownership and projectile
hitboxes require separate fixtures. All 318 tests pass; V19 preserves 32 reports
and 2,117 overlapping evidence hashes. R21 remains in progress.

Both phase-items-02/03 runtimes and stable launchers closed successfully.
No R21 Dolphin capture is currently live. Preserve the executed phase-items-v1
runner and all accepted report dependencies. The rejected phase-items-01 timeout,
initial decoder archive and prefix diagnostic remain unchanged; the alternate
owner gate explains its original decoder errors without accepting its short route.

The subsequent [projectile-hit capture](projectile-hit-validation.md) completed
and passed as recorded above. Its preparation and the corrected standing two-jolt
result remain separate records.

## Phase-local hitbox provenance — bounded pass (2026-09-13)

Historical checkpoint: the Item capture described below has since completed
and passed as recorded in the V19 checkpoint above. Later checkpoints supersede
the active-experiment instructions retained in this historical section.

Read [phase hit validation](phase-hit-validation.md), its frozen
[report](experiments/phase-hit-validation-v1.json), and
[V18 index](experiments/reference-traces-v18.json) before older checkpoints.

The accepted gameplay-phases-01/02 raw captures now yield exactly equal typed
views of103 phases,44 active hitboxes and20 remembered item references. At157
priority13, two references to target202 are live; after priority14 they retain
the same insertion identities and become retired (18 observations). The model
checks source-derived victim leaf mutations and copy provenance between each
phase boundary against the complete no-allocation154–180 ledger. Active joints,
stored hit values and the binary-proven primary flag bit compare. Inactive data,
residual flag bits and pre-window victims stay raw-only. Three corruptions reject;
typed value changes, excluded raw differences and scoped relocation controls pass.
All306 tests pass; V18 has31 reports/1,999 overlapping evidence hashes and
prior30/1,960 remain unchanged.

Full Item/root-joint capture is a separate active experiment. Runner
run_gdb_phase_items_v1.ps1 is registered/executed and must remain frozen. Trial
phase-items-01 uses MaxSeconds1200; full4044-byte body reads are slower than
expected, so let the live process finish and preserve any timeout. Use the
stable launcher with a fresh -Plan and MaxSeconds1800 if another full attempt is
needed. Do not overwrite/restart the live trial. Item audits/views are not yet
accepted; inspect actual terminal state before proceeding.

R21 remains in progress. Missing item fields, wider movement/projectile/input/RNG
fixtures and broad observer/reset closure remain open. Native R22/R24/R23 remain
pending. The corrected standing two-jolt fixture remains accepted separately.


## Selected gameplay phases — bounded pass (2026-09-13)

Read [phase validation](gameplay-phases-validation.md), its frozen
[report](experiments/gameplay-phases-validation-v1.json), and
[V17 index](experiments/reference-traces-v17.json) before older checkpoints.

Fresh gameplay-phases-01/02 (0/100 ms) complete the original full route and result
export. Each arm has 224 phase events and 103 selected states at ticks84/155/156/157,
after PAD/scene/pre-GObj/every occupied priority/completed. Both callbacks dispatch;
all25 priorities have entry/exit metadata. Tick157 priority14 records target9→8
and cleanup77 owners/146 processes→76/136. Current/deferred invocation state is
clear at every captured priority exit.

Every added read/hook/control episode is audited. Stripping52,716 added exchanges
reproduces the entire partmaps-01 stream and old fields exactly; V7 also matches.
Full new streams and retained fields repeat exactly. The partial value view adds
stored motion/ECB/surface/hurt/joint values and binds1,442 declared hurt capsules
and721 JObj ECB references per arm. Stored matrices/positions may be stale; this
is not native animation evaluation. Eleven corruption controls reject, synthetic
primary/stage reference relocations preserve the partial view, and excluded bytes
remain raw differences. All298 tests pass. V17 has30 reports/1,960 overlapping
evidence hashes; prior29/1,871 remain unchanged. Both runtimes/wrappers are closed.

V2 differs from V1 only in default trial, version label and host timeout range/
default; exact source-delta audit passes. Both registered/executed runners are
frozen. Future captures must still use the stable launcher and a fresh -Plan.

Next extend missing item damage/hitlag/owner fields and phase-local hitbox/victim
binding at these proven boundaries, then the movement/projectile-hit matrix
using the corrected standing two-jolt fixture where useful. Other ECB variants,
full stage graphs, script cursors, RNG draw order, digital/hitlag/CPU/error inputs,
cross-tick history/timers and broad observer/reset closure remain open. Keep the
reference task separate from native R22/R24/R23; R21 remains in progress.


## Fighter input conversion — bounded pass (2026-09-13)

Read [fighter input validation](fighter-input-validation.md), its frozen
[report](experiments/fighter-input-validation-v1.json), and
[V16 index](experiments/reference-traces-v16.json) before older checkpoints.

Control fighter-input-01 and Trace02/03 (0/100 ms) pass through 180. The 79 case
labels / 66 distinct inputs / 74 ordered runs cover signed fighter dead zones,
Target Test C-stick suppression, independent/max L/R thresholds and B edges.
At ticks 85–180, stops 8006ad34 and 8006b120 bind the primary fighter before
conversion and after edge stores, before timers/action callbacks. All 80 input
bytes and 20 flag bytes match the pinned model. Live p_ftCommonData's first
28 bytes match original PlCo.dat; stick 22 and trigger 42 clear, 23/43 survive.
Saved history occurs once, current history 95 times. This is not a model of
cross-tick writers, timers or later action callbacks.

Restoring 96 fully audited hook blocks (net 2,688 added pairs) per Trace reproduces
the entire Control stream and all shared fields. Complete Trace streams and
conversion fields repeat. Six corruptions reject; one excluded gate remains a
raw difference. All 280 tests pass. V16 has 29 reports/1,871 overlapping evidence
hashes; prior 28/1,759 reverify. All three launcher captures and wrappers closed
successfully. Registered/executed runner and accepted evidence remain frozen.

Next capture selected gameplay records after scene/pre-GObj and each occupied
scheduler priority, following state-and-oracle.md's field list. Callback names
and this input-only phase record do not satisfy that gate. Keep separate digital
L/R/Z, hitlag/CPU/error/diagonal inputs, cross-tick history/timers, broader observer
coverage and state closure. R21 remains in progress; native R22/R23/R24 stay pending.


## Cardinal HSD conditioning/history — bounded pass (2026-09-13)

Read [conditioning validation](conditioning-validation.md), its frozen
[report](experiments/conditioning-validation-v1.json), and
[V15 index](experiments/reference-traces-v15.json) before older checkpoints.

Control03 and Trace04/05 pass through 244: all 88 case labels / 76 distinct raw
values / 82 ordered value runs occur. Both signs of each cardinal main/C-stick
axis cover ADC30, clamp80 and extrema; separate triggers cover clamp140.
B is consumed85–145, repeats130/138 and releases146. Final analog-R release241 is
included. Pichu survives through244 with ten targets remaining. The semantic model
checks port0 bytes0–63 plus err65 independently in master/copy/game; cross_dir,
padding, other ports and diagonal/error paths retain explicit exclusions.

Removing488 added exchanges per Trace restores the entire Control stream and all
shared fields. Complete Trace streams, fields and semantic results repeat exactly.
Six corruption controls reject and two raw-only differences remain visible.
Preserve conditioning-01 stock loss203 and conditioning-02's missing final release
at240. V3 extends the unchanged movie to244 and preserves the entire old240 prefix.
All 270 tooling tests pass; V15 preserves28 reports/1,759 overlapping hashes;
prior27 reports/1,617 hashes reverify. All five capture runtimes are closed.

Trace05 was the first real capture through the stable launcher. Its archive and
successful wrapper completion are hash-bound in the report. `conditioning-v3` is
registered; use the launcher and `-Plan` for every future capture. Do not change
executed runners or frozen report dependencies; create new versions.

Next bind live fighter common input parameters and qualify conversion/history
at raw stick22/23 and trigger42/43, including Target Test's C-stick mode gate.
Original PlCo.dat first common floats suggest0.28/0.30 thresholds, but asset values
alone do not prove live bindings. Then add missing selected-gameplay scene,
pre-GObj and occupied-priority phase snapshots. R21 remains in progress;
R22/R23/R24 remain pending. Preserve the corrected two-jolt result below.


## Dolphin launcher available (side conversation, 2026-09-13)

For the next authorized Dolphin invocation, follow [the launcher guide](r21-launcher.md)
and use `scripts/r21-launch.ps1` with its stable approval prefix. Existing captures
should finish undisturbed. The exact launcher prefix was approved and saved;
reuse it with varying probe parameters for authorized captures. New conditioning versions must be finalized and
registered with `scripts/register_r21_probe.py` before dispatch; they were excluded
from the initial registry because the main thread was actively developing them.
Use `-Plan` with a fresh trial first. This launcher work ran synthetic tests only
and changes no R21 acceptance result or experiment plan.

## Corrected two-jolt sequence — bounded pass (2026-09-13)

Read [two-jolt validation](two-jolt-validation.md), its frozen
[report](experiments/two-jolt-validation-v1.json), and
[V14 index](experiments/reference-traces-v14.json) before older checkpoints.

The user's dash correction is now executed and repeated. Preserve route through
176; release left from 177 and press B178/238 with neutral axes. Both presses
start from Wait14 and enter SpecialN341. Distinct kind91 items serial11/12 are
created at 195/255; both live 255–277, first userdata freed at 278. Pichu returns to
Wait at 235/295 and remains alive/idle at 300 with seven targets remaining. Original
SpecialN figatree declares 58 frames, but captured actions establish recovery.
No latest safe platform deadline, projectile hit or course completion is claimed.

Control two-jolt-01 and Trace02/03 (0/100 ms) pass. Stripping exactly 904 added
constructor/process exchanges per Trace restores the entire Control stream and
all shared field/packet associations. Both complete Trace streams and 260-generation
ledgers repeat exactly; 15,538 typed relocations preserve equality and nine
corruption controls reject. New lifetimes:4 GObj / 22 process / 2 item; observed reuse:
3 GObj / 21 process / 2 item. First-jolt retirement at278 and second-jolt survival through 300
are explicit; no jolt-to-jolt item-address reuse is claimed.

All 255 tests pass. V14 retains 27 reports/1,617 overlapping evidence hashes;
the prior 26 reports/1,512 hashes reverify. All three owned runtimes are closed.
Executed runner, movies, accepted reports and prior evidence remain frozen.
The companion remains separate from V7 and the earlier victim-reuse fixture.

Return to the [R21 acceptance audit](r21-acceptance-audit.md): the next gate is
source-derived stick/C-stick/trigger conditioning and button history, with actual
consumption, delayed repeat and shared-field observer control. The audit now
records captured HSD clamp minimum 0/max 80, ADC threshold 30, trigger max 140 and
repeat 45/8; do not substitute a conventional dead zone 15 or confuse HSD and
fighter thresholds. Then add selected-gameplay snapshots at the missing scene,
pre-GObj and occupied-priority phases. R21 remains in progress; R22/R23/R24 remain
pending. Keep every earlier rejection and full raw equality requirement.


## Part maps / interpolation / V7 — bounded pass (2026-09-13)

Read [part-map validation](partmaps-validation.md), its
[report](experiments/partmaps-validation-v1.json), the
[V13 index](experiments/reference-traces-v13.json), and the
[R21 acceptance audit](r21-acceptance-audit.md) before older checkpoints.

Fresh partmaps-01/02 (0/100 ms) match the entire old invocation stream and all
shared fields after removal of exactly 4,753 added reads per arm. Both complete
new streams, raw maps/graphs and V7 views repeat exactly; V6 recovery is exact.
The successful final target remains at 446, outcome at 447 and exported frame 322.
All owned runtimes are closed. Executed runner and accepted artifacts are frozen.

At 97 existing joint boundaries (1, 85–180), 46 joint-to-common bytes and a
54-byte common-to-joint prefix match original PlCo.dat slices under a consistent
relocation base. The prefix is indices 0–53, not an inferred whole allocation.
The separate interpolation root and all 46 nodes have complete matching
part-ordered traversal and parent backlinks; they are disjoint from main joints.
V7 has 370 identities/252 field patterns, with 71,451 successful typed relocations
and eight falsification controls. All 247 tests pass. V13 preserves 26 reports and
1,512 overlapping evidence hashes. No evaluated transforms or matrices are
captured; agreeing map slices do not hash or write-audit the whole runtime asset.

The acceptance audit identifies unfinished R21 requirements. Next qualify the
source-derived input-conditioning matrix (both signs near stick/C-stick limits,
analog-trigger edges, press/hold/release), then the missing selected-gameplay
snapshots after the required scene/pre-GObj/priority phases. Callback order alone
does not satisfy the deeper phase contract. Preserve exact consumed inputs,
fresh repeats and shared-field observer controls. Do not equate a partial view
with full raw equality or drift into native R22/R23/R24 work. Those tasks remain
pending, and R21 remains in progress.


## Primary hitbox flag / V6 — bounded pass (2026-09-13)

Read [hit-flag validation](hit-flag-validation.md), its
[report](experiments/hit-flag-validation-v1.json), and the
[V12 index](experiments/reference-traces-v12.json) before older checkpoints.

Original-DOL byte loads, rotate/mask/insert and byte store prove that active
primary `Fighter.x914` hitboxes use mask `80000000` at HitCapsule +0x134 for
`hit_grabbed_victim_only`. The separate thrown-hitbox owner is a word pointer.
V6 types only the primary flag bit: 22 active geometry and 23 active lifecycle
observations, all zero. The other 31 bits and disabled words remain raw-only.
Active hitbox 1's `514a4a4a` is never treated as an owner pointer.

The accepted invocation-01/02 full streams and V6 views match; removing the new
flag disposition recovers V5 exactly in both arms. All 53,215 typed relocations
preserve equality. Setting an active flag changes V6; residual/inactive changes
leave the partial view equal but fail raw comparison. Writer/reader instructions
were binary-inspected, not runtime-traced; no flag-set collision was observed.
All 235 tests pass. V12 preserves 25 reports and 1,433 overlapping evidence hashes.
No runtime was launched, and all accepted artifacts/tools remain frozen.

Next inspect the parts descriptor and interpolation references against pinned
source and captured tables. Establish immutable part-map identity before widening
those fields. Thrown ownership, unqualified bits, missing animation matrices,
other scheduler paths and broader observer/state closure remain open. Keep the
allocation/victim-reuse and pause companions separate from the full-route V6.
R21 remains in progress; R22/R24 remain pending.


## Remembered victim address reuse — bounded pass (2026-09-13)

Read [victim reuse validation](victim-reuse-validation.md), its
[report](experiments/victim-reuse-validation-v1.json), and the
[V11 index](experiments/reference-traces-v11.json) before older checkpoints.

Offline interpretation of accepted allocation-02/03 now preserves both the
original victim insertion and address equality across item generations. All 158
proven references retain retired target origins (14 active, 144 disabled). At
238–240, hitboxes 0/1 remember kind 209/serial 9 from events 471/472 while the live
kind 91/serial 11 jolt occupies its old item address. These six alias observations
are disabled. No actual collision lookup against the replacement was captured.

All 87 boundaries agree with three clears, three copies and four insertions.
The first 38 references match the earlier lifetime result; full 0/100 ms Trace
streams and the new views match exactly. Relocation of 9,439 typed fields
preserves equality, six corruption controls reject, and placing only the new item
at a different address removes six aliases while retaining insertion provenance.
All 227 tests pass. V11 preserves 24 reports and 1,396 overlapping evidence hashes.
No runtime was launched; all prior accepted evidence and tools remain frozen.

The companion is partial and separate from V5 and the allocation ledger.
Unproven disabled seed bytes remain excluded. Source-model duplicate suppression
and removal use address equality; do not claim runtime hit suppression or rebind
remembered identities to the current occupant. User guidance for a future two-jolt
sequence remains unchanged: release left after T3, wait for the animation to
finish, and complete before the moving platform descends into the death boundary.

The [remaining-field inventory](reference-field-inventory.md) identifies the
primary HitCapsule member as a flag, while the separate thrown hitbox uses an
owner pointer. Active primary hitbox 1 retains raw word `514a4a4a`; do not treat
that whole word as a pointer. Next verify the original-DOL bit accesses before
adding a new typed projection version. Add typed fields
only with supporting discriminator, repeat and relocation evidence. Active reuse
collisions, other allocator cases, scheduler gates and full observer/state
closure remain open. R21 remains in progress; R22/R24 remain pending.


## Allocation/reuse generations — bounded pass (2026-09-13)

Read [allocation validation](allocation-validation.md), its
[report](experiments/allocation-validation-v1.json) and the
[V10 index](experiments/reference-traces-v10.json) before older checkpoints.

The post-T3 input intervention produces one jolt, not two. B at 181 leaves Pichu in
Dash (20); B at 221 changes Wait (14) to neutral special (341), with item
kind 91/serial 11 initialized at 238.
The user's explanation is consistent with these observations. For a two-jolt
follow-up, release left immediately after T3 instead of initiating dash, allow
the first B animation to finish, and finish before the moving platform descends
into the death boundary. Validate actionable states and actual consumed input.
One jolt is sufficient for the accepted allocation/reuse result.

Three new GObj lifetimes, twelve process lifetimes and one item lifetime all reuse
observed freed addresses. The ledger contains 248 generations, with unknown seed birth
times and generation numbers relative to the observation window. A target GObj freed at
168 becomes an effect at 181, retires at 201, and becomes the Thunder Jolt at 238. The
item userdata changes from target kind 209/serial 9 to jolt kind 91/serial 11. All seven
scheduler graphs match the source-modeled insertion/removal history. Removing 388 added
exchanges restores the entire Control stream and all shared fields; complete 0/100 ms
Trace streams and generation ledgers repeat exactly. All 9,271 declared-reference
relocations preserve equality; nine corruption controls reject. All 216 tests pass. V10
preserves 23 reports and 1,359 overlapping evidence entries; the prior 22 reports/1,263
entries reverify. All three owned runtimes are closed.

The canonical artifact is a partial allocation-generation/membership ledger,
not a replacement for V5 or complete portable gameplay state. It models only
CreateGObj insertion mode 0 and observed GObj/process/item classes. New effects
and the jolt share the freed pools, so preserve every event-ordered generation.
Accepted runner/auditor/ledger/test/report versions and raw fixtures are frozen.
All interpretation remains pinned to 800752fd81d8d6765fc2dc48584e3ded7f353289.

Next extend retained item/victim-reference comparison across the observed reuse,
distinguishing a remembered old generation from a new occupant. The current
ledger intentionally does not relabel stale collision references by current
address. Later projectile retirement/recreation, other allocator cases, actual
creation-pass dispatch order, epoch/flag skips and broader observer/full-state
closure remain open. R21 remains in progress; R22/R24 remain pending. No runtime
or capture is pending. Preserve the successful route, pause corpus and earlier
startup-padding rejection.

## Pause/resume mask skips — bounded pass (2026-09-13)

Read [pause validation](pause-validation.md) and the [V9 index](experiments/reference-traces-v9.json)
before older checkpoints. A separate pause/resume fixture now passes Control plus fresh
0/100 ms Trace repeats through 172. Start at 155 sets mask 0x82fffa and Start at 168
resumes; three paused passes record 420 mask skips and 18 calls, followed by 437 resumed
calls. All 140 distinct masked processes resume, including all 15 primary fighter
processes.

Removing 72,156 added exchanges restores the entire Control stream and all shared
fields; both complete Trace streams and scheduler sidecars repeat exactly. Scene and
match counters keep advancing. The standalone partial sidecar has 227 structural
identities/71 field patterns, 26,274 successful synthetic relocations and eight mutation
controls. No allocation/reuse occurs; the successful full-route V5 remains unchanged.

All 201 tests pass; 22 reports preserve 1,263 overlapping evidence entries and prior 21
reports/1,164 entries reverify. All three owned runtimes are closed.

The six traced passes are 155/156/157 and 168/169/170. There is no callback-order
claim for the gap. Scheduler snapshots 154/157/167/170/172 retain 77/77/77/76/76
owners and 146/146/146/136/136 processes. Ten processes and their owner retire
after callback return at predecessor 169. No return/advance process memory is read.

Source interpretation stays pinned to 800752fd81d8d6765fc2dc48584e3ded7f353289.
Original-DOL loads/stores establish scene masks at +0x20/+0x28, despite stale nested
offset comments in pinned types.h. The 76-byte read includes 12 bytes beyond the
64-byte symbol; these and padding stay raw-only. Do not edit the executed runner
or any accepted report/tool version. All raw fixtures and large sidecars stay local.

Next qualify a separate allocation/reuse fixture and explicit lifetime generations
before widening identities. Epoch/flag skip branches and other delayed scheduler
actions still need runtime controls. Broader observer/full-state closure and
R22/R24 remain open. Preserve the earlier startup-padding rejection and successful
route. There is no pending runtime or capture.

## Callback invocation order — bounded pass (2026-09-13)

[Invocation validation](invocation-validation.md) passes `invocation-01` (0 ms)
and `invocation-02` (100 ms), preserving all 446 paired ticks, outcome 447 and
export 322. Stripping exactly 47,364 additional exchanges per arm restores the
entire scheduler-control stream and all prior fields/exports. Both new complete
streams and V5 views repeat exactly; V4 backward equality passes.

The capture starts after completed154 and ends after completed157. Three complete
scheduler passes have epochs 2/0/1 and 146/146/145 visits, calls and returns: 437
of each, with 45 primary fighter calls. All visited processes invoke and all
latched masks are zero. Actual epoch/mask/flag skips remain unobserved; four skip
branches have pinned-source and synthetic-test coverage only. Do not describe
this as runtime skip qualification or full-route callback coverage.

At predecessor156, target202/serial3 returns from priority 14 `Item_8026A294` with
`delay_remove_gobj` flag 40000000. Scheduler cleanup then frees ten processes and
the owner before clearing flags/current globals and advancing. Nine processes,
including the current one, have already run; priority 16 `Item_8026A788` is retired
before its visit. Return/advance capture uses only registers/globals, so the
freed current-process address retained in r27 is never dereferenced. This resolves
actual delayed cleanup order for this fixture; other delayed actions remain open.

V5 has 322 identities and 241 field patterns. All 53,215 synthetic reference
relocations preserve equality; twelve mutation controls reject or differ. All
188 tests pass. V8 preserves 21 reports and 1,164 overlapping evidence entries;
the previous 20 reports/1,093 entries reverify. Both owned runtimes are closed,
with no pending probe. Installation/save/default config/registry/firewall remain
unchanged within trials; NVIDIA cache metadata changed. This runner, report and
its evidence/tool versions are now frozen.

The historical next step was a separate deterministic runtime skip fixture,
subsequently recorded in [pause validation](pause-validation.md). Pause/resume
is outside the current MVP and creates no implementation or acceptance requirement.
Allocation/reuse generations remain relevant to supported gameplay identities.
Preserve the earlier startup-padding rejection, +0x34 exclusion and other V4 gaps.
Read this section and the invocation report before older checkpoints.

## Scheduler topology — bounded pass with startup rejection (2026-09-13)

[Scheduler validation](scheduler-validation.md) passes `scheduler-02` (0 ms) and
`scheduler-03` (100 ms). Both full routes retain 446 paired ticks, outcome 447 and
export 322. Stripping exactly 1,373 added exchanges per arm reproduces the complete
item-lifetime control stream and all old fields/exports. Both new complete RSP
streams, raw scheduler records and V4 views repeat exactly; V3 backward equality
passes. The four completed154/157/168/180 graphs contain 77/76/75/75 GObjs and
146/136/126/126 processes. Target202/serial3 and 208/serial9 each retire ten processes
in child order before their GObj frees at predecessors156/167. No creation/reuse
occurs. The primary fighter has 15 source-resolved processes.

V4 has 322 identities and 216 field patterns; 38,323 synthetic reference relocations
preserve equality. Eleven graph/order/lifetime/bit mutations reject or differ.
Unknown owners use structural seed154 plink/ordinal/classifier anchors; processes
use owner identity and seed child ordinal. These do not qualify arbitrary creation/
reuse or actual callback invocation order. Older V3 process gaps remain outside
the four scheduler snapshots; +0x34, owner/flag and asset/interpolation gaps persist.

**Preserved rejection:** `scheduler-01` with the frozen V1 runner added constructor
stops during startup and rejected at paired tick 1. Only raw bytes 23/35/47 differ:
trailing byte 11 of disconnected PADStatus ports 1/2/3. Every other retained tick
field matches, but the raw oracle is unchanged and still rejects. Its 99 exact
constructor before/after episodes match the source/DOL write set; 66 retain nonzero
+0x34 unchanged. This is bounded constructor evidence, not startup observer parity
or a semantic interpretation of +0x34. The auditor separately preserves the
4,806-event paired prefix and four interrupt/cleanup diagnostic events.

All 161 tests pass. The V7 index preserves 20 reports and 1,093 overlapping evidence
entries; all prior 19 reports/1,002 entries reverify. All three owned runtimes are
closed. Installation/save/default config/registry/firewall remain unchanged within
trials; NVIDIA cache metadata changed. No probe is pending. Read this section and
the scheduler report before older checkpoints. Both executed scheduler runners
and the accepted report/tool versions are now frozen.

Next capture actual callback invocation/skip order and scheduler flag/mask decisions
in a new bounded runner, seeded at completed154 and preserving startup. Keep exact
raw/old-packet comparisons. Separately qualify allocation/reuse before widening
lifetime identities; preserve the startup rejection and +0x34 exclusion.

## Collision-item lifetimes — bounded pass (2026-09-13)

[Item lifetime validation](item-lifetimes-validation.md) now passes two fresh
full-route trials, `item-lifetimes-01` (0 ms) and `item-lifetimes-02` (100 ms).
The window is seeded from completed154 and captures through completed180. Both
trials have identical 812 lifecycle events and entire RSP streams; removing exactly
the 17,946 audited added pairs per arm reproduces the original joint-control stream.
All prior retained fields/exports and the V2 backward comparison also match.

Target202/serial3 is inserted into hitboxes0/1 at predecessor156, then its userdata
and GObj are freed before completed157. Target208/serial9 follows the same order
at predecessor167/completed168. All 14 active and 24 disabled remembered references
now have proven retired identities. The capture never reads freed item userdata.
Insertion argument0 is observed here; live classifier/header evidence establishes
the item type. Source x44/x45 are replacement cursors, not valid-entry counts.

V3 has 106 identities, 169 field patterns and 34,454 successful synthetic reference
relocations. Changed serials/victims, missing frees and unobserved allocations
reject. No allocation or address reuse occurred in this window; reuse remains an
explicit rejection until a separate control establishes its alias semantics.
Scheduler processes, GObj+0x34, owner/flag unions, interpolation/asset bindings and
unqualified raw ranges remain gaps. Read this page before the older checkpoints.

## Primary joint follow-up — bounded pass (2026-09-13)

[Joint binding validation](joint-bindings-validation.md) now passes two fresh
full-route trials with 0/100 ms pauses. At all 97 retained geometry boundaries,
the 46 primary parts agree with the complete ordered joint tree. All 22 active
hitbox joint observations resolve to part indices 4 and 15. V2 adds these bindings
and links/flags to the partial projection: 102 identities, 138 field patterns and
34,359 synthetic reference relocations, with changed/unresolved joint controls.
All original retained fields, exports and RSP packets still match after removing
exactly the 4,947 new memory-read pairs per arm. V1 backward comparison also passes.

Both trials use `No Audio Output` and audio logging. This extends silent-output
evidence to the tested successful route with joint reads as a combined intervention.
It does not isolate the effect of each change or qualify performance. The stable
installation, save and existing firewall rules are unchanged; cache metadata changed.

The next checkpoint below originally requested collision-reference lifetimes;
the later bounded result above now resolves those remembered target references.
Source scans all twelve victim slots;
`x44`/`x45` are replacement cursors, not valid counts. Fourteen remembered active
victim entries point to addresses previously seen as targets 202/208 while absent
from the current item list. Do not dereference them or infer lifetime from address
equality. Capture item creation/removal/free and victim insert/clear events around
ticks 157–169, retaining serial/type and reuse evidence. Disabled hitbox joints,
interpolation/asset pointers, scheduler topology and owner/flag unions remain gaps.

## Null audio follow-up — bounded pass (2026-09-13)

The user queued silent host output in a side conversation, to pursue after the
pointer-neutral projection. [Null audio validation](null-audio-validation.md) now
passes: `null-audio-01` completed 240 neutral ticks, every retained sample field
matches `stable-neutral-01`, and the owned runtime is closed. The pinned build's
exact setting is `[DSP] Backend = No Audio Output`; the originally suggested
`Backend = Null` would be unknown and fall back to Cubeb on Windows.

The new [runner](scripts/run_gdb_null_audio_v1.ps1) preserves emulated DSP settings
and adds audio diagnostic logging. Initial/persisted settings and a functioning
Audio log with no fallback support backend selection; no host C++ object-type or
acoustic measurement was made. Existing runners, fixtures and installation are
unchanged. The later joint trials above add bounded full-route evidence. Do not remove
emulated DSP or infer performance from this neutral comparison.

## Current decision and what to read

Latest verification: all 188 tooling tests pass. The
[versioned corpus index](experiments/reference-traces-v8.json) preserves 21 reports
and 1,164 overlapping evidence-map entries. All trial processes are closed; no probe
is pending. Read the invocation, scheduler, lifetime, joint, projection and Null audio pages before the older chronology.

The [partial pointer-neutral projection](reference-projection-validation.md) now
passes on both full-route repeats. Its 125 field patterns explicitly classify
retained bytes/references and exclusions. A synthetic rewrite of 16,198 dynamic
reference locations preserves equality; 15 identity/input/numeric counterexamples
are detected or rejected. All 97 tests passed after this step. This does not close
collision references, scheduler topology, full mutable state or observer parity.

The checkout has advanced beyond the capture commit. New projection tooling reads
pinned source/symbol Git blobs at `800752fd81d8d6765fc2dc48584e3ded7f353289`;
it does not change the checkout. The old consistency validator now rejects its
worktree-source assumption at `random.c`. Use
[scripts/validate_research_v2.py](scripts/validate_research_v2.py) for recorded-commit
host-source validation. Preserve older scripts/reports and their hashes.

[Poll mapping](poll-mapping-validation.md) repeats and explains the107→108
one-poll stride. [Target geometry](route-geometry-validation.md) confirms the
original movie missed static T2 (slot202), while T1/slot199 and moving T3/slot208
broke150/167. Its preserved natural failure is276/outcome277/export152.

The versioned timing intervention restores T1/T2/T3 at150/157/168. Two full
fresh-boot traces, `route-aligned-02` (100ms) and `route-aligned-03` (0ms), match
every retained sample, geometry, target event and terminal/export field. All ten
targets break by446, outcome6 is stored447, and both complete result exports retain
match frame322. Every intended consumed input85–446 matches.

`route-endpoint-01` has no gameplay-interior stops and matches every retained
VS-exit/export field, including both8840-byte result records. All trial processes
are closed; no probe is pending. See [route completion](route-completion-validation.md),
[full-route report](experiments/route-aligned-validation-v1.json), [endpoint report](experiments/route-endpoint-validation-v1.json)
and the [latest corpus index](experiments/reference-traces-v6.json).

At the route-completion checkpoint, 90 tests passed and 15 report maps preserved 792 entries unchanged
(overlapping references counted separately). R21 remains **in progress**: this
closes the bounded successful-route completion/result and endpoint-control gates.
Pointer-neutral interchange and broader observer/state closure remain separate
work. Stable-path, timer/control, checkpoints and natural-failure results remain
accepted in their bounded scopes. Do not restart menu calibration or overwrite
fixtures. The failed original route and timing counterexample remain valid history.

Read in this order:

First read the current validation pages above, then [the observer result](observer-validation.md), then [the held replay follow-up](held-replay-validation.md), then [the exact-boundary replay result](phase-replay-validation.md) and its
[versioned evidence](experiments/phase-replay-validation-v1.json). The earlier
[direct-UI failure](state-transport-validation.md) remains valid history, then read:

1. [Project preferences](../../AGENTS.md): use repository-local `.venv`.
2. [Stable runtime instructions](stable-dolphin-runtime.md) and
   [qualification JSON](experiments/stable-dolphin-runtime-v1.json).
3. [Transition findings](transition-validation.md) and
   [versioned evidence](experiments/transition-validation-v1.json).
4. [Original eight-tick paired evidence](paired-input-validation.md),
   [frame contract](frame-contract.md), [state/oracle contract](state-and-oracle.md),
   and [R21 task packet](tasks.json).

Older chronological findings remain valid in their scope. The latest transition
report supersedes earlier statements that timer/control boundaries and non-neutral
Pichu input were unobserved. It does not complete all of R21.

## Accepted reference results

- `paired-01`/`paired-02`: eight ticks, every original field equal under 0/100 ms
  pauses. Their 19 evidence hashes remain unchanged, including their scripts.
  First neutral tick retains CSS Start history: held 0, last 0x1000, pressed 0,
  released 0x1000 in master/copy/game. Preserve all histories/repeat state.
- `transition-01`/`02`/`03`: 240 neutral ticks each, exact full sample equality
  under 0/0/100 ms pauses. The extended probe adds fighter input, control flags
  and the input callback pointer. All original eight-tick fields still match.
- `stable-01`/`02`/`03`: three matching eight-tick stable-path boots. `stable-01`
  used V3; the two final V4 runs use 0/100 ms pauses and disable update checks.
- `stable-neutral-01`: 240 ticks, every sample field equals all three earlier
  copied-runtime neutral traces. RNG changes after the initial eight-tick window
  also match; do not assume neutral play keeps RNG constant.
- `transition-x-01`: movie polls 3780–3799 deliver X on ticks25–34/release 35.
  Controller conditioning passes, current fighter input is reset, and all selected
  action/movement fields match neutral. The third held history retains X while
  current input is reset; do not invent a new press merely because the gate opens.
- `stable-x-01`/`02`: two identical 160-tick action traces with 0/100 ms pauses.
  Movie polls 3900–3919 deliver press 85, hold 86–94, release 95. Fighter held/pressed
  and KneeBend (`0x18`) first change at 85; JumpF (`0x19`) and the first position/
  velocity difference occur at 88. All sample fields match neutral through 84.
- Input-reset gate clears at 85, HUD enables at 124, timer first increments at 125.
  The source-backed first effective X tick is 40 ticks before the first timer
  increment for this normal-entry path; not an all-character/all-input proof.
- `transition-x-02` is **rejected**, not overwritten: its 240-tick budget reached
  phase/outcome change at 177 after action state 0 at 176. It retains 177 rows.
  Its first 160 retained sample rows equal the later successful action corpus;
  its full diagnostic packet suffix is not promoted to accepted status.

- `state-transport-01`/`02`/`03`: three neutral100 preludes match every retained
  field of the accepted neutral trace. The first two full trials remain rejected
  for runner helper checks; their capture prefixes are explicitly audited apart
  from diagnostic suffixes. V3 completed save/load transport with a confirmed PC
  restore, but missed the requested completed boundary. All three are closed.

- `phase-alignment-01`: verified `90190008` at `801a4fec`, queued save, released
  at `801a4ff0`; exact PC, GDB registers, full raw queue and all retained checkpoint
  fields restored. Its neutral100 prefix matches accepted samples.
- `state-edge-control-01`: uninterrupted140 with new poll3980 X movie; measured
  press126, hold127–135, release136 (one tick later than the old local estimate).
- `state-edge-replay-01`: save at100, initial101–140 and two restored repeats.
  All retained checkpoints match; each prelude100+suffix40 view matches every
  field of the fresh control. All packets are audited through explicit ranges.

- `state-edge-replay-02`: fresh100ms checkpoint100 repeat; all checkpoints and
  three suffix40 arrays equal replay01 and uninterrupted control.
- `held-replay-01`: preserved V2 UI-log sharing rejection on second load;
  prefix130, initial10 and first replay10 independently match control.
- `held-replay-02`: V3/JSONL save at held-X/JumpF130, exact retained checkpoints,
  initial131–140 plus two restored repeats all equal uninterrupted control.
- `completed-observer-01`: only completed801a4ff0 gameplay stops; all140 rows
  match every shared field of five-site paired control. Both arms use a debugger.

- `terminal-trace-01`/`02`: paired160 matches accepted action; completed160–177
  matches historical shared fields, while stock/poll/export are now explicitly
  traced. Fresh0/100ms repeats match all retained fields.
- `terminal-endpoint-01`: no stops from course setup to VS exit; both full export
  records and every other retained export field match the trace arms.
- `first-target-01`/`02`: paired150 and damage callback records match0/100ms.
  Neutral1–84 matches accepted control. Counter149/149/149 surrounds callback10→9;
  completed150 retains nine targets and outcome0. Candidate down at126 predicted,
 127 observed. This is a rejected timing prediction, not observer-repeat divergence.

The original neutral/action/replay corpus retains Pichu, course56 and ten targets.
The new first-hit endpoints explicitly retain nine. Full repeat comparisons include
raw padding, pointers, queue/controller state, object headers and selected fighter
fields; UTC/host metadata and packet offsets are separate from gameplay fields.

## Reusable stable runtime

Use [V4](scripts/run_gdb_stable_probe_v4.ps1) with
[the unchanged support file](scripts/r21_stable_support_v1.ps1). Do not resume
per-trial Dolphin.exe copying. The dedicated installation is:

```text
C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\local\dolphin-stable\5.0-21460-7a9841c8\Dolphin.exe
```

The executable path stays fixed; every trial gets a fresh process, explicit
`-u` user directory, copied save, input movie, working/temp directories, pinned
settings and evidence. The installation manifest pins all 2,341 files and is
checked before/after each run. Initial installation needs the supplied Dolphin
folder; later use needs only the stable installation/manifest plus ISO/save/movie.

The actual debugger listener is **0.0.0.0:55121**, not loopback-only. The client
stays Windows-local at **127.0.0.1:55121**. V4 records listener ownership/address
before connection. Never overlap probes or terminate unrelated processes.

The user confirmed leaving the firewall popup untouched. Three eight-tick runs
completed with Windows Security visible and Dolphin unfocused; the later long
runs also progressed. No firewall allowance was needed and the agent made no
firewall mutations. Two Public-profile TCP/UDP block rules for the stable path
appeared during the first run and persisted unchanged thereafter. Their exact
creation trigger is unmeasured; retain that distinction. A later external change
is now visible between snapshots15:20:36Z and15:32:42Z: those stable-path rules
became Public inbound Allow for TCP/UDP, any addresses/ports, before the first
state trial. Actor/exact time are unobserved. Allow rules persisted unchanged
within subsequent state/phase/control/replay trials; the agent made no mutations.
Earlier Block-rule success still shows an allowance was not required for those
captures. These existing Allow rules do not restrict the wildcard listener to
loopback. See the new report before making any current firewall-state claim. Do not click a broad
Allow prompt or delete/disable rules as a routine setup step. System firewall
changes require explicit user approval after a precise scoped plan and rollback.

`PauseOnFocusLost=False`, `BackgroundInput=True` and empty
`AutoUpdate/UpdateTrack` are explicit. Read `progress.jsonl` to distinguish launch,
connection, navigation and capture. Do not diagnose a firewall blocker merely
from a visible popup. The old 60-second CSS wait was independently too short;
V4 uses an explicit 120-second stop wait in the validated commands.

Fresh Dolphin user directories do not isolate every host cache. NVIDIA DXCache
metadata changed during trials; default Dolphin configuration/registry and the
stable installation stayed unchanged. The source/metadata checks are not a
complete process-level write audit or cold-host performance qualification.

## Reproduction

Run from the Windows repository root with a fresh name:

```powershell
& .\research\target-test\scripts\run_gdb_stable_probe_v4.ps1 -Trial handoff-neutral-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm -MaxSeconds 600 -StopWaitSeconds 120 -Count 240 -PauseMs 0
& .\research\target-test\scripts\run_gdb_stable_probe_v4.ps1 -Trial handoff-x-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-transition-x-v3.dtm -MaxSeconds 600 -StopWaitSeconds 120 -Count 160 -PauseMs 0
```

Run these sequentially. Add `-PauseMs 100` in a fresh trial for the delay arm.
The action160 comparison explicitly uses a 160-row prefix of neutral240; do not
label the extra neutral rows divergence or silently drop evidence.

```sh
.venv/bin/python -B research/target-test/scripts/audit_paired_probe.py paired-01 paired-02
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py stable-01 stable-02 stable-03
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py --action stable-x-01 stable-x-02
.venv/bin/python -B research/target-test/scripts/compare_transition_action.py stable-neutral-01 stable-x-01
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

All90 tooling tests passed after the poll/geometry and successful-route follow-up. The reports retain exact commands, settings and
file hashes. Report builders require a new output path; never overwrite enriched
accepted reports. V4 copies its executed runner/support into each trial. The old
executed extension remains at `local/gdb-r21/transition-probe-v2.ps1`.

WSL repository: `/mnt/c/Users/gaing/Documents/GitHub/melee-decomp`. Windows launches
may require sandbox escalation; use the scoped V4 command approval where available.
This is distinct from system firewall approval. Python tooling uses `.venv`;
native Windows Python would need `.venv-windows`. No dependencies were installed.
Local runtimes, saves, movies, source downloads and evidence are ignored by Git.
A new checkout alone is insufficient. Preserve accumulated `.gitignore`,
`AGENTS.md` and `research/` work; no commit was made.

## Pinned identities and resources

- Melee source: `800752fd81d8d6765fc2dc48584e3ded7f353289`.
- Original DOL SHA-1: `08e0bf20134dfcb260699671004527b2d6bb1a45`.
- Dolphin SHA-256: `7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2`.
- Original save SHA-256 (still unchanged): `0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e`.
- Neutral movie SHA-256: `e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035`.
- Action movie SHA-256: `e10894cf60a068091436cb540ef8ce18a9a819ad32c28df3b9b6a1efbf60c0dd`.
- V4 runner SHA-256: `64aa13471a5781079736f2c61ad97794739e1716b27e630833c8780178415d21`.
- Corrected route movie SHA-256: `d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836`.
- Support SHA-256: `15107c0b47b284367b9d593da7711557df7aeb3fb66f32f1d54dfd5ce6383a5c`.

External supplied resources:

- Dolphin source folder: `C:\Users\gaing\Desktop\Gaming\dolphin-master-5.0-21460-x64\Dolphin-x64`.
- ISO: `C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso`.
- Save: `C:\Users\gaing\AppData\Roaming\Dolphin Emulator\GC\MemoryCardA.USA.raw`.

## Next bounded R21 experiment

Verify the latest versioned index and its report/evidence hashes before new work.
The offline pointer-neutral comparison gate passes only for the declared partial
view. Primary joints pass in V2; bounded remembered-item lifetimes pass in V3.
V4 captures ordered GObj/process graphs at four boundaries and twenty process
retirements. V5 adds three actual dispatch/return passes and one delayed owner
removal; all visited processes invoke. Next qualify runtime skip gates using a
separate changed-input control with exact fresh-repeat comparisons. The startup constructor intervention remains rejected on raw padding;
its write-set evidence leaves +0x34 excluded. Do not infer semantics from its bytes. Plan a separate creation/reuse control
before extending the lifetime window; this fixture has no allocation or reuse.
Preserve all original raw
records and explicit exclusions; do not promote the partial view to a snapshot.

Geometry remains tick1/ticks85–180 plus target damage entries. Extend capture
coverage only in a new runner/trial, retaining generation and scheduler order.
Broader original/instrumented observation parity remains separate. Do not proceed
to throughput or subsystem removal on this packet. Null audio has neutral240
and combined joint-read/full-route evidence; emulated DSP remains enabled.

The proven save sequence stops at801a4fec (`stw r0,8(r25)`), verifies predecessor
counters(T,T−1,T−1), queues an owned UI save, releases with `s` and checks actual
PC801a4ff0/counters(T,T−1,T). Load needs a CPU release too. RSP `s` enters JIT code;
do not assume a universal four-byte step. GDB registers, full raw queue, all pad
layers and fighter histories are retained. Full emulator payload hashes are not
the gameplay oracle. Breakpoints/probe indices/evidence state are managed separately.

V1 UI logs can race because readers overlap whole-file rewrites. Preserve that
failure history. The validated held V3 runner uses V2 owned UI helper and V1
append-only JSONL module with shared reads/writes and complete-line parsing.
Archive all dependencies. See [the logging protocol and reproduction](held-replay-validation.md).
The original phase100 runner remains frozen; any migration requires a new version.

Exact delayed command already executed (do not reuse its name):

```powershell
& .\research\target-test\scripts\run_gdb_phase_suffix_v1.ps1 -Trial state-edge-replay-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 100 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

The current sandbox permits repository and /tmp writes; Windows launches and
network downloads can require scoped sandbox approval. That is distinct from
authorization to change system firewall rules. Do not touch firewall prompts.

Still open: full observer nonperturbation, cross-core/build parity, pointer-neutral interchange and snapshot/state closure, physics/collision fidelity
and throughput. The earlier Lua ring and same-layout writer/restore evidence
remain bounded to that runtime/layout; see [ring validation](ring-validation.md),
[writer controls](writer-control-validation.md) and
[Lua qualification](lua-adapter-qualification.md). Do not interchange savestates.
R22 remains pending and depends on R24 asset/animation closure. The provisional
native pilot remains Captain Falcon. These Pichu results do not authorize a full
simulator, throughput claim or subsystem removal.
