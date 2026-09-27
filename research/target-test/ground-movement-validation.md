# Ground walking, turning and stopping

The [ground movement fixtures](ground-movement-validation.md) now qualify walking
in both directions at two stick magnitudes, completed turns, acceleration and
neutral stops on the moving floor. Each variant passes independent Control
recovery and exact fresh 0/100 ms movement/ECB repeats through tick 160.
The first fixture's missing-walk rejection remains preserved. All 356 tests pass;
V22 preserves 35 reports and 2,507 overlapping evidence hashes. WalkMiddle/
WalkFast, Run/RunBrake,
eligible-floor Pass and broader input/RNG/observer/reset gates remain open.
R21 remains in progress.

See the frozen [report](experiments/ground-movement-validation-v1.json) and
[V22 index](experiments/reference-traces-v22.json). All six owned runtimes and
stable launchers closed successfully. All ten targets remain and no stock is
lost within either 160-tick fixture.

## Observed actions

| Variant | Case | Consumed interval | Qualified movement |
| --- | --- | --- | --- |
| slow | walk_right | 85–94 | Walking ticks 85–94; final facing 1 |
| slow | stop_right | 95–106 | Wait with zero ground velocity 99–106 |
| slow | turn_walk_left | 107–129 | Walking ticks 118–129; final facing -1 |
| slow | stop_left | 130–160 | Wait with zero ground velocity 134–160 |
| fast | turn_walk_left_faster | 85–102 | Walking ticks 96–102; final facing -1 |
| fast | stop_left_faster | 103–115 | Wait with zero ground velocity 107–115 |
| fast | turn_walk_right_faster | 116–133 | Walking ticks 127–133; final facing 1 |
| fast | stop_right_faster | 134–160 | Wait with zero ground velocity 138–160 |

Intervals come from the captured queue records. The movie's two-poll durations
are candidates and do not override actual consumption. Both variants retain the
first 84 neutral ticks. All controller layers and completed fighter axes/button
edges are checked before qualifying actions and movement.

Both magnitudes select WalkSlow (15). At matching walking-step ordinals, the
larger input produces greater ground-speed magnitude with identical captured
attributes. WalkMiddle (16) and WalkFast (17) remain unqualified.

Walking requires the intended signed ground velocity, acceleration and final
facing. Neutral stops require consecutive Wait records with zero ground velocity.
World position can continue moving with the supporting floor. Every observed
movement tick from 85 through 160 stays grounded.

## Observer and repeat checks

Each of four Trace runs adds 4,960 audited RSP read pairs across
160 completed boundaries, including 1,120 bound ECB joint
reads and 1,600 target-slot joint reads. Removing only
these added observations recovers its variant's complete independent Control
stream and shared retained fields. Fresh 0/100 ms runs agree on complete raw
streams, retained fields and all typed movement values.

Each variant passes nine controls: seven corruptions reject, a surface-normal
change affects the typed view, and an excluded attribute byte remains visible
only in raw comparison. Synthetic model mutations do not claim packet-valid
guest execution. The shared movement reader's earlier scoped ECB relocation
control remains in the preserved V21 corpus.

## Preserved rejection and limits

The [initial diagnostic](experiments/ground-movement-initial-diagnostic-v1.json)
records that ground-movement-01 survived but failed walking coverage. Its later
direction inputs ended during 11-tick turns. V2 preserves both direction/speed
pairs in separate short runs, giving each turn time to reach walking. No failed
fixture or accepted dependency was replaced.

This qualifies the recorded walks, turns and stops. It does not cover WalkMiddle, WalkFast, Run,
RunBrake or Pass. The [platform preparation](experiments/movement-platform-preparation-v1.json)
still requires a reachable eligible live floor and valid input/timer state.
Stored ECB/joint values remain partial reference observations; this work does
not implement native movement physics, evaluate stale joints or establish a
complete stage graph or snapshot. Broader input/history, RNG draw ordering,
observer and reset comparisons remain open. Native R22/R24/R23 remain pending.
