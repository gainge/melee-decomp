# Remembered victim references across address reuse

The accepted allocation captures now support a comparison of remembered target
references with the new item occupying the same address. At completed ticks
238–240, primary fighter hitboxes 0 and 1 retain target kind 209/serial 9, while
Thunder Jolt kind 91/serial 11 occupies its former item address. All six
observations occur in disabled hitboxes. R21 remains in progress.

## Evidence and interpretation

The [allocation result](allocation-validation.md) already established the item
birth/free history and exact Control/Trace comparisons. This work reads those
immutable captures; it adds no debugger stops or runtime intervention. The
[report](experiments/victim-reuse-validation-v1.json) records the two repeated
views, controls, prior-corpus verification and artifact hashes. The
[source contract](experiments/victim-reuse-contract-v1.json) pins the semantics.

| Completed ticks | Remembered insertion | Current item at the same address | Hitbox state |
| --- | --- | --- | --- |
| 168–237 | Target kind 209/serial 9, events 471/472 | No live item in the observed item ledger | Active initially, then disabled |
| 238–240 | Same target and insertion events | Thunder Jolt kind 91/serial 11 | Disabled |

The item address is `80c47a20` in this capture. The companion format retains two
independent facts: which allocation supplied the original insertion, and which
observed allocations share an address. Each address class is named by its first
observed item identity. A boundary reference records that class, its insertion
identity/event, its live/retired status, and the current live item at that address.
Synthetic relocation changes addresses without changing these relationships.

This distinction follows the pinned `lbColl_80008688` and `lbColl_80008820`
functions. They compare addresses before inserting. If an address is already
present, they return false without rewriting its pointer; some argument types
refresh its timeout. `lbColl_800089B8` removes matching addresses, and
`lbColl_8000ACFC` checks address membership. These functions do not compare item
creation serials. The observed insertions use argument 0 and have independently
verified live Item provenance.

No insertion or lookup against the replacement jolt was captured. The arrays
being disabled matters: these records establish retained address equality, not
an executed collision suppression. Tests cover the source-model distinction
between duplicate insertion after reuse and clear-then-insert of the replacement.

## Verification

The new `r21-victim-reuse-v1` companion replays three clears, three copies and four
insertions and checks all 87 completed boundaries from 154 through 240. It retains
158 proven nonnull reference observations: 14 active and 144 disabled. All refer
to retired target generations; six also alias the live replacement. The original
38 reference identities through tick 180 agree with the earlier lifetime result.

The fresh 0 ms and 100 ms allocation Trace views and entire packet streams match
exactly. Their independent Control comparison remains inherited from the accepted
allocation report. The new comparison is invariant under relocation of 9,439
declared allocation/victim fields, including 168 victim-reference locations.
Six corruption controls reject changed slots, timeouts, returns, arguments, copy
sources or missing insertions. A seventh synthetic control moves the new item to
a different address: insertion history stays equal, while all six aliases vanish
and the comparison differs. All 227 tooling tests pass.

Disabled seed bytes without write provenance remain explicitly excluded. Null
slots, cursors and timeout bits of initialized arrays are retained. No freed item
is dereferenced, and a new occupant never silently replaces a remembered origin.
The raw captures still retain and compare excluded fields and padding exactly.

## Scope and next step

This companion is a partial comparison artifact alongside the allocation ledger
and successful-route V5. It does not provide full mutable state or a savestate.
Other victim types, active collisions across reuse, other allocator cases,
cross-build/reset epochs and serial wrap remain outside this result. Broader
scheduler and observer coverage also remains open.

Next inspect the remaining reference fields against the pinned source and
captured layouts, beginning with the `HitCapsule` owner/flag union discriminator.
Only add typed fields when supported by their actual discriminator and repeated
capture evidence. Preserve unsupported bytes and earlier rejections.

The user's two-jolt guidance remains in [the allocation handoff](allocation-validation.md):
release left immediately after T3, allow each neutral-special animation to finish,
and complete the sequence before the moving platform descends into the death
boundary. This reference comparison uses the accepted one-jolt fixture.

## Reproduction

From the repository root, with existing accepted local captures:

```sh
.venv/bin/python -B research/target-test/scripts/build_victim_reuse_report_v1.py --trials allocation-02 allocation-03 --output /tmp/victim-reuse-new.json --artifact-dir research/target-test/local/victim-reuse-new
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py'
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

Use fresh output paths. Accepted scripts, reports and raw evidence remain frozen.
Source interpretation uses commit `800752fd81d8d6765fc2dc48584e3ded7f353289`.
