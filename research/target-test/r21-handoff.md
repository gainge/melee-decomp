# R21 agent handoff — 2026-09-12

## Current decision and what to read

[Poll mapping](poll-mapping-validation.md) repeats and explains the107→108
one-poll stride. [Target geometry](route-geometry-validation.md) confirms the
original movie missed static T2 (slot202), while T1/slot199 and moving T3/slot208
broke150/167. Its preserved natural failure is276/outcome277/export152.

The versioned timing intervention restores T1/T2/T3 at150/157/168. Two full
fresh-boot traces, `route-aligned-02` (100ms) and `route-aligned-03` (0ms), match
every retained sample, geometry, target event and terminal/export field. All ten
targets break by446, outcome6 is stored447, and both complete result exports retain
match frame322. Every intended consumed input85–446 matches.

`route-endpoint-01` has no gameplay-interior stops and matches every retained
VS-exit/export field, including both8840-byte result records. All trial processes
are closed; no probe is pending. See [route completion](route-completion-validation.md),
[full-route report](experiments/route-aligned-validation-v1.json), [endpoint report](experiments/route-endpoint-validation-v1.json)
and the [new corpus index](experiments/reference-traces-v3.json).

All90 tooling tests pass. All15 report maps preserve792 entries unchanged
(overlapping references counted separately). R21 remains **in progress**: this
closes the bounded successful-route completion/result and endpoint-control gates.
Pointer-neutral interchange and broader observer/state closure remain separate
work. Stable-path, timer/control, checkpoints and natural-failure results remain
accepted in their bounded scopes. Do not restart menu calibration or overwrite
fixtures. The failed original route and timing counterexample remain valid history.

Read in this order:

First read the current validation pages above, then [the observer result](observer-validation.md), then [the held replay follow-up](held-replay-validation.md), then [the exact-boundary replay result](phase-replay-validation.md) and its
[versioned evidence](experiments/phase-replay-validation-v1.json). The earlier
[direct-UI failure](state-transport-validation.md) remains valid history, then read:

1. [Project preferences](../../AGENTS.md): use repository-local `.venv`.
2. [Stable runtime instructions](stable-dolphin-runtime.md) and
   [qualification JSON](experiments/stable-dolphin-runtime-v1.json).
3. [Transition findings](transition-validation.md) and
   [versioned evidence](experiments/transition-validation-v1.json).
4. [Original eight-tick paired evidence](paired-input-validation.md),
   [frame contract](frame-contract.md), [state/oracle contract](state-and-oracle.md),
   and [R21 task packet](tasks.json).

Older chronological findings remain valid in their scope. The latest transition
report supersedes earlier statements that timer/control boundaries and non-neutral
Pichu input were unobserved. It does not complete all of R21.

## Accepted reference results

- `paired-01`/`paired-02`: eight ticks, every original field equal under 0/100 ms
  pauses. Their 19 evidence hashes remain unchanged, including their scripts.
  First neutral tick retains CSS Start history: held 0, last 0x1000, pressed 0,
  released 0x1000 in master/copy/game. Preserve all histories/repeat state.
- `transition-01`/`02`/`03`: 240 neutral ticks each, exact full sample equality
  under 0/0/100 ms pauses. The extended probe adds fighter input, control flags
  and the input callback pointer. All original eight-tick fields still match.
- `stable-01`/`02`/`03`: three matching eight-tick stable-path boots. `stable-01`
  used V3; the two final V4 runs use 0/100 ms pauses and disable update checks.
- `stable-neutral-01`: 240 ticks, every sample field equals all three earlier
  copied-runtime neutral traces. RNG changes after the initial eight-tick window
  also match; do not assume neutral play keeps RNG constant.
- `transition-x-01`: movie polls 3780–3799 deliver X on ticks25–34/release 35.
  Controller conditioning passes, current fighter input is reset, and all selected
  action/movement fields match neutral. The third held history retains X while
  current input is reset; do not invent a new press merely because the gate opens.
