# Target Test standalone simulation research

## MVP scope

The MVP is **unpaused human fighter gameplay and game physics**: input, action and
animation timing, movement, collision, targets, counts, completion/failure and
timing. Item-system support is limited to targets and supported fighter
attacks/projectiles.

Pause/unpause, CPU AI, general item behavior (including spawning and pickups),
rumble, the HUD and presentation-only audio, rendering, UI and bonus-stat output
fidelity are excluded. Pausing adds no benefit to the input-search objective; rumble
is controller feedback with no in-game effect. The HUD is display-only: HUD code is
modeled only where it affects gameplay state, timing or shared RNG
([HUD boundary](native-plan.md#hud-boundary)). Retain auxiliary logic only when it
affects supported gameplay state, timing or shared RNG, implementing only the
behavior required by supported fighter and physics paths. Engine dependencies
must not expand the scope; excluded features must not become milestones or
acceptance criteria. See the [native plan](native-plan.md#scope).

Start with [the bounded native implementation plan](native-plan.md), updated with
the agreed phased workflow on 2026-10-01. Phase 1 now provides
[validation contracts, retained-case adapters and a Pichu inventory](native/validation.md).
Phase 2 supplies a [cold-boot recording workflow](recording-workflow.md):
inject a character clock into the recorded `marth_boot.dtm`, record a run in Dolphin,
then store the four-port DTM with checked provenance. Other character clocks remain
predictions. General DTM intake/reference capture are next, followed by native
first-divergence iteration and broader ports. The old savestate workflow is retired
([archive.md](archive.md#retired-recording-origin-experiments)).
Dolphin supplies targeted regression evidence; the broad
reference-capture campaign remains retired ([archive.md](archive.md)).

## Current work

The [first-target checkpoint](native/wait-integrated-target-checkpoint.json)
qualifies 150 ticks of the calibrated Pichu fixture: original projectile collision
and Mato callbacks remove target slot 199, leaving nine targets. Compared gameplay
fields and shared RNG match four retained references; optimized and ASan/UBSan
output is identical. [Cold replay branching](native/wait-replay-runtime-checkpoint.json)
passes three neutral/JumpF A/B/A rounds through140 in both builds using immutable
input-prefix tokens and fresh processes. The neutral prefix through125 and JumpF
through140 retain oracle qualification; neutral126–140 has determinism checks only.
Sessions pin the executable, packages and session code at creation, and runtime
content hashes are checked on every request. Median neutral140 requests take ~102ms optimized/~188ms sanitized,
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

The documents below record research and design context, not a working simulator.
The native plan governs work sequencing.

## Documents

| Document | Purpose |
|---|---|
| [Native plan](native-plan.md) | Scope, goal, implementation rules and milestones |
| [Native checkpoints](native/README.md) | Executable checkpoint log, limits and provenance note |
| [Baseline](baseline.md) | Source/game/tool identities, asset extraction, build reproduction, boot paths |
| [Frame contract](frame-contract.md) | Initialization, input, scheduler, target damage and result timing, with measured reference facts |
| [Fighters](fighters.md) | Shared physics, per-character dependencies and source-named assets |
| [Courses](courses.md) | 25 normal courses, extra mapped Sheik archive, geometry and dynamic mechanisms |
| [Asset semantics](asset-semantics.md) | Actual fighter attributes and embedded motion archive decoding |
| [Portability](portability.md) | Host failures, headless boundary, architecture decisions and performance experiment |
| [State and oracle](state-and-oracle.md) | Snapshot ownership, trace contract and correctness fixtures |
| [Reference decoders and captures](reference/README.md) | Extracted decoders, the 11 pinned Dolphin captures and how to re-verify them |
| [Dolphin launcher](dolphin-launcher.md) | Registered versioned probes, plan preview and archived sequential execution |
| [Stable Dolphin runtime](stable-dolphin-runtime.md) | Pinned installation, fresh user directories, firewall/focus facts |
| [Local data manifest](local-data-manifest.md) | What is in the untracked `local/` directory and what still needs it |
| [Archive](archive.md) | The retired reference-capture campaign, recovery commit and retired-document index |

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
.venv/bin/python -B research/target-test/scripts/random_css_boot_profiles.py generate --profiles research/target-test/experiments/random-css-boot-profiles-qualified-v1.json --character pichu --output research/target-test/local/captures/random-css-pichu-new.dtm
```

Use the [documented launcher prefix](dolphin-launcher.md) with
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
.venv/bin/python research/target-test/scripts/validate_research.py
.venv/bin/python -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v
```

After changing `src/`, run the native behavioral gate
(`.venv/bin/python -B research/target-test/native/gate.py`, `--quick` for a fast
pass; see [native/README.md](native/README.md#behavioral-gate)).

`validate_research.py` checks manifests, source anchors, host-probe reports and
markdown links. `inventory_courses.py --check` compares the course manifest with the
current sources and reports drift if `src/` changed since the manifest was generated;
regenerate it (without `--check`) and review the diff in that case.

The checked-in reports can be reviewed without game files. Re-running asset
inspection requires the supplied extracted filesystem ([baseline.md](baseline.md#asset-extraction-reproduction)).
Re-running the host experiments requires GCC on Linux or the pinned MSVC installation
for the native Windows batch script. Do not share a virtual environment across OSes.

The reference-capture campaign is retired; see [archive.md](archive.md).
