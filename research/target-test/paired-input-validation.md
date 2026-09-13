# R21 paired Pichu input and gameplay reference

The original-DOL Pichu route now captures the selected raw controller queue
entry and the resulting fighter state for each of the first eight gameplay
loop ticks. Two audited cold boots produce identical records across all eight
ticks, including a second run with 100 ms observation pauses at each frozen raw
read. Both consume connected neutral input throughout, and all shared gameplay
fields match the prior
[initialization capture](pichu-initialization.md) exactly.

[The probe](scripts/run_gdb_paired_probe.ps1) combines the existing
[input-consumption checkpoints](gdb-input-validation.md) with the verified
normal-menu Pichu route. [The auditor](scripts/audit_paired_probe.py) checks raw
queue selection/consumption, three conditioned controller layers, source
instruction guards, fighter identity and retained RSP payloads. This is a
bounded reference corpus, not full R21 qualification.

[The machine-readable report](experiments/paired-input-validation.json) retains
both captures, evidence hashes and comparison results. All sample fields compare
exactly; run-level host timestamps are outside the sample comparison. Both owned
runtimes closed, and the original memory-card hash remains unchanged.

## Tick contract

| Checkpoint | Observed state |
| --- | --- |
| `801A4DE8` | Counters and RNG before master renewal |
| `80377538` | Interrupts disabled; selected raw queue entry and queue metadata, each read twice |
| `80377584` | r25 identifies that entry; qread advances once and qcount decreases once |
| `801A4DEC` | Master input after renewal |
| `801A4FF0` | Completed counters, game/copy input, RNG and fighter/course/match state |

Both runs consume slots 3,4,0,1,2,3,4,0 from the five-entry queue.
Controller-0 raw bytes 0–10 are zero on all eight ticks (including success/error
byte 10); the unused padding byte and disconnected-port data remain in the
records and comparison. No fields are discarded because they are inconvenient
to compare. This maps actual consumed input to each sampled tick; it does not
assign a unique movie record index to that tick.

The [controller source](../../src/sysdolphin/baselib/controller.c#L351) converts
raw input into master state; copy and game state have separate histories. All
three controller layers are now captured, including the CopyStatus buffer used
by menus and CSS. The [CSS contract](css-calibration.md) remains relevant to
normal initialization, but its snapshots alone were not a raw-input contract.

## Input history matters

The first gameplay tick has neutral raw input, held buttons 0, last buttons
`0x1000`, pressed 0 and released `0x1000` in master, copy and game records.
That is the release of the CSS Start press. The second tick has zero in those
fields. Neutral input therefore does not imply a zero-initialized controller
history. A reset/snapshot contract must preserve the relevant histories and
repeat counters; do not silently zero them when starting a standalone step.

## Object validity and scope

The player has state 2, character kind 24 and a valid transformed entity index.
The entire 56-byte GObj is retained: classifier 4, userdata kind 4, bounded
userdata pointer. The fighter header confirms its backlink, kind 23, player ID
0 and spawn number; controller index is 0. Position, self velocity, action,
animation, course 56, ten targets and match header are captured at the completed
boundary. See [GObj layout](../../src/sysdolphin/baselib/gobj.h#L13) and
[fighter layout](../../src/melee/ft/types.h#L1127).

These checks strengthen the earlier initialization probe; they do not prove
arbitrary stale-pointer rejection or full object-lifecycle/snapshot closure.
The fighter moves during the eight observed ticks, while the match frame timer
remains zero. First controllable/timed-frame identification, timer activation,
non-neutral gameplay, target destruction, cross-core/build comparisons,
save/restore and throughput remain open.

The shared-state comparison with the earlier capture is a limited check of the
additional input-observation sites, not proof that all debugger effects are
absent. Only shared fields can be compared to that earlier run; the new raw
queue/controller/object-header fields require comparison between paired runs.
Full R21-dependent gameplay claims remain gated. Scoped standalone input-history
and movement regression experiments can use this corpus with these limits.

## Reproduction

```sh
.venv/bin/python -B research/target-test/scripts/audit_paired_probe.py paired-01 paired-02
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
```

Run the PowerShell probe with a fresh trial name and the pinned movie:
`-Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm
-MaxSeconds 300 -StopWaitSeconds 120 -Count 8`. `-PauseMs 100` adds 100 ms between
raw reads while the guest is halted with interrupts disabled. It is an explicit
observation-delay arm, not guest input or a gameplay pause command.

The probe retains the isolated user/save setup, fixed RTC, single CPU thread,
original executable and no-cheat configuration. Exact executed scripts, movies,
packet logs and initial settings remain in ignored local storage. All 38
research tooling tests passed, including wrong-object classifier/player and
inconsistent copy-input rejection.
