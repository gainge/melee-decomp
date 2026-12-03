# Learned controller viability study

> **Archived 2026-12-02.** A written study of 2026-10-18 on where a learned component
> could help the search. Learned navigation was built and judged after it
> ([verdicts](../navigation-search.md#learned-navigation)), and the frame-level course
> loop has since replaced that line of work.

Written 2026-10-18 for the [agreed plan](../experiments/navigation-history.md#plan-agreed-2026-10-18),
item 5. The question: can a learned component improve clean-start navigation
for the route search, given that human replays are unavailable (the
reference-only rule) and nothing may be authored per fighter or course? This
is a written study; no training has run. The HAL report ("Scaling pre-training
on Melee", behaviour cloning with advantage-weighted regression on 1.3M human
games) is the prior art the user asked to weigh; its data regime does not
exist here, so only its mechanisms are considered.

## What the search already produces

Every search run leaves self-generated, exactly replayable data. None of it
comes from recordings.

| Source | Per run | Contents | Use |
|---|---|---|---|
| `archive.json` | 10k to 55k cells | position, tick, broken mask, picks, category; no pads | coverage and stall analysis only |
| `starts.json.gz` | 800 to 2,000 cells | grounded, input-enabled free-movement cells with their pads from the root | episode starts for `sim.py` (`World.start_archive`), and every pad prefix is a demonstration from spawn to that cell |
| `best.json`, `solved.json`, `first.json` | one to three | the completing or goal-breaking route's pads | demonstrations with an exact return |
| floor graph reports | 237 (Fox), 253 (Mario) edges | floor-to-floor pads, cold-verified | floor transfer demonstrations |
| `branches.jsonl.gz` (`--log-branches`) | 100k to 750k rows per run | (state, program, end state, arrivals, realized advantage) per branch; datasets 01 and 02 hold 3.9M rows from generated stages | the advantage-weighted dataset |

The observation side exists: `sim.py` gives a 74-float observation (fighter
state, goal offset and guide descent, 16 rays, measured attributes, time), 90
discrete six-tick actions or any movement-option program, and about 6,500
observed decisions a second on 15 workers.

## Candidate designs, lowest risk first

**A. Contextual proposal-family policy.** Plan item 2 reweights proposal
families online per run by their measured advantage (realized guide progress
per family, clipped exponential, never zero). Design A is the same rule made
conditional on the state: a small model (a table over a few coarse state
features first, an MLP over the observation if the table shows signal) that
maps an observation to a distribution over families, trained across runs with
advantage-weighted regression on the branch log. It keeps the random macros
as the explore step and only changes which family is drawn, so every proposal
stays an ordinary program and the archive, pools and guide are untouched.
Transfer risk is low because the family alphabet is fighter-neutral and the
inputs are measured attributes and local geometry, not coordinates.

**B. Goal-conditioned six-tick controller as one proposal source.** The HAL
mechanisms that transfer: imitation of the search's own successful branches
with advantage weights, hindsight goal relabelling (any later cell on a pad
prefix is a goal that prefix reached), and autoregressive action chunks so a
proposal carries a hop, double jump and drift jointly rather than one press.
It would supply a share of each pick's macros (a quarter, say), the rest
staying random, and be measured as any other mechanism. Risk: a controller
trained on Fox's course learns Fox's course; the held-out pairing is declared
before training. Data volume is the open question: a few hundred thousand
six-tick transitions per run is enough for a small model, not for a 247M one,
and that is the intended scale.

**C. Tick-level sequence model.** HAL's shape. Not proposed: its data regime
is human replays, its problem is reactive, and the search's bottleneck is
proposal concentration, not sample throughput.

## Evaluation design

- Benchmark: the frozen protocol (four spawn puzzles, eight seeds, ten million
  branch ticks, paired per-seed sign test against the default arm) plus the
  three stress misses as evaluation puzzles.
- Held-out pairings: train on the benchmark's four pairings; test on Falco,
  Samus on Marth's course and Ganondorf on Yoshi's course, declared here.
- Cost accounting: data generation is the search runs already being made
  (the logger adds under 5 percent); training is minutes on CPU for A, under
  an hour on this host for a small B; inference per proposal is well under a
  millisecond for A and a few milliseconds for B, against 0.035 ms a tick in
  the engine, so B's inference must be batched per round.
- Outputs remain predictions until captured; a learned component changes
  nothing about validation.

## Go/no-go

The branch logger and families (plan item 2) exist. Measured since this study
(families, mined macros and projectiles are each a wash on time to solve although
mined rows break targets 2 to 5 times as often), proposal quality is not the
bottleneck, so A is demoted: the next learned component is a cost-to-go or
pick-value model for ranking cells and pricing states, trained on the branch logs
and virtual datasets (see [earlier roadmap](../experiments/navigation-history.md#earlier-roadmap)). B waits on two signals: A shows that conditioning on the
state concentrates proposals better than the per-run bandit, and the stress
misses that remain are chains the family alphabet cannot express. C is a no.

On 2026-10-20 the user chose design B's shape: a goal-conditioned actor-critic
trained by RL on virtual stages, with the critic used for selection and pricing and
the actor as a share of proposals. The order still puts the critic first: offline
critic, critic in search, then PPO for the actor, warm-started where search data
allows. The critic is first trained on pick value rather than hindsight
ticks-to-target, because archive trees label too few cells (see
[learned navigation](../navigation-search.md#learned-navigation)).

The reference-only rule is respected throughout: every datum is a branch the
native engine ran from inputs the search chose. A movement prior from human
versus play would be outside the rule and is not part of this study.
