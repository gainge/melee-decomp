# Lua neutral replay timing: reject last sample per scene

**The three neutral runs are repeatable, but last-per-scene is not a defensible
completed-tick selector.** All 600 analyzed scene groups in each run contain two
different captured gameplay states. The later variant already reflects work
from the next tick while retaining the previous tick's scene counter.

This analysis reads existing runtime captures only; no additional emulator work
was performed. [Machine-readable results](experiments/lua-timing-analysis.json)
record input hashes, comparison projections and selected trace digests. Source
revision is `800752fd81d8d6765fc2dc48584e3ded7f353289`.

## Observations and comparisons

Each `local/lua-qualification/neutral-repeats/run-{1,2,3}.json` contains 2,399
samples spanning scenes 3780–4380. The first group contains two samples, the last
is a one-sample lookahead, and 599 interior groups contain four samples each.
All three runs have identical group structure.

For example, run 1:

| Ordinal | Scene | Match frame | VI | CPU-time bits | Interpretation |
|---|---:|---:|---:|---:|---|
| 142435 | 3780 | 3656 | 28159 | 1029529808 | Earlier scene-3780 observation |
| 142436 | 3780 | 3657 | 28160 | 0 | Match counter, animation and position have advanced; scene has not |
| 142437 | 3781 | 3657 | 28160 | 1029561225 | Scene now advances after this tick's scheduler |

The gameplay projection retains scene, match frame, seconds and all captured
state fields except `cpu_time_bits`, `engine_time_lo`, queue diagnostics
`qread/qslots`, and the diagnostic `fighter_error` field. This matches the
existing qualification comparison; it does not represent complete gameplay state.

| Selector | Compared range | Result across all three runs |
|---|---|---|
| First sample per scene | 3780–4379, 600 samples | Exact equality |
| Last sample per scene | 3780–4379, 600 samples | Exact equality, but invalid completed-tick interpretation |
| First positive CPU sample | 3780–4379, 600 samples | Exact equality; identical to first sample selector |
| Last positive CPU sample | 3780–4379, 600 samples | Exact equality; identical to first positive selector |
| First sample after observed counter increase | 3781–4380, 600 transitions | Exact equality; excludes ambiguous initial restored group |

No scene has multiple captured gameplay variants among its CPU-positive samples.
All 600 analyzed groups also contain a CPU-zero sample with different gameplay.
Positive samples have scene-minus-match count 124; zero samples have 123. There
are no nonunit scene-counter transitions. These are observations of this fixture,
not constants for another course, initialization or pause mode.

`GetInputFrameCount()` returns 1 in every captured sample; it is not a usable
poll counter in this run. Retain the script callback ordinal and queue diagnostics.
Observed qcount is 0 or 1, but that does not prove every outer game-loop iteration
consumes exactly one input; `pad_queue_count` is latched separately in the game.

## Why source ordering matters

`src/melee/gm/gmscene.c:303–356` performs the following work for each queued tick:
set performance start time, condition inputs, invoke scene/pre-GObj work, run
`HSD_GObj_RunProcs`, increment unconditional scene counter +0, conditionally
increment eligible counter +8, then set CPU-time statistics. Match frames can
advance earlier through `fn_8016CD98` (`gm/gmvs.c:1240–1263`). Sampling the same
eligible counter twice therefore need not mean sampling the same gameplay state.

`HSD_PerfInitStat` clears CPU-time after rendering (`gmscene.c:370–382`;
`src/sysdolphin/baselib/perf.c:13–27`). **It is not cleared by
HSD_PerfSetStartTime at the start of every inner tick.** When several inputs are
processed before rendering, a positive CPU-time value may describe a previous
inner tick. Consequently, `cpu_time_bits != 0` alone is not a completion flag.
The low 32 bits of start time also wrap and lack an explicit association with the
CPU-time field; they cannot form an unconditional transaction identifier.

The first observation after a counter increase is a better candidate because
that increment follows GObj processing. However, the callback may not execute
until later processing has begun, and the eligible counter does not advance in
all pause/eligibility cases. Without proving callback placement, the same
late-observation problem remains possible. Neither repeatability nor neutral
input eliminates it. The current trace does not independently prove atomic
multi-field reads or capture every mutation between observations.

## Minimal provisional selector and the unresolved gate

For **reanalysis of this neutral corpus**, choose the first observation after a
unit increase of the eligible scene counter, with positive CPU-time and normal
mode/phase checks. Exclude the first restored group because its previous boundary
was not observed. Require all other CPU-positive observations for that scene to
agree on the captured gameplay projection. Preserve rejected and repeated samples.
On a missing counter, rewind, zero CPU-time candidate, phase change or disagreement,
stop rather than fall back to the last sample. Label the result
`repeatable_poll_observations`, not `completed_tick_parity`.

Before generalizing, capture unconditional scene counter +0, render counter +4,
and both halves of performance start time alongside +8 and queue state. They can
expose more ambiguity but cannot by themselves prove exact phase placement. Do
not hard-code the observed 124 counter difference or assume one VI per tick.

The completed-boundary gate remains open. The smallest robust escalation is a
source-placed, preallocated trace record written immediately after the desired
scheduler/counter boundary, with an explicit monotonically increasing sequence
and commit marker. Lua reads that record and checks the marker before/after;
it must detect overwrite/missed records instead of relabeling live state. This
avoids confusing later live-memory changes with the recorded boundary. A phase
marker alone may suffice only if its active interval and coherent live reads are
also proven, including rendering and next-tick entry. Validate instrumentation
against unchanged input/result behavior before using it as the oracle.

Do not report last-per-scene equality as frame-exact gameplay or promote the
current neutral result to input/target/completion/restore parity. Preserve it as
repeatability evidence, qualify exact placement next, and stop input-sensitive
expansion if that placement remains incoherent.