- `stable-x-01`/`02`: two identical 160-tick action traces with 0/100 ms pauses.
  Movie polls 3900–3919 deliver press 85, hold 86–94, release 95. Fighter held/pressed
  and KneeBend (`0x18`) first change at 85; JumpF (`0x19`) and the first position/
  velocity difference occur at 88. All sample fields match neutral through 84.
- Input-reset gate clears at 85, HUD enables at 124, timer first increments at 125.
  The source-backed first effective X tick is 40 ticks before the first timer
  increment for this normal-entry path; not an all-character/all-input proof.
- `transition-x-02` is **rejected**, not overwritten: its 240-tick budget reached
  phase/outcome change at 177 after action state 0 at 176. It retains 177 rows.
  Its first 160 retained sample rows equal the later successful action corpus;
  its full diagnostic packet suffix is not promoted to accepted status.

- `state-transport-01`/`02`/`03`: three neutral100 preludes match every retained
  field of the accepted neutral trace. The first two full trials remain rejected
  for runner helper checks; their capture prefixes are explicitly audited apart
  from diagnostic suffixes. V3 completed save/load transport with a confirmed PC
  restore, but missed the requested completed boundary. All three are closed.

- `phase-alignment-01`: verified `90190008` at `801a4fec`, queued save, released
  at `801a4ff0`; exact PC, GDB registers, full raw queue and all retained checkpoint
  fields restored. Its neutral100 prefix matches accepted samples.
- `state-edge-control-01`: uninterrupted140 with new poll3980 X movie; measured
  press126, hold127–135, release136 (one tick later than the old local estimate).
- `state-edge-replay-01`: save at100, initial101–140 and two restored repeats.
  All retained checkpoints match; each prelude100+suffix40 view matches every
  field of the fresh control. All packets are audited through explicit ranges.

- `state-edge-replay-02`: fresh100ms checkpoint100 repeat; all checkpoints and
  three suffix40 arrays equal replay01 and uninterrupted control.
- `held-replay-01`: preserved V2 UI-log sharing rejection on second load;
  prefix130, initial10 and first replay10 independently match control.
- `held-replay-02`: V3/JSONL save at held-X/JumpF130, exact retained checkpoints,
  initial131–140 plus two restored repeats all equal uninterrupted control.
- `completed-observer-01`: only completed801a4ff0 gameplay stops; all140 rows
  match every shared field of five-site paired control. Both arms use a debugger.

- `terminal-trace-01`/`02`: paired160 matches accepted action; completed160–177
  matches historical shared fields, while stock/poll/export are now explicitly
  traced. Fresh0/100ms repeats match all retained fields.
- `terminal-endpoint-01`: no stops from course setup to VS exit; both full export
  records and every other retained export field match the trace arms.
- `first-target-01`/`02`: paired150 and damage callback records match0/100ms.
  Neutral1–84 matches accepted control. Counter149/149/149 surrounds callback10→9;
  completed150 retains nine targets and outcome0. Candidate down at126 predicted,
 127 observed. This is a rejected timing prediction, not observer-repeat divergence.

The original neutral/action/replay corpus retains Pichu, course56 and ten targets.
The new first-hit endpoints explicitly retain nine. Full repeat comparisons include
raw padding, pointers, queue/controller state, object headers and selected fighter
fields; UTC/host metadata and packet offsets are separate from gameplay fields.

## Reusable stable runtime

Use [V4](scripts/run_gdb_stable_probe_v4.ps1) with
[the unchanged support file](scripts/r21_stable_support_v1.ps1). Do not resume
per-trial Dolphin.exe copying. The dedicated installation is:

```text
C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\local\dolphin-stable\5.0-21460-7a9841c8\Dolphin.exe
```

The executable path stays fixed; every trial gets a fresh process, explicit
`-u` user directory, copied save, input movie, working/temp directories, pinned
settings and evidence. The installation manifest pins all 2,341 files and is
checked before/after each run. Initial installation needs the supplied Dolphin
folder; later use needs only the stable installation/manifest plus ISO/save/movie.

