# Ground movement fixture preparation

The original candidate movie supplied eight short walk, neutral-stop and direction-change
cases after the existing neutral entry. It ends at candidate tick 160, before
the earlier neutral fixture's stock loss at 176. That earlier timing does not
prove this changed input survives. The movie and recipe are local files
`pichu-ground-movement-v1.dtm` and `pichu-ground-movement-v1.json`.

The [builder](scripts/make_ground_movement_movie_v1.py) checks the pinned neutral
calibration movie, preserves its navigation/header and later suffix, and schedules
152 input records. It refuses to replace an existing movie or recipe. The output
SHA256 is `ad78fa0f7bff966edfc47f01892d6f0394f72478cc544e6b32165e06a440b98c`.
Two-poll case durations remain candidates until actual queue consumption is checked.

| Candidate ticks | Raw main-stick X | Intended observation |
| --- | --- | --- |
| 85–94 | 32 | Walking acceleration to the right |
| 95–106 | 0 | Neutral input and stopped ground velocity |
| 107–116 | −32 | Turn and walking left |
| 117–128 | 0 | Stop after walking left |
| 129–134 | 48 | Turn and faster walking right |
| 135–146 | 0 | Stop after faster walking |
| 147–152 | −48 | Turn and faster walking left |
| 153–160 | 0 | Final stop and survival |

The [original runner](scripts/run_gdb_ground_movement_v1.ps1) was registered and
executed as `ground-movement-01`. It derives from frozen fighter-input-v1 and retains startup, selected
queue reads, controller layers, primary fighter records, stock/outcome checks and
isolated runtime cleanup. It removes that fixture's input-conversion observer;
Trace adds the exact movement reader from movement-route-v1 at every completed
boundary. Control has no added movement reads.

The first run survived through 160 but failed the required walking coverage.
All three later movement inputs ended during Turn; each observed turn lasted
11 ticks. The [initial diagnostic](experiments/ground-movement-initial-diagnostic-v1.json)
preserves the failed fixture, captured packets, launcher archive and original
decoder dependencies. A completed capture is not a movement acceptance pass.

The [V2 builder](scripts/make_ground_movement_movie_v2.py) retains the four
direction/speed walks and their stops across two separate 160-tick fixtures.
This gives turns time to finish while keeping each horizon short enough to test
survival on the descending floor. The [V2 runner](scripts/run_gdb_ground_movement_v2.ps1)
is registered; its observation code is unchanged from V1.

| Variant | Candidate intervals after neutral tick 84 |
| --- | --- |
| Slow | Right 32 for 10 ticks; neutral 12; left −32 for 22; neutral 32 |
| Fast | Left −48 for 18 ticks; neutral 12; right 48 for 18; neutral 28 |

The slow Control `ground-movement-slow-01` passed its packet and action audit:
right walking 85–94, Wait 95–106, Turn 107–117, left walking 118–129,
and Wait 130–160. All ten targets remain and the owned runtime closed.
The extra consumed left tick illustrates why actual capture timing remains
authoritative. The [completed validation](ground-movement-validation.md) now records both variants, independent controls and exact delayed movement/ECB repeats.

Required acceptance checks:

- Require all 160 paired ticks, unchanged first 84 neutral records, movie/recipe
  identities, settings and owned runtime/launcher closure.
- Verify all eight cases across the two variants against actual consumed queue entries, all controller
  layers and fighter input. Reconstruct timing from the capture; a recipe alone
  does not prove the intended inputs were consumed.
- Record walking action IDs, grounded acceleration, facing changes and recovery
  to Wait with zero ground velocity during neutral cases. World position may
  continue changing as the supporting floor moves; position equality is not the
  definition of a stopped fighter.
- Audit every added movement read and its completed-boundary association. Strip
  only those reads and recover the entire independent Control packet stream and
  shared retained fields. Then require a fresh 100 ms Trace repeat to match all
  raw and typed movement fields.
- Preserve any first divergence, missed action, unexpected airborne interval or
  stock loss. Change the fixture with a new version if the intended coverage fails.

This fixture does not request Run/RunBrake or platform Pass. The separate
[platform preparation](experiments/movement-platform-preparation-v1.json) explains
why the current moving solid floor must not be assumed to allow dropping.
The validation establishes these bounded ground cases; the movement matrix remains incomplete.
