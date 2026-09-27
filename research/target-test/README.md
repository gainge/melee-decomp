# Target Test standalone simulation research

Start with [the feasibility assessment](feasibility.md). This workspace contains
executed source/asset investigations and bounded host experiments, together with
task packets for the remaining runtime gates. It is not a working simulator.

The target is frame-exact gameplay, independent of Dolphin, optimized for short
input branches from snapshots. Cover all normal courses before choosing a pilot.
Dolphin remains the correctness reference. Measure performance break-even before
choosing a speedup target. WSL/Linux and native Windows are both relevant hosts.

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
| [Harness readiness](r21-harness-readiness.md) | Measured reference contracts and remaining standalone-development gates |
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
| [Pause/resume scheduler](pause-validation.md) | Actual mask skips, resumed callbacks and exact independent control/repeat comparisons |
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
| [R21 agent handoff](r21-handoff.md) | Resume instructions, pinned fixtures, caveats and the next experiment |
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
| [Orchestration](orchestration.md) | Coordinator process and evidence review rules |
| [Task packets](tasks.json) | Dependencies, status, outputs, acceptance criteria and stop conditions |

Machine-readable source and asset inventories live in `manifests/`. Original
assets, build outputs and local fixtures stay ignored. Paths and hashes identify
inputs; no extracted game binaries are part of the tracked research.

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

R21L completed with a partial qualification: three neutral 600-scene-group runs
repeat, and input/memory/save-load transport works, but the completed-tick selector
fails. See [the qualification report](lua-adapter-qualification.md). R21 is in progress: the [ring iteration](ring-validation.md) passes tested delivery,
neutral/jump restoration and Lua output-cadence checks. A [same-layout writer control](writer-control-validation.md) now matches selected
endpoints with interior capture on/off/on. Modern original-DOL follow-ups now have
repeated successful-route exports and bounded joint, lifetime, scheduler and
callback-order evidence, plus separate pause/resume and allocation/reuse fixtures. Full observer nonperturbation, broader input and scheduler
paths, snapshot correctness, presentation removal and throughput remain open.
