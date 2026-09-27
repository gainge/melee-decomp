# R21 allocation and address reuse validation

This separate 240-tick fixture qualifies observed GObj, process and item lifetime
generations across address reuse. It preserves the successful route through tick
180, then attempts B at 181 and 221 with neutral axes. Only the second post-T3 press
produces a Thunder Jolt: item kind 91, serial 11, initialized at tick 238. R21
remains in progress.

## Input behavior and user guidance

Pichu stays in Dash (action 20) across the first B press. Before the second press
Pichu is in Wait (14), then enters neutral special (341). The captured input is
valid transport evidence even when the requested action does not occur. Do not
label this as two successful neutral specials or a repeated projectile lifecycle.

The user identified the dash after T3 as the likely obstacle. For a future
consecutive-jolt fixture, release left immediately after T3 instead of initiating
dash, allow the first neutral-special animation to finish before pressing B
again, and finish before the moving platform descends into the death boundary.
Confirm actionable states and consumed input; do not assume a movie-poll estimate
or an animation duration is already qualified.

## Observer comparison

`allocation-01` is the Control. Common captures include all paired inputs/gameplay,
geometry and joints through 240; item identity/free/victim hooks from completed
154 through 240; seven scheduler snapshots; and the already-qualified scheduler
hooks from 154 through 180. `allocation-02` adds constructor/process hooks after
180 with 0 ms delay. `allocation-03` repeats with 100 ms delay.

Every arm uses a fresh owned stable Dolphin process and isolated user directory,
original DOL, pinned CPUCore 1/single thread/fixed RTC and No Audio Output with
emulated DSP enabled. The first 180 raw tick records and 17,309 pre-intervention
request/reply pairs remain equal to the old successful route. The changed suffix
compares against the independent Control. No terminal outcome or export occurs.

## Accepted result

[The machine-readable report](experiments/allocation-validation-v1.json) retains
all three arms, exact reproduction commands and immutable hashes.

Three new GObj lifetimes, twelve process lifetimes and one item lifetime all reuse
observed freed addresses. The ledger contains 248 generations, with unknown seed birth
times and generation numbers relative to the observation window. A target GObj freed at
168 becomes an effect at 181, retires at 201, and becomes the Thunder Jolt at 238. The
item userdata changes from target kind 209/serial 9 to jolt kind 91/serial 11. All seven
scheduler graphs match the source-modeled insertion/removal history. Removing 388 added
exchanges restores the entire Control stream and all shared fields; complete 0/100 ms
Trace streams and generation ledgers repeat exactly. All 9,271 declared-reference
relocations preserve equality; nine corruption controls reject. All 216 tests pass. V10
preserves 23 reports and 1,359 overlapping evidence entries; the prior 22 reports/1,263
entries reverify. All three owned runtimes are closed.

| Completed tick | Live owners | Live processes |
| --- | --- | --- |
| 154 | 77 | 146 |
| 157 | 76 | 136 |
| 168 | 75 | 126 |
| 180 | 75 | 126 |
| 200 | 76 | 127 |
| 220 | 75 | 126 |
| 240 | 77 | 137 |

The temporary and final effect owners have classifier 8/plink 11 and priority 15
`efLib_Update` processes. The jolt has classifier 6/plink 9 and ten item processes.
[The V10 index](experiments/reference-traces-v10.json) preserves earlier evidence
and rejections. The comparison remains exact for raw padding and pointer bytes.

## Lifetime model and limits

The ledger seeds the complete live owner/process graph and item identities at
154. Seed creation times remain unknown; generation numbers are relative to this
observation window. Each constructor, process setup and item
identity initialization creates a new identity; each corresponding free retires
that identity. `reused_from` links a new allocation to the preceding observed
occupant of its address. An address can have multiple successive generations,
including reuse within one tick; it cannot simultaneously name two live ones.

Pinned source `CreateGObj` insertion mode 0 and `HSD_GObjProc_QueueProc` predict
owner order, global priority queues and owner child chains. All seven captured
graphs must agree with that event history. Item kind/serial/backlink checks and
the captured allocation counter reject missing births or generation rebinding.
Constructor checks preserve the exact write set and leave `+0x34` uninterpreted.
No process or userdata is read after its free.

The canonical artifact is `r21-allocation-generations-v1`, a partial lifetime and
membership ledger. It does not replace V5 or make the raw trace fully pointer
neutral. Synthetic relocation moves only declared fields used by the ledger,
preserving physical-address reuse. Raw retained fields and packets still compare
exactly, including padding and references outside the ledger.

Actual callback dispatch is not traced in this fixture. General allocator pools,
serial wrap, reset/cross-build generations, other delayed actions, stale victim
references across reuse and full mutable-state/observer closure remain open.
The next bounded step is to distinguish remembered old-generation victim references
from a new item occupying the same address. A two-jolt follow-up is separate and
should use the user's earlier dash release and platform timing guidance.

## Reproduction

The report retains exact Windows commands for all three arms. Use fresh trial,
movie and report/artifact names; accepted outputs and executed runners are frozen.

```sh
.venv/bin/python -B research/target-test/scripts/make_allocation_movie_v1.py --base research/target-test/local/gdb-r21/pichu-route-aligned-v1.dtm --output research/target-test/local/gdb-r21/pichu-allocation-v1.dtm
.venv/bin/python -B research/target-test/scripts/build_allocation_report_v1.py --control allocation-01 --trials allocation-02 allocation-03 --output research/target-test/experiments/allocation-validation-v1.json --artifact-dir research/target-test/local/allocation-generations-v1
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py'
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

All interpretation uses commit `800752fd81d8d6765fc2dc48584e3ded7f353289`; binary,
source, recipe, runner and evidence hashes are retained in the report. The older
startup-padding rejection, full successful route and pause corpus remain frozen.
Native gameplay, subsystem removal and throughput remain unqualified.

Installation, source save, default configuration and registry remain unchanged
within each trial. Firewall rule snapshots are equal and record no agent
mutations. NVIDIA cache metadata changes remain recorded; this does not qualify
cold-cache isolation.
