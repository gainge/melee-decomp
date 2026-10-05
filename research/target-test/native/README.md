# Native Target Test simulator

A headless Linux x86-64 build of Melee's Break the Targets gameplay that runs the
original engine source (`src/`, `libs/`) against real game assets. Its purpose is
high-throughput input branch search; Dolphin supplies targeted regression evidence.

Scope, sequencing and acceptance live in the [bounded native plan](../native-plan.md);
this page documents what exists, how to run it and where the evidence is. The MVP
is **unpaused human fighter gameplay and game physics**. Pause/unpause, CPU AI,
general item behavior, rumble, the HUD and presentation-only audio/rendering/UI
output are excluded, and auxiliary computations are kept only when they affect
supported gameplay state, timing or shared RNG. HUD code is display-only and is
retained only as narrowly as its gameplay effects require
([HUD boundary](../native-plan.md#hud-boundary)).

Phase 1 of the [next milestones](../native-plan.md#next-milestones-and-acceptance)
now provides [validation contracts and retained-case commands](validation.md),
a [Pichu work inventory](coverage/pichu.json), and source/build inventory tooling.
Phase 2 uses a [clock-patched boot movie](../recording-workflow.md): inject the
character clock into `marth_boot.dtm`, record in Dolphin, then store the DTM.
Phase 3 now provides the [cold-boot DTM workflow](dtm-validation.md) and
[qualification checkpoint](phase3-checkpoint.json). Both Pichu demonstrations have
full successful Dolphin references and full controller-conditioning parity;
native gameplay matches pichu11-95 through its terminal tick842 (course completion) and
pichu21-90 through tick574, where the unported `ftCo_LandingFallSpecial_Enter` stops it.
Current floors live in [coverage/ratchet-floors.json](coverage/ratchet-floors.json). The [first-divergence loop](divergence-loop.md)
provides acknowledged streaming, cached preparation, verified incremental builds,
and qualified callback/collision/joint/RNG diagnostics. The historical
[phase4 checkpoint](phase4-checkpoint.json) is preserved; the subsequent
[phase5 checkpoint](phase5-checkpoint.json) supplies the longer-prefix proof.
The [fighter extension workflow](fighter-extension.md) describes shared setup,
asset and fixture boundaries. Phase5 is complete for its bounded acceptance:
Mario matches through165, including fireball bounce and the first target removal,
in optimized and ASan/UBSan builds. Its full875-tick reference remains available
for future slices; later native gameplay is not qualified.
The earlier [Phase 2 checkpoint](phase2-checkpoint.json)
preserves the retired savestate experiment's bounded evidence.
Gameplay support below describes the existing bounded harness; authoring tooling
does not imply additional moveset coverage.

## Current state

The retained slice below is **Pichu on the Pichu Break the Targets course**, started cold
from the asset files with the calibrated initial seed fixture (not menu/profile
initialization parity). One process runs original scene, stage, item, map, target and
fighter startup, then original scheduler ticks, driven by a controller timeline.
The clock-origin short case additionally uses the observed pre-initialization
seed and startup prefix; its qualification ends at tick 110.

Mario uses the same cold backend with its own assets and course callbacks. Its
qualified slice includes startup/landing/wait, dash/run/jump, aerial neutral
special and the first fireball target hit through165. See the
[fighter extension workflow](fighter-extension.md) for its boundaries.

| Capability | Behavior |
| --- | --- |
| Startup | Fall from spawn (action 29), floor contact and Landing at tick 25, Wait at 55; intro/OnStart/Go complete with input enabled at 85, HUD at 124, timer at 125 |
| Retained normalized controller input | Port 0, buttons A/B/X/Y/R, canonical 80-step cardinal main stick or the (51,61) diagonal, other axes neutral, at most 256 records, horizon 1..447. Original fighter input conditioning and history run; no fighter state is injected |
| Cold-boot DTM input | Four-port SDK samples with observed movie/queue provenance, original HSD conditioning/history, up to 10000 scene ticks; 512-tick native-only capacity check. Pichu recordings match gameplay through842 (terminal)/574 and Mario through175 (current ratchet floors); see [DTM support](dtm-validation.md) |
| Jump fixture | X press at 126, KneeBend at 126, JumpF at 129, X release at 136; 140 ticks |
| First target | Thunder Jolt removes target slot 199 through original projectile collision and Mato callbacks at tick 150, leaving nine targets |
| Failure | Bottom death at tick 176, failure at 177 (timer 52), stable native tick 178; one stock |
| Completion | The retained route breaks all ten targets and completes at tick 447 (timer 322) |
| Cold replay | `CourseSession` binds immutable seed/input tokens to a fresh process per restore. Terminal-aware: a failing branch stops at 177 even when 447 was requested. Live requests are bounded: a request through 176 returns exactly 176 ticks |
| Search | `course_search.py` scores finite named input branches from a checkpoint by targets remaining and original timer; native errors receive no score |

Evidence behind these rows is recorded in the [checkpoint files](#checkpoint-index):

- Supported float bits, action, animation, velocity, shared RNG, all 80 input bytes
  and gameplay timing match retained Dolphin references. Success447 compares four
  references at every tick 1..447; failure177 compares paired references through 177.
  Movement oracles end at 446. Detailed generic Item/joint geometry is oracle-backed
  at 97 boundaries through tick 180 only.
- Optimized and ASan/UBSan builds produce identical results in the qualified suites
  (`ASAN_OPTIONS=detect_leaks=0`; leak detection is not qualified).
- Median whole cold-request costs under shared load, including hashing, startup,
  replay, output and parsing: completion447 about 466 ms optimized / 565 ms
  sanitized, failure177 about 342 ms / 427 ms. These are not engine-only throughput
  or scaling claims.
- Older input-prefix APIs keep their bounds. `replay.py`: neutral prefix through 125
  and X126..135 with release at 136, through 140 (the neutral 126..140 branch has
  determinism checks only). `target_search.py`: fixed prefix 89, B90 versus no B,
  scored at tick 150 (nine versus ten targets); only B90 has a retained oracle.

### Not supported or unverified

- Other fighters, other courses, full movesets and arbitrary input timelines. Accepted
  controller bytes may still reach an unsupported native path; those fail explicitly
  and are never scored. Only the retained route and the listed branches have oracles.
- Contact/inventory geometry after tick 180 and particle inventories are unobserved;
  later Normal-effect RNG is compared only through shared seeds and gameplay state.
- Dolphin matrix parity is unverified: the skeleton and pose components have no matrix
  oracle, and host floating point is not claimed bit-identical to Gekko paired-single
  arithmetic beyond the proved consumers in `numeric_math.py` and `sdk_math.py`.
- No engine-memory snapshot or same-process reset: restore is cold replay in a fresh
  process. Throughput, worker scaling and whole-course speed are unmeasured.
- Menu, profile, OS timer/queue and hardware/movie polling equivalence; the input
  transport is a declared controller boundary.
- Excluded MVP features (pause, CPU AI, general items, rumble, display and audio
  output) are omitted at narrow output sinks or fail explicitly.

## Build and run

Run from the repository root with GCC and the repository `.venv` (see
[AGENTS.md](../../../AGENTS.md)). Game assets are read from the ignored asset root
`research/target-test/local/extracted/files`
([baseline.md](../baseline.md#asset-extraction-reproduction)); build outputs go under
ignored `build/`.

`build_skeleton.py` builds three executables into `--out` (default
`build/native-skeleton`): `skeleton`, `wait-transition-probe` and `scene-start-probe`.
Gameplay runs use `scene-start-probe --integrated-course-probe` (at most 447 ticks)
or `--dtm-course-probe`; the drivers below set them. Its other flags select component
probes.

```sh
.venv/bin/python -B research/target-test/native/build_skeleton.py --out build/native-course-replay
.venv/bin/python -B research/target-test/native/build_skeleton.py --sanitize --out build/native-course-replay-sanitize
```

### Builds and staleness

Sessions pin the executable, its `build-report.json`, the generated packages and the
session's own code on every request; the build report records the git `revision`
and compile/link results but no source hashes. Editing `src/` never stops a session:
the executable simply keeps the behavior it was built with, so **rebuild after
source changes**. An older build report that still carries a `source_sha256` ledger
produces a single `RuntimeWarning` when its recorded hashes differ from the tree
(the executable may predate the tree); that is advisory only.

Behavior is validated by running the retained comparisons below (Dolphin capture
comparisons, A/B/A determinism, optimized versus sanitized builds), not by hashing
sources. `build/native-course-replay` (optimized) and
`build/native-course-replay-sanitize` are the builds the commands below use. Most
test defaults still point at older directories (`build/native-skeleton`,
`build/native-route447`, `build/native-failure`, ...), so **always pass
`--executable`**; [`gate.py`](#behavioral-gate) always does.

### Behavioral gate

`gate.py` is the safety net for match-preserving `src/` cleanups: host GCC compiles
`src/`, so a cleanup that keeps the PPC bytes can still change native behavior. It
rebuilds the harness from the current tree and runs the retained Dolphin-capture,
A/B/A and optimized-versus-sanitized comparisons against the fresh build. Nothing is
hashed and nothing is written outside `--out-root` (default `build/`).

```sh
.venv/bin/python -B research/target-test/native/gate.py           # both builds, all tests
.venv/bin/python -B research/target-test/native/gate.py --quick   # optimized build, core subset
.venv/bin/python -B research/target-test/native/gate.py --skip-build --build-dir build/native-gate
.venv/bin/python -B research/target-test/native/gate.py --list
.venv/bin/python -B research/target-test/native/gate.py --only route447 failure
```

- Builds go to `<out-root>/native-gate` and `native-gate-sanitize` via
  `build_skeleton.py`; existing build directories are never touched. Reports and
  logs go to `<out-root>/native-gate-runs/<timestamp>/`. `--jobs N` bounds the
  parallel tests, which use separate report paths.
- `--quick` covers validation contracts/retained cases, course replay
  (success447/failure177, A/B/A), the cold backend,
  B90 target search, route447, failure, first-target hit, fighter hit to 171 and
  the platform/ground numerics. The default adds the remaining route, hit, startup,
  input, replay and search verifiers on both builds and compares the builds with
  `--compare-executable` where a test supports it.
- Output is per-test PASS/FAIL with duration and the log tail of failures. Exit
  status is nonzero on any build or test failure. A stale-source `RuntimeWarning`
  is reported in one line; it does not occur after a fresh build.
- Covered: the Pichu course slice with retained oracles (the route, failure, first
  target, fighter hits through 171, B90 search). Not covered: other fighters or
  courses, moves without captures, geometry after tick 180, Dolphin matrix parity
  and sanitizer leak detection. A passing gate is silent on those paths.
- The `numeric_audit` test compares every compiled original function's fused
  multiply-adds, square-root sequences and math calls with the original objects
  ([floating-point fidelity](fighter-extension.md#floating-point-fidelity)).
- Excluded: `test_native.py`, which needs the scalar component from `build.py`
  rather than the gameplay build (`build.py` then `test_native.py --executable
  build/native-target-test/animation`). The pose/skeleton/Wait component tests run but
  have no Dolphin oracle, so they are regression checks only.

### Course replay and search

```sh
E=build/native-course-replay/scene-start-probe
A=research/target-test/local/extracted/files
.venv/bin/python -B research/target-test/native/test_integrated_course_backend.py --executable $E --asset-root $A --stdout-dir build/scratch/backend-out --report build/scratch/backend.json
.venv/bin/python -B research/target-test/native/test_course_replay.py --executable $E --asset-root $A --rounds 3 --report build/scratch/course-replay.json
.venv/bin/python -B research/target-test/native/test_course_search.py --executable $E --asset-root $A --rounds 3 --report build/scratch/course-search.json
.venv/bin/python -B research/target-test/native/course_search.py --executable $E --asset-root $A --family research/target-test/native/course_search_example.json --report build/scratch/example.json
```

- The backend test compares the cold backend against original success447/failure177
  and the bounded 176 request; it reads the pinned captures below.
- `test_course_replay.py --unit-only` runs only the transport/parser guards and needs
  no executable or assets. Add `--compare-executable <sanitized build>` to the
  full runs to compare two builds.
- `course_search_example.json` selects completion over natural failure. Python callers
  build `ControllerRecord` values, call `CourseSession.run`, checkpoint a live result
  and evaluate named `Branch` suffixes with `course_search.search`.

### Other verifiers

Each takes `--executable`, `--asset-root` and `--report`, and passes against the
qualified build.

| Test | Covers |
| --- | --- |
| `test_integrated.py` | Shared stage/item/fighter startup before any tick |
| `test_integrated_tick.py`, `test_integrated_landing.py`, `test_integrated_intro.py` | Neutral ticks; floor contact through Landing/Wait; intro through timer activation |
| `test_platform_numeric.py`, `test_ground_numeric.py` | Moving-platform and ground numeric parity |
| `test_integrated_input.py` | Controller-driven KneeBend/JumpF/X release through 140 |
| `test_integrated_target.py` | First projectile target hit through 150 |
| `test_integrated_failure.py` | One-stock bottom death and failure timing through 178 |
| `test_integrated_fighter_hit.py`, `test_integrated_fighter_hit171.py` | Fighter hits and hitlag through 160; second hit and L-cancel landing through 171 |
| `test_integrated_route188.py`, `..214`, `..315`, `..399`, `..447` | The retained route through 188, 214, 315, 399 and completion 447 |
| `test_replay.py`, `test_target_search.py` | Input-prefix replay (through 140); B90/noB target search (through 150) |
| `test_course.py`, `test_scene.py` | Target-stage initialization; Pichu scene startup |

The route, fighter-hit and first-target verifiers also accept `--candidate` to
diagnose retained stdout without executing it; a candidate diagnosis can never
establish a pass.

Component tests use other executables from the same build directory:
`test_neutral.py` and `test_transition.py` take `wait-transition-probe`;
`test_fighter.py`, `test_skeleton.py` and `test_wait.py` take `skeleton`.
`test_native.py` uses the scalar animation component built by `build.py` (default
`build/native-target-test`), and its synthetic cases need no game assets.

### Reports and checkpoints

The committed `*-checkpoint.json` files in this directory are frozen records. No
test defaults `--report` into this directory, but earlier documented commands wrote
there. Write reports under `build/` (or another scratch directory) so a run cannot
overwrite a committed checkpoint.

### Pinned Dolphin captures

Oracle-backed tests read retained Dolphin captures from
`research/target-test/local/captures/<name>/result.json` through
[`reference/capture.py`](../reference/capture.py) (`CAPTURE_ROOT`), each pinned by
SHA-256. The capture list, which tests read which capture, and the extracted decoders
are in [reference/README.md](../reference/README.md). Unit and synthetic cases run
without captures.

## Architecture

The native code is a thin host layer around unmodified engine source. `build_*.py`
select the original functions to compile and generate glue (typed adapters and
unsupported-path stubs that trap); `prepare_*.py` convert real assets to typed 64-bit
packages; the `.c` files adapt platform edges only.

Design rules:

- **Reuse original code.** Scheduler, animation, fighter, collision, item and target
  code run as written; adaptations sit at pointer width, assets, numerics and output.
- **Explicit unsupported paths.** A branch outside the qualified slice fails loudly;
  a silent stub is not evidence of supported gameplay. Output-only work (rendering,
  audio, rumble, display objects) uses narrow sinks that cannot alter gameplay,
  scheduling or shared RNG.
- **Typed assets, not pointer trees.** Original archive bytes stay as stream storage;
  relocated data is converted to typed host records and checked against source
  descriptors. Mandatory corruption cases reject malformed packages.
- **One simulation per process.** Restore is cold replay of an immutable token. Tokens
  bind seed, inputs, binary, packages and raw-prefix hashes; runtime
  artifacts are hashed on every request. Source-tree staleness is an advisory warning.
- **Numerics.** SDK C alternatives replace Gekko assembly, with the proved matrix,
  vector, trig and FMA ordering only where a supported consumer needs it.

### Native sources

| File | Role |
| --- | --- |
| `host.c`, `host.h`, `package.h` | Host runtime: scheduler initialization, failure reporting, RNG and procedure traces, mode flags, package reading |
| `skeleton.c` | Costume-space skeleton component and the probe entry point for all gameplay modes |
| `skeleton_services.c` | Null-only render/constraint services; non-null calls and drawing trap |
| `animation.c` | First scalar component: original FObj evaluation through original GObj procs |
| `scene_plco.c` | Pointer-width boundary for the real `PlCo.dat` common-data table |
| `course.c`, `course_target.inc` | Typed `GrTPc` adapter for original target-stage initialization; read-only target observations keyed by creation serial |
| `status_native.c`, `startup_aux.c` | Typed startup banner timing graphs (JObj/AObj/FObj only) whose end callbacks enable input and start the match clock; asset typing for startup bookkeeping |
| `controller_native.c` | Controller timeline transport into original fighter input |
| `item_native.c`, `projectile_native.c/.h`, `projectile_thunder.c`, `projectile_linked.c` | `ItCo.usd` fields and Mato table identities; typed Pichu projectile data; Thunder Article and linked Thunder Jolt gameplay joints |
| `effect_native.c`, `effect_generic.inc` | Generic effect banks (descriptors, textures, lazily decoded models) that original generator/particle bodies step for shared RNG and lifetime |
| `msl_math.h` | Routes skeleton `sqrtf` and trig to the original MSL/Melee routines ([floating-point fidelity](fighter-extension.md#floating-point-fidelity)) |
| `hud_rng.c` | Damage-digit shake, death and stock-loss HUD calculations retained only because they consume shared RNG; display output omitted |
| `overlay_native.inc`, `wait_boundary.c` | Host cells for the original colour-script interpreter; asset handoff for the original Wait selector |

### Python drivers

| File | Role |
| --- | --- |
| `build.py` | Builds the scalar animation component |
| `build_skeleton.py` | Builds `skeleton`, `wait-transition-probe` and `scene-start-probe`; writes `build-report.json` with revision, compile and link records |
| `build_tick.py`, `build_outcome.py`, `build_fighter_hit.py`, `build_projectile.py`, `build_thunder.py`, `build_landing.py` | Original-source closures for the integrated tick, failure/completion, fighter hitboxes, Thunder Jolt, aerial Thunder and landing effects |
| `prepare_assets.py`, `prepare_skeleton.py`, `prepare_fighter.py`, `prepare_wait.py`, `prepare_stage.py`, `prepare_status.py`, `prepare_effect.py` | Convert Wait1 motion, the Pichu skeleton, fighter attributes, Wait/neutral fields, `GrTPc` spawn and collision, startup status animation and effect generators to typed packages |
| `course_replay.py` | `CourseSession`, `ControllerRecord`, immutable tokens; fresh-process replay with terminal awareness |
| `course_search.py` | `Branch` families scored from a token; CLI over a JSON family |
| `replay.py`, `target_search.py` | Older bounded input-prefix (140) and B90/noB target (150) wrappers |
| `course_fixtures.py` | Pinned retained fixtures for course API qualification |
| `numeric_math.py`, `sdk_math.py`, `platform_numeric.py` | Proved MSL trig, FMA order and SDK matrix/vector operations; moving-platform numeric snapshots |
| `fma_contraction.py`, `fma_sites.py` | Site-verified MWCC contraction of compiled copies (`coverage/fma-contraction.json`); original fused-instruction operand data flow |
| `math_runtime.py`, `numeric_audit.py` | Original math routing shared by every compile of original source; per-function numeric audit against `build/GALE01/obj` and `coverage/numeric-allowlist.json` |
| `test_*.py` | Verifiers listed above |

## Checkpoint index

The `*-checkpoint.json` files are frozen records of executable milestones: build
identity, commands, results, limits and asset/package identity as of their date.
A later record can supersede an earlier one's stated limits (older files list
completion or search as pending); the course replay/search record reflects the
current supported slice. File names are `<name>-checkpoint.json`.

| Group | Names |
| --- | --- |
| Current supported slice | `wait-course-replay-search` (cold replay/search MVP: completion447, failure177, bounded 176); `wait-integrated-route447` (retained full course through completion) |
| Route verifiers | `wait-integrated-route188`, `wait-integrated-route214`, `wait-integrated-route315`, `wait-integrated-route399` (retained route through 188/214/315/399); `wait-integrated-fighter-hit` (first fighter hit 157, hitlag release 160); `wait-integrated-fighter-hit171` (attack loops, hits, L-cancel through 171) |
| Gameplay milestones | `wait-integrated-startup` (stage/item/fighter startup); `wait-integrated-neutral`, `wait-integrated-landing`, `wait-integrated-intro` (neutral ticks, Landing/Wait, intro through timer); `wait-integrated-input` (KneeBend/JumpF through 140); `wait-integrated-target` and `wait-integrated-target-implementation` (first target through 150); `wait-integrated-failure` (death176, failure177, native178); `wait-platform-numeric` (60-tick moving-platform parity) |
| Replay and search | `wait-replay`, `wait-replay-runtime` (input-prefix A/B/A through 140; runtime hash validation); `wait-target-search` (B90 versus noB) |
| Scene startup steps | `wait-scene-start`, `-plco`, `-fighter-table`, `-fighter-load`, `-fighter-attrs`, `-spawn`, `-action-table`, `-costume`, `-ftjobj`, `-motion-archive`, `-part-tree`, `-parts`, `-animation-metal`, `-visibility`, `-dynamics`, `-pichu-onload`, `-startup-fall`, `-startup-motion`, `-startup-hurtbox`, `-startup-camera`, `-startup-reset`, `-startup-attrs`, `-startup-ecb`, `-startup-spawn-resets`, `-startup-collision`, `-course-init`, `-target-constructor` (incremental original Pichu scene, fighter, target-stage and Mato construction ahead of the integrated startup; a leading `-` abbreviates the `wait` prefix) |
| Stage and collision boundaries | `wait-stage-boundary` (typed spawn, camera, blast values); `wait-collision-runtime`, `wait-island-collision` (original island and collision sweep) |
| Wait, transition and neutral boundaries | `wait`, `wait-motion`, `wait-transition`, `wait-blend`, `wait-command`, `wait-neutral`, `wait-input-physics` |
| Components | `checkpoint` (scalar animation), `skeleton-checkpoint` (Pichu skeleton and Wait1), `fighter-checkpoint` (fighter pose and attributes) |

### Provenance note

The checkpoint JSONs record results and limits only. They no longer carry source,
script, test, document, evidence-file or build-artifact hashes, and validation does
not depend on them. What remains are game-asset and package identity, functional
determinism and result hashes (state, stdout, controller, prefix and comparison
digests) and pinned capture `result.json` hashes. Earlier versions with the
provenance hashes are recoverable from commit
`75306a3029c8f09605bc88f7fbea678f39757eea`. Paths under
`research/target-test/local/` inside these files, and legacy labels, come from before
the reference-tooling cleanup and are frozen. Scripts, tests and documents removed
since (Dolphin runners, audit/build chains, task packets) are recoverable with
`git show 75306a3029c8f09605bc88f7fbea678f39757eea:research/target-test/<path>`;
see [archive.md](../archive.md). Retained Dolphin captures are read through
`reference/capture.py` and pinned per `result.json` hash
([reference/README.md](../reference/README.md)).

## Known limits and next work

- Full movesets, other courses and worker scaling follow the current Pichu slice
  ([plan](../native-plan.md#next-milestones-and-acceptance)). Results for any new
  branch stay diagnostic until an oracle or strict comparison covers them.
- Contact, victim and inventory geometry after tick 180 is unobserved. New Dolphin
  captures should target the first concrete divergence, not a broad campaign.
- The retained oracles were captured through a calibrated startup path. Re-capturing
  them through the CSS/RNG Dolphin path is follow-up work
  ([reference/README.md](../reference/README.md#follow-up-worth-doing)); new pins are
  needed before replacing existing captures.
- Throughput claims need a labeled workload and measured restore costs; today's
  numbers are whole cold requests only.
