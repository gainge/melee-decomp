# Bonus fighters on normal Target Test courses

Male Wireframe, Female Wireframe and Giga Bowser are available to search, replay and capture on each of the 25 normal courses. Each setup needs an explicit course. Mario’s course is the shared regression fixture. A new pairing gets its own calibrated origin at the canonical clock. [Pairing definitions](definitions.py) · [Capture workflow](dtm-validation.md)

| Fighter key | Force Character | Active fighter kind | Fighter archive | Private gameplay states |
|---|---|---|---|---:|
| `male-wireframe` | `0x1B` | `0x1D` (Boy) | `PlBo.dat` | 0 |
| `female-wireframe` | `0x1C` | `0x1E` (Girl) | `PlGl.dat` | 0 |
| `giga-bowser` | `0x1D` | `0x1F` (GKoops) | `PlGk.dat` | 23 |

Force Character selects the fighter that the game preloads. Force Stage supplies the course. The capture request checks both codes and the importer checks the observed fighter, stage, costume and target count against the setup. The three Mario cold boots reached internal stage `0x28` with costume zero and ten targets at clock `0x386D4380`. [Boot observer](../scripts/check_boot.py) · [Game mapping](../../../src/melee/pl/player.c)

## Gameplay model

The wireframes run the common fighter action table with their own attributes, skeletons, animations, hitbox scripts and load/death callbacks. Their private table and special-entry callbacks are null, so ground and air B inputs follow the common input checks. Their default costume rows select `PlyBoy_Share_joint` and `PlyGirl_Share_joint`. Their idle scripts can end after a single four-byte command. Neither fighter has an article slot or a fighter-specific effect bank. [Male hooks](../../../src/melee/ft/kinds/ftZakoBoy/ftboy.c) · [Female hooks](../../../src/melee/ft/kinds/ftZakoGirl/ftgirl.c) · [Original dispatch tables](../../../src/melee/ft/ftdata.c)

Giga Bowser uses his own gameplay state table, attributes, hitbox scripts and motion archive. His original hooks initialize armor and flame fuel, then the Koopa-family callbacks handle the four specials and the Koopa Flame article registered from Giga’s slot zero. His idle motion trees use type zero, which controls scale inheritance in the collision skeleton. The runner preserves that type through startup and alternate idle selection. [Giga Bowser hooks and states](../../../src/melee/ft/kinds/ftGigaKoopa/ftgkoopa.c) · [Koopa flame](../../../src/melee/ft/kinds/ftKoopa/ftkoopaspecialn.c)

On Mario’s course, crossing the water plane starts a generator whose particle scripts advance shared RNG. Both wireframe KO recordings exposed this dependency before the blast-zone exit. The runner reads the two stage particle-table offsets from the same packaged course archive as the collision data. It runs the original generator and particle scripts with the existing headless bank reader. [Mario water callback](../../../src/melee/gr/grtmario.c) · [Particle bank reader](effect_generic.inc)

## Dolphin comparisons

| Fighter | Moveset tour on Mario | Three targets on Mario | Additional comparison |
|---|---:|---:|---|
| Male Wireframe | 3,044 ticks | 195 ticks | KO on Mario at tick 262 |
| Female Wireframe | 3,057 ticks | 186 ticks | KO on Mario at tick 275 |
| Giga Bowser | 3,955 ticks | 211 ticks | Flipper hit on Bowser (198 ticks), airborne flame and KO on Mario (352 ticks) |

These are whole-interval matches on optimized and sanitized builds. Giga’s tour includes sustained flame, live flame articles and a target break. Across his Mario routes he enters all 13 private states reachable without a successful side-special grab, including the airborne flame loop and release. His flipper recording reaches one percent damage and three frames of hitlag. The reference fields cover raw input alignment, action, animation, movement, floor, entities, targets, RNG and timing. All 75 setups also ran a 160-tick native probe with neutral input, jump and attack. Per-tick evidence comes from the four pairings above. [Ratchet floors](coverage/ratchet-floors.json) · [Compared fields](dtm-validation.md)

The three-target routes are registered in the run viewer under each fighter on `mario-targets`. Use the pairing's origin case for a subsequent search or capture. For example, to start a new Male Wireframe pairing on Fox’s course:

```sh
.venv/bin/python -B research/target-test/native/route_capture.py calibrate \
    --character male-wireframe --course fox-targets --name male-wireframe-fox-cal-01
.venv/bin/python -B research/target-test/native/route_capture.py finish \
    --name male-wireframe-fox-cal-01 --build-dir build/run-viewer/native-gate
```
