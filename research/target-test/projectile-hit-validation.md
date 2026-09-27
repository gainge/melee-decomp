# Direct Thunder Jolt target hit

The unchanged successful route now has direct, repeated projectile-hit evidence.
At tick 150, jolt kind 91 / creation serial 10 hits target slot 199 / serial 0.
Hitbox 0 and hurt capsule 0 bind through their containing Item arrays. Damage
bits `41200000` convert to integer 10, and the target's pending damage changes
from 0 to 10. Resolution records source kind 91 and Pichu as the projectile owner.

Both projectile-hit-01/02 complete the course and export successfully. Their
entire packet streams, retained fields and causal views match with 0/100 ms
pauses. Removing 2,579 audited added exchanges recovers the complete accepted
partmaps-01 stream and every retained old field. See the frozen
[report](experiments/projectile-hit-validation-v1.json) and
[V20 index](experiments/reference-traces-v20.json). All 329 tests pass; 33 reports
and 2,213 overlapping evidence hashes verify. Both runtimes and launchers
closed successfully. R21 remains in progress.

## What establishes the hit

Each arm records 22 collision-wrapper invocations, 67 hook events, 101 complete
Item/root-joint observations, ten active-hit joint reads, three completed
boundaries and six lifecycle events. The window starts after completed148 and
ends at completed150. The inventory is 11 Items at148/149 and nine at150.

Wrapper entry supplies the pre-damage state. The wrapper then clears its damage
log, scans fighter and item hits, and resolves the log. The reset happens per
wrapper invocation. The helper entry is already after damage accumulation.
Exactly one append is observed, in wrapper invocation11 at tick150.

The original call at80270bf0 and entry LR80270bf4 bind r4 to the attacker Item,
r5 to its HitCapsule, r6 to the victim Item and r7 to its declared HurtCapsule.
The original helper stores source type2 and r4/r5/r7 in the log, then increments
its count from0 to1. Every other log byte is unchanged, as are both Item bodies
across this helper. Entry r6 identifies the victim only under this caller-bound
contract; after append it has been overwritten with the log-entry address.

The selected jolt hit joint aliases its captured root. Stored hit/hurt positions,
joint transforms/matrix, hit parameters and collision distance are retained.
The model checks the original integer damage conversion and pending accumulation.
After resolution, target xCF0 contains the projectile's owner GObj (Pichu), while
xCB4 contains kind91. xCF0 is not interpreted as the projectile itself.

The target callback decrements ten targets to nine after the log append. Actual
retirement order is target destroy request, target userdata free, target GObj
free, followed by the same three events for the jolt. All six events occur at
tick150; both identities are absent at completed150. Seed birth times before148
remain unknown. No Item birth/serial advance occurs in this window; this does
not establish that other GObj classes cannot allocate.

## Checks and preserved decoder correction

Every added read and breakpoint transition is audited. The new runner preserves
all existing parent functions and route logic; only parameter/version and added
observer regions differ. Its registered and executed version is frozen. Launcher
archives bind the effective settings, runner/support/registry and successful exit.

Ten controls pass: seven packet/causal corruptions reject, a stored collision
position change alters the partial view, inactive target storage remains a raw
difference, and scoped Item userdata relocation preserves the causal view across
134 Item records. This is not whole-guest or packet-valid relocation.

The preserved [initial diagnostic](experiments/projectile-hit-initial-diagnostic-v1.json)
records an offline decoder error. GObj user_data_kind becomes ff and userdata
becomes null after its Item destructor, before the GObj's own free. The first
decoder incorrectly required the live tag06. The corrected model follows the
already-proven lifetime rule: retain the known GObj identity through userdata
removal, verify ff/null, then retire it at its actual free. It also compares legacy
uppercase callback-register text as numeric pointer identity. The original decoder
and raw capture remain preserved. This was not a rejected runtime or a gameplay
difference.

## Scope and next work

This is a direct reference collision and damage observation for one fixture.
It does not reproduce the native collision algorithm or serialize complete
projectile state. Full raw Items remain authoritative; inactive capsules, victim
arrays, resource/script state and other omitted fields stay raw-only. Stored
positions and matrices do not prove fresh world-space evaluation.

The earlier [full target Item](phase-items-validation.md) and phase-hit companions
remain separate. This new observer recovers the complete partmaps control but
does not add all selected phase snapshots to the projectile fixture. The corrected
[standing two-jolt sequence](two-jolt-validation.md) remains a distinct recovery
and survival test.

Next build the missing movement/ECB fixture matrix with exact consumed inputs
and collision-surface state on every fixture tick. Preserve remaining input,
RNG draw-order, observer and reset requirements. Native fidelity and throughput
remain outside this result.
