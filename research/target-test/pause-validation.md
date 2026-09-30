# R21 pause/resume scheduler validation

> Retained historical scheduler evidence. Pause/resume is outside the
> [current MVP scope](native-plan.md#scope) and creates no native implementation
> or acceptance requirement.

The separate Start-input fixture qualifies actual scheduler mask skips at
completed ticks 155–157 and resumed calls at 168–170. It does not replace the
successful full-route V5 fixture. R21 remains in progress.

## Capture and comparison

`pause-01` is the independent Control, retaining input/gameplay, geometry, joints,
lifetimes, scheduler snapshots and pause-state reads. `pause-02` adds invocation
stops with 0 ms delay; `pause-03` repeats with 100 ms delay. Each uses a fresh owned
Dolphin process/user directory, the original DOL, pinned CPUCore 1/single thread,
fixed RTC and No Audio Output with emulated DSP enabled.

The derived movie adds Start to only polls 4039/4040 and 4065/4066. Actual consumed
input verifies Start 155 and 168; this is no general movie-poll/tick mapping.
Ticks 1–154 and 17,309 pre-intervention request/reply pairs equal the earlier
successful-route invocation fixture. The changed suffix compares against the
independent pause Control. Every arm ends at 172, without outcome or export.

[The machine-readable report](experiments/pause-validation-v1.json) records all
three accepted arms and their immutable evidence. Stripping exactly 72,156 added
request/reply pairs per Trace restores the complete Control stream and shared
fields. Both complete Trace streams and partial sidecars match exactly. All 201
tooling tests pass; [V9](experiments/reference-traces-v9.json) preserves 22 reports
and 1,263 overlapping evidence entries. The previous 21 reports/1,164 entries
reverify. All three owned runtimes are closed.

## Measured scheduler behavior

| Completed pass | Epoch | Latched mask | Visits | Calls/returns | Mask skips |
| --- | --- | --- | --- | --- | --- |
| 155 | 2 | 0x82fffa | 146 | 6 | 140 |
| 156 | 0 | 0x82fffa | 146 | 6 | 140 |
| 157 | 1 | 0x82fffa | 146 | 6 | 140 |
| 168 | 0 | 0 | 146 | 146 | 0 |
| 169 | 1 | 0 | 146 | 146 | 0 |
| 170 | 2 | 0 | 145 | 145 | 0 |

All 875 visits have a matching next-process advance. There are 455 calls and 455
returns, 420 real mask skips and 2,672 invocation events. Every one of the 140
masked process identities invokes in the first resumed pass. The primary fighter's
15 processes contribute 45 mask skips and 45 resumed calls.

The six callbacks that continue while paused are `fn_801A4BD0`, `fn_801A0E34`,
`fn_800204C8`, `ifTime_UpdateTimers`, `fn_8002F360` and `fn_8016C7D0`. Scene counters
continue; the captured match frame increases 30→48 over 154→172. Do not interpret
normal pause as a stopped scene loop or frozen match timer in this fixture.

Five scheduler snapshots 154/157/167/170/172 contain 77/77/77/76/76 owners and
146/146/146/136/136 processes. Ten processes and their target owner retire after
callback return at predecessor 169, with delayed flag 40000000; no creation/reuse
occurs. The destroyed target's retired priority 16 process has no visit. The
untraced 157→167 gap has state/topology/lifetime observations only.

## Source layout and comparison view

All interpretation uses commit `800752fd81d8d6765fc2dc48584e3ded7f353289`. The original
DOL loads/stores in `gm_801A4D34` establish scene cached/applied masks at +0x20/+0x28
and the pre-GObj callback at +0x30. Pinned `types.h` comments overstate these nested
offsets by 0x10; actual C member layout agrees with the DOL. The symbol is 0x40 bytes,
while the runner captures 0x4c. Padding and the extra 12 bytes stay in the raw oracle
and are excluded from the partial sidecar.

`r21-pause-scheduler-sidecar-v1` uses 227 fixture-local structural owner/process/table
identities and 71 field patterns. It covers only scheduler snapshots/events,
observed owner retirements, invocation events and pause state. It is not V6 or a
full gameplay interchange format. Synthetic relocation changes 26,274 declared
reference locations with identical output. Eight deliberate corruptions reject
or change the comparison as expected; raw-only padding changes remain visible to
the raw oracle even though excluded from the sidecar.

Epoch/flag skip branches, other delayed actions, allocation/reuse generations,
remaining reference ownership and broader observer/full-state closure remain
open. The earlier startup PADStatus-padding rejection and all older evidence
remain frozen. The next bounded step is a separate allocation/reuse fixture with
explicit lifetime generations and exact fresh repeats.

## Reproduction

Build the changed movie once under a new name:

```sh
.venv/bin/python -B research/target-test/scripts/make_pause_movie_v1.py --base research/target-test/local/gdb-r21/pichu-route-aligned-v1.dtm --output research/target-test/local/gdb-r21/pichu-pause-v1.dtm
```

Run the Control followed by two Trace arms with unused trial names. Exact Windows
commands are retained per arm in the report. Never overlap Dolphin processes or
reuse/overwrite an accepted trial directory. Rebuild the report only to new
output/artifact paths:

```sh
.venv/bin/python -B research/target-test/scripts/build_pause_report_v1.py --control pause-01 --trials pause-02 pause-03 --output research/target-test/experiments/pause-validation-v1.json --artifact-dir research/target-test/local/pause-projection-v1
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py'
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

The archived runner's inherited `scope` prose mentions the older 500-tick route;
its `pause-v1` version, explicit 172 limit, actual result and this bounded contract
are authoritative. Keep the executed runner unchanged.

Installation/source save/default config/registry remain unchanged in each trial;
firewall snapshots record no agent mutations. External NVIDIA cache metadata
changes remain recorded in the report. This is no cold-cache, rendering-removal
or full uninstrumented-equivalence claim.
