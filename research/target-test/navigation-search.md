# Route search

How the native search finds and refines routes, why it is built the way it is, where it
stands, and what is open. Running the unattended loop on a pairing is in
[course-loop.md](course-loop.md); each tool's flags are in its `--help` and
[native/README.md](native/README.md). Dated runs, settings and per-round detail are in
the [evidence log](experiments/navigation-history.md), whose appendix also holds this
document's text through 2026-11-16 (the navigation search, learned navigation, the
segment controller and the frame-level search's first courses, narrated as they
happened).

## Objective and acceptance bar

Find fast routes for any registered fighter on any of the 25 normal courses, mismatch
pairings included, from a clean start, and judge them on the in-game timer. Movement
comes from native state, measured attributes or simulation; opportunities come from
collision geometry or observed trajectories. Nothing is authored per pairing: no
waypoints, jump heights, target orders, tuned sequences or human continuation inputs,
and no splits or inputs taken from known routes. A record or a hand-played line may be
set beside a route to locate where the search loses time; it never becomes an input.
Character specialization and layered character/general models were admitted by the
user as experiments (2026-11-08); their worth is measured across courses, not assumed
from one demonstration.

That rule is the unattended search's, and what its results mean rests on it: they are what
it finds by itself. A person or an agent may also direct a route (an order, a place to stand,
a move to try) with the [search API](agent-guide.md). Such a route is **directed**: it is
registered as one, with what directed it, and neither seeds an unattended run nor is counted
among its results. Decided by the user on 2026-12-31.

