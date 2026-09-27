# Bounded callback invocation order and delayed owner removal

Two fresh full-route runs, `invocation-01` (0 ms) and `invocation-02` (100 ms),
pass the [versioned report](experiments/invocation-validation-v1.json). The new
capture observes three complete `HSD_GObj_RunProcs` passes, covering completed
ticks 155–157. All 437 visited processes are called and return. The repeated
sequence also shows the scheduler removing a target after its callback returns,
including a process that would otherwise run later in the same pass.

The complete earlier scheduler stream is restored by stripping exactly 47,364
audited added exchanges per arm. All previous retained fields and both complete
8,840-byte result exports match. Both new complete debugger streams, invocation
records and partial V5 views repeat exactly. The route still has 446 paired ticks,
success outcome447 and frozen/exported match frame322. R21 remains in progress.

## What the new observation establishes

The frozen [invocation runner](scripts/run_gdb_invocation_v1.ps1) derives from
the accepted scheduler V2 runner. It leaves startup unchanged, arms six instruction
sites after completed154 and disarms after the completed157 graph. All earlier
scheduler, item-lifetime, geometry, input and result observations remain intact.

| Site | Before instruction | Evidence |
| --- | --- | --- |
| `80390d64` | Initialize priority loop | Latched mask and newly advanced epoch |
| `80390d80` | Load current process's next link | Live process, owner header and decision inputs |
| `80390df8` | Load callback target into LR | Qualified owner argument, current globals and callback target |
| `80390e00` | First instruction after callback return | Matching process/owner and pending delayed-action flags |
| `80390e84` | Select next process | Cleared current globals, next pointer and resulting r27 |
| `80390ea4` | Restore saved registers | Complete traversal and final scheduler state |

Each stop executes one verified instruction to its explicit resume boundary.
The pre-call stop reaches the original `blrl` with the callback address in LR;
the next recorded return is at `80390e00`. Interior lifecycle and process-free
observations remain active during callbacks and delayed cleanup. This captures
scheduler dispatch/return order, not a trace of every instruction inside callbacks.

The [audit](scripts/audit_invocation_v1.py) ties every new record to exact RSP
requests/replies and original DOL instruction words. Source hashes in the
[contract](experiments/invocation-contract-v1.json) resolve against commit
`800752fd81d8d6765fc2dc48584e3ded7f353289`, not the newer checkout.

| Completed tick | Scheduler epoch | Latched mask | Visits, calls and returns |
| --- | ---: | --- | ---: |
| 155 | 2 | `0000000000000000` | 146 each |
| 156 | 0 | `0000000000000000` | 146 each |
| 157 | 1 | `0000000000000000` | 145 each |

For each visit, captured process epoch bits, mask and owner p-link, then flags1/2
predict whether a call should occur. The audit requires that exact call/no-call
sequence, callback target, matching return and surviving next-process selection.
Traversal uses the seeded queue order with observed retirements removed; no
creation/reuse or unexplained process rebinding is accepted. The primary fighter's
15 processes run in each pass, for 45 calls.

**No runtime gate skip was observed.** Every visited process takes the invocation
branch. Epoch/mask/flags1/flags2 skip behavior has pinned-source and synthetic-test
coverage only. The missing visit in the last pass results from process destruction,
not from a disabled-process gate.

## Target destruction after callback return

At predecessor156, target202/serial3 runs `Item_8026A294` at priority14. Its callback
returns with delayed-action flags `40000000`: the pinned big-endian bitfield and
branch logic identify `delay_remove_gobj`. The callback and owner are still live
at this return boundary. Subsequent scheduler cleanup frees all ten owned process
nodes, then the GObj, before clearing delayed/current state and selecting the next
surviving process.

Nine of those ten processes have already run in this pass, including the current
priority14 process. The remaining priority16 process, `Item_8026A788`, is removed
before it can be visited. The audit requires the pending removal, actual free
sequence and final owner/process absence to agree; removing the recorded delayed
request makes the control reject.

At the advance stop, r27 still contains the freed current-process address. The
observer deliberately reads only registers and scheduler globals at return,
advance and pass boundaries. It reads process payloads and eight-byte owner
headers only at qualified live visit/pre-call boundaries. It never dereferences
the freed current process to obtain its next link.

## Partial V5 view and controls

[V5](scripts/project_reference_v5.py) preserves V4's 322 identities and expands the
inventory to 241 field patterns. It adds exact ordered visit/call/return/advance
records, decision summaries and delayed removal provenance. Callback targets use
pinned symbols; owner/process references retain the existing bounded seed identities.
Scratch registers and inactive delayed-argument storage remain explicit exclusions.
The original V4 backward comparison also passes.

Synthetic relocation rewrites 53,215 dynamic reference locations without changing
the V5 result. Twelve mutation controls reject incorrect targets/LR/owners, wrong
next processes, contradictory flags and missing visit/call/return/advance records;
changes to retained flag or process-padding bits produce differences. Additional
tests corrupt packet payloads, remove the delayed request and inject an unqualified
post-callback memory read. Synthetic fixtures exercise each of the four skip gates.
All 188 tooling tests pass.

The prior scheduler graphs still cover only four boundaries through completed180;
actual invocation coverage is completed155–157 only. No allocation/reuse occurs,
and anonymous owners keep structural seed identities rather than arbitrary
cross-fixture semantic identities. Other delayed actions, real skip-gate controls,
GObj+0x34, owner/flag unions, interpolation/assets, full state and broader observer
parity remain open. The earlier startup-padding rejection is unchanged and preserved.

## Reproduction and evidence

Run sequentially from the Windows repository root with fresh names:

```powershell
& .\research\target-test\scripts\run_gdb_invocation_v1.ps1 -Trial invocation-fresh-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_invocation_v1.ps1 -Trial invocation-fresh-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

Use the repository-local Linux environment for audits:

```sh
.venv/bin/python -B research/target-test/scripts/audit_invocation_v1.py invocation-01
.venv/bin/python -B research/target-test/scripts/audit_invocation_v1.py invocation-02
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
```

The [report builder](scripts/build_invocation_report_v1.py) uses
`--trials invocation-01 invocation-02`, output
`experiments/invocation-validation-v1.json` and artifact directory
`local/reference-projection-v5`. Use unused output/artifact paths when rebuilding.
Raw records, streams, executed scripts, settings, host diagnostics and canonical
views are hash-bound. The previous 20 reports and 1,093 evidence-map entries were
reverified; [V8](experiments/reference-traces-v8.json) preserves 21 reports.

Both owned runtimes are closed. The stable installation, original save, default
configuration/registry and existing firewall rules remain unchanged within the
trials; NVIDIA cache metadata changed. `No Audio Output`, emulated DSP and audio
logging remain as in the accepted control. No firewall or prompt action was taken.

Next design a separate deterministic runtime skip control, such as pause/resume
after a qualified seed, with a changed-input fixture and fresh zero/delayed repeats.
Audit actual mask/flag decisions and consumed inputs without weakening the raw
oracle. Separately qualify allocation/reuse generations before widening identity
coverage. These results do not qualify native physics, cross-core/build parity,
throughput or subsystem removal.
