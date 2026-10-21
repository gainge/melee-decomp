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
tuned sequences or human continuation inputs. Priority order (user, 2026-10-17/18):
**generalized clean-start navigation first, route time second.** Fast movement and
climbing should emerge from measured parameters, a generic grammar and learned
weighting; character-specific options are a last resort.

Every route is a native prediction until a Dolphin capture matches. Optimized/sanitized
cold-replay agreement checks native consistency only.

## Status

- **Navigation is reliable on the frozen benchmark.** The default search solves all
  twelve spawn puzzles on every seed at ten million branch ticks (Fox's alcove and
  Mario's climb included), with no native stops.
- **Whole-course completion works for every pairing tried that a human can finish, bar the tube escapes.** First
  solutions from spawn took 22-47 s of route time (Fox 15.28 s after refinement; the
  human Fox route is 7.3 s). Captured and matched through completion: Fox, Mario on
  Fox's course, eight Ganondorf/Marth-course pairings, Jigglypuff/Yoshi,
  Falco/Falco, Marth/Falco, Ganondorf/Yoshi, Ganondorf/Falco and Young Link/Young Link.
  Open: Jigglypuff (and Link) leaving Young Link's tube; Fox and Ganondorf there are expected negatives.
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

Each has an exact reproducer, and the frozen pre-fix build rejects the same state.
Preserve original error-bearing trials; native stops contribute no candidate states and
are reported apart from simulated deaths.

| Boundary | Regression |
|---|---|
| Mario cape retirement must cancel pending item effects without spawning effects or consuming RNG | [test_item_effects.py](native/test_item_effects.py) |
| Bottom death while grounded on a moving floor | [test_ground_death.py](native/test_ground_death.py) |
| Death while holding an item (Peach's pulled turnip) | [test_item_death.py](native/test_item_death.py) |
| Heavy-hit background flash requested an unresolved display service | [test_bg_flash.py](native/test_bg_flash.py) |
| Dying with a pulled bomb or after a self-inflicted bomb hit | [test_self_bomb_death.py](native/test_self_bomb_death.py) |
| Striking one's own article (Link's bomb detonation) | [test_article_hit.py](native/test_article_hit.py) |
| Yoshi up-air landing: runtime figatrees must keep their own type bit (classical scale), which shifts ECB bones | pinned by `yoshi-yoshi-on-yoshi-whole-smoke-01` (floor 1406) |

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
- **On real courses it does not yet transfer as a whole.** Suite W (7 pairings ×
  seeds 11-14, 20M ticks, policy on the default search): 23 completions against
  22, cheaper on 14 of 21 pairs where both completed and dearer on 10 (sign p 0.54),
  median cost ratio 0.93 [0.66, 1.09]. The Fox-only policy was zero-shot on every
  fighter but Fox.

  | Pairing | Completed default / policy | Policy cheaper / dearer | Median cost, M ticks | Rollouts reaching their target |
  |---|---|---|---|---|
  | Samus on Marth | 4 / 4 | 4 / 0 | 7.4 / 3.2 | 37% |
  | Pichu on Luigi | 4 / 4 | 3 / 1 | 1.1 / 0.8 | 30% |
  | Falco on Falco | 4 / 4 | 2 / 2 | 2.6 / 2.8 | 17% |
  | Ganondorf on Yoshi | 3 / 3 | 2 / 2 | 9.9 / 8.8 | 22% |
  | Mario on Fox | 3 / 4 | 2 / 2 | 9.5 / 13.5 | 10% |
  | Fox on Fox | 4 / 4 | 1 / 3 | 10.4 / 11.9 | 21% |
  | Jigglypuff on Young Link | 0 / 0 | – | – | 1% |

  The gain is largest where routes are open and short-range (Marth's course, about
  2.3 times cheaper on every seed, for a fighter the policy never saw) and absent on
  Fox's own course, whose cost is dominated by the alcove the generator does not
  build (the frozen target track past tick 1,000 may also mislead its observations;
  untested). The policy's rollouts are a
  quarter of the cost on every pairing, so where they rarely reach (Mario on Fox,
  the tube) they mostly tax the search.
- **Real-course jitters rarely complete at 3M ticks** (Fox's own course: 0 of 6;
  it needs about 10M unjittered), so they are training data only and stay out of V.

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

Ordered by leverage, from the plan agreed 2026-10-18, the measured evidence and a
synthesis of what is blocking evaluation.

1. **Replace the saturated benchmark.** The puzzle suite is 8/8 everywhere at ten
   million ticks, so every mechanism since reads as a wash. Build a whole-course
   benchmark (benchmark, widen and stress pairings x eight seeds; completion rate,
   branches and wall to first completion, first-route ticks) and a held-out
   virtual-stage suite whose stage seeds never inform tuning or training (hundreds of
   stages give the power eight-seed sign tests lack). Keep results in one
   machine-readable ledger instead of prose tables.
2. **Multi-seed the single-seed wins, then decide defaults.** Ganondorf/Yoshi,
   Ganondorf/Falco (reach pricing + apex chain) and Young Link (`--projectiles`)
   each completed on one seed. Run eight seeds each plus an all-opt-ins arm on the
   whole-course benchmark; turn on what pays and remove what does not.
3. **Invest in selection and pricing, not proposals.** Better macros did not shorten
   time to solve, so train a cost-to-go / pick-value model on the branch logs and
   dataset 01/02 (hindsight labels; features are the `sim.py` observation plus guide
   distance) and use it to rank cells and price states beside the Dijkstra + LRTA\*
   guide. This reorders the [controller study](controller-study.md): value and
   selection first, a goal-conditioned controller only if stress-miss chains remain
   inexpressible. Declare held-out real courses before training.
4. **Moving-aware pricing and hazard lines.** A time-indexed floor field (or pricing
   from the platform's track) and hazard lines priced as walls or boosts; measure on
   dataset 02's unsolved seeds before changing defaults. Real moving courses (Pichu)
   benefit too.
5. **Close the last reachability miss by measurement.** Jigglypuff's tube escape.
   Try the held-back "repeat a press with a delay" grammar shape only if the
   benchmark of step 1 shows sampling cannot concentrate on partial progress;
   otherwise let step 3 carry it.
6. **Separate discovery from optimization.** Re-solve a reordered route's remainder
   as the original route's own ordered segments (seeded) rather than a free search;
   make trimming incremental with early exit; add a continue-from-first-solution mode
   with splicing; report discovery and refinement cost separately with their own
   budgets.
7. **Throughput.** Profile the archive-growth slowdown; build the native fan-out hub
   for `sim.py` (worth it past about 13,000 decisions/s); consider an in-process
   reset only if short branches dominate; measure the Dolphin-vs-native break-even.
8. **Use search as a native-bug fuzzer.** Search has surfaced seven native boundary
   errors. Sample routes from every new pairing run through the
   [capture queue](dolphin-launcher.md#capture-queue) within `dolphin-queue-policy.json`,
   import, fix and raise floors: the highest-yield validation per Dolphin hour.
9. **Virtual-stage completeness.** Rotating/scaling platforms, spline tracks, the two
   generator fixes above, and a human-possible filter so an unsolved stage is a
   meaningful negative.
10. **Deferred:** tick-level sequence model (data regime does not exist), GPU,
    distributed search. Untested lever: treating the canonical clock (RNG seed) as a
    route degree of freedom.

Cold-replay successful witnesses across optimized and sanitized builds. Submit
representative breakthroughs and suspected deviations to the capture queue, import
results, fix mismatches and register matching cases and floors. Learning is not a
prerequisite or a validation gate; snapshot search and exact simulation stay the core.
