# Lua Dolphin and Melee replay: reference option review

**Qualify this as the first candidate for coarse reference capture and a separate
emulator performance baseline.** It can reduce input/replay and memory-observation
work before custom instrumentation. It does not remove Dolphin from search
workers, establish frame-exact replay, or supply the internal scheduler traces
needed to diagnose a native port.

This is a static review on 2026-09-11. Neither Dolphin nor the replay was launched;
no user configuration or external resource was modified. Hashes, binary metadata,
and fixture counts are in [the manifest](manifests/lua-reference.json).

## Resources and evidence boundaries

- Binary distribution: `/mnt/c/Users/gaing/Desktop/Gaming/Smash/Lua Dolphin`.
  `Dolphin.exe` is Windows x64, SHA-256
  `27ff20ba9f96184c3be8fa096fc323b99dce562b45203c7c25ee8fcb9062165a`.
  Its PE timestamp is 2021-01-25; this is metadata, not a verified release date.
  It bundles `lua5.3.dll`. The exact emulator source commit is unknown.
- Replay checkout: `/mnt/c/Users/gaing/Desktop/Gaming/Smash/ssbm-lua-core-and-replay-system`,
  clean commit `6b227704a20922fdab54b0c4f5560e46a5b234e0`, dated 2024-05-12.
  All nine non-git files were inspected and hashed. Source references below are
  relative to this external checkout unless explicitly marked as Melee source.