The actual debugger listener is **0.0.0.0:55121**, not loopback-only. The client
stays Windows-local at **127.0.0.1:55121**. V4 records listener ownership/address
before connection. Never overlap probes or terminate unrelated processes.

The user confirmed leaving the firewall popup untouched. Three eight-tick runs
completed with Windows Security visible and Dolphin unfocused; the later long
runs also progressed. No firewall allowance was needed and the agent made no
firewall mutations. Two Public-profile TCP/UDP block rules for the stable path
appeared during the first run and persisted unchanged thereafter. Their exact
creation trigger is unmeasured; retain that distinction. A later external change
is now visible between snapshots15:20:36Z and15:32:42Z: those stable-path rules
became Public inbound Allow for TCP/UDP, any addresses/ports, before the first
state trial. Actor/exact time are unobserved. Allow rules persisted unchanged
within subsequent state/phase/control/replay trials; the agent made no mutations.
Earlier Block-rule success still shows an allowance was not required for those
captures. These existing Allow rules do not restrict the wildcard listener to
loopback. See the new report before making any current firewall-state claim. Do not click a broad
Allow prompt or delete/disable rules as a routine setup step. System firewall
changes require explicit user approval after a precise scoped plan and rollback.

`PauseOnFocusLost=False`, `BackgroundInput=True` and empty
`AutoUpdate/UpdateTrack` are explicit. Read `progress.jsonl` to distinguish launch,
connection, navigation and capture. Do not diagnose a firewall blocker merely
from a visible popup. The old 60-second CSS wait was independently too short;
V4 uses an explicit 120-second stop wait in the validated commands.

Fresh Dolphin user directories do not isolate every host cache. NVIDIA DXCache
metadata changed during trials; default Dolphin configuration/registry and the
stable installation stayed unchanged. The source/metadata checks are not a
complete process-level write audit or cold-host performance qualification.

## Reproduction

Run from the Windows repository root with a fresh name:

```powershell
& .\research\target-test\scripts\run_gdb_stable_probe_v4.ps1 -Trial handoff-neutral-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm -MaxSeconds 600 -StopWaitSeconds 120 -Count 240 -PauseMs 0
& .\research\target-test\scripts\run_gdb_stable_probe_v4.ps1 -Trial handoff-x-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-transition-x-v3.dtm -MaxSeconds 600 -StopWaitSeconds 120 -Count 160 -PauseMs 0
```

Run these sequentially. Add `-PauseMs 100` in a fresh trial for the delay arm.
The action160 comparison explicitly uses a 160-row prefix of neutral240; do not
label the extra neutral rows divergence or silently drop evidence.

```sh
.venv/bin/python -B research/target-test/scripts/audit_paired_probe.py paired-01 paired-02
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py stable-01 stable-02 stable-03
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py --action stable-x-01 stable-x-02
.venv/bin/python -B research/target-test/scripts/compare_transition_action.py stable-neutral-01 stable-x-01
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research.py
```

All90 tooling tests passed after the poll/geometry and successful-route follow-up. The reports retain exact commands, settings and
file hashes. Report builders require a new output path; never overwrite enriched
accepted reports. V4 copies its executed runner/support into each trial. The old
executed extension remains at `local/gdb-r21/transition-probe-v2.ps1`.

WSL repository: `/mnt/c/Users/gaing/Documents/GitHub/melee-decomp`. Windows launches
may require sandbox escalation; use the scoped V4 command approval where available.
This is distinct from system firewall approval. Python tooling uses `.venv`;
native Windows Python would need `.venv-windows`. No dependencies were installed.
Local runtimes, saves, movies, source downloads and evidence are ignored by Git.
A new checkout alone is insufficient. Preserve accumulated `.gitignore`,
`AGENTS.md` and `research/` work; no commit was made.

