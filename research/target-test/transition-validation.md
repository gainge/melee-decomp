# R21 timer and control transition experiment

R21 now has four identical 240-tick neutral traces and two identical 160-tick X
traces, including observation-delay arms. A fresh consumed X press first affects
fighter input and action at completed tick **85**; JumpF begins at **88**. HUD
activation occurs at **124**, and the match timer first increments at **125**.
Control and timer activation therefore differ by 40 ticks in this tested path.

[The versioned evidence](experiments/transition-validation-v1.json) retains
per-run provenance, hashes, exact commands, comparisons and the rejected longer
action attempt. Every repeated sample field is compared, including raw padding,
queue metadata, all pad layers, object headers, control histories and RNG.
All runs preserve the accepted [eight-tick prefix](paired-input-validation.md).

| Fixture | Runs | Completed ticks each | Result |
| --- | --- | ---: | --- |
| Copied-runtime neutral | transition-01/02/03 | 240 | Exact equality, 0/0/100 ms pauses |
| Stable-runtime neutral | stable-neutral-01 | 240 | Every sample field equals the copied-runtime neutral traces |
| Early X negative test | transition-x-01 | 240 | X at 25–34/release 35 is conditioned but current fighter input is reset; selected movement/action equals neutral |
| Stable-runtime X | stable-x-01/02 | 160 | Exact equality, 0/100 ms pauses; press 85/hold 86–94/release 95 |
| Longer shifted-X attempt | transition-x-02 | 177 retained rows | Rejected at phase/outcome change; original evidence unchanged |

The [stable installation](stable-dolphin-runtime.md) was first qualified through
three matching eight-tick boots before the longer experiment resumed. These
results complete this bounded work packet, **not full R21 qualification**.

## Source and capture contract