Every route is a native prediction until a Dolphin capture matches it through
completion. Optimized/sanitized cold-replay agreement checks native consistency only.
The Invincibility Bypass Glitch is a property of a case's start state
([plan](native-plan.md#optional-invincibility-bypass-glitch-ibg)); its times are as valid as
standard ones, so an IBG route is compared with the same references, and IBG is an
annotation on a time.

## Status

The unattended loop ([`frame_course.py`](native/frame_course.py)) is the route-search
system. Its best route on each pairing it has run, each captured and matched through
completion and registered in the [run viewer](run-viewer.md):

| Fighter, course | Frames | Ticks | Timer | References (user's sheets) | Run | How |
|---|---:|---:|---:|---|---|---|
| Ganondorf, Bowser's | 488 | 613 | 8.13 | TAS 8.40, RTA 9.16 | `beam-488-01` | frame tools step by step, before the loop |
| Ganondorf, Donkey Kong's | 528 | 653 | 8.80 | TAS 8.88, RTA 9.99 | `beam-528-01` | the same |
| Ganondorf, Samus's | 566 | 691 | 9.43 | TAS 9.72, RTA 10.57 | `beam-566-01` | loop, untouched, from a seed |
| Ganondorf, Zelda's | 578 | 703 | 9.63 | TAS 9.72, RTA 10.95 | `beam-zelda-578-01` | loop with no seed, then a stretch polish |
| Ganondorf, Yoshi's | 534 | 659 | 8.90 | TAS 8.92, RTA 9.77 | `beam-yoshi-534-01` | loop from a seed |
| Ganondorf, Link's | 473 | 598 | 7.88 | TAS 8.58, RTA 9.90 | `beam-link-473-01` | loop from a seed |
| Ganondorf, Pichu's | 481 | 606 | 8.01 | TAS 8.08, RTA 8.65 | `beam-pichu-481-01` | loop from a seed |
| Ganondorf, Fox's | 590 | 715 | 9.83 | RTA 12.45 | `beam-fox-590-01` | loop with no seed |
| Ganondorf, Pikachu's | 636 | 761 | 10.60 | RTA 12.08 | `beam-pikachu-636-01` | loop from a seed |
| Ganondorf, Captain Falcon's | 607 | 732 | 10.11 | RTA 11.36 | `beam-falcon-607-01` | loop from a seed |
| Ganondorf, Kirby's | 669 | 794 | 11.15 | RTA 12.72 | `beam-kirby-669-01` | loop from the tour's 752-frame route |
| Ganondorf, Ice Climbers' | 708 | 833 | 11.80 | RTA 13.50 | `beam-ics-708-01` | loop from a seed |
| Female Wireframe, Mewtwo's | 305 | 430 | 5.08 | RTA 6.99 | `beam-fwf-mewtwo-305-01` | loop from the case alone; the same with IBG |
| Mario, Marth's, IBG | 473 | 598 | 7.88 | TAS 7.60, RTA 7.78 | `beam-mario-marth-ibg-473-01` | loop with no seed |
| Mario, Yoshi's | 435 | 560 | 7.25 | TAS 7.60, RTA 7.93 | `beam-mario-yoshi-435-01` | loop with no seed |

Frames are ticks minus 125 on every case run so far. The reference times are the user's
snapshot sheets ([`resources/`](resources/)) and [`runs/records.json`](runs/records.json);
the sheets do not say which rules a time keeps (clips, burner hits), so a route
under one is not by that alone a record. Every figure is one run on one seed. The seeds
are coarse first routes from `search.py --reach-pricing`; the Kirby's run began from the
segment controller's route because the seeder never completed that course. Ganondorf
cannot complete Young Link's, Jigglypuff's or Dr. Mario's courses; the other calibrated
pairings have not been run.

## Route refinement

Two generations of unattended refinement were built, each starting from what the last
could make and judged on route time alone. The first chose inputs by sampling: a
segment controller trained by reinforcement learning, chained through a table of break
orders ([earlier mechanisms](#segment-controller-and-table)). The second, the current
one, looks at every tick and asks what every input would do, and searches target orders
directly, with no trained model.

### Frame-level search

[`frame_beam.py`](native/frame_beam.py) walks a route's ticks holding a frontier of
states. On each tick every state tries each pad of the fighter's vocabulary; children are
told apart by a fine cell of fighter state (place, speed, motion and frame, facing,
jumps, ground or air, targets broken), the first to reach a cell keeps it, and the
frontier is cut to a beam. A sampler keeps what a draw happened to try; a beam over
every pad keeps what each tick allows, which is where a TAS differs from an RTA.

What the cut has to get right, each learned on a course and none particular to it:

- **Stages.** A state competes with states making for the same target. Nothing of a
  stage is retired until a state past it has stood on ground, and then only states that
  could not catch the next stage's best: the first state through a target is often on
  its way down a pit.
- **Two merits.** Half the beam goes by progress along known ways round the walls, the
  ways that are known to work; half by the guide's distance, which is what finds a way
  no route took.
- **Judged where it can act.** A state in an air dodge, a climbing special or a landing
  is followed with no input to where it can next act, and judged there with the ticks
  that took. Judged where it is, a burst leads the beam and is a helpless fall after.
- **Kinds and niches.** A beam cut on merit alone fills with one idea's variants, so
  each kind of movement keeps only its few best; `--each` keeps every niche's best
  first, which is what a deep pass buys.
- **Inputs whose effect shows later.** Two pads whose children share a cell and part a
  few ticks on are choices of their own (the jump released during the squat, the stick
  on the squat's last tick, a drift held), and a cell keeps two children, the one
  moving least to the right and the one moving most. Each of these, missing, held a
  course well short of a known time with nothing in the search's measures to show it.
- **A lead is carried.** A state that stands about as a known route stood, sooner, is
  tried on that route's inputs as far as its next break (riding by trial); likeness
  alone predicts nothing of whether the inputs still carry it.
- **A band of the order.** A state may make for any of the order's next two or three
  targets, so one search asks every neighbouring swap at once; one move that breaks two
  targets is in no pairwise sum.
- **A safe share.** Over a pit the states best by every merit are the ones falling into
  it, so a share of the beam goes first to states on the ground.

A search's states are page images in a route arena ([`route_arena.c`](native/route_arena.c)),
not processes: forked snapshots spent most of the host's time in kernel locks. A pass
reads its vocabulary and does not write it, and ties are broken the same way in every
process, so a pass run again is the same pass.

[`trim.py`](native/trim.py) `--techniques` edits a route's inputs and keeps what still
completes sooner: a whole stretch moved a tick earlier is the same cells a tick apart,
which only an edit sees. [`pare.py`](native/pare.py) takes out the inputs that change
nothing, for reading and capture.

### Order search

[`frame_orders.py`](native/frame_orders.py) searches target orders with the beam. A model
prices an order as a chain of pairs between places a fighter has stood to break each
target: what a searched route took for the pair, or a fit of ticks to the distance
across, up and down (a fall is nearly free and nothing else is). Why it is built so:

- **A first search does not rank orders; a refined one does.** An order within reach of
  the best is searched again along its own route while that gains, and only then
  compared. First searches are given up against what the best order's own first search
  came to, not against a refined route.
- **Hope is charged.** Untried pairs are priced hopefully, which is how the model finds
  an order nobody has tried; unchecked it picks only those, so each is charged what
  untried pairs have fallen short by so far. `--survey` measures the most hoped-for
  untried pairs on stretches of their own.
- **Ways, not routes.** A search goes by each target's way from every route searched,
  in whatever order that route took it, and begins where the fighter last stood able to
  act before the orders part.
- **Joins.** Two routes with the same targets down at a place, one sooner, are joined
  there (`--joins`): the first half of one, the way on of the other.
- **Moving targets.** A pair with a moving target is priced by where the target will be
  when the order reaches it, and a cycle survey (`window_survey.py`) prices a state by
  the phase it can make.
- **Side by side.** Three searches share a folder of claims so each takes orders the
  others have not; with no seed the first round's three are far apart (`--apart`).

A search given up still teaches: the pair it stopped at gets its least, and its reached
states are a way for later searches.

### Order descent

[`order_descent.py`](native/order_descent.py) betters one order a move at a time with no
model of pairs: a neighbour is searched from the base search's frontier where the two
part and kept only if it has the base's targets broken no later (with an allowance where
they first rejoin) and ends sooner. In the loop it runs in phases: the first from the
round's soonest orders, later ones from the best order alone, each followed by refining
what it found ([course-loop.md](course-loop.md#recommended-settings)). What made it work
on a course new to it (Ganondorf on Mewtwo's, 538 to 412 from nothing,
[record-push-log](experiments/record-push-log.md)):

- **Searches go by the known routes' ways.** Without them a base is a first search by
  the guide, far behind the refined route its order came from, and the neighbours it
  accepts can stay behind the best.
- **Direction is a move of its own.** A run of targets turned about turns a climb into a
  fall; ranked by climbing saved between the base route's break places, such runs are a
  queue of their own rather than the last of the fewest disturbed.
- **What the base route did is asked first.** A search breaks targets when it can; the
  base route's own break order, and single targets it passes close by, are the asks that
  paid most often.
- **An ask is answered or asked again.** Asks running when another beats the base go
  back in the queue for the new base.
- **Refining between phases.** A descent's route refined has once moved 63 ticks; a phase
  ends when its asks stop paying (`--stale`) so the next starts from the refined route.
- **Escapes from a floor.** A descent's floor is a floor of single moves. Asks that led a
  near-best base mid-route and lost it late are begun from as bases of their own
  (`--escape`).

### The course loop

[`frame_course.py`](native/frame_course.py) asks those tools in turn, each of what the
last found, and tells the order model what refining made of each order: a route
refined by a pass and a trim has pairs a dozen ticks under what the order search knew
them at. Rounds find the orders and most of the time; a deep pass (every niche's best
kept) keeps a way that is behind until it pays, at four times the states, so it is made
once, after the rounds; [`polish.py`](native/polish.py) searches a route a stretch at a
time and is used where something else points at a stretch. Settings, costs and
operation: [course-loop.md](course-loop.md).

### The guide and what a fighter can do

[`geometry.py`](native/geometry.py) turns the course's collision lines into path
distances to each target round the solid lines, per arrangement of moving lines, kept as
files every search of a course maps. Two surveys tell it what the fighter can do,
measured from the engine by placing the fighter (guidance, never evidence):

- **Climb** ([`climb_survey.py`](native/climb_survey.py), with `--lift`): every move that
  carries the fighter up, how long it holds the fighter and whether it leaves it
  helpless, jumps off walls one after another, and the distances from a wall at which a
  move ends in a jump off it. A cell of climb is priced by the time of the move that
  climbs it. Without it a target above the fighter's plain jumps looks unreachable, and
  the search cannot tell unreachable from hard.
- **Shots** ([`shot_survey.py`](native/shot_survey.py)): where the fighter's projectile
  breaks each target from, with every target standing, each alone, and a moving target
  by phase. A state is credited for the targets its articles in flight will break, with
  the fighter set aside once the projectile is out.

## Lessons that generalise

- **Missing kinds of input are silent.** The full hop, the sideways jump, a held drift,
  the test of when a fighter can act and the climb a guide knew nothing of each held a
  course short of a known time while every measure looked like the course was the limit.
  A search that plateaus is missing a kind of input before it is missing width.
- **Something set beside the route locates the gap.** A stretch played by hand, the
  routes' break ticks side by side, a record's splits: each located in minutes what
  days of searching stretches had not. Following such a line through the search (which
  pad was offered, which child kept its cell, what the cut made of it) names the fault.
- **A lead ends where the course keeps time.** Leads won on a stretch are given back
  where a flipper's phase or a moving target's cycle sets the pace downstream.
- **A window sees only the window.** What a target's place in an order is worth depends
  on the rest of the order, and a stretch ahead where it is judged is as often badly
  placed for what follows.
- **The beam and the trimmer find different things,** and a pass more is often worth
  more than a pass of another kind.
- **One search is one sample.** Two searches of a stretch have differed by sixteen ticks,
  and every result above is one seed.

## Measurement protocol

A loop result is one run on one pairing, its settings and seed recorded in the evidence
log, its best route captured with `route_capture.py` and counted only on a
`matched_terminal` comparison. It is judged on the in-game timer against the user's
reference sheets, standard and IBG runs alike (`references.py report`), and registered as a
run. A change to the search is judged by a course run of several hours on one seed;
there is no cheaper screen.

The earlier navigation search was judged on a frozen puzzle benchmark, kept for that
search:

- **Puzzles:** the [launch suite](native/puzzles/navigation-launch-v1.json) (Fox/Fox,
  Mario/Fox, Bowser/Pichu, Fox/Pichu; target 6 first, spawn start), seeds 11-18, 15
  workers, 64 branches, ten million branch ticks, paired per-seed sign test against the
  default arm. Supplementary: the [widen suite](native/puzzles/navigation-widen-v1.json)
  and the [projectile suite](native/puzzles/projectiles-v1.json).
- **Whole-course smoke:** one search from spawn per pairing, seed 11, ten minutes, first
  solution captured.
- **Stress pairings** with user-supplied ground truth, used as evaluation targets and
  never as search parameters.
- Report completion rate, target coverage on failures, work and time to first completion,
  raw and refined route length and native stops separately, and declare seeds, budgets
  and thresholds first.

## Earlier mechanisms

Each is still in the tree and superseded for route time by the loop. Their measurements
are in the evidence log and its appendix.

### Mechanisms

[`search.py`](native/search.py), the navigation search, finds a first completing route
from spawn and is the loop's seeder. Its defaults, each with a `--no-*` ablation switch:

| Mechanism | Purpose and boundary |
|---|---|
| Bounded `Program(steps, limit)` | Budgets actual elapsed ticks; a timed-out prerequisite aborts a bounded program. |
| Movement options (`navigation.py`) | Half the non-strike proposals: running jumps, double jumps, wall-jump chains, upward dodges, and the apex-triggered menu with an apex chain of maximal climb stages. |
| Approach pool | Up to 256 intermediate arrivals near the next target, across contact, momentum and jump-resource contexts. |
| Launch pool | A third of each round's picks reserved for grounded setups across sampled surfaces. |
| Learned guide | LRTA\* raises on the Dijkstra field where expansions make no headway; needed for reliable alcove entry. |

Opt-in, with the evidence-based verdict:

| Switch | What it does | Verdict |
|---|---|---|
| `--projectiles` | Measured per-fighter projectile envelopes seed the guide and add covering specials as strikes | Wash on puzzles, 3x branches; completed Young Link's course and Samus on Marth's. |
| `--reach-pricing` | Prices a state by what its unspent jumps, wall jump and special can still reach | With the apex chain completed Ganondorf on Yoshi's and Falco's courses; the loop's seeds use it. |
| `--families` | Resamples proposal families by decayed advantage | Wash twice. |
| `--mined` | Replays segments mined from branch logs | Wash on puzzles; harmful across fighters. |
| `--graph`, `--any-order` | Floor-graph pricing and seeding | Harmful on Fox; the graph's value is its cold-verified edges. |
| `--shortcut-passes N` | Grounded-window refinement after discovery | Saved 40 ticks on one Fox route, nothing on trimmed routes. |
| `--log-branches` | Writes every proposal and arrival to `branches.jsonl.gz` | Dataset for mined macros and learned models. |

The search solves every frozen puzzle on every seed at ten million branch ticks and
completes every pairing tried that a human can finish, bar the escapes from Young Link's
tube; its first routes take 22 to 47 s of route time, three to five times the records.

### Virtual stages

Synthetic courses (`virtual_stage.py`) run the original map-object load, binding,
animation and collision refresh on generated geometry: training and stress data only,
never evidence. Moving platforms are the search's weakest area on them, and its failures
split into a committed climb never made and targets never linked in one route.

### Learned navigation

A goal-conditioned target navigator trained on virtual stages, used as a share of the
navigation search's proposals, completes held-out stages at about a quarter of the
default's cost and real-course pairings at about half, zero-shot on fighters other than
Fox. Its routes are slower: it was trained and judged on cost to a completion, not the
completion's time. That gap is what route refinement was started to close.

### Segment controller and table

A controller trained by reinforcement learning breaks one named target from one exact
state, scored in ticks to the course's completion at every layer, and a table over break
orders chains its earliest arrivals; digs (`rl_tour_dig.py`) explore one window of a
route with every worker. It took Ganondorf's five pairings with no TAS record just under
their RTA records (Fox's 736, Pikachu's 724, Kirby's 752, Captain Falcon's 681, Ice
Climbers' 809). Its routes are chains of the controller's luckiest segments, which it
cannot repeat and so cannot build on, and a controller trained on one course does not
carry over as it is. The loop has since passed every one of those results.

## Open problems and next work

From the latest runs (Zelda's, Marth's and Yoshi's courses); each describes what
happened there, not a diagnosis known to hold elsewhere.

- **Gaps are found from outside the search.** Every missing kind of input so far was
  located by a line set beside the route. Following a line through the search is a
  scratch script and a trace (`BTT_TRACE_ROUTE`); it should be a tool, and the search
  should find such gaps without an agent: success would be rediscovering the full hop
  on a vocabulary built without it.
- **Ways the fighter has that no search makes.** On Yoshi's course Mario's launch from
  a wall beside the highest target's cup, made by hand from a quarter-unit of places, no
  search has made; on Marth's course, given the record's order, the search does not find
  the way down during a projectile's flight.
- **Windows made by chance.** On Marth's course the moving target's first window
  depends on how the target before it is come to, a way behind for fifty ticks before
  it pays; no rule found keeps it, and deep passes repair it at about an hour an order.
  What a moving platform is worth to a climb is outside the order model.
- **What is left to the records is spread thin.** On Marth's course the record's order,
  refined by the loop, stands level with the system's own, a few ticks behind the record
  at each of several legs and no one move missing.
- **The cell holds only the fighter's own state.** States that differ only in a
  projectile in flight, an article, a held item or a charge are one cell; fighters
  built on those (charged specials, Peach's float and turnips) are untested.
- **One seed, slow judgement.** Every result is one run, and a change is judged by a
  course run of hours.

Next, in the order the evidence suggests:

1. **Other fighters and courses through the loop, untouched.** Each is a result and a
   test of the loop; record in the evidence log what each needed. The
   [per-fighter list](course-loop.md#another-fighter) names what to expect.
2. **The line follower as a tool**, then a probe that finds missing inputs unprompted.
3. **A cheaper screen for changes**: fixed stretches of captured routes with known best
   ticks, run on several seeds, so a course run is needed only once a change passes;
   several seeds of one whole course would also say how much of a result is luck.
4. **Throughput.** A pass is mostly the game's own ticks in rollouts; the state hash and
   quiet emitters gave 8 to 29% on arena branches. A course with many moving joints and
   lines (Ice Climbers') runs at a third of the pace of others.
5. **Where learning fits.** The loop has no trained model; a learned prior over the cut
   or the order model is a candidate, measured against the loop.

### Deferred: executing a learned technique

Held until more fighters and courses have been through the loop (the user's decision,
2026-12-02): how often a way the fighter has goes unmade is what says whether this is
worth building.

**The gap.** Some techniques begin from a needle. Mario's special, steered flat, ends in
a jump off a wall only if begun in a quarter-unit band of distance from it, at a height
his jumps barely reach, with the special unspent. The climb survey finds the band
(`climb_survey.launches`), the guide counts it a way up, and the look-ahead sees the jump
once the move is begun. Nothing brings a state onto the band: the guide's grid is
sixteen times coarser, and inside a cell every state looks alike until the press.

**The design.** For a state in the air that can act, has its special, and has a wall
face at the height the technique meets it within its drift: try a few short drifts in
the engine for one that ends inside the band, play the survey's recipe from there (the
press, the stick, the flick), and offer the whole sequence to the search as one
candidate, judged where the fighter can next act. The search keeps it or not on its
usual terms. The recipe is the engine's and the survey's; none is written by hand.

**What it would need.** The band measured from the wall's surface, so that it carries
to any wall. A candidate that spans some forty ticks, where the search advances a tick
at a time (the mechanism by which a state boards a known route is the place to start,
and the largest piece of the work). A cap on how many states are tried a tick, a count
of tries and successes in the log (a recipe that does not carry fails silently), and a
measurement on a fixed stretch before any course run.

**What it would not do.** Find a technique the survey has no scan for (a launch that
depends on a ledge or a bump); decide when a launch is worth its ticks, which stays
with the guide; know that an edge spares a landing.

**The cheaper thing to try first.** Seed the exact launch places in the guide, as firing
places are for shots, and see on the stretch to Yoshi's highest target (the middle
target, then that one: tick 316 as of this writing, and about 150 by the records' way)
whether a search drawn that near makes the launch by itself.