- The replay README links SwareJonge's project. Its upstream identifies a Dolphin
  5.0 base and is archived. This is a separate reference candidate from the supplied
  modern directory labeled `5.0-21460`; neither their behavior nor savestate
  compatibility should be assumed equivalent. [Upstream project](https://github.com/SwareJonge/Dolphin-Lua-Core).

## What is available, and what still needs proof

| Capability | Inspected evidence | Implication / remaining gate |
|---|---|---|
| Memory observation | Installed binary strings include 8/16/32-bit, float and string reads; replay scripts use fixed-address reads | Can build source-addressed fighter/stage/input observations; no supplied full Target Test state decoder. Use integer reads for float bits and validate pointer chains. |
| Input injection | `lua/input_runner.lua:108` presses eight buttons and sets four axes with origin compensation | Good starting subset for movement/attacks; raw controller coverage and neutral/release behavior require qualification. |
| Replay scheduling | `lua/Melee_core.lua:180` tracks scene counter, queue write slot/count and performance fields | A concrete model of buffered inputs; not proof that each callback observes a completed gameplay tick. |
| Save/load | Installed strings and `pichubtt.lua:9` expose callbacks; upstream documents slot/file operations | Candidate branch control. Callback delivery for manual versus script loads, completion ordering, and script state rewind remain unverified. |
| Script launch | Shipped help specifies Tools → Execute Script; shipped `_MKW_Text.lua:6` documents underscore auto-start | Candidate unattended startup in an isolated distribution. Keep unrelated auto-start scripts out of its script directory. |
| Output | `input_saver.lua:160` writes a file with Lua `io`; core RNG helpers also persist files | File-based trace export is available as a design pattern; no supplied streaming protocol or throughput benchmark. |
| Headless/control | Windows GUI executable; `PauseEmulation` string present | No verified CLI script control, resume/step API, null-backend behavior or worker orchestration. Pause alone is not a step/restore service. |

Upstream `Lua.cpp` corroborates underscore auto-launch, an update entrypoint taking
`GCPadStatus`, separate movie frame/input counters, pause, and memory/input/state
registrations. Treat this as input-poll-related scheduling, not a Melee scheduler
hook. Its registration list provides no analog-trigger setter or internal gameplay
phase hook. This source is corroboration only: it has not been matched to the
installed binary. [Lua implementation](https://github.com/SwareJonge/Dolphin-Lua-Core/blob/master/Source/Core/Core/LUA/Lua.cpp).

The upstream API documentation describes state callbacks for script-requested
operations and calls the visual and input counters separately. Test those semantics
on this binary instead of generalizing them to all loads or game frames.
[API documentation](https://github.com/SwareJonge/Dolphin-Lua-Core#lua-core).

## Replay details that affect correctness

**Timing:** `Melee_core.lua:163–264` reads `0x80479D60`, subtracts 84 from its
reported frame/input indices, assumes a five-slot pad queue, and recognizes frame
completion using changing engine start time and nonzero CPU-time bits. Cross-checks
against this repository's `config/GALE01/symbols.txt`, `controller.h:76`, and
`perf.c:8–27` identify `qwrite`, `qcount`, the low half of `start_time`, and the
float `HSD_PerfCurrentStat.cpu_time`. These are plausible 1.02 anchors, not a
version guard or universal timing contract. The scene counter is distinct from
the saved result timer. A repeated callback may still report `frameComplete`;
`timerCompleteCounter` exists to distinguish repeats. Validate lag, pause, startup,
restore and completion boundaries before selecting/deduplicating observations.
The queue loop also needs a bounds guard before reuse: an invalid slot cannot be
reached by cycling 0–4. `timerRestart` self-assigns the old slot and relies on a
later completed-frame observation to rebase it.

**Input fidelity:** The runner supports A/B/X/Y/Z/L/R/Start plus both sticks. It
has no analog-trigger playback, D-pad playback, error/disconnect encoding or
explicit per-port parameter. The saver emits D-pad tokens the runner ignores.
The runner's origin correction reads `Origin + 2..5` at `0x804A89B2..B5`; validate
signedness and overflow at extreme axes. Missing/out-of-range entries do nothing,
and unpressed buttons are not explicitly released, so neutral physical/TAS inputs
and actual API merge/reset semantics must be controlled.

`input_saver.lua:7–15,71–118,124–153` applies a dead-zone simplification
(106–150 inclusive can become 128), starts reading at index 169, usually advances
by two stored entries, and advances by one at selected modulo-1000/2000 indices.
This sampling policy accompanies InputSaver's duplicated-entry scheme; it is not
a lossless raw PAD log. Preserve original bytes separately for oracle fixtures.
`interpretInputFile` resets the input table but not `num_inputs`, and uses cached
`require`; repeated loading in one Lua state can leave a leading gap or stale
content. A harness must fix/test these behaviors in its own copy.

**Savestates and Lua state:** The real-time example recalculates the replay index
from Melee memory and calls `timerRestart` on load. It does not serialize all Lua
locals, RNG sequencer progress, branch identifiers, pending output, or file cursor.
Do not infer Lua VM restoration from emulator savestate support. Restart/rebase
script state explicitly, identify the requested snapshot, await its completion,
and run uninterrupted-versus-restored and A/B/A tests. Keep branch output separate.

**Existing BTT fixture:** `pichubttinputs.lua` has 39 commands expanding to 362
input entries. The README describes a Pichu BTT record replay; no starting
savestate, rule/config manifest, expected result or trace accompanies it. Treat it
as a useful route candidate, not a verified golden fixture. The frame-advance
example uses `GetFrameCount()%4` and adds Z to drive Melee develop mode; it is a
different input/control path and must not be used as the normal-mode benchmark.

**Gecko code:** InputSaver is needed for recording, not playback of existing
commands. `Sys/GameSettings/GALE01.ini:20` hooks addresses inside the fighter
update and scene startup and changes an instruction in `gm_801A4510`; this is
active game instrumentation if enabled. Its memory-buffer reservation, bounds,
and nonperturbation have not been audited. The same INI defines stage-forcing,
develop-mode, staling and other cheats, plus `CPUThread=True`, `MMU=True`,
`SyncGPU=True`, and `GPUDeterminismMode=fake-completion`. Its checked-in
`Gecko_Enabled` section is empty. Do not copy this as a research configuration.
Start with cheats off; assess InputSaver separately only if recording is needed.
The replay's `__saverWarning.lua` is also an auto-start candidate, unnecessary for
playback and liable to add messages to a clean run.

## Comparison and architectural consequences

| Option | Best use now | Remaining cost / limitation |
|---|---|---|
| Lua Dolphin + adapted replay | First coarse trace prototype; reproducible route candidate; low-friction emulator branching experiment | Timing/raw-input repair, complete observation schema, script restore and isolation; old binary provenance and speed unproven |
| Supplied modern Dolphin | Independent comparison and tuned performance baseline | Still needs an equivalent input/observation adapter; don't compare emulator versions with unequal settings or workloads |
| Original DOL with selective instrumentation | Exact scene/priority/callback and event-order diagnostics when coarse observations are insufficient | Perturbation controls and custom instrumentation remain necessary for deep oracle contract |
| Native retained gameplay slice | Long-term Dolphin-independent worker candidate | All ABI, arithmetic, joint/animation, state-closure and coverage risks remain |

A Lua adapter could observe position, action state, target counts, timers, RNG
state and reachable geometry without modifying the DOL. It cannot reconstruct
intermediate callback events or RNG draw order merely by sampling final values.
Use two declared trace levels: coarse input-poll observations qualified against a
completed-tick boundary, then internal phase traces when required. R21 stays open
until its full contract is met; an accepted coarse subset does not close it.

Run the supplied PE build natively on Windows. WSL can author/analyze files using
`.venv`; any Windows Python controller uses `.venv-windows`. Use an ignored,
isolated runtime copy and user directory, explicit native working directory and
module search paths. A separate user directory alone may not isolate bundled
`Sys/Scripts` or relative replay output. Record configurations and scripts per
worker; do not overwrite the supplied distribution. No port of this fork to Linux
is justified before the Windows qualification experiment.

Benchmark this Lua option separately from modern Dolphin: branch lengths 1/8/60/600,
restore completion, steady-state stepping, startup, memory and worker counts.
Compare tracing off/on and buffered output separately; do not put WSL IPC or a
file flush on each tick by default. First measure a correct one-worker loop.
Neither the binary's age nor Lua overhead establishes how much throughput a
standalone implementation can gain.

## Next bounded experiment: R21L (proposed, not executed)

1. Create an isolated Windows runtime from the pinned binary with one diagnostic
   script, neutral physical input, cheats off, and recorded CPU/video/controller
   settings. Verify startup/module loading, all required APIs, game identity and
   memory anchors. Use normal Pichu Target Test for this adapter qualification;
   Captain Falcon remains the provisional native-port pilot.
2. Record 240 startup ticks and three identical 600-tick neutral/basic-input runs.
   Log callback ordinal, visual/input counters, unshifted scene counter, pad queue
   state, raw/conditioned input, fighter action/position float bits, target count,
   RNG and result timer. Preserve repeated observations; calibrate the 84 offset
   and completed-tick selection rather than assuming them. Reject an incoherent
   sample boundary; add a minimal phase marker only if source-level placement
   cannot otherwise be established.
3. Establish the Pichu route's initial state and replay it three times through
   actual success/failure. Record target transitions and captured result frame;
   do not substitute its 362 input entries for measured completion time. Exercise
   press/hold/release, signed axes, C-stick, and explicitly mark unsupported raw
   channels. Compare tracing off/on through a common minimal result check.
4. At qualified boundaries save at ticks 30/60/120, replay the same suffix twice,
   run A/B/A, and compare with uninterrupted replay. Reset Lua state/output and
   await save/load acknowledgement. Repeat one fixture with fresh initialization.
5. Report pass/partial/reject per capability, first divergence, and observed
   startup/restore/step costs. Keep deep R21 tracing and modern-Dolphin comparison
   open where untested. Only after parity should the wider throughput sweep run.

Stop on wrong addresses, missing required input channels for the selected fixture,
unstable tick alignment, lost/duplicated inputs, any unexplained gameplay-bit or
result-frame divergence, or failed restore acknowledgement. Reduce to a minimal
failing fixture. If only coarse capture passes, retain Lua for that role and add
targeted deep instrumentation; if timing/restore cannot be made reliable within
this packet, use the original reference-adapter route. This review changes the
first experiment, not the standalone feasibility verdict.

## Runtime follow-up

[R21L qualification](lua-adapter-qualification.md) completed on 2026-09-11 with a
partial decision. Three neutral 600-scene-group projections repeat, and controller,
memory and acknowledged save/load transport work. The last-per-scene selector
mixes completed and next-tick partial state. Earlier observations are not a proven
general boundary either; see [timing analysis](lua-timing-analysis.md). Route,
trace-off/on and broader snapshot tests were deferred at the timing stop gate.
R21 will capture a source-placed preallocated record with sequence/commit marker,
detect missed records and validate nonperturbation before resuming those tests.
