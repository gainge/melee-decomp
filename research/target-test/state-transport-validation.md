# R21 modern save/load transport — 2026-09-12

## Decision

Subsequent result: [phase-aligned save and bounded replay](phase-replay-validation.md)
resolve this direct-request failure for checkpoint100. The historical observations
and rejected trials below remain unchanged in their scope.

The direct UI save request at completed tick100 **does not save the requested
instruction boundary** while GDB owns the stopped CPU. The request remains pending
until an RSP `s` releases CPU work. The resulting state restores PC `8037e23c`,
inside `HSD_PerfSetCPUTime`, instead of the declared `801a4ff0` boundary before
that call. Counters remain `(100,99,100)` throughout; counter equality alone would
miss this failure.

This is a bounded transport finding, not a claim that modern Dolphin cannot
support an exact snapshot. The next experiment must align the CPU-job execution
phase and verify the restored boundary before attempting suffix replay. R21 stays
**in progress**. No repeated gameplay suffix was attempted after the boundary
failure, consistent with the handoff's stop condition.

[Versioned evidence](experiments/state-transport-validation-v1.json) includes exact
commands, executable/settings/script/state hashes, all three trial reconciliations,
packet audit ranges, a minimal before/after PC packet pair, UI acknowledgement
records, saved movie prefixes and limitations. All three owned runtimes and their
UI helpers have closed. Accepted reports and their 167 hash entries are unchanged.

## Trial results

All trials use the [stable installation and isolation rules](stable-dolphin-runtime.md):
fresh process, explicit fresh `-u`, fresh original-save copy, movie, working/temp
and evidence directories, fixed RTC, single-thread JIT core1, background execution,
disabled updates and the same pinned executable. Each captures 100 neutral ticks
before the transport experiment. Every retained prelude field equals the accepted
neutral240 prefix and both other fresh boots; nothing is excluded from that sample
comparison.

| Trial | Runner | Outcome |
|---|---|---|
| `state-transport-01` | transport V1 | Save produced state/movie after `s`; runner rejected its helper exit-code check despite the helper's completed log. Load not attempted. |
| `state-transport-02` | transport V2 | Same save behavior; helper exit code0 recorded. Runner rejected a nested JSON-array completion check in Windows PowerShell5. Load not attempted. |
| `state-transport-03` | transport V3 | Save and load UI completion acknowledged; full transport packet suffix audited. Restored PC confirms the boundary mismatch. |

The rejected trials remain rejected in their raw JSON. Their successful prelude
is audited through an explicitly documented temporary projection: raw events
`[0,11712)`, status taken from `capture_status`, no transport suffix. Original files
are never rewritten. The final trial additionally audits every transport command
and reply, including unsupported `qRcmd,68656c70` (`help`) returning an empty packet.

The final trial recorded:

| Observation | PC | Counters | State-file status |
|---|---|---|---|
| Completed100 before save | `801a4ff0` | `100,99,100` | absent |
| Save invoked, still halted after five seconds | `801a4ff0` | same | absent; UI invocation pending |
| Save-release `s` | `8037e23c` | same | temporary write observed |
| Save and companion movie available | `8037e23c` | same | final files hashed |
| Separate advance `s` | `8037e24c` | same | unchanged files |
| Load invoked, still halted after five seconds | `8037e24c` | same | UI invocation pending |
| Load-release `s` and acknowledged completion | `8037e23c` | same | saved location restored |

Save invocation ran from `15:45:18.9867956Z` to `15:45:24.1007671Z`; load ran from
`15:45:25.1778702Z` to `15:45:30.4201910Z`. All times are UTC. The literal
runner comment describing a further "one instruction" advance is not a general
granularity guarantee: the observed separate `s` advanced PC by16 bytes and changed
r1 from `804eeaf8` to `804eeae8`. Its exact cause was not investigated here. Never
use an assumed four-byte PC increment as acknowledgement.

## Source-backed mechanism and state scope

All Dolphin sources are pinned to
`a9544510468740b77cf06ef28daaa65fe247fd32`; downloaded copies and hashes are retained.

- [GDBStub](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/PowerPC/GDBStub.cpp)
  advertises `swbreak+;hwbreak+`. Its query/command dispatch has no save/load or
  monitor-command handler; unknown queries return an empty reply. The experiment
  confirms those responses, without issuing guest memory/register writes.
