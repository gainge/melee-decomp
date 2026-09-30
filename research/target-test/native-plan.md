# Bounded native Target Test implementation

## Scope

The MVP is **unpaused human fighter gameplay and game physics**.

- **Core:** input, action transitions, animation timing, movement, collision,
  targets, counts, completion/failure and timing. Item-system support is limited
  to targets and supported fighter attacks/projectiles.
- **Excluded:** pause/unpause, CPU AI, general item behavior (including spawning
  and pickups), rumble, and presentation-only audio, rendering, UI and bonus-stat
  output fidelity. Pausing adds no benefit to the input-search objective; rumble
  is controller feedback with no in-game effect.
- **Dependency boundary:** retain auxiliary computations only when they affect
  supported gameplay state, timing or shared RNG, implementing only the behavior
  required by supported fighter and physics paths. Engine dependencies must not
  expand the scope; excluded features must not become milestones or acceptance
  criteria.

Current direction, authorized 2026-09-27. This plan supersedes the sequencing in
the retired feasibility assessment, orchestration notes, reference-capture handoff
and task ledger, which are summarized in [archive.md](archive.md). Their evidence and
unresolved fidelity limits remain valid within their recorded revision and scope;
their reference-first gates are not prerequisites for native implementation.

## Goal and first boundary

Build a native, headless Break the Targets simulator for high-throughput input
branch search. Dolphin is a targeted regression oracle. The first deliverable is
a reproducible native executable that loads real assets, initializes one
fighter/course and advances neutral gameplay ticks while emitting state.
Initialization or component execution alone is progress, not a completed gameplay
step. No throughput or frame-exact claim follows from compilation.

The first checkpoint is one real asset path executing through original engine
code on the host, plus a compile/link attempt at fighter initialization with
specific blockers recorded. Refresh only the host probes needed for that work.
Prefer Pichu's existing evidence unless concrete dependency costs favor Falcon;
do not reopen all-course research. Decide between typed 64-bit asset conversion
and a 32-bit compatibility build from that asset path. If neutral ticks require
another subsystem at this checkpoint, retain the runnable component and exact
commands, keep the gameplay milestone pending, and scope that subsystem as the
next implementation slice. Do not substitute a new verification campaign for
the executable work.

## Implementation rules

- Reuse original scheduler, animation, fighter, collision and target code where
  reachable. Retain gameplay joint transforms when suppressing rendered output.
- Isolate platform/asset/numeric adaptations. Unsupported paths must fail
  explicitly; a silent stub is not evidence of supported gameplay.
- Begin with one simulation per process. Track mutable globals, allocation and
  asset-backed writes so snapshot/restore can follow early. Reset-and-replay is
  acceptable for the first executable.
- Use existing fixtures first. Investigate the first concrete divergence and add
  a Dolphin capture only when it resolves an implementation question or mismatch.
  The broad reference-capture campaign is retired ([archive.md](archive.md)); its
  frozen captures stay in `local/` and are pinned by the native tests.
- Record source revision, commands, support limits and observed results with
  each executable milestone; validation is executed, not a hash of the sources. Keep game assets and build outputs
  ignored; use the repository `.venv` for Python tooling.

## Next milestones and acceptance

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
