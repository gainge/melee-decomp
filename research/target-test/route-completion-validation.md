# Corrected route completion validation — 2026-09-12

Two fresh full corrected-route trials, `route-aligned-02` (100ms pause) and
`route-aligned-03` (0ms), broke all ten targets, stored successful outcome6 and
exported match frame322. Their packet audits pass and every retained sample,
geometry record, target event and terminal/export field matches. The immutable
[full-route report](experiments/route-aligned-validation-v1.json) pins their evidence.
The [endpoint report](experiments/route-endpoint-validation-v1.json) accepts
`route-endpoint-01`: no gameplay-interior stops, with every retained VS-exit and
export field equal to the full traces. All three trial processes are closed.
This extends the [measured timing intervention](route-geometry-validation.md);
the original missed-target movie, rejected timing prediction and natural failure
remain preserved.

## Measured successful path

Both full traces check all362 intended input entries at completed ticks
85–446. Every consumed button and axis value matches. The first180 samples,
geometry snapshots and first three target events match the accepted short trial.

| Break order | Stage slot | Completed tick |
| --- | --- | --- |
| 1 | 199 | 150 |
| 2 | 202 | 157 |
| 3 | 208 | 168 |
| 4 | 203 | 214 |
| 5 | 207 | 244 |
| 6 | 200 | 309 |
| 7 | 206 | 315 |
| 8 | 201 | 425 |
| 9 | 204 | 432 |
| 10 | 205 | 446 |

The final target callback changes remaining1→0 and sets the stage completion bit
0x20 during processing446 (raw scene counters445/445/445). The completed446 row
still has outcome0. The following scene callback returns6 and stores phase1 /
outcome6 before completed447. Its raw counters are446/446/446 because this callback
precedes the scheduler increment. The timer stops at322 and remains322 in both
complete8840-byte result records at result generation and Target Test mode exit.
The later VS-exit scene counters are560/560/560; those counters are not the score.

## Observation and automation controls

The full traces compare every retained field recursively, excluding only raw
packet-range offsets and separate host/UTC metadata. The endpoint stream contains
only installation of the VS-exit breakpoint, removal of the course-setup breakpoint
and continue between those two stops. The packet audit also tracks active
breakpoints. Both complete result records, scene state, counters, controller
layers, RNG, pointers and padding match the full traces. Gameplay trajectory
between endpoints is not directly observed in this control.

All three trials retain the same2341-file installation hashes and unchanged
original save/default configuration/registry. Their separate initial settings and
executed scripts are hashed in the reports. The client connects to127.0.0.1:55121;
the listener actually binds0.0.0.0:55121. No firewall prompt was touched or system
rule changed. No Windows Security title appeared in sampled checks. Existing
Public Allow rules and external NVIDIA DXCache metadata changes remain limitations.

All90 tooling tests pass. The [versioned corpus index](experiments/reference-traces-v3.json)
preserves15 reports and their792 overlapping evidence-map entries unchanged.
This is artifact preservation, not additional gameplay coverage.

## Reproduction and preservation

Run sequentially from the Windows repository root, choosing new trial names:

```powershell
& .\research\target-test\scripts\run_gdb_route_aligned_v1.ps1 -Trial aligned-full-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_route_aligned_v1.ps1 -Trial aligned-full-new-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_route_endpoint_v1.ps1 -Trial aligned-endpoint-new-01 -Observation Endpoint -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 0 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_route_aligned_v1.py aligned-full-new-01
.venv/bin/python -B research/target-test/scripts/audit_route_aligned_v1.py aligned-full-new-02
.venv/bin/python -B research/target-test/scripts/audit_route_endpoint_v1.py aligned-endpoint-new-01
```

Each trial verifies the same pinned stable installation and starts a fresh process,
explicit user directory, save copy, settings, movie, working directory and temporary
directory. Exact executable/settings/script hashes and launch diagnostics accompany
the packet logs. Reconcile any live process first. Never overwrite an existing
trial, movie, executed runner or accepted report; write new versions.

The corrected movie SHA-256 is
`d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836`.
The [stable runtime guide](stable-dolphin-runtime.md) supplies executable identity,
setup, background settings, isolation checks and firewall limitations.

## Scope

This is a bounded original-DOL Pichu reference path with CPUCore1. It measures
successful result timing and retained observations. It does not establish
pointer-neutral full simulator state, arbitrary branching, cross-core/build parity,
all collision behavior or throughput. The endpoint control retains debugger
navigation and common exit observations; it cannot establish full uninstrumented
equivalence. R21 remains in progress; R22/R24 and the provisional Captain Falcon
native pilot remain unchanged.
