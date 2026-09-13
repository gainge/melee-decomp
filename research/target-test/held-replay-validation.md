# Held-input replay and UI logging — 2026-09-12

The fresh delayed checkpoint 100 repeat and the held-X/airborne checkpoint 130
both pass within their bounded scopes. R21 remains in progress. Accepted fixtures,
executed runners and earlier evidence reports are unchanged.

## Results

| Trial | Result | Coverage |
| --- | --- | --- |
| state-edge-replay-02 | Accepted | Fresh boot, checkpoint 100, 100ms pauses; all checkpoints and three suffix101–140 arrays equal replay01 and uninterrupted control |
| held-replay-01 | Rejected: UI log file sharing | Prefix130, initial131–140 and first replay131–140 independently pass; second load helper failed, so no second replay exists |
| held-replay-02 | Accepted | New V3 runner, checkpoint 130 during held X/JumpF; initial131–140 and both restored repeats match every retained field of uninterrupted control |
| ui-log-test-01 | Passed | 100 large UTF-8 events, 868 concurrent reads; incomplete trailing event ignored; writer closed |

[Delayed evidence](experiments/replay-delay-validation-v1.json) compares every
retained checkpoint/sample field across fresh 0/100ms boots. [Held evidence](experiments/held-replay-validation-v1.json)
contains exact commands, runner/executable/settings hashes, explicit raw packet
ranges, state-file inspection, isolation checks and separately audited rejected
captures. The rejected trial's status and diagnostic packets are preserved.

At completed 130, PC is `801a4ff0`, counters are 130/129/130, fighter action is
JumpF (`0x19`), vertical velocity is approximately 2.49, and current/previous X
held values are both `0x400`, with no new press or release. Both restored
checkpoints match all retained fields, including GDB registers and all five raw
queue slots. The movie supplies X press126, hold127–135, release136; all three
ten-tick continuations match the accepted140-tick control. No field is omitted
from those full sample or checkpoint comparisons. Emulator payload hashes remain
diagnostic identities, not the gameplay oracle.

## Reusable UI logging fix

The old helper rewrites its complete JSON array with `Set-Content`. During
held-replay-01's second load, that write failed because the runner was reading
the same file. The failure occurred before a completed load; it is an automation
failure, not a measured gameplay divergence. Retain V1 helper and V2 runner
unchanged as evidence of that failure.

[V3 runner](scripts/run_gdb_held_replay_v3.ps1) uses [UI helper V2](scripts/r21_state_ui_v2.ps1)
and [JSONL module V1](scripts/r21_ui_log_v1.ps1). One helper writes each log using
an append-only UTF-8 stream and shared read/write access. Readers also use shared
access and parse only newline-terminated events. A partial trailing event is
retried on a later read. The owned process handle, bounded completion wait,
exit status and explicit `completed` event remain required. The helper invokes
only the owned Dolphin process's state menu items; it sends no global keys and
never interacts with Windows Security.

Archive and hash the runner, UI helper, logging module and stable support file
with each trial. Keep separate `ui-save-01.jsonl`, `ui-load-02.jsonl` and
`ui-load-03.jsonl` logs, plus stdout/stderr. Existing V1/phase100 runners remain
frozen; any future migration of those runners needs its own version and validation.

## Reproduction and runtime limits

Run sequentially from the Windows repository root, choosing unused trial names:

```powershell
& .\research\target-test\scripts\test_r21_ui_log_v1.ps1 -Trial ui-log-new-01
& .\research\target-test\scripts\run_gdb_held_replay_v3.ps1 -Trial held-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 130 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_held_replay_v3.py held-new-01 state-edge-control-01
```

The stable executable path and hash, fresh explicit `-u` directories, copied
save/movie, separate work/temp paths, background settings, disabled updates and
before/after installation checks remain required; see [runtime instructions](stable-dolphin-runtime.md).
The stable installation's 2,341 files and original save remained unchanged.
Default Dolphin configuration/registry checks passed; external GPU cache metadata
still changes. This is not a complete host write-isolation audit.

Client 127.0.0.1:55121 still connects to an owned listener bound to0.0.0.0:55121.
Existing Public inbound Allow rules persisted; the agent changed no firewall
rules. No Windows Security title appeared in the sampled held-replay02 diagnostics;
prompts were left untouched. Sampling does not prove that no popup appeared
between observations. Earlier captures with Block rules and a visible untouched
prompt still establish that an allowance was unnecessary for those captures.

All reported trial runtimes/helpers are closed. One successful held130 boot and
two fresh checkpoint 100 boots establish bounded replay support. Full observer
nonperturbation, arbitrary snapshot/reset closure, target completion/result offset,
cross-core/build parity and simulator fidelity remain open. The next experiment
reduces gameplay observation stops while comparing every shared retained field.
