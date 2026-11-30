# Course loop

How to run the unattended route loop ([`frame_course.py`](native/frame_course.py)) on a
pairing, watch it, stop it, and put its routes to Dolphin. The design and the evidence
behind each part are in [route search](navigation-search.md#frame-level-search); every
flag is in [native/README.md](native/README.md#replay-and-search-api). As of 2026-11-16
the loop has run on Ganondorf only: Samus's course, once attended and once untouched,
with Bowser's and Donkey Kong's courses run step by step with the same tools before the
loop existed. The settings below are the ones that worked there, not tuned optima, and
the cautions are what those runs met, not a complete list.

## What a run does

A round runs the order search ([`frame_orders.py`](native/frame_orders.py)), then
refines what it kept. Refining is [`trim.py`](native/trim.py) `--techniques`, a
[`frame_beam.py`](native/frame_beam.py) pass along the route at beam 1000 with a band
of two, then `trim.py` again. Each round resumes the order model from every earlier
report, so it learns what refining made of each order. The first round picks orders
from the seed. Later rounds run three searches side by side on a third of the arena
each. With `--survey N` each first measures up to N pairs of targets that no route has taken,
on a stretch of a minute or two apiece. Each then searches up to `--joins` (two) orders that join one known route's way to a
set of targets with another's way on from the same place, then moves and picks. They share a
claims folder, and the first to keep a route sooner than the best tells the others to stop. One that ends while the others go on has its share taken by
another of its kind (`--refills`, three a round). A round that keeps nothing within
`--near` (2%) of the best refines nothing. While the best route's own last pass gained
1% or more and nothing has passed it since, it is passed again, in a round of its own
before any search. A route refined alone gets two passes, the second with a wider margin
before a stage's states are retired (`--wide-delta 60`), which keeps about 2.7 times the
states and takes about as much longer. The rounds end at `--target`, after `--idle`
rounds in a row that kept nothing (default 2), or at `--rounds` or `--hours`.

The loop has three tiers, each dearer than the last and each working only on what the
one before made:

| Tier | What | Cost | Asked for by |
|------|------|------|--------------|
| Rounds | orders searched, each route trimmed, passed and trimmed | about an hour a round | always |
| Deep passes | the best few orders' routes passed whole once more, every niche's best kept first (`frame_beam --each`) | two to four hours for two routes | `--deep N` |
| Stretch polish | those routes a stretch at a time ([`polish.py`](native/polish.py)) | two to four hours a route | `--polish N` |

The rounds find the orders and most of the time; what they cannot keep is a way that
is behind until it pays, because their beams are filled by merit. A deep pass keeps
such ways and costs four times the states, so it is made once, after the rounds have
nothing more to say, and not of every search. On Zelda's course the rounds stood at
717 ticks and one such pass made 703, under the record.

Settings measured and left off by default, each with what it cost there: wider beams
for the best route (`--wide-beam`: nothing in ninety minutes a pass), passes of other
orders' routes again once the best changes (`--stale`: 0, 0, 3 and 0 ticks), a search
stream that picks by hope alone (`--hope`: its last seven picks all given up) and the
pair survey (`--survey`: two hours, and the picks after it no better).

Most of any search's time (78% of a pass through a climb) is spent running states that
cannot act forward until they can. With `--steer` a move is followed with five sticks
from its second tick and two on the tick it begins (`--steer-late`, the default): the
same routes in about two thirds of the time on Yoshi's and Zelda's courses.

A pass (of a round, a deep pass or the polish) reads the vocabulary and does not write
it (`frame_beam --frozen`), and ties between states are broken the same way in every
process, so a pass run again is the same pass. Only the rounds' order searches learn.

On Yoshi's course (2026-11-21, the first run with these tiers) the rounds took the seed
to 660 ticks, level with the record, and one deep pass made 659: thirteen and a half
hours in all, about four of them lost to two faults since fixed (searches that began at
the first target whatever they shared with the best route, and routes of known orders
searched again). The [evidence log](experiments/navigation-history.md) has the table.

On Link's course (2026-11-21, the first run from a seed with those fixes) round 1 took 93
minutes and was already 19 ticks under the record; six rounds and a deep pass took it
from 621 to 598 in six more hours, 599 of it inside three. `--hours` bounds a run: a
round is begun only with room for one as long as the longest so far, and the deep pass
and the polish only inside the hours.

A round's order searches begin no further order after `--round-minutes` (90): where the
neighbouring orders all come in just behind the best, none is given up and none ends the
round (Captain Falcon's course, three and a half hours). The best route is passed again
once a round has searched orders since its last pass (`--relearn`): a pass reads what the
searches learned, and on Pichu's course that pass was thirteen ticks.

Searches run by hand at several times the loop's beam are run one at a time, each as a
unit with a memory ceiling (`systemd-run --user -p MemoryMax=20G -p MemorySwapMax=0`):
`--room` is judged by each search alone, and two large ones side by side took the host's
memory and the session with it.

A loop's searches share the guide's tables as files of its folder (`--tables`, `geometry.keep`):
on Ice Climbers' course they were 5.4 GB in each search's own memory and are one copy the
host can take back. A loop on such a course is still run as a unit with a ceiling (27 GB on
a host of 30); `--room` counts a ceiling above the process as well as the host's free memory.

`--hope` gives one of a later round's three searches the model's picks from beyond the best
route's neighbours, and `--stale 0.01` a pass to a route of another order that close to the
best while it has been refined in fewer rounds. On Ice Climbers' course the route that came
to lead was such a pick, passed again by that rule.

On Samus's course a round took about 2.3 hours (1.5 searching, 45 minutes refining), and
about 50 minutes when nothing was close enough to refine. On Zelda's, with refills, one to
five hours; a lone pass of the best, 50 minutes, or two hours with the wide margin.

Settings that differed on Zelda's course (2026-11-17): `--lift` (the climbing guide,
needed there for the high targets), `--near 0.06` (first searches and passes of a new
order land 4 to 10% behind what refining makes of it) and `--idle 4`; from round 19
(2026-11-18) `--steer`, which makes every search about 1.7 times as long where the route
climbs by a special, and from round 21 `--survey 20`.

## Before a run

- **A calibrated case for the pairing**, at
  `local/phase5/<fighter>-on-<course>-cal-01-case/case.json`. Ganondorf has one for every
  course. For a new pairing, run `route_capture.py calibrate --character F --course C
  --name F-on-C-cal-01`, then `finish --name ... --build-dir ...`
  ([captures](native/dtm-validation.md)). The case sets the run's rules: an
  [IBG](#searching-with-ibg) loop starts from an IBG calibration instead.
- **A completing seed route**: a time to beat and a way to go by. The loop learns
  nothing from the seed's pair times, so a coarse seed is fine (Samus's was 2796 frames
  for a 566 result). Ganondorf's seeds are under `local/search/ganondorf-on-*-rp-s11`,
  made by `search.py --case CASE --output DIR --build-dir BUILD --minutes 25 --workers 4
  --seed 11 --reach-pricing`. Four courses had no completing seed from that (Kirby's, Mario's,
  Peach's, Zelda's). Without `--seed` the loop starts from the origin: the first round's picks
  are ranked by guide distance alone and searched with nothing to beat, and the loop ends after
  `--idle` rounds that complete nothing. On Kirby's course (2026-11-22) that start broke nine
  targets and never reached the tenth, which is boxed in and reached by a long detour: a seed
  is also the way to such a target. That stall was two faults in the guide (a target reached
  through a wall; climbs measured under the spawn's roof), since fixed: the same start then
  made 849 ticks in a round, and on Fox's course 791 in its first round and 715 in ten hours. A seed already refined is itself trimmed and passed when
  no search beats it (there, 877 ticks to 798 in one pass).
- **Targets at the edge of the fighter's climb.** Neither the seeder nor the loop can tell an
  unreachable target from a hard one. On Zelda's course Ganondorf's way to the high targets
  is a tight climb that the plain guide never priced as possible, and that took `--lift`
  (see the [evidence log](experiments/navigation-history.md)).
- **A build with the route arena**: `build/host-13/native-gate`, or a fresh `gate.py`
  build on this host. The arena needs Linux 6.7 or later.
- **The fighter's vocabulary** (`--vocabulary`). The loop copies it for its searches
  and, when a run ends, writes back what they learned: the next course starts from it.
  A new fighter has none, and its first searches build it, which is most of their cost.
- **The host to itself.** Two loops, or a loop beside a tour run, slow each other more
  than they share. Memory (30 GB) is the binding limit: arena images are 1 to 2 MB
  each.

What keeps the host as it was found ([`tidy.py`](native/tidy.py)):

- A search's scratch folder (`/tmp/btt-route-PID-*`, in memory on this host) is named
  for its process, and every search that starts removes those whose process is gone.
  Killed searches once left 1,300 of them holding 9.5 GB, and the host restarted.
- A job of the arena that takes twenty seconds of processor time is stopped as a crash
  is (`route_arena.c`): one tick the game never finished once held a pass for two hours.
  `BTT_ARENA_OVERRUNS=FOLDER` keeps the inputs that led to it, for a capture.
- A search asked to end (`kill`, not `kill -9`) exits as on any exit: scratch folder,
  arena and native processes let go. A tool the loop started ends when the loop does,
  however the loop ended.
- A search that finds the host with under `--room` gigabytes to give (3) keeps every
  other state of each cut until there is room again, and says so in its log (`room`
  events). A narrower search for a while costs less than every search on the host.
- A run that ends leaves `course.json`, `best.json`, `pared.json` (the best route with
  the inputs that do nothing taken out, [`pare.py`](native/pare.py)), the rounds' routes,
  reports and logs (about 10 MB; a later run resumes from them) and one `vocabulary.pkl`. The
  three copies its searches used, most of a folder's size, are merged into it.

## Running

```sh
setsid nohup .venv/bin/python -B research/target-test/native/frame_course.py \
  --case research/target-test/local/phase5/ganondorf-on-COURSE-cal-01-case/case.json \
  --seed research/target-test/local/search/ganondorf-on-COURSE-rp-s11/best.json \
  --output research/target-test/local/tour/course-NN-COURSE \
  --build-dir build/host-13/native-gate --arena 32 \
  --vocabulary research/target-test/local/tour/course-01-samus/vocabulary-a.pkl \
  --hours 12 --rounds 10 --moves 1 --tries 1 --target TICKS --deep 2 > LOG 2>&1 &
```

`setsid nohup` keeps the loop alive past the agent shell's two-hour limit on background
commands. `--target TICKS` ends the loop once a route is that soon. Frames are ticks
minus the tick the timer starts at (125 on the cases run so far; check a new case's
claimed frames against its ticks).

## Watching

```sh
.venv/bin/python -B research/target-test/native/frame_course.py status DIR
```

This prints each finished round from `course.json` (written only when a round ends),
then each search of the round under way. For each search it shows the orders it has
finished (first search, searches along itself, result) and where its current search is
against the route it searches along. Under the hood, each search's `report.json` lists
the orders it has finished, and its `*.log.jsonl` logs record `stage` and `acts`
events: the tick the search reached a stage, against the route's.

Reading a round:

- An order's **first search** says little about its worth; on Donkey Kong's course
  first searches did not rank orders. A search along itself (`again`) is the number to
  compare.
- **`gave: late`** means a search ran out of patience or lost every state. Its
  `.reached.json` is still used, both as a way for later searches and as the start
  for orders that begin the same way.
- A round that refines nothing counts toward `--idle`.

## Stopping and resuming

- **End a round's searches early:** create `DIR/round-NN/stop`. Each search finishes the
  order it is on, then exits; the round is refined as usual and the loop goes on.
- **End the loop:** look up the `frame_course.py` process id in one command, then
  `kill` that number in another. Its searches are asked to end with it and clean up
  after themselves. Do not use `pkill -f` or `pgrep -f` with a pattern that also
  appears in the same command line: both have matched the calling shell.
- **Resume:** rerun the same command on the same folder, once the previous run's
  processes have exited. A round with no entry in `course.json` is not searched again:
  what its reports wrote is refined, and the next round resumes from them.

## Putting a route to Dolphin

```sh
.venv/bin/python -B research/target-test/native/route_capture.py submit --case CASE \
  --route ROUTE --name beam-COURSE-FRAMES-01 --build-dir build/host-13/native-gate
.venv/bin/python -B research/target-test/native/route_capture.py finish \
  --name beam-COURSE-FRAMES-01 --build-dir build/host-13/native-gate
```

`finish` prints the status; `matched_terminal` is a match through completion. Then
register the capture with the `run-register` skill so the viewer lists it.

Capture `pared.json` once the loop has ended: it is the best route with the inputs that
change nothing taken out (over half of a searched route's input changes), the same ticks
and the same states, and the one worth reading in the viewer. `pare.py --case CASE --route
ROUTE --output FILE --build-dir BUILD` pares any route, in seconds.

While the loop runs, capture a route at a stable path: a round's own route file
(`round-NN/X/order-MM.again-0.json` or `refined-*.json`), not `best.json`, which the
loop overwrites. A route is a prediction until its capture matches.

## When it plateaus

On Ganondorf the largest gains came after a plateau that looked like the course was the
limit, and each turned out to be an input the search could not make or keep. These
were:

- the full hop (jump released during the squat);
- the sideways jump (the stick on the squat's last tick, read a tick late);
- a held air drift (two children of one cell, the first kept);
- the test of when a fighter can act again.

What found them each time:

1. Look at the route in the [run viewer](run-viewer.md) and pick a slow stretch.
2. Play that stretch by hand, as a player would. `sim.World` keeps a route's state
   (`world.root.keep(route.pads[:tick])`) and steps hand-written pads from it.
3. If the hand line is sooner, look for its states in the beam's frontier.
   `frame_beam.py --from-tick T --until STAGE` searches one stretch up to a stage
   and writes the first state there, as inputs, to `.until.json`. Wrapping `frame_beam.Beam.cut` shows
   where a given state is dropped.
4. A state the frontier never held points at bookkeeping (cells, vocabulary, merits);
   one it held and dropped points at the cut.

After a fix of that kind, the pass after is the one that uses it everywhere. Other
plateaus were real: the end of Donkey Kong's best order is bound by a moving target's
cycle. A new kind of plateau is likely on a new fighter.

Two more checks, from Zelda's course, where eighteen rounds stood at 720 ticks with the
parts of a sooner route in different routes:

- **Set the routes' break ticks side by side.** Where two routes have the same targets
  down, the same one last, and one is there much sooner, the other's way on is a join
  the order search makes itself (`--joins`); if it does not, see why (the two stood
  apart, or the join is hoped more than 3% behind the best).
- **Search a stretch on its own** (`frame_beam.py --from-tick T --until STAGE`) and trace
  the state it writes. A stretch far sooner than the route's is either a real gain or a
  state badly placed for what comes after, and where it stands says which: there, the
  third target from inside the beam, sixty ticks sooner and worth it only with the
  right tail.
- **Read the model's bounds** (`least` and `left` in a round's `report.json`). A pair
  priced in the hundreds beside targets a short fall apart is a search given up long
  ago, not the pair's cost; `--survey` measures it.

## After the rounds: deep passes and stretch polish

`--deep 2` is the next effort once the rounds have plateaued near a time worth more:
the loop makes the passes itself when its rounds end short of `--target`. Add it to
the same command and run again on the same folder; no round is asked again.

[`polish.py`](native/polish.py) is the effort after that (`--polish N` in the loop, or
by itself). It searches a route again a stretch at a time at the dear settings. Its
screens (each stretch judged a few targets on) are a poor guide to which stretch to
search to the end: a stretch that is ahead where it is judged is as often badly placed
for what follows as it is a gain. Use it where something else points at a stretch.

```sh
.venv/bin/python -B research/target-test/native/polish.py --case CASE --route ROUTE \
  --output DIR --build-dir build/host-13/native-gate --vocabulary VOCABULARY \
  --arena 30 --jobs 3 --confirm 3 -- --each 2 --steer --lift
```

A pass is two to four hours with the host to itself (stop the loop first: three searches
at these settings hold some twelve thousand states). On Zelda's course its first stretch,
searched on from the origin to the end, made 703 of the loop's 717: in effect one deep
pass, which is why the loop now makes that pass first.

## Searching with IBG

The Invincibility Bypass Glitch ([native plan](native-plan.md#optional-invincibility-bypass-glitch-ibg))
is a property of the start state, not a loop option. A pairing searched both ways has
two calibrations, two cases and two loop folders:

```sh
.venv/bin/python -B research/target-test/native/route_capture.py calibrate \
  --character F --course C --name F-on-C-ibg-cal-01 --ibg
.venv/bin/python -B research/target-test/native/route_capture.py finish \
  --name F-on-C-ibg-cal-01 --build-dir build/host-13/native-gate
```

Calibration boots Dolphin twice, and `finish` rejects the case unless both boots give
the same seed: the gecko code list moves the boot RNG, so the IBG case's seed is not
the standard case's. Pass `local/phase5/F-on-C-ibg-cal-01-case/case.json` as `--case`
to the loop, `search.py`, `pare.py` and `route_capture.py submit`. Everything they run
inherits the mode, and a capture of the route boots with the code.

- **One folder per case.** The loop records its case in `course.json` and refuses a
  folder, seed route or round report from another case, so an IBG loop and a standard
  loop never share an `--output`.
- **Seeds come from the same case.** A standard route cannot seed an IBG loop (its
  start state differs). Make an IBG seed with `search.py --case` on the IBG case, or
  start without `--seed`.
- **Comparing the modes.** The loop writes the fighter's vocabulary back when it ends,
  so whichever mode runs second would start from what the first learned. For a fair
  comparison, give each loop its own copy of the same starting vocabulary and keep one
  loop on the host at a time. A difference between the two loops also includes their
  different seeds; on a course where the fighter takes no damage, the seed is the only
  difference.
- **Results stay by mode.** `references.py report` lists each mode on its own line, and
  the viewer badges IBG runs and keeps a best for each mode. IBG times are compared only
  with external references marked `glitch`.

## Another fighter

Run once: Female Wireframe on Mewtwo's course (2026-11-26), from the calibrated case
alone, came to 430 ticks in seven rounds
([evidence log](experiments/navigation-history.md)). Its first search built the
vocabulary and completed the course in thirteen minutes. A build made after the
fighter was ported is needed (`gate.py --out-root build/NAME --quick`); `finish`
refuses an older one. What is per fighter, or was only exercised on those two:

- **Port and floors:** the fighter must be registered and match its ratchet floors
  (the `fighter-eager-port` skill), then be calibrated on each course it is to run.
- **Vocabulary:** learned per fighter, from scratch. The rules for inputs whose effect
  shows only later are partly general (latent pads are learned) and partly listed (the
  jump held or released in the squat, the shield before an aerial lands). A fighter
  with other delayed or held inputs may need its own rule. Examples to check: Peach's
  float, charged specials, multi-jump fighters' jump timing.
- **The cell holds only the fighter's own state:** position, velocity, motion and frame,
  facing, jumps, ground or air, targets broken, interrupt and wall
  (`frame_beam.physical`). Two states that differ only in a projectile in flight, an
  article, a held item or a charge are one cell, and the first is kept. Ganondorf
  had none of these; Samus, Link, Peach and others do.
- **Projectiles:** a state is credited for the targets its articles in flight will
  break (`--promise`, on by default): asked each tick from the press until the
  projectile is there, with the fighter followed as it drifts, and from then on with
  the fighter set aside, since what a projectile breaks is no longer its doing. Where
  to fire from is surveyed before a loop with
  `shot_survey.py --case CASE --build-dir BUILD --vocabulary VOCABULARY` (minutes): the
  fighter is placed over the course's grid and the special pressed, with every target
  standing, with each target standing alone (a projectile ends on the first target in
  its way, so a place may be good only once another target is broken) and, for a target
  that moves, across the phases of its cycle. The guide prices the places as near their
  targets and the order model prices a pair by a shot. Placing is guidance and never
  evidence. See the [evidence log](experiments/navigation-history.md).
- **Pads:** the search has no C-stick (judged unnecessary for Ganondorf, since A with a
  direction covers his attacks). That may not hold for every fighter.
- **`trim.py --techniques`:** its list (hops, wavedashes, air dodges and wavelands, fast
  fall, double jump) is generic movement, but its value was measured on Ganondorf.
- **Order model:** fitted per run from measured pairs; nothing in it is Ganondorf's,
  but its fit coefficients are a fighter's movement.

A new fighter is a test of the loop as much as a result. Record what it needed in the
[evidence log](experiments/navigation-history.md) whether or not it reaches a record.
