# Part-map asset slices and interpolation joints

Two fresh original-DOL captures qualify the Pichu part-map slices and complete
observed interpolation-joint topology at the existing 97 joint boundaries.
V7 adds 46 interpolation identities and two asset-slice identities, with exact
recovery of the old V6 view. R21 remains in progress.

## Captured map and graph

Pinned `Fighter_LoadCommonData` loads `ftPartsTable` from the pointer slot
at index 4 of the `ftLoadCommonData` public symbol in `PlCo.dat`. Pichu kind 23 has
46 parts. The two descriptor pointers identify the joint-to-common map and
common-to-joint map. The latter capture deliberately covers only indices 0–53,
including the directly used `0x35` slot; it does not infer an allocation length
or qualify higher common indices.

| Asset location (body offset) | Captured meaning | Size |
| --- | --- | ---: |
| `0xeb38` | Fighter parts descriptor table | Pointer relationships only |
| `0xdbbc` | Pichu descriptor | Existing 12-byte read |
| `0xdb54` | Joint-to-common map | 46 bytes |
| `0xdb84` | Common-to-joint prefix | 54 bytes |

At every boundary, table, descriptor and map pointers agree on one relocated
archive base and both captured byte arrays match the original archive slices.
The map entries are inverse on their supported domains; `ff` is retained as the
invalid mapping sentinel. Asset identities include the full original file hash
and body offset. This binds the compared slices, not every byte of the loaded
runtime archive, and is not a write audit of all `PlCo.dat` contents.

`ftParts_8007462C` walks `fp->x8AC_animSkeleton` and assigns each part's
`x4_jobj2` interpolation pointer in traversal order. Original-DOL instructions
retain the root load at `80074654`, the parts-pointer load at `8007468c`, offset
formation at `80074690`, indexed store at `80074698`, and 16-byte stride at
`800746a0`.

The new capture reads the root pointer and 16 bytes of links/flags from each of
46 interpolation nodes. The model checks part correspondence, uniqueness,
disjointness from the primary joints, parent backlinks, root structure and
complete child/sibling traversal. It rejects cycles, missing nodes, outside
links and instance-joint traversal. Primary and interpolation graphs both
remain present; the second graph is not inferred from the first graph's shape.

## Observer and comparison result

[The report](experiments/partmaps-validation-v1.json) retains the commands,
[source/asset contract](experiments/partmaps-contract-v1.json), per-arm host
audits, canonical artifacts and immutable evidence hashes.

`partmaps-01` uses 0 ms observation delay; `partmaps-02` uses 100 ms. Each has a
fresh process and isolated user/work/temp/config directory. The maps and
interpolation nodes are read immediately after the existing joint reads at tick
1 and ticks 85–180. There are no added breakpoints, guest writes, matrix setup
calls or animation evaluations.

Removing exactly 4,753 added request/reply pairs per arm restores the entire
accepted invocation control stream, all retained fields and their packet
associations. The two complete new streams, raw part-map records and V7 views
match exactly. Both routes retain ten target breaks, the final target at 446,
outcome 6 at 447, and both result exports at match frame 322. The two owned
runtimes are closed.

V7 has 370 identities and 252 field patterns. Its 4,462 interpolation-node
observations and 194 map pointers replace the corresponding V6 exclusions.
The new view recovers V6 exactly when only those additions are removed.
Relocation of 71,451 declared dynamic reference locations preserves archive
relative offsets and embedded layouts. Seven mutation controls reject bad map
bytes, map rebinding, wrong roots, broken links and missing nodes; changed
non-instance interpolation flag bits change the exact comparison.

All 247 tooling tests pass. Installation, source save, default configuration,
registry and firewall profile/rule snapshots remain unchanged. Recorded NVIDIA
cache metadata changes remain a host-isolation limitation.

[V13](experiments/reference-traces-v13.json) preserves 26 reports and 1,512
overlapping evidence hashes; all prior evidence reverified.

## Remaining work

Graph identity and topology do not provide animation objects, script cursors,
local transforms, evaluated matrices, IK or complete joint state. Other fighters,
reserved/instance graphs, joint allocation/reuse and full loaded-asset mutation
coverage remain unqualified. Pause and allocation/victim companions remain
separate from the successful-route V7.

[The acceptance audit](r21-acceptance-audit.md) ties next steps back to R21's
original requirements. Prioritize the missing raw-input conditioning cases and
source-aligned gameplay snapshots at the required phases. Broader observer
nonperturbation remains incomplete; no standalone fidelity, presentation-removal
or performance claim follows from V7.

## Reproduction

Use fresh trial and output names, preserving accepted artifacts:

```powershell
& .\research\target-test\scripts\run_gdb_partmaps_v1.ps1 -Trial partmaps-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_partmaps_v1.ps1 -Trial partmaps-new-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 500 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/build_partmaps_report_v1.py --trials partmaps-new-01 partmaps-new-02 --output /tmp/partmaps-new.json --artifact-dir research/target-test/local/partmaps-new
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py'
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```
