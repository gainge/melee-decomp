# Full target Item state at gameplay phases

Fresh phase-items-02/03 complete the successful course and result export with
exact 0/100 ms repeats. Each arm retains **103 state boundaries and 943 complete
Item/root-joint observations**. Removing 4,715 audited read exchanges restores
the entire accepted gameplay-phases-01 packet stream and all retained old fields.
The typed Item values and prior phase-hit provenance also match exactly.

See the frozen [report](experiments/phase-items-validation-v1.json) and
[V19 corpus index](experiments/reference-traces-v19.json). All 318 tooling tests
pass; 32 reports and **2,117 overlapping evidence hashes** verify.
Both Dolphin runtimes and launcher wrappers closed successfully. R21 remains
in progress.

## What the capture adds

The frozen `run_gdb_phase_items_v1.ps1` reads each live target's complete
4,044-byte Item and 136-byte root JObj at the previously proven phase boundaries.
The original allocation instructions at `80266fcc` confirm size `0xfcc`,
alignment 4 and allocator `804a0be0`. Each read is bound to the existing ordered
item traversal, Item/GObj identity, phase and packet range. Header, hurt-capsule
and attachment bytes overlap and agree with the earlier observer.

The partial typed view retains collision/ECB histories and surfaces, declared
hurt capsules, stored root transforms/matrices, animation and lifetime values,
damage/hitlag fields, flags, and qualified owner/attacker references. All 943
observations have Fixed ECBSource kind 2, one declared hurt capsule, disabled
target hitboxes and zero hitlag.

At tick 157 after priority 13, target slot 202 / creation serial 3 has `xCA0=2`
and `xCEC_fighterGObj` bound to Pichu. Priority 14 removes the target. It is absent
from subsequent Item records. This phase-local damage observation repeats exactly
and agrees with the separate [hitbox/victim companion](phase-hit-validation.md).

## Alternate-owner qualification

Item `+0x518` is ordinary owner storage. Pinned `it_2725.c` selects `+0x51C`
only when `xDC8.flags.x0` is enabled. Original instructions at `802741a8` load
byte `+0xdc8`; `802741b0` selects its high bit, and `802741b4` skips the alternate
owner when clear. The writer at `8027436c` uses the same gate. The binary audit
verifies all 13 reader/writer words.

The observed gate byte is `40`, so mask `80` is clear in every record. Disabled
`x51C` bytes remain raw-only, even when they resemble a pointer or zero. The view
does not call them null or resolve them as objects. An enabled unknown owner
reference rejects. Enabled alternate ownership has no runtime qualification in
this fixture.

Ten controls enforce these boundaries: six packet/reference corruptions reject;
a hitlag change alters the typed view; inactive hitbox and disabled alternate-owner
changes remain raw differences despite typed equality. A scoped synthetic
relocation of 943 hurt-root references and the one observed primary-owner
reference preserves the typed view. This is not whole-guest or packet-valid
relocation. Exact comparisons report the first differing record and field.

## Preserved rejected attempt

Trial phase-items-01 reached its 1,200-second host deadline before completed tick
157. Its runtime and wrapper closed, and the rejected evidence remains unchanged.
The 223 committed phase events contain 102 Item states and 935 complete Item/root
observations. Removing 4,675 added exchanges reproduces 123,633 accepted prefix
exchanges and all committed old phase fields. The unfinished 569-event suffix
remains unqualified.

The preserved [initial diagnostic](experiments/phase-items-prefix-diagnostic-v1.json)
records 408 decoder errors from treating disabled alternate-owner storage as a
pointer. Its original decoder is archived with that trial. Applying the
source/binary-bound gate lets the corrected decoder parse all 935 committed
observations. This resolves a field-qualification error without accepting the
timed-out route or discarding its raw differences.

Successful trials 02/03 used the same frozen runner with a 1,800-second host
limit. Their launcher archives bind the effective parameters, executed runner,
support, registry and successful closure. Future captures must use a fresh trial,
the stable launcher and `-Plan` before invocation.

## Remaining work

Full raw records remain authoritative. Other item kinds, active item hitboxes,
other ECB variants, nonzero hitlag and enabled alternate ownership need separate
fixtures. Resource/script/callback pointers, inactive storage and full stage
graphs are not promoted by this partial view. Stored positions and matrices do
not prove fresh world-space evaluation or native collision reproduction.

The next [projectile-hit experiment](projectile-hit-preparation.md) uses the
unchanged route near ticks 149–150. Direct damage-log caller, containing hit/hurt
capsules, pre/post damage state and actual lifetimes must identify the attacker;
positions and simultaneous disappearance alone are insufficient. The corrected
standing two-jolt recovery/survival fixture remains accepted separately. Broader
movement, input, RNG, observer and reset gates remain open.
