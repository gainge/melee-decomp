# Course loop

How to run the unattended route loop ([`frame_course.py`](native/frame_course.py)) on a
pairing, watch it, stop it, and put its routes to Dolphin. The design and the evidence
behind each part are in [route search](navigation-search.md#frame-level-search); each
run, with its settings and results, is in the [evidence log](experiments/navigation-history.md).
`frame_course.py --help` describes every flag; defaults are in its argument parser.

The loop and the tools it runs have made the registered routes of Ganondorf on twelve
courses, Female Wireframe on Mewtwo's course (standard and IBG), and Mario on Marth's
(IBG) and Yoshi's courses, the later ones untouched from no seed. The
[run viewer](run-viewer.md) lists them. The settings below are the ones those runs used,
not tuned optima, and the cautions are what they met, not a complete list.

Agents have run those loops by hand, as this page describes. What was the same every time is a tool,
[`unattended_search.py`](#an-unattended-search), and the `unattended-search` skill is how an agent is asked for one. The
[search dashboard](search-dashboard.md) can also launch and follow a loop ([from the search dashboard](#from-the-search-dashboard)).

## An unattended search

An unattended search finds its route with nothing but the pairing: no seed, order or input from a person or an agent, before it or while it
runs. Its result is a measure of the system, which any steering would spoil. Work where an agent or the user steers a route is
another thing with its own rules, and the two share tools but no routes, vocabularies or records of how a result came about.

[`unattended_search.py`](native/unattended_search.py) is what stands round the loop: `facts`, `launch`, `watch`, `status`, `take`, `resume` and `end`.
It chooses nothing about a route. It chooses these, so that they are chosen alike each time:

- **Modes:** the C-stick is on for a fighter on another's course and off on its own, and IBG is off, unless asked for otherwise.
- **The limit:** six hours, held by the unit itself. `--hours` alone begins no round without room for it, but finishes any it has begun and never holds
  the first. The search goes on to its limit once the time is beaten: Bowser's on Pichu's course beat 7.70 with 7.48 in three hours and came to 7.11 in ten.
- **Settings by what the engine says of the course:** `--cycles` where a target moves, `--intercept` where three or more do, `--strikes` where any stands still,
  `--launch-survey` where the course throws the fighter, and orders at 1000 and not 1500 where the time to beat is over 750 ticks. The rest are
  `course-89`'s (Bowser on Pichu's), with a descent's hours cut to a quarter of the limit. One pairing is thin evidence for them as a default.
- **The code:** the commit's, in a tree of its own, so that work on the harness does not reach a search that runs.
- **A vocabulary for each kind of input:** `FIGHTER-vocabulary.pkl`, and `FIGHTER-cstick-vocabulary.pkl` for searches with the C-stick. A search reads little or nothing of the other kind's.

## Before a run

- **A registered fighter.** It must match its ratchet floors (the `fighter-eager-port`
  skill), and the search build must be one made after its port: `finish` refuses an
  older one.
- **A calibrated case for the pairing**, at
  `local/phase5/<fighter>-on-<course>-cal-01-case/case.json`. Make one with
  `route_capture.py calibrate --character F --course C --name F-on-C-cal-01`, then
  `finish --name ... --build-dir ...` ([captures](native/dtm-validation.md)). A fighter with
  a [steered RNG](#steered-rng) code is calibrated with it. The case
  sets the run's rules: an [IBG](#searching-with-ibg) loop starts from an IBG
  calibration instead.
- **A build with the route arena:** any `gate.py` build on this host
  (`build/host-34/native-gate` on this devbox). The arena needs Linux 6.7 or later, or macOS on Apple silicon.
- **The fighter's vocabulary.** It is learned per fighter and shared between courses. A
  new fighter has none, and its first searches build it, which is most of their cost.
  Fighters' vocabularies are kept as `local/tour/<fighter>-vocabulary.pkl`. A loop
  copies the vocabulary it is given (`--vocabulary`) and writes back what its searches
  learned when it ends.
- **For a fighter with a projectile, a shot survey.** The loop runs it itself before its
  first round (`--shots`, on by default) wherever its vocabulary has no record of what
  firing costs: `shot_survey.py` writes where each of the fighter's specials breaks each
  target from, with how long each special holds the fighter, and a search prices a shot
  place by its flight or by that hold, whichever is more. A fresh vocabulary without it
  knows only the shots its searches stumbled on and prices firing as free.
  The course is swept a place to every 16-unit block, then whole wherever one broke something and in the blocks about it,
  so a tall course costs by its targets and not its height. A steered special is surveyed once for each outcome.
- **To read a finished route**, `leg_audit.py --case CASE --route ROUTE --build-dir BUILD`
  lists each leg's ticks, the ticks the fighter stood held in a move, and how far it
  travelled over the straight line: where a route is slow, with no record to hold it
  against.
- **A target time, optionally.** `--target TICKS` ends the loop once a route is that
  soon. Ticks are frames plus the tick the timer starts at (125 on every case run so
  far; check a new case's claimed frames against its ticks), and frames are the
  timer's centiseconds times 0.6. Human records per pairing are in
  [`runs/records.json`](runs/records.json).
- **The host to itself.** Two loops, or a loop beside a tour run, slow each other more
  than they share. Memory is the binding limit: arena images are 1 to 2 MB each, and
  three searches at the loop's settings hold some thousands of them.

A seed route is optional. Without one the first round searches three orders far apart
from the origin (`--apart`) and ranks its picks by guide distance alone. A seed is a
time to beat and a way to go by, and the loop learns nothing from its pair times, so a
coarse one is fine; a seed already refined is itself trimmed and passed when no search
beats it. A seed is also the way to a target the guide cannot see a way to: on Kirby's
course a seedless start once never reached a boxed-in target, through two guide faults
since fixed. Ganondorf's seeds are under `local/search/ganondorf-on-*-rp-s11`
(`search.py --reach-pricing`).

The climb a fighter has beyond its jumps (specials that rise, air dodges, jumps off
walls) is measured from the engine by `climb_survey.py` the first time a search with
`--lift` meets the fighter, and kept by fighter and executable under
`local/search/sim/calibration/`. It takes about a minute and needs nothing from you.

## Recommended settings

The latest untouched run (Mario on Yoshi's course) used these. Every untouched run since
Zelda's course used the first line; `--apart` and `--survey 2` joined on Marth's course
and `--beside` and `--partial` on Yoshi's. They differ from the parser's defaults:

```text
--arena 30 --moves 1 --tries 1 --lift --steer --near 0.06 --idle 4 --deep 2
--hope --stale 0.01 --apart 0.33 --survey 2 --beside --partial --hours 8
```

| Setting | Why |
|---|---|
| `--arena 30` | Route-arena workers shared by a round's searches, leaving the host two cores |
| `--moves 1 --tries 1` | Each later search makes one move from the best routes, then one of the model's picks |
| `--lift` | The guide prices climbs by what the fighter can climb; without it targets above its plain jumps look unreachable (Ganondorf on Zelda's course, Mario on Yoshi's) |
| `--steer` | Moves are followed with more sticks; the same routes in about two thirds of the time on Yoshi's and Zelda's courses |
| `--near 0.06` | First searches and passes of a new order land 4 to 10% behind what refining makes of it, so more of a round's routes are refined |
| `--idle 4` | Rounds that keep nothing before the loop moves on to the deep passes |
| `--deep 2` | Once the rounds end short of `--target`, the two best orders' routes are passed whole again keeping every niche's best; most late gains came from these passes |
| `--hope` | One of a later round's searches picks from beyond the best route's neighbours; on Ice Climbers' course the route that came to lead was such a pick |
| `--stale 0.01` | A route of another order that close to the best is passed again while it has been refined less |
| `--apart 0.33` | With no seed, the first round's three searches take orders at least a third of their pairs apart; on Marth's course the order that won went round the other way from the rest |
| `--descend 2 --descend-hours 3` | After the first round, the two soonest orders are each bettered a move at a time by `order_descent.py`: a neighbouring order is searched from the base search's own frontier where the two part and given up unless it has the same targets broken sooner. No model of what a pair of targets costs. With `--apart 0.33`, so that the two are of different shapes. Neighbours are asked for from three queues in turn: the order the base route itself broke its targets in, those that disturb the fewest targets, and single targets the route passes close by on its way elsewhere |
| `--descend-ways 3` | A descent's searches go by the known routes' ways, as a pass's do. Without them its base is a first search by the guide alone: on Mewtwo's course Ganondorf's 538-tick order came to 688 that way and 538 with ways, and the guide-only descent took a neighbour at 679 that the other had rejected |
| `--descend-turned 6` | A fourth queue, one ask in four: runs of three or more targets turned about, most climbing saved first (between the base route's break places). Ganondorf's 538 on Mewtwo's course went down first and climbed in its middle; this queue's first ask, the same targets up first and then down, came to 505 |
| `--descend-jobs 3` | Neighbours searched at once. A search's director is serial, so more searches of fewer workers do more in all; three beam-1500 searches peaked near 20 G on Mewtwo's course, so four do not fit this host |
| `--memory 25` | Gigabytes for the loop's searches together, a little under the unit's ceiling (26 to 27 GB here). Each search has a share by its workers and holds no more states than the share does, a count known before it starts. It is then the same search whatever runs beside it. Without it, the host's free memory decides (`--room`), and two loops with the same settings went different ways |
| `--first-jobs 2` | A first round's three searches, two at a time, for a wider share each: some 4,800 states at 12.5 GB, where a first search at `--order-beam 1500` holds 3,500 to 6,500. Three at once have 2,400 |
| `--descend-again 2` | After the first phase of descents, another from the best order alone while the last made the best route sooner, skipping what earlier descents asked. A descent's refinement is a round, so such a run needs `--rounds` above three |
| `--descend-stale 15` | A descent ends after this many answered asks with nothing sooner, so its route is refined and the next phase begins. Nine ended Pichu's descents too soon where asks take 15–50 minutes |
| `--descend-near 0.06` | Once a descent in the phase has made the best route sooner, later bases more than this share behind the best are skipped this phase and kept for the escape |
| `--descend-both` | A base is searched with the ways and then by the guide alone, held to the first's stage ticks, and the sooner is kept; the descent's asks then go the same way. Ways can pin a base to a slower known route (Pichu on Samus's course: 553 against 539); from course-36's round 1 the guide-alone regime reached 498 |
| `--descend-suffixes` | An ask that led the base by 8 ticks or more with at most three targets left, and then lost, has those targets asked in their other orders from its own frontier, ahead of the queue |
| `--escape 3` | Once descents stop paying: the bases a phase skipped, then the asks that led a near-best base most and were given up, each searched whole and descended; kept only if sooner than the best |
| `--after-descent 0` | No model rounds after the descents: straight to the deep passes |
| `--shots` | On by default: the fighter's projectiles surveyed (`shot_survey.py`) into the loop's vocabularies before the first round, where they have no record of what firing costs. Every from-nothing Mario and Pichu run of the 2026-12 record push went without it (67 and 648 shot places, no commit, against 1,439 and 4,643 surveyed) |
| `--cycles` | Moving targets surveyed by phase (`window_survey.py`) into the loop's vocabularies before the first round. Without it a search prices a moving target as if it stood at every place of its travel at once. On Mewtwo's course one first search came to 428 with it and 434 without (one sample) |
| `--intercept` | Moving targets priced by where they will be. For a course most of whose targets move, with `--rank-width 3000` |
| `--throws` | For a fighter that comes by items ([Peach](peach.md)): the ways to each item and every throw of it surveyed before the first round (`throw_survey.py`): a quarter of an hour on Luigi's course, four minutes where no target moves. Targets that stand still are priced by it as they are, and those that move with `--intercept` |
| `--plans 4` | With `--throws`: the first round searches four plans built round the throws surveyed (`throw_plan.py`), and another four each time a round has kept nothing. A throw can take several targets, and they fall while the fighter goes on, which no sum of pairs of targets says; and a plan may take a thrown item back where the fighter can meet it and throw it on, for no second pull, with another item pulled and thrown while the first is in the air. Targets that move are gone to and not thrown at. With `--launch-survey` the places where the course throws the fighter are ways of a plan's too. On Samus's course the second plan searched came to 615 on its first search, where a loop of orders by distance stood at 673 after a day |
| `--flown` | A target that what is in flight will break counts as broken from the throw, so a state is ranked by what it still has to do. Held to a target until it falls, a search takes the throw that breaks it soonest, which may leave the fighter worse off for all the rest |
| `--throw-grain 4` | With `--plans`: throws at the targets that stand still surveyed from every cell, not every second one each way. Ten minutes against two, and the soonest plan on Samus's course came to 554 ticks against 573 |
| `--hold 0.1 --whole 0.2` | With `--throws`: shares of the beam for states with an item in hand, and for those soonest through every target left. An item costs its pull now and pays out of the order's turn, so every other merit lets it go. On Luigi's course six searches averaged 400 ticks with both and three 425 without |
| `--tether` | For Link, Young Link and Samus: Z in every survey and search, so aerial tethers, grabs and the Links' bomb throws. Off by default: over nine first searches it came sooner in six and left two of Young Link's three unfinished ([evidence](experiments/tethers.md)). It is settled when the vocabulary is made, so begin with a new one |
| `--survey 2` | Each later search first measures up to two untaken pairs of targets on their own stretches, so an order built on them is priced by measurement rather than hope |
| `--beside` | A round given to the best route's pass also searches orders on the other half of the arena |
| `--partial` | A pass of a route begins a few breaks before where the pass that made it first changed it |

**Beam widths:** `--order-beam 1500`, with passes at the default 1000 and descents at `frame_beam`'s 1500. At 500 a
search takes under half the time and memory. First searches lose by it on most pairings tried, passes mostly tie, and
descents each way find neighbours the other misses. A loop with passes and descents at 500 (`--beam`,
`--descend-beam`) came to 358 against 350 on Ganondorf's course, one loop each.

**Time for descents:** a phase makes as many as there is time left for in `--hours`, and the loop says when there is
time for none. They come after the first round and its passes, one and a half to two and a half hours in.

Measured and left off: wider beams for the best route (`--wide-beam`: nothing in ninety
minutes a pass on Zelda's course), a wide survey (`--survey 20`: two hours, and the
picks after it no better) and the stretch polish in the loop (`--polish`; see
[after the rounds](#after-the-rounds-deep-passes-and-stretch-polish)).

Measured costs on Ganondorf and Mario:

| Part | Cost |
|---|---|
| A round | 1 to 2.5 hours, up to 5 with refills; 50 minutes when nothing is close enough to refine |
| A lone pass of the best route | about 50 minutes, two hours with the wider second pass |
| A deep pass | two to four hours for two routes |
| A whole untouched run | six to fourteen hours; Mario on Yoshi's course came to 560 ticks in eight and a half |

## Running

Run the loop as its own systemd unit, so it outlives the shell that started it (an
agent's background commands end after two hours) and has a memory ceiling (two large
searches side by side once took the host's memory and the session with it):

```sh
systemd-run --user --unit=btt-loop-NAME -p MemoryMax=27G -p MemorySwapMax=0 \
  -p WorkingDirectory="$PWD" -p StandardOutput=append:"$PWD/LOG" -p StandardError=inherit \
  .venv/bin/python -B research/target-test/native/frame_course.py \
  --case research/target-test/local/phase5/FIGHTER-on-COURSE-cal-01-case/case.json \
  --output research/target-test/local/tour/course-NN-FIGHTER-COURSE \
  --build-dir build/host-34/native-gate \
  --vocabulary research/target-test/local/tour/FIGHTER-vocabulary.pkl \
  SETTINGS
```

`SETTINGS` are the [recommended settings](#recommended-settings), plus `--seed ROUTE`
and `--target TICKS` if wanted. Set the memory ceiling a few gigabytes under the host's
memory, and `--memory` a little under the ceiling: `--room` counts a ceiling above the process as well as the host's free memory.
The guide's tables are shared between the searches as files of the loop's folder, not
held in each search's memory.

### From the search dashboard

The [search dashboard](search-dashboard.md) runs the same loop as a managed job: a
systemd unit with the host's memory ceiling, a log, progress by round, resume after an
interruption, and Dolphin verification and registration of what it found. It uses the
host's search build (`BTT_SEARCH_BUILD`) and keeps its own vocabulary per fighter under
`local/search-dashboard/vocabularies/`, first copied from
`local/tour/<fighter>-vocabulary.pkl`.

1. Open `/search` on the run viewer and choose **Course loop**, then the fighter, the
   course and the origin (standard or IBG). A pairing with no case offers
   **Calibrate and submit**.
2. Leave **Input route** empty to start from spawn. Put the
   [recommended settings](#recommended-settings) in **Additional arguments**: the
   dashboard starts from the parser's defaults, which are not those. Choose
   **Preview command**, check `--hours`, and submit.
3. Watch the job's rounds ([watching](#watching)).
4. When it ends, select the job's `pared.json`, choose **Verify in Dolphin**, and once
   the capture matches, **Write run file** and commit the run file.

The same from a terminal (`searchctl.py <command> --help` lists each command's
options; add `--ibg` for the IBG origin and `--calibrate` for a pairing with no case):

```sh
ctl=research/target-test/native/searchctl.py
.venv/bin/python -B "$ctl" submit frame_course --fighter mario --course yoshi-targets -- SETTINGS
.venv/bin/python -B "$ctl" follow JOB_ID
```

One managed search runs at a time; the rest queue. A projectile fighter's shot survey
is the dashboard's **Projectile shot survey**.

## What a run does

A round runs the order search ([`frame_orders.py`](native/frame_orders.py)), then refines
what it kept: [`trim.py`](native/trim.py) `--techniques`, a
[`frame_beam.py`](native/frame_beam.py) pass along the route, then `trim.py` again.
Each round resumes the order model from every earlier report, so it learns what
refining made of each order.

The first round picks orders from the seed, or from the origin with no seed. Later
rounds run three searches side by side on a third of the arena each. Each joins one
known route's way to some targets with another's way on from the same place
(`--joins`), then makes moves from the best routes and the model's picks. They share a
claims folder, and the first to keep a route sooner than the best tells the others to
stop. A round's searches begin no further order after `--round-minutes` (90). A route
within `--near` of the best is refined; a round that refines nothing counts toward
`--idle`. While the best route's last pass gained 1% or more, it is passed again in a
round of its own, and it is passed again once a round has searched orders since its last
pass (`--relearn`), since a pass reads what the searches learned.

The rounds end at `--target`, after `--idle` rounds in a row that kept nothing, or at
`--rounds` or `--hours`. A round begins only with room in `--hours` for one as long as
the longest so far. Two dearer tiers follow if asked for, each working only on what
the rounds made:

| Tier | What | Asked for by |
|------|------|--------------|
| Rounds | orders searched, each route kept trimmed, passed and trimmed | always |
| Deep passes | the best few orders' routes passed whole once more, every niche's best kept first (`frame_beam --each`) | `--deep N` |
| Stretch polish | those routes a stretch at a time ([`polish.py`](native/polish.py)) | `--polish N` |

The rounds find the orders and most of the time; what they cannot keep is a way that is
behind until it pays, because their beams are filled by merit. A deep pass keeps such
ways and costs four times the states, so it is made once, after the rounds have nothing
more to say.

A pass reads the vocabulary and does not write it (`frame_beam --frozen`), and ties
between states are broken the same way in every process, so a pass run again is the
same pass. Only the order searches learn.

What a run leaves, and what keeps the host as it was found ([`tidy.py`](native/tidy.py)):

- **The folder:** `course.json` (the account of every round), `best.json` (the best
  route, overwritten as it improves), `pared.json` (the best route with the inputs that
  do nothing taken out, [`pare.py`](native/pare.py)), the rounds' routes, reports and
  logs (about 10 MB; a later run resumes from them) and one `vocabulary.pkl`, the
  searches' three copies merged.
- **Scratch:** a search's scratch folder (`/tmp/btt-route-PID-*`, in memory on this
  host) is named for its process, and every search that starts removes those whose
  process is gone.
- **Hung jobs:** an arena job that takes twenty seconds of processor time is stopped as
  a crash is (`route_arena.c`). `BTT_ARENA_OVERRUNS=FOLDER` keeps the inputs that led
  to it, for a capture: on Mewtwo's course it was the game's own hang.
- **Memory:** a search peaks at about 3.5 GB and 1.4 to 1.7 GB for every thousand states it holds
  (44 searches of three fighters). With `--memory` one that wants more states than its share holds keeps the
  best of every group and logs a `full` event.
- **Low memory:** a search that finds under `--room` gigabytes free (3) keeps every
  other state of each cut until there is room again, and logs `room` events. This is the
  guard for a host that runs short all the same. What a search finds then depends on what runs beside
  it: with any `room` event, two loops, or a loop's search and its like run alone, are not to be compared.
- **Ending:** a search asked to end (`kill`, not `kill -9`) exits as on any exit,
  scratch folder, arena and native processes let go. A tool the loop started ends when
  the loop does.

## Watching

```sh
.venv/bin/python -B research/target-test/native/frame_course.py status DIR
```

This prints each finished round from `course.json` (written only when a round ends),
then each search of the round under way: the orders it has finished (first search,
search along itself, result) and where its current search stands against the route it
searches along. The dashboard's job view shows the same. Each search's `report.json`
lists the orders it has finished, and its `*.log.jsonl` logs record `stage` and `acts`
events: the tick the search reached a stage, against the route's.

Reading a round:

- An order's **first search** says little about its worth; on Donkey Kong's course
  first searches did not rank orders. A search along itself (`again`) is the number to
  compare.
- **`gave: late`** means a search ran out of patience or lost every state. Its
  `.reached.json` is still used, both as a way for later searches and as the start for
  orders that begin the same way.
- **Read the model's bounds** (`least` and `left` in a round's `report.json`). A pair
  priced in the hundreds beside targets a short fall apart is a search given up long
  ago, not the pair's cost; `--survey` measures it.

## Stopping and resuming

- **End a round's searches early:** create `DIR/round-NN/stop` (in the dashboard,
  **Finish current orders**). Each search finishes the order it is on, then exits; the
  round is refined as usual and the loop goes on.
- **End the loop:** `systemctl --user stop` its unit (in the dashboard, stop the job).
  For a loop started some other way, look up the `frame_course.py` process id in one
  command, then `kill` that number in another; its searches are asked to end with it
  and clean up after themselves. Do not use `pkill -f` or `pgrep -f` with a pattern
  that also appears in the same command line: both have matched the calling shell.
- **Resume:** rerun the same command on the same folder once the previous run's
  processes have exited (in the dashboard, **Resume**). A round with no entry in
  `course.json` is not searched again: what its reports wrote is refined, and the next
  round resumes from them. Adding `--deep` to a finished run and resuming it makes the
  deep passes without asking any round again.

## Putting a route to Dolphin

A route is a prediction until its capture matches. Capture `pared.json` once the loop
has ended: the same ticks and states as `best.json` with over half of a searched route's
input changes taken out, and the one worth reading in the viewer. `pare.py --case CASE
--route ROUTE --output FILE --build-dir BUILD` pares any route in seconds. While the loop
runs, capture a route at a stable path, a round's own route file
(`round-NN/X/order-MM.again-0.json` or `refined-*.json`), not `best.json`.


```sh
.venv/bin/python -B research/target-test/native/route_capture.py submit --case CASE \
  --route ROUTE --name beam-PAIRING-FRAMES-01 --build-dir BUILD
.venv/bin/python -B research/target-test/native/route_capture.py finish \
  --name beam-PAIRING-FRAMES-01 --build-dir BUILD
```

In the dashboard, **Verify in Dolphin** and **Write run file** do the same for a
selected route.

`finish` prints the status; `matched_terminal` is a match through completion. Then
register the run with the `run-register` skill so the viewer lists it, and record the run in the [evidence log](experiments/navigation-history.md).

## When it plateaus

On Ganondorf the largest gains came after a plateau that looked like the course was the
limit, and each turned out to be an input the search could not make or keep: the full
hop (jump released during the squat), the sideways jump (the stick on the squat's last
tick, read a tick late), a held air drift (two children of one cell, the first kept)
and the test of when a fighter can act again. On Mario's Yoshi course it was the guide's
idea of the climb. What found them each time:

1. Look at the route in the [run viewer](run-viewer.md) and pick a slow stretch.
2. Play that stretch by hand, as a player would. `sim.World` keeps a route's state
   (`world.root.keep(route.pads[:tick])`) and steps hand-written pads from it.
3. If the hand line is sooner, look for its states in the beam's frontier.
   `frame_beam.py --from-tick T --until STAGE` searches one stretch up to a stage and
   writes the first state there, as inputs, to `.until.json`. `BTT_TRACE_ROUTE` names a
   route whose states `Beam.cut` reports on: whether each is among the children, kept,
   and where it stands by each merit.
4. A state the frontier never held points at bookkeeping (cells, vocabulary, merits,
   the guide); one it held and dropped points at the cut.

A hand line found this way is diagnosis, never an input to the loop: the routes the
system reports are the ones it found itself. After a fix of that kind, the pass after
is the one that uses it everywhere. Other plateaus were real: the end of Donkey Kong's
best order is bound by a moving target's cycle.

More checks, the last two from Zelda's course, where eighteen rounds stood at 720 ticks with the
parts of a sooner route in different routes:

- **Search again with ranking noise** (`--noise N`): a best route that a round could not better has its order searched from N
  seeds with a share of the beam drawn at random. On one stalled loop six of six came sooner, on another none of three.
- **Set the routes' break ticks side by side.** Where two routes have the same targets
  down, the same one last, and one is there much sooner, the other's way on is a join
  the order search makes itself (`--joins`); if it does not, see why (the two stood
  apart, or the join is hoped more than 3% behind the best).
- **Search a stretch on its own** and trace the state it writes. A stretch far sooner
  than the route's is either a real gain or a state badly placed for what comes after,
  and where it stands says which.

## After the rounds: deep passes and stretch polish

`--deep 2` is the next effort once the rounds have plateaued near a time worth more;
the recommended settings ask for it.

[`polish.py`](native/polish.py) is the effort after that (`--polish N` in the loop, or by
itself). It searches a route again a stretch at a time at the dear settings. Its
screens (each stretch judged a few targets on) are a poor guide to which stretch to
search to the end: a stretch that is ahead where it is judged is as often badly placed
for what follows as it is a gain. Use it where something else points at a stretch, with
the host to itself (three searches at these settings hold some twelve thousand states;
two to four hours a route):

```sh
.venv/bin/python -B research/target-test/native/polish.py --case CASE --route ROUTE \
  --output DIR --build-dir BUILD --vocabulary VOCABULARY \
  --arena 30 --jobs 3 --confirm 3 -- --each 2 --steer --lift
```

## Searching with IBG

The Invincibility Bypass Glitch ([native plan](native-plan.md#optional-invincibility-bypass-glitch-ibg))
is a property of the start state, not a loop option. A pairing searched both ways has
two calibrations (`route_capture.py calibrate ... --name F-on-C-ibg-cal-01 --ibg`, or
the dashboard's IBG origin), two cases and two loop folders. Calibration boots Dolphin
twice, and `finish` rejects the case unless both boots give the same seed: the gecko
code list moves the boot RNG, so the IBG case's seed is not the standard case's.
Everything run on the IBG case inherits the mode, and a capture of its route boots with
the code.

- **One folder per case.** The loop records its case in `course.json` and refuses a
  folder, seed route or round report from another case.
- **Seeds come from the same case.** A standard route cannot seed an IBG loop.
- **Comparing the modes.** The loop writes the fighter's vocabulary back when it ends,
  so whichever mode runs second would start from what the first learned. For a fair
  comparison, give each loop its own copy of the same starting vocabulary (the
  dashboard's **Isolated copy**) and keep one loop on the host at a time.
- **One standard for both modes.** IBG times are as valid as standard ones, so a
  pairing has one record and both modes are compared with it. `references.py report`
  lists each mode's runs on their own line against the same standard, and the viewer
  badges IBG runs and records set with the glitch.

## Searching with the C-stick

Chosen with the start as IBG is (`route_capture.py calibrate ... --cstick`), and nothing is asked of the loop. A search then has the C-stick's four ways beside a main stick at rest, held either way or down, sixteen pads and no more; and on the last
tick of a hit's freeze every way of both sticks. A vocabulary made without it keeps its surveys and learns its kinds of state anew. The dashboard offers no such start yet: run these loops from a terminal.

## Steered RNG

A fighter with a steered RNG code ([native plan](native-plan.md#steered-rng)) is searched on
a steered origin, and nothing else is asked of the loop:

- **A tick that draws is branched.** The native reports each steerable draw with how many
  outcomes it has. The search then asks the same pad for the others. A tick that does not
  draw tries nothing more, and the vocabulary holds no steered pad.
- **Outcomes that come to the same are one.** Of a draw's children, those whose articles
  will break the same targets at the same ticks, and whose fighter can act again at the same place, are
  kept once. Until then a cell tells its states apart by what they rolled.
- **A press is judged by the best its roll can come to.** A state with a draw ahead of it is
  followed with each outcome held for (a spread of six for a flame, five for Blizzard).
- **A press that rolls again and again is asked one article at a time.** A breath of Bowser's is fourteen puffs, one
  every three ticks, each with a roll of its own, and all of them are gone before he can act (the last at 76 ticks from
  the press, he at 92). What a puff breaks is settled as it leaves him, so it is followed alone for the ticks it strikes, only
  where a target stands in its reach, and of its outcomes one is kept for each set of targets broken. One breath can so take a target
  with a high puff and another with a low one. Asked for every outcome of every puff instead, one first search
  on his course takes 1,297 s to tick 120 and asks 721,000 draws, against 414 s and 1,998 (beam 1500, ten workers).
- **The shot survey asks for every outcome,** the ends of the range as fully as the game's own roll. It
  takes about four times as long.

Measured on Sheik's first searches of four orders on Zelda's course, same native seed, beam 400
(ticks, 2026-12-21): plain 712, 683, 778, 726; steered 753, 646, 713, 715. Steered was sooner
on three of four, 18 ticks on average, in about the same time, which four samples do not
settle. With the codes but the plain survey it was no better than plain (735, 724, 778, 716): the
places the steered survey adds are part of what the codes are worth. On the order it lost, it had three
targets down 13 ticks sooner and gave the lead back on the crossing after. A log's `steered`
counts the children asked for.

## Another fighter

Female Wireframe on Mewtwo's course came to 430 ticks in seven rounds from the case
alone, its first search building the vocabulary and completing the course in thirteen
minutes. Mario was the first fighter with a projectile and a wall jump. What is per
fighter:

- **Vocabulary:** learned per fighter, from scratch. The rules for inputs whose effect
  shows only later are partly general (latent pads are learned) and partly listed (the
  jump held or released in the squat, the shield before an aerial lands). A fighter
  with other delayed or held inputs may need its own rule: Peach's float, charged
  specials, multi-jump fighters' jump timing.
- **Climb:** measured from the engine (`climb_survey.py`, above). A course with a target
  out of the climb's reach is priced as unreachable, and neither the seeder nor the loop
  can tell an unreachable target from a hard one: check the first round's searches
  reach every target.
- **The cell holds only the fighter's own state:** position, velocity, motion and frame,
  facing, jumps, ground or air, targets broken, interrupt and wall
  (`frame_beam.physical`). Two states that differ only in a projectile in flight, an
  article or a charge are one cell, and the first is kept.
- **Projectiles:** a state is credited for the targets its articles in flight will break
  (`--promise`, on by default), with the fighter set aside once the projectile is
  there. The shot survey places the fighter over the course's grid and presses the
  special, with every target standing, with each target alone and, for a target that
  moves, across its cycle. The guide prices the places as near their targets and the
  order model prices a pair by a shot. Placing is guidance and never evidence.
- **Items:** a fighter that throws items has Z among its buttons (`frame_beam.THROWERS`, Peach alone so far), and its states
  are told apart by the item in hand and whether a throw would be strong.
- **Pads:** the search has no C-stick but for [steered RNG](#steered-rng) (A with a direction covers Ganondorf's attacks).
  That may not hold for every fighter.
- **Drops through platforms:** a fighter dropping through one can act from the next tick, and
  the runner counts it as free (`ROUTE_FREE`), so a drop into a double jump is judged where it
  is and not where its animation ends. The two tests have to agree: a search on a build from
  before host-27 follows a shield past the drop and undervalues it. The shield drop needs a
  notch of the stick that no other input uses, so it is offered only to a fighter shielding on
  such a platform. As a stick like any other it would be tried with every button from every
  state, and every saved vocabulary would have to be learned again.
- **`trim.py --techniques`:** its list (hops, wavedashes, air dodges and wavelands, fast
  fall, double jump) is generic movement, but its value was measured on Ganondorf.

A new fighter is a test of the loop as much as a result. Record what it needed in the
[evidence log](experiments/navigation-history.md) whether or not it reaches a record.
