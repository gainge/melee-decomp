# R21L result: partial qualification, timing gate remains open

The supplied Lua Dolphin ran normal **Pichu Target Test**, with cheats disabled,
single-core emulation, neutral physical bindings, and copied save data in an
isolated portable runtime. Memory observation, controller injection and
acknowledged savestate operations worked. Three neutral 600-scene-counter runs
from one savestate produced identical selected observations.

**This is repeatable polling, not completed-tick gameplay parity.** The trial
last-observation-per-scene selector is rejected: every analyzed scene group
contains later gameplay changes before its scene counter increments. Earlier
CPU-positive observations agree across the neutral corpus, but their placement
is not proven for buffered inputs, lag, pause, or active gameplay. The bounded
experiment stopped at this timing gate before route or broader snapshot tests.

Machine-readable evidence: [qualification](experiments/lua-qualification.json)
and [timing analysis](experiments/lua-timing-analysis.json). The detailed
[timing report](lua-timing-analysis.md) connects the observations to source order.

## What actually ran

- A copied Lua Dolphin distribution auto-started one diagnostic script. Its
  portable user directory contains copied saves, explicit settings and output.
  No original emulator configuration, script, save or game file was changed.
- Normal menu inputs navigated 1-P → Stadium → Target Test and selected Pichu.
  Runtime checks observed major mode `0xF`, minor `1`, fighter kind `0x17`, ground
  kind `0x38`, and ten initial/remaining targets. No stage or character forcing
  was used. The supplied save made Pichu selectable.
- Read/injection APIs were exercised with neutral input, button pulses and stick
  movement. Some additional APIs were confirmed as callable functions only;
  this is not a full API or raw-controller test.
- Two savestates were saved with acknowledgments: CSS slot 1 and active neutral
  gameplay slot 2. Four loads of slot 2 were acknowledged, including the three
  recorded repeated branches. These are not the planned 30/60/120-tick fixtures.
- Each recorded branch contains 2,399 input-poll observations and covers 600
  analyzed scene groups plus a lookahead group. No Lua error event occurred in
  the retained 172,964-sample session trace. Lua callback ordinals and load
  counters continued across restoration; resetting script control state remains
  a separate responsibility from restoring emulated memory.

Raw traces, screenshots, savestates, copied assets and exact executed script/config
copies remain under ignored `local/lua-qualification/`. Hashes identify them in
the reports. The executable is the reviewed SHA-256
`27ff20ba9f96184c3be8fa096fc323b99dce562b45203c7c25ee8fcb9062165a`.

## Results and limits

| Capability | Result |
|---|---|
| Isolated startup and Lua API access | Observed; `GetGameID()` returned GALE01 |
| Normal Pichu setup | Observed using copied save and normal controller navigation |
| Coarse memory/input observation | Observed; source-backed pointer chain and field identities checked |
| Save/load request acknowledgments | Observed; no claim that acknowledgment alone proves full state equivalence |
| Neutral repeated observations | Three identical 600-group projections; first/CPU-positive and last projections separately repeat |
| Completed-tick sampling | Unqualified; last-per-scene selector rejected |
| Full raw input, Pichu route/result accuracy | Not qualified; stopped before expansion |
| Tracing nonperturbation, fresh-start parity, A/B/A and snapshot coverage | Not qualified |
| Headless worker control or throughput advantage | Not measured |

`GetInputFrameCount()` remained 1 throughout the recorded non-movie branches.
Lua callbacks occurred multiple times per VI/scene tick. Neither count can be
treated as one simulation step. The first selected neutral observations have
scene-minus-match difference 124; the later partial observations have difference
123. **Do not substitute either value for the replay system's 84-frame offset.**
They refer to different counters/initialization conventions and are not a
general input-scheduling calibration.

Each 600-group capture took about 10.7 seconds with speed capped at 1× and detailed
logging. Observed request-to-ack latency was about 0.15 seconds, including file
IPC and polling. These are diagnostic wall times, not isolated stepping,
restore-cost or maximum-throughput benchmarks.

## Why the phase check matters

`gm_801A4D34` increments the scene counter after `HSD_GObj_RunProcs`, while the next
iteration changes match/animation/position state before that counter increments
again. The same counter value therefore spans two different processing intervals.
`HSD_PerfCurrentStat.cpu_time` is cleared after rendering, not before every inner
gameplay iteration, so nonzero CPU time is not universally a completion flag.

For this neutral corpus, first and CPU-positive projections agree in all three
runs. That is useful evidence, but a callback might miss the stable interval in
another workload. The full record must be captured at a source-defined boundary
before input-sensitive parity comparisons can be trusted.

## Reusable tooling and next step

The implementation now includes:

- `scripts/prepare_lua_probe.py`: verifies the binary hash and creates/reset the
  owned runtime with explicit configs and copied save inputs.
- `scripts/run_lua_probe.ps1`: starts, inspects, captures or closes only the owned
  runtime. Launch requires completed setup; refresh requires a stopped runtime.
- `scripts/lua/qualification.lua` and `memory_map.lua`: read-only game memory
  observation, controller commands, and save/load acknowledgment logging.
- `scripts/lua_probe_command.py`: command transport with a bounded acknowledgment
  wait. This is diagnostic file IPC, not a proposed per-tick production protocol.
- `scripts/qualify_lua_repeats.py`: collects same-state neutral branches and
  preserves observations. Its success label is now `repeatability_only`, with
  `boundary_validated=false`; it deliberately cannot certify completed-tick parity.

An initial launch raced preparation and was stopped/excluded. Setup-completion
and active-runtime guards were added. The executed adapter also mislabeled a
successful GObj pointer as `fighter_error`; this diagnostic field was excluded
from comparisons and the current source corrects the label. Exact executed
inputs remain preserved rather than replacing them with corrected sources.

**Next: R21, a small source-placed boundary record read by Lua.** Retain Lua as the
transport and controller layer. Write a preallocated observation record at the
chosen scheduler/counter boundary, with a sequence and commit marker. Detect
overwrites/missed records; validate instrumentation against unchanged input and
result behavior. A standalone phase flag is insufficient unless coherent live
reads throughout its active interval are established. Then resume input-sensitive
Pichu replay, nonperturbation, and A/B/A tests. No native simulator changes are
justified by these results yet.
