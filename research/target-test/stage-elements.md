# Stage element catalog (proposal)

A library of parameterized stage elements for the virtual-stage generator
(`native/virtual_stage.py`), so generated training stages contain rough analogues
of the hard parts of real courses. Merged from six proposals (a measured survey of
the 16 seen courses; enclosures; vertical climbs; corridors and gaps; moving
geometry and hazards; target placement and composition), deduplicated, with every
diagram drawn from coordinates at the seen-course render scale.

Status, 2026-10-21: the engine probes (section 2) are run; slopes are in the
generator (`SLOPED`); eleven elements are specs in
[`stage_elements.py`](native/stage_elements.py) (`alcove`, `side-door-box`,
`hook-pocket`, `overhang-nook`, `pit-start`, `lip-climb`, `wall-jump-well`,
`divider-wall`, `reach-cell`, `low-corridor`, `ramp-dome`) with mirror,
rotation and scale, and the generator places them (`PIECES`, section 5). Voids
(section 3) are in the generator as `VOIDS`. The connectivity check, timing
options and the remaining elements are not done yet.

Provenance: dimensions come from the seen courses (the survey) and measured Fox
physics. The six held-out courses (Marth, Yoshi, Young Link, Falco, Luigi, Mewtwo)
were withheld from every subagent; no element is modelled on them.

**Diagram legend** (1 char = 4 units wide, 8 tall; row labels are y):
`#` solid, `=` floor face, `^` ceiling face, `|` wall, `/` `\` sloped face,
`-` pass-through platform, `:` appearing part (drawn present), `+` a moving part's
other pose, `*` burning face, `T` target, `t` optional target, `S` spawn,
`.` sketch of the intended route.

## 1. What the survey changed

The brainstorm started from "the generator builds no dead ends". The measurement
of 160 seen targets against 30 generated ones refines that:

| Property | Seen courses | Generated now |
|---|---|---|
| Target in a pocket (13+ of 16 rays blocked within 60 u) | 12% | 0% |
| False proximity: a standable surface within 60 u whose route to the target is 100+ longer | 18% | 0% (max 43) |
| Route passes a gap of 27.5 u or less | 26% | 3% |
| No floor within 400 u below the target | 39% | 0% |
| Target 50+ below spawn | 17% | 0% |
| Floor tops with 30 u or less of headroom | 15% | 3.5% |
| Solid thickness 5-10 u | 77% | 0% (15-40) |
| Sloped lines | 72 lines on 12 of 16 courses, median 45 degrees | none |
| Route first moves away from the target by 15+ u | 8% | not measured |
| Unsupported climb of 100+ u | 19% | 30% |

- **The trap is false proximity, not backtracking.** Strict dead ends are rare (8%).
  What the generator never builds is a decoy surface next to the target (Fox's
  alcove roof: 32 u from target 6 in a straight line, 169 u longer by route) and a
  narrow mouth on the far side.
- **Raw climb height is not the gap.** Generated stages are already as vertical as
  real ones. What differs is climbing *into* a confined landing zone.
- **Narrow passages, voids, roofs and thin solids** are each missing at rates of
  15-40% of real targets. They are global distribution changes, not pieces (section 3).

Fox's alcove, measured (`fox-targets` lines): interior x 45..75, y 80..130
(30 wide by 50 tall), walls and roof 10 thick, the mouth the full 30 u width facing
down, the right wall hanging 15 lower than the left, a pass-through platform at
y 105 (35 wide) and the target at y 120, 10 below the ceiling. The nearest floors
are 60-70 below the mouth and 30-70 to the side.

```
  146 |
  138 |                              |============|
  130 |                              |  |^^^^^^|  |
  122 |        |=========|           |  |  6   |  |
  114 |        |         |           |  |      |  |
  106 |        |         |           | -|------|- |
   98 |        |         |           |  |      |  |
   90 |        |         |           |  |      |  |
   82 |        |^^^^^^^^^|           |^^|      |  |
   74 |                                        |  |
   66 |   4                                    |^^| 7
   58 |
   50 |
   42 |
   34 |
   26 |
   18 |                                                  |=======|
   10 |  |===|           |======|                      8 |       |
    2 |  |   |           | |^^^^|                        |       |
   -6 |  |   |       3   | |                             |       |
  -14 |  |   |           | |                             |       |
  -22 |  |   |           | |                             |       |
  -30 |  |   |===========| |                             |^^^^^^^|
  -38 |  |   ^^^^^^^^^^^^^ |           |=======|
  -46 |                                |^^^^^^^|         9
  -54 |
