# Completed-only observer comparison — 2026-09-12

All 140 completed-boundary rows from a fresh boot match every shared retained
field of the accepted paired control. This closes one bounded observation-frequency
comparison. It does not establish uninstrumented equivalence or complete R21.

The [versioned report](experiments/observer-validation-v1.json) retains exact
commands, executable/runner/settings hashes, raw packet coverage, host diagnostics
and preservation checks for all previous accepted reports.

## Comparison

| Arm | Trial | Gameplay stop sites per tick |
| --- | --- | --- |
| Accepted paired control | state-edge-control-01 | 801a4de8,80377538,80377584,801a4dec,801a4ff0 |
| Completed-only observation | completed-observer-01 | 801a4ff0 |

Both arms use the original DOL, pinned modern Dolphin/CPUCore 1, the same
`pichu-state-edge-v1.dtm`, fresh boot/user/save/work/temp directories and identical
initial settings after normalizing the isolated trial path. The new runner keeps
one gameplay breakpoint installed and continues directly to it between rows.
The packet audit verifies this schedule rather than relying on runner metadata.

Compared fields are `scene_after`, `finish`, `route`, `master`, `copy`, `game`,
`rng` and the entire retained `gameplay` object. This includes all 272 bytes of
each controller layer, input histories, control flags/callback, object pointers,
headers/padding, selected fighter state and float bits. There are no exclusions
within those fields. Raw-queue selection/consumption and pre-master fields from
the paired arm were not captured by the new arm and were not synthesized.
The runner stops at the first shared-field difference and retains that row's raw
packet range; no difference occurred. The complete stream contains 7,116 events,
with no diagnostic suffix or guest memory/register writes.

HUD 124, timer 125 and X126–135/release136 retain their accepted alignment. Both
arms use a debugger: this compares one versus five gameplay stop sites, not a
no-debugger run or original/instrumented executable parity.

## Runtime and verification

The stable 2,341-file installation, original save, default Dolphin configuration
and registry checks passed. External NVIDIA DXCache metadata changed. The client
remains 127.0.0.1:55121; the owned listener was 0.0.0.0:55121. Existing Public Allow
rules persisted; the agent made no firewall changes. No Windows Security title
appeared in sampled diagnostics, and no prompt was touched. Dolphin completed
while unfocused. These are sampled window observations, not continuous monitoring.
All trial processes are closed.

The offline auditor initially assumed every stop reply was a breakpoint trap.
The retained initial `?` reply is `T0f`, while gameplay `c` replies are `T05`.
The corrected new auditor checks these separately. A new corruption test initially
assigned zeros to an already-zero field; it now flips a byte. Neither correction
changed the captured evidence. All 68 tooling tests passed, including checks that
reject modified padding, extra raw reads, a wrong boundary and lost input-history
comparison.

Reproduce sequentially from the Windows repository root with an unused name:

```powershell
& .\research\target-test\scripts\run_gdb_completed_observer_v1.ps1 -Trial observer-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 140 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_completed_observer_v1.py observer-new-01 state-edge-control-01
```

## Next acceptance work

Use a newly versioned terminal-trace contract to investigate the known natural
failure from `pichu-transition-x-v3.dtm`. Preserve its accepted160-tick action
prefix and compare it before extending. The archived longer attempt first shows
DeadDown at176 and phase1/outcome4 at177; its whole trial remains rejected under
the active-gameplay contract. A terminal experiment should record the death/stock
transition, pre-scheduler outcome poll, timer freeze and actual exported
`MatchEnd.frame_count`, with explicit limits and a new fixture/report name.
Do not silently relax the accepted active-domain auditor.

Source anchors are `gm_GetMatchOutcome` (`gmvs.c`), `fn_8016CFE0`,
`gm_Scene_Vs_OnExit`, `gm_80166378` (`gm_1601.c`) and Target Test state exit
`gm_801B65D4` (`gmmultiman.c`). Verify original instructions/addresses and object
layout before launching; retain observed source-versus-trace distinctions.
A no-interior-observation endpoint arm can then compare the same exported outcome.
The pinned GDB stub's `HandleAddBreakpoint` accepts type/address/length only;
do not assume GDB conditional breakpoints can select tickN without intervening
stops. A different observation contract is needed for that arm.

Natural game-over is a failure control, not successful target completion. A valid
input sequence that breaks a target and a separate full-clear sequence remain
necessary for the success path. Do not force target counts, stocks or game state
to manufacture completion evidence. Full observer nonperturbation, cross-core/build
parity, pause/lag stress and arbitrary snapshot closure remain open; no throughput
work or subsystem removal follows from this result.

Final consistency check: all68 Python tooling tests passed. The research validator
passed14 task packets,25 normal/26 mapped courses and587 source anchors, host
hashes and document links. Eight report maps verified506 unchanged hash entries
(overlapping references counted separately), and all four follow-up trial results
record their owned runtime closed. This checks evidence consistency, not additional
gameplay coverage.
