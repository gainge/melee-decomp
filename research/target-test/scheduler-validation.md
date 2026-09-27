# Bounded scheduler topology and V4 projection

Two fresh successful-route captures, `scheduler-02` (0 ms) and `scheduler-03`
(100 ms), pass the [versioned report](experiments/scheduler-validation-v1.json).
Both retain all 446 paired ticks, success outcome447 and exported match frame322.
Removing exactly 1,373 audited additional request/reply pairs per arm reproduces
the entire accepted item-lifetime control stream. Every earlier retained field
and both complete 8,840-byte result exports match. The two new complete streams
and scheduler records also repeat exactly.

The earlier `scheduler-01` startup intervention remains rejected. Its bounded
constructor observations are useful source evidence, not observer qualification.
R21 remains in progress.

## Captured graph and lifetime evidence

The [V2 runner](scripts/run_gdb_scheduler_v2.ps1) leaves startup observations as
in the item-lifetime control. At completed154 it captures all p-link object lists,
then arms the constructor, process-queued and both process-free instruction
sites through completed180. Complete graph snapshots are taken at four boundaries:

| Completed tick | GObjs | Process nodes | Change since preceding snapshot |
| --- | ---: | ---: | --- |
| 154 | 77 | 146 | Initial live seed |
| 157 | 76 | 136 | Target202/serial3 and ten owned processes retired |
| 168 | 75 | 126 | Target208/serial9 and ten owned processes retired |
| 180 | 75 | 126 | No additional retirement |

The [auditor](scripts/audit_scheduler_v1.py) reconstructs all 64 p-link lists,
25 priority queues and the 25×64 tail index. Each process occurs once in both its
owner's child chain and its global priority queue. Backlinks, tails, priorities,
owner order and per-priority sibling order agree with the pinned source. Global
same-owner/same-priority order reverses the owner child-chain order because
`QueueProc` inserts globally after the preceding sibling and prepends the child.

At each completed boundary, current owner/process/next-process are null, the
scheduler has reached its final priority and no delayed action is pending.
Mask, epoch, process flags and process padding remain exact bits in the view.
The primary fighter owns 15 processes; their callback symbols and priorities
are retained in the report. A queue snapshot does not prove which callbacks were
invoked or skipped during the intervening tick.

Twenty `RemoveAllProcs` allocator-entry observations show the two targets' ten
processes each retiring in owner-child order at predecessors156 and167. Each
owner GObj is freed after all of its processes. Snapshot membership and ordering
must equal the initial seed with exactly those retirements removed. No constructor
or process-queue event occurs in this gameplay window; creation/reuse is explicitly
rejected by this bounded identity contract. Freed process memory and freed item
userdata are never read.

All graph payloads, register values, instruction words, control operations and
resume episodes are tied to exact RSP ranges. Stop/resume words also match the
original DOL. The [contract](experiments/scheduler-contract-v1.json) hashes source
blobs from commit `800752fd81d8d6765fc2dc48584e3ded7f353289`; the newer checkout
is not substituted for capture-era source.

## Partial pointer-neutral V4

[V4](scripts/project_reference_v4.py) retains V3 and adds the scheduler sidecar:
322 identities, 216 field patterns, exact process flags/padding and code symbols.
The existing player/stage/item identities bind known owners. Other owners receive
structural identities from their completed154 p-link, ordinal and classifier.
Process identities use owner identity plus initial child ordinal. These are
bounded seed identities, not a general allocator-generation model or semantic
identity for arbitrary fixtures.

Synthetic relocation rewrites 38,323 dynamic reference locations and preserves
the full V4 result. Eleven mutation controls reject broken queue tails, unknown
owners/callbacks/child references, changed free callbacks, missing or reordered
frees, unsupported creation and reordered graph records; changed process flags
and padding produce a comparison difference. Original V3 backward equality also
passes. Tests additionally corrupt packet payloads and confirm unknown fields
reject. All 161 tooling tests pass.

