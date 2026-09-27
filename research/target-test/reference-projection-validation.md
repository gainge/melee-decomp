# Partial pointer-neutral reference projection — 2026-09-13

The accepted full-route repeats now have a versioned comparison view that replaces
resolved addresses with explicit identities. `route-aligned-02` and
`route-aligned-03` produce identical projected records. A synthetic relocation
rewrites 16,198 dynamic-reference locations, reverses object address ordering and
preserves queue contiguity; the resulting projection remains identical. This is
an offline format/control experiment, not an actual relocated runtime replay.

The [validation report](experiments/reference-projection-validation-v1.json)
contains the complete field inventory, byte dispositions, counterexamples and
artifact hashes. All 15 prior reports and their 792 overlapping evidence-map
entries remain unchanged. All 97 tooling tests pass. No Dolphin process was
started for this experiment and no original fixture was modified.

## Identities and exact payloads

Targets use course 56's retained stage slots, independently of break order.
The additional kind-91 item uses its retained creation serial, 10. At the pinned
source revision, `Item_80267AA8` assigns `Item.x1C = it_804D6D10++` and item
initialization resets that counter. This supports the observed run; counter wrap,
address reuse and new generations are not qualified. Duplicate serials, reused
identities and ambiguous stage bindings reject.

Player/entity slot, fighter, GObj, item userdata, stage joint and object root joint
have separate identities. Backlinks and item traversal continuity are checked.
Item list order is preserved. Code and data references resolve to a unique pinned
symbol plus byte offset; unknown references in included fields reject. Root-joint
identity does not supply the missing child-joint graph or asset binding.

The projection retains all captured controller histories, repeats, selected raw
queue entries, scalar/float bits and padding outside explicitly excluded ranges.
It preserves both complete 8,840-byte result records. Hexadecimal bytes never pass
through floating-point conversion, tolerance checks or address-pattern filtering.
The machine-readable inventory rejects extra or missing fields and wrong sizes.
Fixture hashes/settings are in the comparable header; raw evidence hashes and
diagnostic addresses remain separate provenance.

| Retained record family | Records per arm |
| --- | ---: |
| Paired completed samples | 446 |
| Completed geometry: tick 1 and ticks 85–180 | 97 |
| Target callback points / entry geometry | 20 / 10 |
| Stage flags and stock boundaries | 446 |
| Terminal points / completed outcome sample | 5 / 1 |
| Complete result exports | 2 |

## Explicit limits of the projection

Every excluded byte range appears in the report and local occurrence audit.
The full original bytes remain in the hash-pinned raw fixtures. These exclusions
mean projected equality is weaker than the existing full raw-repeat equality.

| Excluded field | Reason / next evidence needed |
| --- | --- |
| GObj process pointer and unknown `+0x34` pointer | Process nodes, scheduler topology and initialization/lifetime evidence |
| Fighter hit-capsule joint pointer | Fighter bone index/traversal bindings |
| Hit-capsule victim pointers | Validity, referenced object type and lifetime; stale entries cannot become invented live identities |
| Hit-capsule owner/flag union | Discriminator and ownership interpretation; the excluded word can also contain a flag |
| Second target hurt-capsule bone pointer | Outside the captured hurt count of one; unused bytes can be uninitialized |
| Four terminal scratch `r3` values | Meaning not established at those instructions; returned outcome is retained |
| Packet offsets and top-level navigation/host/summary fields | Provenance outside the declared gameplay comparison |

The tests deliberately change an excluded joint pointer and confirm that the
comparison does not detect it; its exclusion remains explicit. This guards against
calling the partial view a full collision or snapshot oracle. Geometry after tick
180, full queue contents, RNG draw order/seed-pointer redirection, mutable-state
ownership and broader observation parity remain unqualified.

Fifteen mutation controls detect changed target identity, callback offset, raw
buttons, input history, controller padding, result bytes and numeric payloads
(one-bit change, signed zero, NaN payload), or reject unresolved references,
ambiguous slots, duplicate serials, broken backlinks and unsupported hurt counts.
Additional tests reject unknown/missing fields, short payloads and changed list
order. The relocation and mutation controls are synthetic tests of the format.

## Source revision and reproduction

The current checkout has advanced beyond the capture baseline
`800752fd81d8d6765fc2dc48584e3ded7f353289`. The projector reads symbols from that
exact Git commit and verifies their original hash. The report verifies historical
source hashes against the same commit and records current-checkout hashes
separately. The layout rules were checked against the pinned source definitions.
No source checkout was reset or rewritten.

The historical consistency checker assumes source files still match the current
worktree and now rejects the old host experiment at `random.c`. Its frozen file
is preserved. [V2](scripts/validate_research_v2.py) verifies those source hashes
against the commit recorded by the host experiment, while keeping the existing
task graph, manifest and document-link checks.

```sh
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
.venv/bin/python -B research/target-test/scripts/project_reference_v1.py route-aligned-02 --output /tmp/r21-projection-new.json
.venv/bin/python -B research/target-test/scripts/build_reference_projection_report_v1.py --output /tmp/r21-projection-report-new.json --artifact-dir research/target-test/local/reference-projection-new
```

Choose unused output names. The projector is a format converter; the report
builder additionally verifies the accepted reports/evidence before comparison.
Large projected records and the address/occurrence audit are ignored local
artifacts, identified by hashes in the tracked report. A clean checkout needs the
retained fixtures and the pinned Git history to reproduce this experiment.

The next geometry capture should supply fighter joint bindings and live collision
reference/lifetime evidence before extending those excluded ranges. R21 remains
in progress; broader observer parity, portable state closure and native gameplay
fidelity still precede throughput or subsystem removal.

## Later primary-joint extension

[Joint binding validation](joint-bindings-validation.md) adds a separate V2 view
from two new full-route captures. It resolves primary fighter joints and all 22
active hitbox joint observations at tick 1 and ticks 85–180, with repeated raw and
projected equality plus relocation/mutation controls. V1 and its accepted evidence
remain unchanged. Collision lifetimes, interpolation/asset pointers and scheduler
fields still require capture and resolution.

[The later V3 lifetime view](item-lifetimes-validation.md) adds proven retired item
identities from a separate repeated capture. Initial unqualified ranges and
allocation/reuse behavior remain outside its bounded scope. V1 remains unchanged.
