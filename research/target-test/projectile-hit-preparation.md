# Projectile-hit capture preparation

The unchanged accepted route provides a candidate at tick150. At completed149,
Pichu is at approximately(-54.24,-75.32), target199 is at(40,-62), and jolt kind91 /
creation serial10 is at(29.04,-62.39). At completed150, the target and jolt are
absent and the existing target damage callback has decremented the count. This
supports selecting the fixture; it does not identify the attacker by itself.

The corrected post-T3 jolts11/12 instead travel downward and right from the low
platform. They never approach a remaining target within the captured300-tick
horizon, so their accepted birth/recovery evidence remains separate.

## Direct evidence to capture

Use the unchanged full-route movie. The pinned it_8026F9AC helper at8026f9ac
appends a16-byte damage-log entry to804a0e70 and increments804d6d18. It stores
source type, attacker userdata, HitCapsule and HurtCapsule from r3/r4/r5/r7.
Type1 is fighter; type2 is item. The new caller-bound check below qualifies r6
at entry only. The helper overwrites it with a table address before the append
stop, so retain the entry argument and independently bind the hurt pointer
through the target's declared capsule array.

At entry and after8026f9ec's counter store (stop8026f9f0), retain the log index,
entry, source identities and full relevant Item/capsule/joint fields. Prove that
the hit pointer belongs to the active jolt hitbox and the hurt pointer belongs to
target199. Correlate the resulting damage state with the existing target callback
and actual projectile/target free events, then completed150. Capture149–150
lifecycle events explicitly; the existing154–180 ledger does not cover them.

The [prepared contract](experiments/projectile-hit-preparation-v1.json) records
source hashes, original stop words, field offsets and required checks. No new
projectile runtime is launched or qualified by this document. Finish the active
full-Item capture/repeat first; preserve all accepted fixtures and rejections.

## Original caller and damage timing

The [binary refinement](experiments/projectile-hit-preparation-v2.json) verifies
44 original instructions and both direct relative calls to the helper. The
item-source call at80270bf0 sets r3=2, r4=attacker Item, r5=HitCapsule,
r6=victim Item and r7=victim+0xacc+0x44*hurt_index. A stop at8026f9ac with
LR80270bf4 therefore supports reading the victim from entry r6, provided r7
also binds to that same Item's declared hurt array. Reject another caller in
this bounded fixture. This refines the initial preparation's conservative r6
exclusion; r6 at the after-append stop remains the log-entry address.

The caller has already added damage to victim+0xca0 at80270bc0 before the
helper entry. That snapshot is after damage accumulation. Capture an earlier
boundary to establish the prior value, and preserve every log event rather than
selecting only a desired projectile event. Runtime identities, lifecycle order,
observer recovery and delayed repeats still need to be captured and audited.

The reproducible binary check is in
[projectile_hit_binary_v1.py](scripts/projectile_hit_binary_v1.py). It requires a
fresh output path and performs no Dolphin launch. Its script and generated
preparation are preserved separately from accepted runtime reports.

## Capture the collision wrapper as well as the append

Pinned `item.c` runs `Item_80269C5C` for an item: clear the log, check fighter
hits, check item hits, then resolve the log. The original calls are80269c70
(`48005d31`, clear),80269c78 (`48006771`, fighter scan),80269c80 (`48006a51`,
item scan), and80269c88 (`480071a9`, resolution). The counter is reset per
invocation of this wrapper, not once for the entire scene tick.

A new observer can retain the wrapper entry at80269c5c (`7c0802a6`, r3=GObj),
the reset result at80269c74, and the post-resolution state at80269c8c. Preserve
the subject GObj/Item binding and full damage fields around that invocation,
plus every nested append and its entry caller. The helper entry alone cannot
replace this pre/post observation. Hook continuation must allow nested append
and lifecycle stops; it must not assume that continuing through a collision
call reaches its return without another active breakpoint.

Keep the earlier149–150 lifetime window separate from the accepted154–180
no-allocation ledger. Record actual Item identities and frees; do not infer
that effects or other GObj classes cannot allocate during hit resolution.
