# Primary fighter-joint binding validation — 2026-09-13

Two fresh full-route trials, `joint-bindings-01` (0 ms) and `joint-bindings-02`
(100 ms), pass the joint audit and match the accepted route. Their raw joint
records and pointer-neutral V2 views also match. The
[versioned report](experiments/joint-bindings-validation-v1.json) preserves the
commands, controls and evidence hashes. Joint observation covers tick 1 and
ticks 85–180. Both runtimes are closed; all 117 tooling tests pass.

## Captured identities

The [source contract](experiments/joint-bindings-contract-v1.json) pins the original
Melee commit, `800752fd81d8d6765fc2dc48584e3ded7f353289`. The new runner reads
`ftPartsTable`, Pichu's kind-23 descriptor, `Fighter.parts` and each nonnull primary
joint's next/parent/child links and flags. Reads occur immediately after the same
97 completed geometry boundaries as the original route capture. No guest function
is invoked to evaluate animation or update a joint matrix.

All 97 snapshots contain 46 primary part records and 46 main joints. Their complete
ordered tree traversal agrees with the part table, with root/backlinks checked.
The audit rejects duplicate joints, cycles, unknown links, missing records,
unsupported instance traversal and inconsistent part counts. Identities use the
zero-based part index, preserving tree order independently of raw address order.

Every active fighter hitbox in the retained geometry window resolves through this
table: 22 observations use part indices 4 and 15. The active ticks are 157–161,
163–165 and 167–169, with hitbox 0 bound to part 15 and hitbox 1 to part 4.
These are primary fighter hitbox bindings; they do not cover all projectile
geometry or prove each target's collision cause.

## Pointer-neutral V2 and controls

[V2](scripts/project_reference_v2.py) extends the
[frozen V1 view](reference-projection-validation.md) with the primary part table,
joint links/flags and active hitbox references. A hitbox joint is represented as,
for example, `player/0/entity/0/part/15/joint`. The root keeps its existing GObj-root
identity. The resulting view has 102 dynamic identities and 138 field patterns.

Synthetic relocation rewrites 34,359 explicitly typed reference locations and
preserves the projection. Replacing an active hitbox's joint with a different
known primary joint produces a mismatch; an unresolved active joint rejects.
A changed joint flag also produces a mismatch. Existing input histories and
numeric bit patterns remain compared exactly. The same raw run still produces
the accepted V1 comparison view when the new sidecar is omitted.

The 22 active joint words are now covered. The remaining 366 disabled hitbox joint
words can be stale or uninitialized and remain explicitly excluded. Interpolation
joint pointers and the descriptor's asset part-map pointers also remain excluded:
this capture provides neither their graph nor their asset binding. Original raw
bytes remain preserved. Main joint transforms and animation state were not added.

## Collision lifetime finding

The source functions `lbColl_80008688` and `lbColl_80008820` scan all twelve slots
of each victim array. Their `x44` and `x45` fields are replacement cursors used
when the arrays are full, not counts of valid entries. A regression test confirms
that a zero cursor does not hide a remembered victim.

Fourteen active hitbox entries retain item addresses previously observed as target
slots 202 and 208, despite those items being absent from the current completed
item-list snapshot. Slot 202 appears in these entries on ticks 157–161, and slot
208 on ticks 168–169. The capture does not dereference these absent items. Matching
an old address alone cannot establish its current lifetime or generation, so
these victim references remain explicit projection exclusions.

The next bounded experiment should retain item initialization, removal and
userdata-free events around these ticks, plus the victim insertion/clear sites.
Record item kind, creation serial and GObj/userdata links while live; preserve
replacement order and treat address reuse explicitly. Scheduler process nodes,
the GObj `+0x34` pointer and the owner/flag union remain separate unresolved fields.

## Observation and audio scope

Each new trial adds exactly 4,947 memory-read pairs. The audit removes only these
explicitly checked ranges, then requires the entire remaining RSP request/reply
stream to equal the accepted `route-aligned-03` stream. It also checks every old
retained field and the packet-range associations after adjusting for insertions.
Unexpected guest writes, new breakpoints inside the read ranges, missing reads
and reordered ranges reject.

The new runner also uses the already source-qualified `No Audio Output` backend
and audio diagnostic logging. The initial settings differ from the original route
only in that backend and the isolated card path; the controller configuration
matches. Emulated DSP settings remain equivalent. This is a combined added-read /
silent-output comparison, not an experiment isolating the effect of each change.

Both trials retain all ten target events, final target at completed tick 446,
outcome 6 at tick 447 and frozen/exported match frame 322. Both full 8,840-byte
result records in each trial equal the original route. This extends silent-output evidence to the
tested full route with joint reads. It does not establish performance or full
uninstrumented equivalence.

The 2,341-file installation, original save, default Dolphin configuration and
registry remain unchanged. Existing firewall rules remain unchanged and no
Windows Security window was observed. NVIDIA DXCache metadata changed, as in
earlier trials. The [V5 corpus index](experiments/reference-traces-v5.json)
preserves 18 reports and 933 overlapping evidence-map entries.

## Reproduction

Use fresh names, run sequentially, and retain the stable executable installation.

```powershell
& .\research\target-test\scripts\run_gdb_joint_bindings_v1.ps1 -Trial joint-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_joint_bindings_v1.ps1 -Trial joint-new-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_joint_bindings_v1.py joint-new-01
.venv/bin/python -B research/target-test/scripts/audit_joint_bindings_v1.py joint-new-02
.venv/bin/python -B research/target-test/scripts/build_joint_bindings_report_v1.py --trials joint-new-01 joint-new-02 --output /tmp/joint-report-new.json --artifact-dir research/target-test/local/joint-projection-new
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

Reports and artifacts reject reused output paths. All earlier runners, movies,
reports and fixtures remain frozen. R21 stays in progress: this extends a partial
reference format, not complete mutable-state, physics, observer or snapshot closure.

## Later item-lifetime extension

[Item lifetime validation](item-lifetimes-validation.md) follows the capture proposed
above. Two new full routes retain insertion, destruction and free events for the
remembered targets. V3 resolves all 14 active references plus 24 disabled references
whose histories are proven. The window is completed154–180 with no allocation or
reuse; those cases require a separate control. The V2 scripts/report remain frozen.
