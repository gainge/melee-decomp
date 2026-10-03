# Archive: the retired reference-capture campaign

This page records what was removed from `research/target-test` and how to get it back.
The durable measurements were moved into [frame-contract.md](frame-contract.md#measured-reference-facts)
and [baseline.md](baseline.md); everything else lives only in git history.

## What the campaign was and why it ended

Between 2026-09-11 and 2026-09-13 the project ran a "reference oracle" campaign, named R21 in
its task ledger: build a trustworthy tick-by-tick reference of original Target Test gameplay
so a native simulator could be compared against it. It began with a Lua-scripted Dolphin, moved
to instrumented builds (single-slot then ring-buffer writers), and finally settled on the
unmodified original DOL run in a pinned modern Dolphin driven through its GDB stub, with DTM movies
for input. Each experiment produced a hash-pinned JSON report, an auditor script, a runner and a
markdown page; later experiments pinned earlier ones. By the pause on 2026-09-13 the ledger
held about 60 pages, about 90 experiment reports, 48 registered runners and a 350-test tooling suite.

It was retired because it was costly and had grown beyond its purpose. Every new question
(a field, a scheduler pass, an allocation pattern, a movement class) became a new capture
family with its own audit chain, while the [native plan](native-plan.md) (2026-09-27) needs only
targeted regression evidence for unpaused fighter gameplay and physics. The reference-first gates
were declared non-blocking, and pause, allocation-order, scheduler-topology and similar
studies covered features outside the MVP.

The standard path going forward is:

- Reach gameplay through the CSS/RNG Gecko boot using the [launcher](dolphin-launcher.md) and the
  random-CSS startup profile (see the [README](README.md#clock-controlled-random-css-startup)).
- Treat DTM playback in Dolphin and the native replay as a loop: a DTM run supplies the
  future validation oracle for native input sequences, and a divergence, not a campaign, decides
  whether a new capture is needed.
- Use the retained captures in `local/` only as pinned regression oracles (see
  [reference/README.md](reference/README.md)); they were taken through a calibrated startup path,
  not the standard path, so re-capturing them is valuable follow-up work.

## Recovery

Everything below existed in commit **`75306a3029c8f09605bc88f7fbea678f39757eea`** (branch
`research/target-test`, tree clean at the time). Recover any path with:

```sh
git show 75306a3029c8f09605bc88f7fbea678f39757eea:research/target-test/<path>
git show 75306a3029c8f09605bc88f7fbea678f39757eea:research/target-test/r21-handoff.md > /tmp/r21-handoff.md
git ls-tree -r --name-only 75306a3029c8f09605bc88f7fbea678f39757eea research/target-test | less
git checkout 75306a3029c8f09605bc88f7fbea678f39757eea -- research/target-test/<path>   # restore into the worktree
```

The native checkpoint files once recorded hashes of that tree; they now carry results and limits only ([native/README.md](native/README.md#provenance-note)).
Source-anchor pins elsewhere name source commit `800752fd81d8d6765fc2dc48584e3ded7f353289` as the
evidence revision; no tooling reads it from git.

## Retired documents

All paths are relative to `research/target-test/`. "Lines" is the length at the recovery commit.

| Document | Finding | Lines |
| --- | --- | ---: |
| `feasibility.md` | Conditional go: a standalone simulator is credible but the checkout is not a direct native recompile; start with a reference-tracing and asset-semantics harness | 184 |
| `orchestration.md` | Research process: `tasks.json` is the durable ledger, at most three packets at once, each recording revision, hashes and commands | 81 |
| `lua-reference-review.md` | Static review of the supplied Lua Dolphin and replay checkout: worth qualifying as a coarse reference and performance baseline, not frame-exact | 186 |
| `lua-adapter-qualification.md` | Three neutral 600-scene-group Lua runs repeat, but the last-sample-per-scene selector is rejected; stopped at the timing gate | 115 |
| `lua-timing-analysis.md` | All 600 scene groups per run contain two distinct gameplay states; later one already reflects the next tick | 106 |
| `lua-memory-map.md` | Source-derived GALE01 observation addresses and field offsets (a few anchors are kept in frame-contract.md) | 102 |
| `boundary-design-review.md` | Design review: place the record writer after both counter updates, before `HSD_PerfSetCPUTime` (post-GObj, pre-render) | 180 |
| `boundary-probe.md` | Instrumented build published records; single-slot delivery rejected after 4,502 records then one missed publication | 124 |
| `ring-review.md` | Source review of the ring iteration: use relocated C accessors, explicit field widths | 190 |
| `ring-validation.md` | 64-entry ring delivered init, neutral and jump branches losslessly; A/B/A and Lua output cadence matched; writer stayed enabled | 165 |
| `writer-control-review.md` | Independent audit of the same-build writer-on/off/on control design and its evidence | 202 |
| `writer-control-validation.md` | Interior capture on/off/on gave equal endpoints for neutral 1..600 and held-X 1..60; original active X/120 rejected, game-over X/120 matched | 151 |
| `gdb-boundary-validation.md` | Original DOL under Dolphin `-d` stops at `0x801A4FF0` for 3 then 12 ticks; three earlier attempts failed without debugger mode | 117 |
| `gdb-input-validation.md` | 32 paired startup ticks; four fixed-clock runs match under continue/pause/step controls | 165 |
| `movie-edge-validation.md` | Movie X press/hold/release edges reproduce exactly; Pichu menu navigation still failing at the time | 146 |
| `menu-calibration.md` | Normal menu path to Target Test observed at scene ticks 42/142/242/342/442; OnLoad `0x801B6808` | 134 |
| `css-calibration.md` | First CSS state audited (cursor -31,-21.5, icon 25 none, cooldown 29); copy-pad layer and movie-block markers | 105 |
| `pichu-initialization.md` | Two cold boots match exactly for eight ticks (course 56, fighter kind 23, action 29, ten targets) | 97 |
| `paired-input-validation.md` | Raw queue, three controller layers and fighter state match over eight ticks with 0/100 ms pauses | 96 |
| `state-transport-validation.md` | Direct UI save at tick 100 restores PC inside `HSD_PerfSetCPUTime`, not the declared boundary | 158 |
| `phase-replay-validation.md` | Phase-aligned save at tick 100 restores `801a4ff0`; a post-save X suffix replays twice equal to control | 175 |
| `held-replay-validation.md` | Fresh delayed replay and held-X checkpoint 130 pass; old UI log had a file-sharing race, replaced by JSONL | 84 |
| `observer-validation.md` | All 140 completed-only rows equal the five-stop paired control | 98 |
| `transition-validation.md` | Input-effective X at 85, JumpF 88, HUD 124, timer 125; early pulse suppressed; longer action attempt rejected at 177 | 161 |
| `terminal-validation.md` | Natural failure: death 176, outcome 4 at processing 177, exported frame 52, exit counters 290; endpoint arm matches | 80 |
| `first-target-validation.md` | First target hit at tick 150; linear input-entry prediction rejected at tick 126 | 98 |
| `poll-mapping-validation.md` | Measured consumed-poll strides: two polls per tick except one at 107 to 108 | 67 |
| `route-geometry-validation.md` | Missed static target T2 identified; removing poll 3945 restores the break at 157 | 80 |
| `route-completion-validation.md` | Corrected route breaks all ten targets, outcome 6, exported frame 322; endpoint arm equal | 98 |
| `reference-projection-validation.md` | Pointer-neutral projection of the route repeats; synthetic relocation of 16,198 references leaves it identical | 121 |
| `reference-adapter.md` | Index of the bounded adapter contract and report set (V22) | 178 |
| `reference-field-inventory.md` | Working list of state fields not yet captured or deliberately excluded | 124 |
| `r21-handoff.md` | Pause note and full ledger of pinned fixtures and proposed experiments at 2026-09-13 | 961 |
| `r21-acceptance-audit.md` | Requirement-by-requirement audit: R21 incomplete | 98 |
| `r21-harness-readiness.md` | What the corpus supports for a headless harness and which fidelity areas remain unproven | 131 |
| `null-audio-validation.md` | `No Audio Output` backend matches the neutral240 trace exactly; HUD 124/timer 125 unchanged | 72 |
| `conditioning-validation.md` | 88 cases for cardinal HSD conditioning pass over 244 ticks; B held 85-145, repeats at 130/138 | 126 |
| `fighter-input-validation.md` | 96 fighter-input conversions per trace match the source model; dead zones 0.28/0.25/0.30 | 132 |
| `hit-flag-validation.md` | `HitCapsule +0x134` is a one-bit flag in the primary hitbox array; all 45 active values zero | 88 |
| `joint-bindings-validation.md` | Two full routes match; 46 primary joints and active hitbox bindings captured | 126 |
| `item-lifetimes-validation.md` | Live-to-retired target identities and victim-array mutations repeat | 116 |
| `scheduler-validation.md` | Ordered process graphs and twenty process retirements repeat over all 446 ticks | 149 |
| `invocation-validation.md` | Three `HSD_GObj_RunProcs` passes (ticks 155-157): 437 processes called; delayed target removal observed | 141 |
| `partmaps-validation.md` | Runtime asset slices and 46 interpolation joints observed | 105 |
| `allocation-validation.md` | GObj/process/item generations across address reuse; second B press makes Thunder Jolt serial 11 | 119 |
| `victim-reuse-validation.md` | Remembered target references keep identity across reuse (kind 209 serial 9 vs jolt serial 11) | 94 |
| `phase-hit-validation.md` | 44 active hitboxes and 20 victim references at 103 phase boundaries repeat | 65 |
| `phase-items-validation.md` | 103 boundaries / 943 complete Item and root-joint observations repeat | 90 |
| `gameplay-phases-validation.md` | State after scene/pre-GObj/occupied priorities repeats at 103 boundaries | 118 |
| `two-jolt-validation.md` | Corrected no-dash sequence yields two Thunder Jolts; Pichu survives to tick 300 | 113 |
| `projectile-hit-preparation.md` | Tick-150 jolt/target candidate chosen from the unchanged route | 75 |
| `projectile-hit-validation.md` | Jolt kind 91 serial 10 hits target slot 199 at tick 150; damage 10; retirement ordering | 89 |
| `ground-movement-preparation.md` | Eight walk/stop/turn cases appended to the neutral entry, ending at tick 160 | 77 |
| `ground-movement-validation.md` | Both directions at two magnitudes (both WalkSlow15), turns and stops repeat exactly | 74 |
| `movement-route-preparation.md` | Fixture design for movement/ECB capture over the accepted route | 46 |
| `movement-route-validation.md` | Movement, ECB and surfaces at all 446 route ticks; jumps at 188/270 and short hop at 399 bind to live flags | 67 |
| `run-brake-preparation.md` | Route has four short Dash windows but no Run/RunBrake; preparation only | 30 |
| `pause-validation.md` | Scheduler mask skips at ticks 155-157 and resumed calls at 168-170 (outside the MVP) | 109 |
| `experiments/README.md` | Experiment ledger E01-E25 (host probes, Lua, ring, GDB, transition); its asset-extraction section moved to baseline.md | 86 |

## Removed tooling

| Family | What it was |
| --- | --- |
| Legacy Dolphin runners | 58 versioned `run_gdb_*` PowerShell probes (boundary, input, menu, CSS, navigation, paired, transition, terminal, route, conditioning, scheduler, ...), each preserved by name after its run. Five survive (random-CSS startup, Gecko boot v5, platform-numeric v2, RNG bank7 v2, RNG failure v1) |
| Audit / build / report chain | `audit_*.py` packet auditors, `build_*_report_*.py` report builders, `qualify_*`, `prepare_*` and `test_*` for them; each pinned earlier scripts and reports by SHA-256. Needed symbols were moved into `reference/` |
| Projection and control tooling | `project_reference_v1`..`v7` (v1's decoders were extracted), `reference_*_controls_v1`: pointer-neutral views and corruption controls of the route captures |
| Lua, boundary, ring and writer experiments | `scripts/instrumentation/*.inc` C writer, `run_lua_probe.ps1`, `lua_probe_command.py`, `prepare_lua_probe.py`, `prepare_boundary_*`, `qualify_*` and `build_boundary_probe.py`. The `scripts/lua/*` scripts are **retained as reference** (see below) |
| UI / state transport | `r21_state_ui*`, `r21_ui_log*` UI Automation and JSONL logging helpers for save/load |
| `tasks.json` | Machine-readable ledger of 14 task packets (R21 and successors) |
| `experiments/*.json` | About 88 hash-pinned reports (22 `reference-traces-v*` corpus indices, per-experiment `*-validation-v1.json`, `stable-dolphin-runtime-v1.json`, `terminal-validation-v1.json`, ...). Kept: pichu-initialization, hit-flag contract, host probes, random-CSS profiles/validation, Gecko boot feasibility |
| Unused inputs | `manifests/lua-reference.json` (Lua Dolphin identities) and `requirements-disassembly.txt` (Capstone; unused) |
| `validate_research` v1 and v2 originals | Replaced by one `scripts/validate_research.py` without the task-packet block |

## Retained Lua reference scripts

`scripts/lua/` is kept as reference for porting captures to a Lua-scripted Dolphin, which remains a
viable capture path. It is not maintained and has no tests or launcher entry.

- `qualification.lua` (command-transport adapter: input, save/load slots) and `memory_map.lua`
  (GALE01 observation addresses) are self-contained.
- `boundary_reader.lua`, `ring_reader.lua`, `writer_control.lua`, `trace_trial.lua` and their tests
  `require('boundary_config')`, which was generated by a since-removed preparation script, and
  read memory published by the removed C writer. They document the design but do not run as is.

## Lessons and limits

- **Tick-to-poll stride is fixture-specific.** Two consumed polls per tick was measured for one
  route and startup path, with a one-poll counterexample at 107 to 108. Index fixtures by
  measured consumed input per tick, never by movie poll.
- **Hash-pinned evidence chains cascade.** Each report pinned its predecessors' scripts and
  documents, so editing or deleting any link stales everything after it. This is why the native
  checkpoints no longer carry source or script hashes and why `terminal-endpoint-01` no longer has a reader.
- **Observer claims stayed partial.** Equal fields under 0 and 100 ms pauses and fewer stops were
  shown for the fixtures above; full uninstrumented parity, snapshot closure and throughput
  were never established.
- **Legacy fixtures are still needed:** the `route-aligned-02` and `menu-02` memory cards, the
  11 pinned captures, `platform-numeric-02` in `local/dolphin-launcher/`, and the
  `pichu-route-aligned-v1.dtm`, `pichu-calibration-v3.dtm`, `pichu-transition-x-v3.dtm` and
  `css-dtm` movies. See [local-data-manifest.md](local-data-manifest.md).
- **Gecko boot changes RNG history**, so a normal-menu seed is not interchangeable with a
  Gecko-boot seed; record the gameplay-start RNG for any new capture.

## Pointers

- [reference/README.md](reference/README.md): extracted decoders, the pinned captures and how to re-verify them.
- [local-data-manifest.md](local-data-manifest.md): what is under the untracked `local/` directory.
- [dolphin-launcher.md](dolphin-launcher.md) and [stable-dolphin-runtime.md](stable-dolphin-runtime.md): how to run new captures.

## Retired recording-origin experiments

Between 2026-09-29 and 2026-10-03 three ways of producing user-supplied recordings were tried
before settling on the [current workflow](recording-workflow.md), which extends the recorded
`marth_boot.dtm` boot with a character clock injected by `scripts/inject_clock.py`:

- **Savestate origin** (`recording-origin-v1` to `v5` runners, slot-staging UI helpers,
  `scripts/legacy/recording_origin.py`): install a clock-selected canonical savestate in a Dolphin
  slot and record from it. It reached native parity for Pichu through tick 110
  ([phase2-checkpoint.json](native/phase2-checkpoint.json) keeps the evidence) but depended on
  fragile slot staging and a fixed pre-action offset.
- **Synthesized basis DTM** (`recording.py build-basis/prepare`): rebuilt a single-port boot from
  the adapted Pichu selection prefix and a normalized Mario tail. It duplicated what clock injection
  does to a real recorded boot.
- **Four-port to one-port conversion** (`recording-conversion-v1` runner, `convert_mario_recording`):
  translated Mario-recorder DTMs onto the synthesized basis. Unneeded once recordings stay as
  recorded four-port DTMs.

The scripts, runners and their `launch-probes.json` entries were deleted without ever being
committed, so they are not in git history. Only `phase2-checkpoint.json` remains.
