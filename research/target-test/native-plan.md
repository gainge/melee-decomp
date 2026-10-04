# Bounded native Target Test implementation

The next milestone is a reusable, DTM-backed port and validation workflow, with
Pichu gameplay coverage expanded through it. User recordings extend the recorded
`marth_boot.dtm` boot with a clock-selected character ([workflow](recording-workflow.md)).
Phases 1 through 3 are implemented (see the [validation guide](native/validation.md)
and [DTM workflow](native/dtm-validation.md)). Phase 4 tooling and its longer-prefix
acceptance are implemented. Phase 5 is complete for its bounded two-fighter
acceptance; Phase 6 remains planned.

## Scope

The MVP is **unpaused human fighter gameplay and game physics**.

- **Core:** input, action transitions, animation timing, movement, collision,
  targets, counts, completion/failure and timing. Item-system support is limited
  to targets and supported fighter attacks/projectiles.
- **Excluded:** pause/unpause, CPU AI, general item behavior (including spawning
  and pickups), rumble, the HUD, and presentation-only audio, rendering, UI and
  bonus-stat output fidelity. Pausing adds no benefit to the input-search
  objective; rumble is controller feedback with no in-game effect; the HUD is a
  display-only feature (see [HUD boundary](#hud-boundary)).
- **Dependency boundary:** retain auxiliary computations only when they affect
  supported gameplay state, timing or shared RNG, implementing only the behavior
  required by supported fighter and physics paths. Engine dependencies must not
  expand the scope; excluded features must not become milestones or acceptance
  criteria.

### HUD boundary

The HUD (`src/melee/if/`: status/percent display, stocks, timer display,
magnifier, name tags, startup/result banners) is **display-only**. Invest in it only
where an original HUD code path writes supported gameplay state, gates gameplay
timing or consumes shared RNG, and then model that effect with the narrowest
equivalent: a duration, a flag write, an RNG draw sequence. Do not mirror HUD object
lifecycles, layout, materials or animation beyond what that effect needs. HUD
fidelity is never a milestone or acceptance criterion. HUD-internal state (banner
frames, icon/digit state) is diagnostic; existing banner-frame assertions stand in
for the callback timing they produce, and new checks target the gameplay effect.
Unreached HUD branches fail explicitly rather than being mirrored in advance.

`if`-prefixed names do not establish display-only status, and some gameplay state
carries HUD names. Current gameplay couplings:

| HUD path | Gameplay effect | Native treatment |
|---|---|---|
| Startup/result banners (`if_2F6E.c`, `if_2F72.c`, `IfAll` entries 3/4/6/7) | Banner end callbacks enable fighter input (Go, tick 85) and set `hud_enabled` (tick 124); failure/completion entries sequence terminal timing | `status_native.c`/`prepare_status.py` keep JObj/AObj/FObj timing only. A duration-driven equivalent of the end callbacks is the preferred narrowing if this path needs further work |
| `VsSceneController.state.hud_enabled` | Despite its name, gates the match frame counter and timer (`gmvs.c` `fn_8016CD98`), pause eligibility, player stat accumulation and magnifier visibility | Gameplay state; retained and compared |
| Damage-digit shake, death and stock-loss animation (`ifstatus.c`, `ifstock.c`) | `HSD_Randf` draws on percent change and death; stock-loss particle consumes shared RNG | `hud_rng.c` keeps the RNG-consuming calculations on disconnected typed joints. Pichu self-damage makes this reachable. Do not extend lifecycle coverage beyond reached cases |
| Magnifier (`ifmagnify.c`) | `is_offscreen` drives offscreen magnifier damage in `fighter.c` (feeds percent and therefore digit-shake RNG) and fall-depth tracking | Query functions link against zero-initialized state; the render-side update that sets `is_offscreen` is not run. Open: establish whether Target Test enables magnifier damage (`Player_GetMoreFlagsBit3`); if it does, model the offscreen predicate without rendering or fail explicitly when it would become true |
| Camera quake (`Camera_RequestQuake`, `grLib_801C9CEC`) | None observed: the quake animates a camera-shake model with translation channels only and draws no RNG | Omitted as camera output in course/DTM runs. Revisit with the open magnifier question: if Target Test enables offscreen magnifier damage, confirm camera position (quake offset included) cannot change `is_offscreen` before relying on this omission |
| Name tags (`ifnametag.c` `un_802FD404`/`un_802FD428`), timer display cleanup (`iftime.c`) | None observed; called from retained original callbacks | Kept as trivial original bodies; no further investment |

The scope was authorized 2026-09-27 and refined 2026-10-01. This plan supersedes
the sequencing in the retired feasibility assessment, orchestration notes, reference-capture handoff
and task ledger, which are summarized in [archive.md](archive.md). Their evidence and
unresolved fidelity limits remain valid within their recorded revision and scope;
their reference-first gates are not prerequisites for native implementation.

## Goal and current boundary

Build a native, headless Break the Targets simulator for high-throughput input
branch search. Dolphin supplies gameplay reference evidence. Near-term work has
two connected objectives: close the in-scope Pichu logic inventory and establish
a reusable flow for porting and validating additional fighters and courses.

The existing executable completes the retained Pichu route at tick 447 and has
failure and cold-replay regressions. This is bounded evidence: movement observations
end at 446, detailed contact/inventory geometry at 180, and matrix parity remains
unverified. The retained route uses a calibrated seed. The two cold-boot Pichu recordings now
have qualified full Dolphin references and native parity with observed
initialization RNG and raw input history: pichu11-95 through tick 438 and
pichu21-90 through 190, each stopping at an explicit unsupported action-transition
guard. Current per-case frontiers and stops are recorded in
[ratchet-floors.json](native/coverage/ratchet-floors.json).
Phase 4 resolved the earlier rotation-service blocker without expanding into walking support. See the [phase 3 checkpoint](native/phase3-checkpoint.json)
and [recorded baseline](#recorded-baseline).

The retained replay/search APIs now share setup/package recipes with DTM validation,
but native startup remains Pichu-only. They retain restricted normalized controller
transport, a 447-tick horizon and a
256-record input limit. The separate DTM path supports raw SDK input and up to
10000 scene ticks; a 512-tick native-only capacity regression executes in both builds.
Fixture/comparison code now consumes reusable retained modules and runtime guards
use semantic capabilities. The remaining integrated asset and lifecycle adapters
are generalization tasks; accepting new controller bytes or compiling more callbacks
alone does not establish supported gameplay.

## Implementation rules

- Reuse original scheduler, animation, fighter, collision and target code where
  reachable. Retain gameplay joint transforms when suppressing rendered output.
- Isolate platform/asset/numeric adaptations. Unsupported paths must fail
  explicitly; a silent stub is not evidence of supported gameplay.
- Keep one simulation per process initially. Track mutable globals, allocation and
  asset-backed writes so snapshot/restore can follow early. Reset-and-replay is
  acceptable for the first executable.
- Use existing fixtures first. Capture new user cases to establish their reference;
  subsequent captures should resolve an implementation question or mismatch.
  The broad reference-capture campaign is retired ([archive.md](archive.md)); its
  frozen captures stay in `local/` and are pinned by the native tests.
- Port eagerly. Bring in a fighter's original gameplay code as whole translation
  units and decode its assets generically, rather than admitting one action at a
  time behind byte-exact allowlists. Explicit traps belong at excluded or
  unimplemented subsystem boundaries (rendering, audio, HUD display, CPU AI,
  hardware services), not around individual actions or command bytes. Bit-exact
  comparison of full qualified references then surfaces discrepancies: physics,
  action and shared-RNG state propagate most logic errors within a few ticks.
- Iterate from the first failure: run the full references, investigate the first
  divergence or unsupported path, fix at its source and revalidate, then raise the
  case's floor in `coverage/ratchet-floors.json` (see the
  [divergence loop](native/divergence-loop.md)). Use the reference frontier
  worklist to see which reached states and functions remain. Detailed reference
  tracing is driven by concrete uncertainty, not required before every port.
- Compiled code remains unvalidated. Behavior that no reference reaches, or whose
  effects do not reach compared fields, has no evidence regardless of how much
  code is ported; close those gaps with recordings that exercise the moveset and
  with additional observed fields, not by inferring coverage from linked symbols.
  Unpatched compiler-numeric differences (for example fused multiply-adds) appear
  as later logic divergences, so audit them rather than discovering them by
  bisection.
- Record source revision, commands, support limits and observed results with
  each executable milestone; validation is executed, not a hash of the sources. Keep game assets and build outputs
  ignored; use the repository `.venv` for Python tooling.

## Next milestones and acceptance

The sequence is contracts and inventory, boot movie and manual authoring, DTM
intake, first-divergence iteration, a second-fighter structure check, then Pichu
coverage closure. Inventory work and source-driven porting may proceed alongside
tooling when independent. Minimal configuration extraction belongs in the phase
that needs it; a broad rename or all-roster audit is not a prerequisite.

### Phase 1 Contracts and initial Pichu inventory

Status: implemented 2026-10-01. See the [contracts and commands](native/validation.md),
[Pichu work inventory](native/coverage/pichu.json) and
[qualification record](native/phase1-checkpoint.json). This adds tooling and evidence
organization; it does not expand the qualified gameplay or recording scope.

- Define versioned origin, validation-case, input, trace and result
  schemas. Keep source/runtime provenance separate from behavioral evidence.
- Adapt the retained Pichu success and failure fixtures to a common comparison
  interface, preserving the existing gates and each capture's observation limits.
- Catalog common and Pichu-specific motion states, callbacks, action scripts,
  articles, asset dependencies, numeric adaptations and unsupported guards.
  Start from the existing [fighter inventory](fighters.md) and source tables;
  investigate indirect dispatch and reachable branches rather than using imports
  or link success as a completeness test.
- Record implementation and evidence status independently, using the
  [coverage contract](#coverage-contract) below.

Acceptance: the schema describes both retained calibrated fixtures and future
cold-boot recording cases without relabeling the old fixtures. Success/failure cases
compare through the shared interface with their assertions intact. The initial
inventory identifies concrete next Pichu slices and unresolved reachability.

### Phase 2 Boot movie and manual recording

The [recording workflow](recording-workflow.md) is the authoring path. `scripts/inject_clock.py`
patches the chosen character's clock into `local/css-dtm/marth_boot.dtm`, a four-port boot
recorded from the project's Dolphin build; the user plays it, makes a savestate after the
stage starts loading, and records their run. Two Pichu demonstrations (`pichu11_95.dtm`,
`pichu21_90.dtm`) exist. The earlier automated
[savestate qualification](native/phase2-checkpoint.json) and the retired basis and conversion
experiments ([archive](archive.md#retired-recording-origin-experiments)) are historical.

- Supplied recordings stay as recorded: four-port DTMs, with no conversion or normalization.
- `scripts/recording.py` stores a recording under ignored `local/recordings/runs/` with
  a `provenance.json`, after checking game, port layout, clock-selected character and that
  every port matches `marth_boot.dtm` through the Start release (the cursor, A and Start
  inputs). Later inputs are the user's.
- Treat storage as provenance checking, not gameplay validation. Native startup
  reproduces supported initialization with phase-labeled RNG, not a CSS port or
  savestate deserializer; a post-startup seed cannot replace an initialization seed.

Acceptance (met): a recording extending the injected boot is stored with checked
provenance and without modifying the original. Phase 3 replays it and qualifies input
alignment and gameplay.

### Phase 3 Reusable DTM intake and reference capture

Status: implemented 2026-10-03 within the two-recording Pichu envelope. See the
[executable workflow](native/dtm-validation.md) and [checkpoint](native/phase3-checkpoint.json).
Both full references qualify: 842/1439 scene ticks, 717/1314 timer frames, and
11.95/21.90 seconds. Original controller conditioning matches every captured tick
in both native builds. Full native gameplay matches ticks 1–95, then explicitly
stops at `ftParts_JObjSetRotation` on tick 96. Phase 3 completion does not assert
full native gameplay parity; this is the starting discrepancy for phase 4.

- Ingest the stored four-port cold-boot DTM and its `provenance.json`.
  Validate format, clock/prefix, game/runtime/configuration identity and controller
  setup, then observe the actual fighter/course and startup boundary during replay.
  Add a versioned cold-boot origin contract without weakening the historical v1
  `clock_savestate` requirements. Reject incompatible or unrecognized starts with
  actionable reasons. Preserve originals; do not silently retime inputs or treat
  polls as observed game ticks.
- Implement a new registered gameplay capture runner through the
  [stable launcher](dolphin-launcher.md). Use `-Plan` before new invocations,
  preserve registered/executed runner versions, and keep Dolphin execution serial.
- Observe movie polls and actual consumed input at explicit simulation boundaries.
  Retain raw controller samples and test conditioning/history; do not derive ticks
  from a fixed poll ratio or inject values directly into fighter input.
- Generalize transport and execution bounds as needed for supplied cases: sticks,
  analog triggers, relevant buttons, record count and duration. Keep resource
  limits configurable and explicit. Valid transport can still reach unsupported
  gameplay; report that separately.
- Save reusable reference traces with required-field coverage, terminal or bounded
  endpoint semantics, artifact identities and reproducible capture commands.

Acceptance: a new Pichu recording becomes a replayable validation case without
hand-editing its timeline or writing a case-specific runner/comparator. Exercise
a recording beyond the old horizon or record limit, representative newly admitted
input values, origin mismatch rejection, and explicit truncated/incomplete evidence
handling. Distinguish a valid bounded gameplay clip from a complete course run.

### Phase 4 First divergence development loop

Status: tooling implemented 2026-10-03; longer-prefix acceptance subsequently met by the phase5 walking slice (see [phase5 checkpoint](native/phase5-checkpoint.json)).
See the [executable loop](native/divergence-loop.md) and
[bounded checkpoint](native/phase4-checkpoint.json). Acknowledged streaming,
verified caches/builds, inspection and four-family windowed diagnostics are available.
All 41 diagnostic events at ticks25–26 match with the required baseline preserved.
The bounded source-backed rotation fix reaches the next unsupported guard within
that same tick96 (walking action15), so the completed-tick matching interval stays
1–95. Per the agreed one-fix boundary, further walking support belongs to later
port work. That historical one-fix checkpoint did not meet the longer-matching-interval acceptance. The subsequent authorized phase5 walking port matches both cached Pichu cases through111 in optimized and sanitized builds, closing this acceptance gap.

- Expose a stable command interface for preparing a case, running native validation,
  inspecting failure and revalidating. Exact CLI names are implementation choices;
  documentation must show executable commands when the interface exists.
- Stream native records and stop at the first compared mismatch or unsupported
  path. Preserve the matched prefix and report missing records or protocol errors.
- Include case/build identity, last matched tick, first failing tick and phase,
  input coordinates, entity/action/callback context when available, expected/actual
  values (including float bits), and a reproduction command.
- Cache reference traces and prepared assets by their relevant identities. Native
  source changes require a fresh build, not a new Dolphin capture. Invalidate
  references when their movie/state/runtime/capture contract changes.
- Normally capture the requested lightweight reference interval once. Add expensive
  callback, collision, joint or RNG observations around a concrete discrepancy.
  Verify diagnostic instrumentation preserves the baseline observations.
- Measure build, asset preparation, capture, native execution and comparison costs
  separately. Use incremental builds and reuse immutable preparation where valid;
  keep cold native replay until measurement justifies a separate snapshot milestone.

Acceptance: a deliberate input/state discrepancy produces the correct earliest
observed failure and stops comparison; an unsupported callback produces a distinct
result. A real port/fix/revalidate cycle reaches a longer matching interval using
the cached reference. Missing evidence never becomes a pass. Existing relevant
regressions and optimized/sanitized comparisons pass after the fix.

### Phase 5 General fighter and course structure

Status: **complete for the bounded acceptance slice**. Both fighters use shared
setup/package recipes, generated native setup validation, semantic capabilities,
original gameplay code, reusable retained fixtures and source inventories. Both
Pichu DTM prefixes match through111, including walking. Mario matches continuously
through165 in optimized and ASan/UBSan builds: startup, landing, idle repeat,
dash/run/jump, aerial neutral special, fireball terrain bounce, first target
removal and fireball retirement. The full 64-run regression gate passes.

Mario's supplied movie also has a qualified full875-tick reference (12.50 seconds)
and full controller-conditioning parity, but native gameplay beyond165 is not
qualified. Detailed contact geometry remains native-only evidence. See the
[extension workflow](native/fighter-extension.md) and
[checkpoint](native/phase5-checkpoint.json) for the exact scope and artifacts.

- Separate shared simulation, host/numeric adaptations, asset preparation, fighter
  definitions, course definitions, intake/capture, comparison and case data.
  Extract reusable logic from route tests into modules that case data can consume.
- Keep selection, active fighter/form, costume and course identities distinct.
  Define fighter-specific callbacks/assets/articles separately from course geometry
  and stage behavior. Future transformation or stage mechanics must fit these
  boundaries without being implemented in advance.
- Replace route-number switches in the main execution path with semantic capability
  declarations and runtime invariants. Audit each guard before changing it;
  preserve fail-explicit behavior and historical fixture assertions.
- Add a small second-fighter case using the same workflow. Mario is the default
  candidate because startup evidence exists; document a concrete dependency or
  user-fixture reason if another fighter is chosen. Qualify its recording
  and port startup, basic movement and one attack with observable gameplay effects.

Acceptance: both fighters/courses use the same intake, validation and report
commands, with shared behavior implemented once and differences represented by
configuration or actual fighter/course code. Both regression sets pass. The second
fighter has only the support demonstrated by its slice, not a full-moveset claim.

### Phase 6 Close the Pichu gameplay inventory

- Port remaining source-derived slices, then use user recordings and targeted
  recordings to validate their reached behavior. Prioritize common movement and
  input transitions, attacks/specials/articles, collision and timing branches,
  shared RNG effects, then completion/failure edge cases.
- Cover conditions as well as action names: facing, analog thresholds, ground/air,
  landing/cancellation, hitlag, platform/ledge/wall interactions, projectile
  lifetime, self-damage, and outcome ordering where reachable in this course.
- Resolve gameplay couplings such as magnifier damage under the existing narrow
  HUD boundary. Close geometry evidence gaps where needed to validate newly
  supported contacts; do not treat final target counts as sufficient geometry proof.
- Add each qualified case to regressions and update the inventory with source
  anchors, observed branches, required-field coverage and remaining uncertainty.

Acceptance: every inventory entry in the declared Pichu/course/setup envelope has
an implementation and validation disposition or a justified exclusion. Each
reachable behavior family has an implementation and matched representative evidence.
Reachable unsupported paths, missing evidence and unknown reachability keep affected
areas open. Representative DTMs and focused branch cases pass strict comparison
and relevant regressions.
A finite corpus does not prove every possible trajectory; report unobserved branches
and numeric limits explicitly instead of claiming universal parity.

## Recording and validation contracts

The authoring flow is `marth_boot.dtm`, clock injection, manual continuation, stored
four-port DTM, cached Dolphin reference, native comparison. `provenance.json` is
authoring provenance, not yet a native validation case. Phase 3 provides a versioned
runtime-validated cold-boot origin association while preserving the old calibrated and savestate contracts.

The pinned Dolphin source continues playback into recording at EOF when Movie
Read-Only Mode is off (`MovieManager::CheckInputEnd` / `EndPlayInput` in
[Movie.cpp at the pinned revision](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Movie.cpp)).
This source behavior is not a measured manual round trip. Retain the complete
startup input prefix and establish consumed-input coordinates by observation.
Native startup replays supported game initialization and gameplay inputs; it does
not port CSS navigation or deserialize emulator state. Supply RNG at its observed
initialization phase, before the corresponding startup consumers.

| Artifact | Required meaning |
|---|---|
| Boot movie | `marth_boot.dtm` hash and the Start-release prefix length; clock-profile hashes; observed character/course setup evidence separate from predictions |
| Recording submission | Original four-port cold-boot DTM with its hash, clock-selected character and prefix association (`provenance.json`); pending replay validation |
| Validation case | Immutable DTM and runtime-validated origin identities, required fields, requested interval and terminal expectations |
| Input timeline | Raw samples with port/poll coordinates, observed consumption boundaries and relevant controller history; no assumed movie-frame or poll-to-tick equivalence |
| Reference trace | Versioned typed fields, explicit phases and counters, field/interval coverage and stable entity identities; raw pointers are not cross-runtime identities |
| Native result | Build/package identity, observed interval, matched prefix, outcome, first failure and reproduction command |
| Coverage record | Source-defined behavior, implementation status, observed cases/conditions and unresolved or excluded paths |

Compare supported gameplay integers/flags and float bits strictly. Tolerances may
explain differences but cannot turn a mismatch into parity. Include input/history,
action/animation, movement, collision state, targets/articles, RNG, timing and
outcomes as required by the slice; add deeper geometry and callback observations
when needed. Missing required fields or intervals are incomplete evidence. Keep
movie polls, scene ticks, eligible gameplay ticks and match timer coordinates
distinct, including the boot prefix before gameplay begins.

Result categories must distinguish matched bounded interval, matched terminal run,
invalid/incompatible case, initialization mismatch, input alignment mismatch,
gameplay divergence, unsupported native path, incomplete reference, and execution
or protocol failure. A bounded match does not assert course completion. Early
terminal behavior is compared to the reference, not automatically accepted.
The first divergence is the earliest difference in the observed fields and phases,
not a claim to have located an unobserved underlying cause.

## Coverage contract

Maintain a source-based inventory from the beginning, not only a log of DTM failures.
Each entry records source anchors and dependencies, applicable fighter/course/setup,
reachable conditions or the unresolved reachability question, implementation status,
tests/cases and exact evidence boundaries, and the next actionable gap.

Implementation statuses distinguish missing, partial, implemented and justified
out-of-scope/unreachable behavior. Evidence separately distinguishes unobserved,
native-only regression, Dolphin-observed, matched for named cases, and divergent.
Compiled code is not validated code; observed actions are not complete branch
coverage. Do not infer completeness from a percentage of functions or linked symbols.

Pichu closure is scoped to its normal Target Test course and explicitly qualified
origin/setup envelope. Additional costumes, seeds or setups require their own
coverage disposition. The initial workflow deliberately uses a consistent origin;
future origin variants can extend that envelope without changing the intake model.

## Documentation and execution handoff

Keep this file authoritative for scope and phases. The [native README](native/README.md)
describes implemented commands and current support; historical checkpoints and
registered runners retain their identities. Add focused instructions for validating
a supplied recording, investigating a divergence, extending a fighter, and qualifying
a new origin as those workflows become executable. Link case evidence and inventory
entries so an agent can choose a concrete slice without reconstructing prior chats.

Use the repository `.venv`, ignored local game/state/movie/capture data, and ignored
build outputs. Track schemas, reproducible recipes, provenance manifests, coverage
and bounded reports. Store recording metadata without silently claiming runtime
compatibility; validation requires an observed runtime/configuration envelope. Preserve old captures and
use adapters rather than rewriting their evidence to fit a stronger contract.

At each implementation milestone, update support/coverage and run the relevant
fresh-build behavioral gate plus focused checks. Validation tooling must test its
own rejection and mismatch paths. Native snapshots, multi-world execution, worker
scaling, full-roster coverage and additional recording origins follow separately;
they do not block this workflow or expand the gameplay scope.

The divergence loop is ready for subsequent port work. The ratchet floors record
each cached case's matched prefix and next unsupported stop, and the frontier
worklist lists the reached states and missing functions beyond it. Use the loop to develop the next gameplay slice;
reference capture and input qualification need not be repeated for native edits.
Phase 4's longer-prefix proof is supplied by the phase5 walking port. Phase 5 is
complete for its bounded acceptance; current per-case frontiers are recorded in
`native/coverage/ratchet-floors.json`.

## Recorded baseline

The [native checkpoint log](native/README.md) preserves executable and asset
evidence. [Controller-driven gameplay](native/wait-integrated-input-checkpoint.json)
returns 140 ticks from cold Pichu startup with original scene, map, target and
fighter scheduling. Input enables at 85 and the timer starts at 125. X presses at
126, original KneeBend enters at 126 and JumpF at 129, and X releases at 136.
Optimized and ASan/UBSan checks pass, including 30 rejection checks and 18 focused
regressions. With the declared calibrated seed, supported float bits, action,
animation, velocity, RNG, all 80 input bytes and gameplay timing match both
retained references exactly. This qualifies the bounded unpaused human jump fixture.

The [first-target checkpoint](native/wait-integrated-target-checkpoint.json)
records identical 150-tick optimized and ASan/UBSan output, first-target removal
through original collision/Mato callbacks, 14 malformed-data checks and 22 focused
regressions. All compared gameplay fields and shared RNG match four retained
references through150; 606 initialized interaction fields match the paired
projectile captures at148–150.
Original damage-digit shake calculations preserve shared RNG while display output
stays omitted. [Cold replay branching](native/wait-replay-runtime-checkpoint.json) passes
A/B/A through140 in both builds using immutable seed/input tokens and fresh
processes; it establishes repeatability without an engine-memory snapshot. Sources
are attested at session creation, runtime artifacts on every request; median
neutral140 total requests take 102ms optimized/188ms sanitized during concurrent qualification checks.
[One-stock failure](native/wait-integrated-failure-checkpoint.json) now matches
paired original references through177, including shared RNG: death176, failure177
and stable native178. [Bounded target search](native/wait-target-search-checkpoint.json)
compares B90 versus noB from prefix89 through150; scores are nine/ten targets,
with three A/B/A rounds and both builds passing. B90 retains the original oracle;
noB has native-path/determinism checks only.
The [course replay/search MVP](native/wait-course-replay-search-checkpoint.json)
now exposes the [retained Pichu course](native/wait-integrated-route447-checkpoint.json)
through terminal-aware cold replay and finite input search. Original success447
and failure177 match the retained core/RNG references; movement through446, ten
target callbacks and geometry through180 retain their recorded limits. Both builds
pass three A/B/A rounds, reverse scoring, early-terminal/prefix/provenance guards,
the example CLI and earlier regressions. Unsupported native paths remain explicit
and unscored. Median complete447 cold requests take ~466ms optimized/~565ms
sanitized, including hashes, startup, replay, output and parsing under shared
qualification load. This qualifies a useful bounded Pichu slice. Full movesets,
other courses and worker scaling follow; later contact/inventory geometry remains
unobserved.

Compare supported gameplay strictly, with first-divergence diagnostics. Known
mismatches can coexist with unrelated development but disqualify affected search
results. Measure partial stepping and restore costs early, label the exact workload
and missing systems, and reserve whole-course speed claims for a complete workload.
Full movesets, all courses and worker scaling follow a useful supported slice.
