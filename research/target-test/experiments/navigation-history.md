# Navigation search history

Dated evidence log for the route search, moved verbatim from
[navigation-search.md](../navigation-search.md), which holds the current state, the
mechanism verdicts and the next work. Entries record settings, seeds, build identities
and run locations at the time they were written; later entries supersede earlier
conclusions (for example the first "Objective and current status" section predates the
budget sweep that solved every benchmark puzzle). Cite this file for evidence, not for
current behavior.

## Geometry-aware route discovery (as of 2026-10-18)

Status and findings from the 2026-10-13 experiments. The [native plan](../native-plan.md)
governs scope and validation; [native/README.md](../native/README.md) documents flags,
commands and artifacts. Linked reports retain settings, seeds, source/build
identities, trial results and validation records.

## Objective and current status

Discover routes for any supported fighter on any of the 25 normal courses,
including mismatch pairings. Derive movement capabilities from native state,
attributes or simulation, and navigation opportunities from collision geometry
or observed trajectories. Do not supply pairing-specific waypoints, jump heights,
tuned sequences or human continuation inputs to clean-start discovery.

The diagnostic milestone is repeatable Fox alcove entry and target acquisition
from varied reachable starts, including spawn. The spawn wall is a second movement
problem; unchanged search logic must also transfer to other fighters and courses.
Single successes exist, including a capture-matched clean-start Fox entry, but
**reliable discovery remains unresolved**. The latest whole-course pilots did not
complete. An earlier capture-matched 12.41 completion remains recorded in the
[route-search roadmap](../native-plan.md#route-search-runner).

The strongest findings are:

- Execution budgets were dropping conditional follow-ups; this is fixed.
- Movement vocabulary alone is insufficient. Search can find jump/jump/dodge
  entries from a useful launch, but often allocates little work to such setups.
- More retained states or more revisits do not consistently improve discovery.
- Grounded-window refinement can shorten discovered routes, provided the entire
  continuation is replayed. Similar endpoints do not establish equivalent states.

All navigation switches remain experimental and disabled by default. Native
routes are predictions until matched against Dolphin; optimized/sanitized agreement
checks native consistency, not game accuracy.

## Implemented mechanisms

After the [pruning benchmark](#pruning-benchmark-2026-10-14) the search runs
with four mechanisms by default, each with a `--no-*` switch for ablations:

| Mechanism | Purpose and boundary |
|---|---|
| Bounded `Program(steps, limit)` | Budget actual elapsed ticks, preserving actions after early condition matches. A timed-out prerequisite aborts bounded programs; plain step sequences retain continue-on-timeout behavior. |
| Movement options (`navigation.py`) | Half the non-strike proposals: sustained running jumps, double jumps, wall-jump chains and upward dodges; a broad batch, then refinement of its best families from the same snapshot. Movement programs default to 120 ticks, ordinary macros to 48. |
| Approach pool | Protect up to 256 intermediate arrivals across contact, momentum and movement-resource contexts near the next target; about a third of the ordinary selections. Intermediate states enter the main archive only for target progress. |
| Launch pool | Reserve a third of each round's picks for grounded setups across sampled surfaces and position/speed alternatives, without ranking by target distance. Cap 256 states, 32 per surface context. |
| Learned guide | LRTA\* raises on the Dijkstra field where a round's expansions make no headway, plus region pick weights scaled by yield. Necessary for reliable alcove entry; works on the thin legacy raster, not on a conservative one. |
| `--shortcut-passes N` | After successful discovery, search shorter grounded windows and replay their preserved suffixes. Protect supplied prefixes, preserve target order and cold-verify accepted edits. Refinement has a separate budget. |

Removed after measuring no gain (their experiments remain recorded below): the
composable movement grammar, ground travel options, persistent maneuver elites,
leased and surface-diverse launch refinements, broad checkpoint retention in the
main archive, the velocity bin key and the wall-aware guide.

Selected states always retain executable input prefixes. Pool snapshots share
the global snapshot budget; replacement and eviction release ownership. Geometry
associations are advisory, especially on moving stages. The runner decides actual
action availability and execution; reports count executed techniques separately
from proposed inputs.

## Earlier experiments: findings and evidence

These diagnostic samples use too few seeds to establish reliability or justify
changing defaults. First-solution quality and discovery cost are separate outcomes.

| Experiment | Result and implication | Evidence |
|---|---|---|
| Budget repair and movement options | Recorded-prefix Fox alcove: budget-only seed 11 failed; options solved seeds 11/13 in 174/196 ticks, while seed 12 failed. Both clean-start trials failed. Options expose useful movement but do not reliably discover its setup. | `local/search/puzzles/nav-{budget,options}-*`; `build/nav-options-02/alcove-comparison.json` |
| Intermediate arrivals | One-seed comparison: Fox remained unsolved; Bowser/Pichu lost its solve; Pichu/Luigi improved its actual target break from 222 to 156 ticks. Indiscriminate retention has mixed benefits and can lower throughput. | `local/search/puzzles/nav-checkpoints-{off,on}-{fox,transfer}-s12/`; `build/nav-checkpoints-01{,-san}/` |
| Bounded approach pool | Both modes solved all six mismatch trials; the pool used fewer branches in all six, but shortened only two first routes. Neither Fox seed solved. | [approaches report](navigation-approaches-v1.json) |
| Wall-aware geometry | Corrected a demonstrated through-wall fallback: outer-wall approaches priced about 141–144 units instead of 30. Existing mismatch route lengths improved in five of six trials, but discovery work was mixed and Fox remained unsolved. Mario physically entered; Pichu often acquired the target remotely with Thunder. Track acquisition separately from entry. | [wall-guide report](navigation-wall-guide-v1.json) |
| Composable continuations | Spawn solves, legacy → composable: Fox 0/3 → 0/3; Mario 1/3 → 0/3; both Pichu-course transfers 2/2 → 2/2. Fewer prerequisite timeouts and more executed techniques did not establish better discovery. | [composable report](navigation-composable-v1.json) |

The supplied-launch diagnostic is particularly useful: both grammars solved both
Fox seeds from the recorded launch, and the legacy grammar found a jump/jump/air-dodge
entry. A family-only probe also found an entry without specials or wall jumps,
landing 77 ticks after that launch. Neither is clean-start evidence. In the six
spawn trials, 37 retained main-archive cells near the diagnostic launch region
received only one selection in total. This suggests an allocation problem without
proving those states equivalent to the supplied launch. Diagnostic coordinates
and witness inputs must not become search parameters.

### Capture-qualified intervals and native fixes

Each interval below matches in optimized and sanitized builds and has a registered
ratchet floor. None is a full-course completion.

| Case | Evidence | Floor (scene ticks) |
|---|---|---:|
| `fox-fox-nav-alcove-01` | 442 recorded-prefix ticks plus 174 searched ticks | 616 |
| `pichu-pichu-on-fox-nav-cal-01` | Neutral mismatch calibration | 240 |
| `mario-mario-on-fox-nav-cal-01` | Neutral mismatch calibration | 240 |
| `pichu-fox-wall-guide-entry-01` | Clean-start physical entry using up special | 659 |
| `mario-fox-wall-guide-entry-01` | Clean-start jump/wall-jump/air-dodge entry | 708 |
| `fox-fox-launch-pool-alcove-01` | Clean-start entry without Fire Fox | 523 |

Search also exposed two native boundary errors, now fixed with exact reproducers:

- Mario cape retirement must cancel pending item effects with the original queue
  clear, without spawning effects or consuming particle RNG. See
  `item-effects regression`.
- Bottom death can begin while grounded on a moving floor. The harness now admits
  the original transition without forcing an airborne state. See
  `ground-death regression`.
- Death while holding an item (2026-10-17, Peach on Ganondorf's course falling
  out with a pulled turnip): the death cleanup guard rejected any held item,
  although the original release path was already linked. It now takes that
  path; the frozen pre-fix build rejects the exact state. See
  `item-death regression`.
- Background flash on a heavy hit (2026-10-17, Fox at 20% hit by his course's
  pit hazard during an up smash): the damage entry requests a display-only
  colour overlay through an unresolved scene service, which trapped. It is now
  answered with nothing; the hit's own damage, state and RNG are unchanged and
  the frozen build traps at the exact tick. See
  `background-flash regression`.
- Dying with a pulled bomb, or after a self-inflicted bomb hit (2026-10-17,
  Young Link on his own course): the player item-stat service the release path
  calls was an unresolved trap, the cleanup guard rejected a last attacker or
  damage source that is the fighter itself, and the death bonus stub rejected
  the same, although the original early-returns for a self-credited KO and
  only reaches the HUD stock-loss trigger. All three now take the original
  paths; the frozen build rejects both exact states. See
  `self-bomb death regression`.
- Striking one's own article (2026-10-17, Link's up special hitting his held
  bomb on Young Link's course, the hand detonation): the collision observation
  rejected any damaged item that was not a target, flipper or stage object. The
  fighter's own articles are now observed like the others, with no target slot;
  the frozen build rejects the exact hit. See
  `article-hit regression`.
- Yoshi's up-air landing against a wall (2026-10-17, Yoshi on his own course,
  `yoshi-yoshi-on-yoshi-whole-smoke-01`, tick 1087): the position differed by
  a few thousandths because the ECB width differed, not the physics. The
  original binds a figatree's `type` bit to `JOBJ_CLASSICAL_SCALE` on every
  joint it animates (`lbAnim_8001E6D8`), and Yoshi's five aerials and their
  landings are the only type-0 motions among the registered fighters; the
  native typed every runtime figatree as 1. `LandingAirHi` squashes joint 3
  (scale 1.013/0.977 at the first fractional frame), and under the original
  non-classical scale that squash reaches the ECB bones differently, which
  the wall push turns into the x difference. The native now keeps the tree's
  own type; no separate reproducer, since the full route pins the exact
  values and now matches Dolphin through completion (floor 1406).

Preserve original error-bearing trials and their executables; do not silently
substitute repaired outcomes. Native stops contribute no candidate states and
must be reported separately from simulated deaths. The launch report records
43 retained reference cases matching across both corrected builds.

## Grounded launch allocation and travel experiment (2026-10-13)

Protected launch exploration, persistence and ground travel together discovered
the capture-qualified Fox route: alcove landing at scene tick 507, target 6 first
at 523, using jumps, wall jumps and air dodges without Fire Fox. It spent 1,792,207
simulated branch ticks. Only one of two Fox seeds solved; Mario also remained
one of two, and both Pichu-course pairings solved with longer first routes than
baseline. This establishes feasibility, not repeatability or an overall gain.

Persistence was underused: Fox reused elites in only six batches per seed, despite
205/230 protected launch selections. The initial ablation lacked ground-only and
launch-plus-ground controls, so it could not establish which mechanisms were
necessary. Settings, original native stops, repaired transfer reruns and validation
are in [the launch report](navigation-launch-v1.json); the four
spawn-only puzzles are in [the launch suite](../native/puzzles/navigation-launch-v1.json).

## Ground travel isolation, refinement budgets and shortcut windows (2026-10-13)

The follow-up isolated ground travel, launch pooling, persistent elites and three
leased revisits. All 32 trials used the corrected build, seeds 12/13, 15 workers,
64 branches, legacy movement grammar, wall-aware guidance and the approach pool.
They started from spawn, required target 6 first and stopped at first success or
two million simulated branch ticks, with a three-minute backstop.

Entries give first target-break scene ticks for seeds **12 / 13**; a dash means
no solution within budget.

| Pairing | Ground travel | + launch pool | + persistent elites | + three leased revisits |
|---|---:|---:|---:|---:|
| Fox / Fox | — / — | — / 493 | 523 / — | — / 456 |
| Mario / Fox | — / — | — / — | — / 568 | — / — |
| Bowser / Pichu | 235 / 291 | 219 / 231 | 219 / 231 | 230 / 309 |
| Fox / Pichu | 150 / 150 | 217 / 354 | 217 / 354 | 186 / 340 |

Persistence is not necessary for the observed Fox entry: launch pooling plus
ground travel found the simpler jump/jump/air-dodge sequence. Leases found a faster
instance, but still solved only one Fox seed and lost Mario's success. More elite
reuse did not establish a reliability gain. Twelve of sixteen retained Fox leases
in the failed seed-12 run were on the spawn floor, suggesting redundant admission;
this final-pool audit is not a lifetime selection census.

The separate grounded-window prototype shortened the captured Mario route through
three verified passes: **708 → 571 → 547 → 523** scene ticks. An endpoint closer
in position/velocity/facing than the winning replacement still failed the suffix,
demonstrating why endpoint similarity cannot validate composition. Fox's earlier
523-tick discovery shortened to 496; tested Pichu-stage routes and a recorded Fox
completion did not improve under their proposal budgets.

All trials had zero native stops; successful routes agreed in optimized/sanitized
cold replay. The eight combined controls reproduced the preceding experiment.
Shortcut results are native predictions, with no new Dolphin capture. Full trials,
work accounting and validation are in
[the refinement report](navigation-refinement-v1.json).

## Automatic window refinement and surface admission (2026-10-13)

`--shortcut-passes` now connects grounded-window refinement to successful discovery
after releasing search snapshots. Each pass retraces the changed route and accepts
only earlier success with the preserved target order and replayed continuation.
The prototype proposes ground travel; arbitrary aerial transfers and borrowed
branch segments remain unimplemented.

### Paired interval results

The leased and diverse-admission arms used the same four spawn puzzles, seeds
12/13, two-million branch-tick cap, three-minute backstop, 15 workers, 64 branches,
three leased revisits and three shortcut passes. Only admission differed. Neither
arm received route inputs; target 6 had to break first. Entries are raw discovery
tick → refined tick.

| Pairing | Leased, seed 12 | Leased, seed 13 | Diverse, seed 12 | Diverse, seed 13 |
|---|---:|---:|---:|---:|
| Fox / Fox | — | 456 → 416 | — | — |
| Mario / Fox | — | — | — | — |
| Bowser / Pichu | 230 → 230 | 309 → 309 | 223 → 223 | 290 → 290 |
| Fox / Pichu | 186 → 186 | 340 → 340 | 191 → 191 | 340 → 340 |

The leased arm exactly reproduced all eight prior discovery trials. Refinement
saved 40 ticks (8.8%) on its Fox route, costing 252,131 additional observed native
ticks including replay. The other eight successful discoveries did not improve.
Diverse admission enforced its quotas but lost the Fox success; both Mario seeds
still failed. Keep admission and refinement independent: meeting an occupancy
bound is not evidence of better continuation selection.

All 16 trials had zero native stops. Discovery spent 17,578,509 branch ticks;
refinement added 497,423 observed ticks. These exclude some setup/process overhead.

### Whole-course pilots

One clean-start seed-13 trial per pairing used diverse admission, the same refinement settings,
a ten-million branch-tick cap and ten-minute backstop, with no prescribed target
order. Both hit wall time before the work cap:

| Pairing | Targets reached | Branch ticks | Rounds | Archive cells | Earliest frontier scene tick |
|---|---:|---:|---:|---:|---:|
| Fox / Fox | 8/10 | 8,343,594 | 228 | 34,877 | 1438 |
| Mario / Fox | 3/10 | 6,333,999 | 178 | 13,443 | 282 |

Fox's saved frontier lacks targets 0 and 6; no retained branch broke target 6.
Mario broke only targets 1, 2 and 5 anywhere in its archive. Fox's rounds 51–100
took roughly twice as long as its first 50, warranting profiling as archives grow.
Neither pilot has a matched admission control or establishes that ten million
ticks suffice. No refinement ran because neither completed.

All nine successful interval discoveries and both frontiers agreed in cold replay
across native builds; search, puzzle, shortcut and pipeline regressions passed.
These routes remain native predictions. Protocols, identities, exact controls,
artifacts and validation are in
[the pipeline report](navigation-pipeline-v1.json).

## Pruning benchmark (2026-10-14)

Every switch above was measured on one protocol: the four spawn puzzles of
[the launch suite](../native/puzzles/navigation-launch-v1.json) (target 6 first, no
supplied inputs), seeds 11–18, 15 workers, 64 branches, a two-million branch-tick
cap with a three-minute backstop, build `build/prune-01`. Entries are solves out of
eight seeds, with the median first-break scene tick of the solved seeds. Runs are
under `local/search/puzzles/prune-<arm>-s<seed>/`; the driver scripts and tables are
under `local/search/prune/`.

| Arm | Switches | Fox/Fox | Mario/Fox | Bowser/Pichu | Fox/Pichu |
|---|---|---:|---:|---:|---:|
| base | none | 0/8 | 0/8 | 4/8 (241) | 8/8 (188) |
| wall | wall-aware guide | 0/8 | 0/8 | 2/8 (222) | 8/8 (198) |
| move | wall + movement options + ground options | 0/8 | 0/8 | 5/8 (211) | 8/8 (204) |
| pool | move + launch pool + approach pool | 2/8 (473) | 1/8 (553) | 8/8 (222) | 8/8 (228) |
| leased | pool + three leased revisits (persistent elites) | 2/8 (527) | 0/8 | 8/8 (233) | 8/8 (196) |
| pool − wall | | 3/8 (528) | 0/8 | 8/8 (223) | 8/8 (219) |
| pool − approach pool | | 0/8 | 0/8 | 8/8 (267) | 8/8 (308) |
| pool − launch pool | | 0/8 | 1/8 (590) | 8/8 (232) | 8/8 (152) |
| pool − ground options | | 3/8 (403) | 2/8 (541) | 8/8 (236) | 8/8 (184) |
| pool − movement options | | 0/8 | 0/8 | 8/8 (251) | 8/8 (217) |
| pool + checkpoints | | 1/8 (523) | 1/8 (469) | 8/8 (219) | 8/8 (170) |
| pool + composable movement | | 0/8 | 0/8 | 8/8 (232) | 8/8 (205) |
| pool + learn guide | | 1/8 (489) | 3/8 (491) | 8/8 (232) | 8/8 (191) |
| pool + velocity key | | 1/8 (436) | 2/8 (471) | 8/8 (233) | 8/8 (242) |
| **core** | movement options + launch pool + approach pool | 3/8 (421) | 2/8 (576) | 8/8 (231) | 8/8 (203) |
| **core + learn guide** | | **7/8 (482)** | 1/8 (480) | 8/8 (247) | 8/8 (247) |

Core and core + learn guide were replicated on seeds 19–26: Fox/Fox 3/16 against
12/16 (Fisher exact p ≈ 0.003), Mario/Fox 4/16 against 3/16, both Pichu-course
pairings 16/16 under both. The fastest clean-start alcove entry is core, seed 15,
at scene tick 362. Every solving route cold-replayed to its goal; no trial had a
native stop.

What the table establishes:

- Movement options, the launch pool and the approach pool are each necessary for
  any clean-start Fox alcove entry; removing any one returns Fox/Fox to 0/8.
- The learned guide correction (LRTA\* raises on the legacy Dijkstra field) turns the
  alcove from an occasional solve into a reliable one, and only on the legacy field:
  on the wall-aware field, which is already conservative at the outer walls, the same
  raises push exploration away from the approach zone (1/8). Its cost is longer first
  routes on open courses (Fox/Pichu median 230 against 182 ticks).
- The wall-aware guide, ground options, persistent elites, leased and diverse
  refinements, checkpoints, the composable grammar and the velocity key give no
  measurable gain on any pairing at this budget; the wall-aware guide and ground
  options cost wall clock or proposals for nothing.
- Mario on Fox's course is unsolved by everything (at most 4/16); it is the open
  problem for the next mechanism, not a tuning target.

`Archive.next_target` now memoises its answer on the cell until a learned
correction changes, because selection asked it of every live cell every round;
profiling the driver showed about a third of its wall time there, growing with
the archive. Results are unchanged (two trials reproduced exactly) and trials run
about 20% faster at these archive sizes.

## Mario/Fox budget sweep (2026-10-17)

The pruning benchmark's one unsolved pairing was re-run at larger budgets to
decide whether it needs a new mechanism or more work. Same puzzle (Mario on
Fox's course from spawn, target 6 first), same seeds 11–18, 15 workers, 64
branches, build `build/capture-01`; the two-million rows are the pruning runs.
Wall backstops (15 and 60 minutes) never bound. Runs are under
`local/search/puzzles/sweep-<arm>-<cap>-s<seed>/`; the driver and the paired
summary (`sweep_summary.py`, an exact two-sided sign test over the seeds that
solve under one arm only) are under `local/search/sweep/`.

| Arm | Cap | Solved | Median break tick | Mean branch ticks used | Mean seconds |
|---|---:|---:|---:|---:|---:|
| default | 2M | 1/8 | 480 | 1.9M | 25 |
| `--no-learn-guide` | 2M | 2/8 | 576 | 1.9M | 25 |
| default | 10M | 7/8 | 529 | 5.2M | 78 |
| `--no-learn-guide` | 10M | 8/8 | 576 | 3.2M | 44 |
| default | 50M | 8/8 | 532 | 5.5M | 85 |
| `--no-learn-guide` | 50M | 8/8 | 576 | 3.2M | 45 |

Paired by seed, raising the cap from two to ten million gains six seeds and
loses none under both arms (sign p = 0.031); fifty million adds only the default
arm's last seed (18, break at tick 891 after 12.9 million ticks). The two arms
are indistinguishable on solves at ten million (one discordant seed) and
identical at fifty. Every solving route cold-replayed to its break; no trial had
a native stop.

What this establishes: Mario on Fox's course was a budget artefact, not a
missing mechanism. The default mechanisms find the alcove on every seed within
about 13 million branch ticks, under four minutes of wall clock. The learned
guide's trade is the one seen on the open courses at two million: on this
pairing it spends about 60% more ticks to solve and finds first routes about 45
ticks shorter. Neither arm's first route approaches the whole-course search's
own result on this pairing (alcove platform reached in 779 ticks on the graph,
the refined captured route breaks target 6 last at tick 1697), so first-break
tick on an ordered puzzle remains a reliability measure, not a quality one.

## Benchmark widening: Ganondorf's and Marth's courses (2026-10-17)

The benchmark had one course and two mismatch pairings on a second. Eight
pairings were added on the two courses the user named for variance: Ganondorf's
(hazards, moving targets) and Marth's (complex geometry, four flippers), each
with Peach, Samus, Jigglypuff and the course's own fighter. Each pairing's start
is a neutral calibration captured through the queue
(`<fighter>-on-<course>-cal-01`, all eight matched through tick 240 and are
registered ratchet cases). Nothing was authored per pairing.

**Smoke runs** (one whole-course search from spawn per pairing, seed 11, 15
workers, ten minutes, first solution; `local/search/widen/smoke-*`). Every
pairing completed the course; the human recordings are 6.15 s for Ganondorf and
15.65 s for Marth on their own courses.

| Pairing | First solution | Found after | Branch ticks | Native stops |
|---|---:|---:|---:|---:|
| Samus / Ganondorf | 7.40 s | 45 s | 1.4M | 0 |
| Peach / Ganondorf | 11.48 s | 67 s | 1.7M | 290 (below) |
| Jigglypuff / Ganondorf | 11.78 s | 80 s | 2.6M | 0 |
| Ganondorf / Ganondorf | 14.31 s | 136 s | 3.7M | 0 |
| Marth / Marth | 18.92 s | 129 s | 3.5M | 0 |
| Peach / Marth | 25.00 s | 219 s | 4.7M | 0 |
| Samus / Marth | 28.55 s | 279 s | 7.1M | 0 |
| Jigglypuff / Marth | 29.83 s | 169 s | 4.8M | 0 |

The Peach stops were one native boundary, now fixed with an exact reproducer
(`item-death regression`): death while holding a
pulled turnip. All eight first solutions were captured the same day
(`<pairing>-whole-smoke-01`) and match Dolphin through completion on both
builds; they are registered with floors at their completion ticks (569 to
1915), so every pairing in the widened benchmark has a captured whole-course
route.

**Hazards and flippers.** Replaying the routes with damage tracked: on
Ganondorf's course Peach (two 10% hits) and Samus (one) both route through the
same hazard near x −92, y 51, whose knockback carries them about 120 units
toward target 7 within 40 ticks (distance to the target 154 → 39 and 157 → 57);
Ganondorf and Jigglypuff take no damage. On Marth's course every route takes
one to three 1% flipper hits, each of which shortens the distance to the next
target (for example Peach 36 → 2 units in 40 ticks before breaking target 6).
The search uses hazards as boosts when they point the right way; nothing
distinguishes hazards from other geometry in its proposals.

**Spawn-puzzle suite** ([navigation-widen-v1](../native/puzzles/navigation-widen-v1.json)):
one puzzle per pairing whose goal is the target the smoke search broke latest
anywhere in its archive (`local/search/widen/difficulty.json`: target 8 on
Ganondorf's course except Samus's 3, target 7 on Marth's except Marth's 3),
declared before any mechanism work; it must break first. Seeds 11–18, 15
workers, 64 branches, ten million branch ticks, build `build/widen-01`
(`local/search/puzzles/widen-<arm>-10M-s<seed>/`, summary
`local/search/widen/widen_summary.py`).

| Puzzle | default | `--no-learn-guide` | default shorter / longer (both solved) |
|---|---:|---:|---:|
| Ganondorf / Ganondorf t8 | 8/8 (188) | 8/8 (182) | 4 / 4 |
| Jigglypuff / Ganondorf t8 | 8/8 (272) | 8/8 (287) | 4 / 4 |
| Peach / Ganondorf t8 | 8/8 (234) | 8/8 (240) | 5 / 3 |
| Samus / Ganondorf t3 | 8/8 (369) | 8/8 (367) | 3 / 5 |
| Marth / Marth t3 | 8/8 (382) | 8/8 (343) | 2 / 6 |
| Jigglypuff / Marth t7 | 8/8 (616) | 8/8 (542) | 4 / 4 |
| Peach / Marth t7 | 8/8 (521) | 8/8 (580) | 7 / 1 |
| Samus / Marth t7 | 8/8 (422) | 8/8 (465) | 5 / 3 |

Entries are solves with the median first-break scene tick. Every trial solved
under both arms in about 20 seconds and under 1.5 million branch ticks, with no
native stops; no paired difference between the arms reaches significance. The
suite therefore checks transfer and guards regressions; it does not separate
mechanisms. Fox's alcove and Mario's climb remain the discriminating puzzles.

The legacy suite's other three puzzles at the ten-million cap, same seeds and
build (`local/search/puzzles/legacy-<arm>-10M-s<seed>/`): Fox/Fox 8/8 (494)
default against 7/8 (452) without the learned guide; Bowser/Pichu 8/8 (247)
against 8/8 (231); Fox/Pichu 8/8 (247) against 8/8 (203). With Mario/Fox from
the budget sweep, the default arm solves all twelve benchmark puzzles on every
seed at ten million ticks. One Fox trial hit a native boundary (the
[background flash](#capture-qualified-intervals-and-native-fixes), fixed) and
still solved.

## Reachability stress test: Yoshi's, Young Link's and Falco's courses (2026-10-17)

Three courses the user named for reachability edge cases, each with pairings
that stress the mechanic in question: Yoshi's high platform (target 4 at
y 165) with Jigglypuff and Ganondorf; Young Link's starting tube and enclosed
target 3 with Jigglypuff (rising Pound), Link (bomb detonation), Fox (wall
jumps) and Ganondorf; Falco's high top-left target 1 with Ganondorf and Marth,
who have no wall jump. Same protocol as the widening smoke runs: a neutral
calibration captured through the queue (all eleven matched, registered as
ratchet cases), then one whole-course search from spawn (seed 11, 15 workers,
ten minutes, first solution; `local/search/stress/smoke-*`). The user supplied
ground truth before the runs: Fox has no known way to complete Young Link's
course and Ganondorf cannot escape its pit.

| Pairing | Targets | First solution | Branch ticks | What happened |
|---|---:|---:|---:|---|
| Yoshi / Yoshi | 10 | 21.35 s | 4.1M | |
| Jigglypuff / Yoshi | 10 | 21.92 s | 10.9M | |
| Ganondorf / Yoshi | 9 | — | 12.9M | Target 4 unreached; closest states airborne at (−95, 145), 20 units short on the correct (left) side. Reachable only by chaining full jump, double jump and Dark Dive to full extent. |
| Young Link / Young Link | 9 | — | 12.9M | Enclosed target 3 unreached; states within 8 units of it were never re-selected. Two native stops (below). |
| Jigglypuff / Young Link | 1 | — | 21.4M | Never left the tube (max y 100, rim at 120). The escape chains jumps, rising Pounds with a delay window and an air dodge. |
| Link / Young Link | 2 | — | 21.0M | Never left the tube (max y 60); broke target 4 outside it with a projectile. One native stop (below). |
| Fox / Young Link | 9 | — | 12.3M | Escaped by wall jumps; only the enclosed target 3 left, as expected: no projectile or poke reaches it. |
| Ganondorf / Young Link | 0 | — | 19.7M | Never above y 50 inside the tube, as expected. |
| Falco / Falco | 10 | 19.68 s | 4.2M | |
| Ganondorf / Falco | 9 | — | 14.1M | Target 1 (−135, 125) unreached; closest states at (−122, 73) although he reached y 171 elsewhere. |
| Marth / Falco | 10 | 30.97 s | 6.5M | Reached target 1 by a hazard boost: the sixth hit (60%) launches him from (−64, −10) to (−107, 47), then a double jump and Dolphin Slash break it at (−132, 94). |

Both expected negatives came out negative with no native shortcut, and Fox's
miss is the one target that is physically out of his reach. The four
completions were captured (`<pairing>-whole-smoke-01`): Jigglypuff/Yoshi,
Falco/Falco and Marth/Falco match Dolphin through completion and are
registered with floors, so Marth's hazard boost is real. Yoshi/Yoshi first
diverged at tick 1087, the first fractional frame of his up-air landing
(`ftCo_MS_LandingAirHi`, animation rate 2.315 per tick) while a wall pushed
him: Dolphin's x moved −0.812, +0.172, −0.454, +0.061 over the next ticks
with a monotonic velocity, because the position is the wall minus the ECB
half-width, and the native's ECB differed by −0.005, −0.016, +0.014, −0.0005.
The cause was the figatree type bit that selects classical scale (see
[native fixes](#capture-qualified-intervals-and-native-fixes)); the route
now matches Dolphin through completion and is registered at floor 1406. The
misses that are humanly possible share one shape: a specific chain of maximal
commitments (Ganondorf's three-move climb, Jigglypuff's jump–Pound–air-dodge
escape) or a specific attack through geometry (Young Link's enclosed target),
which random macros and the movement options express only by accident. Those
cases, not tuning, are the design input for the next mechanism; see
[known reachability](#next-work-and-acceptance).

Four native errors surfaced here and were fixed, listed under
[capture-qualified intervals](#capture-qualified-intervals-and-native-fixes):
deaths holding a pulled bomb or after a self-inflicted bomb hit, a fighter
striking its own bomb to detonate it (each with an exact reproducer), and the
figatree classical-scale type behind Yoshi's landing (pinned by its floor).

## Projectile reach envelopes (2026-10-18)

Plan item 1, built the same day: the route server reports live items
(`route_server.c` 'I', with each item's enabled hitbox count), `envelopes.py`
measures where a fighter's specials put hitboxes over a fixed vocabulary from
the standing state facing each way, the search seeds each target's guide
field from the envelope's firing positions and tries covering specials as
strikes (`--projectiles`), and the envelope grows during the search from each
launch-pool surface as it appears, since walls near the spawn truncate what
one probe sees (Young Link's tube hides every projectile; Fox's lasers reach
104 units one way). Two probe frames were tried: offsets from the fighter's
position at the press were wrong for airborne variants, because the firing
cell is grounded and runs the hop too, so offsets are from where the variant
began. Points are kept only while the item has an enabled hitbox, which keeps
Fox Illusion (its article hits) and drops bombs in flight.

Benchmark, `puzzles/projectiles-v1.json` (Young Link's enclosed target 3,
Link on the same, Samus on Marth's course target 3, the Fox alcove control),
seeds 11 to 18, ten million branch ticks, projectile arm against the default
(`local/search/projectiles/`, `projbench-<arm>-s<seed>`, `bench_summary.py`):

| Puzzle | Solved base / proj | Both solved: proj faster / slower (sign test) | Median first-break ticks base / proj | Median branches base / proj |
|---|---:|---:|---:|---:|
| Young Link / Young Link t3 | 8 / 8 | 3 / 5 (p 0.73) | 605 / 654 | 90k / 61k |
| Link / Young Link t3 | 0 / 0 | | | |
| Samus / Marth t3 | 8 / 8 | 5 / 3 (p 0.73) | 427 / 374 | 12.5k / 9.2k |
| Fox / Fox t6 | 8 / 7 | 3 / 4 (p 1.0) | 482 / 461 | 45k / 119k |

A wash on first-break ticks with no paired difference on any puzzle, one Fox
miss (seed 15, 740 strikes fired), three times the branches on Fox and four to
six times the wall time everywhere. The puzzle form makes the enclosed target
the required opening, which the plain search already solves; the original
miss was the whole-course search parking beside the target and never
re-selecting it, so the decisive test is the whole-course run (below).
Afterwards strike retries after each growth were removed (the cells that had
fired keep their mark) and the probe's variants run in parallel (identical
result, 2.6 s against 5.9 s for Samus).

**Whole-course runs** (seed 11, first solution, `local/search/projectiles/whole/`):
Samus on Marth's course completed at 36.43 s with projectiles (8 workers,
twelve minutes) against the base smoke's 28.55 s (15 workers, ten minutes), one
seed each. Young Link on his own course, where the base search had parked 4,108
archive cells within 40 units of the enclosed target 3 and picked them 77 times
in all, still ended at nine targets with 7,832 projectile strikes: the only
projectile that reaches the target is the boomerang returning through the box
to a fighter standing beside it, and such points lay inside the 30-unit range
the envelope left to the ordinary strikes, whose 20-tick hold ends long before
the boomerang returns. With near points admitted when they arrive after that
hold (`envelopes.NEAR_TICKS`), the whole-course search completed Young Link's
course from spawn at **29.40 s** (15 workers, 4,377 strikes, 26 surfaces
probed), the first clean-start completion of this pairing; submitted for
capture as `young-link-on-young-link-whole-proj-01` (prediction 5,586 frames),
which **matched Dolphin through completion** the same day (1,889 ticks, case
`young-link-on-young-link-whole-proj-01-case`): the boomerang break is real.

## Advantage-weighted proposal families (2026-10-18)

Plan item 2, `families.py` and `--families`: each ordinary macro is drawn by
family (opening: plain, a technique class or a server-timed move; press;
stick direction class relative to facing), credited with the headway its best
arrival made against the guide beyond the guide's expectation (in macros at
the guide's speed, the learned guide's own quantity), and families are
resampled per (airborne, wall) state class by a clipped exponential of their
decayed mean advantage with a floor, so none is excluded. Measured on the
frozen benchmark (`puzzles/navigation-launch-v1.json`, seeds 11 to 18, ten
million branch ticks) against the recorded default-arm runs at the same
budget (`legacy-default-10M-s*`, `sweep-default-10000000-s*` for Mario/Fox);
runs `fambench-families-s*`, summary `local/search/families/bench_summary.py`:

| Puzzle | Solved base / families | Both solved: families faster / slower | Median first-break ticks base / families | Median branches base / families |
|---|---:|---:|---:|---:|
| Fox / Fox t6 | 8 / 8 | 4 / 4 | 494 / 442 | 40k / 81k |
| Mario / Fox t6 | 7 / 8 | 2 / 5 | 529 / 577 | 94k / 70k |
| Bowser / Pichu t6 | 8 / 8 | 5 / 3 | 247 / 238 | 8.2k / 5.8k |
| Fox / Pichu t6 | 8 / 8 | 5 / 3 | 247 / 200 | 5.8k / 3.9k |

No paired difference reaches significance. Reliability is not worse and
Mario/Fox gains the one seed the default arm missed (seed 18, solved in 44k
branches where the default spent 280k without a break); branches to the first
break fall on three puzzles and double on Fox's own course. Inconclusive at
this budget. The second measurement, the same evening: on the widen suite
(eight pairings, seeds 11 to 18, `famwiden-<arm>-s*`) every puzzle solves
under both arms and the paired first-break ticks pool to 14 faster against 18
slower (p 0.6), Samus on Ganondorf's course 0 of 4 faster; whole-course runs
on the stress misses (`local/search/families/whole/`) leave Ganondorf on
Yoshi's and Falco's courses at nine and Jigglypuff in Young Link's tube at one,
as the default does. Families stay opt-in.

## Reach pricing, apex specials and order swaps (2026-10-18)

Plan items 3 and 4, built the same evening. `sim.py`'s calibration (schema
v2) now measures each special pressed at the top of a full hop (Fox: Fire Fox
rises 79 units, reversed Illusion carries 84 sideways); the apex-triggered
move's menu offers a special beside the double jump, air dodge, fast fall and
aerial (on for every search, since it only widens a random menu); and
`--reach-pricing` prices a state by the best of its position and the
positions its unspent jumps, wall jump and special can still lift it to, each
lift costed as a climb. `reorder.py` varies a completed route's target order
as segment puzzles (cut at a break, require a later target next, seed the
original route so its remainder can splice back).

Ganondorf on Yoshi's course, target 4 (seed 11, 15 workers, twenty minutes,
`local/search/reach/`): with reach pricing alone the closest states were air
dodges at y 131; with the apex chain as well they are Dark Dives at y 146
(from the floor at y 55 left of the target: measured full hop 27.3, aerial
jump 19.9 and Dark Dive rise 41.9 sum to 89, and the run tops out there),
nine targets both times, nine reached by round 200 of 490 so budget was not
the limit. The target sits at y 165 above a platform at y 135 and beside one
at y 150; the measured maximal chain from the highest launch floor is 4 units
short of the y 150 platform, so either the human launches elsewhere or a
mechanic the calibration does not measure (a ledge grab at the top of the
rise) closes the gap; asked the user. The user's answer: from the higher
surface left of the spawn, drift left to clear a ceiling, jump, double jump,
then up special drifting right to clear the obstacle's left edge. The chain
held one drift direction for all its stages; with each stage drawing its own
drift, the same run completed Yoshi's course from spawn at **29.20 s** (1,752
frames, ten targets at tick 1876, 268k branches, twelve minutes, states up to
y 184 and five grounded on the y 135 platform): the first clean-start
completion of this pairing, captured as `ganondorf-on-yoshi-whole-reach-01`
and **matched through completion** (1,877 ticks, registered with its floor).
The ablation without reach pricing (the chain alone,
`ganondorf-on-yoshi-chainonly-s11`, same seed and budget) stays at nine
targets after 449k branches, so on this seed the completion needs both: the
chain to express the climb and the pricing to keep picking the states poised
for it.

The apex special and the apex chain are on for every search, so the default
arm was re-measured on the frozen benchmark (`apexbench2-default-s*`, seeds
11 to 18, ten million branch ticks) against the recorded default runs: every
puzzle solves on every seed, including Mario on Fox's course at seed 18 where
the recorded default had missed (8 of 8 against 7 of 8); on the common seeds
Fox's alcove is faster on 6 of 7 (median 439 against 506 ticks), Mario slower
on 6 of 7 (549 against 529), Bowser and Fox on Pichu's course mixed; no tick
change reaches significance.

Ganondorf on Falco's course (the high top-left target 1, which the stress
run left as its ninth; the user noted it usually needs a damage boost for
fighters without a wall jump) completed from spawn at **24.18 s** with
reach pricing and the apex chain (1,451 frames, ten targets at tick 1575,
529k branches, seed 11, `local/search/reach/ganondorf-on-falco-reach-s11`);
captured as `ganondorf-on-falco-whole-reach-01` and **matched through
completion** (1,576 ticks, registered with its floor). All three humanly
possible stress misses of 2026-10-17 are now clean-start completions matched
in Dolphin; Jigglypuff in Young Link's tube is the one that remains.

First pass of `reorder.py` on the captured 15.28 s Fox route (917 frames; two
minutes and two million branch ticks per candidate, lookahead two, eight
workers, `local/search/reorder/fox-whole-refined-01-s11/`): fifteen candidates,
three completed (1,200 to 1,919 frames), none under the route. At that budget
a pulled-forward target rarely leads back onto the original remainder, so the
splice does not fire and the search has to rediscover the rest; the next step
is to solve the remainder as the original route's own segments in order (each
a goal puzzle from the new state, seeded) rather than as a free search.

## Branch log and the virtual-stage spike (2026-10-18, late)

`--log-branches` writes every ordinary proposal to `branches.jsonl.gz` in the
run's output (puzzle runs: `<puzzle>.branches.jsonl.gz`): the cell it left
(position, velocity, facing, air, jumps, wall, motion and category, broken
mask, tick), the next target and the guide's estimate, the family drawn when
families are on, the program's steps and durations, every arrival and the
realized advantage. About 65 bytes a row compressed, so a 400k-branch run
is some 25 MB. This is the dataset for mined macros and for the controller
study's designs.

**Virtual stages are feasible with a bounded change.** The engine's collision
data is already native-owned: `prepare_stage.py` serializes each course's
vertices, lines (with their flags), collision joints (line ranges, bounds,
vertex ranges), global ranges, spawn and semantic points into the `BTTSTG5`
stage package, and `skeleton.c` hands those static arrays to the course as
its runtime map, so a generated package with synthetic geometry and one
static collision joint goes through the original `mpLib` load untouched. The
spawn point and the ten targets are semantic joints of the host course's
model tree (`stage_info.x280` slot 0 and 199 to 208), whose positions come
from the course archive's joint descriptors that `course.c` parses into its
own `models` tables; a virtual stage therefore needs a host course archive
(a static one without hazards) plus a small override that sets those
descriptors' translations before the JObj tree is built, exactly the
ancestor-identity reasoning `prepare_stage.py` already applies. Two of the
loader's identity checks must relax for a virtual course: the collision joint
bindings (the host's bindings name its own joints) and the semantic-position
agreement, which compares the runtime joint with the same overridden
descriptor and so still holds. Blast zones, camera and the Mato article come
from the host. The correctness test is the round trip: a real course's own
geometry and joint positions fed through the virtual path must reproduce its
registered recording bit for bit. Moving collision (joints bound to animated
model joints), hazards and moving targets are not covered by this path and
are the medium-term requirement noted in the plan.

## Mined macros (2026-10-18)

`mined.py` and `--mined`: the branch log of a run is mined for the proposals
worth proposing again, and a later search replays them. A logged proposal is
kept when its realized advantage lies in the top tenth of its state class
(airborne, wall contact, jumps used, motion category), when an arrival broke
a target, or when an arrival landed in free movement on a floor other than
the one under the cell it left. A kept row is a segment: the program with its
conditions, so a replay re-times itself on the new state as the original did
(a waveland still waits for the floor); the class; a signature of the
geometry around the cell (`sim.py`'s sixteen rays quantized to thirds of
their range plus a platform bit); the family if one was drawn; provenance.
Identical programs merge; at most 4,000 segments per class, highest
advantage first. In the search a quarter of each pick's ordinary macro slots
replay segments of the cell's class, those with the cell's signature first,
the class alone otherwise, the random generator where the class is unknown.
Replays are logged with a `mined` key, never credited to the families
bandit, and counted (`mined_branches`, `mined_signature_hits`,
`mined_class_misses`). The library is data the search produced; the mining
and replay are the same for every pairing.

**Protocol.** The frozen benchmark (`puzzles/navigation-launch-v1.json`,
seeds 11 to 18, ten million branch ticks, 15 workers, first solution) was
run as a fresh default arm with the branch log on (`minebase-default-s*`);
its 32 puzzle-seeds reproduce the recorded `apexbench2-default-s*` runs tick
for tick and branch for branch, so the log leaves the search's random stream
untouched, and these runs are the control. One library per pairing was
mined from that pairing's eight logs (`local/search/mined/libraries/minebase/`:
Fox/Fox 611k rows to 48,295 segments in 131 classes, Mario/Fox 752k to
49,336, Bowser/Pichu 55k to 3,359, Fox/Pichu 38k to 2,815; roughly half kept
for advantage, the rest for landings and breaks), and the mined arm
(`minebench-mined-s*`) ran the same suite with each puzzle's own library.
This is a within-distribution test: the library was mined from the very
puzzles it is replayed on, the most favourable case. Summary
`local/search/mined/bench_summary.py`, paired per seed.

| Puzzle | Solved base / mined | Both solved: mined faster / slower (sign test) | Median first-break ticks base / mined | Fewer / more branches | Median branches base / mined |
|---|---:|---:|---:|---:|---:|
| Fox / Fox t6 | 8 / 8 | 4 / 4 (p 1.0) | 444 / 468 | 2 / 6 (p 0.29) | 55k / 91k |
| Mario / Fox t6 | 8 / 8 | 3 / 5 (p 0.73) | 548 / 550 | 5 / 3 (p 0.73) | 78k / 82k |
| Bowser / Pichu t6 | 8 / 8 | 3 / 5 (p 0.73) | 226 / 243 | 4 / 4 (p 1.0) | 7.7k / 5.8k |
| Fox / Pichu t6 | 8 / 8 | 5 / 3 (p 0.73) | 180 / 218 | 4 / 2 (p 0.69) | 4.4k / 4.9k |

No paired difference reaches significance; reliability is unchanged (every
seed solves under both arms, as the default already does). The replayed
segments are individually better proposals than the random ones they
displace: across the mined arm's own logs (`mined_rates.py`) a mined row
has positive advantage 18.5% of the time against 15.6% on Fox's course,
22.7% against 19.6% for Mario, 7.7% against 2.0% for Bowser on Pichu's and
12.0% against 4.5% for Fox on Pichu's, and breaks a target two to five times
as often; yet the first break comes no sooner. On these puzzles the search's
cost is in which cells it picks and how it prices them, not in the quality of
the macro drawn once a cell is picked, which is the same conclusion the
families bandit reached.

**Transfer** (`minetransfer-*`, same seeds and budget, the arm against the
same control): the Fox/Fox library on Fox on Pichu's course (same fighter,
other course) solves 8 of 8, 4 faster and 4 slower, median 180 against 180
ticks, branches 5.3k against 4.4k; its signatures almost never match (18 to
40 hits of 470 to 700 replays a run), so the draw is by class alone. The
Mario/Fox library on Fox's own course (same course, other fighter) solves 8
of 8 but its first break is later on every seed (0 faster, 8 slower, p 0.01;
median 558 against 444 ticks) at similar branch counts (71k against 55k, 3
fewer and 5 more): Mario's hops and dodges replayed by Fox reach the alcove
by worse routes before the random proposals find the better ones, so the
first solution found is later. Programs do not transfer across fighters
unchanged; timing conditions re-time a program on the new state but not on
another fighter's jump heights.

**Whole-course refinement** (`local/search/mined/whole/`, Fox from spawn,
15 workers, ten minutes, first solution, the Fox/Fox library from the
benchmark logs; the library saw only the target-6 puzzle, never a whole
route):

| Seed | Base: first completion (route, wall, branches) | Mined: first completion (route, wall, branches) | Mined replays |
|---|---|---|---:|
| 11 | 47.38 s, 528 s, 366k | 27.99 s, 92 s, 74k | 8.1k |
| 12 | 30.52 s, 376 s, 271k | 24.62 s, 138 s, 121k | 12.8k |
| 13 | 31.85 s, 278 s, 244k | 26.30 s, 255 s, 204k | 22.7k |

Three of three seeds complete sooner with fewer branches and with a better
first route (a sign test on three pairs cannot reach significance: p 0.25).
The puzzle benchmark measures the alcove entry alone, where picking and
pricing dominate; a whole route has nine further targets, and the mined
landings and breaks (the segments the puzzle benchmark discards as the
goal's own breaks) are what the whole run reuses. This is the within-course
case with the library mined on the same fighter and course.

**Verdict:** keep opt-in. On the frozen benchmark it is a wash, across
fighters it makes the first solution worse, and the whole-course gain is
three seeds on one pairing with a library mined on that pairing: a candidate
for a whole-course benchmark (several pairings, eight seeds, library mined
from each pairing's own puzzle logs), not for the default. A library is in
any case worth keeping as a dataset: the kept rows are the breaks and
landings a learned proposer would train on.

## Virtual-stage dataset 01 (2026-10-18)

`virtual_dataset.py`: the search with the branch log on over generated
stages, for a list of origins, each run bounded by two million branch ticks
and three minutes and ended at its first completion, under
`local/search/virtual/dataset-01/<origin>/<stage seed>/` (stage spec,
report, archive dump, start states, branch log, the deepest archived route
and the best route when complete) with `manifest.json`
(`btt.virtual-dataset.v1`: origins, seeds, parameters, executable hash, a
row per run). Every run's deepest archived route is replayed cold on a fresh
server and compared on its observable fields (tick, mask, position, velocity,
motion, jumps, air, facing); the state hash is not comparable across
processes, since it covers heap addresses (`route_server.c`).

**What ran.** Fox on Fox's course and Mario on Fox's course as hosts, stage
seeds 1000 to 1019, every fourth seed with the easy parameters, 15 workers:
36 runs in 23 minutes of compute (two seeds, 1004 and 1016, failed to
generate under the easy parameters: `could not place ten targets`, the
rejection sampler running out of attempts with targets confined to 60 units
of the spawn, 2 of 5 easy seeds). Ganondorf on Yoshi's course as host fails
at load (`virtual stage semantic joint under a transforming ancestor`: a
semantic joint of that course's model tree sits under a scaled or rotated
ancestor, which the override's summed-translation reasoning does not cover),
so that origin is absent.

| Origin | Runs | Completed 10/10 | Targets broken (runs) | Branch rows | Median branches / run | Bytes | Deaths (terminal failures) |
|---|---:|---:|---|---:|---:|---:|---:|
| Fox / Fox host | 18 | 14 | 8: 1, 9: 3, 10: 14 | 640k | 38.7k | 44.6 MB | 1,793 |
| Mario / Fox host | 18 | 16 | 9: 2, 10: 16 | 685k | 42.0k | 45.4 MB | 821 |

All 36 cold replays match. The easy stages complete in 282 to 545 ticks,
the default ones in 537 to 1,698 ticks (Mario's routes are longer than
Fox's on the same stages, as on the real courses). Deaths come from the
pits and the host's blast zones, concentrated on the stages with pits (Fox
seed 1007: 479 of 37.8k rows); no stage kills the fighter at spawn. The six
runs that stopped short all hit the tick cap with an archive cell within 1
to 5 units of each unbroken target (Fox 1003 slot 2, 1009 slot 3, 1010 slot
7 under a ceiling 10 units above it, 1015 slots 3 and 8; Mario 1005 slot
5, 1006 slot 3), so these are strike selection and budget, not
reachability; whether a human could break each was not checked.
Generator notes for later, not fixed: easy placement fails on some seeds;
targets can sit in a 10-unit slot between a floor and a block's underside
(1010), which the real courses never do; the dataset is static geometry
only. The dataset is 140 MB on disk, 1.33 million rows, and took a third of
the hour budgeted, so the next one can take three times the stages.

## Virtual stages with moving geometry, moving targets and hazards: spike (2026-10-18, late)

The static virtual path strips exactly the machinery that moves things and
hurts, so this spike read that machinery in the engine, inventoried what the
25 real courses do with it, and wrote the one piece of code every moving
element needs, a codec for the engine's key-frame streams. Nothing here
changes the search or the static path.

**How the engine moves and hurts (all original code the native already runs).**

- *Moving collision.* A course binds a collision joint to a joint of a map
  object's model tree (`GrJoint` entries: collision joint, model joint in
  preorder). `Ground_InitMapColl` binds them at startup and each map object's
  per-frame procedure (`Ground_UpdateMapColl`, which every target course
  installs on the object that holds its map) recomputes a bound joint's
  vertices as the model joint's world matrix times the vertex's stored
  coordinates (`mpLib_80055E9C`): the stored vertices are in the joint's
  local frame. Pichu's course is the plain case (collision joints 0 to 9
  bound to joints 1 to 10, each with one vertical translation track). Line
  kinds stay fixed (no target course uses the dynamic line group, which
  reclassifies lines by their current direction), so a translating platform
  keeps its floor and wall kinds; a rotating one would need that group. A
  joint hidden by a visibility track (`NODE`, `BRANCH`) disables every line
  of the collision joint bound to it (`mpJointHide`): appearing and
  disappearing geometry comes for free.
- *Moving targets.* A target is the Mato item parented to its semantic joint;
  the item follows the joint each physics tick. Fox's targets 199 and 204 move
  because their joints carry translation tracks (a 600-frame loop of a
  one-frame hold and two eased halves); Pichu's targets sit under animated
  parents. Both courses are registered and match Dolphin, so the native
  handles moving targets already.
- *Animation.* Each map object binds its animation set 0 at startup (loop flag
  set), one `AObj` per animated joint with one `FObj` track per channel
  (translation, rotation, scale, path, visibility). `course.c` already
  parses these descriptors from the archive into its own tables and checks
  the live track count against them in the target constructor.
- *Hazards.* `stage_info.on_touch_line(line)` answers a hit record or
  nothing; `ftCo_800C0B20` asks it every frame for the floor, ceiling and
  wall the fighter touches and applies the record as a hit (damage,
  knockback angle, element). Every course's callback keys on *its own
  collision joint index* and the line's kind and answers from the archive's
  `yakumono_param` records: Fox joint 1 (four fire records, damage 10, angle
  by kind: the burners), Falco joint 0 (four), Ganondorf joint 0 (ceiling and
  walls only), Mewtwo joints 0 and 1 (two elements), Jigglypuff one record.
  Burners, spikes and the rest are one mechanism: a hit record on a joint's
  lines. `fox-fox11-18-hazard-01` (a native hazard hit and the death after
  it, matched) is the registered evidence.
- *Flippers.* `Ground_InitTargetStage` spawns a stage-fixed flipper at every
  semantic joint in slots 252 to 259 (Luigi's and Young Link's courses three,
  Bowser's one); the native course-item path covers them and Young Link's
  registered whole-course routes exercise it. A virtual flipper is a semantic
  pair in those slots.
- *Why some hosts fail today.* The target semantics of six courses (Pichu,
  Luigi, Peach, Yoshi, Young Link, Ganondorf on Yoshi's) sit under scaled or
  rotated ancestors, which the translation override cannot place. The host
  tree is the problem, not the geometry.

**Inventory** (every course archive, `scratchpad/inventory.py` during the spike):
object 0 is the camera, blast-zone and spawn tree on every course (identity
transforms); the map object (2 on 24 courses, 1 on Ganondorf's) holds the
target semantics, the collision bindings and the animation; the third object
is a seven-joint tree every course shares. Tracks across the 25 courses: 776
(11,251 keys), opcodes CON 7,966, LIN 1,742, SPL0 1,180, SPL 331, SLP 32,
formats mostly 8- and 16-bit fixed point with a few floats, start frames
nonzero on the Ice Climbers' and Pichu's courses.

**Codec** (`native/fobj.py`, gate `fobj`): `decode` reads a stream as
`HSD_FObjInterpretAnim` does, `encode` writes one, `sample` evaluates a track
on a frame by the interpolation each opcode applies, `linear_track` and
`smooth_track` build tracks from (frame, value) points. Every track of every
course decodes and re-encodes to the same keys; 775 of 776 re-encode to the
same bytes (Peach's packer spent a redundant count byte once). Fox's target
199 decodes to the keys its data holds and samples to the expected positions.

**Design for the fuller path** (recommended): a `BTTVST2` trailer that
carries a synthetic map object instead of overriding the host's.

- The trailer replaces the host's map object (the one holding the target
  semantics): its joint tree (parent, translation; identity rotation and
  scale), its animation set 0 (per joint and channel: float formats, start
  frame, the stream bytes the codec writes; one end frame), its semantic
  pairs (targets 199 to 208, flippers 252 to 259), its collision bindings
  (collision joint to joint), and a hazard table (up to eight hit records
  with the `lbColl_80008D30_arg1` fields, and a record index per line). The
  `BTTSTG5` block carries as many collision joints as the stage needs (each
  joint's line ranges inside the group ranges, its vertex range, its bounds;
  vertices of a bound joint in that joint's local frame). The host still
  supplies object 0 (spawn, camera and blast-zone overrides as today), the
  seven-joint object, the Mato article, the ground parameters, its stage
  callbacks (every host runs the map object's collision binding, animation
  start and per-frame collision refresh) and the loop flags.
- `course.c` fills the same `models`, `animations`, `aobjs`, `tracks`,
  `semantic_pairs` and `bindings` tables for that object from the trailer
  instead of the archive, so the original startup, the target constructor's
  identity checks (semantic binding, live track count, bound collision
  joints) and the per-frame refresh run unchanged. One more virtual-only
  relaxation: after the stage table installs the host's touch-line callback,
  a native callback answering from the hazard table replaces it (the host's
  keys on its own joint indices and records). Verification after startup:
  every semantic joint's world position on frame zero equals the request,
  `Ground_801C33C0` reports exactly the declared bindings, and the callback
  answers exactly the declared record for every line.
- Acceptance is round trips with real evidence, as for the static path:
  Fox's course rebuilt from its own archive through the trailer (tree,
  raw tracks, hazard lines of joint 1 by kind) must replay its registered
  whole-course recording and `fox-fox11-18-hazard-01` bit for bit (moving
  targets and hazards); Pichu's course (bound moving platforms, targets under
  animated parents, nonzero start frames) its recording; Young Link's course
  (flippers, bound joints) its recording; Zelda's stays exact. With the tree
  synthesized, the six failing hosts become usable and any registered pairing
  can host.
- Generator extensions: moving platforms (a joint per platform, linear tracks
  between waypoints over 120 to 600 frames, lines in the joint's frame),
  moving targets (eased loops like Fox's), hazards (a record on the faces of
  a block or on a ceiling: burners are fire records on a floor, spikes
  records on walls and ceilings), appearing platforms (a visibility track),
  flippers (a free point). The search needs nothing new: it already tracks
  moving lines and targets along a neutral run, and hazard hits are ordinary
  damage and knockback in the state it observes.
- Deferred: rotating or scaling platforms (the dynamic line group and the
  full-matrix path), spline paths (`PATH` tracks; the generator uses
  translation tracks), material and shape animation (display only).

Estimate: about 300 lines of C (trailer parse in `skeleton.c`, table build,
callback and verification in `course.c`), about 400 lines of Python (the
serializer, `from_course` rebuilt to extract trees, tracks, bindings and
hazards, generator additions) and the round-trip tests. The risks are the
ones the static spike had, in the same places: the loader's identity checks
around the replaced object and the exactness of the round trips.

## Virtual stages with moving geometry, moving targets and hazards (2026-10-18, late)

The spike's design landed: the `BTTVST2` trailer carries a synthetic map
object in place of the host's, and the static `BTTVST1` path is gone, since
the new trailer subsumes it (a static stage is a tree of target joints under
a root with no tracks, which `course.c` installs without an animation table,
as Zelda's course ships its map object).

**What landed.** `virtual_stage.py`: `Line` gains a collision joint, a hit
record index and, for real courses, the archive's own link fields (the
secondary links across joints on Young Link's, Yoshi's, Jigglypuff's and
Peach's courses, and Peach's linked platforms, are not the shared-vertex
convention); `Track` (a channel, keys or a raw stream, formats, start frame),
`Joint` (parent, SRT, flags, animation-joint flags, tracks) and `Geometry`
with the tree, semantic pairs, bindings, hit records, per-vertex collision
joints and the object's end frame, serialized by `geometry_block` (N joints)
and `trailer`; `expected_lines(frame)` and `target_positions(frame)` sample
the tracks through `fobj.sample` (FObj time is the AObj frame plus the start
frame; the object loops on its end frame). `from_course` extracts a real
course's collision joints, tree, raw tracks, pairs, bindings and the hazard
lines its callback answers (`HAZARD_LINES`, read from `src/melee/gr/grt*.c`;
Mewtwo's record struct declares its fields out of offset order). The
generator adds moving platforms, appearing platforms, sweeping targets,
hazard blocks and flippers under `Params`, each switchable; `STATIC` and
`EASY_MOVING` beside `EASY`. `skeleton.c` checks the joint partition (line
ranges tile each group in joint order, vertex ranges tile the vertices, a
joint's lines use its own vertices, bounds enclose them) and hands the trailer
to `course.c`, whose `native_course_virtual_prepare` rebuilds the replaced
object's model, animation, AObj, track, semantic-pair and binding tables,
installs the hit table, and whose verification checks static semantic joints,
`Ground_801C33C0` and the callback's answer per line after startup. The
route server's geometry report counts a hidden joint's lines as not enabled.
`RouteSession(integrated=)` forces the integrated stage path (Pichu's own
pairing keeps a pre-integration package). `virtual_dataset.py --static`.

**Round trips** (`test_virtual_stage.py`, every observation line after
startup identical through completion): Fox's whole-course recording and
`fox-fox11-18-hazard-01` (moving targets 199 and 204 on their raw 16-bit
tracks, the burners of joint 1 answered by line); Pichu's recording (ten
bound moving platforms, targets under the animated root, start frames 100 to
700) through the integrated path, which also ends as its case does; Young
Link's recording (three flippers at 252 to 254, two bound joints); Zelda's and
Sheik's. Generated stages: geometry at tick 0 equals the generator's lines; at
tick 50 a moving platform's lines and the sweeping targets are within 1e-4 of
the codec's samples (the engine's single-precision arithmetic against the
codec's doubles); an appearing platform reports disabled from tick 40 to 79 of
an 80-frame loop and enabled again on tick 80; a burner floor deals 10 damage
on tick 13 and lifts the fighter; a flipper is a live item (kind 20) at its
point; Ganondorf on Yoshi's course, Luigi, Peach and Young Link host generated
stages. A short search on an `EASY_MOVING` stage breaks a target.

**Findings.** The map's animation frame equals the server tick, with frame 0
evaluated at startup (`grAnime_801C8138` ends in `HSD_JObjAnimAll`). Targets
spawn grounded on the floor below their joints and push each other apart there
when within a few units in x, then keep the offset once they rise to their
joints; the generator keeps targets 24 units apart and 8 in x (the real
courses keep theirs apart unless on different floors). The easy band widened
to 100 units of the spawn and 8 to 60 above the floor: with the spacing, the
old band failed most seeds (51 of 59 seeds now place).

**Deviations from the design.** Animated semantic joints are not checked by
the loader against a requested position: their frame-0 value is the engine's
own evaluation of the track (Fox's target 204 sits on its quantized first key,
not its descriptor), so the loader checks static chains exactly and the
Python tests check moving ones against the codec. Falco's, Mewtwo's and
Luigi's courses do not round-trip: their AObjs reference other joints (`PATH`
tracks along splines), which the trailer does not carry; Fox's burners are
the registered hazard evidence.

**What remains.** Rotating and scaling platforms (the dynamic line group),
spline paths, and the search's use of hazard lines as guidance (it sees the
damage, not the hazard). The dataset driver generates with the features on;
no dataset with them has been run yet.

## Virtual-stage dataset 02: moving stages (2026-10-18, late)

`virtual_dataset.py` with the moving features on (the default parameters:
moving and appearing platforms, sweeping targets, hazard blocks with Fox's
fire records, flippers), under `local/search/virtual/dataset-02/`
(`manifest.json`, `btt.virtual-dataset.v1`, executable `build/virtual-03`).
Same seeds (1000 to 1019), budget (two million branch ticks, three minutes,
first completion) and easy cadence (every fourth seed) as dataset 01, with a
third host that the static path could not load: Ganondorf on Yoshi's course.
Every run's deepest route cold-replays; no generator failures (the easy
band was widened with the landing work).

| Origin | Runs | Easy completed | Default completed | Median completion ticks | Branch rows | Deaths | Default seeds unsolved |
|---|---:|---:|---:|---:|---:|---:|---|
| Fox / Fox host | 20 | 5 / 5 | 10 / 15 | 918 | 810k | 2,209 | 1002, 1005, 1013, 1015, 1018 |
| Mario / Fox host | 20 | 5 / 5 | 8 / 15 | 1,150 | 843k | 431 | 1002, 1005, 1007, 1009, 1010, 1013, 1019 |
| Ganondorf / Yoshi host | 20 | 5 / 5 | 5 / 15 | 1,072 | 890k | 1,033 | ten of fifteen |

Totals: 60 runs, 38 completed, 2,542,720 branch rows, 171 MB of logs, 47
minutes of compute. The unsolved runs reach level 7 to 9 in all but three
cases (they break most targets and stall on the last ones), as on dataset 01.

**Completion by feature** (default stages across the three origins, 45 runs;
small counts, a direction rather than a result): stages with a moving
platform complete 7 of 21 against 16 of 24 without one; hazards (12 of 24
with, 11 of 21 without) and flippers (10 of 21 with, 13 of 24 without) make
no visible difference; deaths on hazard stages are no more frequent than on
the others. Seeds 1002, 1005 and 1013 are unsolved under all three origins
(each has three or more animated joints), so some of the gap is stage
hardness rather than the fighter. The static dataset completed 30 of 36
(Fox 14 of 18, Mario 16 of 18); the moving default stages complete 23 of 45.

**What this says.** The engine side holds: sixty runs on three hosts with
every feature active, no native stops, every deepest route replaying. The
search side is where moving platforms cost: the guide samples moving lines
along one neutral run and prices a platform where it was sampled, so a
target above a platform that has moved on is priced from a floor that is no
longer there, and the search's rules for landing on a sampled line fall
back to a spatial match. Hazards are invisible to the guide and only felt
as damage, which the data suggests is tolerable at these densities. The
next search-side work is moving-aware pricing (a time-indexed floor field or
pricing from the platform's track) and hazard lines priced as walls; both
are measurable on this dataset's unsolved seeds before anything changes by
default.

## Route-quality experiments and roadmap (2026-11-08)

Moved from the route-search document's "Next work" on 2026-11-16, once the frame-level
search had replaced these plans as the current work.

### Route-quality experiments, 2026-11-08

The shared [quality panel](../native/puzzles/route-quality-v1.json) separates two
questions: what route a method discovers from spawn, and how much it improves a
fixed completed route. Its seven pairings cover Fox/Fox, Falco/Falco, Fox/Marth,
Mario/Fox, Ganondorf/Yoshi, Pichu/Luigi and Samus/Marth. These cover vanilla
courses, fighter transfer, walls, vertical resource chains, flippers, moving
geometry and projectile opportunities. Feature labels describe the courses, not
proof that every route uses a particular hazard, projectile or movement technique. Labels overlap; seven cases are not seven
independent samples of every feature. The panel is deliberately a feasibility
screen, not an estimate over all 650 pairings.

Discovery uses seeds 11 and 12, four workers, 64 proposals, a 1,500-snapshot cap,
20 million proposal-program ticks and a 20-minute backstop. It continues after
completion without trimming. Refinement uses the same baseline seed-11 winner
for both methods, optimizer seeds 11 and 12, and two million requested ticks
including replacement, prefix, suffix and verification work. A missing starting
completion is a missing refinement task, never a silently substituted easier
route. Prior learned checkpoints are absent from this host, so the executable
baseline is the current unlearned default; historical learning results are not
treated as a contemporaneous control.

The primary measures are completion coverage over **all attempted runs**, then
paired completion frames among common successes. Always retain the underlying
per-case table; a median over successful routes alone can reward losing hard
cases. Checkpoints at 2M, 5M, 10M and 20M show when a useful route becomes
available. First-completion cost, refinement savings, native stops, setup work,
elapsed pipeline time and Dolphin parity are separate measures. Target counts on
failures diagnose discovery progress but do not substitute for completing a run.
Human/TAS ratios are descriptive until rules, timer conversion and relevant
exploits have been checked. Two seeds do not support confident significance or
generalization claims; repeat promising effects on new seeds and pairings before
promotion. This follows the evaluation concern in
[Agarwal et al.](https://arxiv.org/abs/2108.13264): small-run point estimates can
hide substantial uncertainty.

An accounting audit found that `Search.stats['program_ticks']` excludes splice
suffix evaluations, snapshot reconstruction and some calibration work; durations
before native stops can also be unknown. The discovery cap is a reproducible
**proposal budget**, not equal total simulator cost. Portfolio arms must charge
their probes and all losing arms to that budget and report auxiliary costs.
Elapsed times include overhead but share a host with other experiments. A common
meter at the native transport boundary is needed before claiming end-to-end
compute efficiency. The refinement experiment separately meters requested work,
so its budget is not numerically comparable to discovery ticks.

Three mechanisms are tested in isolated worktrees:

| Experiment | Hypothesis | Decisive failure |
|---|---|---|
| Fox specialist mixed with generic movement | Calibrated Fire Fox steering and Illusion commitments expose useful movement that short generic proposals undersample; one character's mechanics transfer across courses. | Faster discovery without faster completed routes, or gains confined to one pairing/seed. |
| Trajectory-chain refinement | Retiming and replacing airborne as well as grounded segments can preserve useful movement chains while removing slack. Position, momentum, resources, contact and phase rank candidates; full-tail completion decides acceptance. | It cannot improve beyond existing grounded shortcut proposals under the same metered refinement budget. |
| Co-break-informed constrained restart portfolio | Sets broken together by simulated programs choose alternative opening constraints, alongside an unrestricted restart arm. The measured default already allows every target order. | Probe and restart costs consume more opportunity than diversification recovers, or completion coverage falls. A benefit from the unrestricted arm does not establish value from grouping. |

#### Completed feasibility results

The three Astra/high implementations remain opt-in on `codex/route-specialist`,
`codex/route-meso` and `codex/route-macro`. None is justified as a new default.
The shared [evidence package](route-quality-v1/) preserves the baseline
metrics, progress curves, first/best input routes, refinement controls, comparison
records and capture qualifications. Raw archives and capture runners remain in
`local/`; branch commits preserve each implementation and its detailed report.

The default completes **12 of 14** discovery attempts. Both failures reached nine
broken targets: Ganondorf/Yoshi seed 11 and Mario/Fox seed 12. All 14 receive the
full proposal budget, with round overshoot recorded, and have zero native stops.
Continuing search after the first completion materially improves the route; these
are best-at-budget results, not first-solution times.

| Pairing | Default frames, seeds 11 / 12 | Fox specialist | Constrained portfolio |
|---|---:|---:|---:|
| Fox / Fox | 1321 / 1126 | 1216 / 1784 | 1923 / 1266 |
| Fox / Marth | 1327 / 1490 | 1144 / 1708 | 1415 / 1179 |
| Falco / Falco | 837 / 673 | outside applicability | 804 / 640 |
| Mario / Fox | 1618 / failed | outside applicability | 1833 / failed |
| Ganondorf / Yoshi | failed / 1178 | outside applicability | 1447 / 1325 |
| Pichu / Luigi | 348 / 422 | outside applicability | 397 / 673 |
| Samus / Marth | 1401 / 1779 | outside applicability | 1307 / 1331 |

**Character specialization:** two wins and two losses across the two Fox pairings;
median paired candidate/default frame ratio **1.0334**, or 3.34% slower. Both
seed-11 wins are Dolphin matched, but the seed-12 regressions are larger than the
wins. Motion audits confirm the extra Fire Fox commitments actually execute in
both wins and losses; use of a recognizable technique is not evidence of useful
routing. Calibration costs 1,240 additional ticks across four runs. Unsupported
fighters retain the generic stream, checked separately; they are not four more
successful specialist tests. This rejects promotion of the tested fixed mixture,
not the broader idea of character-specific controllers.

**Macro portfolio:** 13 of 14 completions versus the default's 12 of 14, with **5 faster and 7 slower** paired completions. The median paired
frame ratio is **1.0953**, or 9.53% slower. It gains the Ganondorf seed-11
completion, loses no completed pairing/seed, and both methods fail Mario seed 12
with nine targets reached. The probe and every losing arm consume the
20M proposal budget. Fox/Marth seed 12 wins through the genuine two-target opening
set `{1,2}`. Several other useful outcomes come from the unrestricted restart or
singleton constraints; Ganondorf seed 12's final singleton winner also beats its
multi-target arm. Restarting, compressing the archive into probe frontiers and
constraining openings all change together. A matched restart-only control and a
random-group control are needed to attribute any benefit to co-break structure.
The witnessed sets also omit alternative attacks from a common launch state, so
this experiment does not evaluate the full attack-cover proposal below.

**Meso refinement:** in both the frozen requested-work panel and a separate
observed-work follow-up, chain refinement versus grounded shortcuts has **3 wins,
1 loss and 8 ties**. All 48 outputs cold-replay; there are zero native stops.
The observed follow-up equalizes actual simulated work much better: the requested
panel used 20.20M observed ticks for chain versus 15.96M for grounded; the follow-up
uses 23.96M for each arm across its 12 runs. Ganondorf's unavailable seed-11 input
remains unavailable even though seed 12 later completed. The Mario result is
useful but narrow; the other improved pairing, Samus, saves only four frames.

| Fixed seed-11 input | Input frames | Chain, observed 2M, optimizer seeds 11 / 12 | Standard trim, observed 2M | Standard trim, observed 10M diagnostic |
|---|---:|---:|---:|---:|
| Fox / Fox | 1321 | 1321 / 1321 | 1321 | 1306 |
| Fox / Marth | 1327 | 1327 / 1327 | 1327 | 1324 |
| Falco / Falco | 837 | 837 / 837 | 837 | 831 |
| Mario / Fox | 1618 | 1539 / 1592 | 1618 | 1488 |
| Ganondorf / Yoshi | unavailable | — | — | — |
| Pichu / Luigi | 348 | 348 / 348 | 339 | 339 |
| Samus / Marth | 1401 | 1397 / 1397 | 1396 | 1374 |

Standard trim is deterministic, with one run per input; duplicating it across
seeds would invent replication. At 2M it beats chain on Pichu and Samus, loses on
Mario and ties on three inputs. At 10M it improves every available input, but
that fivefold allowance is a **budget diagnostic**, not a matched comparison.
Falco and Pichu stop below that cap after a pass with no improving edit. Several
other scans exhaust their budget partway through a pass. In particular, the
2M no-change Fox, Marth, Falco and Mario scans advance only 313, 271, 439 and 218
scene ticks respectively. Those zeros do not establish a local optimum or show
that existing trimming is ineffective. The chain neighborhood instead fixes the
original suffix and target order, and has no extra neutral settling tail; these
constraints can reject useful local improvements.

These experiments are not project records or an end-to-end victory over the
existing pipeline. A stronger same-origin Falco incumbent from ordinary search
with interleaved trimming cold-replays at **581 frames**, faster than either
no-trim discovery arm. Its seed, worker count and unmetered trim cost differ, so
it supplies incumbent context rather than a fair paired control. The current
host lacks the previously trained navigator checkpoints. No conclusion here
compares these prototypes against that learned policy, and none demonstrates
closing the RTA/TAS gap.

Eleven selected routes match their intended inputs and Dolphin terminal state:
five default controls, two specialist wins, two portfolio routes, the 1,539-frame
Mario chain route and the 1,488-frame Mario trim diagnostic. Eight have additionally
passed full qualified references on optimized and sanitized builds and are
registered in the ratchet. Other routes remain native predictions. Native cold
checks and sanitizer agreement are reported separately from Dolphin parity.

The initial baseline coordinator was deliberately handed off after six completed
jobs to reuse freed capacity; no active native attempt was interrupted. All
remaining runs retain their frozen per-run settings. Host concurrency changed,
so pipeline seconds are secondary, not controlled CPU comparisons. A later trim
launch accidentally selected an occupied output directory; preservation guards
rejected it before simulation. Original per-case reports/routes were intact, and
aggregate/log recovery is documented in `trim-launch-recovery.json`. All reported
trim experiments executed the frozen v1 control. Reporting-only v2 changes now
record partial versus completed scans explicitly and retain cold-replay errors
as unverified attempted slots; they do not alter the measured algorithms.

These experiments test mechanisms, not complete architectures. The following
proposals remain distinct follow-ups, with explicit evidence needed:

1. **A repertoire of fast transitions for each fighter.** Generate short
   navigation tasks from exact reachable snapshots and retain several fast
   outcomes distinguished by exit momentum, jump resources, contact and target
   sets. A universal planner asks for an arrival context; the fighter layer
   proposes executable transitions. This is an application hypothesis inspired
   by [MAP-Elites](https://arxiv.org/abs/1504.04909), not evidence that adding more
   archive bins will help: velocity bins and mined macros already had negative
   results here. Compare alternative arrival contexts on their actual downstream
   completion cost, including repertoire construction and transfer to new courses.
2. **Learn cost to finish from improved routes.** Train on best known routes,
   remaining-target masks and arrival context, with elapsed frames as the cost.
   The current critic features contain a remaining-target count and one target's
   features; a finish-cost model needs the identities and positions of the
   remaining targets. Equal counts can describe very different remaining tours.
   A short goal-reaching controller can serve as a proposal generator, but its
   success rate is not the objective. Hindsight goals can recycle failed probes
   ([HER](https://arxiv.org/abs/1707.01495)); they must retain real resource and
   stage-phase context and cannot be relabelled into invented full completions.
   Compare best route at fixed online budget, then separately account for training
   and data-generation cost amortized over the declared number of pairings.
3. **A state-dependent attack-cover planner.** Store witnesses connecting launch
   contexts to target subsets and resulting landing/recovery contexts. These are
   directed, resource-dependent transitions, not distances in a target-position
   travelling-salesman problem. Probe promising launch regions and use the graph
   to propose orders, then execute and verify every edge. Compare against the
   simple empirical groups before adding a learned graph model. Enforcing a
   particular breaking move needs attacker/event provenance: the fighter's motion
   when a delayed projectile hits is not proof of the breaking move.
4. **Phase-aware state abstraction and guidance.** Keep exact simulator snapshots
   as the execution state; use compact descriptions only for selection. Extend
   target and geometry predictions beyond the current 1,000-tick clamp and score
   moving platforms at arrival time. Fighter features include animation frame but
   collapse motion identities into six categories; test character/action-phase
   features for commitments whose control windows differ within one category.
   Do not merge an earlier low-momentum arrival
   with a later useful launch merely because their position cells agree. Test
   selective context diversity and phase-aware guidance separately on moving and
   static controls, accounting for the extra probes and memory.
5. **A two-stage quality curriculum.** Discover diverse completions, optimize
   them, then distill the improved transitions and routes. Preserve alternate
   orders and terminal contexts rather than only the fastest local target break.
   The existing exact-snapshot archive already has the return-and-explore
   structure of [Go-Explore](https://www.nature.com/articles/s41586-020-03157-9).
   Synthetic tasks should target observed failures such as dead ends, long
   commitments and platform phase, with real-course quality as the acceptance
   criterion. The current panel becomes development data once its results guide
   changes; subsequent claims need untouched pairings and seeds.

#### Recommended sequence

1. **Establish the practical quality/compute frontier.** Meter all native
   execution at the transport boundary, including restores, calibration, rejected
   suffixes and validation. Record requested and observed ticks plus unknown-stop
   charges. Compare uninterrupted discovery, scheduled restart, interleaved trim
   and a discovery/refinement allocation sweep from identical origins. Include
   the strongest available incumbents. This makes budget allocation a measured
   decision and prevents a new proposal mechanism from winning against an
   artificially weak no-trim baseline. Keep wall time and peak memory alongside
   simulator work; neither replaces route frames or failure counts.
2. **Build conditional fighter transitions, beginning with Fox.** Use reachable
   snapshots to pose short arrival tasks; optimize timing, retain several exit
   contexts, and verify their continuation value. Test generic-only, fixed-mixture
   and context-selected options with construction cost included. The observed
   specialist losses argue against merely increasing special-move frequency.
   For refinement, first isolate neutral-tail allowance, then local replanning,
   before combining them with new proposal families. Success means shorter whole
   routes on untouched courses without losing completion coverage, not better
   local landing accuracy.
3. **Separate macro diversification from clustering.** Hold probe seeds,
   restart count, archive initialization and total work fixed; compare unrestricted
   restarts, random opening sets and witnessed sets. Only then add witnesses at
   intermediate launch contexts and state-dependent attack-cover edges. Log the
   actual target-breaking attacker/event before imposing move-specific break
   conditions. Evaluate full downstream completion and saved frames, not group
   frequency, number of graph edges or locally broken targets.
4. **Train on the quality objective after improving the oracle.** Generate and
   refine complete routes, then train a character-conditioned controller and
   finish-cost model using the actual remaining target set, action phase,
   resources and stage phase. Test actor proposals and value-based selection
   separately. Extend moving-stage guidance beyond the 1,000-tick clamp as its
   own ablation; this panel's short Pichu routes do not adequately test that
   limitation. Synthetic stages should reproduce observed routing failures and
   share the same quality labels. Report data generation/training cost separately
   and amortized over a declared number of uses.

Freeze the next panel before tuning: retain this one as development data, add
untouched vanilla, mismatch and moving-hazard pairings, and expand independent
search seeds. Report each pairing's completion count and conditional frame
ratios, distributions of paired changes and uncertainty across pairings; avoid
pretending that two seeds on one course establish transfer. Use best-so-far
quality curves over **fully metered work** and a fixed wall-time view to show
anytime tradeoffs. Keep failures outside timer averages and visible in coverage;
report native-stop or validation errors separately from gameplay failures.
External record gaps become acceptance context only after exploit/rule and timer
compatibility are annotated. Do not replace this set of measures with a single
weighted reward that can conceal lost completions.

### Earlier roadmap

Reordered 2026-10-28 with the user: the goal is a system that trains itself to
discover routes and then make them faster, judged against the standard of
human real-time runs and tool-assisted runs. Efficiency stays on the list
because every later step pays for it, but it no longer leads. The learned
navigator so far makes finding a route cheaper (0.24 of the default's cost on
held-out stages, 0.53 on real courses); nothing learned yet makes the route
faster, and route time is where the gap to the standard lies (Fox 15.28 s
refined against the 7.3 s human route; discovery routes 22-47 s).

1. **Make route time the measured objective.** Route frames become a ledger
   cost beside branch ticks (`compare --cost frames`), and a reference suite
   of real pairings carries the standard per pairing
   ([`references.py`](../native/references.py): the registered human recordings,
   the user's record and tool-assisted sheets, each by provenance), and every
   run reports a ratio to the standard. Built 2026-10-28: ledger rows carry
   the route's `centiseconds` and the run's `objective`, `ledger.py compare
   --measure centiseconds` pairs arms on route time, and suite WT
   ([`bench-WT-v1.json`](../native/puzzles/bench-WT-v1.json)) searches suite
   W's pairings for time (no first-solution stop, two shortcut passes). Not
   yet run.
2. **Learn from refined routes, not first routes.** Demonstrations and the
   backward curriculum come from first completions. Run `--improve` with the
   navigator on solved training stages to label each with its best known
   route (frames, run, policy hash), refreshed whenever a run beats it, and
   train on those (`rl_train.py --routes best`): the reward already charges
   ticks, so the policy chases time once its targets are fast routes. The
   same relabel loop, pointed at a second label. Built 2026-10-28, not yet
   run; the first experiment is improve with navigator 03 over the solved
   training stages, retrain, then suite WT against the default.
3. **A time-to-go critic for the whole route.** The pick critic failed on
   first-break advantages, a weak label. With best-known routes the label is
   frames from a state to the finish, which is what a search optimizing time
   needs for selection and pricing. The critic gets its second trial there.
4. **Expressiveness ceilings, found by failure.** Ganondorf's fourth Yoshi
   target and the Young Link tube are commitment chains no arm finds; records
   are built from such chains plus wavedash, waveland, wall-jump and
   momentum techniques the grammar can express but rarely samples. Each
   ceiling becomes a stress item; the fix pattern is the apex chain's: give
   the sampler a way to propose it, let the learner weight it. Server-timed
   waits for one-frame windows are still unbuilt.
5. **Long-route infrastructure.** The target track and guide freeze at tick
   1,000 (`TRACK_TICKS`) while routes run to 2,800, and rays on moving
   platforms are up to 60 ticks stale; both bite harder as routes get longer
   and tighter. Moving-aware pricing (a time-indexed floor field, hazards
   priced as walls or boosts) belongs here.
6. **Multi-fighter.** Phase 6 of the learned-navigator plan: trained fighter
   embedding, Falco and Samus held out. Fighter coverage is the ceiling after
   the above; a Fox-only navigator is zero-shot elsewhere.
7. **Efficiency, kept warm.** Observation features in the C-side reply (about
   twice the training rate), the archive-growth slowdown, the native fan-out
   hub past about 13,000 decisions/s, separate discovery and refinement
   budgets with incremental trimming and splice-back.
8. **Evidence and the native-bug fuzzer.** Sample routes from every new
   pairing captured on the host (`route_capture.py`), import, fix and raise
   floors. A faster route is a prediction until its
   capture matches.
9. **Virtual-stage completeness.** Rotating and scaling platforms, spline
   tracks, and a human-possible filter so an unsolved stage is a meaningful
   negative.
10. **Deferred:** tick-level sequence model, GPU search, distributed search,
    the canonical clock as a route degree of freedom.

Tool-assisted parity is not promised: such runs exploit frame-exact RNG and
physics the search rediscovers from inputs, and the last tenth of a route is
where refinement cost explodes. Matching human records on most pairings is
the realistic medium-term target; closing on tool-assisted times is judged per
course by the ratio of step 1.

Cold-replay successful witnesses across optimized and sanitized builds. Submit
representative breakthroughs and suspected deviations for capture
(`route_capture.py submit`), import results, fix mismatches and register matching cases and floors. Learning is not a
prerequisite or a validation gate; snapshot search and exact simulation stay the core.

## Route refinement in policy space (2026-11-10)

Whole-course and per-segment reinforcement learning on one pairing
([design and verdicts](../navigation-search.md#segment-controller-and-table-2026-11-10-to-2026-11-13)).
Host: the devbox (16 cores, 32 threads, no GPU), torch on CPU. One seed (0) per run;
runs shared the host with each other, so wall time is context and decisions are the
budget. Outputs are under ignored `local/course/` and `local/tour/`; each `log.jsonl`
opens with its arguments and the executable's hash. Training used
`build/host-09/native-gate`, which predates the route server's silhouette reply; routes
were cold-run and captured on a current build (`build/host-10`).

Ganondorf on Fox's course (`gx-cal-01` origin; lineages or seeds `gx-first-complete-01`,
2700 frames, and `ev4-gx-transition-s5603`, 1497, both plain search output):

| Run | Code | Workers x episodes | Decisions | Hours | Result, frames |
|---|---|---|---:|---:|---|
| `course/gx-01` | d8ab2aeb5, no goal layer | 28 x 36 | 177.7M | 1.90 | 1927 and 1314; last adoption at 162M |
| `course/gx-02` | goal head, no forced exploration | 28 x 36 | 7.7M | 0.09 | stopped: goal entropy 1.39 to 0.10 nats by iteration 49 |
| `course/gx-03` | 292eeece4, a tenth of goals uniform | 28 x 36 | 13.7M | 0.17 | stopped to run two arms side by side |
| `course/gx-04-goals` | 292eeece4 | 14 x 72 | 112.0M | 2.00 | 1620 and 1327; flat from 67M; ended by the two-hour background limit |
| `course/gx-05-frontier` | 292eeece4, `--frontier-share 0.5` | 14 x 72 | 48.4M | 1.30 | 2694 and 1490; stopped |
| `course/gx-06-frontier` | df37a130e, gated frontier, resumed from gx-04-goals at 77M | 9 x 112 | 30.2M | 0.71 | 1620 and 1327, no frontier episode beat the route; stopped |
| `tour/gx-01` | 69390dbc8, controller from gx-04-goals at 77M | 20 x 50 | 22.1M | 0.39 | 1294 (1376 at 17 s, 1294 at 593 s) |
| `tour/gx-02` | eb3daa6b7, continues gx-01 | 20 x 50 | 26.0M | 0.52 | 1291 |
| `tour/gx-03` | f9961cf1a, safe bound and goal weights by success | 20 x 50 | 12.7M | 0.27 | 1291; 145 entries |
| `tour/gx-04` | 07ab89b00, trials by arrivals taken | 20 x 50 | 33.3M | 0.72 | 1288; 207 entries |
| `tour/gx-05-portfolio` | 07ab89b00, the twenty automated search routes as seeds | 20 x 50 | 59.1M | 0.90 | 1288; 112 seeded entries, 417 at the end |

Each tour run continued the one before from its policy and best route, so the tour's
controller has seen the 77M decisions of `gx-04-goals` and the tour runs above it.
Greedy and tempered play of the `gx-01` policy from spawn (600 episodes per
temperature, 1.0 to 0): 2089 to 2126 ticks median against lineages of 2052 and 1439,
no completion within the faster lineage's deadline at any temperature. `trim.py` on
the 1314-frame route (one pass, three workers): 1309.

Break ticks (slot@tick): steered 745-frame route `1@131 2@141 5@218 0@335 3@497 4@565
6@771 7@801 8@845 9@869`; `course/gx-01` 1314 `1@132 5@148 2@283 3@531 4@660 7@940
8@980 9@1023 0@1160 6@1438`, the search's own inputs through tick 1023; `tour/gx-04`
1288 `1@132 5@148 2@283 4@457 3@499 0@728 8@1018 9@1061 6@1350 7@1412`. In
`tour/gx-04`'s table target 6 as a goal never succeeded from the entries holding
targets 0 to 5 (2,388 trials at tick 728) or 1 to 5 (2,100 at tick 498), and succeeded
from 31 of 74 entries tried, all with 7, 8 or 9 broken. A goal search from the 1288
route's tick 728 (`search.py --goal 6 --any-order`, four workers, eight minutes, seed
11; `local/search/gx-edge-728-to-6`) broke 7, 8 and 9 and not 6.

Captures (all `matched_terminal`): `course-gx-01-l1-1314`, `course-gx-01-l0-1927`,
`tour-gx-01-1294`, `tour-gx-04-1288`. Registered runs: `course-policy-1314-01`,
`tour-1294-01`, `tour-1288-01`.

Ganondorf on Pikachu's course (`ganondorf-on-pikachu-cal-01`, calibrated this day with
Kirby's, Captain Falcon's and Ice Climbers' courses, all matching 240 ticks; seed route
`local/search/ganondorf-on-pikachu-s11`, 2055 frames at twenty minutes on four workers;
the same search on Kirby's course reached nine targets):

| Run | Code | Workers x episodes | Decisions | Hours | Result |
|---|---|---|---:|---:|---|
| `course/gp-01-goals` | df37a130e | 9 x 112 | 53.7M | 1.13 | 2036 frames; 86% of episodes end in a death; stopped |
| `tour/gp-01-scratch` | eb3daa6b7, untrained controller | 6 x 168 | 77.0M | 1.90 | 2055; eight targets by tick 864 (seed 1508), nine and ten unchanged; 178 entries |
| `tour/gp-02-transfer` | eb3daa6b7, controller from gx-04-goals at 77M | 6 x 168 | 78.6M | 1.90 | 2055; nine targets by tick 1411 (seed 2100), ten unchanged; 73 entries |

Defects found by the runs and fixed in the commits named: a goal head that collapses
without forced exploration; a frontier that floods training with starts the policy
fails from; tour completions recorded at the last break instead of the terminal tick,
which could not be adopted and held their key; a barren-entry rule that dropped the
seed route's own states under an untrained controller; a pruning bound that was an
estimate; trial allocation by success.

## Tour runs to the RTA records (2026-11-11 to 2026-11-13)

The tour of the entry above, continued on Ganondorf's five pairings without a TAS
record until each was under its RTA record. Runs were resumed and patched between
sessions, so a run's lineage spans several commits; each `log.jsonl` opens with its
arguments and executable hash. Outputs under ignored `local/tour/`.

| Course (RTA, frames) | Best, frames | Run | Last steps |
|---|---:|---|---|
| Fox's (747) | 736 | `tour-736-01` | tour `gx-19-best`; whole-order episodes on the best route's order (`--order-share`) |
| Pikachu's (725) | 724 | `tour-724-01` | tour `solo-07-pikachu`, one course per trainer |
| Kirby's (763) | 752 | `tour-752-01` | tour `isle-19-kirby` (799), `rl_tour_dig.py` sweeps, `trim.py` |
| Captain Falcon's (682) | 681 | `tour-681-02` | tour `isle-19-captain-falcon` held to `--require` orders (735), dig sweeps (683), `trim.py` |
| Ice Climbers' (810) | 809 | `tour-809-01` | tour `isle-26-ice-climbers` (815), dig sweeps, `trim.py` |

All captured and `matched_terminal`. `tour-681-01` is the same time found by an
agent-aimed micro-search and is labelled so. What moved the tour, in the order it was
added: resource grades in table keys, plan-priced allocation (`Table.to_go`), chained
episodes (`--follow-share`), a position cell in keys, planned digs, whole-order
episodes, order-held runs (`--require`). Ice Climbers' went 841 to 809 in four hours
only once three fixes were in together: the guide built along the route's breaks
(`Guide.along`; a guide built from an idle run never saw the blocks the first up air
breaks), frame-aligned joins with one-tick leads, and lighter workers. Before those it
had looked tight to every tool.

## Frame-level search on TAS pairings (2026-11-14 to 2026-11-16)

Ganondorf on Bowser's, Donkey Kong's and Samus's courses, each against a recorded TAS
([design and verdicts](../navigation-search.md#frame-level-search)). Host: the devbox,
32 threads, 30 GB. One seed per result. Runs were stopped, patched and restarted as
defects surfaced, so a lineage spans code versions; each log's `start` line holds its
arguments and executable hash. Frames are ticks minus 125 on all three cases. Outputs
under ignored `local/tour/`. Builds: `host-10` to 2026-11-15, `host-11` (the `free`
condition) for Donkey Kong's first passes, `host-13` (route arena, `-mfma`) since.

Bowser's course (TAS 504, RTA 550; seed: the tour run `main-01-bowser`'s 663-frame
route after 25 minutes, itself from a 918-frame search route):

| Frames | Run | Step |
|---:|---|---|
| 603 | `beam-603-01` | two `frame_beam.py` passes along the tour route, `trim.py` |
| 556 | `beam-556-01` | `frame_orders.py`, its second pick `[7,4,9,0,8,2,1,6,5,3]`, two passes along itself, trim |
| 541 | `beam-541-01` | full hops (`7f175350b`) and riding a known route; pass from the sixth target, trim |
| 514 | `beam-514-01` | one pass with latent pads learned and two children kept per cell |
| 495 | `beam-495-01` | a second such pass (`beam-11-bowser`) |
| 491 | `beam-491-01` | `--swaps`: targets 2 and 3 swapped, one up air breaks both |
| 488 | `beam-488-01` | the full `--swaps` run (`orders-08-bowser`, about 4 h): pair 8/9 kept |

Donkey Kong's course (TAS 533, RTA 599; seed `local/search/ganondorf-on-donkey-kong-rp-s11`,
1481 frames; two moving platforms and target 1 moving, on a 300-tick cycle):

| Frames | Run | Step |
|---:|---|---|
| 645 | `beam-645-01` | the model's order searched whole (865 ticks), a band-2 pass (787), a pass with riding by trial (`4e1dd7da7`) |
| 632 | `beam-632-01` | the last three targets searched twice with a band of three |
| 560 | `beam-560-01` | `orders-03-dk`, third pick `[2,0,9,8,4,6,7,3,5,1]`: 812, 688, 685 ticks |
| 553 | `beam-553-01` | a beam-1000 band-2 pass (`beam-02-dk`) |
| 549, 546 | `beam-549-01`, `beam-546-01` | `orders-06-dk`, moves from the best routes (right side first): 710, 678, 674; a beam-1000 pass 671 |
| 545, 542 | `beam-545-01`, `beam-542-01` | a band-3 pass in the arena (`8d71564d8`), then `trim.py --techniques` |
| 528 | `beam-528-01` | `orders-12-dk`, the model's pick `[0,2,9,4,6,7,8,3,5,1]`: 664, a band-2 pass 659, `trim.py --techniques` 653 |

First searches of three orders (848, 812, 865 ticks) refined to 778, 685 and 757: a
first search did not rank orders there. The left-first family ends on a double hit
that moving target 1 allows only from about tick 663. A pair's cost depended on where
the fighter stood at each end, which `Costs.chain` (a Viterbi over break places) now
models. The order model was poisoned by an unrefined seed's pairs until they were
kept out (now `--seed`).

Samus's course (TAS 583 frames, 9.72 s; RTA 10.57 s; seed
`local/search/ganondorf-on-samus-rp-s11`, 2796 frames). Two first tries
(`course-00-samus-first-try`, `-second-try`) stopped on the seed, shaft and pit faults
the design section describes. Then:

- `course-01-samus`, attended: restarted between rounds to take fixes, a known-redundant
  pass and the fourth round ended by hand. Rounds refined to 808, 726, 719 and 694
  ticks; `beam-584-01` (709, untrimmed) and `beam-569-01` (694) captured.
- `course-02-samus`, untouched: the loop as committed at 13:36 on 2026-11-16, from the
  same seed, `--hours 12 --rounds 10 --moves 1 --tries 1`, other settings default.

  | Round | Minutes | Refined (first, trim, pass, trim) |
  |---:|---:|---|
  | 1 | 137 | `[2,1,9,6,4,3,0,8,7,5]` 735, 735, 731, 731 |
  | 2 | 136 | `[9,6,4,2,1,3,0,8,7,5]` 701, 696, 693, 693 |
  | 3 | 135 | the same order, 691 (a search of `[9,4,6,...]` came back in it), no further gain |
  | 4 | 52 | nothing within 2% (734, 740, 762; one search given up) |
  | 5 | 116 | nothing within 2% (719 to 808 along themselves) |
  | 6 | 136 | nothing within 2% (716 to 787) |

  691 ticks is `beam-566-01`, captured and `matched_terminal`: three frames under the
  attended run, with the same order. Rounds 4 to 6 kept nothing and the loop ended on
  its idle rule at 01:30 on 2026-11-17, 11.9 hours in. In rounds 5 and 6, 5 of 12
  searches came back in an order other than the one asked (a band-2 pass swaps
  neighbours), one of them in the best route's own order at 719 ticks, and one in an
  order round 4 had already searched.

### Zelda's course: two targets out of reach (2026-11-17)

The next TAS pairing was Ganondorf on Zelda's course (TAS 9.72, RTA 10.95). The coarse
seeder had broken every target but the two high ones, 0 at (-0.7, 92.6) and 5 at (0, 60),
on either side of a pass-through platform at y = 80 that is open to the floors below only
through a forty-unit gap between two triangles whose undersides are ceilings at y = 40.
Two changes to the loop came of it, and no route.

- **Seedless start.** `frame_orders.py` without `--route`, and `frame_course.py` without
  `--seed`, start from the origin: every target, guide distances from where the fighter
  first takes input, a pace of a unit a tick until pairs are measured, and no time to
  beat. Run dry only.
- **A guide that knows the climb** (`frame_beam.py --lift`, `geometry.Field.climbed`):
  distances over cells and the height a fighter can still climb, which standing on a
  floor gives back, with a target struck only with the special unspent. A search for
  target 5 with the plain guide kept every state over the box (guide distance 48 at best
  from tick 120 to its end at 400); with the climbing guide the states went round by the
  side floors and got to 42. Neither broke it. Off by default until measured elsewhere.

What the engine allows, by exhaustive hand probes (diagnostics, not routes):

- Jumps and up-B from the box climb 90 units: feet at y = 56. Dark Dive has no hitbox
  when it catches nothing; with Ganondorf's feet at (0, 55.6), the target inside his
  body, nothing breaks. A capture of the up-B from the box (`diag-zelda-upb-01`) is
  `matched_interval` through all 230 ticks on Dolphin, so the port is not the gap.
- With both jumps spent his up-air reaches about 26 above his feet. In the gap, coming
  in under a triangle from an I-beam top, his feet are at most y = 28 by the time he is
  over the box, and below y = -10 if he keeps the double jump for the gap.
- From the far-left floor (open sky above) he clears the left triangle's apex at y = 86
  and is helpless there; he comes down to the platform's height at x = -37 at best, 25
  units short of its end.
- The course has no grabbable ledges (no line carries the ledge flag), Ganondorf cannot
  wall jump, and his airborne collision box stands 13 to 21 above his feet.

- Over the left triangle's peak the up-B carries him down above its inner slope and through
  the gap, past y = 60 at x = -27, still in the special and then helpless. A capture of that
  path (`diag-zelda-apex-01`) is `matched_interval` through all 420 ticks, slope included.
- Two searches led mostly by novelty (`--roam 0.8`, one for each high target, one with the
  climbing guide), 1,200 ticks of patience and about nineteen million expansions each,
  broke neither. Over the gap the highest any kept state stood was y = 41, in an air dodge
  after both jumps (helpless). These runs also found a bug: shares of the cut that come to
  more than the beam kept nearly the whole frontier (fixed).

**Correction, the same day: the high targets are reachable,** and the probes above were
wrong about it. The user described the record runs' way up: a running jump from an I-beam
top under a triangle, a back air in the jump so the ceiling is not bonked, a double jump
drifting clear of the triangle's corner, and an up-B onto the platform. Played by hand as
a diagnostic it lands on the platform at tick 316 and breaks target 0 at 365. Two things
had hidden it, and both were in the climbing guide, not the course:

- **A rise is spent where the fighter is.** The guide counted what a rising fighter's
  speed still carries it as climb it could spend anywhere, so a double jump begun under a
  triangle was as good as one kept for the gap. It is now spent straight up, as far as the
  way is clear (`Beam.toward`, `Field.headroom`).
- **A fighter lands by its collision box.** In Ganondorf's up-B the box's bottom rides about
  thirteen units over his feet: the line's up-B peaks with the feet at 66.9 and lands him
  on the platform at 80. The special's climb is now the box's (`frame_beam.landing`, 56.5
  units) and no longer the calibration's feet (41.9), by which every way up was out of reach.

With both, a search from the hand line's standing start at tick 204, nothing more of the
line given, broke target 0 at tick 430. The hand line is a diagnostic and nothing of it is
given to the loop, which was then started seedless from the origin.

### The loop on Zelda's course, seedless (2026-11-17 to 2026-11-18)

`frame_course.py --lift --target 707`, no seed, from the origin. The first search of the
model's first pick broke all ten at 842 ticks (`beam-zelda-717-01`, 717 frames,
`matched_terminal`), the two high targets by the climb onto the middle platform, landing
on its very edge and slipping off at once into an up-air: no landing lag, the search's
own counterpart of the record runs' teeter cancel. Best by round: 738 (1), 738, 738, 738,
738, 738, 734 (7), 734, 729 (9, `beam-zelda-604-01`, 604 frames, `matched_terminal`).

What the course showed of the loop, and what was changed:

- **A second pass by projection, not by the bar.** Orders whose first pass gained 60 to
  190 ticks were left there, 4 to 10% behind, because a second pass was allowed only
  within 1% of the best (`frame_orders`, the last pass's gain now projected).
- **Refining within 6%** (`--near 0.06`) for this run: a new order's first search and pass
  land well behind what refining makes of it, and at 2% none of them was refined.
- **Refills** (`frame_course --refills`): a round's search that ends while the others go
  on has its share taken by another; on this course searches often give up in minutes.
- **A wider margin in the second pass** (`--wide-delta 60`): the states first through a
  target retire the rest by a hoped-for figure for the target after, and here they were
  the ones that had spent the double jump the far target needed. One comparison: a pass
  of a 747-tick route came to 736 so, and to 740 with the usual margin.
- **The lead that is not one.** Passes along a route were 50 to 120 ticks ahead of it at
  the eighth target four times and finished level with it: the states first through
  were badly placed for the far targets beyond the I-beam stems. More of the beam ranked
  by ticks through the next target (`--through 0.5`) or by the next target's distance
  (`--onward 0.5`) did not change that (739 and 742 against 740 and 743). Open.
- **The order model is far from this course.** Its fit (a unit of climb priced like a
  unit across) knows nothing of the one tight climb every route makes, and its chain
  estimates ran 620 to 740 against first searches of 790 to 960.

Rounds 10 to 17 (2026-11-18), best 729 -> 720 (`beam-zelda-595-01`, 595 frames, 9.92 s,
`matched_terminal`); the TAS is 583 frames, so 707 ticks are needed.

- **The best route passed again was what moved it.** The 729 route, passed once more,
  came to 721 and trimmed to 720. The loop now passes the best again while its last pass
  gained a hundredth of it, in a round of its own before any search, and then at twice
  the beam up to 3000 (`--wide-beam`). At 1000, 2000 and 3000 the 720 route stayed 720:
  the passes agree it is a local optimum of its order.
- **Arrival floors** (`frame_orders`): the pairs into the high target had all taken 190
  ticks and more; untried ones were hoped at about a hundred. A floor under untried pairs
  into a target that three measured pairs have been slow to reach, the mirror of the
  departure floor.
- **Stale orders re-passed** (`--stale 0.03`). Prompted by the user's observation that
  an order as the records run it ([4, 2, 7, 8, 1, 0, 5, ...]) had kept pace to target 1
  and lost time on the climb, routes of other orders refined before the best existed
  were passed again with the best's ways: four such passes gained 0, 0, 3 and 0 ticks.
- **The climb lead that is spent on the way to target 3.** Re-passes of both left-climb
  families (733 and 740) climbed onto the platform 21 ticks sooner and lost all of it by
  target 9: the faster states break 3 from below and left in about 53 ticks after 5,
  leaving them on the wrong side of the right I-beam's stem, and reach 9 a hundred ticks
  later; the routes take 103 to 3 and 35 on to 9. The stretch 5 to 9 costs 153 either way.
  `--through-depth 3` (the leg after the next target priced from the side the state is
  on) kept 7 of it on one route (733 -> 726) and 2 on the other (740 -> 738). It is now
  the second of a lone route's two passes; the wider margin (`--delta 60`, about 2.7
  times the time) gained nothing in the same comparison and is off.
- **Refills and a lone pass of the best** made rounds one to five hours; a pass of the
  best alone, 50 minutes at beam 1000 and about two hours at 2000.

### Zelda's course: why eighteen rounds stood at 720 (2026-11-18)

Rounds 12 to 18 kept nothing sooner than 720 ticks (707 beats the TAS). The break ticks of
the kept routes set side by side, and stretches searched on their own, showed two things
the loop could not do. Neither was a move the search could not make.

**A committed move was judged by two ways of steering it.** A state that cannot act is
followed to where it can, and judged there. It was followed with the stick let go and with
it held hard toward its target. Ganondorf's climbing special rises for 48 ticks and its
landing decides the climb: within a unit of the middle platform's edge, facing off it, he
slides off and acts the next tick; a few units short he stands for 30. On the right-hand
climb (the 720 route) holding hard toward the target ends on the far edge, and the search
had it from the special's first tick. On the left-hand climb the same hold overshoots the
platform; the far edge takes half a stick for 36 ticks and then a full one, which no state
showed until the tick before the landing. Every route that climbed from the left turned
the special round on its startup, landed on the near edge and ran back across the
platform: 12 ticks, the dash dance and near-edge landing seen in the viewer.
`frame_beam --steer` follows such a state in the air five ways (let go, hard and half each
way). A search of that stretch alone (from tick 425 of the 733-tick route, beam 1000):

| | high targets (0, 5) | target 3 | seconds |
|---|---|---|---|
| route | 544, 552 | 655 | |
| stretch, unsteered | 530, 537 (left of the platform) | 589 | 763 |
| stretch, `--steer` | 532, 540 (right of it) | 576 | 1277 |

**An order was searched once.** The stretch reached target 3 at 589 against the route's
655 with no change at all, by falling inside the right-hand beam. That is worth it only if
6 comes next and 9 last, and the route's order ends 3, 9, 6. The order that ends 3, 6, 9
had been searched in round 6, from the route of its time, and came to 768; by round 10
another order's route stood where it had stood with seven targets down 50 ticks sooner.
Nothing asked about it again: an order searched is passed over, a move is made only where
the model hopes better of it than of its base, and the model prices a pair at the best it
has gone from anywhere (target 3 from inside, then 9 as from outside), so it hoped more of
the order already kept. Sixty-one orders were searched in eighteen rounds; a third of the
host went to picks by hope alone, and the last seven of those were given up.

`frame_orders --joins` proposes, from the routes on disk, each order that joins one
route's way to a set of targets with another's way on from the same place (the same one
last, the two having stood within 12 units), hoped at the ticks the two took, and searches
it from the break before the junction. Keyed by the targets down alone the joins are
fantasy (a tail begun on the platform joined to a head that ends under the course, hoped
at 657); with the last target and the place they are three within 3% of the best: 721,
732 and 736 hoped.

From round 19 the loop runs with `--steer` and `--joins 2`.

Round 19 (240 minutes) made the three joins, one to a search:

| order | hoped | first search | along itself | refined |
|---|---|---|---|---|
| 4 3 6 9 0 5 8 2 7 1 | 721 | 720 | 717 | 717 |
| 4 8 2 7 1 0 5 3 6 9 | 732 | 729 | 720 | 720 |
| 4 8 2 7 1 0 5 9 3 6 | 736 | 737 | 737 | not refined |

717 is the best route (`beam-zelda-592-01`, 592 frames, `matched_terminal`), ten ticks
short of the record. The second took the left-hand climb onto the platform's far edge
unprompted (the high targets at 531 and 539, from 544 and 552) and 3 and 6 falling inside
the beam (581, 600); its last leg, from 6 over the beam's top to 9, is 119 ticks. A pass
of each with `--steer` gained nothing, as did the pass of round 18's 728-tick route.

Both routes' stretches searched alone at beam 2000 with `--steer` (the low targets to
target 1; the high targets to the end) came to the route's own ticks. What the search
makes of these two orders is what it has.

**A pair given up once stood for good.** The model prices a pair no route has taken by a
fit, and by what a search given up on it had spent. A first-round search, from the origin
with nothing learned, was given up after 361 ticks on the pair from the low right target
(6) to the one under the box (2); that became the least the pair could cost, and the
least of every untaken pair from 6. Asked directly, from the 720 route's break of 6, the
pair takes 31 ticks. For nineteen rounds no order that takes the right side's low
targets first and goes down from them was within 300 ticks of a pick: the model made such
an order 955 where its known pairs and that one stretch come to under 700. 36 of 100
pairs had been taken. `frame_orders --survey` asks about the others on their own
stretches; in the loop from round 21 (`--survey 20`, 51 pairs to ask).

Round 23 asked the 51 pairs (about two hours on three streams) and made three joins: 717,
720 and 722. With every pair measured the model's picks by summed pairs are worse, not
better: its first is the high targets from the spawn at 548, which its own reckoning by
where the fighter stands puts near 1000. The order hoped for above (the right side's low
targets, then down) is not sooner either: the two low targets do not fall to one move from
that side (2 at 31 ticks, 7 at 73), and by where the fighter stands it comes to 693 hoped
against 653 and 662 for the two orders kept at 717.

### Zelda's course: the records' opening, and three ways the search loses it (2026-11-19)

The records open 4, 2, 7, 8 with no special: a pivot, a hop back with an up air that
breaks 4, a slow fall to the left with an up air on 2, a double jump with a rising up air
on 7 that lands on the lower floor of the L, facing left, with both jumps back; then 8 by a
rising up air through its platform and one special over the beam. Every route here breaks
2 and 7 with one aerial at y -103, cannot jump until -134, and takes a special to 8's
platform and another over the beam. A hand line of the records' opening, in the search's
own pads, stands on the L's floor at tick 197 (4 at 108, 2 at 155, 7 at 192); the search
comes to that floor at 213 by a special. Searches begun from ticks of the hand line find
the landing from tick 131 on (floor at 194 to 199) and not from tick 124 or before.

Following the hand line's own descendants through a search (which pad was offered, which
child held its cell, what the cut made of it) found, in turn:

- **An aerial's last frames could not be coasted through.** On odd ticks every pad without
  a button was given with the shield, for the landing it halves. Once the aerial can be
  acted out of, the shield is an air dodge: a state there dodged, jumped or attacked, and
  never went on as it was. Fixed (the shield only while the aerial cannot be acted out of).
- **A niche keeps six.** Kept states are each niche's best `--per` (6) by each merit, and
  a niche is what a fighter is doing: every fall of a stage is one niche, so a search with
  77 children and a beam of 1000 cut the line's state. This is why passes at beams 2000
  and 3000 found nothing the pass at 1000 had not. `--per 48` and `--spread 12` (niches
  apart by place) each left the opening unfound.
- **Children that look alike and are not shared a niche.** The stick on a squat's last
  read tick sets which way the jump goes and shows a tick later; that child was level
  with every other squat on its frame and cut by chance. The niche now has the button
  held and the pad's latent rank.

With all three, the line's state is cut on its first tick in the air (tick 92): with the
niches wide enough to hold it, the stage's beam is full of states nearer target 4 by a
jab. The line is behind on every merit from there until the floor under 8, a hundred
ticks on (4 at 108 against 87; 2 and 7 one at a time), and what makes it worth it, the
jumps it has back, is in no merit. No setting of the cut tried keeps a line that long
behind. `frame_beam --floor` (a floor in the order as a place to stand on) draws the
search to the L's floor, by a special. Not found as of this entry; best 717.

**Found, with two more changes (2026-11-20).** A search of the opening set beside a line
that lands (the kept states nearest it, tick by tick) held that line's states to a tenth
of a unit for nine ticks and then kept only the same move at the same place falling fast
(2.6 a tick against 2.0). A fall and a fast fall were one niche, the fast one is nearer
any target below on every tick, and it took the niche whole, at any `--per`.

- **How fast a fighter falls is part of its niche** (half a unit a tick to a niche). The
  slow fall's states were then kept through target 2 and down to the double jump.
- **`--each N`: every niche's best N are kept before any niche has more.** With the falls
  apart there are more niches than the beam holds at six apiece, and the beam was filled
  by merit again: the slow fall, 11 ticks from target 2 against the fast one's 5, was cut.

With both (`--each 2`, beam 1000) the search of the opening from tick 84 stands on the
L's floor at tick 204 by the double jump (213 by the special before; the hand line 197),
and from tick 124 of the hand line at 197 (228 before). A share drawn at random by merit
(`--soft`), a wider `--per`, niches apart by place (`--spread`) and a wider `--delta`
each left it unfound.

It is found with the floor in the order (`--floor`). Without it the order's own search
comes to target 1 at 333 as before: the line by the floor breaks 8 six ticks later than
the special's and is behind at that break.

**And it is not where the record gains.** Carried on to target 1, the line by the floor
breaks it at 334, the special's line at 333 to 340: both stand on 8's platform at 245 to
246. The record's opening and this one come to the beam before the climb level, as the
user had said of an earlier route; the ten ticks to the record are in the climb and the
right side. The 717-tick route's last stretch (the high targets to the end) searched alone
with the new settings came to its own 716; a sweep of aerials on the fall after 9 breaks
6 three ticks sooner at most. Where the record is sooner there is not known.

A pass along Samus's course's 694-tick route with `--each 2` (20 minutes, the host to
itself) came to 693: no worse on a course already refined. On Zelda's, the stretches of
the 717-tick route searched alone with it: the last (from tick 500), 715, landing on the
L's floor by the double jump with no floor in the order (the target after is far above,
and the climbing guide then prices a state standing with its jumps back ahead of one
falling with a special) and wavelanding onto the platform above; the climb, one tick.
715 is the best route (`beam-zelda-590-01`, 590 frames, `matched_terminal`), eight
ticks short. A whole pass with `--each 2` held 4,000 states and made 40 ticks in ten
minutes on 28 workers: too slow to be a pass's default as it is.

**The record's splits (from the user, 2026-11-20)** set against the 717-tick route in the
record's order, at 60 frames a second from tick 125:

| | record | route | |
|---|---|---|---|
| teeter on the left beam after target 1 | 4.82 s, tick 414 | 412 | 2 ahead |
| edge cancel on the high platform | 6.55 s, tick 518 | 519 | 1 behind |
| slide off the right beam's top | 8.13 s, tick 613 | 617 | 4 behind |
| end | 9.72 s, tick 708 | 716 | 8 behind |

There is no move missing. The route loses three ticks on the climb (107 against 104), three
on the way down (98 against 95) and four on the last three targets (99 against 95). At the
record's pace from the route's own teeter it would end at 706.

Stretches searched alone since, each five to fifteen minutes with the host to itself:

- The climb at half the grain (`--grain 0.5,0.125`): the far edge at 518, the record's
  tick, and target 5 at 537 for 539. But three units further left, and the rest searched
  from there ended at 721: where the fighter is as it leaves is worth more than two ticks.
- The way down with `--each 2`: the kept states follow a hand line that wavelands onto
  the beam's top at speed and is off it at 614 (double jump two ticks sooner, four units
  higher, a shallower dodge) to within a unit, and are off at 616. One run in four had
  target 9 seven ticks sooner and ended no sooner; three did not have it again. A search's
  kept states turn on which kinds it tries whole again, which is drawn at random.
- A sweep of aerials after 9: target 6 three ticks sooner at most.

### Zelda's course: 703 ticks, under the record (2026-11-20)

`polish.py` searches a refined route again a stretch at a time at the dear settings
(`--each 2 --steer --lift`), judges each stretch two targets past its own, and searches
the stretches furthest ahead on to the route's end.

| route polished | screens | kept | |
|---|---|---|---|
| 715 (4 3 6 9 0 5 8 2 7 1) | 140 minutes, two at a time | 713 | `beam-zelda-588-01`, `matched_terminal` |
| 717 (4 8 2 7 1 0 5 3 9 6, the record's order) | 120 minutes, three at a time | **703** | `beam-zelda-578-01`, 578 frames, 9.63 s, `matched_terminal` |

The record is 583 frames (9.72 s). The 703 is the first stretch of the 717-tick route
searched on from the origin to the end: a whole pass at the dear settings, 100 minutes
beside two others. No order, input or floor was given it. The order is the loop's own
(round 23, a join). Its opening is the records' in kind: off the left of the box, 8 and 2
by one up air on a slow fall (142, 157), a double jump at y -114 and 7 by a rising aerial
(183), down on the L's lower floor (201), a jump and a waveland onto the edge of 8's
platform (230), and one special to the beam (293) where the route took two (309). Target
1 at 324 for 334; the rest is the route's own way, ten ticks sooner, and three more on
the last targets.

What it took, in the order found: the climbing guide (`--lift`); a committed move
followed five ways (`--steer`); known routes' halves joined (`--joins`), which made the
717; no shield in place of a plain pad once an aerial can be acted out of; the button
held and a pad's latent rank in the niche; how fast a fighter falls in the niche; and
every niche's best kept first (`--each`). The last two are what let a pass hold a fall
that keeps its height. The pair survey, the floor in an order, the drawn share and the
niches by place found nothing of it.

The screens ranked the stretch that led to it first only by chance of its 16 ticks at
its judging; two stretches with more (26 and 41 on the other route, 65 on this) were a
target taken sooner from a worse place. A whole pass at these settings is what found the
route, and took as long as the stretches together.

**The climb is still eight frames behind a hand-made one (2026-11-20).** The user's own
movie of the pairing (9.62 s) goes from the teeter to the air past the high platform in
98 frames; the 703 route takes 106. Its inputs, read from the movie: a standing full hop,
a back air nine frames after the squat begins, the double jump at 42 and the special ten
frames after that, from about x -23, left of the triangle's lower corner; the stick hard
over through the special's thirteen frames of hover, which carry it past the corner, then
at about 0.87 until it lands 44 frames on, at the top of its rise. The route's special
starts three to five frames later from x -18 and higher, rises past the platform and
comes down on it 48 frames on. Replayed from the route's teeter with the back air on A,
the movie's inputs top out 1.1 units low and 0.6 right of the platform. The search has
the stick at half and full and follows a committed move with the stick held one way; from
a special begun that early every such way overshoots or falls short.

The movie makes its aerials on the C-stick, which the game zeroes for a human in the
single-player modes (`gm_IsCurrently1PMode_inline`); the user runs it with the gecko code
`0416B480 60000000`, allowed for mismatch runs, and has left it out of the port for now.

**A spliced route, by hand (2026-11-20).** At the user's request: the 703-tick route to
its teeter (tick 403), the movie's inputs for the climb and the way down to the slide off
the right beam's top, and the last three targets searched from there. The movie's inputs
did not land as they were from the route's teeter; with the double jump one tick later,
the special two, and its steering refitted (hard over for 15 frames, then 0.72) it lands
at 503 and is in the air at 504 (the route: 509), and with the movie's way down is off
the right beam at 601 (the route: 606; the record: 613). The ending searched from there
takes 101 ticks where the route's own takes 96 from its own place a unit to the left, and
the route's inputs do not complete from here. 702 ticks, 577 frames, 9.62 s
(`spliced-zelda-577-01`, `matched_terminal`): one tick under the search's own 703, and
not a result of the search.

### What the Zelda work says of the system (2026-11-20)

What paid, by what it cost:

- Faults found by following a line known to be better through a search (which pad was
  offered, which child held its cell, what the cut made of it): the shield in place of a
  plain pad, the latent pad's niche, the fall's niche. No cost to a run, and each stands
  for every course. The follower is a scratch script; it should be a tool.
- Joins of known routes' halves: minutes, and made the 717 everything after began from.
- One whole pass at `--each 2`: 100 minutes, 717 to 703.
- Stretches searched alone, five to fifteen minutes: found nearly everything that was
  learned, and no route.

What did not: beams of 2000 and 3000 (the niche's cap was the limit), passes of routes
passed before, the stream that picks by hope, the pair survey (two hours, three joins no
sooner), a floor in the order, a drawn share, niches by place, and stretch screens as a
way to choose what to search whole (the stretch that made 703 was first by chance).

What located the work each time was something set beside the route from outside the
search: the routes' own break ticks beside each other, the record's three splits, a
description of one landing. Three numbers put the last eight ticks in three stretches in
a minute, after two days in which every stretch had searched as tight.

The host restarted twice under these runs. `/tmp` is in memory, and each process killed
by a restart left its route folder there: 1,300 of them held 9.5 GB.

### Yoshi's course under the record: 659 ticks, 534 frames (2026-11-21)

The first course run with the loop's tiers and tidy-up
([course-loop.md](../course-loop.md)), on a pairing chosen for its climb: the high
target is only just in reach of Ganondorf's full hop, aerial jump and up special. The
record is 8.92 s (535 frames, 660 ticks). Settings: `--lift --steer --near 0.06
--moves 1 --tries 1 --target 659 --deep 2`, from the `rp-s11` seed (1,290 ticks).

| Round | Minutes | What | Best after |
|-------|---------|------|-----------|
| 1 | 163 | three orders from the seed; `[3,4,9,1,6,2,7,5,0,8]` refined | 701 |
| 2 | 66 | that route passed again | 695 |
| 3 | 160 | three moves and three picks, every one begun from tick 104; nothing within reach | 695 |
| 4 | 248 | moves, picks and refills; the pick `[4,3,9,1,6,2,7,5,0,8]` at 684, again to 671, refined | 660 |
| 5 | 81 | six neighbouring orders, 661 to 670 and far behind | 660 |
| deep | 90 | the 660 route passed twice at `--each 2` (one pass 660, the other 659) | **659** |

`beam-yoshi-535-01` (660, level with the record) and `beam-yoshi-534-01` (659 ticks,
534 frames, 8.90 s) both match Dolphin through completion. The route goes to the high
target first: air dodge onto the left platform, full hop, aerial jump and up special
to the platform beside the target, an up air from a jump there (tick 218), an air
dodge onto the top platform, and the spawn-side target taken with a falling up air on
the way down (tick 302), which the first order had spent thirty-three ticks on before
the climb.

About thirteen and a half hours end to end, against a budget of a few. Where it went,
and what was changed during the run:

- **Every later search began at the first target.** A search of an order begins where
  the order parts from a known route, chosen as the tick from which the model expects
  the order to finish soonest; the model's pairs are each the best that pair has ever
  gone. Round 1's unrefined route had the first target thirteen ticks sooner than the
  refined best (which spends them on where it stands for the climb), so the sum said to
  begin there, and round 3's six searches each searched the climb again at a first
  search's beam: a move that differs in its last four targets took thirty-six minutes
  and came in at 728 against 695. `begin` now starts from the longest beginning shared
  unless a shorter one is expected to save 5% (`EARLY`). The same move order then took
  ten minutes and came in at 701. This is also why first searches on Zelda's course
  landed 4 to 10% behind their orders' worth.
- **Routes of orders already known were searched again.** A search takes targets out
  of turn, and three moves came back as the best route's own order from behind it, or
  as one order found twice by searches side by side. Each was searched again for half
  an hour. A first search that comes back as an order a known route has sooner, or one
  another search has claimed, is no longer searched again (`known_sooner`).
- **First searches far behind were searched again** (`--rough 1.3`): six routes 12 to
  18% behind stayed 12% behind. The loop's default is now 1.1.
- **The pick that won was the new ranking's.** `[4,3,9,…]` was the least through
  where the fighter stands among the orders least by their pairs' sum; its first
  search, from the origin, was eleven ticks sooner than the refined best.
- **The deep pass was worth one tick in ninety minutes**, and was the tick needed. Of
  its two passes one found nothing.

What held: no memory pressure (peak 13 GB of 30), no scratch folders left after two
stops of the loop and its end, a 45 MB folder (42 of it the one vocabulary), and the
fighter's vocabulary written back.

Where a search's time goes, measured after the run on a pass through the climb: 78% in
following states that cannot act (a child mid air dodge, aerial or special is run on
until it can, once for each of five sticks, for up to ninety ticks), 5% expanding and 4%
cutting. Four fifths of a tick's children cannot act, a third of those air dodges, and
nearly all of the following is of moves begun that tick. Steered from its second tick
only (`--steer-late`, now the default with `--steer`), round 1's two passes came to 707
and 702 in 41 minutes where they had come to 704 and 702 in 62, and a pass of Zelda's
717-tick route to 714 in 50 minutes where the same pass steered from the first tick
found nothing in 65.

The route's inputs: 419 changes of input in 659 ticks, 207 once pared of those that
change no later state ([`pare.py`](../native/pare.py), seven seconds);
`pared-yoshi-534-01` matches Dolphin through completion. A trim of the pared route
found what a trim of the route did, so paring is for reading a route, and the loop now
does it to its best route as it ends.

Seen and not acted on: after each of the first two targets the passes had states
that could act thirty to forty ticks sooner than the route's and were four ahead at
the target after, so the first state free to act is still judged by when and not by
where it is.

### Link's course: 598 ticks, 473 frames, 7.88 on the timer (2026-11-21)

The first run from a seed with every change the Yoshi run led to (the start-tick margin,
known orders skipped, one again-search, late steering, the paring at the end). The record
given was 8.58 s. Settings as on Yoshi's course, `--target 639`, from the `rp-s11` seed
(1,921 ticks). The loop reached the target in its first round and ended; it was begun
again from its folder with `--target 560 --hours 4` to see what further rounds find.

| Round | Minutes | What | Best after |
|-------|---------|------|-----------|
| 1 | 93 | `[3,9,7,2,1,6,4,8,0,5]`: first search 803 (12 min), again 638 (14), two neighbours that came back to the same order 628 (19), trim and two passes (38) | 621 |
| 2 | 102 | six order searches; the pick `[2,7,9,3,1,6,4,8,0,5]` at 628, refined | 613 |
| 3 | 44 | that route passed again | 602 |
| 4 | 44 | and again | 599 |
| 5 | 45 | six searches, nothing within reach | 599 |
| 6 | 56 | the same | 599 |
| deep | 62 | both orders' routes at `--deep-each 2` | 598 |

Captures matched through completion at each kept step: `beam-link-496-01` (621),
`beam-link-474-01` (599), `beam-link-473-01` and `pared-link-473-01` (598; 413 input
changes pared to 204). Seven and a half hours in all; 599 stood after 4.7.

What the run showed:

- The timer rounds a frame count down (496 frames reads 8.26), so the record's 8.58 is
  515 frames, 640 ticks: round 1 was 19 ticks under it and the end 42.
- Round 1 cost 93 minutes against Yoshi's 163 and ended far nearer its final route. One
  course cannot say how much of that is the changes and how much the course.
- The first order was not the best: the four opening targets taken `2,7,9,3` and not
  `3,9,7,2` were worth eight ticks at once and twenty-two refined. Round 1's two
  neighbouring orders both came back to the first, so only round 2 tried another.
- Passes of the same route kept paying: 613, 602, 599 in 44 minutes each. A pass is
  the cheapest progress the loop has once an order is settled.
- Rounds 5 and 6 and the deep pass spent 163 minutes on one tick.
- `--hours 4` was overrun by two hours: a round begun minutes before the cap ran whole,
  and the deep pass followed it. A round is now begun only with room for one as long as
  the longest so far, and the dearer tiers only inside the hours.
- Memory stayed under 10 GB, no scratch folders were left, the folder is 45 MB.

### Kirby's course: 794 ticks, 669 frames; no seed, then a refined seed (2026-11-22)

No record stands for this pairing; the mark was the system's own `tour-752-01` (877 ticks,
752 frames, from the earlier trainer and digs) and the RTA record is 763 frames. The
seeder never completed this course, so the loop was first run with no seed: the first
real run of that start. Settings as on Link's course, `--hours 6`, no target.

| Run | Minutes | What | Result |
|-----|---------|------|--------|
| No seed | 76 | two rounds, six orders: nine targets down by tick 691 at best, then every search 24 to 29 units from slot 9 until its patience ran out | no route; the loop ended on `--idle` |
| Seed `tour-752-01` | 22 | one round: three other orders, all cut as later than the seed; nothing kept and the seed never refined | no route (stopped) |
| The same, the seed a route of its own order | 297 | round 1 (87): the seed trimmed 875 and passed 798. Round 2 (57): passed again, nothing. Round 3 (68): eleven neighbouring orders, ten cut as late and one level at 798. Deep pass (85): 794 | 794 |

Captures matched through completion: `beam-kirby-673-01` (798), `beam-kirby-669-01` and
`pared-kirby-669-01` (794; 382 input changes pared to 181).

What the runs showed:

- **A target reached by a detour is not found from nothing.** Slot 9 sits boxed in at the
  bottom right. The seed's way in falls past it to 75 units below, spends the aerial jump,
  takes it back with a down special, jumps and up-specials into the box: 176 ticks, most
  of them going away from the target. A beam ranked by distance to go has no reason to
  keep those states, and nothing credits a jump taken back. On every course before this
  the seed supplied such a way; the loop's need of a seed is that, and not only a time to
  beat.
- **That leg was not improved either.** The breaks went from 118, 182, 241, 253, 382, 596,
  605, 638, 700, 876 to 114, 176, 231, 243, 347, 523, 532, 564, 617, 793: 35 ticks from
  the fall to slot 5 and 38 from the crossing to slot 0, and the last leg 176 ticks in
  both. The pass follows the seed's way there and has found no other.
- **A refined seed was never refined.** The loop refined only what its searches
  completed; a coarse seed is always beaten by the first search and a refined one by
  none. The seed is now a candidate of its own order (`frame_course.candidates`).
- **A start with no seed ends without a route** after `--idle` rounds; it is not asked
  again without end.
- **The order searches kept nothing in five hours.** Whether that is the order being
  right or every other order failing at slot 9 without a way in, the run cannot say: an
  order that takes slot 9 otherwise than last has only the seed's last leg to go by.
- One pass of a route from the earlier pipeline found 76 ticks: what that pipeline left
  was local movement, which is what a pass is for.

### Two faults in the guide, found on Kirby's course (2026-11-22)

What kept a start with no seed from slot 9 was the guide, not the search:

- **A target counted as reached through a wall.** Every open cell within `REACH` (12 units)
  of a target was at it. Slot 9 lies fourteen units inside a wall with a closed room on
  the other side, and the room's cells against the wall were at distance nought to four:
  every state went there. The way in is an opening in the underside of the box. A cell
  now counts if it joins the target's own cell through open cells within `REACH`
  (`geometry.Field.struck`).
- **The climb was measured under a roof.** `sim.Attributes` and `frame_beam.landing`
  measure from the spawn, and Kirby's has a ceiling: Ganondorf's aerial jump measured 4.3
  units for 19.9 and his special 15.6 for 56.5, so `--lift` had no way up for states with
  twice the climb the way took. The climbs are now the most measured for the fighter on
  any course (`frame_beam.unroofed`, a record beside the calibrations); a fighter whose
  only course has a roofed spawn is still measured short.

With both, the same start completed its first search (1,074 ticks, slot 9 last after a
290-tick leg) and its round came to 849 ticks (`beam-kirby-seedless-724-01`, matched):
the same first five targets as the seeded 794 at the same ticks, the last leg 217 ticks
for its 176. It ran on a third of the host beside Fox's loop (311 minutes), one round.

Strikes through walls, checked on the best route of eight courses (80 breaks, the
fighter's place on the tick before each): none was struck from within 12 units across a
wall, so the first fix prices no break of theirs differently. Nine were struck from 19
to 36 units where the guide has 58 to 104 units to go or no way (Yoshi's 2, Zelda's 2,
Samus's 2, Kirby's, Bowser's, Donkey Kong's): hits through walls and across gaps that
the searches found with the guide against them. The guide knows nothing of a strike's
reach through a line, before the fix or after; what it would take is where fighters stood
at the breaks they have made, priced as places to make for.

### Fox's course with no seed: 715 ticks, 590 frames (2026-11-22)

The earlier mark was `tour-736-01` (861 ticks, 736 frames); the RTA record is 747
frames. No seed (the seeder has none for this origin, `gx-cal-01`); settings as on
Link's course, `--hours 6`, then the same again from the folder. The course has hazards.

| Round | Minutes | What | Best after |
|-------|---------|------|-----------|
| 1 | 133 | `[1,2,4,3,6,7,8,9,0,5]` from nothing 864, again 808 (found as `2,1,...`); `[2,5,1,4,3,6,7,8,9,0]` 821, again 816; both trimmed (794, 811) and passed (791, 799) | 791 |
| 2 | 105 | other orders, nothing kept | 791 |
| 3 | 81 | both passed again: 790, and the second 799 to 729 | 729 |
| 4 | 61 | passed again | 725 |
| 5 | 66 | five orders cut; the best's own order searched 723, refined | 715 |
| 6, 7 | 24 | orders, all cut | 715 |
| deep | 62 | both routes; the second order's 790 to 784 | 715 |

Captures matched at each step, hazards and all: `beam-fox-666-01` (791),
`beam-fox-604-01` (729), `beam-fox-590-01` and `pared-fox-590-01` (715; 444 input
changes to 241). Its breaks: 109, 148, 191, 323, 357, 524, 586, 596, 629, 714.

- A start with no seed completed at its first search, the high target among them.
- **What a pass finds depends on what the vocabulary has learned on the course.** The
  second route's first pass left its leg from slot 5 to slot 1 at 114 ticks: the route
  breaks slot 5 falling past a ledge and spends 95 ticks on a double jump and special
  back up; broken at the same tick from where he lands on the ledge, the leg is 43. The
  deep pass found that (799 to 729), and so, run again, does the plain pass. What the
  first pass lacked was the round's learning: the searches of round 1 all learned into
  one copy of the vocabulary and that pass read another, as the fighter came to the
  course. The same pass from the same route, stopped at its fourth target:

  | Vocabulary | Setting | Third target | Fourth target (route 407) |
  |------------|---------|--------------|---------------------------|
  | as the fighter came to the course | plain | 172 | 394 |
  | after the course's searches | plain, seed 0 | 191 | 333 |
  | after the course's searches | plain, seed 1 | 191 | 333 |
  | after the course's searches | `--each 2` | 171 | 326 |

  The first row is the original pass tick for tick. A pass is the same pass run again
  (two seeds agree to the tick); it is not the same pass with another vocabulary. In
  every loop run before this the second route's pass, the second pass of a lone route
  and two of a later round's three order streams read copies that had learned nothing
  from the others. The loop now pools the copies before each round's searches and
  before its passes, which all read the pooled one (`frame_course.pool`).
- The runner-up order won. Two routes refined side by side is what kept it.
- Trim took 14 ticks from the first route (one to three on other courses), in ten
  minutes for its usual three.
- From round 2 on the Kirby retest shared the host: the minutes are not comparable.
- The legs from slot 1 to 4 (132 ticks) and 3 to 6 (167) stood through every pass.

### Pikachu's course: 761 ticks, 636 frames (2026-11-23)

The first run with every fix of 2026-11-22 from its start (the guide's two, the seed as a
route, the hours, the pooled vocabulary), alone on the host. The earlier mark was
`tour-724-01` (849 ticks, 724 frames); the RTA record is 725 frames. Settings as on
Link's course, from the `rp-s11` seed (2,658 ticks), `--hours 6`, then `--hours 4` from
the folder.

| Round | Minutes | What | Best after |
|-------|---------|------|-----------|
| 1 | 184 | three orders, each searched again: 866, 844, 882 (110 min); the last two trimmed (833, 844) and passed (824, 806) | 794 |
| deep | 76 | both routes at `--deep-each 2`: 777 and 820 | 777 |
| 3 | 50 | passed again | 765 |
| 4 | 46 | and again | 762 |
| 5 | 95 | neighbouring orders; `[4,8,3,2,5,0,9,7,6,1]` 774, and a join of it with the best 761 | 761 |
| deep | 63 | both, nothing | 761 |

Captures matched at each: `beam-pikachu-669-01` (794), `beam-pikachu-652-01` (777),
`beam-pikachu-636-01` and `pared-pikachu-636-01` (761; 487 input changes to 244). Eight
and a half hours; its breaks 106, 118, 234, 347, 388, 476, 539, 608, 702, 760.

- The order that searched slowest refined soonest: `[4,8,3,5,2,...]` was 882 to the
  other's 844 and came out 794 to its 821. Trim alone took 38 ticks from it. It was
  refined for being inside `--near 0.06` of the best, by seven ticks.
- The first run ended at 4.3 hours of its six with one round made: a round was begun
  only with room for one as long as the longest, and the first took 184 minutes. The
  first round is no longer that measure once there is another; alone, half of it is.
- All three of round 1's orders completed and were searched again, 110 minutes of
  searching for Link's 55.
- What the pooled vocabulary was worth is not known: no run of this course is without it.

### Where a raw route's slack comes from: beginnings inherited at a break (2026-11-23)

Trim takes one to three ticks from most routes; from Pikachu's best order it took 38
(882 to 844) and from Fox's first route 14. Of Pikachu's 38, about 25 lie in the first
125 ticks. That order, `[4,8,3,5,...]`, shares its first two targets with the round's
other routes and was searched from the tick the second broke (120): in the air, the
aerial jump spent on those two targets, which is how a route going on to slot 7 takes
them. The search again of the order began at the same tick; the first step free to touch
the beginning was trim, which took the jump out.

The same search to its sixth target, the vocabulary frozen, begun at the break and at the
tick the fighter left the ground for those targets:

| Begun at | Third target | Sixth target | Seconds |
|----------|--------------|--------------|---------|
| tick 120, the break | 268 | 572 | 553 |
| tick 84, standing | 240 | 543 | 592 |

Twenty-nine ticks for a fourteenth more search. An order is now begun from where the
fighter last stood able to act, up to 60 ticks before the tick the orders part at
(`frame_orders.standing`, `BACK`). Sixty and not further: on Yoshi's course searches sent
back to the first target searched the climb again at a first search's beam and came in
behind.

What it bears on besides trim: orders are chosen for refining by their raw ticks, and one
searched from another's beginning is behind by what that beginning cost it. This order
was refined by seven ticks of margin and won by 27; on Fox's course too the order behind
after searching was ahead after refining. Fox's 14 ticks were another thing: air dodges,
hops and fast falls a tick or two early or late, all along the route.

### Pichu's course under the record: 606 ticks, 481 frames, 8.01 (2026-11-23)

A course of moving platforms and targets on cycles; the record given is 8.08 (485
frames, 610 ticks). The first whole run with orders begun from where the fighter last
stood (`frame_orders.standing`). Settings as on Link's course, from the `rp-s11` seed
(2,241 ticks), `--target 609 --hours 8`, alone on the host.

| Round | Minutes | What | Best after |
|-------|---------|------|-----------|
| 1 | 132 | `[3,9,8,4,1,7,0,6,2,5]` 792, again 726; `[3,9,4,8,1,7,2,5,6,0]` 706, again 632, trimmed 631, passed 630 | 627 |
| 2 | 113 | `[3,9,4,8,1,7,6,5,2,0]` 634, passed 623; a second order 631 | 621 |
| 3 | 46 | passed again | 619 |
| 4, 5 | 78 | orders, all cut | 619 |
| deep | 68 | both routes at `--deep-each 2`: 606 and 622 | 606 |

`beam-pichu-481-01` and `pared-pichu-481-01` matched through completion (422 input
changes pared to 169). Seven hours and a third; its breaks 140, 159, 222, 231, 321, 328,
442, 539, 569, 605.

- The record fell to the deep pass, in the last hour: 13 ticks, nine of them on the leg
  from slot 6 to slot 5 (106 to 97). The plain passes of the same route had made 630
  from 631, 623 from 634 and 619 from 621.
- The route does not wait: past the opening the fighter never stands. Its time is four
  legs of 63, 89, 115 and 97 ticks.
- Every one of 25 orders searched opens with slots 3 and 9, and 11 end on slot 0, which
  lies twenty units from the spawn. Seven completed. The order model moves targets about
  in the middle of the best route; a route of another shape would have to beat a refined
  one at its first search to be kept, and none was asked for.

### What the deep pass found on Pichu's course, a plain pass finds too (2026-11-23)

The 619-tick route passed again, the vocabulary as the loop left it, everything else as
the deep pass that made 606 of it:

| Pass | Result | States held (median) | Expansions |
|------|--------|----------------------|------------|
| `--each 2` (the deep pass) | 606 | 2,830 | 43 M |
| plain, beam 1000 | 606 | 1,810 | about 32 M |
| plain, beam 1700 | 606 | 2,570 | 47 M |

All three reach the eighth target at ticks 531 to 533 for the route's 550. What made 606
was a pass more, not its kind. The loop had none to give: a best route is passed again
while its own pass gained a hundredth of it, that pass had gained two ticks (621 to 619),
and two rounds of orders followed that kept nothing. Those rounds' searches learned all
the same, and a pass reads what they learned; the route also differed by two ticks from
the one passed before, and which of the two mattered is not separated here.

The loop now passes its best route again once a round has searched orders since its last
pass (`frame_course.due`, `--relearn`). The deep pass's record is then largely that of a
pass made late: 13 ticks here, 17 on Pikachu's course straight after round 1, 64 on
Fox's where the pass before had read a stale vocabulary, one each on Link's and Yoshi's.
On Fox's stretch, the vocabulary the same, `--each 2` was seven ticks ahead of the plain
pass at the fourth target; that is all that is measured of the setting itself.

### Captain Falcon's course: 732 ticks, 607 frames (2026-11-23)

The earlier mark was `tour-681-02` (806 ticks, 681 frames); the RTA record is 682 frames.
Settings as on Link's course, from the `rp-s11` seed (1,679 ticks), `--hours 8`, no
target. Begun before `--relearn`, so by the rules of Pichu's run.

| Round | Minutes | What | Best after |
|-------|---------|------|-----------|
| 1 | 178 | three orders: 873, 746 and 736; the last trimmed 736, passed 732 | 732 |
| 2 | 208 | nine neighbouring orders, eight completed (736 to 775), most searched again; two refined to 735 and 736 | 732 |
| deep | 86 | the two soonest, nothing | 732 |

`beam-falcon-607-01` and `pared-falcon-607-01` matched through completion (456 input
changes pared to 260). Seven hours and nine tenths, the result standing from the third.
Its breaks 110, 287, 353, 421, 440, 522, 600, 615, 688, 731. Round 1 shared the host
with the Pichu passes at low priority; its minutes are not clean.

- Seventy-four frames under the earlier system's route, from one round.
- Three orders refined to within four ticks of each other (732, 735, 736), and eight of
  nine neighbours completed within six percent. A round is not bounded where its orders
  neither fall behind nor get ahead: each is searched whole and again, and the streams
  are refilled. Round 2 was three and a half hours for nothing kept.
- Every order opens with slot 5 and reaches slot 8 at tick 287: one leg of 177 ticks, a
  quarter of the route, the same in each.
- The best route was passed once by the rounds. With `--relearn` it would have been
  passed again after round 2.

### Captain Falcon's course stands at 732 (2026-11-24)

Under ten seconds is 724 ticks (599 frames). The loop was run on from its folder with
`--relearn` and `--round-minutes 90`, `--target 724`:

| Round | Minutes | What | Result |
|-------|---------|------|--------|
| 4 | 168 | eight more orders (733 to 772), the round told to stop at 90 minutes; two refined | 733, 734 |
| 5 | 54 | the best passed again, orders searched since | 732 |
| deep | 81 | the 733 route of the other order | 733 |

Then, on the user's word that the climb to slot 8 is a known limit and what is left lies
past the fifth target: the best route searched from tick 421 on, its first 420 ticks kept,
`--each 2`:

| Search | Result | Minutes | Memory peak |
|--------|--------|---------|-------------|
| beam 3000, `--band 2` | 732 | 59 | (beside the next) |
| beam 3000, `--band 3 --through-depth 3` | killed for memory, three times | - | 19.8 GB |
| beam 1500, `--band 3 --through-depth 3`, alone | 732 | 42 | 17.6 GB |

Nineteen neighbouring orders, four passes after the first and three times the beam on
the second half all leave 732. Its first leg is a climb of 220 units by three hops and a
ride of thirty ticks on a rising platform.

Two beams of 3000 side by side, one of them with a band of three, held more than the
host has: the kernel killed for memory and took the session with it, twice, before the
cause was read from the journal. `--room` is judged by each search alone, and two that
both see room both go on. A search of that size is run alone, as a unit with a ceiling
of its own (`systemd-run --user -p MemoryMax=20G -p MemorySwapMax=0`); the loop's own
settings have peaked at 13 GB.

## Ice Climbers' course: 870 ticks, and memory as the limit (2026-11-24 to 2026-11-25)

Standard settings from the usual seed, as a unit under a memory ceiling of 27 GB.
`beam-ics-745-01`: 870 ticks, 745 frames, timer 12.41, `matched_terminal`; the tour's
best was 809 frames (`tour-809-01`).

| Step | Ticks | Hours in |
|---|---:|---:|
| First route, order 1 0 2 7 4 6 5 3 9 8 | 931 | 0.7 |
| Passed once in its search | 920 | 1.7 |
| Trimmed | 915 | 2.6 |
| Two wide passes (880 and 899 from the one route), trimmed | 879 | 5.3 |
| Passed again in a round of its own (873 and 876), trimmed | 870 | 9.9 |

The order takes the bottom left target second and climbs once to end at the top; the
tour's route left it for last and fell the height of the stage for it. No other order
was ever completed: two that open at the top were given up in round 1, and the round
of neighbouring orders ended for memory (below).

What the course costs. A wide pass takes 112 to 132 minutes where the other courses
take a third of that: the route is 870 ticks long and each state carries the stage's
blocks. Two passes side by side reach the ceiling. Two passes of the one route differ
by up to 19 ticks, so the second pass is not idle here.

Memory ended the loop twice.

- At 7.3 hours, in round 2's passes. `tidy.room` read the host's free memory, the
  ceiling stood where the host has 3 GB left, and the control group was killed at the
  moment the guard would have begun. `tidy.room` now reads the least of the host's
  free memory and what any ceiling above the process leaves; round 2 run again under
  the same ceiling halved its frontiers five times and ended whole.
- In round 3, three order searches side by side. One halved its frontier at 43
  depths in a row with 0.1 GB left and the group was killed all the same: a narrower
  frontier slows what a search adds and frees nothing it already holds, and the other
  two searches beside it were not short by their own count until all were. The guard
  bounds one search; it does not bound three.

What the memory was, and the rounds this course then had, are in the next section.

## Ice Climbers' course: the guide's tables shared, and other orders (2026-11-25 to 2026-11-26)

What filled the host on this course was the guide, not the states. A search's climbing
tables were 5.4 GB (0.7 GB on Pichu's course: a grid of 314 by 188 cells against 116
by 122, and 44 arrangements of the lines against 25), six minutes in the making, held
by every search in its own memory; a route's ways were another table for each
arrangement, target and count of jumps, made again in each of a search's nine
processes. A narrower beam frees none of it. With `geometry.keep` (`--tables`) a table
is a file named for what it is made from, made once by sixteen makers and mapped by
every search of the course:

| | Each search its own | Shared |
|---|---:|---:|
| A search's own memory when it begins | 7 GB | 0.7 GB |
| Before its first tick | 7 min | under 100 s |
| Three order searches side by side | killed at 27 GB | 4 GB, and 5.4 GB of files |

The pass of round 2 run again with tables gave the same log, event for event, to tick
180. Every round since ran whole under the 27 GB ceiling (peaks of 22 to 26 GB, the
files among them).

What the course costs after that is the game. The native executable runs this course
at 16,000 ticks a second and Pichu's and Link's at 50,000: 61 microseconds a tick
against 17. Of the difference, 13 are observations a search discards (the emitters
still run, and with this course's many items make some two thousand calls to a silent
printf a tick), 10 are the stage's own collision for joints that move, and the rest
the fighter's collision against 235 lines. A pass's time is the following of states,
not their scoring. Not done: the emitters' formatting loops skipped when silent, for
perhaps 13 percent.

With rounds able to run, other orders:

| Round | What | Ticks |
|---|---|---:|
| 4 | order 1 0 2 6 7 4 3 5 9 8, 874 as searched, refined | 839 |
| 4 | order 1 0 2 7 4 6 3 5 9 8, 882 as searched, refined | 841 |
| 5 | both passed again | 834, 835 |
| 6 | `--hope`: order 0 4 8 9 3 5 6 7 2 1, 871 as searched, refined | 836 |
| 7 | the 834 and 835 passed a third time | 834, 835 |
| 8 | the 836 passed again (refined in fewer rounds than the best) | 833 |
| 9 | the 833 and 834 passed again | 833, 834 |

`beam-ics-708-01`: 833 ticks, 708 frames, timer 11.80, `matched_terminal`. Three
orders of two shapes stand within two ticks of one another, and a third round of
passes moves none of them.

Two rules came of it. A round's route is held to `--near` by what it would come to if
refining were worth to it what it was to the best's order (`worth`): the best order's
own first route here was 920 ticks, and no first route is within 6 percent of a route
twice refined. And a route of another order within `--stale` of the best is passed
again while it has been refined in fewer rounds than the best's order: the 836, one
round to the best's two, was passed over for a third pass of the best, which found
nothing, and then made 833.

Asked for by its shape (bottom right first, bottom left last): the model's first pick
of that shape, which by then was its first pick of all, 1 2 7 6 3 9 8 5 4 0. Searched
from the 834 route's break of slot 1 it completed at 971 ticks, and passed once along
itself at 925 (`beam-ics-800-right-first-01`, 800 frames, matched). Its breaks fall at
120, 248, 396, 450, 544, 649, 748, 808, 843 and 925: the last three targets take 177
ticks from the top one, and the climb is where it trails, slot 7 at 396 where the
routes that take slot 0 on the way have three targets by 292. Not refined further.

## Female Wireframe on Mewtwo's course: another fighter from nothing (2026-11-26)

The first loop for a fighter other than Ganondorf, and the first with no vocabulary to
start from: the calibrated case and nothing else, IBG off, with Ice Climbers' settings
(`--lift --steer --near 0.06 --deep 2 --hope --stale 0.01`, six hours asked). The RTA
record is 6.99; there was no TAS.

| Round | Minutes | Best after it (ticks) | Its order |
|---|---:|---:|---|
| 1 | 79 | 530 | 3, 2, 9, 8, 5, 7, 1, 4, 0, 6 |
| 2 | 21 | 528 | the same |
| 3 | 43 | 506 | 3, 2, 9, 8, 5, 0, 7, 1, 4, 6 |
| 4 | 62 | 431 | 0, 6, 4, 1, 7, 5, 3, 2, 8, 9 |
| 5 | 66 | 431 | (0, 4, 6, 1, 7, 3, 5, 8, 2, 9 at 435; 0, 4, 6, 1, 7, 5, 3, 2, 8, 9 at 434) |
| 6 | 24 | 430 | 0, 6, 4, 1, 7, 5, 3, 2, 8, 9 |
| 7 | 116 (a hang, below) | 430 | two orders at 430 |

430 ticks is 305 frames, timer 5.08 (`beam-fwf-mewtwo-305-01`, and pared as
`pared-fwf-mewtwo-305-01`; round 1's 530 as `beam-fwf-mewtwo-r1-01`: all three
captures match to the last tick).

- **The vocabulary was no obstacle.** The first search of the first order completed
  the course at 1,013 ticks thirteen minutes after the loop began, vocabulary and all;
  the round's later searches came to 556. Nothing in the loop was told about the
  fighter.
- **The order that won was one no neighbour of the best led to.** Rounds 1 to 3
  refined orders beginning 3, 2, 9, 8 and 8, 9, 2, 3. Round 4's far-off pick (`--hope`)
  began at target 0 and came to 469 on its first search, 436 on its second: 70 ticks
  under everything before it. It is the second course running where that stream found
  the leading shape.
- **Both captured routes are hit twice by the course's hazards** (10% each, at ticks
  165 and 270 of the best) and match Dolphin through the hits. No fighter's floors
  cover these hazards; these routes are the evidence for them so far.
- **A tick that never ended.** In round 7 one arena worker spent 107 minutes in one
  tick and the pass waited on it: the fighter at 30% in a hit reaction, inside
  `mpColl_80046904` (below). The pass replays to the same stall. A job is now given twenty
  seconds of processor time (`route_arena.c`), past which it is a stop like a crash;
  with that the same pass runs through, one job stopped.
- **The game does the same.** With `BTT_ARENA_OVERRUNS` set a worker writes the inputs
  from the origin to the tick it gave up on. Here that is 398 ticks: the fighter in
  shield on a moving platform, hit a third time at tick 397. Dolphin matches the native
  run through tick 397 (`fwf-mewtwo-overrun-397-01`), and given 43 more ticks of input
  it finishes none of them: the pad is polled for 162 more frames and tick 398 never
  ends (`fwf-mewtwo-overrun-440-diag-01`, captured with no native prediction, since the
  native run does not end either). The simulator is right about a state in which the
  game itself stops; the limit is how a search survives meeting one.
- **Why the tick never ends.** `mpColl_80046904` repeats its contact passes until the
  contact flags stop changing, with no bound. Here the fighter, in hitlag in the red
  cage and 0.108 past its moving floor's end, is squeezed to fit floor and roof exactly;
  float rounding then alternates the floor test between hit and miss forever. Only
  overhangs within about 0.005 of that cycle; a search of vanilla Mewtwo on his course
  found no reachable state that does.

## Female Wireframe on Mewtwo's course with IBG (2026-11-27)

The same loop from the pairing's IBG calibration (`female-wireframe-on-mewtwo-ibg-cal-01`,
both boots one seed, 240 ticks matched): the standard run's settings, no seed, an empty
vocabulary of its own, its own folder. Six hours, eight rounds.

| Round | Minutes | Best ticks | Order |
|---|---|---|---|
| 1 | 77 | 563 | 0,5,4,6,1,7,8,9,2,3 |
| 2 | 24 | 559 | same |
| 3 | 50 | 435 | 0,4,6,1,7,8,5,9,2,3 |
| 4 | 23 | 432 | same |
| 5 | 77 | 431 | 0,7,6,4,1,8,5,9,2,3 |
| 6 | 22 | 430 | 0,4,6,1,7,8,5,9,2,3 |
| 7–8 | 50 | 430 | same |

- **The same time by another route.** 430 ticks, 305 frames, timer 5.08, matched in
  Dolphin through its last tick (`beam-fwf-mewtwo-ibg-305-01`). The standard best is 430
  by the order 0,6,4,1,7,5,3,2,8,9.
- **The glitch is used and buys nothing here.** The IBG route is hit four times (40%,
  ticks 145, 188, 263, 337) and is never protected after a hit; the standard route is
  hit twice and is protected for 11 and 16 ticks. Each route run on the other case
  leaves six targets, so neither is the other in disguise. Two searches of one length
  are no proof that no IBG route is shorter: the cases also differ in seed, and each
  mode has been searched once.
- **The modes stay apart.** The loop refuses the standard folder for the IBG case
  ("course output belongs to another origin"). The run viewer's build has to know the
  mode: registering the IBG run failed on a build made before IBG until
  `build/run-viewer` was rebuilt.
- **Lua export** of the IBG run verifies, and its playback header lists the IBG code.

## Mario on Marth's course with IBG: a fighter with a projectile and a wall jump (2026-11-27)

The loop from the pairing's IBG calibration alone (`mario-on-marth-ibg-cal-01`), the
Female Wireframe settings, no seed, an empty vocabulary. Six hours, four rounds. The
references are an RTA record of 7.78 and a TAS of 7.60 (about 581 ticks).

| Round | Minutes | Best ticks | Order |
|---|---|---|---|
| 1 | 129 | 690 | 1,2,0,5,3,6,4,7,8,9 |
| 2 | 50 | 688 | same |
| 3 | 98 | 682 | 1,2,0,5,3,6,7,4,8,9 |
| 4 | 75 | 681 | same |

- **A hundred ticks behind.** 681 ticks, 556 frames, timer 9.26, matched in Dolphin
  through its last tick (`beam-mario-marth-ibg-556-01`): the first capture of a searched
  route with a projectile and the cape's article in it. The loop found a complete route
  and then pared ticks off one line; no round changed what the route is.
- **The moves are known and not used.** The vocabulary holds the wall jump, both
  fireballs, both up specials and the tornado. The route has no wall jump and one
  fireball: fired in the air about tick 486 at a target some forty units off, with the
  fighter in the firing motion for 43 ticks until the break at 522. Two targets go to
  the aerial cape. Three one-percent flipper hits are taken (ticks 146, 221, 436).
- **Why a fireball is only ever waited on.** A search state is the fighter's own state
  (`frame_beam.physical`), and its worth is the way left to the next target of the
  order. A state that has fired at a target and gone elsewhere is far from that target
  and counts for nothing until the break, so it is dropped for states still near it.
  The loop has no way to credit a break that is on its way.
- **Lua export.** The calibration's four ticks had one a poll short (gaps 16, 16, 12)
  and the last gap was taken for the stride. The stride is the usual gap; the source
  pass reschedules round the odd tick. The export then verifies.

## Mario's fireballs: credit in flight and remembered firing places (2026-11-28)

Three changes after the first Mario loop, and the same loop again (`course-04-mario-marth-ibg`,
six hours, four rounds, empty vocabulary).

- **An article made and destroyed in one tick stopped the native run.** A fireball fired into a
  flipper never stands in a tick's item list, and its address in the flipper's victims had no
  identity ("unbound retired Item victim identity"): every search state that did it was lost.
  Articles are now known from their spawn (`mario-marth-ibg-fireball-flipper-01`, matched).
- **What was already credited.** A state that cannot act is judged where it first can, and a break
  on the way counts. Mario's aerial firing motion is 43 ticks, the fireball appears on its 14th
  and lives about 75: a shot that lands inside the motion was always credited, and the first
  loop's one fireball was such a shot. The motion cannot be cancelled; its ticks are the price of
  the move, not time waited.
- **Promise** (`frame_beam.Beam.promise`, on by default). When a state's count of articles in
  flight rises, it is followed 120 ticks with the stick let go and held each way, and the targets
  that break are credited to every state the projectile is still out for, at their ticks. Five
  sticks because a neutral fall after a shot is often fatal: 21 of 131 neutral follow-ups from
  the first route's states died. A way that dies has reported its breaks until then.
- **In flight** is a count the state now carries: the fighter's articles that strike with a
  hitbox of their own. A cape is the fighter's own hitbox and counts for nothing here.
- **Shots.** Each promise is remembered by where it was fired from, per course, in the
  vocabulary, and a later search's guide prices that place as near the target, at the shot's
  ticks (`geometry.Field.shoot`).

| Round | Minutes | Best ticks |
|---|---|---|
| 1 | 137 | 693 |
| 2 | 46 | 679 |
| 3 | 51 | 674 |
| 4 | 145 | 667 |

- **Fourteen ticks, not a hundred.** 667 ticks, 542 frames, timer 9.03, matched in Dolphin (run
  `beam-mario-marth-ibg-542-01`, captured as `beam-mario-marth-ibg-549-01`), against 681. One
  loop each; the difference is within what two loops of one setup have differed by.
- **The route is the same kind of route.** One fireball, at a target forty units off. No round
  searched an order that takes a target early by a shot: every refined order begins 2,1,0,5.
- **Shots are found where the beam goes and nowhere else.** 256 firing places for seven targets,
  the longest a 63-tick shot of about 105 units at the far left target. None for the last target
  of the order: no state of any search fired from where it can be hit.
- **What is still missing.** The order model prices a pair of targets by how far apart they are,
  so an order that takes a far target by a shot from beside another is never proposed; and
  nothing looks for firing places except states on their way somewhere else.

## Mario on Marth's course: a shot survey, and orders grown an edge at a time (2026-11-28/29)

Probes of minutes in place of loops of six hours. The references are 7.78 and 7.60
(about 581 ticks); the loops stand at 667.

**The shot survey** (`shot_survey.py`). The fighter is put in the air at each open
place of the grid (a placing row; guidance, never evidence), falling and rising, still
and drifting each way, the special pressed, the projectile followed. Placed shots broke
the same targets as shots fired from a searched route's own states at the same tick and
place (10 of 10 that hit, 57 of 57 that did not). Marth's course in 19 seconds: 1,959
firing places for all ten targets, shots from no distance included (a projectile's hit
does not freeze the fighter). A place just right of the start breaks the last target
after some fifty ticks of flight: the record's first move, unprompted.

**What the loops did with it.** Four loops with the survey, the order model pricing a
target by a shot (`Costs.fire`) and the promise asked at the press came to 667–692.
A promise asked when the projectile appears is thirteen ticks late: until then a state
that has fired is a state falling away from its target, and was cut. Across all eight
Mario loops 27 orders were searched, 26 of them beginning with the low left targets
and ending on the low right one. The record goes the other way.

**The record's order, searched once** (the user's description of the RTA route, as a
diagnostic and no input of the system's): 782 ticks. The third target of that order
took 169 ticks.

**Orders grown an edge at a time** (`experiments/edge-spike/edges.py`). A node is a set
of targets broken with a route to it; an edge is a search of minutes to one more
target, five run at once on six processes each. A level keeps the four soonest nodes
of distinct sets and tries every target left.

- **An edge has to end where the fighter can go on.** Begun from the first state to
  break a target, every edge on from the low left pair failed in four seconds: that
  state was falling to its death. Each edge is now begun a break back and searched
  through two, so the search chooses the state that takes the target between.
- **Sooner prefixes than any loop.** Three targets by tick 237 and four by 296, against
  284 and 330 in the best loop route; seven by 452. Two targets by 162 where the loops
  had 163: where they overlap they agree. 185 nodes in 284 minutes.
- **Soonest now is not soonest home.** The best whole chain is 818: the quick prefixes
  leave the three right-hand targets for last, 177 ticks for the last of them. Priced
  as a sum of the least each measured pair took, the best orders come to about 655
  and end on the low left pair, as the record does. The pairs of a right-first order
  were not measured: its nodes were never among a level's four.
- **A line the search drops.** For the low right target then the one over it, the
  search walks down, strikes the first at tick 161 and has the second at 256. From a
  state that had fired at the first from beside the start, the second breaks 49 ticks
  after the fighter is free: fired at tick 110 that is both by about 204. No search of
  the pair kept such a state. Not traced.

## Mario on Marth's course: promises that missed, best-first edges, a strike survey (2026-11-29)

- **The line the search dropped was a beam of false promises.** Asked at the press and
  handed down, a promise was owed to every child whichever way it drifted, and where a
  projectile appears is where the fighter has drifted to: for forty ticks all 600
  states of a search were owed the low right target by shots that missed, and the
  search's headway was the few states that walked. Asked afresh each tick until the
  projectile is in flight, the pair of targets that had taken until tick 256 takes
  until 215, by the shot from beside the start, in 89 seconds.
- **Edges best first** (`experiments/edge-spike/explore.py`): a node is taken up by its
  ticks and the least the targets left could add, by the pairs measured and a hopeful
  guess for the rest. Sixteen nodes in 157 minutes. The right-first nodes are taken up
  early; the least any open node could come to stands at about 630. Nine minutes a
  node is too many.
- **Edges are first searches.** The climb from the right-hand block to the target over
  it takes 190 ticks in every edge. The route of one stands still for 35 of them and
  spends 80 in two fireballs. What a first search takes is not what its section is
  worth, and a sum of such edges is no route's ticks.
- **A strike survey** (`experiments/edge-spike/strikes.py`): the shot survey's placing,
  with each attack pressed. Thirteen seconds: 770 places, among them an up air that
  breaks the upper right target from forty units under its floor, as the record does.
  Given to the guide as firing places are, the same section took 347 ticks against
  321 without: no gain. The search already made that hit; its ticks go on the way there.

## Mario on Marth's course: the section that waits on a cycle (2026-11-29)

The record's splits for its first three targets (the user's, as a comparison): ticks
182, 227 and 299. The search's: 173, 215, and 347 or 397.

- **Two of the course's targets move.** The upper right one rises and falls between
  y 110 and 130 every 50 ticks, lowest at ticks 250, 300, 350; the one in the right-hand
  block between 5 and 25 every 200. The up air through the floor reaches the first only
  near the bottom of its cycle.
- **The search waits a cycle.** From its own state with two targets down at tick 216 it
  breaks the third at 397 with a beam of 600 and at 347 with 2,000: the third window and
  the second, where the record takes the first. It climbs by the up special (thirty
  ticks up, a helpless fall, thirty of landing), is on the ledge under the target some
  45 ticks before the window it takes, and stands there.
- **A wall as a jump more** (a state against a wall, for a fighter that can jump off
  walls, priced as having an aerial jump's climb left): the same windows, 397 and 347.
  The wider search used a wall jump and the special both. Not kept.
- **What the guide tells it.** The strike places were surveyed at one tick, the target
  near the top of its cycle, and stand in the guide as good at any tick: a state under
  the floor is eight ticks from its target whenever it gets there. Nothing prices a
  window made against a window missed, so twelve ticks sooner on the climb is worth
  twelve ticks, and it is worth fifty.
- **A ledger of a route's ticks** (`experiments/edge-spike/waste.py`): by section, the
  ticks the fighter could act and those it was held, and by what. The 667 route: 215
  free, 185 inside aerials, 91 inside specials, 68 in landings after a dodge or special.

## Mario on Marth's course: a guide that knows a target's cycle (2026-11-29)

- **A survey of the cycle** (`window_survey.py`): a moving target's period is read from
  the course's track, and at ten ticks across it the fighter is placed about the
  target's travel and each attack pressed; a break is remembered by the place of the
  press and the phase it broke in. Both moving targets in 32 seconds. The upper right
  one breaks from under its floor in the half of its cycle about the lowest point and
  not at all for some fifteen ticks about the highest.
- **A state priced by the phase it can make** (`frame_beam.Beam.windowed`): the way to a
  phase's places at the pace, then until the phase next comes round, the least over the
  phases.
- **The same windows all the same.** The third target of the record's opening still
  breaks at ticks 397 and 347 (beams of 600 and 2,000), the record at 299. The search's
  own reckoning of the break was a hundred ticks off and more: a unit of the guide's
  way is priced at a tick, and Mario covers two or three in a jump. What mattered only
  as an order of states now has to be right in ticks. At two units a tick: 347; at
  three: 401.
- **Where the ticks go.** The route climbs to the ledge under the target by the up
  special and is in its landing for thirty ticks; without them it would strike inside
  the first window. The record's way up is a jump into the opening's wall, a jump off
  it and the double jump. A first search finds the special.
- **A section cannot yet be searched again along itself.** That is what brought first
  searches of whole routes down by a hundred ticks, and it asks for a route that
  completes the course.

## Mario on Marth's course: what a section hands on (2026-11-29)

The record's splits (the user's, a comparison): the low right target at tick 182, the
one in the block at 227 with the fighter able to act at 251, the one over it at 299.

- **A section searched again along itself** (the search begun at a tick of a route that
  need not be whole, `--ways` that route): from the break of the second target the third
  breaks at 297 where every first search had 347. A jump, the double jump and a waveland
  onto the ledge, then the same again and the up air; no special. Window scoring off:
  297 as well. The same search without the way: 347.
- **And not from every beginning.** Searched so along a whole order
  (`experiments/edge-spike/chain.py`), the third target was at 347 again, from either of
  two beginnings: there the second target had gone at tick 204 to a climbing special
  from outside the block.
- **The first through a target is often the worst off.** From three states through the
  second target, each searched on to the third: by the special at 204, 397; by an up air
  at 206, 348; by a back air at 214, 297. A search hands on its first.
- **Arrivals** (`frame_beam --until-more`): a section's search goes on thirty ticks past
  its first break and writes the states through the target that can soonest act again,
  told apart by where that is and with what (on the ground or not, jumps left, helpless
  or not); one that never acts again is none. Kept by the tick of the break, the soonest
  six were six ways of walking down to the first target; taken turn about by place, the
  back air was still not among them. By the tick the fighter can next act it is first.
- **The record's opening, from first searches** (`chain2.py`, six arrivals a section,
  the record's order as a diagnostic): 171, 214 and 299, against 182, 227 and 299.
- **And then not the record's route.** The whole chain is 747 ticks in 78 minutes: 90
  ticks to the fourth target, 119 to the sixth, 111 to the ninth. The record takes two
  pairs of those targets with one move each and two of them by fireballs thrown on the
  way; a chain of single targets in a strict order asks for none of that.

## Mario on Marth's course: two targets to a section (2026-11-29)

- **A shot thrown and left.** From the state that breaks the third target of the
  record's order at tick 299, the next two with a band of two (`--band 2 --until 5`):
  an aerial fireball at the first of them at 342, an up air under the second at 389,
  the fireball's break at 402, the fighter able to act at 411. One target at a time:
  both down at 415 and able to act at 441. The promise is what lets the state leave.
- **The whole order with a band of two** (`chain2.py`, a state already through a
  section passed on as it stands): 711 ticks against 747, the sections after the third
  target 84 ticks shorter between them.
- **And the third target a cycle late again**, at 347. This run's arrivals through the
  second target did not have the back air that lands inside the block; the soonest to
  act was an up air still in the air. What the first three sections came to in the run
  before was one search's arrivals, and another search's are others.

## Mario on Marth's course: shots of a target alone and by phase, the fighter set aside (2026-11-29/30)

The sections above left the course loop for searches of a section at a time on the
record's order. Those were first searches, a section handing on one sample, and came to
711 to 747 ticks; no loop had been run since a promise was asked on every tick until
its projectile flies. A repeat of one section from one state with another seed gave the
same arrivals twice (`experiments/edge-spike/reliability.py`), so the seed is not what
varied between chains, and that work stops here.

Three additions, each of the course loop's own parts and none of them an order or an
input:

- **A target standing alone** (`shot_survey.py`, the placing row's mask of targets
  nothing strikes). A projectile ends on the first target in its way. With every
  target standing the survey sees only that one; with each standing alone it found 232
  more places for three targets: the upper target right of the flipper behind the one
  over it (74 places, the record's shot back under the flipper), and two others behind
  a neighbour. A search counts such a place for an order in which the targets in the
  way come first, and the order model for a pair whose first target is the one in the
  way.
- **A moving target by phase.** Its shots are surveyed alone at ten ticks across its
  cycle and kept with the places its moves break it from (`Vocabulary.windows`), by the
  phase of the break. A place good at one tick is no longer held good at every tick.
- **The fighter set aside** (`Beam.promise`). Once a projectile flies, what it breaks is
  asked with the fighter held at an open place among the targets: one rollout for five,
  and a break is owed whatever becomes of the fighter after the shot.

The survey takes six and a half minutes for this course (ten targets, two of them
moving). With no pairs learned, the order model's picks now include orders that begin
with the low right target, the one over it and the moving one above.

**The record's order, searched once from the origin** (a diagnostic; the order is the
user's account of the RTA route and no input of the system's): 618 ticks in eighteen
minutes, where the same search took 782 before these and the section chains 711 at
best. Targets by tick: 159, 206, 300 (the record: 182, 227, 299), eight by 516. The
three additions went in together and their shares are not measured.

## Mario on Marth's course: 609 ticks, 484 frames, 8.06 (2026-11-30)

Two untouched loops of six hours from no seed, with the survey and the fighter set aside
(the section above).

**Loop 9: 652 ticks** (`beam-mario-marth-ibg-527-01`, captured and matched), from 667.
Five orders searched, all beginning at the low left and ending on the three at the
right. With nothing learned the model's picks include orders that begin at the right;
once the first route's pairs are learned the loop makes moves from the best route, and
an order that goes round the other way is no neighbour of it.

**Loop 10: 609 ticks** (`beam-mario-marth-ibg-484-01`, captured and matched). Its first
round searches three orders side by side, each the model's pick among orders unlike
those the others have claimed (`frame_orders --apart`, `frame_course --apart 0.33`: at
least a third of the pairs of targets taken the other way round). They came to 709
(left first), 848 and 682 (right first) on a search along themselves. The right-first
route was then refined in rounds 3 to 5: 681, 652 (the moving target a cycle sooner,
347 to 297), 639, 609. Every gain was a deep pass's; the plain passes and trims kept
nothing, and of eight neighbouring orders searched in rounds 2 and 3 none completed.

By tick, the route's targets: 171, 223, 298 (the RTA record 182, 227, 299), then five
by 516, and the low left pair at 608 and 609: 92 ticks for the last stretch, 41 of them
with the fighter free. The record is about 592 ticks and the TAS about 581.

## Mario on Marth's course: 598 ticks, and why other orders were not completing (2026-11-30/12-01)

Loop 10, resumed twice, stands at **598 ticks** (473 frames, 7.88; `beam-mario-marth-ibg-473-01`,
captured and matched) on the order it chose in its first round. The RTA record is about
592 ticks and the TAS about 581.

**Searches of other orders ended for two reasons that were not the orders'.**

- **A thousand descriptors.** A mapped table of the guide holds one, and with a table
  for each phase of each moving target a search passed the thousand a process under a
  systemd unit has until it asks for more. Five of six searches of loop 10's second
  round ended in the making of their guides and were counted as given up, every
  neighbour of the best route among them. `geometry.keep` now asks for the hard limit.
- **A first search held to a tenth over a refined route.** The best order's own first
  search was 851 ticks and the route made of it 598. No first search from the origin
  could finish inside 658. A first search is now given what the best order's own first
  search came to over the best route (`frame_orders --raw`, which the loop measures from
  its reports), for the part of the route it makes anew. Orders then completed (651,
  672, 727 on a search along themselves); none came near the best.

A round is given to the best route alone while each pass of it gains a hundredth
(`--stale`), so of loop 10's first nine rounds one searched orders.

**The record's order priced.** It has four pairs no route had taken, each charged what
untried pairs have cost over hope (43 ticks). With `--survey 2` twelve pairs were asked
on stretches of their own; most took well over what was hoped (the moving target to
the one left of centre: 96 ticks for 35).

**Where the 598 ends.** Its order ends on the two middle targets and the low left
pair. It fires at the second of the middle ones as it falls to the floor (the shot
breaks it twenty ticks on), lands at the middle of the course and crosses seventy
units of floor to the pair: 130 ticks from the last aerial. The record's middle ends
at the top left, over the pair, and takes 110 from there.

**The record's order, searched along its first route with two targets to a band**
(diagnostic): 668, behind the 618 it followed. The moving target broke at 347 for 300,
as in every search so far that pursued two targets there; after the shot at the eighth
target the last pair took 76 ticks where the record takes 17. Given the order, the
search does not find the way down during a projectile's flight.

## Mario on Marth's course: what is left to the record (2026-12-01)

Diagnostics on the user's account of the RTA route (no input of the system's; nothing
here is a system result).

**The moving target's first window is made by chance.** A route named by
`BTT_TRACE_ROUTE` is looked for in each cut (`Beam.cut`: whether its state is among the
children, kept, and where it stands by each merit). The opening three targets were
searched ten ways (one target or two to a band, the beam doubled, every niche's best
kept, no share for states out of turn, the guide's pace at 1.5 and 2.0): the moving
target broke at 300 in one and at 347 or later in nine. A search is the same search
each time it is run, so three runs of the one were one sample. From the state at which
the on-time route can first act past the second target, both bands make 300 in under a
minute: what decides it is how the second target is come to (a back air on the way up,
both jumps spent, into the special that climbs: a way behind its rivals for fifty ticks
before it pays). No rule was found that keeps it. The loop's deep passes along a route
do repair it (347 to 297 in loop 10), at about an hour an order. A change that told
cells apart by what their projectiles are owed was tried on an inference from the
trace and taken out again: results were no better with it.

**The record's order, refined by the loop** (seeded with the 618-tick route of that
order, six hours): 618, 610, 600, 599, and no further: level with the system's own
order at 598. The route breaks the targets as 9, 8, 7, 5, 0, 4, 6, 3, 2, 1.

| | this route | RTA record |
|---|---|---|
| the moving target | 303 | 299 |
| the two at the middle | 404, 415 | 396, 409 |
| the two at the top left | 494, 499 | 472, 482 |
| the one right of the flipper | 470, on the way up | 575, by a shot on the way down |
| the low left pair | 592, 598 | 581, 592 |

The descent from the top left to the pair is 93 ticks here and 99 in the record: it is
a fall of 170 units, and a shot thrown during it costs nothing. Searched from the
middle pair with the target right of the flipper left for after the top left, the top
left is reached six ticks sooner and the whole is 602: the detour is not what is lost.
The climb from the middle to the top left takes 73 ticks here and 63 in the record.
What is left is a few ticks at each of several legs, and no one move the search lacks.

## Mario on Yoshi's course: a climb learned of the engine, and 560 ticks (2026-12-01/02)

IBG off. The figures given for the pairing: RTA 7.93 (about 601 ticks), TAS 7.60 (about
581). One untouched loop from no seed, eight and a half hours: **560 ticks, 435 frames,
7.25** (`beam-mario-yoshi-435-01`, captured and matched), in the order 3, 4, 9, 1, 6, 2,
5, 7, 8, 0. Whether the two figures are of the rules this route keeps is the user's to
say.

**What stopped the first loops.** The highest target stands in a cup whose rim is 94
units over the floor under it. The guide's climb was a fighter's jumps and one special,
87 units for Mario: no way up, every state as far from that target as any other, and
every search lost its states under the cup.

**The climb is asked of the engine** (`climb_survey.py`, placing and so guidance only;
about a minute a fighter, kept by fighter).

- *Moves that rise.* Each special and the air dodge, the stick each way, the ticks
  after the press searched and tried held and pressed again and again. A move is known
  by its rise (where it can land the fighter), its carry (how far over where it began
  the fighter can next act), how long it holds the fighter, whether it leaves it
  helpless and for how long after it lands. Mario: the down special pressed again and
  again rises 53 and carries 18, in 79 ticks; the up special 31 in 23, and 30 more on
  landing; the air dodge 27. Ganondorf: the up special 42, the air dodge 27.
- *Jumps off a wall, in a row.* Mario's rise 26.5, 25.2, 23.9, 22.7, 21.5, 20.4.
- *Launches.* The distance from a wall a move is begun at, scanned by quarter-units,
  with the stick thrown from the wall around the tick the fighter begins to fall. It
  finds Mario's special begun against the wall and the one begun 25.0 to 25.25 units
  out, steered flat, which meets the wall as it begins to fall: 46 units in 41 ticks.
  (The user's account of the three setups and a forum post's frame data agree with the
  engine tick for tick on a wall tall enough to stay beside.)

**What the guide makes of it** (`geometry._climb`). A fighter's climb is its jumps and
the carry of each move that leaves it able to act, with the best of its moves as the
last. A jump off a wall gives its rise back beside a wall, whatever is left, for each
of the series; a launch is a way up from that far out, needing the wall only where the
fighter meets it. A cell of climb is priced by how long the move that climbs it holds
the fighter, and a helpless landing is charged. A state counts the climbing moves and
wall jumps its air has used. The look-ahead goes on pressing inside a move that climbs
by its button, and follows a state inside any move that climbs into a wall to each
side and off it.

**Each step, on the stretch to the highest target** (the middle target first): never,
with jumps and a special; tick 366 with every move's rise counted whether used or not
(the search hung under the ledge with climb it no longer had); 343 with carry for rise;
316 with climb priced by time, by a wall at the far right and no longer by the down
special. The launch beside the cup, which by hand tops out at 162 from a quarter-unit
of places, no search has made.

**The loop.** Three orders in the first round came to 676, 732 and 816 on a search
along themselves (707, 850, 916 before the climb was priced by time). One pass made
611 of the first; a round's searches beside the next pass (`--beside`) found a
neighbour at 575 while it ran; a join of two routes came to 564 and was refined to
560. The climb to the highest target is 149 of its ticks.

## Next work and acceptance

The pruning benchmark is the acceptance harness: four spawn puzzles, eight or
more seeds, a ten-million branch-tick cap (raised from two million on
2026-10-17, since the smaller cap hid a solvable pairing), judged against the
default and `--no-learn-guide` arms with the paired per-seed sign test. After the
[budget sweep](#mariofox-budget-sweep-2026-10-17) no registered pairing is
unsolved at ten million branch ticks; the open questions are transfer to
further pairings and courses, and route quality.

Known reachability cases the search misses (user-supplied ground truth, from
the [stress test](#reachability-stress-test-yoshis-young-links-and-falcos-courses-2026-10-17)),
to be used as evaluation targets and never as authored search parameters:

- Ganondorf on Yoshi's course, target 4: reachable only from the left by full
  jump, double jump and Dark Dive each to full extent. The search found the
  side and stopped 20 units short.
- Jigglypuff on Young Link's course: the tube escape chains jumps, rising
  Pounds inside a delay window and an air dodge; jumps alone or Pounds alone
  fall short. The search never left the tube.
- Young Link's enclosed target 3: broken only by attacks that reach through
  the box or by projectiles (a returning boomerang, Thunder). The search
  parked beside it and never re-selected those states, so this is attack
  selection and guide pricing, not movement.

The first two are long-tail commitment chains that the current proposal
vocabulary generates only by accident; the third is a reach the search cannot
see. All three are evaluation puzzles for the mechanisms below, measured on
the frozen benchmark before any becomes a default.

### Plan agreed 2026-10-18

The user's priorities: generalized clean-start navigation first, route time
second; fast movement and climbing should emerge from parameters embedded in
the system (measured attributes, generic grammar, learned weighting), with
character-specific movement options as a last resort. Order of work:

1. **Projectile reach envelopes.** A calibration probe (beside the attribute
   probe in `sim.py`) fires every special over the strike vocabulary (each
   stick direction, grounded and airborne, a few hold lengths for charge
   moves) in open space and records the spawned projectiles' positions over
   time, through a route-server command that reports live items (kind,
   position, velocity, owner). The envelope is per fighter and measured, never
   authored. It widens where strikes are attempted: a cell whose offset to a
   target falls inside an envelope gets the covering special as a strike, held
   long enough for the measured travel time, and it makes guide pricing
   optimistic for targets inside an envelope. There is no geometry check:
   projectiles self-destruct on walls, bounce (Mario's fireball) or ignore
   geometry for part of their path (the boomerangs), so the server's actual
   break decides and the learned guide prices misses up, as it does walls.
   Melee hitbox reach is deferred.
2. **Advantage-weighted proposal sampling.** Every proposal carries a family
   (opening technique, press, direction class, hold class, triggered kind) and
   a coarse state class; realized guide progress per family within a run is
   tracked and families are sampled by a clipped exponential of their
   advantage over a uniform floor (advantage-weighted regression's rule:
   resample by measured advantage, never to zero; the HAL report's one
   transferable mechanism). Learned online per run, reset per pairing.
3. **Fighter-neutral grammar and pricing.** Specials join the apex-triggered
   menu (today: double jump, air dodge, fast fall, aerial), and calibration
   measures each special's displacement so an airborne state is priced by what
   its unspent resources can still reach. A generic "repeat a press with a
   delay" shape is held back unless step 2 cannot concentrate on partial
   progress.
4. **Target order as segment puzzles.** Over a completed route, cut at a
   break, re-solve the next segment with a different required target and
   splice; the guide's ordering replaces greedy-nearest where the costs and
   envelopes justify it.
7. **Virtual stages: landed (2026-10-18, late).** `native/virtual_stage.py`
   builds synthetic static maps (vertices, linked and flagged lines, one
   collision joint, spawn and ten targets) into the stage package with a
   `BTTVST1` trailer that repositions the host course's semantic joints; the
   engine runs them unchanged (README, "Virtual stages"). The round trip is
   exact: Zelda's course through the virtual path replays the Zelda and Sheik
   recordings observation for observation through completion. Fox's course
   cannot round-trip because its targets 199 and 204 move with the host
   animation, which the virtual path strips; Fox is still the host for
   generated stages. Generated stages load as written and a search on an easy
   one breaks targets within a round; stepping is about ten percent faster
   than on Fox's course. Virtual stages are training data only, never
   evidence. Moving collision, hazards and moving targets: spiked 2026-10-18
   (late), see [the spike](#virtual-stages-with-moving-geometry-moving-targets-and-hazards-spike-2026-10-18-late);
   the key-frame codec (`fobj.py`) landed, the `BTTVST2` synthetic map object
   is designed and not yet built.
6. **Generality path (agreed 2026-10-18, late).** Mined macros are per
   pairing in raw form, so the route to a general movement model is: branch
   logging; mined macros within a pairing; a virtual-stage probe in the
   native (hook the loaded collision lines and target spawns, with a
   real-course round trip that must reproduce a registered recording bit
   for bit); then a goal-conditioned controller trained on virtual geometry
   as a proposal source. Virtual stages are training data only, never
   evidence. Static geometry comes first; moving stage elements and
   platforms, static hazards and moving hazards are a medium-term
   requirement for a truly general model and are to be prioritized once the
   static path works; the user's direction is to avoid over-investing in the
   static MVP and to push for that fuller support as the step after mined
   macros and the first virtual dataset.
5. **Learned controller viability study** ([controller-study.md](../controller-study.md),
   written 2026-10-18, no training): what the
   search already produces as training data (branches, graph edges, solved
   routes, hindsight goals), candidate designs from a contextual family
   policy up to a goal-conditioned six-tick controller, cost, a held-out
   pairing declared first, and a go/no-go. Human replays are unavailable and
   out of scope by the reference-only rule.

1. **Simulation wrapper: done** (`native/sim.py`, 2026-10-14). Throughput on
   this host (`bench_sim.py`, Fox, 15 workers, six ticks per action, measured
   beside another 15-worker job): 12,700 decisions/s without observations and
   6,500 with; one worker 2,100 and 2,000; movement-option programs 1,500/s
   run-only or 1,000/s advanced in place (47,000 program ticks/s); 1,300
   resets/s; 11 MB per snapshot process. A batch step is pipelined on one
   thread (every request sent, then each reply read in order) with the
   server's binary state reply (`route_server.c` 'T'), so no thread pool, JSON
   parse or per-sim thread hand-off remains; what is left per sim is the
   socket send and receive (about 30 us together, mostly the kernel waking the
   snapshot process), the action's pads and the state dict (about 25 us), and
   with observations the ray cast (about 40 us). One worker is engine-bound
   (0.45 ms a step of six ticks). The next lever is a native hub that fans one
   request out to the N snapshot processes and gathers N binary states, which
   removes the per-sim socket calls from the Python thread; worth building when
   a controller needs more than about 13,000 decisions/s.
2. **Floor graph: built by the search** (`native/graph.py`, 2026-10-14). The
   fixed-option probe (`probe_graph.py`) had reached no floor beyond Fox's
   spawn pit, whose only exit is a jump at the wall, a wall jump at its apex,
   an aerial jump and an upward air dodge onto a ledge 100 units up; neither a
   138-program grid nor one 64-proposal refinement executes the wall jump at the
   right moment. The search does, so edges are now the search's own
   discoveries: `Search(floors=...)` makes every other floor a goal and records
   the first landing on each. Fox on Fox's course, seed 1, two million branch
   ticks per launch floor: all 18 floors reached, 237 edges, every edge cold-run
   verified, 36 million branch ticks in 16 minutes. From spawn the fastest way
   out is down to the floor below (103 ticks) and the alcove platform is reached
   in 403 ticks; the roof floors take about 900. From spawn alone each of four
   seeds landed on 12 or 13 of the 17 other floors within two million ticks.
   The graph is single-seed existence evidence per edge; reliability per edge
   needs the eight-seed protocol where an edge matters. Moving floors are
   priced at their start-of-run positions (Pichu's course will need per-tick
   floor positions in the guide). Mario on Fox's course needs eight million
   branch ticks per launch floor rather than two; at that budget its graph is
   complete too: 18 of 18 floors, 253 cold-verified edges, 122 million branch
   ticks in 68 minutes (`local/search/graph/mario-mario-on-fox-nav-cal-01-graph-8m-s1.json`).
   Mario leaves the spawn pit upward onto the ledge in 542 ticks and reaches
   the alcove platform in 779, where the target search had reached the alcove
   on at most 4 of 16 seeds. Mario's whole-route search from spawn (plain
   defaults, 15 workers, ten minutes, seeds 11 and 12) then completed the
   course on both seeds, the first from-scratch completions on this pairing:
   41.36 s found after 276 s and 9.1 million branch ticks, and 36.72 s after
   175 s and 5.6 million; both cold-run to completion
   (`local/search/whole/mario-whole-plain-s1{1,2}/best.json`). The refined
   routes were captured through the queue on 2026-10-17 and match Dolphin
   through completion on both builds: `fox-fox-whole-refined-01` (15.28 s,
   floor 1042) and `mario-mario-on-fox-whole-refined-01` (26.21 s, floor 1698),
   the first captured from-spawn completions under the pruned defaults and the
   first on the Mario/Fox pairing. The unrefined 22.03, 39.08, 41.36 and 36.72 s
   routes remain uncaptured predictions.

   **The graph as search guidance does not help on Fox** (`--graph`,
   2026-10-14). Pricing: a grounded state costs the graph's ticks to the floor
   nearest the target plus the field from there, with the field trusted only
   where the target is within the fighter's calibrated jump reach (sim.py's
   full hop, aerial jumps and wall jump); an airborne state is priced through
   the floors it can still reach. On the "target 6 first" spawn puzzle this
   went 0 of 8 seeds against 7 of 8 for the plain learned guide: the graph's
   shortest way to the alcove drops to the floor below first, and every graph
   route breaks target 5 on the way, which the ordered puzzle forbids. On the
   ten recorded puzzles both arms solve 10 of 10 and pricing lengthened several
   first solutions. Seeding: with the order relaxed (`--any-order`) and the
   graph's launch routes seeded into the archive, the whole-route search from
   spawn never completed in ten minutes on two seeds (frontier nine targets at
   ticks 2283 and 2198), while the plain search completed on both (22.03 s
   after 2.5 minutes, 39.08 s after 6 minutes): the first-landing routes are
   long and roundabout, they fill the deepest archive levels with late states,
   and the depth-first pick policy follows them. The pruned search already
   navigates Fox's course (10 of 10 recorded puzzles in 2.5 minutes, alcove in
   153 ticks against the human's 142), so there is little for the graph to
   add there; its value is as the search's own evidence (edges with pads) for
   imitation, and on pairings where the plain search fails. `--graph` and
   `--any-order` stay available and off.
3. **Goal-conditioned controller** if the graph falls short: trained from archive
   starts with hindsight goals and plugged in as the explore operator beside the
   random macros; imitation from the search's own successful branches as a warm
   start. Declare the held-out-course test before training.
4. **Reuse grounded segments during discovery.** Retain short grounded-to-grounded
   input segments within one fighter/course search and replay each from the
   actual new prefix; endpoint similarity cannot prove state equivalence.
5. **Benchmark discovery and refinement separately** at two, ten and fifty
   million branch ticks with declared wall-time backstops.

Report full-completion rate, target coverage on failures, work/time to first
completion, raw/refined match-frame scores and total pipeline cost. Discovery
caps are checked at round boundaries and may overshoot; they exclude setup and
replay. Refinement needs its own recorded cap or reserved share for equal-total-budget
comparisons. Preserve first, best-discovered and refined inputs with source/build
identities; report native errors separately, including missing rollout telemetry.

Before milestone acceptance, declare seeds, budgets and a quantitative success
threshold. Test repeated alcove entry/acquisition from varied physically reachable
input prefixes and integrate it into clean-start search, then check transfer and
regressions. Recorded-prefix success does not establish setup discovery. Shorter
traversal is a separate optimization after reliability.

Cold-replay successful witnesses across optimized/sanitized builds. Use the
capture queue for representative breakthroughs
or suspected deviations; import results, fix mismatches and register matching
cases/floors. Preserve prior evidence and capture policy.

Longer-term options are geometry-derived entrance goals, selective arrival diversity
and empirical movement graphs whose edges are replayed from actual route states.
Learning may later rank movement proposals or provide a goal-conditioned local
controller, while snapshot search and exact simulation remain the core. Include
training cost and held-out starts/pairings in comparisons; learning is not a
prerequisite or a new validation gate.


## Appendix: route-search roadmap chronicle from the native plan (as of 2026-10-18)

Moved verbatim from `native-plan.md` roadmap item 3 ("Search"). Covers the Fox pilot
(trimming, archive search, technique and portfolio arms, the first navigation puzzles)
and a day-by-day summary of the experiments recorded above.

3. **Search.** Fox on Fox's course is the pilot. Inputs follow TAS rules: any
   controller state on any tick. Worker count is a parameter of every driver.
   - *Trimming* (`trim.py`): a local search that drops and shifts inputs of a
     completing route on fork-snapshot branches; the last pass of any search.
   - *State features*: the server's state reply names the broken targets, motion,
     jumps, facing, own items and a gameplay-state hash, so equal states merge
     and states can be binned.
   - *Kept snapshots*: parked server processes reached by socket, so a search
     returns to any archived state.
   - *Archive search* (`search.py`): bins keyed by broken targets and coarse
     fighter state hold the earliest state reaching them. Picks spread evenly over
     the count of broken targets and lean toward an early tick plus the travel
     time to the nearest unbroken target; random macros branch from the picked
     bin. A bin ahead of the best route's nearby states splices the best route's
     remaining inputs, which carries an improvement partway through to
     completion, and each new best is trimmed. The score is completion time alone.

   From Fox's recorded 11.18, trimming alone reaches 9.67, and a series of
   search runs (about an hour on 15 workers, while the driver was developed)
   reaches 7.45; every captured step (9.67, 8.46, 7.45)
   matches Dolphin through completion and is registered
   (`fox-fox11-18-trim-01`, `-search-01`, `-search-02`). One uninterrupted run
   from 11.18 with fixed settings (15 workers, seed 11, temperature 60) reaches
   7.53 in 18 minutes and nothing more in the remaining 42; it matches Dolphin
   (`fox-fox11-18-clean-01`). Techniques (`techniques.py`: hops, wavedashes,
   wavelands, fast fall, shield drop, timed from each fighter's own state and
   checked for every registered fighter) as search moves and trim edits, with
   route-order arms (`portfolio.py`), reach 7.31, which matches Dolphin
   (`fox-fox11-18-tech-01`). Arms with other openings reach six or seven targets
   but have not completed a route yet. From scratch (`fox-on-fox-cal-01`, a
   neutral calibration as the only start, no route), 20 minutes with the order
   of the best route required reach five targets. Guidance by paths around the
   walls (`geometry.py`), a travel speed estimated from search's own progress and
   strikes near a target let a target 3 or a target 6 opening (the top of the
   course) break its target from scratch. The ordered route still stalls at five:
   from the human route's own state in the pit, search climbs to target 4 in about
   390 ticks where the human takes 137, by specials rather than wall jumps; it
   finds wall jumps (and air dodges) but does not chain them. State-triggered
   moves (route programs: a waveland air dodge near the floor, an action at a
   jump's apex, a wall jump on contact, a technique on landing, timed by the
   server from the fighter's state) cut that climb to about 245 ticks, and with
   the ceiling as a measure rather than a bound, 20 minutes from the neutral
   start alone complete all ten targets in 12.41; the route matches Dolphin
   (`fox-scratch-01`). Fox's course has
   damaging hazard boxes (`grTFox_80220E5C`, collision joint 1); a native
   hazard hit, its knockback and the bottom death after it match Dolphin
   (`fox-fox11-18-hazard-01`), so search may use hazard boosts. Search runs into native
   gaps the regression cases never covered (Fox's forward smash asked for the
   absent angled animation and stopped), so a native record is a prediction
   until its capture matches; the best route is captured as it improves. Open:
   longer portfolio rounds, more characters and courses, character-specific
   moves, projectile credit before a target breaks, and the cost of restoring
   evicted bins.

   *Navigation puzzles* (`puzzles.py`) measure movement apart from whole
   routes, since the stalls above are movement failures (the guide prices a
   climb above a jump's reach as nearly free, so guided picks crowd the foot of
   a wall; a bin keeps its earliest arrival, often falling away from the wall,
   over a later state poised to jump off it) and a whole-route run takes an
   hour to show one of them. A puzzle is an origin, a prefix of inputs and one
   target to break, scored by the ticks from the prefix to the break and the
   time to find it. Fox's suite (`puzzles/fox.json`) cuts the 11.18 recording
   at each break, with the human's tick count as the bar (the recording gives
   the start state and the bar, never inputs), and adds each target from the
   `fox-on-fox-cal-01` start. Two search changes are measured on it:
   `--key-velocity` (heading, rise or fall and the spent wall jump in the bin
   key) and `--learn-guide` (a real-time heuristic update that raises the guide
   where expansion makes no headway, and region pick weights scaled by their
   yield). `heatmap.py` draws an archive dump over the course.

   The opt-in `--wall-aware-guide` corrects blocked-grid queries using visible
   connections to free cells and prevents through-wall target seeds. A two-seed,
   six-pairing ablation remains mixed; Fox/Fox's alcove is still unsolved under
   its short budgets. The clean-start Mario/Fox example chains jumps, a wall
   jump and an upward air dodge into the alcove, then hits with back air; it
   matches Dolphin through tick 708 (`mario-fox-wall-guide-entry-01`). A Pichu/Fox
   entry using up special matches through tick 659 (`pichu-fox-wall-guide-entry-01`).
   These bounded first-target cases and neutral calibrations are regression
   evidence, not full-course completions. See [navigation experiments](../navigation-search.md)
   for all controls, remote-attack distinctions and remaining movement-resource
   work. No course coordinates or character-specific timings were added to search.

   First round (15 workers, seed 11, two minutes per recorded puzzle, three per
   scratch puzzle; ticks from the prefix to the first break, with the seconds
   to find it where it took more than a few):

   | puzzle (human ticks) | base | learn | velocity | both |
   |---|---|---|---|---|
   | after00 target 2 (118) | 161 | 172 | 169 | 143 |
   | after01 target 1 (23) | 26 | 26 | 26 | 26 |
   | after02 target 5 (22) | 32 | 36 | 51 | 36 |
   | after03 target 4, the pit (154) | 214 @45 s | 148 @100 s | none | 157 @100 s |
   | after04 target 3 (125) | 51 | 51 | 54 | 54 |
   | after05 target 6, the alcove (142) | none | none | none | none |
   | after06 target 7 (49) | 75 | 63 | 120 | 67 |
   | after07 target 8 (23) | 28 | 23 | 22 | 23 |
   | after08 target 9 (24) | 35 | 35 | 35 | 35 |
   | after09 target 0 (115) | 152 | 107 | 106 | 138 |
   | scratch targets solved of ten | 9 | 7 | 7 | 6 |

   The learned guide finds shorter breaks on the long puzzles (the pit under
   the human's count, target 0 and target 7) but reaches its first solve later,
   and the velocity key costs more than it gives (the archive grows by half and
   first solves come later or not at all), so neither flag is a default. Neither
   touches the two failures. Target 6 sits in an alcove open only from below
   (pillars at x 35 to 45 and 75 to 85, ceiling at y 130, a pass-through
   platform at y 105, the target at y 120): the human runs the floor at y 10,
   full hops at x 13 and double jumps at x 44 to land on the platform. The
   search reaches the air under the alcove only by Fire Fox, which ends in a
   helpless fall, and with a few thousand picks spread over more than ten
   thousand bins it expands the cells on the human's approach at most twice
   each. The lesson is that a target behind a
   precise jump is a problem of concentration, not of pricing: the guide prices
   the alcove correctly, but a random macro from a cell on the approach finds
   the jump with a probability too small for the picks that cell gets. That
   argues for the round-two items: state-triggered compound options (a double
   jump at a chosen position, a drift held until a height) so one macro covers
   the whole approach, and a probed navigation graph whose edges are such
   options, so that the guide prices reachability rather than distance. Scratch
   target 6 fails the same way from the neutral start, and in a 20-minute
   whole-route run from that start (seed 11, no order) the defaults reach eight
   targets with 6 among the two left, the learned guide six; neither completes,
   where the 12.41 run did, so whole-route outcomes vary by seed more than by
   either flag.

   Navigation follow-up (2026-10-13): the program fitter reserved conditional
   waits' maximum durations against a 48-tick budget and removed their follow-up
   actions before execution. Bounded server programs now account for actual
   elapsed ticks and stop on an unmet prerequisite. Experimental
   `--movement-options` adds sustained jump chains and local parameter refinement.
   The first recorded-prefix alcove run solved in 174 ticks after 12.1 seconds of
   search; another seed failed from both that prefix and the clean start within
   two minutes. This is not yet reliable alcove discovery. The
   [navigation document](../navigation-search.md) tracks experiments, validation,
   and the remaining entrance-goal and arrival-state work.
   The 174-tick continuation matches Dolphin through tick 616 on optimized and
   sanitized builds; bounded case `fox-fox-nav-alcove-01` has floor 616.

   Grounded exploration follow-up (2026-10-13): experimental surface-balanced
   launch retention, persistent local refinement and dash/landing/waveland
   proposals discovered a clean-start Fox alcove break at scene tick 523,
   without Fire Fox. The single capture matches through that interval on both
   builds; `fox-fox-launch-pool-alcove-01` has floor 523. Fox solves one of two
   seeds with the combined switches versus zero of two in the controls; other
   pairings give mixed discovery/route-quality results. Keep the switches
   experimental. Search also exposed grounded death on moving Pichu-course
   floors: admit the original positional death transition without requiring
   airborne state. Native reproducers and all 43 registered cases pass on both
   builds. The [experiment](#grounded-launch-allocation-and-travel-experiment-2026-10-13)
   preserves the ablation, repaired transfer runs and remaining allocation work.

   Isolation/refinement follow-up (2026-10-13): 32 native-only trials isolate
   ground travel, launch pooling, persistent elites and three additional leased
   refinements. Launch+ground alone finds Fox's jump/aerial-jump/air-dodge alcove
   entry (break 493); the leased arm finds break 456. Each solves one of two
   seeds, and Mario does not improve reliably; keep the switches experimental.
   A separate grounded-window prototype validates each replacement by replaying
   its preserved suffix, then cold-replaying the edited route. Three composed
   edits shorten the saved Mario first-target interval from 708 to 523 ticks;
   a Fox interval shortens 523 to 496. No new capture: these are native
   predictions. All 20 successful search routes and the shortcut outputs match
   optimized/sanitized builds, with no native stops. See the
   [experiment](#ground-travel-isolation-refinement-budgets-and-shortcut-windows-2026-10-13)
   for limits and the proposed future segment-reuse integration.

   Automatic-refinement follow-up (2026-10-13): search, puzzles and portfolio
   now optionally run grounded-window refinement after discovery, preserving
   raw routes and protected prefixes and separating discovery/refinement work.
   Sixteen paired native trials reproduce the old discovery controls exactly;
   the discovered Fox alcove route shortens 456 to 416 ticks. A separate
   surface-diverse lease-admission policy enforces its quotas but does not
   improve discovery in this two-seed sample, so it remains opt-in. The
   [pipeline experiment](#automatic-window-refinement-and-surface-admission-2026-10-13)
   records the bounded whole-course pilot and the larger-budget evaluation plan.
   Ten-minute, one-seed whole-course pilots reach eight targets with Fox and
   three with Mario; neither completes or reaches its ten-million-branch-tick
   cap. Both partial frontiers match optimized/sanitized cold replay, with no
   native stops. Larger archive throughput and discovery remain open work.
   No new Dolphin capture or change to native acceptance criteria.

   Pruning (2026-10-14): every navigation switch above was measured on one
   protocol (four spawn puzzles, target 6 first, eight seeds, two million branch
   ticks; replication on eight more seeds for the finalists). Movement options,
   the launch pool and the approach pool are each necessary for any clean-start
   Fox alcove entry, and the learned guide correction on top of them makes it
   reliable (12 of 16 seeds against 3 of 16); those four are now the search's
   defaults with `--no-*` ablation switches. The velocity key, wall-aware guide,
   ground options, persistent elites, leased and diverse refinements, checkpoints
   retention and the composable grammar measured no gain and were removed; the
   dated entries above record what they were. Mario on Fox's course stayed
   unsolved by everything at two million branch ticks (at most 4 of 16); the
   [budget sweep](#mariofox-budget-sweep-2026-10-17)
   (2026-10-17) solves it on 7 of 8 seeds at ten million and 8 of 8 at fifty,
   under both the default and `--no-learn-guide` arms, so it was a budget
   artefact rather than a missing mechanism.
   Driver selection memoises each cell's guide estimate, since recomputing it
   for every live cell each round took a third of the driver's wall time. The
   [pruning benchmark](#pruning-benchmark-2026-10-14) has
   the full table.

   Simulation wrapper (2026-10-14): `native/sim.py` gives the probed navigation
   graph and a future goal-conditioned controller one interface over the route
   server: a world per origin, parked start snapshots that episodes fork from,
   tick-level actions (90, held for k ticks) and movement-option programs, and a
   fixed-order fighter-neutral observation (state, goal offset and guide
   distance, rays against the collision lines, attributes measured by probing
   the engine). Throughput is Python-bound at about 3,500 observed decisions per
   second on 15 processes; a batched native step is the next lever. The first
   graph probe shows Fox's spawn exit needs search-grade allocation per edge,
   not a fixed option grid, so `native/graph.py` builds the graph with the
   search itself (`Search(floors=...)`: every other floor a goal, the first
   landing on each recorded with its pads). Fox's full floor graph: 18 of 18
   floors, 237 cold-verified edges, 36 million branch ticks in 16 minutes. The
   batched simulation step (`'T'` binary state reply, pipelined `SimBatch`)
   gives about 12,700 observed-off and 6,500 observed-on decisions per second
   on 15 processes. Using the graph to price targets or to seed the archive
   does not help the search on Fox's course, where the pruned search already
   solves all ten recorded puzzles and completes the course from spawn in
   minutes (22.03 s and 39.08 s on two seeds); graph routes are evidence for
   imitation. Mario on Fox's course, the pairing the target search could not
   crack, completes from spawn on both seeds tried (41.36 s and 36.72 s, in
   five and three minutes of search).
   Refinement of those routes with the existing tools (trim with techniques,
   shortcut passes, seeded search): Fox 22.03 to 15.28 s in about an hour,
   Mario 36.72 to 26.21 s in 70 minutes with one seeded search; trimming
   dominates the wall clock on long routes (16 and 47 minutes) and the
   shortcut passes accepted nothing on trimmed routes. Both refined routes
   match Dolphin through completion (2026-10-17): `fox-fox-whole-refined-01`
   has floor 1042 and `mario-mario-on-fox-whole-refined-01` floor 1698. The
   unrefined routes stay native predictions. Movies and per-target
   timelines are under `local/search/whole/dtm/`. See
   [navigation experiments](#next-work-and-acceptance).

   Share immutable assets only after a write audit (Young Link's initialization
   writes through archive-backed attributes).