```

## 2. Engine facts (probed)

`native/stage_probes.py` builds small virtual stages and drives seven fighters
(Fox, Mario, Ganondorf, Jigglypuff, Samus, Pichu, Falco) through scripted inputs
(`local/search/probes/engine-probes-01.json`, build `learn-01`). These are the
native port's answers on geometry no real course contains; the port runs the
original collision code, but no capture checks it on such shapes.

| Question | Answer |
|---|---|
| Narrowest gap a fighter passes | **No width minimum.** Collision tests the points of the fighter's collision diamond against lines, and a point moving parallel to a wall never crosses it. A straight drop or jump passes a hole of any width (4 u tried) while the fighter's centre is over it, and fails one unit past the edge. A running fighter falls into every hole tried, 4 u included. Narrow gaps cost **alignment**, not size. |
| Lowest roof a fighter passes under | Running on the ground: Fox and Pichu 6, Jigglypuff and Falco 8, Mario 10, Ganondorf 16, Samus 18. Hopping in airborne: Jigglypuff and Pichu 6, Fox and Samus 10, Mario and Falco 12, Ganondorf 18. |
| Hitboxes through walls | **Yes.** Melee attacks reach a target behind a 6 or 12 u wall exactly as far as in open air (Fox about 20 u from his centre, Ganondorf's tilts about 29). Attacks that step forward (forward smash) lose that step against the wall. Projectiles stop at walls (Fox's laser breaks a target 12 u away through a 6 u wall only because it spawns past the wall). |
| Ceiling contact during a jump | Kills upward speed at once (vertical speed 0 the tick after contact); the apex is the ceiling height less the fighter's height. |
| Ledge catch | Needs the `LEDGE` flag and the fighter facing the ledge (walking off and drifting back never catches). A catch resets the jump count, so a double jump is available after dropping. Confirmed for Fox, Ganondorf and Jigglypuff; the scripted approach overshot for the others. |
| Repeated wall jumps | Unlimited chains: Fox climbs a 24 u shaft with 15 wall jumps, Mario and Pichu 14 and 13, Samus 12; wells up to 40 wide still chain 8 for Mario, Samus, Pichu and Falco. Ganondorf and Jigglypuff never wall jump. |
| Riding a moving platform | Carried exactly, horizontally and vertically. |
| A solid appearing on, or moving into, the fighter | Appearing on it: pushed out sideways 2-20 u, no damage. A block moving sideways pushes it. A block descending onto a standing fighter passes through it (grounded fighters ignore ceilings), so pistons do not crush. |
| Burner launches; a hidden burning line | One hit (10%) launches Fox 34 u, Falco 36, Ganondorf 39, Mario 54, Samus 60, Pichu 89, Jigglypuff 113. A hidden burning wall is inert and does not block. |
| Slopes | Floors up to 59 degrees are walkable both ways at full run speed along the slope, with no sliding when standing; 62 degrees is a wall. The package already enforces the engine's 60-degree rule (`Geometry.validate`); only the builder lacks sloped lines. |
| Above the top blast zone | Falco wall-jumping out of a 300 u shaft hit a native stop (`Camera_8003010C`, an unimplemented top-KO camera service). Climbable geometry must stay inside the blast zone. |

Consequences for the elements:
- The generator's 28 u `clearance` measures nothing physical. Gap difficulty is the
  alignment window (the gap's width against drift of 0.8-1.4 u a tick), and roof
  height matters only against the per-fighter heights above.
- `reach-cell` and `divider-wall` must use **standoff** (nearest standable point to
  the target) against each fighter's reach, not wall thickness: a target 10 u behind
  a thin wall is a free target.
- `timed-gate` pistons cannot crush; a closing block works only sideways (it pushes).
- `ledge-ladder` and the ledge tiers of `lip-climb` and `pit-start` are buildable.
- `burner-launch` is buildable, but one hit's launch differs threefold by fighter.

## 3. Global distribution changes (not pieces)

These come straight from the survey and change every stage, so they should land
before or alongside the first pieces:

- **Voids:** drop the full-width ground slab from about 40% of stages, so a third of
  targets have no floor beneath (a miss falls to the blast zone).
- **Thin solids:** block thickness {5: 25%, 10: 60%, 20: 10%, 30: 5%}, floor
  segments median 20 u, platforms 25-40 wide.
- **Narrow passages:** replace the 28 u `clearance` rule with per-fighter roof
  heights and alignment windows (section 2), and let 15-27 u passages sit on the
  critical route in about a quarter of stages.
- **Target placement:** about 17% of targets 50+ below spawn, about 25% with a
  side wall within 15 u, line of sight from spawn blocked for about 60%.
- **Target headroom:** `target_headroom` (20 u) came from this plan's Phase 1 and
  its docstring says the real courses never seat a target under a ceiling.
  Fox's alcove, Samus T1 and Ness T4 all sit 10 u below one. It should become a
  property of the socket that places the target, with pocket sockets declaring
  10-25 u.

## 4. Elements

Each element lists what it trains, its knobs (ranges from the survey and Fox's
measured physics: full hop 31, double jump 36, up-special rise 79, side-special
dash 80, wall jump 20 dx / 21 dy, max climb about 145), its target slots, and what
the builder lacks to make it. "Fighter-relative" knobs are drawn as a fraction of
the reach ladder L1 = full hop, L2 = L1 + double jump, L3(k) = L2 + k x up-special
rise, so one element can be easy for Fox and a commitment chain for Mario.

### 4.1 Enclosures and false proximity

#### `alcove`: hollow box entered through its floor

Trains the measured failure: the target is above and beside the approach, the
nearest standable surface is the roof (a decoy), and the way in goes under the box
and up through the mouth. Drawn at Fox's real coordinates; the keyhole variant
narrows the mouth to 15 u (Ness T4's keyhole width).

```
  158 |
  150 |                                    t
  142 |                              |==|======|==|
  134 |                              |############|
  126 |                              |##^^^^^^^|##|
  118 |                              |##|  T   |##|
  110 |                              |##|      |##|
  102 |                              |#----------#|
   94 |                              |##|  .   |##|
   86 |                              |##|      |##|
   78 |                              |^^^      |##|
   70 |                                    .   |##|
   62 |                                        |^^^
   54 |
   46 |                                  .
   38 |
   30 |                             .
   22 |                                                  |=======|
   14 |  |======================|                        |^^^^^^^^
    6 |  |######################|
   -2 |  |^^^^^^^^^^^^^^^^^^^^^^^
