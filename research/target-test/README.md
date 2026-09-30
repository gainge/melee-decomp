# Target Test standalone simulation research

## MVP scope

The MVP is **unpaused human fighter gameplay and game physics**: input, action and
animation timing, movement, collision, targets, counts, completion/failure and
timing. Item-system support is limited to targets and supported fighter
attacks/projectiles.

Pause/unpause, CPU AI, general item behavior (including spawning and pickups),
rumble and presentation-only audio, rendering, UI and bonus-stat output fidelity
are excluded. Pausing adds no benefit to the input-search objective; rumble is
controller feedback with no in-game effect. Retain auxiliary logic only when it
affects supported gameplay state, timing or shared RNG, implementing only the
behavior required by supported fighter and physics paths. Engine dependencies
must not expand the scope; excluded features must not become milestones or
acceptance criteria. See the [native plan](native-plan.md#scope).

Start with [the bounded native implementation plan](native-plan.md), authorized
2026-09-27. The immediate work extends fighter attacks, landing and successful
completion for one fighter/course, progressing toward high-throughput input branch
search. Dolphin supplies targeted regression evidence; broad R21 completion
and all-course coverage are not prerequisites for implementation.

## Current work

The [first-target checkpoint](native/wait-integrated-target-checkpoint.json)
qualifies 150 ticks of the calibrated Pichu fixture: original projectile collision
and Mato callbacks remove target slot 199, leaving nine targets. Compared gameplay
fields and shared RNG match four retained references; optimized and ASan/UBSan
output is identical. [Cold replay branching](native/wait-replay-runtime-checkpoint.json)
passes three neutral/JumpF A/B/A rounds through140 in both builds using immutable
input-prefix tokens and fresh processes. The neutral prefix through125 and JumpF
through140 retain oracle qualification; neutral126–140 has determinism checks only.
Sources are attested at session creation and full runtime content hashes checked
on every request. Median neutral140 requests take ~102ms optimized/~188ms sanitized,
including validation, cold startup, output and parsing during concurrent qualification checks.
[One-stock failure](native/wait-integrated-failure-checkpoint.json) now matches
paired references through177 (death176/failure177), with a stable native178 boundary.
[Bounded target search](native/wait-target-search-checkpoint.json) compares B90/noB
from prefix89 to150, leaving nine/ten targets; both builds pass A/B/A and order
checks. Only B90 has a retained oracle.
The [bounded course replay/search MVP](native/wait-course-replay-search-checkpoint.json)
now supports original Pichu completion447, natural failure177, live bounded
requests, immutable cold-replay prefixes and finite named input branching.
Optimized and sanitizer builds pass retained gameplay/RNG comparisons, A/B/A,
reverse-order scoring, guards and the example CLI. Full movesets, other courses
and scaling remain future work. The
[native checkpoint log](native/README.md) preserves earlier records and limits.

The evidence below records prior investigations, not a working simulator. The
native plan supersedes historical work sequencing in the feasibility assessment,
orchestration notes, R21 handoff and task packets without broadening their results.

## Findings and evidence

| Document | Purpose |
|---|---|
| [Baseline](baseline.md) | Source/game/tool identities, asset availability, build result and reproduction |
| [Frame contract](frame-contract.md) | Initialization, input, scheduler, target damage and result timing |
| [Fighters](fighters.md) | Shared physics, per-character dependencies and source-named assets |
| [Courses](courses.md) | 25 normal courses, extra mapped Sheik archive, geometry and dynamic mechanisms |
| [Asset semantics](asset-semantics.md) | Actual fighter attributes and embedded motion archive decoding |
| [Portability](portability.md) | Host failures, headless boundary, architecture decisions and performance experiment |
| [Lua reference review](lua-reference-review.md) | Supplied Lua Dolphin/replay assessment and bounded qualification experiment |
| [Lua qualification](lua-adapter-qualification.md) | Executed Pichu neutral runs, partial capability decision and stop gate |
| [Lua timing analysis](lua-timing-analysis.md) | Repeated observations and rejected completed-tick selector |
| [Pichu initialization](pichu-initialization.md) | Two original-DOL cold boots with exactly matching eight-tick gameplay states |
| [Harness readiness](r21-harness-readiness.md) | Historical reference contracts and unproven fidelity areas |
| [Natural failure/result export](terminal-validation.md) | Complete failure result and zero-interior-stop comparison |
| [Poll consumption](poll-mapping-validation.md) | Measured poll/tick stride and preserved timing counterexample |
| [Target geometry](route-geometry-validation.md) | Identified missed static target and measured timing intervention |
| [Successful route](route-completion-validation.md) | Corrected input trace, final target, success outcome and result export |
| [First target/timing](first-target-validation.md) | Repeated first target hit and preserved input-mapping counterexample |
| [Silent host output](null-audio-validation.md) | Correct pinned Null backend name and exact neutral240 comparison, with emulated DSP retained |
| [Primary joint bindings](joint-bindings-validation.md) | Two matching full routes, 46 primary joints, active hitbox bindings and V2 relocation controls |
| [Collision-item lifetimes](item-lifetimes-validation.md) | Repeated live-to-retired target identities, victim-array mutations and V3 relocation controls |
| [Scheduler topology](scheduler-validation.md) | Ordered owner/global process graphs, twenty process retirements, V4 controls and preserved startup rejection |
| [Callback invocation order](invocation-validation.md) | Repeated dispatch/return sequence, delayed target destruction and V5 controls |
| [Pause/resume scheduler](pause-validation.md) | Historical scheduler evidence; pause/resume functionality is outside the MVP |
| [Allocation and address reuse](allocation-validation.md) | Repeated GObj/process/item generations and exact one-jolt observer controls |
| [Ground movement](ground-movement-validation.md) | Both direction/speed walks, turns and neutral stops with exact observer and delayed repeats |
| [Movement route](movement-route-validation.md) | Per-tick movement/ECB/surfaces and source-bound jump classes with observer and delayed repeats |
| [Direct projectile hit](projectile-hit-validation.md) | Jolt-to-target hit/hurt binding, damage, retirement and exact observer/delayed repeats |
| [Full target Item state](phase-items-validation.md) | Full target bodies and root joints with exact phase observer and delayed repeats |
| [Phase-local hitbox provenance](phase-hit-validation.md) | Active hitbox joints/values and live-to-retired victim identities at phase boundaries |
| [Selected gameplay phases](gameplay-phases-validation.md) | State after scene/pre-GObj/occupied priorities, exact observer/delayed repeats, hurt/ECB joint bindings |
| [Fighter input conversion](fighter-input-validation.md) | Live dead zones, C-stick mode gate, trigger combination and input history with exact observer/delayed repeats |
| [Cardinal input conditioning](conditioning-validation.md) | Consumed stick/trigger boundaries, independent HSD history and exact observer/delayed repeats |
| [Two consecutive jolts](two-jolt-validation.md) | Corrected no-dash sequence, two specials/projectiles, recovery, survival and observer/delayed repeats |
| [Remembered victims across reuse](victim-reuse-validation.md) | Original insertion identities and address equality with a live replacement |
| [Primary hitbox flag](hit-flag-validation.md) | Original-DOL bit access, V6 repeats and exact V5 backward comparison |
| [Part maps and interpolation](partmaps-validation.md) | Runtime asset slices, full interpolation topology and V7 observer/repeat controls |
| [R21 acceptance audit](r21-acceptance-audit.md) | Requirement-by-requirement status and remaining input/phase gates |
| [Remaining reference fields](reference-field-inventory.md) | Working exclusion inventory and remaining capture needs |
| [Partial pointer-neutral projection](reference-projection-validation.md) | Stage-slot/object identities, exact bits, synthetic relocation and mutation controls, explicit capture gaps |
| [Reference adapter](reference-adapter.md) | Current runtime/capture contract and bounded report index |
| [Held replay](held-replay-validation.md) | Fresh delayed replay, held-X checkpoint and tested UI JSONL protocol |
| [Observer comparison](observer-validation.md) | Equal shared fields with one versus five gameplay stop sites |
| [R21 agent handoff](r21-handoff.md) | Paused reference campaign, pinned fixtures and historical proposed experiments |
| [Dolphin launcher](r21-launcher.md) | Registered versioned probes, plan preview and archived sequential execution |
| [Stable Dolphin runtime](stable-dolphin-runtime.md) | Stable executable with fresh user directories, firewall/background diagnostics and repeat qualification |
| [Timer and control transitions](transition-validation.md) | Extended paired capture; measured timer boundary and ongoing control/action qualification |
| [Paired Pichu input/state](paired-input-validation.md) | Two identical eight-tick raw-input/controller/gameplay captures, including 100 ms observation pauses |
| [CSS calibration](css-calibration.md) | Audited first character-select state, controller-copy input and movie-block alignment |
| [Menu calibration](menu-calibration.md) | Original-DOL normal Target Test menu entry, consumed menu actions and calibrated movie intervals |
| [Button-edge corpus](movie-edge-validation.md) | Matching movie-driven X press/hold/release traces and the remaining normal-Pichu navigation gate |
| [Raw input and observer controls](gdb-input-validation.md) | Queue-to-tick capture and matching fixed-clock neutral startup controls |
| [Original debugger boundary](gdb-boundary-validation.md) | Original-DOL startup instruction stops; input/gameplay qualification remains open |
| [Writer control](writer-control-validation.md) | Same-layout interior capture on/off/on endpoints, active-domain rejection and separate game-over check |
| [Ring validation](ring-validation.md) | Lossless tested delivery, neutral/jump restore checks and Lua output-cadence comparison |
| [Boundary prototype](boundary-probe.md) | Experimental build publishes; single-slot delivery rejected on one missed record |
| [Lua memory map](lua-memory-map.md) | Source-backed observation addresses and pointer checks |
| [State and oracle](state-and-oracle.md) | Snapshot ownership, trace contract and correctness fixtures |
| [Experiments](experiments/README.md) | Executed probes, their limits and pending runtime tests |
| [Feasibility assessment](feasibility.md) | Historical assessment; source revision and sequencing predate the native plan |
| [Orchestration](orchestration.md) | Historical research process and evidence review rules |
| [Task packets](tasks.json) | Historical research ledger; unfinished packets do not gate the native plan |

Machine-readable source and asset inventories live in `manifests/`. Original
assets, build outputs and local fixtures stay ignored. Paths and hashes identify
inputs; no extracted game binaries are part of the tracked research.

## Clock-controlled random CSS startup

The [character profiles](experiments/random-css-boot-profiles-qualified-v1.json)
use the same single-controller up/release/A/Start movie with a different DTM
clock for each of the 25 random-selectable characters. Two fresh boots select
Mario at `1790713912`; changing only the clock to `1790713922` selects Pichu.
Both start the correct BTT course with ten targets and silent audio output.
Mario and Pichu are marked `dolphin_observed`; the other 23 profiles are predictions.
Sheik is a separate Zelda/form startup case and is excluded here.

Generate a movie from the repository root, using a fresh output name:

```sh
.venv/bin/python -B research/target-test/scripts/random_css_boot_profiles.py generate --profiles research/target-test/experiments/random-css-boot-profiles-qualified-v1.json --character pichu --output research/target-test/local/gdb-r21/random-css-pichu-new.dtm
```

Use the [documented launcher prefix](r21-launcher.md) with
`-Probe random-css-startup-v1 -Trial <fresh-trial> -Connected -MovieName random-css-pichu-new.dtm -MaxSeconds 180 -Plan`,
then repeat without `-Plan` to execute. The probe validates the recipe's movie,
clock, template, fixture, predicted seeds and fighter/course IDs, and stops at the
first gameplay tick. It creates an isolated user directory, enables Gecko code
`041BFA20 3860000F`, and uses `No Audio Output`. The movie clock is authoritative;
this probe does not set a custom RTC override. It does not validate a gameplay route.

The tool also provides `baseline`, `solve`, and `verify` subcommands (`--help` for
arguments). `baseline` rebuilds the supplied four-port movie's intended P1
up/release/A sequence for the pinned format; it does not reinterpret every fourth
record as player one. The calibrated schedule is neutral1200/up40/neutral120/A6/
neutral120/Start12, followed by neutral padding, in controller polls. `solve` fits
the captured initialization/preselection seeds to Melee's LCG and searches nearby
integer seconds offline. `verify` writes a new manifest with observed profiles
and capture hashes, preserving the prior manifest.

Profiles bind the input template, Dolphin executable, unlocked save, Gecko settings
and normalized runtime configuration. Recalibrate when these dependencies change.
First-gameplay RNG is recorded independently for native comparison; a normal-menu
or another character's gameplay seed is not interchangeable with it. Original
movies, save/game assets and capture output remain under ignored `local/` paths.
See the [startup report](experiments/random-css-startup-validation-v1.json) for
commands, evidence hashes and bounded validation results.

## Environment and checks

Follow root [AGENTS.md](../../AGENTS.md): prefer project-local virtual environments.
From the repository root in WSL/Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r research/target-test/requirements.txt
.venv/bin/python research/target-test/scripts/inventory_courses.py --check
.venv/bin/python research/target-test/scripts/validate_research.py
.venv/bin/python -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v
```

The checked-in reports can be reviewed without game files. Re-running asset
inspection requires the supplied extracted filesystem. Re-running the host
experiments requires GCC on Linux or the pinned MSVC installation for the native
Windows batch script. Do not share a virtual environment across OSes.

The reference campaign remains paused. Its historical status is partial:
R21L's three neutral 600-scene-group runs
repeat, and input/memory/save-load transport works, but the completed-tick selector
fails. See [the qualification report](lua-adapter-qualification.md). R21 remains unfinished: the [ring iteration](ring-validation.md) passes tested delivery,
neutral/jump restoration and Lua output-cadence checks. A [same-layout writer control](writer-control-validation.md) now matches selected
endpoints with interior capture on/off/on. Modern original-DOL follow-ups now have
repeated successful-route exports and bounded joint, lifetime, scheduler and
callback-order evidence, plus separate pause/resume and allocation/reuse fixtures. Full observer nonperturbation, broader input and scheduler
paths, snapshot correctness, presentation removal and throughput remain open.
