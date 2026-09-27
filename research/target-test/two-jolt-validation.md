# Two consecutive standing Thunder Jolts

The corrected post-T3 sequence produces two distinct Thunder Jolts and leaves
Pichu alive and idle at tick 300. Control and fresh 0/100 ms Trace captures pass
exact input, gameplay, packet and allocation comparisons. See the frozen
[report](experiments/two-jolt-validation-v1.json) and
[V14 corpus index](experiments/reference-traces-v14.json).

The earlier [one-jolt fixture](allocation-validation.md) remains frozen. The user
identified its post-T3 dash as the obstacle: B181 was consumed during Dash, while
B221 started the only neutral special. This separate fixture removes the left
input from tick 177 onward. T3 breaks at 168, and the intervening R/landing inputs
through 176 remain unchanged.

## Consumed inputs and actions

| Event | Captured gameplay tick |
| --- | --- |
| Last unchanged completed tick | 176 |
| Neutral stick replaces the dash input | 177 |
| First B: Wait14 → SpecialN341 | 178 |
| First jolt: kind91, serial11 | 195 |
| First return to Wait | 235 |
| Second B: Wait14 → SpecialN341 | 238 |
| Second jolt: kind91, serial12 | 255 |
| Both jolts present in completed item lists | 255–277, 23 snapshots |
| First jolt destroy request and userdata free | 278 |
| Second return to Wait | 295 |
| Capture ends, Pichu alive and idle, seven targets remaining | 300 |

Both B presses have neutral main/C-stick axes and zero analog triggers. Raw
queue selection and one-entry consumption are checked against packet evidence;
master/copy/game press and release edges agree. No Dash or Run state occurs in
the changed suffix. The 176-tick prefix matches the accepted full route exactly.

The pinned Pichu motion table binds SpecialN341 to the shared Pikachu callbacks.
Those callbacks spawn the item from an animation command and return to Wait when
animation frames run out. Original `PlPcAJ.dat` submotion295 declares 58 frames.
The movie uses a 60-tick gap between B presses; the capture, rather than that asset
duration alone, establishes the actual idle boundaries at 235 and 295.

The first jolt uses item/GObj addresses `80c47a20`/`80c479c0`; the second uses
`80c3f2c0`/`80c3f260`. Their serials are distinct, and both are simultaneously live.
This is stronger evidence than counting two button presses or two observations
of one projectile. Allocation identities must still distinguish prior target
occupants of these addresses.

## Reproduction and validation

Use the repository `.venv` for Python. The movie builder requires the original
aligned-route SHA256 and refuses to replace an existing output or recipe:

```sh
.venv/bin/python -B research/target-test/scripts/make_two_jolt_movie_v1.py --base research/target-test/local/gdb-r21/pichu-route-aligned-v1.dtm --output research/target-test/local/gdb-r21/pichu-two-jolt-v1.dtm
```

The candidate SHA256 is
`81e84ad1bd31061822b316e6099f8a955883c165be670dd93659841141d09059`.
The changed movie begins at poll4083. The two-polls-per-tick suffix is specific to
this fixture and is checked against actual consumed inputs; it is not a general
movie scheduling interface. Startup/navigation and the existing movie header
are preserved.

From native PowerShell, select a fresh trial name for every run:

```powershell
& .\research\target-test\scripts\run_gdb_two_jolt_v1.ps1 -Trial two-jolt-01 -Observation Control -Connected -FixedRTC -Count 300 -MaxSeconds 900
& .\research\target-test\scripts\run_gdb_two_jolt_v1.ps1 -Trial two-jolt-02 -Observation Trace -RepeatControl two-jolt-01 -Connected -FixedRTC -Count 300 -PauseMs 0 -MaxSeconds 900
& .\research\target-test\scripts\run_gdb_two_jolt_v1.ps1 -Trial two-jolt-03 -Observation Trace -RepeatControl two-jolt-01 -Connected -FixedRTC -Count 300 -PauseMs 100 -MaxSeconds 900
```

The runner derives from frozen allocation-v1 with a 300-tick horizon, a 176-tick
unchanged-prefix check and the new pinned movie/recipe. Input, geometry, joint,
item/victim and completed scheduler captures remain shared by Control and Trace.
Trace additionally observes constructors/process queues/frees after tick180.
Executed runners, raw records and RSP events remain immutable.

## Observer and lifetime checks

Removing exactly 904 added RSP exchanges from each Trace arm recovers the entire
independent Control stream and every shared retained field/packet association.
Both complete Trace streams and the 260-generation allocation views repeat
exactly. The unchanged route prefix contains 176 paired ticks; the original
pre-intervention packet prefix contains 17,309 exchanges.

Across eleven scheduler snapshots, four new GObj, twenty-two process and two
item lifetimes agree with the source-modeled insertion/removal history. Three
GObj, twenty-one process and both item lifetimes reuse addresses whose earlier
retirements were observed. One GObj/process address has no earlier occupant in
the bounded ledger; that does not establish a fresh underlying pool allocation.
The second jolt's owner reuses the first special's effect owner, which retired
at215. Jolt11 inherits target9's item address; jolt12 inherits target3's.

All 15,538 declared-reference relocations preserve the partial generation view,
and nine corruption controls reject. Eight sequence tests exercise successful
recovery plus rejected dash, missing idle/edge, duplicate identity, stock loss,
retirement rebinding and missing overlap cases. The full suite passes 255 tests.
All three owned runtimes are closed. The prior 26 reports/1,512 evidence hashes
reverify; V14 preserves 27 reports and 1,617 overlapping evidence hashes.

## Scope

Survival through 300 establishes a safe observed sequence in this entry. Pichu's
suffix Y values range from approximately −46.332 to −44.541, ending at
`(-71.892944, -44.540722, 0)`. This does not measure the platform's latest safe
deadline or establish survival for arbitrary delays. No stock loss or terminal
outcome occurs in this bounded capture.

The two births, simultaneous live interval and first retirement do not prove a
projectile hit, an active collision against a reused address, or course completion.
The allocation companion is separate from the successful-route V7 view and the
earlier remembered-victim companion. Shared observer perturbation, broader input
conditioning and the missing selected-gameplay phase snapshots remain R21 gaps.
