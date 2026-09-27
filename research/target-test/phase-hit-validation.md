# Phase-local hitbox and victim references

The accepted gameplay-phases-01/02 captures now support a source-derived hitbox
view at all 103 state boundaries. All 44 active hitbox observations and 20
nonnull victim references compare exactly across the original 0/100 ms repeats.
See the frozen [report](experiments/phase-hit-validation-v1.json) and
[V18 index](experiments/reference-traces-v18.json). All 306 tooling tests pass;
31 reports and 1,999 overlapping evidence hashes verify. R21 remains in progress.

No new guest observations were needed for this view. Its full byte records,
packet associations, original-DOL hook checks, old-stream recovery and exact
repeat evidence are owned by the [phase capture](gameplay-phases-validation.md).
The new model adds interpretation without changing any accepted capture or runner.

## What the phase boundary resolves

At tick 157 after priority 13, primary hitboxes 0 and 1 remember target slot 202
as live, from insertion events 110 and 111. After priority 14, the target is
removed and its userdata/GObj have been freed. Both hitboxes still remember that
same target. The view preserves its identity and insertion provenance while
changing its lifetime to retired. There are two live and 18 retired nonnull
reference observations across the captured phases.

The model replays the already audited clear/copy/insert/remove/update leaf
semantics in packet order from the completed154 seed, then compares both full
victim arrays and their cursor bytes at every intervening phase snapshot. Copies
carry the original insertion identity and copy-event history. The complete
154–180 lifetime ledger proves that no allocation/address reuse occurs in this
fixture; a current address alone never supplies insertion provenance.

Active hitboxes bind their joints to the captured primary joint table and retain
IDs, damage/size/offset/angle/parameter values, flags, cursor bytes, and stored
position/distance values. The primary `+0x134` field uses the original-DOL-proven
`hit_grabbed_victim_only` bit. Its remaining 31 bits stay excluded from this typed
view and remain fully present in raw repeats. Item and thrown-hitbox owner unions
have different containing-field contracts.

Three corruptions reject: an unknown active joint, a lost phase victim value,
and a missing lifecycle event. Stored-position and active-flag changes remain
visible. A residual-bit change stays a raw difference despite equal partial
views. Synthetic relocation of named active-hitbox/primary-joint references
preserves the view; it is not whole-guest relocation.

## Limits and next capture

Tick84 has disabled hitboxes and precedes the proven lifetime window. Its victim
references are not promoted. Disabled capsule payloads and uninitialized slots
remain explicit exclusions. Stored hit positions do not prove fresh matrix
calculation or native collision reproduction. Active address-reuse collisions
remain outside this no-allocation fixture.

The separate [full Item/root-joint observer](phase-items-validation.md) now passes
its complete route and delayed repeat. It adds 4044-byte Item records and
136-byte root joints at the same 103 state boundaries,
using the registered `phase-items-v1` runner and stable launcher. The original
allocation initialization at `80266fcc` confirms size `0xfcc`, alignment4 and
allocator `804a0be0`. Full-route payload/control and delayed-repeat acceptance
are recorded in the new Item companion; this hit-view report remains unchanged.
Registered/executed versions and the earlier timeout diagnostic remain preserved.

Recheck the typed hit view and its corruption controls with:

```bash
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_phase_hits_v1.py
```
