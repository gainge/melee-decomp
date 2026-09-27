# Movement route capture preparation

The captures and delayed repeat have since [passed validation](movement-route-validation.md).
The preparation below records the fixture design and its remaining coverage limits.

The accepted route contains Turn, Dash, KneeBend, JumpF, aerial movement and
Landing. It does not contain WalkSlow/Middle/Fast, Run, RunBrake or Pass. The
[frozen inventory](experiments/movement-fixture-inventory-v1.json) binds the action
runs and four jump candidates to the accepted original movie and capture.
Absence from that movie does not establish that a movement is unavailable.

The new movement-route-v1 observer captures every completed tick from entry
through the final target. It retains eight fighter ranges, the live primary part
table, all seven JObj ECB references and their stored joints, and nonnull stage
joints in slots 199–219 (the target-slot range, not all moving-platform joints). Original input, lifecycle, target and export observations
remain present. Every added read must be accounted for before stripping it and
recovering the complete partmaps-01 stream and retained fields.

The original binary selects short-hop velocity from fp+15c when fp+2340 is nonzero,
and full-jump velocity from fp+150 otherwise. It multiplies by fp+2348 and writes
fp+84. During KneeBend, releasing X/Y sets fp+2340 when the input discriminator is
3. The first Jump physics call sets fp+2344 and skips ordinary air physics.
[The instruction check](scripts/movement_jump_binary_v1.py) verifies 31 original
words. Runtime action, flag, multiplier and live attribute values must still agree.
JumpF identifies facing, not height; an action ID alone cannot classify a hop.

Candidates at ticks 188 and 270 follow three held jump-input ticks; tick 399 follows
release during KneeBend. The first crouch ends in an aerial special at the completed
boundary, so a Jump record must not be invented for it. Until the captures and
full audits pass, these remain candidates.

Future changed-input fixtures must add walking, acceleration into Run, a grounded
stop, and platform drop under the source's actual input/timer/platform predicates.
The route companion cannot close the whole movement gate. Stored matrices and
ECB history remain stored observations; no guest matrix evaluation is invoked,
and surface indices are not yet bound to an arbitrary stage collision graph.

Use the [stable launcher](r21-launcher.md), preview every fresh invocation with
`-Plan`, and preserve registered/executed runners. Do not overlap captures.

The [platform preparation](experiments/movement-platform-preparation-v1.json)
finds authored pass-through flag `0x100` on collision line 16. The first movement
capture only stands on lines 1, 2 and 3. Their stored surface flags are zero; those
records are distinct from the live MapLine low flags used by `mpColl_IsOnPlatform`.
A future drop fixture must reach and qualify an eligible live floor. The existing
moving platform cannot be assumed to permit dropping merely because it moves.