```
```
  146 |
  138 |                    |==|======|==|
  130 |                    |##^^^^^^^|##|
  122 |                    |##|  T   |##|
  114 |                    |##|      |##|
  106 |                    |#----------#|
   98 |                    |##|      |##|
   90 |                    |##|      |##|
   82 |                    |##=|   |==##|
   74 |                    |###|   |####|
   66 |                    |^^^^   |^^^^^
   58 |
   50 |
   42 |
   34 |
   26 |
   18 |
   10 |  |===============|
    2 |  |^^^^^^^^^^^^^^^^
   -6 |
```

- **Knobs:** interior 20-45 wide by 20-65 tall; walls 10 (5-20); mouth 15-45, at
  any offset along the floor (a keyhole when narrower than the interior); lip
  asymmetry 0-20; optional inner platform at 50-60% of the interior height; nearest
  feeding floor 40-120 below the mouth, 0-70 to the side; decoy slits 0-3 (8-24 wide,
  never in the ambiguous band near the passable width); door kind {open, timed
  (appearing segment), elevator (whole box translates)}.
- **Orientation:** the mouth can face down (this element), sideways
  (`side-door-box`, listed separately for its detour knobs) or up (a cup:
  `pit-start` without a spawn). These are orientations chosen by a knob, not
  rotations of the geometry.
- **Targets:** on the inner platform 10-25 below the ceiling; inside on the floor
  slab; above the roof (decoy that pulls the guide); outside beside a wall at the
  inner platform's height.
- **Fox:** likely solvable with the mouth at 28+ and a floor within 120 below it.
  Ganondorf and Jigglypuff are cut by a floor 110+ below or a mouth under 25.
- **Builder:** a rectilinear outline helper (a C-shaped clockwise loop already works
  in `_Builder.loop`); `free()` must treat the cavity and the entry column as holes
  instead of a solid bounding box.

#### `side-door-box`: the door faces away from the approach

```
   96 |
   88 |                |==|======================|
   80 |                |##^^^^^^^^^^^^^^^^^^^^|##|
   72 |                |##|                   |##|
   64 |                |##|                   |##|
   56 |                |##|      T            |##|
   48 |                |##|                   |^^^ .
   40 |                |##|  -----------
   32 |                |##|                        .
   24 |                |##|
   16 |                |##|                            t
    8 |         S      |##=======================|
    0 |  |=============|#########################|================|
   -8 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -16 |
```

- Trains circling an obstacle: the target is visible through the near wall and the
  door is on the far side, so the guide's gradient points into a wall.
- **Knobs:** box 56-120 wide by 56-104 tall; door 28-56 tall on the far side, 0-60
  above the outside floor; door side {far, roof}.
- **Targets:** inside (enter), just inside the door (shallow), on the roof (decoy).
- Easy for every fighter at floor level: a cheap curriculum element.

#### `hook-pocket`: a drop shaft with a side hook

```
   14 |
    6 |      S
   -2 |  |=================================|       |=================|
  -10 |  |#################################|       |#################|
  -18 |  |#################################|   .   |#################|
  -26 |  |#################################|       |#################|
  -34 |  |#################################|       |#################|
  -42 |  |#################################|   .   |#################|
  -50 |  |#################################|       |#################|
  -58 |  |#############|^^^^^^^^^^^^^^^^^^^^       |#################|
  -66 |  |#############|                           |#################|
  -74 |  |#############|                           |#################|
  -82 |  |#############|     T         .           |#################|
  -90 |  |#############|                           |#################|
  -98 |  |#############|============================#################|
 -106 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
 -114 |
```

- Trains leaving a cul-de-sac. The target is in a hook under the rim, so the guide
  prices the pocket as near and the archive fills with deep cells from which few
  macros climb back out.
- **Knobs:** shaft 28-40 wide (fighter-dependent minimum), 24-96 deep above the
  hook; hook 40-120 long, 40-48 tall; hook side; a second, empty hook as a decoy.
- **Targets:** at the hook's far end; low in the shaft; on the rim directly above
  the hook (route around the pocket).
- Fits the existing pit cutter with an undercut rectangle.

#### `overhang-nook`: a pocket under a projecting slab

```
  116 |
  108 |                                t
  100 |                |===========================|
   92 |                |###########################|
   84 |                |###########################|
   76 |                |###########################|
   68 |                |^^^^^^^^^^^^^^^^^^^^^^^^^|#|
   60 |                                          |#|
   52 |                                    T     |#|
   44 |                                          |#|
   36 |                      . |=================##|
   28 |                        |^^^^^^^^^^^^^^^^^^^^
   20 |
   12 |
    4 |                   .
   -4 |
  -12 |
  -20 |
  -28 |  |=========S=============|
  -36 |  |#######################|
  -44 |  |^^^^^^^^^^^^^^^^^^^^^^^^
