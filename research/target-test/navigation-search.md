# Route search: current state

How the native search discovers routes, what each mechanism measured, and what to do
next. The [native plan](native-plan.md) governs scope and validation;
[native/README.md](native/README.md) documents flags and commands. Dated experiments,
run locations, settings and per-seed detail are in the
[evidence log](experiments/navigation-history.md); section names below point into it.

## Objective and acceptance bar

Discover routes for any supported fighter on any of the 25 normal courses, including
mismatch pairings, from a clean start. Movement capabilities come from native state,
measured attributes or simulation; opportunities come from collision geometry or
observed trajectories. Nothing is authored per pairing: no waypoints, jump heights,
tuned sequences or human continuation inputs. The current objective is discovery
and optimization of fast whole-course routes. The user explicitly admitted
character specialization and layered character/general models as experiments on
2026-11-08. Character mechanics can shape proposal families; their usefulness must
be measured across courses, including mismatches, rather than assumed from a
successful demonstration.

Every route is a native prediction until a Dolphin capture matches. Optimized/sanitized
cold-replay agreement checks native consistency only.

## Status

- **Routes are discovered and refined in policy space without steering, and all five
  of Ganondorf's pairings with no TAS record are under their RTA times that way.** A
  segment controller that sees the course's geometry, with a table over break orders,
  took Fox's course from the search's 1497 frames to 736 (RTA 747, steered 745) and
  Pikachu's from 2055 to 724 (RTA 725). Shared digs of the routes' stretches, and a trim
  of the result, then took Kirby's to 752 (RTA 763), Captain Falcon's to 681 (RTA 682)
  and Ice Climbers' to 809 (RTA 810). All five are captured and matched; three of the
  margins are one frame. See
  [Route refinement in policy space](#route-refinement-in-policy-space).
- **A frame-level search now refines routes and searches orders with no controller.**
  [`frame_beam.py`](native/frame_beam.py) tries every input on every tick from a beam of
  kept states, and [`frame_orders.py`](native/frame_orders.py) searches other orders of
  the targets with it. On Ganondorf / Bowser's course, the first pairing aimed at a TAS
  record rather than an RTA one (8.40 s, 504 frames; RTA 550), the beam took a tour run's
  663-frame route to 603, the order search took that to 556, the beam with full hops
  and riding took it to 541, and two passes of a beam that can jump sideways and hold a
  drift took it to **495 (8.25 s, `beam-495-01`, captured and matched): under the
  recorded TAS**, with no order, constraint or input chosen by hand. The order
  search's swaps of neighbouring targets, each judged on its own stretch, then found the
  recorded runs' one up air for the second and third targets and took it to 488
  (`beam-488-01`). On Ganondorf / Donkey Kong's course (RTA 599 frames, TAS 533) the
  same tools, with three changes that course showed the need of (what can act judged by
  motion and not by the attacks' flag, a band of the order searched in one pass, riding
  a known route by trial), took the search's 1481-frame route to 632 and the order
  search took that to **528 (8.80 s, `beam-528-01`, captured and matched): under the
  recorded TAS's 8.88 s**, as on Bowser's course. A search's states are now page images
  in a route arena and not a process each, which with one compiler flag doubled its
  pace, and a trim after each beam pass finds ticks the beam does not. On Ganondorf /
  Samus's course (RTA 10.57 s, TAS 9.72 s, 583 frames) the same tools were run as one
  unattended loop ([`frame_course.py`](native/frame_course.py)) from a coarse
  2,796-frame seed, and its fourth round came to **569 frames (9.48 s, `beam-569-01`,
  captured and matched): under the recorded TAS by fourteen frames**. See
  [the frame beam](#route-refinement-in-policy-space).
- **The 2026-11-08 quality screen does not justify a new default.** Three isolated
  prototypes produce useful individual routes, with mixed paired results. The
  [results and next experiments](#route-quality-experiments-2026-11-08) distinguish
  route time, completion coverage, computation and capture evidence. Earlier
  learned-navigation results below remain historical evidence; their checkpoints
  are unavailable on the current host.
- **Navigation is reliable on the frozen benchmark.** The default search solves all
  twelve spawn puzzles on every seed at ten million branch ticks (Fox's alcove and
  Mario's climb included), with no native stops.
- **Whole-course completion works for every pairing tried that a human can finish, bar the tube escapes.** First
  solutions from spawn took 22-47 s of route time (Fox 15.28 s after refinement; the
  human Fox route is 7.3 s). Captured and matched through completion: Fox, Mario on
  Fox's course, eight Ganondorf/Marth-course pairings, Jigglypuff/Yoshi,
  Falco/Falco, Marth/Falco, Ganondorf/Yoshi, Ganondorf/Falco and Young Link/Young Link.
  Open: Jigglypuff (and Link) leaving Young Link's tube; Fox and Ganondorf there are expected negatives.
- **The learned target navigator pays on held-out stages and on real courses.**
  With a quarter of each pick's proposals as its rollouts, navigator 03 completes
  every suite V stage at 0.24 of the default's cost and the suite W real-course
  pairings at 0.53 (cheaper on 18 of 28, no completion lost), Fox-trained and
  zero-shot on the other fighters; a further generation, with or without the
  stages its own search newly solved, changes nothing on V, which is
  saturated for first-completion cost; see
  [Learned navigation](#learned-navigation).
- **Opt-in mechanisms are undecided.** Projectiles, reach pricing, families and mined
  macros each unlocked or sped one case but none moved the puzzle benchmark; the
  benchmark is saturated, so it cannot rank them (see [Next work](#next-work)).
- **Moving stages are the weakest area** (dataset 02: 7 of 21 stages with a moving
  platform complete against 16 of 24 without).

## Mechanisms

Defaults, each with a `--no-*` ablation switch. Selected states always retain
executable input prefixes; geometry associations are advisory (moving stages); the
runner decides what executes, and reports count executed techniques apart from
proposed inputs.

| Mechanism | Purpose and boundary |
|---|---|
| Bounded `Program(steps, limit)` | Budgets actual elapsed ticks; a timed-out prerequisite aborts a bounded program. |
| Movement options (`navigation.py`) | Half the non-strike proposals: running jumps, double jumps, wall-jump chains, upward dodges, and the apex-triggered menu (double jump, air dodge, fast fall, aerial, special) with an apex chain of maximal climb stages, each drawing its own drift. 120-tick programs. |
| Approach pool | Up to 256 intermediate arrivals near the next target, across contact, momentum and jump-resource contexts; about a third of ordinary picks. |
| Launch pool | A third of each round's picks reserved for grounded setups across sampled surfaces; 256 states, 32 per surface; no target-distance ranking. |
| Learned guide | LRTA\* raises on the Dijkstra field where expansions make no headway, plus region pick weights scaled by yield. Needed for reliable alcove entry on the legacy raster; costs about 60% more ticks and finds shorter first routes. |

Opt-in, with the evidence-based verdict:

| Switch | What it does | Verdict |
|---|---|---|
| `--projectiles` | Measured per-fighter projectile envelopes seed the guide and add covering specials as strikes; envelope grows from each launch surface | Wash on puzzles, 3x branches. Completed Young Link's course (29.40 s, captured) and Samus on Marth's; needed late-arrival near points. |
| `--reach-pricing` | Prices a state by what its unspent jumps, wall jump and special can still reach | With the apex chain completed Ganondorf on Yoshi's (29.20 s) and on Falco's (24.18 s), both captured; one seed each. |
| `--families` | Resamples proposal families by decayed advantage (AWR rule, floored) | Wash twice (puzzles, widen suite). |
| `--mined` | Replays segments mined from branch logs by state class and geometry signature | Wash on puzzles; harmful across fighters (Mario's library on Fox: later on 8/8 seeds); 3/3 better on whole-course Fox with its own library. |
| `--graph`, `--any-order` | Floor-graph pricing and seeding | Harmful on Fox; the graph's value is its cold-verified edges as evidence. |
| `--shortcut-passes N` | Grounded-window refinement after discovery; protects prefixes, cold-verifies edits | Saved 40 ticks on one Fox route, nothing on trimmed routes. |
| `--log-branches` | Writes every proposal and arrival to `branches.jsonl.gz` (65 B/row) | Dataset for mined macros and learned models; leaves the random stream untouched. |

Removed after measuring no gain: composable movement grammar, ground travel options,
persistent/leased elites, surface-diverse admission, broad checkpoint retention, the
velocity bin key, the wall-aware guide. The
[evidence log](experiments/navigation-history.md#pruning-benchmark-2026-10-14) has the
ablation table.

## Measurement protocol

- **Frozen puzzle benchmark:** [launch suite](native/puzzles/navigation-launch-v1.json)
  (Fox/Fox, Mario/Fox, Bowser/Pichu, Fox/Pichu; target 6 first, spawn start),
  seeds 11-18, 15 workers, 64 branches, **ten million branch ticks**, paired per-seed
  sign test against the default arm. Supplementary:
  [widen suite](native/puzzles/navigation-widen-v1.json) (eight Ganondorf/Marth-course
  pairings, a transfer check, not a discriminator) and
  [projectile suite](native/puzzles/projectiles-v1.json).
- **Whole-course smoke:** one search from spawn per pairing, seed 11, ten minutes,
  first solution; the first solution is captured.
- **Stress pairings** with user-supplied ground truth (never search parameters): Fox
  cannot finish Young Link's course; Ganondorf cannot escape its pit there; Ganondorf
  on Yoshi's target 4 needs jump + double jump + up special from the left; Jigglypuff
  escapes Young Link's tube by jump, rising Pound in a delay window and air dodge;
  Falco's top-left target usually needs a damage boost for fighters without a wall jump.
- Report completion rate, target coverage on failures, work and time to first
  completion, raw and refined route length, pipeline cost, and native stops separately.
  Declare seeds, budgets and thresholds first. Discovery caps are checked at round
  boundaries and exclude setup and replay. Recorded-prefix success is not setup
  discovery; shorter traversal is judged after reliability.

## Headline results

| Result | Source section |
|---|---|
| Movement options, launch pool and approach pool are each necessary for any clean-start Fox alcove entry (0/8 without any one). Learned guide: 3/16 -> 12/16 (p 0.003). | [Pruning benchmark](experiments/navigation-history.md#pruning-benchmark-2026-10-14) |
| Mario/Fox "unsolved" was a budget artefact: 1/8 at 2M, 7/8 at 10M, 8/8 at 50M. | [Budget sweep](experiments/navigation-history.md#mariofox-budget-sweep-2026-10-17) |
| Eight Ganondorf/Marth-course pairings all complete from spawn (7.4-29.8 s), all captured and matched. | [Widening](experiments/navigation-history.md#benchmark-widening-ganondorfs-and-marths-courses-2026-10-17) |
| Hazards and flippers are used as boosts when they point the right way; nothing in the search distinguishes them from other geometry. | same |
| Stress misses were commitment chains (Ganondorf's climb, Jigglypuff's tube escape) and reach through geometry (Young Link's enclosed target). Apex chain + reach pricing solved the Ganondorf climbs, projectiles the enclosed target; the Jigglypuff escape is open. | [Stress test](experiments/navigation-history.md#reachability-stress-test-yoshis-young-links-and-falcos-courses-2026-10-17) |
| Proposal quality is not the bottleneck: mined rows break targets 2-5x as often as random macros, with no sooner first break. Cost is in cell selection and pricing. | [Mined macros](experiments/navigation-history.md#mined-macros-2026-10-18) |
| Floor graph: Fox 18/18 floors, 237 cold-verified edges; Mario 253 edges (8M ticks per launch floor). | [Next work (old)](experiments/navigation-history.md#next-work-and-acceptance) |
| Whole-course refinement dominates wall time (trim 16-47 min per long route): Fox 22.03 -> 15.28 s, Mario 36.72 -> 26.21 s, both captured. | same |

Capture-qualified bounded intervals (floors in
[ratchet-floors.json](native/coverage/ratchet-floors.json)): `fox-fox-nav-alcove-01`
(616), `pichu-fox-wall-guide-entry-01` (659), `mario-fox-wall-guide-entry-01` (708),
`fox-fox-launch-pool-alcove-01` (523); whole-course routes are listed in the plan's
current-state table and the ratchet file.

### Native boundary errors the search exposed

Each had an exact reproducer, and the frozen pre-fix build rejected the same state.
The reproducers started from Windows-host captures and were retired with them on
2026-11-07 (git history keeps them); the fixes stay in the source, and the moveset
tours exercise the same paths.
Preserve original error-bearing trials; native stops contribute no candidate states and
are reported apart from simulated deaths.

| Boundary | Regression |
|---|---|
| Mario cape retirement must cancel pending item effects without spawning effects or consuming RNG | `test_item_effects.py` (retired) |
| Bottom death while grounded on a moving floor | `test_ground_death.py` (retired) |
| Death while holding an item (Peach's pulled turnip) | `test_item_death.py` (retired) |
| Heavy-hit background flash requested an unresolved display service | `test_bg_flash.py` (retired) |
| Dying with a pulled bomb or after a self-inflicted bomb hit | `test_self_bomb_death.py` (retired) |
| Striking one's own article (Link's bomb detonation) | `test_article_hit.py` (retired) |
| Yoshi up-air landing: runtime figatrees must keep their own type bit (classical scale), which shifts ECB bones | pinned by `yoshi-yoshi-on-yoshi-whole-smoke-01` (floor 1406, Windows host) |

## Virtual stages

Synthetic courses are training and stress data only, never evidence. `virtual_stage.py`
writes a `BTTVST2` trailer carrying a synthetic map object (joint tree, animation
tracks, semantic target/flipper pairs, collision bindings, hazard table) in place of the
host course's; the original `mpLib` load, binding, animation and per-frame collision
refresh run unchanged. Supported: static and moving or appearing platforms, sweeping
targets, hazard blocks (fire records), flippers. Deferred: rotating/scaling platforms
(dynamic line group), spline `PATH` tracks (so Falco's, Mewtwo's and Luigi's courses
cannot be rebuilt by `from_course`).

Acceptance is the round trip: Fox's whole course and `fox-fox11-18-hazard-01`, Pichu's,
Young Link's, Zelda's and Sheik's recordings replay observation for observation through
the virtual path. Details in the
[evidence log](experiments/navigation-history.md#virtual-stages-with-moving-geometry-moving-targets-and-hazards-2026-10-18-late)
and [native/README.md](native/README.md#virtual-stages).

Datasets (`virtual_dataset.py`, two million branch ticks and three minutes per stage,
first completion, every deepest route cold-replayed):

| Dataset | Runs | Completed | Rows | Note |
|---|---:|---:|---:|---|
| 01, static | 36 | 30 | 1.33M | Fox and Mario hosts; the six stalls are strike selection and budget |
| 02, moving features on | 60 | 38 | 2.54M | adds Ganondorf/Yoshi host; moving platforms hurt completion; hazards and flippers neutral |

Generator caveats: targets can land in a 10-unit slot under a ceiling, which real
courses never do; whether a human could finish each unsolved stage is unchecked.

## Learned navigation

Agreed with the user 2026-10-20 (tools in
[native/README.md](native/README.md#replay-and-search-api)). The search
stays the outer loop. A goal-conditioned actor-critic trained on virtual stages
contributes a critic for cell selection and pricing and an actor as a share of
proposals. The engine is deterministic and resettable, so Go-Explore's
robustification phase has no counterpart: a found route is final. Learning's value
here is amortization and generalization, priors that make search on a new pairing
cheaper, and expressing commitment chains. The order is offline critic → critic in
search → PPO actor, with Fox first and other fighters after.

Declared before any training ([learn-split-v1.json](native/puzzles/learn-split-v1.json)):
- **Held-out courses:** Marth's, Yoshi's, Young Link's, Falco's, Luigi's and
  Mewtwo's. They are never jittered, trained on or tuned on, and are evaluated
  on their real archives.
- **Jitter sources:** the remaining courses `from_course` can represent. Fox's
  and Pichu's courses are among them, so they are seen.
- **Held-out seeds:** generator seeds 900000 to 900999 and jitter seeds
  910000 to 910999.
- **Held-out fighters:** Falco and Samus.

Evaluation:
- **Suite V:** held-out generated stages the oracle solved (24 static, 24 moving).
- **Suite W:** whole-course real pairings at phase gates. Every pairing but Fox's
  and Mario's runs on a held-out course, and the suite includes Pichu on Luigi's
  course for moving hazards.
- **Suite P:** the frozen puzzles, as a regression check.

Results go to the [ledger](experiments/ledger.jsonl), and a mechanism is accepted
when the paired sign test on V favours it (p < 0.05) with completions on V and W
no lower than the default minus one. V must first separate the default from
`--no-learn-guide` (positive control).

Findings that shaped the build:

- **Archive trees are wide and shallow.** A 3,287-cell tree had 3,169 leaves
  (median depth 9), and only 31 cells lay on a lineage that broke a target.
  Hindsight ticks-to-target labels are therefore about 1% of cells and never
  see dead ends. The first critic is trained instead on **pick value**: the
  best advantage among one expansion's proposals (Search.advantage). Every pick
  carries this label, and it targets selection directly.
- **One search uses about three cores:** load average 3 with 15 workers. The
  Python driver is the bottleneck, so datasets run four searches of four
  workers side by side.
- **`TRACK_TICKS = 1000` freezes the target track and guide after tick 1000,**
  while discovery routes run 1,300 to 2,800 ticks. Unfixed.
- **Rays read the guide's 60-tick samples,** so they are stale on moving
  platforms. Unfixed.
- **Generated stages took their host's blast zone.** They now carry Fox's frame.
- **`sim.Actions` re-presses a held jump every k=6 ticks,** which likely denies
  jumpsquat ≥6 fighters a full hop. `ActionsV2` continues a held jump.

The frozen suite (seed 11) reproduces `apexbench2-default-s11` branch for branch with
all of the above in place, so the default search is unchanged.

Results on suite V (48 stages, Fox, seed 11, 3M branch ticks; ledger rows):

| Arm | Completed | vs `--no-learn-guide`: cheaper / dearer, median cost ratio |
|---|---|---|
| default (learned guide on) | 42 | 13 / 35 (sign p 0.002), 1.14 |
| `--no-learn-guide` | 48 | reference |
| pick critic, share 0.25, on default | 46 | 11 / 37 (p 0.0002), 1.15 |
| pick critic, share 0.25, on `--no-learn-guide` | 47 | 23 / 25 (p 0.89), 1.00 |
| pick critic, share 0.5, on `--no-learn-guide` | 46 | 23 / 25 (p 0.89), 1.00 |
| pick critic, share 1.0, on `--no-learn-guide` | 46 | 30 / 18 (p 0.11), 0.92 |
| PPO pilot 02 policy, share 0.25, on `--no-learn-guide` | 48 | 46 / 2 (p 8e-12), 0.39 |
| PPO pilot 02 policy, share 0.25, on default | 48 | 46 / 2 (p 8e-12), 0.43 |

The policy rows above were measured before the
2026-10-22 fix to proposal tags in `Search.round`: without `--families`,
ordinary macros carried no tags, so the `policy` tags fell on the first
ordinary macros instead of on the rollouts. Rollout ticks were counted twice,
those macros' ticks not at all, and `policy` branch-log rows were ordinary
macros. The ledger keeps those rows as `policy-02`; the corrected arm is
`policy-02-fix`, cheaper than them on every stage (median ratio 0.81), so the
bias overstated the policy's cost.

Re-run 2026-10-24 against the default (the macro planner and the meso skill
with it; ledger rows):

| Arm | Completed | vs default: cheaper / dearer, median cost ratio |
|---|---|---|
| default | 42 | reference |
| `--macro-prior` | 45 | 25 / 20 (p 0.55), 1.00 |
| `--meso-policy` meso-04 | 48 | 36 / 12 (p 0.0007), 0.85 [0.75, 0.91] |
| `--macro-prior --meso-policy` meso-04 | 47 | 34 / 14 (p 0.006), 0.89 |
| `--policy` pilot 02 (`policy-02-fix`) | 48 | 48 / 0 (p 7e-15), 0.31 [0.26, 0.38] |
| `--policy` pilot 02 `--meso-policy` meso-04 | 48 | 48 / 0 (p 7e-15), 0.28 [0.25, 0.33] |
| `--policy` navigator 03 | 48 | 48 / 0 (p 7e-15), 0.24 [0.21, 0.25] |
| `--policy` navigator 04 (relabelled stages added) | 48 | 48 / 0 (p 7e-15), 0.22 [0.20, 0.25] |
| `--policy` navigator 04 control (oracle stages only) | 48 | 48 / 0 (p 7e-15), 0.21 [0.19, 0.24] |

- **A second navigator generation pays again.** Navigator 03 continues
  pilot 02 under ActionsV3 (its v2 weights widened, new rows at exp(-1) of
  the row they copy) on datasets 03 and 04 (44 folders, jitters included)
  for 9.2e6 decisions in 3.0 h. Its held-out success on the logged stages
  (16 stages, 256 episodes per evaluation) rises from 0.61 over the first
  third to 0.75 over the last, peaking at 0.84 and still noisy (the last
  three: 0.83, 0.68, 0.63), so the eval is small rather than the policy
  converged. In search it is cheaper than pilot 02 on 40 of 48 stages
  (median ratio 0.76 [0.67, 0.84], Wilcoxon p 4e-6) and 0.24 of the
  default; the eight dearer stages are four `default` and four `static`
  presets, ratio 1.0 to 1.6. Each generation so far has paid in V; real
  courses (suite W) decide whether the gain transfers.
- **A third generation does not pay on V, with or without new stages.**
  Navigator 03's search, at the oracle's own budget, solves 45 of the 132
  dataset 04 training stages the oracle left unsolved (`stage_suite.py
  relabel`). Navigator 04 continues navigator 03 on every solved stage, old
  and new (9.2e6 decisions, 3.3 h; held-out eval 0.78 at the end, 0.89 at
  best); a control continues it on the oracle-solved stages alone (0.85 and
  0.90). Against navigator 03 neither is distinguishable: navigator 04 is
  cheaper on 27 stages and dearer on 21 (ratio 0.98 [0.94, 1.03], sign p
  0.47), the control on 29 and 19 (0.98 [0.89, 1.03], p 0.19), and the two
  against each other split 24 and 24. Suite V is saturated for the cost of a
  first completion: every arm from navigator 03 on completes every stage in
  about 13 s of wall time, a fifth of the default's cost, and the stages the
  relabel adds are not the stages V asks about. Route time is the measure
  with headroom left (see [Next work](#next-work)).
- **The target navigator is the component that pays.** Pilot 02's rollouts
  act on every pick, reach their target on 58% of rollouts and take 29% of
  all branch ticks; the search completes every stage at 0.31 times the cost.
  The meso skill does not stack on it: against `policy-02-fix` the combined
  arm is cheaper on 25 stages and dearer on 23 (median ratio 0.995).
- **The meso skill pays a little, the macro prior nothing.** meso-04
  (ActionsV3, demonstrations, 9.2e6 decisions: 76% greedy success on held-out
  landing tasks) lands 84% of its rollouts for 10% of the ticks, but it may
  only act on the 32% of eligible picks whose plan crosses a landing before
  its next break; the rest are strikes. Reaching a landing is one step removed
  from a break. The planner's order prior matches its Spearman 0.23 against
  the oracle's order: a wash.
- **The skill's weak band is partly the horizon.** Of the oracle's 15,787
  zone-to-zone moves on dataset 04, 8% rise 100+ units, and the oracle itself
  needs more than the 300-tick horizon for 31% of those; the skill lands 29%
  of such held-out tasks greedily.

- **The positive control separates in reverse.** LRTA* (the learned guide) pays
  on real-course traps such as Fox's alcove, and the generator builds none, so on
  V it only delays the search. Learned arms are compared against both baselines,
  and V does not stand in for real courses until the generator builds dead ends.
- **The pick critic passes offline and fails in search.** Trained on 220k picks
  from 275 dataset-03 stages, it ranks held-out stages' picks at Spearman 0.72
  (the prior: -0.42), yet adds nothing to either baseline, like families and
  mined macros before it. Even at the full share the gain (0.92) is not
  significant and costs two completions: cell selection is a weak lever on V.
- **PPO learns goal reaching on held-out stages.** Pilot 02 (backward-curriculum
  starts 30 to 240 ticks before an oracle break, 240-tick horizon, 1.8M decisions,
  31 minutes) rises from 12% to 68% success on held-out logged stages, with
  deaths near zero. Pilot 01 learned to die instead: a death cost only the rest
  of the horizon while a timeout also paid the bootstrapped distance, so death
  now also costs the potential's clipped range. The environment runs about 1,500
  decisions a second, a third of the planned rate.
- **The policy as a proposal source is the first learned mechanism to win on V.**
  A quarter of each pick's ordinary proposals are its closed-loop rollouts (up to
  240 ticks, their ticks counted as cost). On either baseline it completes all 48
  stages at about 0.4 times the branch ticks (2.95 times faster on static stages,
  2.13 on moving ones) and under half the wall time, with routes of the same
  length. Against the default it is cheaper on 47 of 48. V is the generator's own
  distribution on held-out seeds, so this is in-distribution generalization.
- **On real courses the navigator transfers, and the second generation more.**
  Suite W (7 pairings × seeds 11-14, 20M ticks, 15-minute backstop, the policy
  on the default search, run 2026-10-28 with the corrected accounting;
  ledger rows):

  | Arm | Completed (default 22) | vs default: cheaper / dearer, median cost ratio |
  |---|---|---|
  | `--policy` pilot 02 (`policy-02-fix`) | 23 | 19 / 5 (p 0.007), 0.73 [0.54, 0.90] |
  | `--policy` navigator 03 | 22 | 18 / 5 (p 0.01), 0.53 [0.39, 0.74] |

  Navigator 03 against pilot 02: cheaper on 14 pairs, dearer on 10 (sign p
  0.54), median ratio 0.72 [0.57, 1.13] (Wilcoxon p 0.05). Both policies were
  zero-shot on every fighter but Fox; navigator 03 had seen jitters of the
  seen courses (Fox's among them), pilot 02 no real course at all. The biased
  accounting had read pilot 02 as a wash on W (ratio 0.93, p 0.27): the
  double-counted rollout ticks hid a gain of about a quarter.

  | Pairing | Completed default / pilot 02 / navigator 03 | Median cost, M ticks | Navigator 03 cheaper / dearer than default | Rollouts reaching their target (pilot 02 / navigator 03) |
  |---|---|---|---|---|
  | Samus on Marth | 4 / 4 / 4 | 7.4 / 2.5 / 1.6 | 4 / 0 | 36% / 29% |
  | Pichu on Luigi | 4 / 4 / 4 | 1.1 / 0.7 / 0.6 | 4 / 0 | 25% / 25% |
  | Falco on Falco | 4 / 4 / 4 | 2.6 / 2.3 / 1.8 | 4 / 0 | 15% / 15% |
  | Fox on Fox | 4 / 4 / 4 | 10.4 / 9.5 / 4.9 | 3 / 1 | 20% / 28% |
  | Mario on Fox | 3 / 4 / 4 | 9.5 / 10.6 / 9.0 | 2 / 2 | 10% / 16% |
  | Ganondorf on Yoshi | 3 / 3 / 2 | 9.9 / 6.8 / 7.2 | 1 / 2 | 23% / 22% |
  | Jigglypuff on Young Link | 0 / 0 / 0 | – | – | 1% / 0% |

  **The navigator's routes are slower.** Suite W measures the first
  completion, and its route time on the in-game timer
  ([`references.py`](native/references.py) `report --suite W`, the median of
  the completed seeds against the registered human recording):

  | Pairing | default | pilot 02 | navigator 03 | Own recording | Record (RTA) | Tool-assisted |
  |---|---|---|---|---|---|---|
  | Fox on Fox | 31.2 s | 32.0 s | 38.6 s | 11.18 s | 6.38 s | 5.21 s |
  | Falco on Falco | 20.5 s | 18.7 s | 28.1 s | 14.40 s | 4.53 s | 3.80 s |
  | Pichu on Luigi | 9.1 s | 17.6 s | 15.3 s | – | 2.85 s | 2.41 s |
  | Samus on Marth | 29.4 s | 30.4 s | 31.9 s | – | 8.57 s | 6.87 s |
  | Mario on Fox | 37.3 s | 34.2 s | 34.3 s | – | 9.97 s | 8.45 s |
  | Ganondorf on Yoshi | 32.2 s | 31.2 s | 33.3 s | – | 9.77 s | 8.92 s |
  | Jigglypuff on Young Link | – | – | – | – | 16.62 s | none |

  The records come from the user's snapshot sheets of 2026-10-28
  ([`resources/`](resources/), imported by `references.py import-csv`); some
  depend on exploits the search does not model (the invincibility bypass
  glitch, geometry clips, glitched burner hits), and which ones is not yet
  marked. The default's first routes are 3 to 5 times the record, the
  navigator's 3.4 to 6.2 times.

  The rollouts reach targets by the shortest path a 240-tick episode rewards,
  and the search takes the first completion they give it, so cheaper search
  buys longer routes: the objective the navigator was trained and judged on
  is cost to a completion, not the completion's time. This is the gap the
  reordered [Next work](#next-work) addresses first.

  The gain is largest on open, short-range courses (Marth's: 4.6 times
  cheaper for a fighter the policy never saw) and now reaches Fox's own course
  (2.1 times), where navigator 03's rollouts reach their target more often
  (28% against 20%): the jitters of Fox's course are in its training set, so
  that part is seen-course gain, not transfer. Ganondorf on Yoshi's course is
  the one pairing the navigator does not help: each arm fails a different
  seed at the 15-minute backstop with nine targets, target 4 never broken
  (its only known approach is a full jump, double jump and up-special from
  the left), and the policies' rollouts do not find it either. The rollouts are 23% to 46%
  of every pairing's ticks whatever they reach, so Young Link's tube, where
  none reach, is taxed and no closer. Routes are predictions; the first
  completions were captured and matched before any policy existed, and these
  runs add no new captures.
- **Real-course jitters rarely complete at 3M ticks** (Fox's own course: 0 of 6;
  it needs about 10M unjittered), so they are training data only and stay out of V.

## Route refinement in policy space

Started 2026-11-10 at the user's request: reinforcement learning for one fighter
(Ganondorf first), layered so that routing and movement are separate models, with a
reward that works at each granularity. Tools are in
[native/README.md](native/README.md#replay-and-search-api); runs, settings and the
aborted attempts are in the
[evidence log](experiments/navigation-history.md#route-refinement-in-policy-space-2026-11-10).
Every figure below is one seed.

**Why policy space.** Input-space refinement (trim, shortcuts, reorder) edits a route
and replays its suffix open loop, so an edit that moves the fighter a fraction of a
unit desyncs everything after it; trimming a policy-made 1314-frame route found five
frames. A closed-loop policy has no suffix to desync: an episode that starts at any
state of a known completing route and finishes sooner is, with that route's prefix, a
faster whole route. The engine is deterministic, so such an episode is final the
moment it cold-runs; training episodes are search trials.

**One currency.** Every layer is scored in ticks until the course is complete: a tick
costs 1/300, and a potential (minus the targets left, minus a clipped distance to one
of them) shapes exploration and is zero at completion, so among completions the
return is the time alone. A death or a missed deadline pays the time it had left plus
a margin, so no failure outranks a completion. Layers differ in what an episode is
(a whole course, a segment between two breaks) and where it starts, never in what
they are paid for. A layer paid for something else is how the earlier navigator made
search cheaper and routes slower.

| Layer | What it decides | Episode | Module |
|---|---|---|---|
| Course policy | every input, start to finish | from a sampled tick of a completing route (a lineage) to the last break | `rl_course.py` |
| Goal layer | which target to pursue next | a decision of the course policy that takes no time | `rl_course.py` (`Config.goals`) |
| Frontier | which states to start at | early arrivals at each broken set, ranked by the critic's time to finish | `rl_course.py` (`Config.frontier_share`) |
| Controller | how to break one named target from one exact state | one segment, 400-tick horizon | `rl_tour.py` |
| Table | target order | none: the earliest arrival per (broken set, last broken target), chained | `rl_tour.py` |

Results on Ganondorf on Fox's course, from the two routes the plain search gives
(2700 and 1497 frames). The agent-steered route is 745 frames and the RTA record 747;
neither was used.

| Run | Decisions | Best route, frames | Notes |
|---|---:|---:|---|
| Search (starting routes) | – | 1497 | |
| Course policy | 178M (1.9 h) | 1314 | the 2700-frame lineage reached 1927; flat for the last hour |
| + goal layer | 112M (2.0 h) | 1327 | ahead at equal decisions (1327 by 67M against 142M), then flat; the slower lineage reached 1620 |
| + frontier from the first iteration | 48M | 1490 | learns at about a third of the rate; stopped |
| + frontier gated on the critic, from the goal run's policy | 30M | 1327 | no frontier episode beat the route |
| Tour, controller from the goal run's policy | 94M over four runs | 1288 | 1376 within a minute, 1294 by ten; then stalled |
| Tour, the twenty automated search routes as seeds | 59M | 1288 | 417 table entries against 207, no better route |

Captured and matched through completion: both course-policy routes (1314, 1927) and
the tour's 1294 and 1288. Nothing here was steered: no target order, splice point or technique
was chosen by hand.

What the runs show:

- **Policy-space refinement works and its routes are real.** It improves the search's
  best route by 14% unattended, and found the hazard hit, wall tech, aerial jump and
  up-air chain on its own that the steered campaign had designed by hand.
- **A whole-course episode cannot move a route's head.** The policy rewrote only the
  tail of the 1497-frame route; its first 1023 ticks are still the search's inputs.
  Sampling noise is not the reason (greedy and sampled play from spawn both take
  about 2090 ticks). To replace the head an episode must also match the tail, which
  is already the best of thousands of trials.
- **Target order is most of the gap.** That route ends "target 9, then 0, then 6", a
  detour worth about 415 of the 569 ticks between it and the 745-frame route.
- **A goal head trained by policy gradient does not fix order.** It settles on the
  nearest target while the controls cannot yet reach a named one (goal entropy 1.39
  to 0.10 nats in two minutes without forced exploration), and with a tenth of
  choices uniform it still keeps the order its curriculum gave it.
- **The table does fix order, as far as the controller can go.** It reorders within a
  minute. It then stalls on segments the controller cannot do: the top-right target
  (6) was never reached from the left side in more than 4,000 segments, so every
  chain takes it last, from below, in about 290 ticks; the 745-frame route reaches it
  from target 4 in 206 and descends through 7, 8 and 9 in 98.
- **Allocation matters as much as learning.** Weighted by success, nine trials in ten
  went to segments that always succeed no sooner than the table holds. Weighted by
  arrivals taken per trial the table grows (109 to 176 entries in the same time),
  without a better route yet.
- **Neither the search nor more of its routes supplies the missing segment yet.** An
  eight-minute goal search from the tour route's own state (tick 728, six targets
  broken) broke 7, 8 and 9 and not 6. The twenty automated search routes do hold
  segments into 6 from the left (259 ticks from target 3, 267 from target 4), but a
  table entry is an exact state: seeding the table with all twenty gave no better
  route in 59M decisions, because another route's segment starts from another state
  and the controller is not taught by it.
- **An untouched pairing is harder.** Ganondorf on Pikachu's course (no TAS record;
  calibrated, searched and trained here with no earlier work) stayed at the search's
  2055 frames. The course policy learned to break three targets and fall (86% deaths
  at 54M decisions). The tour reached eight targets by tick 864 from an untrained
  controller (the search's route takes 1508), and from the Fox-course controller
  reached nine by tick 1411 (2100), but neither broke the last target from those
  arrivals in 1.9 hours on six workers (77M decisions each).
- **A controller trained on one course does not carry over as it is.** Started from
  the Fox-course policy, the Pikachu-course tour held fewer than half the entries of
  the run started from nothing. The observation is absolute position on purpose; a
  controller meant to transfer needs the geometry around it instead.

**Later the same day: demonstrations and geometry.** Three changes to the tour, each
measured on Ganondorf/Fox from the 1288-frame route:

| Change | Decisions | Best route, frames | What it did |
|---|---:|---:|---|
| Demonstration starts (half of segments begin partway along a search route's own segment) | 163M | 1089 | left side by tick 610 (728 before); the right side still taken from below |
| + geometry (the guide's path in the observation and in the potential, guide distance as a prior on goals), controller from scratch | 35M, then 105M | 1097, then 974 | crossed over the top within 45 minutes and took the right side from above |

Two goal searches for the crossing (eight minutes from the bottom-left state, twelve
from the state after the top-left target, four workers) found none, and no search
route holds one, so it is the controller's own: with the straight line as its
potential it never crossed in thousands of segments, and with the guide's path it did
in the first hour. The 974-frame order (1, 5, 2, 4, 3, 6, 7, 8, 9, 0) differs from the
steered route's; the user notes it resembles competitive RTA lines, and that a
different order is not a loss by itself. Judged on time alone the remaining gap is
spread over every segment (30 to 60 ticks each against the steered route) and the
205-tick return for the last target.

The same trainer on the four TAS-empty pairings at once (one controller, a table per
course, about two workers each, three hours, one search route per course as seed):

| Course | Search | Controller from scratch | From the Fox-course controller | RTA record |
|---|---:|---:|---:|---:|
| Captain Falcon's | 1554 | 1043 | 1095 | 682 |
| Ice Climbers' | 1876 | 1255 | 1218 | 810 |
| Pikachu's | 2055 | 1283 | 1152 | 725 |
| Kirby's | 9 targets | 9 targets | 9 targets | 763 |

A controller started from one course's is not reliably ahead of one started from
nothing (ahead on two courses, behind on one, at 82M decisions each), so the character
layer is unproven as a transfer and proven only as shared training. Kirby's course has
no completing route from the search or either run. Captured and matched: Fox's 977,
Captain Falcon's 1043, Ice Climbers' 1266, Pikachu's 1299 (registered runs
`tour-<frames>-01`). Ganondorf is calibrated on all 25 courses; Young Link's,
Jigglypuff's and Dr. Mario's are left out as he cannot complete them.

The next day: what an arrival has left, digs and order. Left to run, the geometry
tour reached 868 frames on Fox's course and completed Kirby's (1056), and then gained a
few frames an hour. One comparison of break times against the steered 745 route (as a
diagnosis, never a seed) located the rest. The steered order breaks the low left
target, then the one above the pit from a ledge underneath (117 ticks), and the tour's
table held that segment at over 330 ticks: its controller had made it twice in 750
tries. Three causes, each general:

- **The earliest arrival is often a spent one.** Three table entries in four were
  airborne with no jump left, because spending the double jump reaches a target
  sooner. A key is now the broken set, the last target and what the fighter has left
  to move with (grounded, a jump left, none, or only able to fall), so the table keeps
  the earliest of each and a segment that needs a jump has somewhere to start.
- **A hard segment is decided by the break before it.** From the table's arrival at
  the low left target the ledge is thirty units out of reach whatever the inputs; the
  steered route breaks that target from its other side. A *dig* (`rl_tour.Dig`,
  `--dig-share`) is an archive for one entry and one or two goals in turn: the earliest
  state per cell of fighter state, with segments started at its cells, in the manner of
  Go-Explore with the controller as the explorer. A dig over that pair of goals, from
  an arrival that had kept its jump, found the second segment in 138 ticks within
  18,000 episodes on one core; a dig of the second goal alone, from either arrival at
  the first, found nothing in 60,000.
- **A table of five thousand entries has few that matter.** Entries were ranked by
  arrival tick plus the quickest segment seen into each standing target from anywhere,
  which tells orders apart poorly, and the promising ones drew a handful of trials in
  twenty minutes. The rest of an entry is now the cheapest order of its standing
  targets (`Table.to_go`, the same subset recursion as the table itself) priced by the
  quickest segment seen from each target to each other one, per what the arrival had
  left, and by the guide's distance at an optimistic pace where none has been seen,
  raised as such segments keep failing. Goals and digs are weighted by the finish the
  entry promises through them.

- **A segment had no reason to arrive well.** Its return ended at its own break, so
  the quickest break won whatever state it left. A share of episodes
  (`--follow-share`) now names a second goal, observes it, and runs on past the first
  break toward it, so the first break is also worth how it leaves the fighter. Fox's
  and Captain Falcon's courses, flat for three hours under everything above, moved
  within the hour (841 to 804, 895 to 878): on Fox's the ninth target is now broken
  fifteen ticks later and lower, and the return to the last one takes 143 ticks
  where it took 196.

Digs are chosen by a plan made in hope (`Table.dig`): every segment between two
targets is priced at an optimistic pace along the guide until a dig has tried it, each
try raising the price, and a walk through the table's arrivals along the cheapest order
at those prices proposes each step, alone or as the last of up to three goals in turn.
Aimed by hand at the ledge segment a dig finds it in minutes on one core; aimed by the
plan, digs reached that set of four targets at tick 399 where the table held 493.

Two more steps followed from the same reading. Episodes go on through further goals
with the same odds, a few in turn now and then (Fox's 763, then 758). And a key also
holds the cell the arrival stands in (`rl_tour.PLACE`), since every table showed each
segment done twenty to sixty ticks quicker from some other arrival than from the one
its chain used: Fox's 748 within half an hour, Captain Falcon's 814 in ninety minutes.
Ice Climbers', Pikachu's and Kirby's courses did not move under either: their tables'
levels stand still, with five to ten thousand live entries sharing some seven hundred
episodes an iteration. `--order-share` answers that by running whole orders from the
origin as single episodes, each order drawn from the cheapest by the table's own
segment times, so an order's worth is measured with every break made for the next
before its segments are refined one at a time.

Whole orders moved the three slow courses by a few frames. Giving half of them to the
best route's own order (the controller bettering that route end to end, with the
table's guesses for the rest) did more: Fox's course fell to **736 frames, captured and
matched (`tour-736-01`), under the RTA record of 747 and the steered 745**, with no
agent choosing an order or a segment. It breaks the top-right target fifteen ticks
later than the 748 route and gains them back twice over on the three below it and the
return.

Later the same day, on the four courses left. Best-order episodes start from any break
of the best route, so its later segments are run as often as its first. One trainer
steps all its workers in lockstep, and the same 31 workers under four single-course
trainers, each continuing the shared controller and its own table, made about 30,000
decisions a second where one trainer made 13,000; each controller then also
specialises, as Fox's had. The input-level trimmer (`trim.py`) finds nothing on a
route made this way, so what is left is not slack in the inputs.

What a controller cannot repeat it cannot build on. Run whole from the origin on the
best route's own order, Captain Falcon's controller finished in a median of about 1100
ticks, the best of 300 tries in 980, and the table's best route takes 869: the route
is a chain of the controller's luckiest segments. `--teach-share` replays the best
route from somewhere along it and reports the decisions made (decoded from its pads,
which are the controller's own vocabulary except where a route began on a seed
route's segment); the trainer leaves them out of the policy's and critic's losses and
imitates them (`--teach-coef`).

A review of the registered runs by the user (2026-11-12) put the remaining weakness in
fine movement and in how single sections are done, not in order, and the routes agree:
none held an air dodge, a waveland or a wavedash, up-air was nearly the only attack
(six to nine uses, a quarter to a third of every route), and on the vertical courses the
up-special and its landing took 150 to 240 ticks. Plain landings and jump squats are a
small share, so the gain is in move choice and in how height is made, more than in
landing technique. Three things followed.

- **Joining the best route.** A segment that comes to stand on the ground where the
  best route does, in the same motion with the same targets broken, sooner, is offered
  the rest of the route as it is, replayed on a fork (`TourEnv.join`); likeness
  proposes and the replay decides. Drop-in stretches seldom line up, so one that
  stands only roughly there, five ticks sooner, instead carries on through the rest of
  the route's order under the controller, which is the bridge (`carry_on`). An early
  gain then reaches the end of the route at once, where before every later segment
  had to be earned again and the tables' levels stood still.
- **Techniques tried for the controller** (`--wild-share`): a wavedash, a waveland, a
  fast fall, the shield press that shortens an aerial's landing or a platform drop now
  and then took a decision's place, outside the losses. It was a trial: adopted routes
  record what had a hand in them (`via`), none of some forty adoptions had a technique
  in it, and it was removed. Every one came through `carry_on`; the exact join made none
  in the hours measured.
- **A target moved**: one whole order each worker runs is the best with one target
  taken out and put in elsewhere.

With these, in under two hours, Pikachu's course went from 799 to 732 on an order the
table had long priced cheaper and never made, and Kirby's from 943 to 791 with a ledge
jump and an aerial side-special it had not used. Captain Falcon's and Ice Climbers'
did not move.

Pikachu's course then fell to **724 frames, captured and matched, under its RTA record
of 725**, every adoption on the way through `carry_on`. Three further findings:

- **Imitation at full weight makes a copy.** Captain Falcon's controller came to finish
  every rollout in exactly its best route's 869 ticks and found nothing for hours;
  the weight is now a third, and off on the courses that stand still.
- **A course can be locked to its moving parts.** On Captain Falcon's, two targets and
  several platforms move on a 300-tick cycle and the route breaks one pair at a
  target's low point, so arrivals 5 to 21 ticks ahead of the route through the first
  seven targets are level with it by the eighth. Small gains are absorbed; only
  another order, or another way past the wait, pays.
- **An order needs turns before it is worth anything.** A pool of routes, one per
  order (`rl_tour.POOL`), each bettered against itself, keeps orders alive that are
  not yet the quickest; at six it filled with the same route's trivial variants (two
  targets hit in one swing, either way round), so it holds twenty-four, drawn by how
  near the best each has come. A dig alone on a worker finds what the same dig
  sharing one does not (`--diggers`), and half of digs start at the best route's own
  segments, by their length (`--dig-best`).

The user then described how the three RTA records left differ (2026-11-12): Ice
Climbers' starts bottom right, ends bottom left on a long falling string and passes
through geometry its first break removes; Kirby's takes the bottom-left target fifth
so the right side and the boxed-in target follow without crossing back; Captain
Falcon's takes the centre target before the left side, after a slip-off at the top
right. Asked why the system had not found them, two causes held up to measurement.

- **It saw moving geometry late.** Rays were cast at the world's lines, sampled every
  sixty ticks of an idle run: 24 lines in the wrong place at any moment on Ice
  Climbers' course (platforms twenty to fifty units off), ten on Captain Falcon's, and
  a block a break removes still solid. Rays are now cast at each state's own lines,
  through a model that asks the state only when it must (`rl_tour.Stage`: nine lines
  in ten never move and the rest follow the stage's clock; a block on Ice Climbers'
  course goes a few ticks before its target counts, so a course where anything has
  broken is asked every fourth look). The guide's paths are still from the samples.
- **An order that is not the best got none of the machinery.** Imitation, carrying on,
  hops and most digs serve the best route; Kirby's bottom-left-fifth order sat 31
  ticks behind in the pool and did not gain one in five hours. `--require "A<B,..."`
  holds a whole run to a kind of order (its best route, its pool and the orders it
  runs), stating the relation and nothing of the route. Held to "centre before the
  left side", Captain Falcon's course went from 785 to 736 in a hundred minutes,
  under the 744 that had stood for a day.

Hops (`--hop-share`) are short episodes between two places a kept route stands on the
ground, to be covered sooner than the route does; those made take about four fifths of
the route's time, and they need light imitation beside them, since a controller that
cannot repeat the rest of its route cannot cash a local gain.

**Dig sweeps (2026-11-13).** Where a tour run stalls, the slow stretches are slow by
several decisions at once: a different way off a ledge, a special that also carries the
fighter on, a jump kept for the target after. A policy that changes one of them is paid
nothing until the rest are in place, and two hours of training moved Kirby's route by one
frame. A dig has no such gradient to climb, since every state it reaches is kept by its
cell and built on, but inside a tour run each dig was one worker's, a few hundred cells,
and gone in 200 iterations. `rl_tour_dig.py` makes one dig the work of every worker:
each explores its own copy with the run's controller (5 to 50 per cent of decisions at
random, by worker), and every 15 seconds trades cells with the rest. A dig is a window
of a kept route, from one of its breaks through its next three targets, and a sweep
takes the windows in turn from the best route so far.

- *Kirby's last two targets* cost the route 284 of its 924 ticks. Fourteen workers on
  that window had the route's time in 30 seconds and 246 ticks in five minutes: 761
  frames, captured and matched, under the RTA's 763.
- *A window in the middle needs a way back.* The archive starts with the route's own
  states, and the route is each worker's best, so a grounded state that stands where the
  route does, sooner, is tried with the rest replayed (`join`); most of Captain Falcon's
  gains came that way, 735 to 683 in about two hours of sweeping, the first 26 frames
  in four minutes when a tail window broke the last four targets in another order. An
  episode that has the window's targets broken sooner than the route runs on through
  the rest of the order, and a window done at least three ticks sooner with the route no
  better is followed by a dig from where it ended through every target left. Neither
  has yet turned such a window into a better route: each one so far was a trade (a
  target taken alone that the route takes two at a time, a state the rest cannot start
  from), which the log of route against dig now shows for what it is.
- *The join was misaligned.* It matched a grounded state on place and motion and held
  the route at its last tick there, so a state one tick ahead in the same attack was
  offered the rest of the route from the attack's end; and a single tick sooner was not
  tried at all. It now matches how far through the motion the state is.
- *What a window took the route and the dig is logged*, and it is the test of a
  suspected gain. Captain Falcon's first three targets were once reported 78 ticks
  sooner, by a dig that took the centre-right target on the way up. Dug on purpose, with
  the window's first two targets swapped (every other pass does this), the stretch
  through the next target came out two ticks sooner: the route takes that target on its
  way down for nearly nothing. The first half of that route is tight, and so is all of
  Ice Climbers' at five minutes a window.
- *A dig's goals share its starts equally.* Weighted by one promise across goals, a long
  window gave nearly every start to its last goal. Cells also hold which way the fighter
  is carried, what is broken and how far through an attack it is; the last is many cells
  where a stretch is mostly attacks, and a window ends early at `--cells`.
- *Trim after digging.* Captain Falcon's sweep stopped at 683, a frame over the RTA,
  with every window reporting the dig no quicker than the route. `trim.py` took two
  ticks out of it in seven seconds (681, captured and matched): a dig keeps the earliest
  state per cell, and a whole stretch moved one tick earlier is the same cells one tick
  apart, which only an edit of the inputs sees. It had found nothing on the policy's own
  routes two days earlier and was not run again until an agent, aiming an exhaustive
  shift of three presses at the last two aerials, found the same two ticks by hand; that
  run is registered too and says so. The trimmer now also keeps an edit that finishes no
  sooner when the targets fall sooner on the whole, since an aerial that cannot start
  until the one before it ends makes the first edit of such a chain worth nothing alone.
- *Memory.* The guide's distance tables were Python lists, a float object per cell, and
  each worker built its own. Packed, and built once before the workers fork, a worker on
  Ice Climbers' course takes under 600 MB where it took 1.25 GB, which is what lets that
  course have more than a handful. A cell's way from the entry is a chain of links
  shared with the cells it continues (`rl_tour.Lead`); held whole it was four kilobytes
  a cell and exhausted the host twice.

- *The guide did not see what a break opens.* It was the geometry of a neutral run, in
  which no target breaks. On Ice Climbers' course the up-air that breaks the first
  target also breaks three blocks of the platform over it, and the guide went on pricing
  the way to the next target round that platform's far end, for every state: 237 units
  where the true way is 207. The workers' guide is now built along the best route's own
  inputs, sampled wherever a line is switched on or off.
- *What a quicker window is worth is whether a route comes of it.* With the guide
  corrected, the stretch to that course's second target dug 7 ticks quicker, and by
  hand it is plain why no route came of it: an up-air on the approach breaks the target
  sooner and leaves the fighter under the platform's edge with no jump. Kirby's first
  three targets dig 12 ticks quicker by taking the third from outside the chute its
  route falls through, where the fourth is. Three ways of cashing such a stretch are
  tried in turn, and none has yet made a route of one: the rest of the route behind
  every short bridge from the stretch's end (`splice`); the same from every state that
  stands where the route stands, sooner (`bridges`, a side process); and a dig from the
  stretch's end through every target left. The gains that did become routes came from
  windows that reach the end of the course themselves, or rejoin exactly.
- *What a stretch could take can be asked directly* (`--window TICK:A,B`). On Ice
  Climbers' course the climb from the first target to the top one, breaking nothing on
  the way, digs to 618 ticks against the route's 645 with four targets broken on the
  way: the detours are 27 ticks and the climb is the rest. The RTA is 31 ticks under
  the route, about a twentieth of that climb, and nothing found so far says where.

The same day a fault in self-imitation was found by a crash: the cache of decoded
decisions was keyed by a route's address, and once a kept route was freed the next one
allocated there was taught the freed route's decisions. Replays then fell out of step
with their own pads. Runs that improved often, the ones worth most, were the ones it hit.

Captured and matched: Fox's 736, Pikachu's 724, Kirby's 752, Captain Falcon's 681, Ice
Climbers' 809 (RTA 747, 725, 763, 682, 810).

Ice Climbers' was the last and the instructive one. For most of a day both its orders
sat at 833 and 841, tight under the trimmer and under every window, with each quicker
stretch a trade. It then went from 841 to 809 in four hours, unattended, once three
things were in place together, none of them aimed at any stretch of it: the guide built
along the route's own breaks, the join matched on how far through its motion a state is
(with one tick sooner allowed), and the worker overheads cut. The trainer held to the
RTA's kind of order moved first (841 to 829 in fifty minutes, by hops and joins and a
reordering of the upper targets); its routes were fresh, so the trimmer took nine frames
out of the first and the trainer took the trimmed route five further; a sweep of that
route took three more; another sweep reached 810, level with the RTA, and one trim made
it 809. What had looked like a route with nothing left in it was a route
the tools could not get a purchase on while the reward's notion of the way up, and the
test of whether a state had rejoined the route, were both slightly wrong.

A worker on that course spent a tenth of its time in the simulator: two fifths went to
stepping a kept route from the origin for each episode that starts along it, a fifth to
a guide field over the whole course per hop. Starting from snapshots parked at the
route's breaks and bounding a hop's field more than doubled one worker (802 to 1725
decisions a second). The trainer as a whole gained little, since it steps its workers
in lockstep and most of them wait.

Memory, not cores, bounds a run on this host: an episode slot is a forked process of
about 14 MB, and a course with moving geometry holds a guide field per sampled tick (2.4
GB per worker on Ice Climbers' at 6000 ticks; `--track-ticks` bounds it).

**The frame beam (2026-11-14).** The five pairings above ended a frame or eleven under
their RTA times, and a human TAS is far further under its RTA than that: on Bowser's
course Ganondorf's RTA record is 9.16 s (550 frames) and the TAS 8.40 s (504). Every tool
so far chooses inputs by sampling. A controller's decisions, a dig's random ones and the
trimmer's edits of them are all draws, each held some ticks, and what is kept is what a
draw happened to try. Nothing looked at a tick and asked what every input would do.

[`frame_beam.py`](native/frame_beam.py) does. It walks a route's ticks holding a frontier
of states, each a parked snapshot of the route server (half a megabyte, where a worker's
episode slot is fourteen). On each tick every state tries each pad of a 145-pad vocabulary
for one tick; children are told apart by a fine cell of fighter state (a unit of position,
a quarter unit a tick of velocity, motion and frame, facing, jumps, the targets broken),
the first to reach a cell keeps it, and the frontier is cut to a beam. All of a tick's
requests go out before any reply is read, so the snapshots run on every core and one
Python process directs them, at about 25,000 one-tick branches a second. Which pads can
differ from which kind of state is learned as it goes and kept per fighter: without it
every state would cost 145 forks, with it about 15.

The cut is where it took four tries, and each failure is a property of the problem rather
than of this course:

- *Stages.* The route's own order of targets gives the stages, and a state competes
  within its stage. Retiring a stage once the next was first reached lost everything: a
  whole-route pass led its route at nine of ten targets, by up to 46 ticks, and finished
  one tick ahead on the route's own states. The first state through a target is often on
  its way down a pit, and its arrival retired every healthy state behind it. Nothing of
  a stage is now retired until a state past it has stood on ground, and then only the
  states that could not be ahead of the next stage's best even once through their own
  target. (A fixed count of ticks after that first landing was the rule for a while, and
  retired an order's search a few ticks short of the break that would have kept it.)
- *Two merits.* Guide distance knows the course's walls and nothing of the fighter. The
  last target sits under an overhang, the short way to it runs beneath a block the
  fighter cannot come up from, and every state went down it. Half the beam is now ranked
  by progress along the route's own way through the stage (for the place the route
  passes that is best to make for, the ticks it had left there and the way to it round
  the walls), the one way known to work; the other half still goes by the guide, which is
  what finds a way the route never took. Round the walls matters: measured straight, a
  state under the platform a way runs along is as near the way as one standing on it.
- *Where a state can act.* Judged by where it is, an air dodge leads the beam for the
  ticks of its burst and is a helpless fall for good after; a roll likewise. Each child
  that cannot act is now followed, with no input, to where it first can, and judged from
  there with the ticks that took; one that dies first is dropped, and one that breaks
  its target on the way is ahead of everything not there yet.
- *Kinds of movement.* A beam cut on merit alone fills with one idea's variants, the same
  jump drifted a little more or less, so each kind of movement (motion, phase, facing,
  jumps, the sign of the velocity, the targets broken) keeps only its few best.

One failure hid under all the rest for a day. Which pads are worth trying from a state is
learned from which pads' children differ, and two inputs matter without their children
differing at once. One was known from the start (a shield press before an aerial lands
halves the landing) and is pressed outright. The other was not: the jump button let go at
any time during the squat before a jump makes the hop a short one, every frame of the
squat looks the same with it held or not, so the two were one choice and the search let
go at once. No route it wrote had a full hop in it. It climbed Bowser's staircase on
short hops, second jumps and air dodges onto each step, and nothing in a route's time
said a kind of jump was missing. What showed it was a hand probe of one stretch, played
as a player would, that landed eleven ticks sooner than the search's best and was nowhere
in its frontier: every jump there topped out at a short hop's height. Held and let go
are now both tried on each tick of a squat.

Two more were in how a lead is carried, and they looked for a long time like a property
of the course: pass after pass led its route by ten or twenty ticks at the eighth and
ninth targets and finished level with it.

- *A sure break was put first.* A state whose committed move would break its target was
  ranked ahead of every state not yet sure of its own. Such states are every drift and
  timing of whichever attack lands first, they filled the beam, and the state that waits
  two ticks for the attack that sets up the target after was never kept. A sure break now
  ranks by the ticks it takes, like anything else.
- *A lead had to be earned again.* A state that stands at the top of the staircase
  seventeen ticks before its route does has the rest of the route's inputs to finish
  seventeen ticks sooner with, and a graft by hand did exactly that. The beam had to find
  those inputs again one at a time, against every state that looked nearer, and it never
  did. A state that stands as a known route stands at a later tick now rides that route
  (takes its inputs from there) for as long as it has broken what the route had, outside
  the cut: what a dig's join does, at the frame.

With full hops and riding the 556-frame route went to 543 from its sixth target on, and
541 trimmed (`beam-541-01`, captured and matched): under the RTA record.

Then two more of the first kind, which between them were worth more than everything
before. Each was found by the same method: a stretch played by hand as a player would,
found sooner than the search's best, and its states looked for in the search's frontier.

- *The search could not jump sideways.* The stick on the last tick of the squat is the
  jump's speed sideways, and the engine reads it a tick late: that tick's child is the
  same squatting state whatever the stick, the first of them was kept (the stick let go),
  and every jump from a standstill went straight up. A fighter whose air speed is 0.78 a
  tick left the ground at 0 where a player leaves it at 0.9, and at 0.44 from a dash where
  a player has 1.3. The search had crossed every gap on second jumps and air dodges, which
  take the stick at once. This is the full hop's failure again, and it is now learned
  rather than listed: a kind's first expansions follow each pad with three ticks of
  nothing, pads whose children share a cell and part afterwards are choices of their own,
  and such a pad's child is a state of its own.
- *A drift held was a drift given up.* A cell is a unit wide and a quarter of a unit a
  tick fast; a tick of the stick held in the air changes a fighter's speed by a
  twentieth. The child that held the stick and the child that let it go were one cell,
  the first was kept, and the first was the one that let go, tick after tick: a fall
  drifted at four fifths of the fighter's air speed, and an attack that had to be carried
  to its target was found by its rollout and dropped the tick after, when its own
  stick-held child lost its cell to the sibling that would miss. A cell now keeps two of
  its children, the one moving least to the right and the one moving most.

The second showed a third thing the search does unprompted once it can: a hit takes no
notice of floors. The last target sits under the top of an L-shaped block, and every route
had gone round to its open side; the search now jumps over the block and breaks the target
through its top with a down air.

From the 541-frame route one pass with both made 514 and a second 495, each captured and
matched (`beam-514-01`, `beam-495-01`, 2026-11-14): 8.25 s against the recorded TAS's
8.40. The order is the one the order search found at 556; what changed is how each
stretch of it is moved through. The second pass's gains came where the first had opened
a way: the pass after a new kind of input is the one that uses it everywhere, since its
route's own ways then run through the places the input reaches.

What the two failures have in common with the full hop is worth more than any of them.
Each was a thing the fighter can do that the search's own bookkeeping made unreachable,
none showed in any measure the search reports, and each looked like the course: a climb
that takes a hundred ticks, a lead that will not carry. A search that plateaus well short
of a known time is missing a kind of input before it is missing width, and the way to
find which is to play one stretch by hand and look for its states in the frontier.

Two failures were the machine's. A snapshot is a fork of its parent's, and forking slows
with every generation of ancestry behind it: by a route's 500th tick the search ran at a
seventh of its pace with nine tenths of the host's time in the kernel. The frontier is
now replayed from the origin every 32 ticks. And states seen were keyed by a tuple's
hash, which is the same for -1 and -2: cells one grain apart in velocity were one state.
A third came with the longer requests of learning what is read late: a snapshot answers
as it reads, a request longer than its socket holds was sent whole before any reply was
read, and the two ends waited on each other for good. Requests are now written as the
sockets take them, between reads.

The route's own states stay in the frontier, so a pass ends no later than its route, and
a pass over a route of 790 ticks takes about fifteen minutes of the whole host. From a
tour run's route on Bowser's course after 25 minutes of training (663 frames; the search
route it grew from was 918), one pass made 620 and a second 604; the trimmer took one
more, and that 603 is captured and matched (`beam-603-01`), with inputs no earlier route
had used: half tilts, and the shield on alternate ticks of every aerial. A third pass
found nothing. What the route does by then is what a player would call tech: wavedashes
along platforms, a waveland onto each step of the course's staircase, an up-air landed
with the shield for half its lag, and a flipper beside the second target taken on
purpose, thirty ticks of hitstun that carry the fighter up and across to the third. It
also needs no route at all: given only the tour run's order, the guide and the origin, a
beam a third the size completed the course in 698 frames in ten minutes, level with the
refined route through nine targets and 95 ticks behind on the last, the one under the
overhang.

603 is still 99 frames from the TAS and 53 from the RTA record, and the beam is not
where they are. Its longest stretch, 194 ticks from the lower left up the staircase to
the eighth target, comes out within ten ticks of that however it is searched: along the
route's way, three times as wide, with committed states followed steered as well as let
go, or with no way given at all. The ways a player could take that differ in kind (by
the up special, by the floor above) were measured and are slower. What is left to vary
is the order.

**Orders (2026-11-14).** That last result changes what can be asked. Every one of the
tour run's twenty-four orders had the same large shape as its seed route, with a third of
the route spent in one climb, and a controller is paid nothing for the first tries of
another shape. [`frame_orders.py`](native/frame_orders.py) simply tries orders. A model
prices each one as the sum over its consecutive targets of what the pair takes: the
fewest ticks a searched route has taken it, or until one has, what a fit to the pairs
taken says of the way between the two. The fit is of ticks to the distance across, up
and down, and for Ganondorf's first sixteen pairs it was 0.86, 0.81 and 0.13 ticks a
unit: a fall is nearly free and nothing else is, which guide distance at one pace (the
first model) could not say, and so ranked every order that falls to a target level with
one that climbs to it. Half the fit's error is taken off, so the model leans toward what
is untried; all 3.6 million orders are ranked outright, and the best not yet searched is
searched next, from where it parts from the kept route. Each is
compared with the kept order searched the same way from the same tick, since a refined
route is ahead of any first search and against it no order would look better. Most
orders lose, and show it early: a search is given up at the first target it breaks too
late to beat its control even with every later pair going as well as the model hopes.

The first form of that comparison found nothing in fourteen orders and was wrong. A new
order was judged on one search against one search of the kept order from the same tick,
and the kept order's stretches are the only ones with refined ways to go by: a first
search of a stretch nothing has taken before is far from what the stretch is worth (the
kept order's own first search, on the guide alone, was 874 ticks, and 734 searched once
more along itself). An order within reach of the best route is now searched again along
its own route while that gains, and only then compared, with the best route's ticks.

The second order searched that way was kept: the top targets without the one on the
middle floor, down to the lower left, back up only as far as that floor for the target
left there, along it and across to the right side. It replaces the staircase climb (194
ticks) with a jump to the middle floor and a run, was 571 frames on its first search and
560 after two more along itself, and 556 trimmed (`beam-556-01`, captured and matched;
the RTA record is 550). No tour run order had that shape, and it is one move of the
model's ranking away from an order that is worse than the one it started from: the
model's first pick differed from it only in its last two targets, and lost.

A search of an order has no route of its own to go by, and on the guide alone it is at
the mercy of every place the guide is wrong: from the break before it, the target under
the overhang took 291 ticks, 179 with a fifth of the beam given to the places the search
had kept fewest states in, and 91 by the kept route's own way to that target. So a
search goes by ways rather than by a route: each target's way from every route searched
so far, in whatever order that route took it, since how a target is come at in the end
is much the same wherever the fighter came from.

**One move, two targets (2026-11-14).** The recorded runs of Bowser's course take its
second and third targets with one up air; the 495-frame route jabs the second and jumps
for the third. A hand probe (a diagnostic, in no route) confirmed the move in the engine
and what it is worth: the two targets are down a tick sooner, which is nothing, and the
fighter is twelve units lower with its move fourteen ticks nearer its end, which is
twelve to nineteen ticks at the target after, a long fall below. Locally level, ahead
over the stretch: the kind of gain a search that ranks states stage by stage is built to
miss, and it missed it three ways.

- *The stage.* A state that passes the second target by is a stage behind from the tick
  another breaks it, reckoned to a target it has left, and retired within twenty ticks.
- *The commitment.* A sure break was counted to where the fighter can act again and a
  known way to the break, so a state that had begun its move looked twenty ticks behind
  one standing beside it that had not, and a way's places ran on through the route's own
  move: states that fell to where a back air had landed, the back air not begun, led
  their stage, and the lead ended standing on the floor.
- *The model.* The order search prices an order as a sum over pairs, and one move for
  two targets is in no such sum: the order that finds it looked thirty ticks worse.

Each has a fix in [`frame_beam.py`](native/frame_beam.py) (a stage's states are reckoned
to their target and the next in either order; a rollout reports its state at each break,
a sure break is counted to it, and a way ends where its route last chose), and with all
of them a pass in the route's own order still did not find the move: the states that
pass the second target by go on by the known way to the third, which comes from below,
and the move wants the fighter falling from above. What finds it is the other order.
With the two targets swapped the further one is what every state makes for, the nearer
falls to the same move, and the search has it unprompted. `frame_orders.py --swaps` asks
that of every two targets next to each other in the order: each swap is searched on its
own stretch, from the break before the pair until the target after the pair breaks, and
judged there against the route, where the two courses are in one state again. On the
495-frame route the first swap was given up in four minutes and the second was through
its stretch seventeen ticks sooner.

The whole route keeps a quarter of it. Searched whole the swapped order was 529 frames,
517 searched once more along itself and 491 after a second time (`beam-491-01`, captured
and matched; a third found nothing): four frames under the route it began from, where
the stretch had promised seventeen. It is eighteen ticks ahead at the fourth target and
still at the sixth, fourteen at the seventh, nine at the eighth and ninth, and four at
the end. The route it began from takes a flipper's hit across the middle floor after the
seventh target and breaks the last through the top of its block, both set up to the
unit, and the new route's states arrive at each a little otherwise and sooner. Riding
does not carry them over: a state boards a route by standing about as the route stood,
and a setup that exact does not survive about. Each pass along the new route wins some
of it back. That is the open problem this leaves, and it is the general one: two routes,
each the better over a different stretch, are joined only as far as the second's inputs
can be made to take from where the first arrives.

The other seven swaps were then asked of the 491-frame route (four hours of the host in
all). Five were not ahead on their stretches. One, the fifth and sixth targets, was
twenty ticks ahead on its stretch and two behind whole, and was not kept. And the swap
of the eighth and ninth was three ticks ahead to the end and kept: 488 frames
(`beam-488-01`, captured and matched), in which the eighth target still breaks before
the ninth. A swapped order need not come out swapped. Searched with the further target
as what every state makes for, the nearer is taken on the way and not stopped for,
which is what passing a target by was meant to do within one order and did not: the
stage a state is in decides what it is ranked by, and asking for the pair the other way
round is the cheapest way to rank it by the pair.

**What can act, a band of the order, and riding by trial (2026-11-15).** Donkey Kong's
course was taken up next (Ganondorf's RTA record there is 9.99 s, 599 frames; the TAS
8.88 s, 533), with the search's own 1481-frame route to start from and three things the
Bowser work had left open: windows of the order wider than a swap, where a stretch is
judged, and the join. Each turned out to rest on something the first passes over the new
course showed plainly.

- *What can act.* A state is judged from where it can next act, and "can act" was the
  route server's test: free movement, or the engine's interrupt flag set. That flag is the
  attacks' alone. An attack clears it as it starts and its script sets it at its window;
  no other motion touches it, so after any attack that reached its window an air dodge, a
  climbing special, the helpless fall after either and a landing's lag all read as able to
  act, and were judged where they were: at the top of a burst. A climb is made of exactly
  those. The order search's first passes over this course led their routes by twenty-four
  ticks at the foot of a climb and by one at its top. The test now asks for free movement
  or an attack's own window (`free`, a condition of its own in the server; `actionable`
  is left as it was for the tools that wait on it), and the same climb, searched from the
  route's own state with the same beam, came out at 197 ticks where it had been 216. It
  costs: ten times the rollouts, about three times the wall time of a tick.
- *A band of the order.* `frame_orders.py --swaps` asks one question to a search: these
  two targets, the other way round. [`frame_beam.py --band`](native/frame_beam.py) asks
  them all in one. A state may make for any of the order's next two targets (or three),
  and is a member of a group for each: the order's own group has the beam, a group that
  takes a target out of turn a share of it, each ranked by its way to its own target, and
  the groups meet where the same targets are down. What comes after is searched once, by
  the states of every order, each judged from where it can act: there is no stretch to
  judge and no place to judge it. A group that takes a target out of turn is retired by
  the least its ticks could come to (the target it left owing nothing where one move might
  take both), since held to what the way back would take it was retired the moment the
  order's own group had its target down. On the Bowser stretch with the known answer it is
  as good as its share of the beam: the lineage that makes the double up air is, for the
  twenty ticks between its jump and its attack, one of some 250 states that look as good
  or better by every merit the cut has, and nothing tells it apart until the move is made.
  The swap's own search, with the whole beam on that order, kept it twice out of twice
  (fourteen and seventeen ticks ahead); the band at a third of the beam did not (seven).
  What a band buys is the question asked of every pair at once and the rest of the course
  searched once; what it does not buy is width.
- *Riding by trial.* A state boarded a known route by standing in the route's cell of
  place, speed, motion and frame at a later tick. Measured on Bowser's course, from the
  states of the 491-frame route against the 495-frame route it was grown from: the older
  route's inputs, run from a state only as far as that route's next break, reached the
  break in 672 of 6,700 trials at up to twenty ticks ahead, and likeness predicted none of
  it. Half the states that were carried stood more than six units from where the route
  had, half were in another motion, and on the stretch where the lead was then lost (the
  seventh target, by the flipper) the inputs carried 117 states and not one of the 47 the
  cell admitted. Run to the end of the course instead, they completed from no state
  before the last forty ticks: a route's inputs carry a different state one target on,
  not ten. So a state now boards by trial. Each tick, each count of ticks ahead from the
  furthest down to the best already riding is tried from the few children nearest where
  the route stood then, the route's inputs as far as its next break; a child they carry
  there rides, known good to that break, is tried again there for the stretch after, and
  is let go where the inputs fail it, with the search around it that many ticks ahead.
  The swapped order of Bowser's second and third targets, searched whole for the first
  time, had come out at 529 frames and taken two more passes to reach 491; with riding by
  trial (and the test of what can act) its first search is 508, fourteen ticks ahead of
  the older route through the seventh target, where it had been. What it then loses is
  not the search's to keep. The older route breaks that target into a flipper it had set
  spinning, which throws the fighter across the middle floor, and the flipper is not
  there fourteen ticks sooner: from the states of the new route no count of ticks ahead
  carries past it, in a thousand trials. A lead ends where the course keeps time. (So a
  route is also tried from a few ticks behind a state: boarded late it is still a known
  way to the end, and to a search of another order the only one.)

On Donkey Kong's course itself the order came first, and the model had to be kept from
its own seed. Fitted to the ten pairs of the search's 1481-frame route (one of them 403
ticks for a walk and a hop), it priced a unit across at 2.4 ticks with a constant of -47,
and its first pick climbed from the spawn straight to the highest target of the middle
and was given up. Fitted to pairs from searched routes alone it is 0.62, 0.94 and 0.32
ticks a unit across, up and down, and its picks are shapes a player would know: the two
targets beside the spawn, one side of the course, then the other. A first search does
not tell them apart here. Three orders of three shapes came out at 880, 863 and 865
ticks, each with two climbs of a hundred and fifty to two hundred ticks in it; what an
order is worth shows a pass later. The model's pick, searched once more along itself
with a band of two, came out at 787 ticks (662 frames) with three of its pairs the other
way round than the model had them: the high target of the right side before the moving
one beneath it, the upper of the two left targets before the lower, the far top target
before the near. A further pass with riding by trial made 770 (645 frames, 10.75 s;
`beam-645-01`, captured and matched).

The last three targets of that route (the high one of the middle, then the two at the
top, reached by a staircase) take 300 of its ticks, and were the window to widen: a band
of three from the break before them, every order of the three in one search, with the
end of the course as the judge. The first such search could not judge them. A stage was
retired by its states' ticks to two targets on, whatever the band, so a state that left
the first of three for last was held to breaking it second and was gone within sixty
ticks. A stage is now retired where every order the band allows is through the same
targets, the ones a state has left reckoned in whichever order of them is quickest. Run
again so, the order that climbs first and takes the middle target last on its way down
was kept until it had been played out, and lost on the merits: it has the far top target
at tick 626 where the route's own order has it at 689, but takes it in the air with both
jumps spent, falls past the top of the staircase, and by the search's own reckoning ends
level with the order it left. The two searches were worth thirteen ticks in the route's
own order (757 ticks, 632 frames, 10.53 s; `beam-632-01`, captured and matched). A wider
window answered the question it was asked, and here the answer was no.

A stage's first break flatters, which is why a stretch judged by it kept so little of
its lead on Bowser's course: the target can be taken from further off by a longer move.
One pass above was twenty-eight ticks ahead of its route at the first break of its
seventh target, and the route it wrote breaks that target three ticks sooner than the
one it began from. The log now also gives the first state past each stage that can act,
against the route's.

The course keeps time: two platforms and a target move on a cycle of 300 ticks, and a
stretch that meets one of them is a stretch no lead carries through unchanged.

The order then did what the passes could not. From the 632-frame route the model's
first pick (the spawn's two targets, up the left side to the middle target, the top, down
again, then the right side) was 848 ticks on its first search and 778 after two passes;
its second was given up on its last target. Its third exchanges two targets of the
first: the one above the left platform is taken on the way up, and the high middle one,
which the first climbed to, is left until the fighter is coming down from the top, where
it is a fall away. That was 812 ticks on its
first search, 688 after one pass with a band of two and 685 after a second: 560 frames,
9.33 s (`beam-560-01`, captured and matched), under the RTA record's 9.99. The same
question had been asked of the last three targets of the other shape, as a window of
three, and answered no; in this shape, with the right side still to come and the climb
made once, it is worth ninety ticks. What a target's place in an order is worth depends
on the rest of the order, and a window sees only the window.

A pass at twice the beam then made 678 ticks (553 frames, 9.21 s; `beam-553-01`, captured
and matched), twenty frames from the recorded TAS. Its states were twenty-five ticks ahead
of the route through the eighth target and the route it wrote is seven ahead throughout:
the last two targets fall to one up air from under the right side's upper floor, and
the moving one is still rising toward it (the route takes it sixty-six units up, at tick
677, twelve ticks after the other). A band of three over the last five targets,
asked for any other order of the right side from the earlier arrivals, found none
sooner; the crossing before them is sixty ticks whichever comes first. The end of this
order is set by the course's clock, and the three orders the model picked next (two a
hundred ticks behind after a pass, one given up) did not meet the clock elsewhere. The
model priced a pair of targets and knew nothing of when. It is now given the course's
track of its targets: a pair with a target that moves is priced by where the target will
be at the tick the order reaches it, and what the pair took in a route counts only for
an order that finds the target about where that route found it. That is as much of the
clock as a sum over pairs can hold; what a moving platform is worth to a climb is still
outside it, and so is everything the model's error hides: its estimates of the orders
searched here were sixty to a hundred and sixty ticks under what they refined to, and
one pick in six was kept.

That record is itself something to fit. The model saw an untried pair hopefully (the
fit's figure less half its error), which is how it finds an order nobody has tried, and
unchecked it is all it finds: every pick was an order made mostly of pairs no route had
taken, while orders put together from pairs that refined routes had taken, priced at
what those took and under the best route's ticks, stood two hundred places down the
ranking. Each untried pair is now charged the mean of what untried pairs have fallen
short by in the orders searched so far (28 ticks a pair, on this course), and the
model's next picks are orders with one or two untried pairs where they had six.

Two more things the model had wrong were found by reading what it proposed. It priced a
pair between the two targets, and a fighter does not stand where a target is: one target
here hangs under a platform the climb runs along and is broken from the platform in
passing, and between the targets it was a climb of a hundred and seventy units to the
next. A pair is now priced between places a fighter has stood to break each of its
targets, the least over those known. And an estimate was the sum of an order's pairs,
from the tick the fighter first moves, where a route's ticks are counted from the
origin: the two were set against each other eighty-five ticks apart, in what was written
above of the model's record until it was corrected, in the first calibration, and in the
test of whether a move is worth searching.

A route is refined by the ways of the routes given to it, and they need not be of its
order. The route that takes the right side first had stood at 757 ticks through three
passes; one more, at twice the beam and with the other family's best route among its
ways, made 714, and the model's next pick on it 693. The two families now stand fifteen
ticks apart, and the second does not end on the course's clock.

What a pair takes depends on where the fighter is at each end of it. The routes that
come to the left side from the floor break the target under its platform from below and
then spend forty-seven ticks on a climbing special to reach the platform for the next
target: ninety ticks for the pair, which is what the model knew of it. A route that
comes along the slanted floor of the right side arrives level with the platform, breaks
that target from above and is already where the next is taken from. The model now
reckons an order through the places a fighter has stood to each target (`chain`), a
pair costing what a route took between those two stands or what the fit says of the way
between them, and the orders one move from the best few routes are ranked by that, on
hope: such an order is cheap to ask about outright, parting late from a refined route.
The second move it chose was that one: the right side first, into the left side along
the platform, the climb, the top, and the high middle target last on the way down. It
was 710 ticks on its first search, 678 after one pass and 674 after a second (549
frames, 9.15 s; `beam-549-01`, captured and matched), and it ends on no clock. A pass
at twice the beam made 671 (546 frames, 9.10 s; `beam-546-01`, captured and matched):
thirteen frames from the recorded TAS.

How much is left in that order was then measured where it is longest. Its climb, from
the target under the platform to the far top target, is 135 of its ticks; searched
alone from the route's own state with three times the beam it broke the top target one
tick sooner. Step by step it is what the fighter's jumps allow: a stair of forty units
is a squat, twelve ticks of a full hop and seventeen of a second jump. The hopeful
estimates the moves are ranked by came to forty to eighty ticks more than hoped in the
three searched since, so each further move is a search of most of an hour with odds no
better than those. What separates this route from the recorded TAS is not in a leg this
search can shorten at its cell and its beam; it is a different order again, or a
precision of input the search does not have.

What a search costs was then looked at for the first time since the frame beam was
built, and most of it was not the game. Each state of the frontier was a forked
process and each branch a fork of that: with five hundred parked states the host spent
45 to 80 percent of its time in the kernel (every fork, exit and copy-on-write fault of
processes descended from one server takes the same locks), and a one-tick branch cost
ten ticks of the game. The frontier's states are now page images in a route arena
(`native/route_arena.c`, `arena.py`; `frame_beam.py --arena N`): workers that load an
image, run a branch where they stand and copy back the pages it wrote, which the kernel
reports. One-tick branches are five times as fast and a 133-tick stretch at 500 states
went from 284 s to 177 s; what is left is the game's own ticks in rollouts (a million
of them in that stretch, some seventy ticks each), four fifths of the time. A sixth of
a tick was calls into libm for the fused multiply-adds the contraction writes out,
which now compile to the instruction. Together a search runs at about twice its
former pace, on the same replies: `test_arena.py` holds the arena to the fork server
state for state. Where the rollouts go is the next thing to look at: a third of
their ticks follow air dodges, of which the cut keeps one in two hundred, and a
quarter follow specials it has never kept.

At that pace three things were asked the same evening. A whole pass along the 546-frame
route with three-target windows (`--band 3`, beam 500, a frontier of some 2,400 states,
an hour of the host): it led the route by ten ticks where the fighter could first act
after the seventh target, by two after the climb, and finished one tick sooner, 670 (545
frames, 9.08 s; `beam-545-01`, captured and matched: the first route found in an arena
to be put to Dolphin). The order search, its moves now ranked by the difference the
model makes between an order and the route it is a move from (the model's figure for a
route already searched is 619 where the route took 671, so hope set against a route's
ticks called three hundred orders better than the best and set against the model's own
figure for it, eight): its first move came back to the best route's own order at 670,
and its second, the left side first with the target under the platform's neighbour left
for the way down, made 673 where that family had stood at 678, still ending on the
double that the moving target allows no sooner than tick 663. Two shapes, three
searches, 670 to 673: the recorded TAS is at 658.

What moved it from there was neither a wider beam nor a finer one. A pass at half the
cell and twice the beam (most of an hour) found nothing sooner than 670; the trimmer
(`trim.py --techniques`, six minutes on eight workers) took the same route to 667 and
the left-first 671 to 665 (542 and 540 frames, `beam-542-01` and `beam-540-01`, both
captured and matched). The beam and the trimmer find different things: the trimmer
edits a route's inputs and keeps what still completes sooner, a jump left a tick
earlier in each stair of the climb, where the beam's cut had those states and let
them go. Then the order search's own pick, by the cost model's estimate once its moves
were spent: the left side first, but opening on the target at the fighter's back with
a jab, turning and jabbing the other (the second target at 111 where every route had
it at 116 or 125, and free twenty ticks sooner), the target under the platform from
below, the climb, the top, the two middle targets falling, and the right side last
with an up air to each of its high targets and no wait for the double. Its first
search was 664 ticks, one pass along itself 659 and the trim 653: **528 frames, 8.80 s
(`beam-528-01`, captured and matched), five frames under the recorded TAS's 8.88**.
Nothing in it was chosen by hand: the order is the model's, from pairs other routes
had taken, and the opening is what the first search found when the order asked the
fighter to go left.

A first search does not rank orders on this course (848, 812 and 865 ticks for orders
that refine to 778, 685 and 757), a refined one does, and an order costs two hours of
the host to refine. Each route pays its climbs a step of forty units at a time, on a
full hop and a second jump; no route here holds a ledge, because the edge probed cannot
be held (a Dark Dive rising past the main floor's edge, facing it, lands on the floor).

**A seed, a shaft and a pit (2026-11-16).** Samus's course was the next pairing set
against a TAS (9.72 s, 583 frames; RTA 10.57 s), and the first on which the loop that
found the Donkey Kong route was run as one tool and left to itself
([`frame_course.py`](native/frame_course.py): rounds of the order search, each round's
routes near the best trimmed, searched once more along themselves and trimmed again,
and the order model told what refining made of them). The course is a walled room with
a door in each side and a shaft in its floor, three targets inside, six hung around
the outside and one at the foot of the shaft; nothing under it but two platforms that
drift. Left to itself the loop stopped at three things in its first hour, each of
which the earlier courses had let pass.

- *The seed.* The order search took the route it was given as a searched one: its
  pairs' ticks as the least each pair had taken, its breaks as places to begin other
  orders from. A coarse search's 2,796-frame route has its first target, beside the
  spawn, at 63 ticks where the beam has it at nine, and every order that began with
  that target was searched from the seed's break of it. On Donkey Kong's course the
  seed's pairs were kept out of the model by hand. A seed is now said to be one
  (`--seed`): a time to beat and a way to go by, and nothing else.
- *The shaft.* The model's first pick by guide distance crosses under the course from
  the right side to the left by way of the target at the shaft's foot. The beam broke
  that target and could not get out again, outlasted its patience, and ended without a
  word: the pair cost the model nothing and its next pick began with the same five
  targets, a quarter of an hour each time. A search that outlasts its patience, or
  loses every state, now says so as a missed deadline is said; the model learns the
  pair's least from it, later orders that start the same way are begun from the last
  break they share with what it had reached, and those inputs are a way for later
  searches (they held the only crossing under the course any search had made).
- *The pit.* The next pick had nine targets down at tick 807 and the last, the one in
  the shaft, to reach from the low right. A state stood on the platform below the
  ninth target thirteen ticks later. The cut kept the states already crossing: nearer
  by every merit, each with its second jump in hand where the platform's states had
  yet to jump at all. They fell short a hundred ticks later, every one, and the stage
  with them. Run again from the same tick, the search died the same way; from the
  single state that led it there (no jump left, so every descendant lands first) it
  crossed five times in five, by a line no merit could have picked out on the way: a
  full hop under the block that overhangs the platform, a second jump held late, the
  falling kick that gives Ganondorf his second jump back, that jump under the pillar
  and an up air into the shaft. Every merit the cut has is a distance or a count of
  ticks, and over a pit the states that best them are the ones falling into it. A
  share of the beam (`--safe`, 0.04) now goes first to states on the ground: somewhere
  to try again from, and since a cell once kept is not kept again, what a standing
  state tries once the others are gone is something else. With it the same search
  completed (933 ticks), waiting on the platform for two hundred of them while the
  crossers died; a search along that route then leaves early. It is the savestate a
  player keeps at a safe place, kept by the search for itself.

The order model had three smaller things wrong, each about what a search given up
teaches. It had been counted as an order that came to the ticks it could not finish by,
which from a seed is the seed's ticks and more: the first search, stopped at one pair,
put two hundred ticks on every pair no route had taken, and the model's picks kept to
the pairs it knew (a search that outlasts its patience or loses every state is now
charged by the pair it stopped at alone). What it spent on that pair outweighed another
search that had since taken the pair. And a search that ended no nearer its target
than it began had not been stopped on the way but at the target before: every pair
from there is bounded by what was spent, until one is taken. The foot of the shaft is
such a place. It can be left, at about two hundred and fifty ticks, and a search that
does leave it teaches the model one pair where the lesson is the target: the fit prices
a pair by how far apart its targets are, and the next target hoped of from the shaft
hangs a hundred units over it. Where three pairs from a target are known, an untried
one hoped at under half the least of them is taken at that least.

Two things about searches run side by side. Two of them left a third of the host
idle, each director being what its own arena waits on; searches that share a folder of
claims pass over the orders the others have named, and the loop now runs three (the
moves, the picks beyond them, and whichever of either the other two have not taken).
And a search along a route boarded any known route it found itself a tick ahead of,
whatever that route's order: an order 160 ticks behind the best came back from its
first search along itself as the best route's own order, one tick sooner, and the
second search along it was the best route's third. It was worse than waste. Every new
order that began as the best route did shared a state with it at their last common
break, was carried from there to the end on the best route's inputs, and went into the
account at the best route's ticks as an order it never was: two of three in one
round. A search along a route now boards another route only where what is left of the
two orders is the same (the rule a first search of an order always had), which still
lets a new first half finish on a known second half; and of three searches side by
side, one now picks by hope alone, the other two charging an order for each pair no
route has taken.

A pass along a whole route was also slower here than its ticks accounted for, and a
profile of the director said why: with a band, a tick has some twenty-five thousand
children in a handful of groups, and scoring them for the cut, in the one process that
directs the search, took more of the tick than the arena spent following them. What
the cut ranks a child by reads nothing a search changes once begun, so it is now a
method of its own that forked scorers run while the arena's workers are idle
(`--scorers`): the same scores, 72 microseconds an expansion to 50 on a banded stretch
of this course. The next largest cost was then packing the programs a search follows
its states with (a few hundred of them, ninety steps and five kilobytes each for a
state in an aerial, sent some ten thousand times a tick); each is now made once and
sent as first packed.

What the loop then did, in four rounds over eight hours of the host. The first, the
model's picks from the seed: one order given up in the shaft, one of 954 ticks that two
searches along itself took to 817 and the refinement to 808 (the room's two upper
targets, the left side, the target beside the spawn on the way back, the right side,
and under the course to the shaft). The second, moves from that route: its two left
targets the other way round, 743 on a first search and 726 refined. The third, picks:
the left side first, 769 on a first search, 725 along itself, 719 refined. The fourth,
a move from that: the far left targets before the near one, which is then broken
through the floor from above on the way back and leaves the fighter under the upper
shelf: 716 on its first search, 709 along itself (584 frames, 9.73 s, a frame behind
the TAS; `beam-584-01`), and the refinement's pass at twice the beam took thirteen
ticks more and the trim two: **694 ticks, 569 frames, 9.48 s (`beam-569-01`, captured
and matched), fourteen frames under the recorded TAS's 9.72 s**. The route: a dash
off the spawn's block to the left, a down air through the left arm's floor for the
target beneath it, a jab for the one at its end, a down air through the next floor for
the third, a hop, second jump and Dark Dive to the upper shelf, a jab, a forward air
in the chimney, a neutral air past the target beside the spawn on the way down, a
waveland in the right door and two up airs outside it, a neutral air onto the platform
below, and the kick off its edge under the course with a jump and an up air into the
shaft. No order, constraint or input in it was chosen by hand. The loop was not left
wholly alone, though: it was stopped and started between rounds as each of the faults
above was mended, a pass known to be the best route's third was ended by hand in the
second round, and the fourth was ended once each of its searches had judged an order,
which the loop now does for itself. A run of the loop as it stands, from the same
seed and not touched, was begun when this was written (`local/tour/course-02-samus`).

One thing tried there came to nothing. Two fifths of the ticks a search follows come
after air dodges and a sixth after a punch, almost none of whose states end in a
route, and following each kind only as far as its kept states had needed looked like a
fifth of a search's time. Measured, it saved none: the cut keeps each kind's best few
whatever their merit, so the kept states of a long commitment are long ones.

Where the first runs left the gap. Unattended, the best Ganondorf/Fox route was 1288 frames
against 745 steered: 1.73 times, down from 2.01. What remains is not a reward problem
and no longer mainly an order problem: the table will take a better order the moment
its segments exist. It is segment discovery, the few long committed movements (the
climb to the top-right target, the opening) that neither random macros nor a policy
shaped by straight-line distance finds in a few thousand tries.

Next, in the order the evidence suggests:

1. **Teach the controller the segments the search has already found.** Every search
   route is a set of demonstrations labelled by the target each segment broke. Decode
   them into the controller's actions (`meso_demos.py` has the decoder; the course
   vocabulary must widen to the air-dodge angles it dropped) and add an imitation term
   that decays. A segment seen from one state then becomes a skill at others, which is
   what the table cannot do.
2. **Give hard segments a search of their own.** A pair of entry and goal with many
   trials, no success and a place on a promising chain is a well-posed puzzle for
   `search.py --goal` from that entry, with a budget far above eight minutes on four
   workers, and its solution is both a table arrival and a demonstration.
3. **Keep more than the earliest arrival.** The steered campaign gained about 30 frames
   by keeping a later landing. Several arrivals per key, ranked by the critic's time to
   finish, and a segment's return that ends in the table's cost to go, make arrival
   quality part of the currency.
4. **A character layer from generated stages.** Train the controller across virtual
   stages on geometry it can see (rays, the target's offset) so climbs and recoveries
   are skills before a pairing is met, then fine-tune per course. This is where the
   virtual-stage generator returns, and the Pikachu-course runs are its baseline.
5. **More than one seed, and metered work.** Every figure here is a single run on a
   shared host; repeat before promoting anything.

## Open problems

- **The oracle fails at two scales** (2026-10-21, [`landings.py`](native/landings.py)
  over every oracle-labelled stage, 3M branch ticks, one seed):

  | Stages | Solved | Unsolved, a landing never stood on (meso) | Unsolved, every landing stood on (macro) |
  |---|---|---|---|
  | Seen-course jitters (v1, 95) | 26 | 52 | 17 |
  | `PIECES`/`VOIDS` smoke (41) | 11 | 19 | 11 |
  | Earlier generator presets (192) | 178 | 9 | 5 |

  - **Meso:** the search never makes a committed climb to the next landing. For
    example, stage `pieces-smoke-01/5016` never leaves its spawn island, whose
    nearest landings are 96 to 144 units up (jump, double jump and up-special in
    one sequence).
  - **Macro:** every target is broken somewhere, but no single route links them
    within budget.

  The user reviewed these stages visually: each is completable by Fox and easy
  for a human, so the limit is the search, not the stages. The reachability fill
  ([`reachability.py`](native/reachability.py)) agrees: it rules out none of the
  141 targets no oracle broke in 488 stages.
- Jigglypuff in Young Link's tube: the escape is a chain of maximal commitments the
  grammar reaches only by accident.
- Moving stages: the guide prices a platform where a neutral run sampled it, so a
  target above a platform that has moved on is priced from a floor that is gone;
  hazards are invisible to the guide.
- Archive growth slows rounds (Fox rounds 51-100 took about twice as long as 1-50).
- Discovery routes are long (22-47 s) and refinement is the wall-clock cost.
- Re-ordering a finished route does not yet splice back: pulled-forward targets rarely
  rejoin the original remainder at the tried budget.

## Next work

### Route-quality experiments, 2026-11-08

The shared [quality panel](native/puzzles/route-quality-v1.json) separates two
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
The shared [evidence package](experiments/route-quality-v1/) preserves the baseline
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
   ([`references.py`](native/references.py): the registered human recordings,
   the user's record and tool-assisted sheets, each by provenance), and every
   run reports a ratio to the standard. Built 2026-10-28: ledger rows carry
   the route's `centiseconds` and the run's `objective`, `ledger.py compare
   --measure centiseconds` pairs arms on route time, and suite WT
   ([`bench-WT-v1.json`](native/puzzles/bench-WT-v1.json)) searches suite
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
