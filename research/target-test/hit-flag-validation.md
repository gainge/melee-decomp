# Primary hitbox flag and V6 comparison

The original DOL confirms that `HitCapsule +0x134` is a one-bit flag when used in
the primary fighter hitbox array. V6 now compares that bit for 45 active captured
fields, while preserving the other 31 bits and disabled words in raw evidence.
The two accepted successful-route repeats match, and V5 is recovered exactly
when the added flag disposition is removed. R21 remains in progress.

## Binary and containing-field evidence

The [source/instruction contract](experiments/hit-flag-contract-v1.json) binds
these instructions to the original DOL and commit
`800752fd81d8d6765fc2dc48584e3ded7f353289`:

| Original DOL address | Instruction | Meaning |
| --- | --- | --- |
| `8007127c`–`80071284` | Multiply by `0x138`, add `0x914` and fighter base | Select a primary hitbox |
| `8007156c` | `lbz r0,0x134(r30)` | Read existing union byte |
| `80071574` | `rlwimi r0,r3,4,24,24` | Replace only byte mask `0x80` from the command |
| `80071578` | `stb r0,0x134(r30)` | Store that one byte |
| `80078e44`–`80078e48` | Read primary state and form capsule base | Bind the collision reader to the primary array |
| `80078ea0`–`80078ea4` | Byte load, then `rlwinm. r0,r0,25,31,31` | Extract the same bit as 0/1 |
| `80071254` | `lwz r0,0x1198(r31)` | Separate thrown-hitbox owner word at `0x1064 + 0x134` |

The containing field selects the union interpretation. Pinned `ftAction` writes
`hit_grabbed_victim_only` in `Fighter.x914[4]`; the collision loop reads it from
that array. The separate `x1064_thrownHitbox` uses an owner GObj. A raw word that
resembles an address is not a discriminator.

The byte flag is word mask `80000000` in these big-endian captures. The writer
preserves the low seven bits of the byte and does not write the following three
bytes. V6 does not claim what those residual bits represent or that they are
initialized. Active primary hitbox 1 retains `514a4a4a`; only its high bit is typed.

## Comparison and controls

[The V6 report](experiments/hit-flag-validation-v1.json) records the binary checks,
full repeated packet comparison, field inventory, controls and immutable hashes.
This is an offline extension of accepted `invocation-01` and `invocation-02`.
It introduces no runtime observer and inherits their bounded observer result.

There are 22 active geometry flag observations and 23 active lifecycle capsule
observations per arm. All 45 values are zero. Disabled flags stay excluded.
The geometry observations cover hitboxes 0/1 at ticks 157–161, 163–165 and
167–169; this does not add flag coverage to every tick of the successful route.
The versioned view retains the V5 joint, victim, scheduler and invocation
comparison and the successful result at tick 447/exported frame 322.
Allocation/reuse and pause companions remain separate fixtures and formats.

Relocation of all 53,215 previously typed dynamic references preserves V6.
A synthetic change to an active flag changes the new comparison. Flipping all
31 residual bits or an inactive flag leaves the partial view equal, but changes
the raw comparison. Such a raw difference is still a rejection, including the
previously preserved startup-padding divergence. Tests also reject changed
writer masks, reader masks and a word store replacing the original byte store.

The original writer/reader instructions were inspected rather than traced during
execution. The captures do not qualify a set flag or an actual grabbed-victim
collision. Synthetic flag-set checks are explicitly tooling controls.

All 235 tooling tests pass. [V12](experiments/reference-traces-v12.json) preserves
25 reports and 1,433 overlapping evidence hashes; all prior evidence reverified.

## Remaining work

V6 remains a partial gameplay comparison, not a full mutable-state snapshot.
Thrown ownership, auxiliary/item capsule variants, inactive-use provenance,
interpolation and asset references, other scheduler paths and broader observer
closure remain open.

Next inspect the parts descriptor and interpolation fields against the pinned
source and captured tables. Establish immutable part-map identity before widening
those fields; keep uncaptured animation matrices and other unsupported data
separate. [The working field inventory](reference-field-inventory.md) records the
remaining exclusions.

## Reproduction

With the accepted local captures and original DOL available, use fresh outputs:

```sh
.venv/bin/python -B research/target-test/scripts/build_hit_flag_report_v1.py --trials invocation-01 invocation-02 --output /tmp/hit-flag-new.json --artifact-dir research/target-test/local/hit-flag-new
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py'
.venv/bin/python -B research/target-test/scripts/validate_research_v2.py
```

Accepted runners, projections, reports and evidence stay frozen. No new Dolphin
runtime was launched for this result.