```

- Trains entering low and sideways while the guide pulls toward the slab's top.
  Merges the overhang-pocket and ledge-shelf proposals (a ledge on the pocket floor
  makes it ledge-grab only).
- **Knobs:** slab 32-100 deep, 16-32 thick; pocket 28-56 tall; pocket floor
  present, absent (hit from below) or ledge-only over a void; back wall present.
- **Targets:** deep under the slab; above the slab (decoy); under the open edge.

#### `nested-shell`: concentric shells with opposed doors

```
  150 |
  142 |            |=|===============================|=|
  134 |            |#^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^|#|
  126 |            |#|                               |#|
  118 |            |#|   .             .             |#|
  110 |            |#|                               |#|
  102 |            |#|                               |#|
   94 |            |#|       |=====|   .   |=|       |#|
   86 |            |#|       |#^^^^^       |#|       |#|
   78 |            |#|       |#|           |#|       |#|
   70 |            |#|       |#|           |#|       |#|
   62 |            |#|   .   |#|   T       |#|       |#|
   54 |            |#|       |#|           |#|       |#|
   46 |            |#|       |#|===========|#^       |#|
   38 |            |#|       |^^^^^^^^^^^^^^^^       |#|
   30 |            |#|                               |#|
   22 |            |#|                               |#|
   14 |            |#|                               |#|
    6 |            |#|=|     |=======================|#^
   -2 |            |^^^^     |^^^^^^^^^^^^^^^^^^^^^^^^^^
  -10 |
  -18 |                   .
  -26 |
  -34 |
  -42 |
  -50 |         S
  -58 |  |=======================|
  -66 |  |#######################|
  -74 |  |^^^^^^^^^^^^^^^^^^^^^^^^
```

- Trains long reversals: the outer door is low left and the inner door is in the
  inner roof at the right, so the route runs away from the target for 100+ units.
- **Knobs:** 2-3 shells, corridors 28-40, doors at 90/180/270 degrees apart, outer
  128-176 square. At most one per stage; 3 shells is expected to be hard for all.

#### `reach-cell`: targets a body cannot reach

```
   62 |
   54 |                                |=============|
   46 |                                |#|^^^^^^^^^|#|
   38 |                                |#|         |#|
   30 |            |======|  |==S===|  |^^     T   |#|
   22 |            |#^^^##|  |######|  |=|         |#|
   14 |            |#|T|##^  |^^^^^^^  |#|         |#|
    6 |            |######|            |#|=========|#^
   -2 |            |^^^^^^^            |^^^^^^^^^^^^^^
  -10 |
  -18 |  |=======================|
  -26 |  |#######################|
  -34 |  |^^^^^^^^^^^^^^^^^^^^^^^^
```

- Trains standing off and attacking: a sealed cell (Roy's course has two 10x10
  voids in 30x30 blocks) and a slit box whose only opening is an 8-16 u window.
  Also the poke niche (a target 8-45 u inside a wall's face) and, with a sweeping
  target, a timed shooting gallery.
- **Knobs:** shell 4-12 thick; window 6-24, aligned with the target or offset for an
  angled shot; standoff (nearest standable point to the target) 8-90.
- **Standoff is the knob that matters:** hitboxes pass walls (section 2), so a
  target 10 u behind a thin wall is a free target, not a hidden one. Projectiles
  stop at walls, so a window is a projectile's only way in.
- Only for fighters with the needed reach; others label "unknown".

### 4.2 Vertical commitment

#### `pit-start`: spawn inside a pit or tube

```
  126 |
  118 |                             T
  110 |
  102 |                  .
   94 |  |=========|=|       |=|=========|
   86 |  |#########^^^       |^|#########|
   78 |  |#########|           |#########|
   70 |  |#########|           |#########|
   62 |  |#########|           |#########|
   54 |  |#########|           |#########|
   46 |  |#########|     .     |#########|
   38 |  |#########|           |#########|
   30 |  |#########|           |#########|
   22 |  |#########|           |#########|
   14 |  |#########|           |#########|
    6 |  |#########|     S     |#########|
   -2 |  |#########|===========|#########^
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains enclosed starts. Merges shaft-escape, cup-trap and pit-start.
- **Knobs:** rim height L1 + c x (L2 - L1 + k x rise) above the floor (Fox 40-140);
  width 28-56; inward lips 0-16 (keep the opening passable); one rim 0-32 lower (the
  real exit, invisible to the guide); ledge-flagged rims.
- **Targets:** above the rim outside; on the lip; mid-pit (breaks while climbing).
- Already the shape of the existing pit cutter, plus a spawn socket inside it.

#### `lip-climb`: a commitment climb with a late drift

