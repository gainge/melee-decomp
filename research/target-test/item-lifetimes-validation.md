# Collision-item lifetime validation — 2026-09-13

Two fresh full-route trials, `item-lifetimes-01` (0 ms) and `item-lifetimes-02`
(100 ms), pass the lifetime audit and V3 projection. Every new lifecycle record,
the full RSP streams and the V3 views repeat exactly. The
[versioned report](experiments/item-lifetimes-validation-v1.json) preserves the
commands and evidence. Both runtimes are closed; all 139 tooling tests pass.
The observation window starts from the live item list at completed tick 154 and
ends at completed tick 180.

## What the capture establishes

The [source and instruction contract](experiments/item-lifetimes-contract-v1.json)
pins the original Melee commit and DOL. It records item identity initialization,
destruction requests, the item allocator free call and the GObj allocator free
call after unlinking. Live reads verify item kind, creation serial, GObj classifier
and both userdata/entity links. The capture never reads item userdata after its
free call; the later GObj record reads only the still-allocated GObj.

| Target identity | Creation serial | Victim insertion | Userdata/GObj frees | First completed observation after free |
| --- | --- | --- | --- | --- |
| Stage 56, slot 202 | 3 | Hitboxes 0/1, events 110/111 | Events 113/114 | Tick 157 |
| Stage 56, slot 208 | 9 | Hitboxes 0/1, events 471/472 | Events 474/475 | Tick 168 |

The insertions and frees occur with all three predecessor counters equal to 156
and 167 respectively. Each free pair follows an observed item-destruction request.
This explains the 14 active references from the prior joint capture: all refer to
known, retired target identities. Another 24 retained references in disabled
hitboxes have the same proven history. A reference can remain in a victim slot
when its original item is no longer live.

The victim function receives argument `0` on this path, returning to
`ftColl_80076808` at `80076864`. The source passes an Item pointer here; the runtime
classifier/header and allocation ledger establish its type. The argument is not
an item-kind tag. `x44`/`x45` remain replacement cursors, not entry counts.

The window contains nine initially live items, two userdata/GObj frees, no item
initialization and no creation-counter change. No address reuse is observed.
The format rejects reuse explicitly: mapping a remembered address to a new
allocation could change the original pointer-equality behavior. Allocation/reuse
needs a separate runtime control before broadening this claim.

## Victim mutation and packet checks

The runner records 812 lifecycle stops per arm. Of these, ten mutate the primary
fighter's victim arrays: three clears, three copies to the sibling hitbox, and
four insertions. All before/after bytes agree with the pinned leaf-function
semantics, including replacement order, copy order, cursor and timeout behavior.
The remaining stops include 796 unrelated update calls and six item/GObj lifecycle
events. Unrelated calls retain register/packet evidence without dereferencing
victim addresses or promoting their capsule state into the fighter comparison.

At every completed boundary, the live item list and creation counter must agree
with the lifecycle ledger. Every retained victim slot/cursor must agree with the
observed mutations. Missing initialization, mutation or free evidence rejects;
nonzero disabled seed bytes never become an identity merely by resembling an
address.

Each arm adds 17,946 RSP command/reply pairs. The audit validates every added
breakpoint, continue, register read and memory read in order, then removes exactly
those ranges. All original packet pairs, retained fields and packet associations
must match `joint-bindings-01`. The original full route still reaches its last
target at completed tick 446, outcome 6 at 447, and both complete 8,840-byte result
exports retain match frame 322. Both arms use the same `No Audio Output` backend
and audio logging as that control.

The stable installation, original save, default Dolphin configuration, registry
and existing firewall rules remain unchanged. NVIDIA DXCache metadata changed.
The [V6 corpus index](experiments/reference-traces-v6.json) preserves 19 reports
and 1,002 overlapping evidence-map entries.

## Pointer-neutral V3

[V3](scripts/project_reference_v3.py) extends the frozen V2 view with proven victim
identities and their live/retired status. It covers initialized victim slots in
the bounded window, including disabled hitboxes whose slot history is known.
Uninitialized seed bytes and fields outside that window stay explicit exclusions.
Original raw evidence remains preserved.

The view contains 106 dynamic identities and 169 field patterns. A synthetic
relocation rewrites 34,454 explicitly typed reference locations while preserving
queue and embedded hitbox layout. The projection remains equal. Changed item
serials, changed remembered victims, unresolved insertions, missing free events
and unobserved allocations reject. Tests also exercise full-array replacement,
cursor wraparound, timeout expiry, copy/clear behavior, rejected address reuse,
packet corruption and retained V2 joint checks.

V2 backward comparison remains equal when the new lifecycle fields are omitted.
This is still a partial comparison format. Scheduler process nodes, GObj `+0x34`,
the owner/flag union, interpolation/asset references and unqualified raw ranges
remain excluded. Joint matrices, animation and complete mutable state are not
captured here. No native physics or throughput qualification follows from this
result.

## Reproduction

Use fresh names and run sequentially against the unchanged stable installation:

```powershell
& .\research\target-test\scripts\run_gdb_item_lifetimes_v1.ps1 -Trial lifetime-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_item_lifetimes_v1.ps1 -Trial lifetime-new-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_item_lifetimes_v1.py lifetime-new-01
.venv/bin/python -B research/target-test/scripts/audit_item_lifetimes_v1.py lifetime-new-02
.venv/bin/python -B research/target-test/scripts/build_item_lifetimes_report_v1.py --trials lifetime-new-01 lifetime-new-02 --output /tmp/lifetime-report-new.json --artifact-dir research/target-test/local/lifetime-projection-new
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

Outputs reject reused paths. Keep all accepted runners, scripts, reports, raw
fixtures and source revisions frozen. R21 remains in progress. The next bounded
reference-format work is scheduler process topology and GObj initialization,
with generation and execution-order evidence; allocation/reuse coverage remains
separate. Broader observer parity still needs its own control.