- [State.cpp](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/State.cpp)
  calls `Core::RunOnCPUThread(..., true)` for save/load; file compression/rename is
  separate. Saving an active movie also writes `<state>.dtm`; loading uses that
  companion or can end playback if it is absent.
- [Core.cpp](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Core.cpp)
  queues CPU jobs and waits; [CPU.cpp](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/HW/CPU.cpp)
  processes pending jobs outside the GDB command loop. This explains why the
  halted UI request waits and a debugger release allows it to complete.
- [Movie.cpp](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Movie.cpp)
  serializes frame, byte cursor, lag count, input count, polled flag and last-input
  tick count. Total movie/input data and playback decisions also involve
  `LoadInput`; the host probe's counters, breakpoints and evidence buffers are
  separate and must not be assumed restored.

The read-only [state inspector](scripts/inspect_modern_state_v1.py) checks the
pinned version167 header, `Dolphin 5.0-21460` version string, one complete LZ4 block,
GC memory prefix and Movie marker. It uses the WSL system `liblz4.so.1` via ctypes;
no dependency was installed globally or into the project. Each payload is
109,612,620 bytes after decompression. All three contain movie frame1983,
byte31448, input count3931, lag count1, `polled=true`, last-input tick count0.
The version string is not a Git hash; executable provenance provides that pin.

Full decompressed payload hashes differ across fresh boots. These bytes were not
fully decoded or attributed, so do not describe the complete emulator states as
identical. The retained gameplay prelude is identical; full-state closure is open.
The successful load proves restoration of the sampled PC/counters only, not movie
cursor, raw queue, controller/fighter histories or gameplay-suffix restoration.

## Unattended execution and reproduction

The [owned-window helper](scripts/r21_state_ui_v1.ps1) selects only menu elements
belonging to the trial Dolphin PID. It invokes Emulation → Save/Load State → the
selected-slot action using UI Automation. It sends no global keys, does not move
focus explicitly, and never interacts with Windows Security or firewall prompts.
Preserve both helper and runner logs; a menu invocation return is only one part
of the acknowledgement.

No Windows Security title appeared in the sampled window diagnostics for these
three trials; that is not continuous screen observation. No prompt was touched
and no firewall changes were made. Listener ownership/address again shows
`0.0.0.0:55121`, while the Windows client connects to `127.0.0.1:55121`. Stable-path
firewall rules are retained in before/after evidence. Default Dolphin configuration,
registry and all 2,341 installation files remained unchanged; NVIDIA DXCache metadata
changed, preserving the previously documented isolation limit.

Use transport V3 only to reproduce this diagnostic; V4 remains the accepted
standard gameplay-capture runner. With a new trial name, from the Windows repo:

```powershell
& .\research\target-test\scripts\run_gdb_state_transport_v3.ps1 -Trial state-transport-next -Connected -FixedRTC -CPUCore 1 -Count 100 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_state_transport_v1.py state-transport-03
.venv/bin/python -B research/target-test/scripts/inspect_modern_state_v1.py research/target-test/local/gdb-r21/state-transport-03/User/StateSaves/GALE01.s01
.venv/bin/python -B research/target-test/scripts/build_state_transport_report_v1.py --output /tmp/r21-state-transport-review.json
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research.py
```

The report builder refuses an existing output path. All 58 tooling tests passed,
including rejecting unsupported transport metadata, extra packets and the wrong
UI target, and inspecting the retained state/movie prefix. Archived runners and
accepted dependencies must remain unchanged; use new versions for further work.

## Next bounded experiment

Inspect and verify the final predecessor instruction on the eligible tick100
path. Test whether queuing save there and releasing CPU work lands the serialized
state exactly at `801a4ff0`. Treat this as an untested approach, not a promised fix;
explicitly check instruction identity, scheduler completion and step granularity.
Load must acknowledge the same boundary and all declared checkpoint fields.

Only if that passes, compare two bounded replay suffixes against uninterrupted
control, preserving/restoring host probe bookkeeping separately. Include a newly
versioned movie with a known post-save input edge: a neutral-only suffix is weak
at detecting a stale movie cursor. Audit pending raw queue contents and indices,
all three conditioned layers, fighter histories, routing/RNG/object/gameplay state
and all retained fields. Stop at the first mismatch and preserve minimal packets.
No simulator, observer, cross-core/build, completion or throughput gate is closed
by this transport finding.