```
  134 |
  126 |                                       T
  118 |                             .
  110 |
  102 |                          . |===|===========|
   94 |                            |^^^############|
   86 |                                |###########|
   78 |                                |###########|
   70 |                        .       |###########|
   62 |                                |###########|
   54 |  |=================|           |###########|
   46 |  |^^^^^^^^^^^^^^^^^^           |###########|
   38 |                                |###########|
   30 |                        .       |###########|
   22 |                                |###########|
   14 |                                |###########|
    6 |      S                         |###########|
   -2 |  |=============================|###########|==============|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains the Ganondorf-on-Yoshi pattern in generic form: jump, double jump and
  up-special at full extent, rising outside a lip and drifting back over it. Merges
  reach-tower (no lip), overhang-face and ceiling-squeeze (the canopy over the
  run-up pins the take-off point).
- **Knobs:** rim = L2 + k x rise, k in [0, 1.05] of the design fighter; lip 0-32 out;
  lips 1-2; canopy 0 or 40-67 high over the run-up; ledge flag on the rim; run-up
  0-60.
- **Targets:** 8-45 above the rim; on the up-special arc beside the lip; under the
  lip (decoy).

#### `wall-jump-well`: two faces close enough to alternate wall jumps

```
  134 |
  126 |         |=====|
  118 |         |#####|
  110 |         |#####|                    T
  102 |         |#####|            .
   94 |         |#####|         |=====|
   86 |         |#####|.        |#####|
   78 |         |#####|         |#####|
   70 |         |#####|         |#####|
   62 |         |#####|        .|#####|
   54 |         |#####|         |#####|
   46 |         |#####|    t    |#####|
   38 |         |#####|         |#####|
   30 |         |#####|.        |#####|
   22 |         |#####|         |#####|
   14 |         |#####|         |#####|
    6 |         |#####|    S    |#####|
   -2 |  |======|#####|=========|#####|============|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains walls as a resource. Merges wj-well and zigzag-shaft (shelves that force
  a switch of side).
- **Knobs:** width 28-48 (calibrate the far-wall reach by probe); rim = L2 + n x
  wall jump rise + k x rise; one face 0-80 taller; shelves 0-4, solid or
  pass-through.
- **Targets:** mid-well (broken in flight), above the lower rim, on the tall face.
- Ganondorf, Jigglypuff and Pichu have no measured wall jump: the element
  separates fighters by design.

#### `chimney-window`: a capped shaft with a side exit

```
  158 |
  150 |    |===============|
  142 |    |###############|
  134 |    |#####^^^^^^^^^^^
  126 |    |#####|
  118 |    |#####|
  110 |    |#####|         T
  102 |    |#####|    .        .
   94 |    |#####|       |=====-----------
   86 |    |#####|       |#####|
   78 |    |#####|       |#####|
   70 |    |#####|       |#####|
   62 |    |#####|   .   |#####|
   54 |    |#####|       |#####|
   46 |    |#####|       |#####|
   38 |    |#####|       |#####|
   30 |    |#####|       |#####|
   22 |    |#####|       |#####|
   14 |    |#####|       |#####|
    6 |    |#####|   S   |#####|
   -2 |  |=|#####|=======|#####|===========|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains climbing to a window under a cap, then leaving sideways: a vertical
  up-special into the cap is wasted.
- **Knobs:** rim L2 + k x rise; window 32-56; shaft 28-48; cap overhang; exit
  platform or a drop.
- **Targets:** in the window, mid-shaft, on the exit platform, on the cap (from
  outside).

#### `stairs`, `ledge-ladder` and `platform-stack`: sequences of landings

```
  142 |
  134 |                                           T
  126 |
  118 |
  110 |                                        |=====|
  102 |                                        |#####|
   94 |                                        |#####|
   86 |                                        |#####|
   78 |                                        |#####|
   70 |                                        |#####|
   62 |                       t                |#####|
   54 |                          |=====|       |#####|
   46 |                          |#####|       |#####|
   38 |                          |#####|       |#####|
   30 |                          |#####|       |#####|
   22 |              |=====|     |#####|       |#####|
   14 |              |#####|     |#####|       |#####|
    6 |      S       |#####|     |#####|       |#####|
   -2 |  |===========|#####|=====|#####|=======|#####|=======|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```
```
  146 |
  138 |        T
  130 |
  122 |  |===========|
  114 |  |^^^^^^^^^^^^
  106 |
   98 |
   90 |
   82 |
   74 |
   66 |          |===========|
   58 |          |^^^^^^^^^^^^
   50 |
   42 |                t
   34 |
   26 |
   18 |      S
   10 |  |===========|
    2 |  |^^^^^^^^^^^^
   -6 |
```
```
  174 |
  166 |                     T
  158 |
  150 |
  142 |              |=============|
  134 |              |^^^^^^^^^^^^^^
  126 |
  118 |         t
  110 |
  102 |
   94 |      ---------
   86 |
   78 |
   70 |
   62 |
   54 |
   46 |              ---------
   38 |
   30 |
   22 |
   14 |
    6 |      S
   -2 |  |=============================|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- **Stairs** (rising-stairs and step-lip): rises grow geometrically to a final
  commitment step; gaps 12-32 over ground or void; a switchback variant inside two
  walls.
- **Ledge ladder:** floating slabs over void, offset so a straight rise hits the
  slab above; pitch L2 + k x rise; recovery to a ledge rather than a landing (a
  catch needs the LEDGE flag, the fighter facing the ledge, and restores the double
  jump).
- **Platform stack:** pass-through platforms whose landings restore jumps, pitch
  L1 to L2, with an optional baffle that blocks the vertical line.
- **Targets:** on top; between steps (broken in flight); under the first overhang
  (a downward detour).

### 4.3 Corridors, walls and gaps

#### `low-corridor`

```
   54 |
   46 |         |==================================|
   38 |         |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
   30 |                                                t
   22 |
   14 |                          |===|     T
    6 |    S                     |###|
   -2 |  |=======================|###|=====================|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains moving under a roof where a full hop bonks: short hops, dashes and
  run-off-and-land. Survey: 15% of real floor tops have 30 u or less of headroom.
