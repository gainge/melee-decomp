# Natural failure, result export and observation control — 2026-09-12

The natural Pichu game-over path now has a complete bounded result-export trace.
Two fresh traces with0/100ms observation pauses and a separate endpoint arm produce
identical retained export fields, including both complete8,840-byte
`MatchExitInfo` records. [Versioned evidence](experiments/terminal-validation-v1.json)
contains commands, executable/settings/script hashes, packet ranges, source contract,
isolation diagnostics and preservation checks. R21 remains in progress.

## Measured timing

| Observation | Scene counters at the observation | Match frame | Result |
| --- | --- | --- | --- |
| Completed175 | 175/174/175 | 51 | One stock, active play |
| Completed176 | 176/175/176 | 52 | DeadDown and zero stocks |
| Next scene callback/outcome poll | 176/176/176 | 52 | Outcome function returns4; phase/outcome stores follow |
| Completed177 | 177/176/177 | 52 | Phase1, outcome4; timer did not advance |
| VS exit/result generation | 290/290/290 | 52 | Exported frame count52 |
| Target Test state exit | 290/290/290 | 52 | Same exported frame count52 |

The scene callback runs before the processing tick's scene counter increments.
Therefore an outcome poll with counters176/176/176 belongs to processing tick177.
Raw counters, completed-tick labels, render count and match timer remain distinct.
The result retains the frozen match frame despite later scene/render progression.
Do not subtract a fixed scene-exit counter offset to calculate the score.

The first160 paired rows match every retained field of `stable-x-01`. Completed
rows160–177 also match every shared field of the retained historical
`transition-x-02` rows. That old whole trial remains rejected under its active-play
contract. The new terminal contract explicitly permits and records natural game-over.
No old status, fixture or auditor was changed.

## Source and packet contract

[The source contract](experiments/terminal-contract-v1.json) verifies hook words
against original DOL SHA-1`08e0bf20134dfcb260699671004527b2d6bb1a45` and pins layouts.
`Player.stocks` is at player+0x8E; an8-byte span at80453108 includes player match
frame, self-destruct count and stock. The trace reads `fn_8016CFE0`,
`gm_GetMatchOutcome`, its actual LR return site before the outcome store, and the
phase-store successor. It then follows `gm_Scene_Vs_OnExit` to8016ea38 after
`gm_80166378`, and801b65ec after Target Test retrieves its exit data.

`MatchExitInfo` is0x2288 bytes; `MatchEnd` starts at+0x0C. Outcome is therefore
at+0x10 and frame count at+0x14. Full results are read in bounded chunks and every
byte is checked against the packets. Both export observations identify the same
object at80490be0. The source writes frame count through `gm_GetFrameCount()`;
the observed score is52 in all arms. There are no guest memory/register writes.

| Trial | Observation | Result |
| --- | --- | --- |
| terminal-trace-01 | Paired160, terminal transition stops, common export stops | Passed |
| terminal-endpoint-01 | Navigation, then no stops from course setup to VS exit, common export stops | Every retained export field matches |
| terminal-trace-02 | Fresh trace,100ms pauses in paired capture | Every retained sample/terminal/export field matches trace01 |

The endpoint arm's raw command range proves there are no gameplay-interior
breakpoint stops. It still uses debugger navigation and common endpoint reads.
This supports bounded observation nonperturbation for this failure result; full
uninstrumented/original-instrumented parity and other gameplay paths remain open.

## Reproduction and limits

Use unused names and run sequentially from the Windows repository root:

```powershell
& .\research\target-test\scripts\run_gdb_terminal_v1.ps1 -Trial terminal-new-01 -Observation Trace -Connected -FixedRTC -CPUCore 1 -MovieName pichu-transition-x-v3.dtm -Count 160 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_terminal_v1.ps1 -Trial terminal-new-02 -Observation Endpoint -Connected -FixedRTC -CPUCore 1 -MovieName pichu-transition-x-v3.dtm -Count 160 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
```

Use a third fresh Trace name with`-PauseMs 100` for the delay arm.

```sh
.venv/bin/python -B research/target-test/scripts/audit_terminal_v1.py terminal-new-01 terminal-new-02
```

The stable installation, original save and default Dolphin configuration/registry
checks pass. Existing wildcard listener/Public Allow rules and external GPU cache
metadata changes remain documented limitations. No Windows Security title appeared
in sampled checks; prompts were untouched and the agent changed no firewall rules.
All three runtimes are closed. This is natural failure with ten targets remaining,
not successful target completion or a full snapshot/physics qualification.