[VsSceneState](../../src/melee/gm/types.h#L1252) maps the 48-byte match block at
`8046b6a0`: phase at 0, HUD enabled at 5, outcome at 8, frame count at `0x24`,
seconds at `0x28`, subframes at `0x2c`. All multibyte values are big endian.
[Timer processing](../../src/melee/gm/gmvs.c#L1240) returns with HUD disabled;
the scene callback runs before GObj processing, so a scheduler-side HUD change
can precede the first increment by one completed tick.

[The countdown callback](../../src/melee/gm/gmvs.c#L502) calls
[ftLib_800868A4](../../src/melee/ft/ftlib.c#L410), clearing fighter `x221D_b4`.
[The input process](../../src/melee/ft/fighter.c#L1777) has additional gates
`x221F_b3` and `x2224_b2`, then clears current input when `x221D_b4`,
`x2224_b2` or debug pause bit 2 is set
([reset branch](../../src/melee/ft/fighter.c#L2119)). Its action callback also
depends on `x2219_b5`. A cleared end-of-tick flag alone is not proof that input
was effective earlier in that tick.

The [v2 probe](scripts/run_gdb_transition_probe_v2.ps1) preserves all v1 reads
and instruction/queue/object guards and adds completed-boundary fighter bytes
`0x2218..0x2227`, the 80-byte input structure at `0x620`, and the input callback
pointer at `0x219c`. The neutral run uses a 240-tick budget and a 600-second
navigation-plus-capture deadline, with a 120-second maximum individual wait.
Normal completion stops at the tick budget; deadline, route, identity, target,
phase/outcome or packet failure rejects the capture and retains diagnostics.
No earlier fixture is overwritten.

[The new auditor](scripts/audit_transition_probe.py) checks original packet
payloads, full counters, identity, histories and repeat state in master/copy/game.
It compares exactly eight initial rows to v1 separately from full-run equality.
Only the new control fields are absent from that cross-schema comparison;
repeated v2 traces compare all sample fields, including padding and pointers.

The first trace retains neutral consumed input, Pichu/course 56, ten targets,
phase/outcome zero and continuous counters through tick 240. Its match frame
count is 116 at the endpoint. These selected records are not snapshot closure.

The status animation process is installed at priority 0
([registration](../../src/melee/if/if_2F6E.c#L31)) and dispatches its completion
callback when animation ends ([callback](../../src/melee/if/if_2F72.c#L59)).
Fighter input runs at priority 3
([registration](../../src/melee/ft/fighter.c#L897)). This permits countdown input
unlocking to take effect in the same tick, unlike the pre-scheduler match timer.

The source-limited fighter input auditor preserves all three held-button
histories and the current pressed/released fields. While the reset gate is set,
current held/edge values are zeroed but the third held history retains raw X;
continuing to hold X across the gate therefore need not create a new fighter
press. A fresh X press is checked by
[the jump input path](../../src/melee/ft/kinds/ftCommon/ftCo_Jump.c#L31).
This model only covers neutral/X, the observed human route and the captured
non-hitlag input path; other gates remain explicit rejections.

RNG is not constant over the extended neutral trace: the first change occurs at
tick 25, further changes occur through 43, and another occurs at 235. All retained
RNG values match exactly across the three runs. This supersedes any inference
that the initial eight-tick constant seed persists throughout neutral gameplay;
it does not identify the individual RNG consumers.

## Consumed-input calibration

`transition-x-01` uses the separate `pichu-transition-x-v2.dtm`: one X interval
at zero-based movie polls 3780–3799, with all preceding and subsequent bytes
copied from the accepted movie. Actual queue capture places X at ticks 25–34
and release at 35. All three conditioned pad layers pass exact edge and repeat
checks; the source model also matches the complete 80-byte fighter input
structure. Current fighter held/pressed values remain zero during the pulse,
while the third held history retains X until release. All captured action,
position, velocity and animation fields match neutral over all 240 ticks.
This is an audited pre-control negative test, not an action-response success.

The successful candidate shifts the pulse 120 poll records to 3900–3919.
Captured raw input verifies press 85, nine holds and release 95 in both repeats; this local
calibration does not establish a global movie-record-to-gameplay-tick mapping.
The unused `pichu-transition-x-v1.dtm` candidate was never executed.

## Resumed action capture on the stable installation

After [stable-path qualification](stable-dolphin-runtime.md),
`stable-neutral-01` reproduced all 240 sampled rows exactly against the three
copied-runtime neutral traces. `stable-x-01` then completed and audited 160 ticks
with the shifted `pichu-transition-x-v3.dtm`. Its actual raw queue contains a fresh
X press at 85, holds through 94 and release at 95. Master/copy/game histories,
repeat counters and the entire captured fighter input structure match their
source-backed neutral/X contracts.

All retained sample fields match neutral through tick 84. At 85, fighter held
and pressed input become X, action becomes KneeBend (`0x18`), and animation
changes. Position and velocity first differ at 88, when JumpF (`0x19`) begins.
The input-reset gate first clears at 85, whereas HUD enables at 124 and the timer
first increments at 125. Thus the first effective X input in this normal-entry
path is 40 completed ticks earlier than the first timer increment. The source
gates and earlier negative pulse support this boundary; this is not an exhaustive
all-input/all-character controllability proof.

The original 240-tick shifted-X attempt (`transition-x-02`) was reconciled and
closed before stable setup work. It retains 177 rows and rejects when phase/outcome
changes at 177 (raw phase 1/outcome 4), after action state 0 appears at 176. Its result,
packet logs and movie remain unchanged. The new 160-tick budget deliberately
ends before this condition, and does not reclassify the rejected full run.
The 160-tick action comparison explicitly uses the first 160 rows of the 240-tick
neutral control; the remaining 80 neutral rows remain in evidence.

The final `stable-x-02` action repeat adds 100 ms host pauses between frozen raw
reads and matches every sample field exactly. Both action runs retain ten targets
and phase/outcome zero through 160; their endpoint match frame count is 36. Full
R21 remains in progress.

## Reproduction, verification and remaining gates

Use the stable V4 runner and a fresh trial name. Neutral capture uses the accepted
movie and `-Count 240`; action capture uses `pichu-transition-x-v3.dtm` and `-Count 160`.
Exact Windows commands and executed-script hashes are in the versioned JSON.
The neutral240/action160 comparison explicitly retains the entire action run and
compares it to a declared 160-tick control prefix; it does not call the extra
80 neutral ticks a divergence or silently discard them from evidence.

```sh
.venv/bin/python -B research/target-test/scripts/audit_transition_probe.py transition-01 transition-02 transition-03
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py stable-neutral-01
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py --action stable-x-01 stable-x-02
.venv/bin/python -B research/target-test/scripts/compare_transition_action.py stable-neutral-01 stable-x-01
```

All 52 tooling tests pass. All owned runtimes closed and the original save hash
remains pinned. The rejected attempt's first 160 retained rows equal the successful
160-tick action sample rows; this is an explicit row comparison, not promotion
of its full packet stream with diagnostic suffix to accepted status.

Still open: complete observer nonperturbation, cross-core/build comparisons,
target-hit/completion and exported result offset, same-modern-runtime save/restore
with suffix replay, state/snapshot closure, physics/collision fidelity and
throughput. The X corpus supports bounded input/history and selected-action
regressions. It does not unlock full standalone simulation or change the
provisional Captain Falcon native pilot/R24 dependency.