GObj GX links, unqualified object/userdata bindings and `+0x34` remain explicit
scheduler exclusions. Earlier V3 process exclusions remain outside the four new
snapshots and bounded event sidecar. Primary owner/flag unions, interpolation/
asset bindings and uncaptured state are still open. This is not a full snapshot.

## Preserved startup rejection and constructor write set

The frozen [V1 runner](scripts/run_gdb_scheduler_v1.ps1) additionally armed the
constructor during normal course startup. `scheduler-01` stopped at its first
paired tick with `Reference difference route-prefix-1 .raw` and closed its owned
runtime. Only three bytes differ from the control:

| Raw byte offset | Controller port | Port byte offset | Control | Observed |
| ---: | ---: | ---: | ---: | ---: |
| 23 | 1 | 11 | `58` | `00` |
| 35 | 2 | 11 | `00` | `e0` |
| 47 | 3 | 11 | `2c` | `2a` |

The pinned SDK `PADStatus` declaration ends with the error byte at offset10;
byte11 is trailing padding. These three ports retain error `ff` (disconnected).
The active controller and every other retained tick field match. Both raw-memory
read replies carry the difference; the auditor preserves the 124-pair stripped
prefix and separately checks the four interrupt/cleanup diagnostic events after
its 4,806-event paired prefix. It does not repair the suffix into paired traffic.
No bytes are masked and no raw-oracle pass is claimed. The specific causal stop
or timing within this combined startup intervention is not isolated.

Before the rejection, 99 constructor observations compare 56 bytes immediately
before the first field store at `80390028` and after the final field store at
`80390074`, before list insertion. They all match the precise source/DOL write
set: classifier/link/priority/kind fields are assigned and offsets16–51 cleared;
next/prev at offsets8–15 and the unknown word at52–55 remain unchanged. Sixty-six
observations retain a nonzero `+0x34`. This establishes that the generic constructor
does not initialize that word at this boundary. It does not establish that the
word is unused, pointer-valued or safe to dereference.

## Reproduction and next step

Use fresh trial names and run sequentially from the Windows repository root:

```powershell
& .\research\target-test\scripts\run_gdb_scheduler_v2.ps1 -Trial scheduler-fresh-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_scheduler_v2.ps1 -Trial scheduler-fresh-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

Audit the preserved runs in the repository-local Linux environment:

```sh
.venv/bin/python -B research/target-test/scripts/audit_scheduler_v1.py scheduler-02
.venv/bin/python -B research/target-test/scripts/audit_scheduler_v1.py scheduler-03
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
```

The [report builder](scripts/build_scheduler_report_v1.py) was executed with
`--trials scheduler-02 scheduler-03 --rejected-trial scheduler-01`, output
`experiments/scheduler-validation-v1.json` and artifact directory
`local/reference-projection-v4`. New builds must use unused output/artifact paths.
The prior 19-report/1,002-entry corpus is reverified. Raw captures, executed
scripts, settings, diagnostics and local canonical artifacts are hash-bound in
the new report. The [V7 index](experiments/reference-traces-v7.json) preserves all
20 reports and their explicit acceptance/rejection scopes.

All three owned runtimes are closed. Stable installation/save, default config/
registry and existing firewall rules remain unchanged within the trials; NVIDIA
cache metadata changed. Host output remains `No Audio Output`, with emulated DSP
and existing audio logging retained. The listener remains wildcard IPv4 and the
client Windows-local. No firewall or prompt action was taken.

Next capture actual callback invocation/skip order and the flag/mask decisions
that select it, using a new bounded runner with complete raw-oracle and packet
comparisons. Start with the known completed154 graph and keep startup unchanged.
Separately qualify creation/reuse before widening lifetime identities. Preserve
the startup rejection and `+0x34` exclusion. Broader observer parity, pointer-neutral
interchange, full-state closure, cross-core/build comparisons and native physics
remain open; no throughput or subsystem-removal conclusion follows from this work.
