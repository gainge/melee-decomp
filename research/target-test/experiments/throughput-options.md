# Search throughput: measurements and options (2026-12-28)

How fast the search system simulates today, what limits it, and the options for going faster.
Option A has landed; the others are for the user's decision. Measurements are from the devbox
(Ryzen 9 9950X3D, 16 cores / 32 threads, 30 GB, no discrete GPU) with `build/host-27` or variants
built in an isolated clone.

## Summary

1. **The engine already runs 0.5 to 0.9 million ticks/s on this host.** "Tens of thousands" is the
   rate of one core (36,000 to 66,000). Real searches sustained 360,000 and 527,000 ticks/s.
2. **Option A makes a tick 1.2 to 2.0 times faster** by leaving out work with no gameplay effect.
   Ganondorf on Link's course reaches 1.22 million ticks/s.
3. **A faster engine alone cannot make a search more than about 2.6 times faster.** The rest of the
   time is the Python director and the traffic between it and the workers.
4. **72 to 95% of all ticks are look-ahead rollouts** whose only use is ranking states. They are the
   largest lever that is not engine speed.
5. **Recommended order after A:** C (native search core), B (compact engine), with D
   (cheaper rollouts) tested offline alongside. E (new kernel) only if B levels off. F (GPU) is not
   recommended. G (rented cores) works at any point.

## Where the time goes

### Raw engine

Registered runs' own inputs, replayed as branches from 40 states along each run, in ticks/s:

| Pairing | 1 worker | 16 workers | 32 workers | 32 workers, one-tick branches |
|---|---|---|---|---|
| Ganondorf, Link's | 60,800 | 665,000 | 876,000 | 258,000 |
| Popo, Luigi's | 66,500 | 708,000 | 914,000 | 269,000 |
| Game & Watch, Luigi's | 64,600 | 695,000 | 898,000 | 266,000 |
| Peach, Luigi's | 38,000 | 444,000 | 589,000 | 238,000 |
| Bowser, Ice Climbers' | 36,200 | 428,000 | 506,000 | 195,000 |

- The first three columns are 60-tick branches. **One-tick branches level off near 250,000/s**
  from 16 workers on, whatever the fighter, which points to the Python director as their limit.
- A tick is 295,000 to 535,000 instructions at 3.2 to 3.9 a cycle, with about 110 L2 misses
  (Ganondorf). It is limited by the amount of computation, not by memory.
- A tick changes only 5 to 8 KB of state (whole 4-byte words), across 60 to 110 pages.

### Real searches

| | Popo's 301 arm | Ganondorf/Link, order search, beam 1000, to tick 260 |
|---|---|---|
| Wall time | 209 s | 373 s |
| Engine ticks | 114 million | 150 million |
| Share of ticks in look-ahead rollouts | 95% | 72% |
| Overall rate | 527,000 ticks/s | 359,000 ticks/s |
| Outside the arena (director only) | 60 s | 86 s |

The rates include start-up and the counting wrapper. On the Ganondorf arm the stripped build took
285 s with the same expansions, rollouts and learned kinds. Fitting the two timings splits the
373 s into about **227 s of ticks, 59 s of arena overhead and 86 s of director**. That is one run of
each build, so the split is approximate. It is where the 2.6 times limit comes from.

### Inside a tick

| Share of worker time | Ganondorf: today | stripped | Bowser: today | stripped |
|---|---|---|---|---|
| Animation keyframes, joints | 17% | 26% | 15% | 18% |
| Collision with the course | 16% | 22% | 18% | 23% |
| Matrices and vectors | 18% | 12% | 12% | 10% |
| sin, cos, sqrt, atan | 23% | 7% | 11% | 6% |
| Items and targets | 4% | 7% | 17% | 21% |
| Scheduler and native hooks | 6% | 5% | 14% | 7% |
| Archive parsed again at motion changes | 3% | 5% | 3% | 3% |
| Everything else | 12% | 17% | 10% | 12% |

## How others compare

