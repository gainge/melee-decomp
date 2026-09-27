# Movement and ECB state across the successful route

The successful route now has repeated records of movement,
ECB history and collision surfaces at all 446 completed route ticks. Full jumps
at 188/270 and a short hop at 399 bind to live flags and attributes. Complete
control recovery and exact 0/100 ms repeats pass. All 345 tests pass; V21 preserves
34 reports and 2,310 overlapping evidence hashes. Walking/stopping and an
eligible-floor Pass fixture remain open, along with broader input/RNG/observer/reset
coverage. R21 remains in progress.

See the frozen [report](experiments/movement-route-validation-v1.json) and
[V21 index](experiments/reference-traces-v21.json). Both runtimes and launchers
closed successfully, with final target 446, outcome 447 and exported frame 322.

## What the captures establish

Each arm records eight fighter ranges at every completed tick, the live 46-entry
primary part table, seven bound ECB joint reads per tick (3,122 total), and 4,460
stored joints from target slots 199–219. The target-slot range does not contain
all moving-platform joints. Each new read is checked against its RSP request and
response, and overlapping old fighter fields must agree.

Removing all 13,826 new read pairs recovers the entire accepted partmaps-01 stream
and every old retained field and packet association. Complete new streams, fields
and partial movement values match between fresh 0/100 ms runs. This is per-tick
reference evidence, not native physics or animation reproduction.

| First Jump tick | Last KneeBend tick | Short-hop flag | Selected live vertical velocity |
| --- | --- | --- | --- |
| 188 | 187 | 0 | Full jump: `40266666` (about 2.6) |
| 270 | 269 | 0 | Full jump: `40266666` (about 2.6) |
| 399 | 398 | 1 | Short hop: `3fd9999a` (about 1.7) |

All three use a multiplier of 1, match the selected live attribute bits, and
record the first Jump physics pass. The original binary checks 31 instructions
that bind the short-hop flag, button input discriminator, velocity selection and
first-physics behavior. The action union is decoded only in KneeBend and ground
JumpF/JumpB. The first crouch ends in an aerial special at completed tick 90;
no unobserved Jump record is invented for that transition.

The value view includes position and velocity components, ground velocity,
movement attributes, inputs/timers, action/animation state, damage/hitlag/jumps,
ECB vertices and history, floor skip, surface indices/flags/normals, and stored
joint transforms. Full raw records retain every excluded field and pointer.
Stored geometry may be stale; this observer does not invoke guest evaluation.

## Controls and remaining fixtures

Nine controls pass: six corruptions reject, a surface-normal mutation changes
the typed view, excluded attribute storage remains raw-only, and 3,122 scoped
ECB reference relocations preserve the view when corresponding primary part
slots move with them. This relocation is not a complete guest or packet rewrite.

The [route inventory](experiments/movement-fixture-inventory-v1.json) contains
30 action runs and four crouch/jump candidates. Walking, Run/RunBrake and Pass
are absent. Exact route repetition does not establish those missing behaviors.
The [platform preparation](experiments/movement-platform-preparation-v1.json)
finds authored pass-through flag 0x100 on line 16; this route only stands on
lines 1, 2 and 3. A live MapLine flag check and valid input/timer state remain
necessary for a successful drop fixture. Moving solid platforms must not be
assumed to permit dropping.

The [ground movement validation](ground-movement-validation.md) now adds both
direction/speed walks, turns and neutral stops with complete controls and delayed
repeats. It preserves the initial short-turn rejection. Run/RunBrake and an
eligible-floor Pass fixture remain open. Preserve the corrected standing
two-jolt and direct-hit fixtures, and broader input/RNG/observer/reset gates.