## Pinned identities and resources

- Melee source: `800752fd81d8d6765fc2dc48584e3ded7f353289`.
- Original DOL SHA-1: `08e0bf20134dfcb260699671004527b2d6bb1a45`.
- Dolphin SHA-256: `7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2`.
- Original save SHA-256 (still unchanged): `0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e`.
- Neutral movie SHA-256: `e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035`.
- Action movie SHA-256: `e10894cf60a068091436cb540ef8ce18a9a819ad32c28df3b9b6a1efbf60c0dd`.
- V4 runner SHA-256: `64aa13471a5781079736f2c61ad97794739e1716b27e630833c8780178415d21`.
- Corrected route movie SHA-256: `d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836`.
- Support SHA-256: `15107c0b47b284367b9d593da7711557df7aeb3fb66f32f1d54dfd5ce6383a5c`.

External supplied resources:

- Dolphin source folder: `C:\Users\gaing\Desktop\Gaming\dolphin-master-5.0-21460-x64\Dolphin-x64`.
- ISO: `C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso`.
- Save: `C:\Users\gaing\AppData\Roaming\Dolphin Emulator\GC\MemoryCardA.USA.raw`.

## Next bounded R21 experiment

All current trials are closed. Verify the versioned index and its report/evidence
hashes before new work; preserve the old indexes. Successful full-route repeats
and the endpoint control pass, so the next bounded gate is an explicit versioned
pointer-neutral projection of the retained reference fields.

Begin offline with the accepted full-route corpus. Define a field inventory and
identity rules from the existing player/GObj/item/joint links; map target identities
to their stage slots rather than route-break order. Preserve the original raw
records, all input histories and bit-exact numeric payloads. Reject unresolved or
ambiguous references rather than silently discarding them. Check equality across
accepted repeats and deliberately altered identity/input/numeric counterexamples.
Document excluded/uncaptured fields explicitly: this is not full mutable-state
closure. New captures are needed only where the inventory identifies missing
information. Broader original/instrumented observation parity is a separate gate.
Do not proceed to throughput or remove subsystems on the strength of this packet.

The proven save sequence stops at801a4fec (`stw r0,8(r25)`), verifies predecessor
counters(T,T−1,T−1), queues an owned UI save, releases with `s` and checks actual
PC801a4ff0/counters(T,T−1,T). Load needs a CPU release too. RSP `s` enters JIT code;
do not assume a universal four-byte step. GDB registers, full raw queue, all pad
layers and fighter histories are retained. Full emulator payload hashes are not
the gameplay oracle. Breakpoints/probe indices/evidence state are managed separately.

V1 UI logs can race because readers overlap whole-file rewrites. Preserve that
failure history. The validated held V3 runner uses V2 owned UI helper and V1
append-only JSONL module with shared reads/writes and complete-line parsing.
Archive all dependencies. See [the logging protocol and reproduction](held-replay-validation.md).
The original phase100 runner remains frozen; any migration requires a new version.

Exact delayed command already executed (do not reuse its name):

```powershell
& .\research\target-test\scripts\run_gdb_phase_suffix_v1.ps1 -Trial state-edge-replay-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 100 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

The current sandbox is read-only; new files, temporary audit views and Windows
launches may require scoped sandbox approval. That is distinct from authorization
to change system firewall rules. Do not touch firewall prompts.

Still open: full observer nonperturbation, cross-core/build parity, pointer-neutral interchange and snapshot/state closure, physics/collision fidelity
and throughput. The earlier Lua ring and same-layout writer/restore evidence
remain bounded to that runtime/layout; see [ring validation](ring-validation.md),
[writer controls](writer-control-validation.md) and
[Lua qualification](lua-adapter-qualification.md). Do not interchange savestates.
R22 remains pending and depends on R24 asset/animation closure. The provisional
native pilot remains Captain Falcon. These Pichu results do not authorize a full
simulator, throughput claim or subsystem removal.