- **Knobs:** roof 6-56 above the floor, against each fighter's running and
  hopping roof heights (section 2); length 48-200; lips
  0-3 of 4-18; open ends both or one.
- **Targets:** inside (ground attacks), beyond the far mouth, on the roof.

#### `serpentine`: stacked lanes with alternating gaps

```
  166 |
  158 |  |=================================================|
  150 |  |#^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^|#^
  142 |  |#|                                             |#|
  134 |  |#|                                             |#|
  126 |  |#|                                       T     |#|
  118 |  |#|                                             |#|
  110 |  |#|   .   |=====================================|#|
  102 |  |#|       |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^|#|
   94 |  |#|                                             |#|
   86 |  |#|                                             |#|
   78 |  |#|                                             |#|
   70 |  |#|   .                 t                       |#|
   62 |  |#|                                         .   |#|
   54 |  |#======================================|       |#|
   46 |  |#^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^       |#|
   38 |  |#|                                             |#|
   30 |  |#|                                             |#|
   22 |  |#|                                         .   |#|
   14 |  |#|                                             |#|
    6 |  |#|   S                                         |#|
   -2 |  |#|=============================================|#^
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains committing to a route whose first leg runs away from the target.
- **Knobs:** lanes 2-4, 36-64 tall; gaps 28-40 alternating sides (or the same side:
  a ladder); dividers solid or pass-through (pass-through makes the guide right).

#### `divider-wall`: close in distance, far in path

```
  146 |
  138 |                              |==|
  130 |                              |##|
  122 |                              |##|
  114 |                              |##|
  106 |                              |##|
   98 |                              |##|
   90 |                              |##|
   82 |                              |##|
   74 |                              |##|
   66 |                              |##|
   58 |                              |##|          |=|
   50 |                              |^^^          |#|
   42 |                                            |#|
   34 |                                .           |#|
   26 |                                            |#|
   18 |                              |==|   T      |#|
   10 |                S             |##|          |#|
    2 |  |===========================|##|==========|#|===============|
   -6 |  |###########################################################|
  -14 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
```
```
  126 |
  118 |                              |==|
  110 |                              |##|
  102 |                              |##|
   94 |                              |##|
   86 |                              |##|
   78 |                              |##|
   70 |                              |##|
   62 |                              |##|
   54 |                              |##|
   46 |                              |##|
   38 |                              |##|
   30 |                              |##|
   22 |                              |##|     T
   14 |                              |##|
    6 |                S             |##|
   -2 |  |=======================|   |##|   |========================|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^   |##|   |^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |                              |##|
  -26 |                              |##|
  -34 |                            . |##| .
  -42 |                              |^^^
  -50 |
  -58 |                                .
  -66 |
  -74 |
  -82 |                          |==========|
  -90 |                          |^^^^^^^^^^^
  -98 |
```

- Trains the false-proximity case in its simplest form. Merges wall-detour and
  gate-wall: one wall with a route knob {over, gate, under through a pit, around}.
- **Knobs:** wall 5-16 thick, 24-140 tall; gate 28-48 tall at 0-40 above the floor
  (a slit under the passable width becomes a `reach-cell`); path/straight-line
  ratio 1.5-6 measured by the generator's flood fill; target 8-30 behind the wall.
- **Targets:** behind the wall near its face (the guide's local minimum); over the
  top.

#### `void-gap`: open space to cross

```
   70 |
   62 |                                  T
   54 |
   46 |
   38 |                             |======|
   30 |                             |^^^^^^^  .
   22 |                          .                             t
   14 |
    6 |            S
   -2 |  |===================|                       |===================|
  -10 |  |###################|                       |###################|
  -18 |  |^^^^^^^^^^^^^^^^^^^^                       |^^^^^^^^^^^^^^^^^^^^
  -26 |
