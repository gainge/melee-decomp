# Selected gameplay phase capture

Fresh gameplay-phases-01/02 captures (0/100 ms host delay) pass the complete route,
payload/order audits and exact incremental observer/repeat comparisons. See the
frozen [report](experiments/gameplay-phases-validation-v1.json) and
[V17 index](experiments/reference-traces-v17.json). All 298 tooling tests pass;
30 reports and 1,960 overlapping evidence hashes verify. Both owned runtimes
and stable-launcher wrappers closed successfully. R21 remains in progress.

The frozen runner `run_gdb_gameplay_phases_v1.ps1` extends the accepted part-map
runner without changing its movie, settings, old fields or gameplay input. It
captures neutral tick 84 and the existing callback/lifecycle window at ticks
155–157. All original completed samples, target hits and result exports remain
required. Use the stable launcher with probe `gameplay-phases-v1`, `-Plan`, fresh
trial names, `-Connected -FixedRTC -Count 500`, and `-MaxSeconds 900`.

The second capture uses registered `gameplay-phases-v2` with `-PauseMs 100` and
`-MaxSeconds 1200`. Its source differs only in the default trial, version label
and host-timeout default/range; the report verifies this exact source delta.
No capture/read or input logic changed. The timeout is a host limit, not a guest
simulation setting. Preserve both executed versions and use fresh trial names.

## Observed result

Each arm contains 224 phase events and 103 state snapshots: 25 at tick 84 and 26
each at ticks 155–157. Both optional callbacks dispatch at all four ticks (scene
`8016d800`, pre-GObj `80225754`). All 25 priorities receive entry/exit evidence;
21 are occupied at tick 84 and 22 at each later tick. Empty lists remain explicit.
At tick 157 priority 14, the remaining count changes 9→8 and cleanup reduces the
live scheduler graph from 77 owners/146 processes to 76 owners/136 processes.

All 52,716 added exchanges per arm are bound to exact reads, instruction resumes,
and arm/disarm episodes. Removing them recovers the entire accepted partmaps-01
stream and every old retained field/packet association. The old V7 projection
also matches directly. Both complete new streams, all retained gameplay fields,
and the partial value view repeat exactly. Host metadata retains its real trial,
process, timing and archive differences.

The source-typed partial view binds all 1,442 fighter hurt-capsule observations
within the 14-entry declared count and 721 JObj ECB references to primary joints
per arm. It retains stored hurt positions, flags, capsule values and ECB parameters.
Unknown joints, wrong collision owners and unqualified ECB variants reject.
Eleven corruption controls reject; stored-matrix changes remain visible, two
synthetic reference relocations preserve the partial view while changing raw
records, and an excluded header byte remains a raw difference. Relocation controls
cover named references only, not a whole guest address-space relocation.

The prior 29 reports and 1,871 overlapping evidence hashes reverify unchanged.
The companion adds a bounded phase contract; remaining field and fixture gaps
below still prevent declaring the entire R21 gameplay oracle complete.

## Phase contract

The original DOL and source commit remain the accepted identities. New sites are
checked against original instructions before launch and at runtime:

| Phase | Stop | Instruction / resume | Meaning |
| --- | --- | --- | --- |
| After PAD | `801a4dec` | Existing paired boundary | Selected input consumed; master conditioning completed |
| Scene dispatch | `801a4e80` | `7d8803a6` / `801a4e84` | r12 is about to enter LR and dispatch the scene callback |
| After optional scene | `801a4e88` | `887e0020` / `801a4e8c` | Record whether dispatch was observed |
| Pre-GObj dispatch | `801a4f98` | `7d8803a6` / `801a4f9c` | Records optional pre-GObj callback dispatch |
| After optional pre-GObj | `801a4fa0` | `481ebd5d` / `80390cfc` | Enter RunProcs, before its prologue and priority processing |
| Priority entry | `80390d70` | `938dc194` / `80390d74` | Read r28 and the current priority head before traversal |
| Priority exit | `80390e90` | `3bbd0004` / `80390e94` | Traversal and delayed cleanup complete; priority not incremented yet |
| Completed | `801a4ff0` | Existing paired boundary | Scene/game counters have advanced |

Every priority receives entry/exit metadata, including empty lists. Gameplay state
is captured after each priority whose head was nonnull at entry. Reading only the
head at exit would miss a list emptied by deferred destruction. A visit or a
nonnull head is not proof that every callback invoked; the earlier invocation
trace retains that distinction. No retired process is dereferenced at exit.

## Selected state and comparison scope

Each state retains the existing primary Pichu gameplay record, live item/target
list and hit capsules, part/joint bindings, original map slices and interpolation
graph, and complete current owner/process queues and scheduler control fields.
Additional fighter byte ranges retain core motion/position/velocity, input and
timers, full CollData and ECB lock, animation values, hurt capsules, damage/hitlag/
jumps, callbacks and flags. All 46 primary JObjs and the stage target-slot JObjs
are read in full (136 bytes each), retaining transforms, stored matrices and flags.

A partial value view uses explicit source offsets for fighter motion/input,
ECB histories and surfaces, typed JObj ECBSource references and declared fighter
hurt capsules, item kind/creation serial/state/transform, and joint stored values.
It excludes unbound pointers and unmodeled fields explicitly. The complete
raw phase records remain authoritative; excluded-byte differences cannot pass a
raw comparison. Stored matrices may be dirty or stale. No guest matrix setup or
animation evaluation is invoked by the observer.

Payload audits check every read and nested record range. Phase-order checks require
all four outer phases and every occupied priority state, with coherent counters,
dispatch history, and no current invocation or deferred mutation at priority exit.
Removing all new phase/read/control episodes must reproduce the entire old
part-map packet stream and all retained old fields exactly. The complete new
streams and all fields must then match a fresh delayed repeat.

This remains selected reference diagnostics. Full item damage/collision coverage,
arbitrary stage graphs, None/Fixed ECB variants, phase-local hitbox/victim
references, animation/script cursors, RNG draw order, other scheduler/input paths and broad observer/state
closure remain separate requirements. These snapshots do not establish portable
savestates, freshly evaluated world geometry, native gameplay or throughput.

## Recheck local evidence

From the repository root, with the ignored local captures and original assets
present, run the payload, phase-order, host and old-stream audit for either arm:

```bash
.venv/bin/python -B research/target-test/scripts/audit_gameplay_phases_v1.py gameplay-phases-01
.venv/bin/python -B research/target-test/scripts/audit_gameplay_phases_v1.py gameplay-phases-02
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_gameplay_phases_v1.py
```

The report builder additionally checks full repeat equality, launcher archives,
V7 compatibility, corruption controls and the prior corpus. It refuses to
overwrite an existing report; preserve the accepted report and executed runners.