The closest public project is [melee-sim-light](https://github.com/kyhavlov/melee-sim-light), a
simulator for reinforcement learning built from the same decompilation. All figures are their own.

| Project | Rate | Conditions |
|---|---|---|
| melee-sim-light | [124,000 frames/s per core](https://github.com/kyhavlov/melee-sim-light/blob/main/agent_docs/performance/BASELINE.md) | Same CPU model as ours, **two** fighters, no items |
| Eppie/melee-brute (a fork) | [3.35 million frames/s](https://github.com/Eppie/melee-brute/blob/tas/agent_docs/performance/BASELINE.md) | Controller search, 16 workers, Ryzen 9 7950X |

- The gap is about 2 to 3.5 times per core, with twice the fighters. It is real, but it is not
  orders of magnitude. Projects that report far more simulate much simpler games or approximate.
- Their gains came from [removing scalar work](https://github.com/kyhavlov/melee-sim-light/blob/8cf34043a/agent_docs/performance/RETAINED.md):
  compact poses (+21 to 24%), pruned dynamics chains (+12 to 23%), rejecting walls by bounding box
  (+8 to 10%). [SIMD across matches](https://github.com/kyhavlov/melee-sim-light/blob/8cf34043a/agent_docs/performance/attempts/2026-08-04-tiled-fighter-transforms.md)
  was about neutral, in a build slower overall.
- It has no licence file. Its ideas can be used; its code should not be without asking.

## Options

| | Raw rate on this host | Search speed-up | Exact? | Size | Risk |
|---|---|---|---|---|---|
| **A. Strip dead work** (landed) | 0.5 to 1.2 M (measured) | 1.3x (one arm, prototype) | Yes | Small | Low |
| **B. Compact engine** (with A) | 1.5 to 3 M | about 1.8x | Yes | Large, in steps | Medium |
| **C. Native search core** | Unchanged | about 1.4x alone, unlocks B and E | Yes | Medium to large | Medium |
| **D. Cheaper rollouts** | Unchanged | about 1.5 to 2x | Ranking only is approximate | Medium | Search quality |
| **E. New kernel** | about 6 to 12 M | needs C | Must be proven | Very large | High |
| **F. GPU** | Unknown | Unknown | Feasible | E, then more | Very high |
| **G. Rented cores** (with A) | about 5 to 12 M per large machine | Scales with searches run | Yes | Small to medium | Low |

Figures not marked as measured are projections from the Ganondorf arm's split. They assume that B
makes A's tick 2.5 times faster, C removes three quarters of the 145 s of overhead, and D removes
four fifths of rollout ticks. Together, A and C give about 2.1x, A to C about 4x, and A to D about 6x.

### A. Strip dead work from the original engine (landed 2026-12-28, `build/host-28`)

**Shape.** Keep the engine as it is and stop computing what nothing reads
([what is left out](../native/README.md#work-left-out)):

- Cloth and hair chains that nothing in gameplay rides on: about 29% of Ganondorf's tick.
- The arithmetic of body extents that only the CPU AI reads.
- Formatting work for observations that quiet runs discard: up to 9% on Bowser's run. Every check
  that can stop a run stays.
- The emulated square root, about 10% of Ganondorf's tick. The hardware instruction gives the same
  result for **all 2^32 floats** (`test_sqrt.py`).
- `-O3`, and without Ubuntu's default hardening flags: 7 to 13%.

`host-28` against `host-27`, 60-tick branches:

| | Peach, Luigi's | Ganondorf, Link's | Bowser, Ice Climbers' | Game & Watch, Luigi's |
|---|---|---|---|---|
| 1 worker | 1.99x | 1.69x | 1.23x | 1.20x |
| 32 workers | 1.72x | 1.53x | 1.18x | 1.16x |
| 32 workers, ticks/s | 919,000 | 1,218,000 | 545,000 | 947,000 |

**Evidence.** The full gate, both tiers (82 of 82, all 99 Dolphin references among them), all 214
registered runs, and a sweep of the 29 fighters on the 25 courses
([`pairing_sweep.py`](../native/pairing_sweep.py)): 5,800 walks and 4.1 million ticks with every state
and observation the same, and 358 native stops alike in both builds.

**What it took to be right.** Two shortcuts that looked safe were not, and each passed weaker checks:

- Skipping every chain passed all 214 registered runs and failed 3 of the 99 references: Fox's tail
  carries hurtboxes that course flippers hit.
- Leaving out the whole extents pass passed the runs **and** the references. The sweep found it
  changes Mewtwo's and Fox's tail contacts in 3 pairings: the pass also refreshes the joints their
  tails restart from. Keeping that refresh costs 4 to 6% on Ganondorf's and Bowser's runs.

Compilers are nearly used up beyond this. Clang 22 was exact but only 2 to 7% faster, and profile
guidance had gained 1.4%. Link-time optimisation does not link yet.

### B. Compact engine, still from the decompilation

**Shape.** Replace the engine's general machinery one subsystem at a time, each step gated:

1. Bake animations into per-motion, per-frame samples. A tick interprets 200 to 320 keyframe channels.
2. Reject walls by bounding box before testing them. A tick runs 180 to 360 line intersections.
3. Cache the parsed archive that each motion change reads again (3 to 5%).
4. Give unhit targets and blocks a fast path. Bowser's run schedules about 450 callbacks a tick.
5. Move live state into one contiguous block, so that saving and undoing is one small copy.

- **For:** exact throughout; every step pays by itself; the public project shows these gains on this
  CPU. Step 5 also attacks memory, which caps the host at two full-width searches.
- **Against:** native code moves away from the original source, so future fighter work must know both.
- **Expected:** 2 to 3 times over A. This is an estimate from their results and our profile.
- **First step:** item 3, then item 2. Both are contained and easy to gate.

### C. Native search core

**Shape.** Move the inner loop (expand, tell states apart, follow, score, cut, keep) from Python into
native workers that share memory. Python keeps orders, vocabulary, loops and reports. A worker can
then follow a child straight after expanding it, with no message or second load.

- **For:** it removes the ceiling every engine option runs into, and the 250,000/s limit on one-tick
  branches. Without it, a tenfold engine is worth about 2.2 times.
- **Against:** `frame_beam.py` is 3,100 lines of tuned behaviour. The port must give the same route and
  expansion count, which the frozen arms can check. Ranking ideas become slower to try.
- **First step:** keep ranking in Python and move only reply decoding, cell keys and duplicate
  removal. That tests the gain before committing to the rest.

### D. Cheaper rollouts

**Shape.** A rollout asks only where and when a committed state can next act, and what it breaks on the
way. Use a small approximate model for that and run the exact engine on the states near the cut.
Every kept state still comes from the exact engine, so routes stay exact.

- **For:** it targets 72 to 95% of ticks. Searches already produce millions of labelled examples to
  test a model against, offline and at no risk.
- **Against:** a wrong ranking loses routes silently. Single searches already vary by tens of ticks, so
  proving no loss takes repeated runs on several pairings.
- **Looks weak:** caching rollouts instead. On Popo's arm 37% of rollout ticks reach an end state
  already seen (13% by full state). In both arms only 18 to 24% of airborne rollout ticks repeat a
  starting motion and velocity.
- **First step:** record rollouts from two searches and measure how often a simple model changes which
  states survive the cut. Stop there if it does so often.

### E. New kernel

**Shape.** Write a Break the Targets simulator from scratch: one fighter, one course, flat arrays, baked
poses and SIMD within the tick. The current engine becomes the oracle, giving unlimited test cases.

- **For:** the highest ceiling. A tick truly needs about 40 matrices, 120 sines and cosines, 60 square
  roots and a few hundred line tests (Ganondorf). That suggests 1 to 2 microseconds, or 0.5 to 1
  million ticks/s per core. This is an estimate from counts, not a measurement.
- **Against:** every fighter's special moves, items and course elements must be rewritten and proven.
  The Fox tail case shows how a rare interaction passes hundreds of runs and is still wrong.
- **Worth it only if** B levels off, C is done, and searches demonstrably gain from the extra speed.

### F. GPU

**Shape.** Run E's kernel for thousands of states at once on a graphics card.

- **For:** arithmetic is not the obstacle. NVIDIA documents IEEE-correct add, multiply and fused
  multiply-add.
- **Against:** this host has no such card. Branch-heavy games gain little: the closest study, Atari on
  a GPU, reports [3.6 times a CPU](https://proceedings.neurips.cc/paper_files/paper/2020/file/e4d78a6b4d93e1d79241f7b282fa3413-Paper.pdf).
  Madrona's direct GPU port ran [over 3 times slower than its CPU version](https://madrona-engine.github.io/shacklett_siggraph23.pdf)
  before a redesign. It depends on E.

### G. Rented cores

**Shape.** Run a loop's independent searches (orders, descent neighbours, noise seeds) on other machines.
A 192-core AWS c8a.48xlarge is listed at about [$10.35 an hour, or $3.71 spot](https://instances.vantage.sh/aws/ec2/c8a.48xlarge)
(2026-12-28; other sites list different spot prices).

- **For:** no engine work and no fidelity risk. Memory grows with the cores. With A, one machine would
  give roughly 5 to 12 million ticks/s, assuming three quarters of our per-core rate.
- **Against:** it does not make a single search faster. It costs money, needs a job runner, and puts
  game assets on a rented machine, which is the user's call.

## Is speed the limit?

Partly. In this project's own records, a beam of 1800 gained nothing over 1500 on a stalled order,
and a beam of 500 once found a 303 where 1500 gave up. Loops reach most of their result in 2 to 5
hours and then stall. Faster ticks shorten loops and allow more orders, seeds and pairings a day.
They will not by themselves break a stall.

Ticks/s is therefore a poor target: D would lower it while speeding the search up. Better measures are
**seconds for a frozen search to reach the same result** and **searches finished an hour**.

## Limits of this evidence

- The end-to-end gain is one run of each build on one arm, with A's prototype, whose raw rate was up
  to 8% above the landed build's. The projections and the "stripped" profile columns are the prototype's too.
- The profiles cover two pairings, and the raw rates five.
- External figures are the projects' own and were not reproduced. The Melee ones were checked at
  their source. The GPU, floating-point and price figures come from a research pass and were not checked again.

The measuring scripts are in `local/scratch/perf/throughput-spike/` (ignored by git).