```

- Trains committing over a fall: island gaps tuned to drift plus side-special,
  and a target hanging over the void (hit it and come back).
- **Knobs:** gap 40-200 (Fox about 70 with one jump, about 190 with everything);
  height difference -60..+40; island width 24-120; bottom {void, a cup with a floor,
  a burning floor}; far edge ledge-flagged.
- **Targets:** on the far island; over the gap 10-55 above the rims.
- Needs the void change in section 3.

#### `drop-chamber`: through a pass-through roof, out a side slot

```
   78 |
   70 |                S
   62 |            -------------------
   54 |            |=|             |=|
   46 |            |#|             |#|
   38 |            |#|             |#|
   30 |            |#|             |^^
   22 |            |#|     T
   14 |            |#|
    6 |            |#|                     t
   -2 |  |=========|#|===============================|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains discovering that the exit is not back up. Height decides whether the roof
  is one-way (a chamber taller than the fighter's climb).
- **Knobs:** chamber 40-120 tall, 44-120 wide; exit slot 28-40 at the floor, on
  the far or near side, or none (then it is a `pit-start` entered from above).

#### `ramp-dome`: slopes (blocked on the slope work)

```
   86 |
   78 |                             T                                                 /====|
   70 |                                                                    \         /#####|
   62 |                                                    t               \\      //######|
   54 |                        ==========|                                 |#\    //#######|
   46 |                    ////##########|                                 |##\\ /#########|
   38 |                /////#############|                                 |###\ ^^^^^^^^^^^
   30 |             ////#################|                                 |####\\
   22 |          ///#####################|             //====\\\           |#####\\
   14 |      ////########################|          ///#########\\\        |#######\
    6 |  //S//###########################|       ///###############\\\     |#######\\\
   -2 |  |###############################|       |###################|     ^^^^^^^^^^^
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^       |^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Ramps (6-30 degrees, 30-100 long: Donkey Kong's, Peach's), stepped domes (Zelda's
  56-degree arches, Pichu's 45-degree step blocks) and steep chutes between parallel
  sloped walls 17-20 apart (Kirby's).
- **Knobs:** angle drawn from the survey's histogram (median 45, quartiles 27 and 56);
  length 11-40, tail to 100.
- **Builder:** line kinds by angle, polygon placement and targets above slopes
  are in `virtual_stage.py` (`SLOPED`); the element itself is not built.

### 4.4 Moving geometry and hazards

All timing elements need three small builder options first: a `phase` offset, an
`open_fraction` for appearing parts, and `eased` motion (dwell at the ends) for
movers. Every period in a stage must divide its longest one: `geometry()` loops the
object at the longest period, so a shorter loop freezes at its end pose for the rest
of each cycle (true of today's generator too).

#### `carrier`: elevator, shuttle and ferry

```
  158 |
  150 |            |=============|
  142 |            |#^^^^^^^^^^^^^
  134 |            |#|
  126 |            |#|                   T
  118 |            |#|
  110 |            |#|       .
  102 |            |#|         |=|============|
   94 |            |#|++++++++ |#^^^^^^^^^^^^^^
   86 |            |#|         |#|
   78 |            |#|         |#|
   70 |            |#|         |#|
   62 |            |#|   .     |#|
   54 |            |#|         |#|
   46 |            |#|         |#|
   38 |            |^^         |#|
   30 |                        |#|
   22 |                        |#|
   14 |               -------- |#|
    6 |      S                 |#|
   -2 |  |===========|=========##|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Trains waiting and committing to a ride: board at the low pose, ride, step off
  at the right moment. A horizontal travel is a shuttle across a chasm too wide to
  jump; a carrier with no far ledge is a ferry to a target over open air.
- **Knobs:** travel 56-176; period 200-600 (lift speed 0.4-1.3 u/frame); shelf
  0-56 above the high pose; width 20-48; eased ends.
- **Guide:** at the neutral sample the lift is low and the shelf looks unreachable,
  so the guide never prices "wait here".

#### `stepping-stones`: appearing platforms in a phase wave

```
   36 |
   28 |                                                                  T
   20 |                                              -------
   12 |
    4 |  |===S=====|   :::::::   :::::::   -------             ::::: |=========|
   -4 |  |#########|                                                 |#########|
  -12 |  |#########|                                                 |#########|
  -20 |  |^^^^^^^^^^                                                 |^^^^^^^^^^
  -28 |
```

- **Knobs:** 3-8 stones 16-32 wide, gaps 24-72, period 160-360, visible fraction
  0.4-0.7, phase step per stone (a wave with or against the direction of travel).
  Solvable when each consecutive pair overlaps by about 60 frames.

#### `timed-gate`: a door, curtain or piston across a corridor

```
   54 |
   46 |    |======================================================|
   38 |    |^^^^^^^^^^^^^^^^^^^^^^^^:^:^^^^^^^^^^^^*#*^^^^^^^^^^^^^
   30 |                             :::            *#*
   22 |                             :::            *#*
   14 |                             :::            *#*       T
    6 |      S                      :::            *#*
   -2 |  |==========================:=:============*#*============|
  -10 |  |^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  -18 |
```

- Merges the timed door (an appearing block), the fire curtain (a burning one) and
  the piston (a moving block closing the corridor).
- **Knobs:** period 120-480, open fraction 0.35-0.65, door 4-12 thick, corridor
  28-44 tall, 1-3 doors with phase offsets; hazard flag.
- **Builder:** an appearing *block* (today only platforms appear). A solid that
  appears on the fighter ejects it harmlessly, and a descending block passes
  through a standing fighter, so a piston blocks only airborne or sideways
  movement.

#### `burner-launch`: a hazard as a launcher

```
  206 |
  198 |                                  T
  190 |
  182 |                          |===============|
  174 |                          |^^^^^^^^^^^^^^^^
  166 |
  158 |
  150 |
  142 |                      .
  134 |
  126 |
  118 |
  110 |
  102 |
   94 |
   86 |
   78 |
   70 |
   62 |                  .
   54 |
   46 |
   38 |
   30 |
   22 |
   14 |
    6 |      S
   -2 |  |=========|=|       |=|=================|
  -10 |  |^^^^^^^^^|#|       |#^^^^^^^^^^^^^^^^^^^
  -18 |            |#|   .   |#|
  -26 |            |#|       |#|
  -34 |            |#|       |#|
  -42 |            |#|       |#|
  -50 |            |#********|#|
  -58 |            |^*********^^
  -66 |
```

- Trains using damage as movement (a real route used repeated hazard hits to
  launch upward). The shelf sits above the fighter's own climb.
- **Knobs:** launch angle 55-100 degrees; hits needed 1-3; shelf 100-220 above the
  pit lip. Needs angled hazard records (`record()` keyed by kind, angle and damage,
  within the 8-record cap). One 10% hit launches 34-113 u depending on the
  fighter. The most speculative element: build last.

## 5. Composition

- **Pieces, ports and sockets.** Each element is a spec with knobs, a bounding box,
  ports (openings with a direction and width), target sockets (position, the
  region the fighter must stand in to break it, standoff, reach class, headroom)
  and spawn sockets. The generator places pieces first, then the legacy
  primitives fill around them, then movers (their vertices follow the static
  joint's), then free targets fill the remaining slots of ten. Built so far
  (`PIECES`): each piece claims its bounding box, its surviving target sockets
  take the first slots, and one of its spawn sockets may become the spawn. Ports,
  standoff regions and reach classes are not in the specs yet.
- **Transforms: mirror, any rotation, per-axis scale.**
  [`stage_elements.py`](native/stage_elements.py) keeps each element as data in its
  local frame (boxes that merge into outlines, sloped polygons, platforms, sockets,
  coordinates as arithmetic over knobs) and translates a transformed element into
  canonical geometry: the outline turns, and every edge takes the kind its new
  direction implies under the engine's 60-degree rule, so a rotated alcove is a
  valid stage whose floors may now be walls. What rotation breaks is handled
  explicitly: a pass-through platform tilted past a floor's angle is dropped (as
  a thin solid it would be a wall, and a shelf that was a way through would
  become a dead end), a target socket must still sit in free space and a spawn
  socket over a floor, and each change is noted. Knobs keep their physical meaning
  only at the element's own orientation (a "rim height" rotated 90 degrees is a
  reach), so `Geometry.pieces` records the transform beside the knobs.
- **Connectivity.** After each placement, a coarse flood fill from the spawn under
  an optimistic Fox envelope (jump, double jump, up-special, drift, wall jump;
  moving parts present at every phase) must reach every required socket. It is
  necessary, not sufficient: the oracle still decides solvability. The same fill
  with each fighter's table yields per-fighter reachability labels for free.
  Built as a per-stage label rather than a placement filter:
  [`reachability.py`](native/reachability.py) (optimistic, Fox only, static
  phases), validated against the oracle-labelled datasets (every broken target
  reachable). On the first `PIECES` smoke run it ruled out almost nothing that
  the oracle missed: unsolved stages there are hard, not unreachable.
- **Control.** A sub-stream per piece (seeded from the stage's stream, so a piece
  that needs more attempts does not shift the next), up to three pieces, 30%
  piece-free stages so the distribution the policy already wins on stays in the
  mix, and a legacy `generate()` that stays byte-identical when the library is
  off: all built. Not built: a difficulty quantile per piece so its knobs co-vary
  (knobs are uniform now), and a stage difficulty budget.

## 6. Evaluation hooks and leakage

- **Per-stage metadata:** pieces, knobs, transform, raw physical requirements,
  analytic difficulty, skill tags, the piece that owns each target, per-fighter
  reachability. Training can then replay by (piece type, difficulty bin) and
  report success per piece type.
- **Held-out slices:** seed hold-out; knob-band hold-out (an interval of one knob
  never trained); combination hold-out (piece pairs that never co-occur); and
  leave-one-piece-type-out, which stands in for "a real course contains something
  the generator never made".
- **Leakage guard:** freeze a generator version before each suite W run and log
  every run against the held-out courses; never choose between generator versions
  by their W scores. Every piece records its provenance (a seen course or physics).
  Fit knob ranges to the seen courses' distributions, not to one course's values.

## 7. Builder work, in order

1. Engine probes: done (section 2).
2. Rectilinear outline helper with holes; cavities and keep-clear boxes in `free()`;
   target and spawn sockets; mirror-x; per-stage metadata.
3. Global changes from section 3 (voids, thin solids, narrow passages, target
   headroom per socket).
4. **Sloped lines:** done for the builder (`line_kind`, polygon placement, hills
   and sloped blocks in `SLOPED`); `ramp-dome` remains.
5. Timing options (`phase`, `open_fraction`, `eased`), the appearing block, the
   master-period rule.
6. Angled hazard records.

Suggested first pieces once 1-3 land: `alcove` (the measured failure), `divider-wall`
(false proximity in its simplest form), `pit-start` (enclosed starts, existing pit
machinery) and `lip-climb` (the commitment chain). Then `hook-pocket`,
`overhang-nook`, `low-corridor` and `carrier`.
