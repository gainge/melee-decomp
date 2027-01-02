# Record push: experiment log (from 2026-12-09)

Goal: the unattended system discovers and refines routes that beat RTA and TAS on three
pairings, with machinery that transfers across fighters and courses. Context:
[route-discovery-handoff.md](route-discovery-handoff.md). Branch `research/route-search-records`.

Ticks = frames + 125. The score is seconds × 100 + 99 × subframes // 59 (`route.py` `centiseconds`, subframes
0–59), so a bar is the most frames whose score is under the record's.

| Pairing | RTA | TAS | Beat RTA at | Beat TAS at | Best at start | From nothing at start |
|---|---|---|---|---|---|---|
| Mario, Marth's (IBG) | 7.78 | 7.60 | ≤591 | ≤580 | 598 (7.88) | 689 |
| Pichu, Samus's | 6.55 | 6.25 | ≤517 | ≤499 | 498 (6.21), by a descent from a model pick | 506 |
| Ganondorf, Mewtwo's | 5.99 | 4.62 | ≤483 | ≤401 | none | none |

## Mistakes and surprises (read first)

- **Committed intercept pricing (edb28fd1e) without running the frame_beam gate test; it had been failing since
  the launches commit (3be410023).** Two of test_frame_beam's stub beams lacked the new attributes (`intercept`,
  `launches`). Found 12-20 when adding --whole; the stubs are fixed (864e0f37f). Run every touched test's gate
  entry before committing, not only the new one.

- **Wrote the intercept's formula as "arrive or wait", which counts arriving late as meeting.** `min max(T − t,
  d_T / pace)` priced a fighter 14 ticks from a place the target had already left as meeting it there; the A/B arm
  launched with it ran 15 minutes before a unit test of a chase caught it. The condition is `d_T / pace ≤ T − t`
  (the first sample it can be at in time). Write the synthetic test before launching an arm on new pricing.

- **The shot survey took targets whose cycle is longer than half its track for targets that stand.** On Luigi's
  course (2400-tick cycles, a 1500-tick track) every Ice Shot place was recorded where the targets were at tick 130
  and priced for the whole run (E33, E33b). Fixed: any target that moves is kept out of the standing places.

- **Gave a new pairing's loop less memory than the last runs peaked at.** E33 ran under 27 G where E29–E32 had 28 G
  and peaked at 26–27.4 G; with a new fighter and ten moving targets it was killed (OOM) at 1 h 20 min, as its three
  round-1 passes grew together. Only one `room` event came before it: each search narrows once a tick, so three
  side by side can outgrow a 3 G margin in one tick. Take the cap from the last runs' peaks, never below; the loop
  now passes `--room` to every search (E33b: 8 G).

- **Designed an A/B on a track read at 25-tick samples.** I took target 9's peak for tick 375 (it is 350) and
  expected a route to take 9 "on its rise beside 3"; 3 enters at ~341–381, by when 9 is falling. And I gave the A/B
  the order E29's best was *asked*, not the order it *broke* (0,1,5,7,2,8,4,6,3,9). Read tracks at tick grain and
  walk the route's actual breaks before building a test on them.

- **The countdown taught fresh vocabularies that standing has one pad.** From tick 41 to 84 the fighter stands with
  input disabled; its vocabulary kind is the same as standing after GO, and three expansions there (LEARN) made the
  vocabulary offer a standing fighter one pad, relearned only at AGAIN (2%) a tick. Every from-nothing loop's
  first searches stood still past the start; on Ganondorf's course that missed target 0 (in the box until 174).
  Fixed: no learning while `input_disabled`. Read a beam's first `tick` events (`frontier`, `expansions`) when a
  first round fails at its first target.

- **Made every loop pay for an opt-in option's survey.** e041d7e70 had `window_survey` follow each press five ways
  to 120 ticks for `--outcomes`, always; E29 (no `--outcomes`) sat in its survey for an hour on Ganondorf's course
  (nine moving targets) before I checked. An option's extra cost belongs behind the option; check a new loop's
  first step's time against the last run that took it (Mewtwo's: 177 s).

- **Two estimates of one thing built from different seeds.** `--chained` seeded firing places and `--outcomes` did
  not; a target taken by a projectile was priced from strike places alone. Build every field of break ways from one
  list (`Beam.break_ways`).

- **Replaced a fighter-aware estimate with a fighter-blind one.** `--outcomes`/`--chained` priced the approach by
  plain distance where the merit they replaced used the climbing field; tested only on Marth's course, where the
  climb never runs out. A new estimate that replaces an old one must keep everything the old one knew.

- **`--drift` ignored jumps off walls.** It priced any fighter with its jumps spent by its fall alone; on Yoshi's
  course Mario climbs into the cup by jumping off its walls with his jumps spent, and a search with `--drift` given
  the record's order sat under the cup for 400 ticks and ended with no route. Test a guide change on a course with
  wall climbs (Yoshi's) before trusting it.

- **Registered a run found from the TAS's order.** `pool-z`'s 594 came from a search given the user's order, a
  diagnostic input; I called it the system's best and registered it, then removed the run file. Results of runs
  given the TAS's order, line or states are diagnostics: capture them as evidence, never register or count them.

- **Logged a run's settings from memory, not from its script.** I wrote `pool-z` as run with strikes and `--drift`;
  its script passes `--steer --lift` alone. Read a run's command line (script or log `start` event) before logging it.

- **A pricing term built from two different ways.** `--outcomes`' first version kept the merit's approach (the
  nearest break) and added the via field's way out (the cheapest whole way): a state under a floor's edge was
  priced at the up special's 3-tick approach plus the down air's 15-tick way out, and the beam kept it. Any
  combined estimate must take every part from the same argmin.

- **Every Mario/Marth run of this push went without a shot survey** (E2, E7, E13, E14, E19, and the 2026-12-15
  probes). The runbook requires `shot_survey.py` for a fighter with a projectile; the vocabularies since course-38
  have 67–89 shot places a search stumbled on and **no fireball commit**, against course-10's 1,539 and held 43 /
  lead 13 (the vocabulary the 598 came from). Without the commit `frame_beam` prices a shot place by its flight
  alone and sets no fighter aside while a projectile flies; the order model prices firing as free. Before any
  run of a projectile fighter: check `vocabulary.commit[origin]` and the shot count.
- **An aerial fireball pressed with the stick neutral turns round if the stick is then held back.** Two
  enumerations of Mario's end on Marth's (fireball at 4, then drift left) found no hits at all until I replayed one
  beside the 605's own inputs: the 605 presses B with the stick half forward. Copy a working route's press exactly
  before enumerating around it.
- **Diagnostic probes began after the move they were meant to vary.** I searched the user's 7 → 0 → 5 from the
  598's 7@297 four times (ways, no ways, `--hits`, waypoints) before walking the state: an up air drifting left
  with both jumps spent, which cannot get back onto the floor below 7 at all. Walk the start state first.
- **`grep -c room` counts the start row** (its args hold `--room`): I read one thinned search that was not. Grep
  `'"event": "room"'`, always.
- **I searched a misreading of a user-described line.** "3+6, then 4 last (after 5+0)" became 9,8,7,3,6,5,0,4,2,1;
  the user meant 5 and 0 before 6 and 3 (fireball toward 0, down air through 5, one up air for 6 then 3). Stopped
  after ten minutes. Restate a described order as a full order and confirm it before searching.
- **A registered record could not be exported to Lua.** The IBG 393 (and 400) hold the stick on tick 84; a Lua table
  begins at tick 85 (InputSaver's slot 169), and without that input the replay fails at 319. The limit was documented
  in `lua-exports.md`; the search never knew it. The error read "standard Lua replay…", which I took for a mode (IBG)
  problem until a subagent traced it. Resolved on `research/target-test` (user's design): tables take an optional `pre`
  field read backwards from run start, played by a vendored patch of tauKhan's `input_runner.lua` (PR patch beside it),
  and the error names countdown ticks first. A `--exportable` search constraint was tried and reverted. Export a
  candidate record before calling it done.
- **I logged "no `room` events" for E22 before grepping.** It held (0 events), but I checked afterwards. Grep first.

- **The score formula was wrong for five days.** I used floor(frames × 100 / 60); the game shows seconds × 100 +
  99 × subframes // 59. They differ at a second's last frames: 299 frames is 4.99, not 4.98. Ganondorf's bars were
  one tick loose: RTA 5.99 needs ≤483 (359 frames shows 5.99), TAS 4.62 needs ≤401 (277 frames shows 4.62). The other
  pairings' bars are unchanged; registered results are unaffected (the viewer's claims use the right formula).
  Caught on the 424's capture. Read a bar off `RouteResult.centiseconds`, never off a hand formula.

- **Score rounding.** The score is floor(frames × 100 / 60) (`runs/*`: 373 frames = 621 cs). I first
  set bars by rounding; the handoff's "498 = 6.22" is really 6.21. Check a bar against a registered
  run's `claimed` block before using it.
- **A filter after an enumeration is not free.** The openings rule first lived in `Apart.__contains__`,
  which `ranked()` asks only of whole orders: a pick then took over 10 minutes (most of 10! walked).
  Pruned at the walk's first step, 23 s. Time a dry run of any change to the order picker.
- **`--save-frontiers` with `--ways` crashed** (E2's first start, 8 min lost): a state that rode a known
  route carries pads the search's own list lacks, and the frontier indexed pads by identity. Fixed
  (b5cf354ff). Launch a new combination of flags on a short stretch before a long run.
- **Two runs side by side ran the host out of memory.** E2 (9 G cap) beside E1 (round-1 "again"
  searches hold ~3,500 states each): available memory fell to 1.6 G and every search hit the `room`
  guard (kept every other state). CPU had looked idle (52%), but memory is the binding limit. E2 was
  stopped after an hour; one search at a time on this host unless the sum of peaks is known to fit.
- **A cgroup cap below a run's need thins its searches silently.** E4 (two tries at beam 1500) was
  capped at 11 G; every try logged 8–21 `room` events (half the states kept) while the host still had
  18 G free. Raised to 16 G at 03:52. Size a cap from a measured peak (~5–6 G a beam-1500 search on
  Mewtwo's course, scorers included) and grep logs for `room` before reading results.
- **The cap killed E4 before it was raised**, and I waited 40 minutes on a dead unit (OOM kill at
  03:41, 11 G peak; the `room` guard does not stop a cgroup kill). When a log stalls, check
  `systemctl --user status UNIT` first.
- **The descent lost asks it never answered.** Asks still running when another beat the base were killed
  but left in `tried`, so never asked of the new base: E5 lost the 505 route's own break order that way
  (with three at once, two asks lost per base change). Fixed (8532d53c2); E5's first descent ran without it.
- **A descent from any base but the best lacked its own route as a way.** `ways(order)` leaves out routes
  of the order itself (it serves passes along that route). Pichu's escape base, the 604 order, stood at
  nine targets by 617 before I noticed. Fixed (`own()`, see git log); the escape restarted. E5's
  first-phase descent was unaffected (its base was the best route, passed separately).
- **The cycle survey never saw Mewtwo's moving targets.** All five move on one 799-tick cycle;
  `shot_survey.periods` looks for a period under half the track past tick 130 (1000 ticks), found none
  and dropped them silently, so no vocabulary had windows and the search priced target 9 as if it were
  everywhere on its travel at once. The loop also never runs `window_survey.py`. Fixed the period search
  (6d29afbec); check `Vocabulary.windows` on any course with moving targets.
- **"Clock-bound at target 9" was an inference, not a measurement.** I wrote it from E8 without looking at
  where the leading stretches stood. The stretch 25 ticks ahead at eight targets ends on the left block's
  corner (x −7, y −82), ninety units from 9: its lead is in the wrong place, not held by a clock.
- **Polish capped without a measured peak, beside two other jobs** (E13): its 12 G cap was reached and every
  screen thinned (6–83 `room` events a stretch). Cap raised to 18 G in place for the whole searches
  (`systemctl --user set-property UNIT MemoryMax=`). Measure a setting's peak on one search before running three.
- **A search starved by its cgroup hung instead of failing** (E13 stretch 0): no log for two hours, director at 4%
  CPU, and polish waiting on it. Ended by hand at 00:06; polish went on to its confirms. A memory cap reached can
  stall a run silently: check log mtimes, not only `systemctl is-active`.
- **The handoff said the new flags were in the runbook; they were not.** `course-loop.md` had no rows for
  `--descend-stale/-near/-both/-suffixes`, `--escape` or `--after-descent` until 2026-12-12. Check a doc after
  writing a pointer to it.
- **Third time: a test beside a loop.** The launch A/B (6 G cap, arena 6) beside E14's round 1 took the host to
  1.7 G available; the test logged 40 `room` events and E14's searches 1–2 each. Test stopped and discarded. The
  `room` guard reads the whole host's memory, so any job beside a loop thins both. Rule: nothing beside a loop.
- **The `room` guard reads the cgroup's headroom too** (`tidy.room`: the least of host MemAvailable and
  memory.max − memory.current). Under an 8 G cap a search that peaks at 7.4 G always has under 3 G of room and
  halves its frontier every tick it is there. A cap must be the measured peak plus the guard's 3 G (E4's lesson,
  not applied to the launch A/B's first run; rerun at 14 G).
- **A descent log's stage ticks are not a route's breaks.** E17's base row read "8": 336, and I took it for eight
  targets at 336 on the kept route and stopped E17 to search its ending. The route broke 5 at 324, 3 at 331 and 8 at
  375: a stage counts the order's leading targets down by any lineage, and a target taken out of turn shifts it.
  Walk the route (`path.py`) before acting on a stage row.
- **A loop stopped inside its first round resumes past it.** Restarting E14 after a stop at round 1 logged round 1
  as done with nothing refined and began round 2. Folder set aside (`scratch/rp/course-48-interrupted`), run started
  fresh. Stop a loop between rounds, or restart it from an empty folder.

## What has worked (summary, updated as evidence comes)

- **Ways in the descent** (`--descend-ways`): a descent's base equals the refined route instead of a guide-only
  first search (538 vs 688 on Ganondorf/Mewtwo; 431 vs the 432 refined). Every later gain stood on this.
- **Turned runs** (`--descend-turned`): gravity makes direction matter; the first turned ask took
  Ganondorf/Mewtwo 538 → 505 (up first, then down).
- **Refining a descent's route** found 495 → 432 once (a pass along it), nothing the next time (412).
- **Later phases from the best** (`--descend-again`, `--descend-near`): 431 → 425 → 416 → 414 → 412.
- **Base by ways or by the guide, whichever is sooner** (`--descend-both`): ways can pin a base to a slower known
  route and favour the incumbent (Samus's course: 553 vs 539, 528 vs 524). With the guide-alone base kept, Pichu's
  descent reached 498 (under the TAS) on its 13th ask, from course-36's round 1; asks were also 2–3× cheaper.
- Results so far: Ganondorf/Mewtwo **412** (4.78; RTA beaten, TAS 10 ticks off); Pichu/Samus **498** (6.21; TAS
  and RTA beaten); Mario/Marth **598** unchanged.
- Measured and dropped: `gc.freeze` before forking scorers (no memory saved).
- Did not pay: the openings rule on Samus's course (weaker first round); polish and deep passes on the 412
  (leads lost at a moving target's window); suffix re-orders on the 412's near misses (448, 456).

## Experiments

### E1. Ganondorf on Mewtwo's from nothing, current system (started 2026-12-09 23:30)

Transfer baseline: the most mature fighter on a course it has never seen. `course-40-ganondorf-mewtwo`,
arena 30, the handoff's settings (`--apart 0.33 --descend 2 --descend-hours 3`, beam 1500), 10 h.
Note: from round 1 the host was only ~52% busy (three searches of 10 workers; each director is serial).

Round 1 (183 min): first searches 859 / 792 / 860, searched along themselves 651 / 539 / 564 (round-1
searches ran at 7–13 s a tick, frontiers ~3,500). Refined: **538** (3,5,4,6,1,7,0,8,9,2) and 551
(8,3,5,0,7,1,4,6,9,2). The 538 goes down-left first (3@104, 5@178 as it orbits past), then climbs to
4+6@315 (137 ticks); Female Wireframe's 430 went up first (0@109, 4+6@191). RTA bar ≤484.

### E2. Mario on Marth's (IBG): descent from the 598 route's order, with known ways (started 2026-12-09 23:45)

Question: can the descent better the system's own best order once its searches go by the known routes'
ways? Until now a descent searched by the guide alone (no `--ways`), so its base was a first search
(763 against a refined 739 in the handoff). Built: `order_descent --ways`, loop `--descend-ways N`
(off by default). Run beside E1 on the idle half: `descent-e2-mario-marth`, order 9,8,7,4,3,6,5,0,1,2,
ways = registered system routes 598/609/652/689, arena 12, jobs 2, 6 h, MemoryMax 9 G.
Stopped after 1 h (memory, above): base at 9@170, 8@200, 7@297 (the 598 route: 171/223/297). To rerun
alone.

Also built, not yet run: `frame_course --descend-jobs` (neighbours searched at once; a bench showed four
searches of 8 workers do 2.2× one of 30), and `--apart` now also requires different first targets
(dry run on Marth's: openings 9, 1 and 5, where course-38's three all opened at 5; on Samus's, Pichu:
3,5,4,9,6,2,1,0,8,7 / 6,9,4,5,7,8,0,2,1,3 / 1,2,4,9,6,3,5,7,8,0, where course-36 refined two orders
opening at 3).

Built (7e540b40f), not yet run: `order_descent --turned N` (loop `--descend-turned N`), a fourth queue,
one ask in four: runs of 3+ targets turned about, ranked by climbing saved between the base route's
break places (RISE ≥ 20 units). Why: E1's first route (8,9,2,3,5,4,6,1,0,7, 859) goes down first, then
climbs 178 ticks from the bottom-left to the top targets; Female Wireframe's 430 there went top-first.
On that route the queue's first pick is the whole order reversed, asked fourth.

### Memory side note (2026-12-10 01:30)

E1's round-1 searches: Python held 9.9 GB PSS against 6.9 GB of arena images; each search's 8 forked
scorers had ~190 MB private apiece (~4.5 GB in all). `gc.freeze()` before the fork, A/B on a 76-tick
Pichu stretch (beam 1500, 8 workers, `stretch_bench.py`): peak 2.31 G without, 2.48 G with, same
result. Dropped. Scorer memory on long searches is still the largest lever on memory found so far.
`--scorers 4` against the default 8 on the same stretch (8 workers, beside E5's base): same result,
447 s against 457 s, peak 2.39 G against 2.62 G. Fewer scorers cost nothing measurable there.

Built (096f22bb2, e6712f4ed), not yet run: `frame_course --descend-again N`: after the first phase of
descents, another phase while the last one made the best route sooner, from the best order alone,
with earlier descents' asks skipped (`order_descent --tried`) and the refined routes as ways. Why: the
loop ran one descent phase and then model rounds, which the handoff found weak; course-36's descents
stopped on their hours with most neighbours unasked. Caution: a descent's refinement is a round, so
such a run needs `--rounds` above three.

### E4. Ganondorf on Mewtwo's: the descent with ways and the turned queue, beside E1's own (2026-12-10 02:31)

A/B in one window from the same order (3,5,4,6,1,7,0,8,9,2, the 538) and vocabulary (E1's after round 1),
both arena 30 and two tries at once, three hours: E1's `descent-01` as the loop runs it (guide only)
against `descent-e4-ganondorf-mewtwo` with `--ways` (the 538, 551 and 651 routes) and `--turned 6`.
E4 capped at 11 G. Both share the host, so their absolute pace is below a lone run's.
- Bases (34 and 29 min): E1's guide-only base **688** for the order whose refined route is 538 (stage
  ticks 101/194/422/…/687); E4's with ways **538** (99/172/313/…/537). On a new course a descent
  without ways compares every neighbour with a base 150 ticks slow, so what it accepts can stay far
  behind the best route. The handoff's 763 against 739 on Marth's course was the same fault, milder.
- E4 OOM-killed at 03:41 with two asks unfinished: the passed-by 3,5,6,4,1,7,0,8,9,2 had seven targets
  at 447 (base 455), the turned 0,7,1,6,4,5,3,8,9,2 five by 309 (base 405, other targets). E1's
  descent by then: 688 → 679 (3,5,4,6,1,7,0,9,8,2), an order E4 had rejected against its 538 base.
- E1 stopped at 04:25 (its second descent would also be guide-only). Its round 1 goes on as E5.

### E5. Ganondorf on Mewtwo's: E1's round 1, then the new descent phases (started 2026-12-10 04:27)

`course-43-ganondorf-mewtwo`: E1's folder after round 1 (538, 551 refined) copied with its descent
dropped, resumed with `--descend 3 --descend-hours 2.5 --descend-jobs 3 --descend-ways 3
--descend-turned 6 --descend-again 2 --rounds 8 --hours 14`. Alone on the host.

Fault found on the way: resumed after round 1, the loop began a model round before descending (the
check came after each round). Now asked at the head of each iteration (989be3ee5).
- First phase, descent from 538 (base 538 again, deterministic): asks 1–3 cut at the end; the passed-by
  3,5,6,4,1,7,0,8,9,2 led at every stage (289 vs 313 at the third, 521 vs 525 at the ninth) and missed
  only the last gate (two ticks sooner than the base). **The turned ask 0,7,1,6,4,5,3,8,9,2 (up first,
  then down) came to 505** (380 frames, 6.33) at 1.4 h: eight targets at 409 against the base's 490 for
  the same eight. Its 8→9 leg is 74 ticks (the base's 35).
  Captured: `beam-ganondorf-mewtwo-380-01`, **matched_terminal**, 505 ticks, 6.33 (the native simulation
  holds for Ganondorf on this course). Ask costs: late swaps 7–16 min, the passed-by 33 min, the
  turned one (searched from the origin) 50 min, three at once.
- Then 0,7,1,6,4,5,3,9,8,2 (a swap of 8 and 9): **495** at 1.56 h.
- Legs of the 495 against Female Wireframe's 430 (`leg_audit.py`): Ganondorf takes 7 second (79 ticks,
  path 2.3× the straight line; FWF takes it fourth, on the way down from 1), breaks 6, 1 and 4 apart
  (FWF breaks 4+6 with one hit at 191) and ends 3→8→9→2 in 116 ticks (FWF 3→2→8→9 in 85).
- **Refining the 495 made 432** (trim 495, pass 433, second pass 436, trim 432): 307 frames, **5.11**,
  captured `beam-ganondorf-mewtwo-307-01`, **matched_terminal**. **Under the RTA record (5.99).** TAS
  4.62 needs ≤402. Breaks 0@103, 7@176, 6@197, 4@207, 1@258, 3+5@342 (the orbiting 5 arrives as 3 is
  broken), 8@372, 9@417, 2@431. The pass changed the route from the third target on (188 against 245).
  Slack left: 7 (73 ticks, 16 held still), the fall 1→3+5 (84), 8→9 (45).
- E5 stopped inside phase 1 as descent-02 began (from the 551 order, now 28% behind), `gained` set by
  hand to what the new code saves, resumed with `--descend-near 0.06` at 09:15: phase 2 from the best.
- Phase 2 base (with ways): **431**, the refined route's level. Built meanwhile: `order_descent --stale N`
  (loop `--descend-stale`): a descent ends after N answered asks with nothing sooner, so its route is
  refined and the next phase starts sooner. Why: descent-01's last hour (six asks) found nothing, and
  refining its 495 gave 63 ticks, far more than any ask.
- Phase 2: the own-order ask 0,7,4,6,1,3,5,8,9,2 came to **425** at 0.82 h.
- Then 0,7,4,6,1,3,8,5,9,2: **416** at 1.13 h.
- Then 0,7,4,6,1,3,8,9,5,2: **414** at 1.2 h.
- Then by the passed-by queue 0,4,6,1,7,3,8,9,5,2 (7 taken after 1, on the way down): **412** at ~2 h.
- Phase 2 ended at 412 (2.5 h, 4 bases taken: own order, two late swaps, a passed-by move); refining it
  gave nothing (trim and both passes 412). Captured `beam-ganondorf-mewtwo-287-01`, **matched_terminal**,
  412 ticks = 287 frames = **4.78** (RTA 5.99 beaten by 1.21 s; TAS 4.62 needs ≤402, 10 ticks). Breaks
  0@101, 4+6@197, 1@245, 7@275, 3@338, 5+8@368, 9@397, 2@411: Female Wireframe's shape, 18 ticks under
  its 430. Slowest leg: the climb 0→4+6, 96 ticks (15 held in a move).
- Phase 3 from the 412 (2.5 h, ~15 asks): nothing sooner. Several asks led mid-route by 20–40 ticks
  (e.g. the turned 0,4,6,1,7,8,5,3,9,2: eight targets at 342 against 364) and lost it on the way to the
  last targets; the 412 is a floor of single moves at this beam.
- Loop changes from this (both off by default): a descent that keeps nothing sooner is not refined
  again (495c2e2b4; E5's old code would have spent an hour re-passing the 412), and `--after-descent N`
  caps the model's rounds once descents are done (c122ce907). E5 stopped after phase 3 and resumed
  with `--after-descent 0`: straight to the deep passes (`--deep 2`: the 412 and the 432, `--each 2`).
- Deep passes (56 min, two side by side): the 412 stayed 412, the 432 came to 413. **E5 ends at 412**
  (4.78; RTA 5.99 beaten, TAS 4.62 needs 10 more ticks).

### E3. Pichu on Samus's course from nothing, the new loop (started 2026-12-10 14:20)

`course-41-pichu-samus`: openings apart, `--descend 3 --descend-hours 2.5 --descend-jobs 3 --descend-ways 3
--descend-turned 6 --descend-again 4 --descend-near 0.06 --descend-stale 9 --after-descent 0 --rounds 8
--hours 16 --target 499`, vocabulary `pichu-vocabulary-36.pkl` (as course-36's end left it). TAS bar ≤499.
- (E5 diagnosis) The 412 is hit by the course's hazards twice (10% at 174, before the up air that takes 4+6;
  10% at 368, the tick it breaks 5+8) and uses the second: in hitstun it is carried from x=15 to x=41
  toward target 9 in six ticks. Neither hit is dead time to remove.
- Built for the 412 floor (not yet run): `frame_course --escape N`. Once descents stop paying, the N asks
  that were given up after leading a near-best base most (at stages with the same targets broken) are
  each made a base: searched whole with ways, then descended; kept only if sooner than the best. From
  E5's logs the first pick is the turned 0,4,6,1,7,8,5,3,9,2 (22 ticks ahead with eight targets down).
- Round 1 (157 min): picks opened at 3, 6 and 1 (the dry run's). First searches 616 / 713 / 577, along
  themselves 604 / 681 / 559; refined **541** (1,2,4,9,6,3,5,0,8,7). Course-36's round 1 had 528 and 553:
  the openings rule did not give better openers here. Descent base with ways: 541.
- Descent-01 from 541: eight asks in 1.6 h, none sooner (asks here take 20–45 min, three at once).
  **Fault in my `--descend-near`:** it skipped far bases even when no descent in the phase had gained, so
  this run would have gone from one stalled descent straight to deep passes, never descending from
  the 604 and 681 orders. Fixed (543d68062: skip only after a gain). Course-41 is stopped when descent-01
  ends and resumed with phase 1 rerun (the 541 order continues past its asks, then 604 and 681) and
  `--escape 3`.
- Built: `order_descent --resume-base DIR` (the loop passes it when an earlier descent ended on the same
  order): base, stage ticks and frontiers taken from it instead of a 20–30 min search of the same order.
  Checked offline against course-41's descent-01; not yet exercised in a run.
- Rerun phase, descent-02 (541 order, past its asks): 1,4,2,9,6,3,5,0,8,7 **535** at ~1.4 h.
- Descent-02 ended at 535 (2.5 h; asks 15–50 min each). With that 1% gain, `--descend-near` skips the 604
  and 681 bases again: the rule focuses after any gain, however small. Open question, not changed yet.
- On Samus's course the openings rule gave weaker first-round orders than course-36's unconstrained picks
  (541/604/681 against 528/553): one sample, but it is evidence against the rule on this course.
- Refining the 535 gave **525** (trim; passes 525). Phase 2 from 1,4,2,9,6,3,5,0,8,7 (604 and 681 bases skipped).
- Phase 2 from the 525: seven asks in 1.5 h, nothing sooner. Change (4d6156af8): `--escape` takes the bases a
  phase skipped first (deferred, not dropped), then near misses. Course-41 will be stopped when phase 2
  ends and resumed so its escape begins from 3,5,4,9,6,2,1,0,8,7 (604), 6,9,4,5,0,8,7,2,3,1 (681) and the
  first near miss 3,1,2,4,9,6,5,0,8,7.
- Phase 2 ended at 525 (2.1 h, stale). Resumed 00:2x into the escape phase: first from 3,5,4,9,6,2,1,0,8,7.
- **E3 stopped at 525** (01:45, 11 h): round 1 541, descents 541 → 535 → (refine) 525, phase 2 nothing, the
  escape from the 604 base begun twice (fault above). Not RTA (≤517) nor TAS (≤499). Course-36 (old system)
  reached 506 from nothing on luckier first-round orders.

### E6. Pichu on Samus's course: course-36's round 1, then the new descents (started 2026-12-11 01:50)

As E5 for Ganondorf: `course-45-pichu-samus` is course-36's folder after round 1 (528 = 3,2,1,6,4,9,5,0,8,7
and 553 refined), its later rounds and descents dropped, resumed with the new descent settings. A direct
comparison with course-36's own descents from the same two bases (none sooner from 528 in 3 h; 553 → 509).
- E6 descent-01: base 528 (with ways); 3,2,1,6,4,9,5,8,0,7 **521** at 0.8 h.
- E6 descent-01 ended at 521 (2.4 h, stale; 11 asks, 15–52 min each).
- E6 refining the 521: trim 520, pass **519**. Phase 2 from it (553 base skipped by --descend-near, deferred to the escape).
- E6 phase 2 from the 519: nothing sooner in 2.5 h (seven asks). Escape (08:40): 3,5,4,9,2,6,1,0,8,7 (the deferred 553), then near misses 3,2,6,1,4,9,5,0,8,7 and 3,2,6,1,4,9,5,8,0,7.
- Escape base for 3,5,4,9,2,6,1,0,8,7 with ways: 553. Course-36's guide-only base of the same order was
  539: here the ways held the search to a slower known route. Ways are not free (cf. 688 → 538 on Mewtwo's).
- Built: `order_descent --both` (loop `--descend-both`): a base searched with and without ways side by side, the sooner kept (a7e59a963).
- Escape from the 553 order: 553 → 545 (3,5,9,2,4,6,1,0,8,7) in 2 h, still behind 519. **E6 stopped at 519**
  after this descent (6.65; RTA bar ≤517 missed by 2, TAS ≤499 by 20). Against course-36's old descents from the
  same round 1 (506 in ~8 h): worse. On Samus's course the new descent found less than the old one from
  the same bases. Differences that may explain it: ways pinned the 553 order's base at 553 (old: 539);
  `--stale 9` ended descents after ~9 asks (old ones ran 3 h, 25–38 asks); `--descend-near` deferred the
  553 base until the escape. Not separated.

### E7. Mario on Marth's course (IBG), seeded with the system's 598, the new loop (started 2026-12-11 09:08)

`course-44-mario-marth-ibg`, seed `beam-mario-marth-ibg-473-01` (598, found unattended on 12-01), settings as
course-42 plus `--descend-both --escape 3`, `--descend-stale 15` (E6 suggests 9 is too few where asks take 15–50 min). TAS bar ≤580, RTA ≤591.
- **Shell globs sort by locale** (`base-00g.log` listed before `base-00.log`): I read the two bases' rows
  swapped for a while. Name files explicitly when comparing two.
- E7 descent-01 bases (parallel `--both`): by the ways 4 targets at 343 when the guide-alone one had 8 at
  542 in the same wall time; tick for tick the ways one is a little ahead (343 vs 356 at the fourth).
  `--both` is now sequential, the guide-alone base held to the ways' stage ticks + LATE (d58ef759d).
- E7 round 1 (90 min, seed passed beside a model search that gave up): 598 unchanged. Descent from it (ways base
  598, guide-alone 661): nine asks in 2.5 h, none sooner; one rejoined the 598. Escape from 9,8,7,4,6,3,5,0,1,2.
  E7 is stopped after the escape: its deep passes would repeat what made the 598.

### E8. Ganondorf 412: stretch polish (queued after E7's escape)

`polish.py` on the 412 at `--each 2 --steer --lift`, three stretch searches side by side, ways = the 432 and
412 routes. Why: 10 ticks to the TAS; on Zelda's course polish took the loop's 717 to 703.
- Built (f360c7659): `order_descent --suffixes` (loop `--descend-suffixes`). A near miss (the base's targets broken
  ≥8 ticks sooner, ≤3 left, then lost) has its remaining targets asked in their other orders from its own
  frontier, ahead of the queue. On E5's phase-3 log it picks the two asks that led the 412 by 22 and 13 ticks with
  eight targets down, each with ending 3→2→9 instead of 3→9→2. Queued as E8a: those two orders searched whole
  with ways (by hand, the frontiers being gone), then E8's polish.
- E7 stopped at 598 (13:50): its escape base came to 645 and was not worth a 2.5 h descent.
- **E8a negative.** 0,4,6,1,7,8,5,3,2,9: nine targets at 366 (the 412's ninth at 397), then target 9 at 447
  (448 total); 0,4,6,1,7,5,8,3,2,9: 456. From the bottom target 9 costs ~80 ticks; the 412 reaches it carried by
  the hazard. A lead with the same targets broken can be in the wrong place for every ending, not only its own.

### E9. Pichu: course-36's round 1, the descent with `--both` (sequential) and `--suffixes` (queued after E8)

`course-46-pichu-samus`. Reading of E6: with ways a base rides its own refined route while a neighbour has known
ways only up to where it parts, so the incumbent is favoured; course-36's guide-only descent moved through seven
orders from a weak base. `--both` keeps the guide-alone base where it is sooner (course-36's were 524 and 539
against 528 and 553 with ways), so this run descends in that regime where it applies. `--descend-stale 15`.
- **E8 so far, and why leads vanish.** Polish screens: two stretches ahead where judged; whole searches from
  them had eight targets at 343 and 328 (route 368) and ended at 412. Target 9 moves on a ~400-tick cycle
  (y −92.6 to −73.9 at x=85, inside the right block's span) and every route breaks it low: the 412 at 397.
  Prefixes that arrive sooner wait for it, so orders ending ...9,2 or ...2,9 are clock-bound near 410. The
  first-round order 8,9,2,... broke 9 at 148 in its first low window. Lesson for the system: a moving target
  that binds the end needs moves that put it in another window, and no queue now asks for those first.
- **E8 ended: polish kept nothing** (62 min; stretch leads at the third to sixth targets of 8–33 ticks, all given
  back at target 9). Ganondorf stays at 412.
- E9 descent-01 bases: ways 528, guide alone 524 (kept; course-36's old base was 524 too). Searches go on by the guide alone.
- **E9: 498 ticks (373 frames, 6.21) at 1.7 h**, the passed-by ask 2,1,6,4,9,3,5,0,8,7 from the guide-alone base
  524 (13th ask; asks took 5–25 min in this regime against 15–50 with ways). Captured `loop-pichu-samus-373-01`,
  **matched_terminal**. **Under the TAS (6.25) and the RTA (6.55).** Start to finish from nothing: course-36's
  round 1 (old loop, unattended, 2.5 h) + this descent (1.7 h); course-36's own descents from the same round
  never asked this order in 6 h and ended at 506. Same order and time as the earlier hand-launched descent's
  498, by another route.
- E9 stopped at 498 (target met) to give the host to Ganondorf and Mario.

### E10. Ganondorf: E1's round 1, the whole new descent (started 2026-12-11 ~18:10)

`course-47-ganondorf-mewtwo`: as E5 but with `--descend-both --descend-suffixes --descend-stale 15
--descend-again 4`, and the escape taking skipped bases (so the 551 and 651 orders get descents). Question:
does the guide-alone regime, or the 651 family (it broke target 9 at 148, in its first window), get under 412?
- E10 descent-01: 538 → 505 (turned) → 495 → **487** (the 505 route's own order, re-queued after being killed; E5 lost this ask and ended its first descent at 495).
- E10 descent-01 ended at **486** (0,7,6,1,4,5,3,9,8,2; 2.5 h); trim 485, passes running. E5 at the same point had
  495 → refine 432: E10 is behind it.

### Target 9's windows (diagnosis, 2026-12-11)

The right block is static (x 70–100, top y −80); target 9 sits at x=85 and moves y −92 (t≈50) → −74 (t≈250) →
−91 (t≈400). The 412 breaks it at 397 from the gap (Ganondorf at x=61, y=−97, through the wall). From t≈175 to
≈325 it stands above the block's top. No ask in E5 or E10 (~65 asks) placed 9 earlier than seventh: the descent's
queues are single small moves, so the high window is never tried. Diagnostic (not a system result): the 412's
first five targets, then 9 at once, three endings (`local/scratch/rp/w9`).
- Window survey with the period fix (`local/scratch/rp/g-windows.pkl`, 13 min): all five moving targets, 799-tick
  cycle, ten phases of 79 ticks. Target 9 breaks from atop the right block in most phases (21–67 places); in phase
  5 (ticks 395–474) only 5 such places, 10 in the gap. The 412 breaks 9 at 397, from the gap.

### E11. Ganondorf: is target 9 the 412's bind? (diagnostics, 2026-12-11 evening)

Hand probes (not system results), 412's first five targets then the rest searched from tick 276 (beam 1500, ways):
- 9 next, while it stands over the block: 9 at 337–338 (the 412: 397). Then 0,4,6,1,7,9,2,3,5,8: no eighth target
  by 436 (2 is the bottom of the gap, a dead end); 0,4,6,1,7,9,8,5,3,2: 8@347, 5@375, 3@421, 2@451.
- From E8's stretch with eight targets at 343 (its lead of 25), 9 and 2 searched on with windows: **458**. That stretch
  broke 8 and 5 before 3 and stood on the left block's corner, ninety units from 9.
- Reading: 9 is not what holds the 412. Its ending (3, then 5+8, 9, 2 in 73 ticks) is cheap because each target
  lies on the way to the next. A lead with the same targets broken is worth what its place is worth.
- Where the 412 does lose time: between 7 and 3 it lands on the pass-through platform at 296 and stands, jumps and
  slides until it drops through at 322 (26 ticks) to fall onto 3.

### E12. Windows A/B on a first search (started 2026-12-11 ~20:55)

The 412's order from the origin by the guide alone (beam 1500, same seed), vocabulary with and without
the surveyed windows (`local/scratch/rp/e12`). Built meanwhile, off by default: `frame_course --cycles`
(the loop surveys moving targets by phase into its vocabularies once; pooling now keeps windows).

### E13. Mario 598: stretch polish, never run on it (started 2026-12-11 ~21:00)

Seed bench first (`bench-seeds-m`, from 297 to target 3, polish's settings): seed 0 reached target 3 at 390, the
598 at 417, breaking it from 22 units further right. `polish.py` on the 598 (`polish-mario-598`, jobs 3, arena 24,
ways 609 and 652, `--each 2 --steer --lift`).
- Seed bench, stopped after two: seeds 0 and 1 both reach target 3 at 390 (538 s, 2.9 G peak). With a frozen
  vocabulary the seed changed nothing on this stretch; a polish over several seeds is not worth building on this.
- **E12 result** (one sample each): first search of 0,4,6,1,7,3,5,8,9,2 from the origin, guide only, beam 1500:
  **with windows 428** (0@100, 4+6@188, 1@249, 7@285, 3+5@336, 8@363, 9@414, 2@427); **plain 434** (4@185, 6@198,
  1+7 by one move at 261, 3@344, 5@353, 8@368, 9@407, 2@434). Both are near the refined 412 and far from E4's guide-only
  base of 688 for the 538 order: on this order the guide alone is not the weakness. Windows: 6 ticks, not decisive.
  E12b: a pass along each with the other, the 412 and the 432 as ways, windows vocabulary.
- **E10 stopped** (23:00, ~5.6 h of loop): its phase 2 reached **412** again (0,7,4,6,1,3,5,8,9,2; the 432 base then an
  own-order ask). The new loop reproduces E5's floor from E1's round 1; it did not go under it.
- **Mistake, repeated: three jobs on the host at once** (E10, the Mario polish, E12b). E12b's pass logged 10 `room`
  events against its 9 G cap and swapped, 40 min for 20 ticks. Thinned result discarded (`e12/thinned`); rerun alone
  beside the polish with 14 G. Before launching, add up the running units' peaks (`systemctl --user status`).
- E12b pass along the plain 434 (ways 412, 432 and both first searches; windows vocabulary): **431**. Ahead of the
  412 through eight targets (5 at 249 vs 275, 8 at 363 vs 368), then 9 at 407 (44 ticks from 8; the 412 takes 29).
  The 412's 8→9 leg is the hazard's hit at 368 carrying it from x 15 to 41 in hitstun (E5): a timed event, not
  target 9's cycle. Leads that reach eight targets sooner arrive before the hit and walk.
- The "hazard" is the course's own lines: `grTMewtwo_802224B4` gives the lines of map joints 0 and 1 hit attributes by
  kind (floor, ceiling, walls). Every Ganondorf route is hit twice, 10% each (412: 174 at (−16, 29), 368 at (15, −60);
  the 432: 159, 372; the plain pass: 157, 269, 375). The native simulation has it; a search uses a knockback only
  where a state happens to touch such a line at the right moment.
- E12b pass along the windows 428: **424** (5 at 254 vs 275, 8 at 362, 9 at 399, 2 at 424: 25 ticks 9→2 against the
  412's 14). Neither new family beats the 412 after one pass; both lose at the end where the 412 rides the knockback.
- **E13 ended: polish kept nothing on the 598** (stopped at 01:45 with its three whole searches level with the route
  stage for stage). Screens led by 22 at target 4 and 27 at target 3 (thinned, see mistakes); every whole search came
  to target 5 at 467 and 0 at 509–511, as the route does. The route rides a flipper at (−58, 91) at 434 (damage
  motion, carried 21 units right) and another at (−94, −63) at 574; the flippers stand still, so this is not a clock.
  The leads at 3 and 6 were most likely shots, where the target falls with Mario elsewhere.

### E14. Mario on Marth's (IBG) from nothing, the whole new loop with `--cycles` (started 2026-12-12 01:50)

`course-48-mario-marth-ibg`: fresh vocabulary, no seed; settings as E9/E10 (`--descend-both --descend-suffixes
--descend-stale 15 --descend-again 4 --escape 3 --after-descent 0`) plus `--cycles` (surveyed targets 7 and 8, 32 s,
into all four vocabularies). Alone on the host, 18 h. The earlier from-nothing run (old descent) reached 689.

### Where descent time goes (from logs, 2026-12-12)

Asks split by outcome (ask-hours): E10 descent-01 4.0 h: taken 1.7, led ≥8 ticks at some stage then lost 1.0, never
led 1.2. E5 descent-03 5.6 h: taken 0, led-then-lost 2.8, never led 2.8. E5 descent-02 4.1 h: 1.2 / 1.5 / 1.4. E9
(Pichu) 2.7 h: 0.4 / 1.3 / 1.1. A quarter to a half of the descent goes to asks whose lead (same targets broken,
sooner) did not hold, as in E8, E12b and E13: a lead counted at a stage says nothing of where the fighter is.
Candidate (not built): judge asks and polish screens by a forecast, the tick plus the search's own reckoning of
ticks through the next two targets (`chain`, the `levels` of the cut), against the base's forecast at that stage.

### E15. A forecast of where a stage's states are (worktree `research/forecast-wip`, log only)

`frame_beam` logs per stage the soonest tick + the cut's own reckoning of ticks to the next target (`own`), and the
route's own at its break tick. Mario's 598, stretch from 223 to target 5 (polish's stretch 2 settings, arena 6):
- Target 4 first broken at 343 (route 366), its forecast for target 3: **480** against the route's 410. A shot
  from afar, shown as such. Another lineage then forecast 390, and broke 3 at 390: a real lead.
- At target 6 (search 414, route 420) the search forecast target 5 at 464, the route's own state 502; both broke
  it at **467**. The route reaches 5 by the flipper at (−58, 91), which the guide does not know: it overprices the
  route by 35 ticks and cannot see that every lead meets the same bounce.
- Reading: the forecast tells shot leads apart; it fails where the course launches the fighter. Launchers
  (flippers, damaging lines) are outside the guide on both stuck pairings.

### E16. Launches: where touching the course throws the fighter (worktree, 2026-12-12)

`launch_survey.py` (worktree `research/forecast-wip`): the fighter placed at every open place of an 8-unit grid,
at rest and moving each way, held 12 ticks and then until it can act; a placing that took damage was thrown, and
the place, where it can act again and the ticks are kept. Marth's course (Mario, IBG): 19,800 placings, 169
throws, 3 s; around the route's flipper, e.g. (−48, 96) to (−5, 70) in 31 ticks. Mewtwo's (Ganondorf, ticks 130
and 330): 294 throws, 7 s, among them the 412's (16, −64) to (38, −75) in 22. `geometry.Field.leap` takes them as
ways in the plain and climbing distances (test: `test_a_throw_is_a_way_of_its_own`).
- Mario's 598 from 366 to target 5 (beam 1000, `--each 2`, 14 G caps, side by side): with launches 3@398, 6@409,
  5@**467**; without, the same ticks. Every lead still meets the route at target 5. No effect here.
- Ganondorf, first search of 0,4,6,1,7,3,5,8,9,2 (windows vocabulary, beam 1500, side by side, 10 G caps): with
  launches **436** (8@368, 9@408), without **427** (8@363, 9@414; E12's was 428). Launches made it worse.
- **E16 negative.** Neither test gained; launches stay on the worktree branch, off the loop. What holds both floors
  is not that the guide lacks the throws.

### E17. Ganondorf: a descent from the plain first search's family (started 2026-12-12 04:10)

`descent-e17-ganondorf-mewtwo`: order 0,6,4,7,1,3,5,8,9,2 (E12b's 431: 1 and 7 by one move at 249, five targets 26
ticks before the 412), `--both --suffixes --turned 6 --stale 15`, jobs 3, arena 30, 3 h; ways the 412, 432, 431,
424; windows vocabulary. Alone on the host. Question: does a different family's descent get under 412?
- **E17 stopped at 413** (2 h, 11 asks; stopped by my misreading above): base 417 (guide alone; ways 431), then a
  passed-by ask 0,6,7,4,1,3,5,8,9,2 at 413. Its route has the 412's ending (3 on the left block, the hurting line's
  throw at ~374, 9 from the gap, 2). The plain family converges to the same floor.
- E14 round 1 (fresh, 3 h 50 min): first searches 909, 938, 748; along themselves 755, 752, 646; refined **647**
  (9,8,7,3,6,4,5,0,1,2: the 598's family with 4 after 3 and 6; the old from-nothing run ended at 689). Descent-01 next.
- E14 descent-01 (2.5 h): base 642 with ways; one ask, the last pair swapped (…,0,2,1), **636**. Refining next.
- E14 refining the 636: **634**. Phase 2 descent from it (2.5 h, 5 asks): nothing sooner. Escape and deep passes next.
- **E14 ended at 633** (12.5 h; 9,8,7,4,3,6,5,0,1,2 after refinement: the 598's order). From nothing the new loop
  comes to 633 where the old one came to 689; the 598 (old loop, resumed twice, deep passes) is 35 ticks sooner.
  Its escape never ran: it waited for room for all three bases (7.5 h) with 5.5 h left. **My `--escape` fault**;
  now sized to the descents that fit (see git log). Resumed for the escape: skipped bases 0,4,3,6,7,8,9,5,1,2 (753)
  and 5,2,1,0,4,3,6,7,8,9 (756), then a near miss.
- E14's escape stopped at 20:40 after its first base came to 749 (3 asks): 18% behind, as the skipped bases were.
  **E14 final: 633.**

### E18. Ganondorf on Mewtwo's from nothing, the whole new loop with `--cycles` (started 2026-12-12 20:45)

`course-49-ganondorf-mewtwo`: fresh vocabulary, no seed, settings as E14, `--target 402`, 16 h, alone. E10 began from
E1's round 1 (old loop); this is the new loop's own first round on the course.
- E18 round 1 (2 h 40 min): along themselves 704 (8,9,2,…), 686 (7,0,8,…), 543 (3,5,6,4,1,7,0,8,2,9); refined **540**,
  E1's 538 family. Descents next.
- E18 descent-01 (2.5 h): 540 → the turned 0,7,1,6,4,5,3,8,9,2 at **475** (E5's same ask: 505) → 0,7,1,6,4,3,5,8,9,2
  at **432**; refined **430**. From nothing to 430 in about 5.5 h. Phase 2 next.
- E18 phase 2 (2.5 h, 13 asks) from the 430: 0,7,6,4,1,3,5,8,9,2 at **415**; refining kept 415. Phase 3 next (9.7 h in).
- **E18 at 415 from nothing (11.5 h)**: phase 3 (2 h, 15 asks) nothing sooner. Its escape began on round 1's skipped
  bases (0,7,8,9,2,… at 660 and 8,9,2,…), 65% behind; stopped. I first blamed the near-miss rule and committed a
  change citing that; the picks were the deferred bases. Corrected (see git log): skipped bases only within 15%
  of the best, near misses only from leads with 70% of targets down. Escape rerun on E18 (8 h): its near misses
  0,7,4,6,1,3,5,8,9,2, 0,6,7,4,1,3,5,8,9,2 and 0,7,6,1,3,4,5,8,9,2.
- E18 escape: 0,7,4,6,1,3,5,8,9,2 base 415 → 0,7,4,6,1,3,8,5,9,2 at 414; second base 414, nothing sooner; refining
  the 414 gave **410** (285 frames, 4.75): breaks 0@104, 6@179, 4@189, 7@197, 1@252, 3+5@330, 8@374, 9@395, 2@409.
  **The new loop from nothing beat the earlier best (412).** TAS 4.62 needs ≤402. Capture submitted
  (`loop-ganondorf-mewtwo-285-01`); third escape base running.
- Captured `loop-ganondorf-mewtwo-285-01`: **matched_terminal**, 410 ticks, 4.75. Registered.
- **E18 final: 410** (16 h of loop, from nothing; the escape's third base 415, nothing sooner; deep passes kept 410).

### E19. Mario: E14's escape again, under the corrected rules (started 2026-12-13 15:35)
`course-48` (E14 at 633) with `escaped` cleared and its 749 escape set aside: no skipped base within 15%, one late
near miss, 9,8,7,6,3,4,5,0,1,2. 6 h.
- E19: the near miss's base 688 → 685 → 662 → 655 (9,8,7,4,6,3,5,0,1,2; 2.5 h). Refining the 655 made **614** (E14's
  best was 633). Refinement still running.
- **E19 ended at 613** (6 h): 614 → 613 by a pass. Order 9,8,7,4,3,6,5,0,1,2, the 598's. From nothing the new loop
  reaches the 598's order and stands 15 ticks behind it (the 598 came from 682 by deep passes). Deep passes next.
- **Mario from nothing, final: 613** (phase from the 613, 2.5 h: nothing sooner). E14 + E19: ~21 h of loop in all.

### E20. Ganondorf: E18 resumed for a phase from the 410 (started 2026-12-14 00:40)
- **E20: nothing under 410** (phase from the 410: 15 asks, stale; the loop ended). Ganondorf's floor is 410.

### E21. Pichu on Samus's from nothing, the current loop (started 2026-12-14 02:50)

`course-50-pichu-samus`: fresh vocabulary, no seed, E9's settings plus `--cycles`, the corrected escape, 16 h,
`--target 499`. Question: does the loop alone, from its own first round, get Pichu under the TAS as it got
Ganondorf to 410? (E9's 498 began from course-36's round 1, made by the older loop.)
- E21 round 1 (2.5 h): along themselves 633 (6,9,4,…), 650 (3,4,9,…), 640 (2,1,3,…); refined **590**. Weaker than
  E3's 541 and course-36's 528 from their first rounds.
- **E21 stopped at 590** (2026-12-14 07:30, 4.7 h; user asked to wrap up): descent-01 base 588, twelve asks with
  nothing sooner. From this round 1 the loop had not found its way down; one sample, against E9's 498 from
  course-36's stronger round 1 (528).

## Ganondorf on Mewtwo's with IBG (goal set 2026-12-14)

New goal: beat RTA 5.99 (≤484) and TAS 4.62 (≤402) on Ganondorf/Mewtwo **with IBG on**. Case
`ganondorf-on-mewtwo-ibg-cal-01` (calibrated 2026-12-14, two boots agree, `matched_interval` 240).

### IBG on this course (diagnostic, 2026-12-14)

The standard 410's pads replayed from the IBG origin (`scratch/rp/hits.py`, diagnostic only): the standard run is hit by
the course's lines three times (160, 268, ~360; 10% each), each a throw it rides. Under IBG the same pads take a fourth
hit at 211, inside what was the standard run's intangibility, and fail at 387. Without the intangibility grant the
lines hit again as soon as the surface cooldown allows: every touch is a throw, wanted or not. Standard routes cannot
seed the IBG loop anyway (one case per folder).

### E22. Ganondorf on Mewtwo's (IBG) from nothing, E18's recipe (started 2026-12-14 08:40)

`course-51-ganondorf-mewtwo-ibg`: fresh vocabulary, no seed, E18's settings unchanged (`--cycles`, the descent with
ways, `--both`, `--suffixes`, the corrected escape), `--target 402`, 16 h, alone, 26 G cap. Question: does the
recipe transfer to the IBG course unchanged, and where does it stall?
- E22 cycles: all five moving targets found (799 ticks, 177 s). Round 1 (2.2 h): along themselves 682 (7,0,8,9,2,…),
  **520** (3,5,6,4,1,7,0,8,2,9, broken 3,6,4,5,0,1,7,8,9,2), 680 (8,9,2,…). E18's first round at the same point: 543.
- E22 descent-01 (2.5 h): base 499 → 482 (3,6,4,0,5,1,7,8,9,2) → 451 (3,6,4,0,7,1,5,8,9,2) → **441**
  (3,6,4,0,7,1,8,5,9,2); refined **424** (299 frames, 4.99), 5.5 h in. Captured `loop-ganondorf-mewtwo-ibg-299-01`:
  **matched_terminal**, registered. **RTA beaten with IBG.** TAS needs ≤401. Phase 2 running. (`--target 402` is one
  tick loose, see mistakes: resume with 401 if the loop stops there.)
- E22 phase 2 (descent-04, from the 424): guide-only base **420** → 415 (3,6,4,0,1,7,5,…) → 412 (3,6,4,1,0,7,5,8,9,2) →
  411 → 403 (…,8,5,2,9) → **400** (3,6,4,1,0,7,8,5,9,2; 275 frames, **4.58**), 7.6 h from nothing. Captured
  `loop-ganondorf-mewtwo-ibg-275-01`: **matched_terminal**, 400 ticks, 4.58. Registered. **RTA 5.99 and TAS 4.62 both
  beaten with IBG**, unattended, no seed, E18's recipe unchanged. Breaks: 0@102, then 3,6,4,1 by 273, 0/7 area to
  8+5 at 360–366, 9@386, 2@399; three hits by the course's lines, as in the standard routes.
- What transferred: the whole loop (cycle survey, descent with ways and `--both`, later phases) ran on a new case with
  no change. IBG made the course easier for this family, not harder: E18's standard loop needed 16 h for 410, the IBG
  loop 7.6 h for 400, from a better round 1 (520 against 543). One sample each; seeds differ by mode.
- E22 refining the 400 gave **393** (268 frames, **4.46**; broken 3,4,6,1,7,0,5,8,9,2); the loop stopped at its target
  after 9 h (25 G peak, no `room` events). Captured `loop-ganondorf-mewtwo-ibg-268-01`: **matched_terminal**, 393 ticks,
  4.46. Registered. **E22 final: 393**, 16 cs under the TAS.

### E23. Ganondorf on Mewtwo's (IBG), exportable, from nothing (started 2026-12-14 ~18:10)

Item 1 of the user's choice after the export failure: `--exportable` (searches, passes and trims keep the pads before
tick 85 neutral; the account refuses routes with inputs there). `course-52-ganondorf-mewtwo-ibg`: E22's settings, no
seed, a copy of E22's learned vocabulary (the system's own; no routes or orders), **no `--target`** so it keeps
refining past the TAS (the user expects frames left), 16 h, 28 G cap (E22 peaked at 25 G). Child searches checked to
carry `BTT_EXPORTABLE`. Question: does the neutral countdown cost time, and how far below 393 does the loop go?
Side note: `test_frame_beam.py` fails before and after this change (`args.plan` missing from its fixture); not fixed here.
- **E23 stopped** (2026-12-14 ~19:00, inside round 1, nothing kept): the user chose to carry pre-run inputs in Lua
  playback (a `pre` field in the table, read backwards from run start) over keeping searches off the countdown, since
  a buffered first input matters on some courses (Ice Climbers'). `--exportable` reverted.

### E22b. E22's folder resumed for more frames (started 2026-12-14 ~19:05)

`course-51` (best 393, two phases done, no escape yet), same settings, no `--target`, 12 h, 28 G cap. Branch rebased
onto `research/target-test` (one viewer commit) first.
- Lua pre-run support landed on `research/target-test` (`pre` field, vendored runner patch, export and `/convert`);
  the 393 exports and verifies through the service (`pre` = tick 84's stick). From now on register **pared** routes
  (the loop's `pared.json`): the 400 and 424 were registered unpared and their tables carry 83–84 `pre` frames of
  inputs that do nothing (user agreed 2026-12-14). Viewer redeployed from the main checkout, no extra scans.
- E22b phase 3 (descent-05, base 393 = the 393's own order): asks answered, nothing sooner (two at 393 and 397), stale
  after 1.7 h. The loop moved on to descent-06 (escape).
- E22b escape base 1 (descent-06): 3,6,7,4,0,1,5,8,9,2, guide-only base 395; asks to 395/397, nothing under 393
  (1.7 h). Second escape base next (descent-07).
- E22b escape base 2 (descent-07): the standard family 0,7,1,6,4,3,5,8,9,2 at 428 → 421; refined to 414
  (0,7,4,6,1,3,5,8,9,2). Under IBG it stays ~20 ticks behind the 3,6,4,… family. Third escape base running (6.7 h in).
- E22b escape base 3 (descent-08): 3,4,6,1,0,7,… 407 → 404, nothing under 393. Deep passes (rounds 5–6) kept 393.
  **E22b final: 393** (8 h; ended by `--idle`). The recipe's floor on this course with IBG is 393.

### Manual refinement of the 393 (agent-steered, 2026-12-15)

At the user's request, a hand-steered refinement of the IBG 393: `frame_beam.py` driven from chosen prefixes,
with hand-enumerated openings and a shield drop the vocabulary cannot make. 393 → 379 → 375 → **373** (248 frames,
**4.13**), captured `manual-ganondorf-mewtwo-ibg-248-01`: **matched_terminal**, 373 ticks. Breaks 3@102, 6@201,
4@211, 1@263, 0+7@289, 8@339, 5@341, 9@358, 2@372. Registered as `agent-steered` (with the 254 and 250 steps):
diagnosis, not a loop result, and never a seed or way for unattended searches. No search code was changed.

What it suggests for the system, as directions to explore:
[manual-refinement-proposals.md](manual-refinement-proposals.md) (ways anchoring passes, stretches from off-route
states with a pass back from earlier, a technique audit of the vocabulary, many starts over bigger beams, exhaustive
short windows, wasted-tick reports, kept-route breaks in the log).

## Mario on Marth's with IBG, second push (goal set 2026-12-15)

Goal: beat RTA 7.78 (≤591 ticks) and TAS 7.60 (≤580) with IBG on. Best: the loop's **598** (7.88,
`beam-mario-marth-ibg-473-01`, 9,8,7,4,3,6,5,0,1,2). From nothing the current loop reaches 613 (E14 + E19). Bars checked
with `RouteResult.centiseconds`' formula against the registered claim (473 frames = 788): 466 frames = 7.77, 467 = 7.78, 455 = 7.58, 456 = 7.60.

### Where the 598 is held (diagnostic, 2026-12-15)

Breaks 9@171, 8@223, 7@297, 4@366, 3@417, 6@420, 5@467, 0@511, 1+2@597. Every E13 stretch screen met it at
5@467 and 1+2@597, even from leads of 11–27 ticks at 6, 3 and 4 (`polish-mario-598`). Both follow a flipper hit
(434 at (−58, 91) carries Mario 21 units right onto the block he jumps to 5 from; 574 at (−94, −63) before the up
special that takes 1+2).
- Ways ablation (proposal 1) from the route's own 6@420 to target 5: with ways **467**, without 477 (arrives able
  to act at 492, the route at 481). The route's way on this leg is the best known; the ways do not anchor it.

### E24. Start-pool refinement (`native/pool.py`, proposals 2 and 4; started 2026-12-15)

For each count k of targets: a pool search from two breaks before (`--until k --until-more 25`) writes the states
through the k-th target by where and with what they can next act; the soonest-acting six are each screened to
two targets further and judged there against the route; the best two are carried to the end; a gain is passed
along again from three breaks earlier with the old route as a way. Frozen course-44 vocabulary and tables, ways
484/527 and the best. A pool search at arena 30, beam 1500 peaked at 8 G.

### Why the system never asks the user's line (diagnostic, 2026-12-15)

The user: from 7, a fireball toward 0 and a down air through 5 (5 then 0), one up air for 6 then 3, then 4, then
over the top of the left side down to 2 and 1, against the 598's way back down the middle. As an order:
9,8,7,5,0,6,3,4,2,1. A diagnostic only: never a seed, way or constraint of a loop.
- **The descent's queues rank it nowhere.** From 9,8,7,4,3,6,5,0,1,2 it is the run 4,3,6,5,0 turned about (0/5
  and 2/1 fall either way in band 2). `turned` asks only runs that save ≥20 units of climbing: by its measure the
  line climbs 276 units against 181, and the queue offers nothing at all for the 598. It is no single move
  (fewest-disturbed), and not passed by. The line pays for its climb at the end: 2 and 1 by a fall over the left
  side instead of the 598's 86-tick walk and flipper bounce from 0. No queue prices what an order does to the last
  leg.
- Misread first (see mistakes): 9,8,7,3,6,5,0,4,2,1 is rank 73 of 200 among single moves; never reached either.
- The user's detail: 4 falls to a fireball thrown from far left that bounces under the flipper, so 6+3 (one up
  air), 4 and the way to 2+1 are all on the move left. The vocabulary's shot survey already knows such places
  for 4: (−112, 112), 59 ticks of flight, and (−64, 92), 26.
- **The beam finds the shape when asked.** First search of 9,8,7,5,0,6,3,4,2,1 from the 598's 7@297 (beam 1500,
  frozen course-44 vocabulary, ways 598/484/527, no `room` events): **620** (`scratch/m24/d-v297.json`). 6@492 and
  3@499 by one up air, the flipper throws Mario left to (−97, 90), a fireball from there breaks 4 at 598 while he
  falls to 2@605 and 1@619. Its main loss: 5 broken at 354 and then the fireball at 0 thrown and waited on (0@424,
  33 ticks held), where the user's line throws first and dairs 5 while it flies. First searches come down by
  100+ ticks on refinement (the 598's order: 851 first), so this order is a live candidate the loop never asked.
- Order model (frame_orders `Costs`, fed the five registered routes): base 588 by `ticks`, 528 by `chain`; the line
  596 and 602. It prices 4→2 at 99 ticks: a shot fired on the way, with the fighter going on, is not a pair.
- Passes along the user line's route (from 297, ways 598/484, no `room` events): 620 → **607** → **605** (4@512,
  2+1 by 604). Still 7 behind the 598, closing slowly. The loss stays at 5/0: 5 by down air at 346, then the
  fireball to 0 thrown and waited on (0@411). Asked 0 before 5, a first search has both down by 382 (throw first)
  but can act only at 427 with both jumps spent; carried on, 6 came at 538 against 485. Stopped.
- Running: `pool.py` on the 605 (diagnostic family, `scratch/m24/pool-v`) from the pool through 5.
- `pool.py` on the 605, pool through 5: 21 arrivals; screens to 6 at 532 and 547 against the route's 467
  (others unfinished at stop). Stopped: these restarts are all the wrong kind (5 first).
- The user's detail of 7, 0, 5: after 7 Mario lands on the floor below, dash jumps left, double jumps and throws
  the fireball left toward 0, then down airs 5 through the floor while it flies; 0 breaks after. Walked, the 0-first
  search from 7@297 made a weaker version: the 598's 7 is an up air from below with both jumps spent, so Mario falls
  past the floor firing, takes 5 by down special from underneath (378) and 0 by the fireball (382), low with no
  jumps. **A search begun after 7 cannot land and dash jump: the way 7 is broken is fixed by then.** Searching
  0-first from 8@223 (`d-x223`, arrivals through 5).
- 0-first from 8@223 (ways as before): 7 the 598's way again (up air, both jumps spent), fireball from (25, 76) at
  329 (a place the shot table lacks for 0: its places span x −48 to 8), 5 by down special from under the floor,
  both down by 385, soonest able to act 394 on the low floor (15, −20). From 7@297 with **no ways**: the same
  (382; soonest acts 430; the one on the floor above 5 got there by down special, acts 432). The ways do not
  cause it. Probe running: a floor waypoint (y 50, x 40–90) after 7 (`--floor`), the rest left to the beam.
- Waypoint probes (diagnostic `--floor`, no ways): requiring the y 50 floor after 7, Mario lands at (40, 50) by 335,
  jumps from a standstill, fires at once and drifts left too slowly to reach the floor above 5 (ends x 10); passes
  x 18 at y 40 and takes both from below (400; acts 409). Requiring the floor above 5 too: on it by **361**, 5 at
  386, then the fireball, 0 at 430. The landing is in reach; the beam does not fire on the way to it.
- Reading: 5 sits under that floor, and the guide prices the way to it round the floor's end, so a state coming
  down onto the floor looks off course: every unconstrained probe steered past x 10 and fell below. `frame_beam
  --hits` (off by default; never used by the loop) counts a target in reach from where a known route stood to
  break it (the 598: 5 from (−8, 37), above the floor). Probe running: 0-first from 297 with `--hits 1`.
- `--hits 1` from 297: identical arrivals (382; acts 427–458). Not the guide's price of 5, from this state.
- **Where the user's line is lost, so far:** (1) no queue asks the order; (2) an ask is judged as a first search
  against the refined base; (3) inside the order, the beam does not fire at 0 on the way to the floor above 5 and
  down air 5 on landing. Each piece is in reach alone (the throw, the landing by 361 with waypoints, the 598's own
  down air through that floor); the combination needs a shot fired at a target the state is not yet making for
  (the floor landing first), and a landing that keeps the jumps for the climb to 6.
- Scripted enumeration of the macro from 297 (`scratch/m24/enum705.py`, 45,360 phase-length candidates through the
  arena in about a minute): none has 0 and 5 down by 417. Walked: holding right, Mario passes the y 50 floor's edge
  at x 39 and falls to y −20. The 598's way into 7 excludes the user's landing; 7 has to be broken from that floor.
  Probe running from 8@223 with the waypoints (no ways).
- From 262 (`scratch/m24/enum262.py`): stage A (32,832 candidates) has 7 broken at 298 and Mario able to act on
  the y 50 floor at 331, anywhere from x 40 to 78. Stage B (dash, jump, double jump, fireball, down air; about
  2,000 per landing, 11 landings): none breaks 0 and 5. Walked: the aerial fireball holds Mario ~40 ticks (motion
  344, 350→391; the fireball appears at 362) and he cannot down air until it ends or he lands; a 6-tick dash
  barely moves him. He comes down past y 40 at x 20, right of the floor above 5 (x ≤ 10). Fireball timing is
  capture-backed (the 598's fireballs matched in Dolphin). Asked the user how the line spends the fireball's lag.
- Bug in that enumeration: every down air was pressed 0–27 ticks after the fireball, inside its lag. Pressed 36–62
  after (the user: "lag fits the fall"): from the landing at (56, 50), dash, jump, double jump, fireball, down air
  through the floor: **5@406, 0@421**, Mario on the floor above 5 at (−9.5, 40) with jumps back, able to act about
  418. The 605 stands on the same floor about 417 the other way (5 by down air at 346, fireball at 0, 0@411). In
  our simulator the two are level there.
- The 605's end, walked: 6@483 and 3@490 by one up air; flipper hit 500, landing (−98, 90) at 520; jump and
  fireball at 528, 4 at 589 (the fireball under the flipper); lag to ~570 while falling; 2@596, 1@604.
- Shot survey into a copy of course-44's vocabulary (`tour/mario-marth-ibg-surveyed.pkl`, 6.5 min at arena 30):
  1,439 places (4: 248, 0: 207, 5: 23), commit held 43 / lead 13. The order model with it prices the user's order
  497 against the base 588 (rank 99 of 1,703 by `ticks`); its top picks are still ~390, far below anything
  searched. First search of the user's order with it: **620** again (0@382, 4@525 vs 533). The survey alone does
  not make the line.

### E25. Mario from the 598 with the surveyed vocabulary (started 2026-12-16 00:15)

`course-53-mario-marth-ibg`: E7's recipe (seed 598) with `mario-marth-ibg-surveyed.pkl`, `--descend-suffixes`, `--tries 3`
and the model's rounds allowed after the descents (no `--after-descent 0`). Question: with fireballs priced at their
cost, do the model's rounds and descents find what E7 and E13 could not? 18 h, `--target 580`, 28 G cap.
- E25 round 1 (1 h 39 min, 16.9 G peak, no `room` events): the model's three tries (2,1,5,0,4,6,3,…, 2,1,0,5,4,3,6,…,
  2,1,0,5,4,6,3,…) all given up; 598 kept. Descent from the 598 running.
- E25 descent-01 (from the 598, 2.5 h): base 1.2 h, five asks in 1.3 h (11–57 min each), none sooner; nearest
  3/6 swapped (6@410 vs 409, then 8 behind at 5). The same first asks as E7's; the survey changed nothing there.
  Round 2 running (pair surveys, then the model's picks).
- E25 round 2: the model's picks 635, 618, 628 and three 2,1,0,… orders given up; its pair surveys hoped 15–33 ticks
  for pairs that took 55–103. **E25 stopped** at the start of round 3 (5 h 50 min, 598 unchanged): `--hope` picks are
  waste on this course, and the survey's value on the 598 itself is untested.
- Pass along the 598 with the surveyed vocabulary (whole, from 0; ways 598/484; beam 1500): running (`p-sv598`).
- Surveyed pass along the 598: **598**, every stage as before (5@467, 1+2@597; no `room` events). Pricing fireballs
  right does not move this family; its two convergences are its floors. To beat it takes another family.
- Running: `pool.py` on the user-line 605 (diagnostic) from count 5 with the surveyed vocabulary (`pool-sv`): can the
  system's own refinement close the line's gap once the order is given?
- `pool-sv` (1.55 h): **605**, nothing kept. Screens at count 6 reached the eighth target (4) 45–66 ticks before the
  route by hitting it directly from the platform at y 70 or the block at y 90; carried on, those ended 606–619 (1+2 at
  600–632): the screen's measure, two targets on, rewards a 4 that leaves Mario far from 1 and 2. Carries start from
  the arrival with the route as their only way, not the screen that earned them (06-03 had 4@523, its carry 4@571).
- The pool cannot refine the 605's own end. At count 8 its search stops 25 ticks after the first state through 4
  (515); the 605's fireball breaks 4 at 589, outside the window, so every arrival is a direct hit.
- The 605's end, walked: one up air takes 6@483 and 3@490; with its hitlag it holds Mario until about 514. The 605
  fast-falls into the flipper (500), which knocks him left at ~2 units a tick onto the pillar's top (−100..−90, y 90)
  at 517; a short hop at 522, a fireball at 526 (half forward), and the fall at 2.3 a tick to 2@596, 1@604. The flipper
  hit's smash DI on 501 and 502 (six units each) and DI on 502 move Mario's height at 522 from 80 to 105.
- Enumeration from 500 (DI at 501/502 × hold × fireball or hop-and-fireball at 514–545, 10,368 runs): 294 break 4,
  the best at 600 and none ahead of the 605 at 560. On this shape the 605's end is the floor; under 591 needs the
  6+3 climb (417→490) or what comes before it.
- Wide beam over the 605's end (from 470, beam 4000, the 605 as way; 20 min, 12.9 G peak): **604** (6@484, 3@491,
  4@588, 2@595, 1@603), the same shape a tick sooner. With the shot survey, a 4,000-state beam and the order given,
  the user line is ~604 in our simulator: 13 over the RTA bar, 6 behind the 598. Asking the system for this order
  (gap 1 of "where the line is lost") would not by itself beat the 598.

### E26. Pool along the 598 with the surveyed vocabulary (started 2026-12-16 09:01)

`tour/pool-mario-598-sv.sh`: `pool.py` from count 3, two sweeps, 12 h, carries riding their screens (2a7293ce0),
fireballs priced (`mario-marth-ibg-surveyed.orig.pkl`, copied), ways 484/527. Never run whole before (only a test).
Question: do screened starting states at each count find what one pass (598) and E13's stretches could not?
- E26 **stopped** after its first count (40 min, 19.6 G peak, no `room` events) for the user's TAS diagnostic below.

### The user's 7.57 TAS as a diagnostic (2026-12-16)

The user supplied a Lua table of the line (7.57, 454 frames, 579 ticks; codes: boot, unlock, force character/stage,
UCF 0.73; "quickly put together", no flipper damage boosts). Kept in `scratch/m24` (`user-757.lua`, `lua2route.py`);
**diagnostic only**: never a seed, a way, a constraint or a registered loop result.
- Native replay on the IBG case: **completes in 579** (UCF not needed). Breaks against our best of its order:

  | | 9 | 8 | 7 | 5 | 0 | 6 | 3 | 4 | 2 | 1 |
  |---|---|---|---|---|---|---|---|---|---|---|
  | TAS 579 | 177 | 213 | 297 | 383 | 396 | 453 | 462 | 551 | 565 | 578 |
  | ours 605 | 171 | 223 | 297 | 346 | 417 | 483 | 490 | 589 | 596 | 604 |

  The gain is all between 7 and 6 (156 ticks against 186); 6 to the end is level (125 against 121). The TAS hits 7
  from a jump off the y 50 floor and **lands back on it at 318**, back-jumps, fires at 0 (331), down airs 5 (374 →
  383) and lands on the floor above 5 at 386; 0 falls to the fireball at 396.
- Expressiveness: rounded to `frame_beam`'s pads it fails (9, 7, 5, 0, 1 lost). Two causes. (a) Two instant double
  jumps press Y the tick after X held through the squat (243, 273); as X the press is lost and 7, 5 and 0 go. X let go
  on the squat's last tick and pressed on the next is in our pads and **replays to 579 exactly**. (b) The TAS holds
  207 (0.9875 of full); every stick rounded to ours loses 9 and 1 (the long fireball and the last down air): precision,
  not a missing technique. **Our pads can make this line; the search does not find it.**
- Stretch diagnostics (`stretch.sh`: from the TAS's state, its inputs cut there, its order, no ways, surveyed
  vocabulary, beam 1500 unless said):
  - From 262 (on the y 50 floor under 7) to 5+0: 7@298, **5 and 0 both at 384** (TAS 396). The 7 → 0 → 5 macro is
    found, and bettered, from the right state.
  - From 213 (8 just down) to 7: **7@347**, one cycle of 7 (period 50) after the TAS's 297. Beam 4000 from 213: 7@300;
    beam 1500 from the TAS's landing on y 20 (235): 7@300. The TAS's way: back air lands on y 20 at 235, squat, the
    first air tick already the double jump (X let go on the squat's last tick), up through the y 50 platform onto it
    at 263, jump and double jump, up air 7@297, and down again onto y 50 at 318. The 1500 beam kept the back air
    drifting, wavedashed onto y 50 at 281 and waited a cycle.
  - Our 605 breaks 7 from nearly the TAS's place ((48, 84) against (54, 83)) but drifts left off the floor's edge
    toward 5; the TAS lands on the floor and back-jumps. 
  - From 396 (0 down, on the floor above 5) to 6+3: 6@453, **3@461** (TAS 462). From 462 to the end: **577** (TAS 578).
  - Per stretch from the TAS's handoff states the beam matches or beats it everywhere (chained, about 575).
  - Whole: from 262 to the end **612**; from the countdown with the order alone (beam 4000) **609** (9@169, 8@213,
    7@300 in the TAS's window, 5@360, 0@430, 4@476, 6@500, 3@505, 2@602, 1@608).
  - The loss is at handoffs. From 262 the first state through 5+0 (384) took 5 by down special from under the floor,
    jumps spent (x 12–15, y −4 to 10); the TAS's down air ends standing on that floor at 387 with its jumps. The kept
    route went another way (0@429). The search keeps what is first through a stage over what is placed for the next.
- `pool.py` on the from-countdown 609 (`pool-z`, from 11:29): its first count kept **603** (8@210, 7@297, 5@352, 0@425,
  …, 1+2@602), the same family; still running.
- From 262 with every state through 5+0 kept (`--until-more 30`, 8 workers): **two arrivals, both down special from
  under the floor** (388–389, acting 428 and 461 on y −20). No state standing on the floor above 5: the TAS's way
  (fire at 0, land on the floor, down air 5 through it) is not held anywhere in the beam.
- Cause found: the vocabulary's `strikes` (frame_beam's places a move breaks a target from, "through a floor or a
  wall or not") are **empty for every fighter**; nothing writes them. `window_survey.py` surveys attacks for moving
  targets only. So the guide prices 5 round the floor's end and the floor over it looks far.
- New `native/strike_survey.py` (window_survey's pattern for targets that stand still: fighter placed within 40 of
  each target, moving each way, each aerial and special but the neutral one pressed, 40 ticks followed). Mario on
  Marth's: 2,023 places in 37 s at 12 workers; 5 from on its floor at (−16..8, 48) in 13 ticks (the down air through
  it). Diagnostic copy `scratch/m24/voc-strikes.pkl`; not in the loop.
- `pool-z` back pass: **600** (5@346, 0@422, 4@470, 6@493, 3@499, 1+2@599), same family; on to count 4.
- From 262 with strikes (`--until-more 30`): **5@381, 0@386** (TAS 383/396); arrivals 386–413, one on the floor above
  5 (6, 40) but by down special, acting 434 (the TAS's down air acts ~397). Walked: after 7 it fires at 0 while
  falling, passes right of the floor's edge (x 14–20; the floor ends at 10) and rises through 5 with the down
  special. It never lands on the y 50 floor after 7. Strikes moved the arrival onto the floor; they do not make
  the TAS's way.
- Second flaw, general: the guide prices a fall by straight distance, but a fighter with no jumps drifts ~0.86 a
  tick across while falling 2.3: from 7's break (≈(40, 80), jumps spent) the top of the floor over 5 is out of
  reach, and only a landing (jumps back) reaches it. To the guide the TAS's landing under 7 is a detour with no
  payoff. Design question to the user: a reach cone (drift against fall, by jumps left) in the guide's pricing.
- Built `frame_beam --drift` (837fddd2a, off by default): a fighter in the air with its jumps spent is priced by
  where its fall can take it (`geometry.Field.fallen`: within air speed / fall speed across per unit down, to a
  place the target breaks from or a floor, then from the floor with its climb back). Mario: ratio 0.59. Priced
  toward 5: after 7 (jumps spent) 52 by the fall against 57 by the climbing field; the down special breaks 5 from
  beside its floor ((18, 30), 7 ticks), and the fall reaches there. The fall pricing is sound but not the lever here.
- The TAS's landing under 7 pays at 6, not at 5 or 0: band 2 judges by the next two targets. From 262 to 6+3 with
  strikes and `--drift`: band 2 **6@487, 3@495**; band 3 **6@481, 3@488** (TAS 453/462). Better, still 26 behind;
  neither holds the TAS's way into 5. Bisecting from the TAS's 318 (landed under 7) and 331 (fireball pressed).
- `test_frame_beam`'s sideways check had failed since `--plan` (226de2f95): its namespace lacked the field. Fixed;
  the suite passes.- Bisect (strikes, `--drift`, band 2, to 5+0): from the TAS's 331 (fireball at 0 pressed) the TAS-like arrival is
  held (standing on the floor over 5 at (−11, 40), acting 397); from 318 (landed under 7) it is not (5+0 by 387,
  from below or beside). The way is lost in the 13 ticks of the back-jump and the fireball. The shot table has the
  TAS's firing places for 0 ((24, 76), (20, 80), ~53 ticks); the beam rates the down special's way 9 ticks better
  through 5+0, which it is. The TAS's way pays at 6.
- Band 3 from 318: **6@469, 3@477** (TAS 453/462), still the down-special family (5@379, 0@387). Reading `chain()`:
  past the first target each leg is priced from the target's own place (5's centre, under its floor), so breaking 5
  from above standing with jumps and from below helpless cost the same to 6. The side-of-target correction
  (`side()`) runs only with `--through-depth` > 2 (default 2). Testing band 3 with `--through-depth 3` from 318.

- Band 3 with `--through-depth 3` from 318: **6@479, 3@485** (5@382, 0@395): worse than depth 2. `side()` moves the
  first target's place toward where the state is now, not where it will break it from; it is not the lever.
- `pool-z` (order only, from the countdown; `--steer --lift`, surveyed vocabulary: no strikes, no `--drift`) refined to **594** (9@169 8@210 7@297 5@346 0@426
  4@464 6@488 3@493 1+2@593): a diagnostic (the TAS's order given), not a system result; still running.
- Reading `chain()` again: for a state whose target is still to break, the leg to the next is priced from where the
  state is (`after(end, next)`), and the move that breaks the target is not seen at all. A down special that takes 5
  from beside its floor holds Mario ~40 ticks more than a down air through the floor (L-cancelled, 15 ticks after the
  break), and the two states price alike until both have broken 5; by then only the first is kept.
- Built `--outcomes` (off by default). `strike_survey` also records where each press leaves the fighter when it can
  act again (followed as settle follows: stick let go or to a side, shield on alternate ticks): Mario/Marth 2,200
  places, 64,018 outcomes, 250 s at 12 workers. Down air from the floor over 5: break 13, acting 28, standing at y 40
  (TAS 383 → ~397). `geometry.Field.via` floods from every break place at its whole cost (break, then the way out,
  then the guide to the next target) and labels each cell with the cheapest seed's part after the break; `chain()`
  prices the leg after a state's unbroken target by that label. Testing band 3, `--through-depth 3`, `--drift` from
  the TAS's 318 and 262.
- `--outcomes` first try (merit to the target, then the cheapest way's part after its break), from 318: **6@487,
  3@495**; from 262: 6@493, 3@500. Worse. Walked 318's: fireball pressed at 327 from a short hop on the right floor,
  drifting left through it; acting again ~370 at (14, 27), under and right of the y 40 floor's edge; up special 5@381,
  acting ~411. The label (the down air's way out) went to both families, and each kept its own approach: the up
  special's state was priced at its 3-tick approach plus the down air's 15-tick way out, a way no move has.
  **Mistake: priced the approach and the way out from different ways.** Fixed: the leg is the via field's whole cost
  (approach, break, way out, guide to the next), per target gone on to. Rerunning both.
- `--outcomes` (one way's whole cost), band 3, `--through-depth 3`, `--drift`: from the TAS's 318, **5@395, 6@465,
  3@473** (band 3 without: 469/477; TAS 383/453/462). Walked: **the TAS's family** (lands on the floor over 5 at 364,
  jumps, down air 5 through it, lands, on to 6). The rest is local: the TAS fires from a full jump and goes straight
  into the down air (5@383); the search fires from a short hop, lands, jumps again. After 5 the TAS climbs onto 6's
  floor and up-airs 6 and 3; the search takes 6 by the down special.
- From 262: 6@499, 3@506 (worse than band 3's 481/488). Walked: up air at 7 with both jumps spent (~300), fireball at
  333 falling past the floor's edge, down special 5 from below. Lost at 7: a moving target has no outcomes, so how 7
  is broken is not priced by what it leaves. Extending: `window_survey` follows each press to acting
  (`strike_survey.following`/`keep`) and keeps outcomes by phase; `onward()` takes the soonest phase's whole cost,
  its lateness as `windowed()` reckons it.
- Surprise: the vocabulary's window places (~300 a phase) are from a survey at `--grain 4`; the default is 8 (~55).
  The old and new code agree at 8 (504 / 567 places for 7). Rerunning at 4.
- Window survey with outcomes at grain 4: 7 2,724 places, 8 2,594 (1,222 s at 26 workers). From 262 (`voc-cycled`,
  band 3, depth 3, `--drift --outcomes`): **7@297 (TAS 297), 5@380, 0@387, 6@468, 3@476** (band 3 without outcomes
  481/488; outcomes for standing targets only 499/506; TAS 453/462). Walked: lands under 7 (~316) as the TAS does,
  jumps and fires at ~319, but drifts left slowly at first (stick neutral 321–327, ~−0.1/tick), passes the floor's
  edge at x ~15, up special 5 from beside it (acting ~411). The TAS jumps with the stick left and fires later
  (−1.0/tick), and lands on the floor. The family is held to the fireball; what is left is local.
- Running: from the countdown with the order only, beam 4000, band 3, depth 3, `--drift --outcomes`, `voc-cycled`
  (`tas-zc`; the same setting's band 2 without outcomes gave 609).
- `pool-z` ended (8 h): **594** (9@169 8@210 7@297 5@346 0@426 4@464 6@488 3@493 1+2@593), a diagnostic (the TAS's order given),
  3 over RTA's bar. Pared (285 → 199 changes) and captured: `beam-mario-marth-ibg-469-01`, **matched_terminal**, 469 frames (7.82). Not registered: a run found from the given order is not the system's.
- From the countdown, order only, beam 4000, band 3, depth 3, `--drift --outcomes` (`tas-zc`): out of time (150 min)
  at 9 targets: **9@169 8@203 7@299 5@400 0@412 4@441 3@490 6@499 2@579**, 1 left (TAS 2@565, 1@578). 8 is 10
  ahead of the TAS; 5 is 17 behind it. 12 G peak with 7.4 G swapped: **band 3 at beam 4000 needs more than 12 G;
  give it 16 G.** Finishing from its 490 (`tas-zc-end`, 60 min) to have a whole route for pool.
- `tas-zc` finished from its own 490 (beam 4000, band 3): **607** (…6@499, 1+2@606); worse than the 598. Diagnostic.
- Loop wiring: `frame_course --strikes --drift --outcomes --through-depth N --cycle-grain G` (strike survey, and the
  window survey run again where the vocabulary's windows have no outcomes). E27 script ready
  (`tour/course-54-mario-marth-ibg.sh`: E25's recipe from the 598, no `--hope`, the new options). Checking band 2
  with depth 3 from 262 first (the loop's band; outcomes were tested only at band 3).
- Band 2, depth 3, `--drift --outcomes` from 262: **5@368, 6@472, 3@478** (band 3: 468/476; band 2 without outcomes:
  487/495). Band 2 keeps most of the gain; the loop stays at band 2.

### E27. Mario from the 598 with outcomes pricing (started 2026-12-16 20:24)

`course-54-mario-marth-ibg`: E25's recipe (seed 598) without `--hope`, plus `--strikes --drift --outcomes
--through-depth 3 --cycle-grain 4`, vocabulary a fresh copy of `mario-marth-ibg-surveyed.pkl` (the loop surveys strikes
and phase outcomes itself). 18 h, `--target 580`, 28 G cap. No order or line given. Question: with each break priced
by what it leaves, do the loop's rounds and descents leave the 598's family?
- E27 round 1 (1 h 20 min, peak 22.7 G): the model's three tries (2,1,5,0,4,6,3,7,8,9; 2,1,0,5,4,6,3,7,8,9;
  2,1,0,5,4,6,3,7,9,8) all given up, as in E25; 598 kept.
- E27 descent-01 (2.5 h): base 598 again; nine asks, none sooner (E25: five). Nearest: 9,8,7,3,4,6,5,0,1,2 had 5 at
  389 against 398, then 6 at 413 against 409; 8,9,7,… had its first target at 132 against 167, then 204 against
  200. Leads at one target lost by the next, as before. Round 2 running.
- E27 round 2: the model's pair picks 634 (9,8,7,0,4,3,6,5,1,2) and 629 (9,8,7,4,3,6,0,5,1,2), and two 2,1,0,5,…
  orders given up. **E27 stopped** at 6 h 17 min in round 2 (598 unchanged), as E25 was: outcomes pricing does not
  move the descents or the model's picks off the 598's family. Stopped mid-round deliberately: no resume planned.
- Given the TAS's order, almost all of the search's loss is in 262 → 396 (7, 5, 0): from TAS states, 262 → 6+3 is
  16 behind, 396 → 6+3 and 462 → end are level. Read `chain()` for the fireball at 0: a state that has not yet
  fired owes the leg 0 → 6 priced from 0's own place (across the course, where Mario never goes); one that has fired
  has 0 promised and skips it. So firing at once is always ahead: the search fires from a short hop and the TAS's
  full jump left first is cut. Next: cost-to-go fields chained along the order's remaining targets (each target's
  break places as seeds, a projectile target's firing places among them, out-place to the next field).
- Built `--chained` (8fe89a8f0): the order's next standing targets as one cost-to-go (`Beam.togo`): each target's
  break places seed a field whose cost carries into the next target's field from where the break leaves the fighter;
  a projectile target's firing places priced as max(flight, hold + the rest from the firing place). Band 2, depth 3,
  from 318: **6@483, 3@489** (control without it 491/500; band 3 with outcomes 465/473); from 262: 477/485 (without:
  472/478). Walked 318's: still fires at once (~324). The hold was priced as standing at the firing place; in fact
  Mario drifts ~30 units through it (onto the floor over 5, in the TAS), and a state that has fired is judged after
  its drift. Fixed: `shot_survey` follows each press to acting (`followed`; helpers `following`/`keep` moved into
  `shot_survey`), `vocabulary.shot_outcomes`; firing seeds from those. Mario/Marth: 27,346 outcomes, 399 s at 30
  workers. Fired from (24, 80): 0 breaks 66 ticks on; acting at 43 standing at (−4.7, 40), the TAS's way.
  Rerunning from 262 and 318.
- `--chained` with shot outcomes, band 2, depth 3: from 318 **5@383 (TAS 383), 0@394 (396), 6@480, 3@484**; from
  262 472/478 (same as `--outcomes` alone). Walked 318's: now jumps first and fires from the jump, as the TAS does,
  but jumps with the stick right (0xc5, at 325): −0.3/tick left against the TAS's −1.1 (X with the stick left at 324,
  then the fireball turned). Passes right of the floor's edge, up special 5 from beside (acting ~411). Checking
  whether the inputs are reachable: beam 4000, and the same without `--frozen` (the vocabulary may class the
  left-stick jump with another pad).
- From 318, `--chained` with shot outcomes: beam 4000 **478/482**; without `--frozen` **473/480** (TAS 453/462). Both
  still pass right of the floor's edge (4000: full jump and fireball from x 49, fast fall at 368 to (17, 57)) and take
  5 by the up special, acting ~411 against the TAS's ~399; 6 is lost there. Not width, not the vocabulary.
  The fields' approach is the guide's plain distance (a unit down costs 1): a state falling fast just right of the
  floor's edge is a few units from the down-air places over the floor, which it cannot drift to in time without its
  double jump. The approach needs the fighter's reach (air drift against fall) as `--drift` gives `toward()`.
- Where the system stands unaided: E25/E27's model never proposes the 9,8,7,5,0,… family (its picks are 2,1,…), and
  the descents from the 598 move one target at a time; the user's order is a block move of 5,0 and a reversal from
  it. The beam pricing above improves the stretch once the order is given; it does not change which orders are tried.
- Regression check (approved), Mario/Link (best 384 frames, 509 ticks, order 3,9,7,2,1,6,4,8,0,5): vocabulary
  `mario-link-37.pkl` with shots (2,276 places, outcomes), strikes (2,752 places, 78,192 outcomes); no moving
  targets. A/B from the countdown given that order, beam 1500, band 2, 90 min: A plain, B `--drift --outcomes
  --through-depth 3 --chained`. Running.
- Mario/Link A/B: **A 558, B 525** (stages A 4@180 5@259 … 10@473; B 4@184 5@267 … 9@414 10@440). The options help on
  a course they were not built on; no regression. (The best, 509, came from the loop's refinement.)
- Same check on Mario/Yoshi (best 435 frames, 560 ticks; order 3,4,9,1,6,2,5,7,8,0; moving targets): running.
- Mario/Yoshi A/B: **A 574** (2@183 … 10@489); **B stuck at stage 1** (400 ticks under the cup at (−78, 85), no
  route). Cause: `--drift`'s `dropped()` with no jumps off walls (see mistakes). Fixed: where jumps off walls remain,
  the climbing field's figure if less. Rerunning B fixed and B without `--drift`.
- Mario/Yoshi B with the wall fix: **669** (4 at 292 against A's 183); B without `--drift`: stuck at stage 1 as
  before. So `--outcomes`/`--chained` strand it too: their fields are plain distance, which knows no climb, and they
  replaced the merit, which does (the climbing field). Under the cup the target is "a climb away" to them. Fix: add
  the climbing guide's shortfall over plain distance to their figure (`Beam.short`). Rerunning Yoshi B, and Marth
  from 318 (to see it costs nothing there).
- With the shortfall: Mario/Yoshi B **still stuck** at stage 1; Marth from 318 **6@475, 3@480** (before 480/484).
  Not monotone (wall fix alone finished at 669; with the shortfall, stuck), so something common to every B is at
  fault. Isolating, each from the countdown with the record's order: `--through-depth 3` alone; `--outcomes` with
  depth 3; `--outcomes --chained` at depth 2.
- Isolation on Mario/Yoshi: `--through-depth 3` alone **604** (A 574); `--outcomes` (depth 3) and `--outcomes
  --chained` (depth 2) **stuck**. Diagnosed offline (`scratch/m24/reg/diag_yoshi.py`, the beam built with the run's
  arguments, pricing states of A's route): `--outcomes` priced the leg after 4 (the cup) at 73 ticks; A breaks 9
  21 ticks after 4. A takes 4 and 9 by **fireballs**, and the `--outcomes` field had only strike places as seeds:
  4 looked reachable only from inside the cup. 4-first states rose ~46 ticks, passing states (9 first, back to 4)
  won, and from 9's side the beam never climbed into the cup. Fixed: one list of break ways (`Beam.break_ways`: strikes,
  and shots with their followed outcomes) for both `--outcomes` and `--chained`. Rerunning Yoshi, Link and Marth 318.
- With `break_ways` (shots among the seeds): Mario/Link **517** (plain 558; before the fix 525); Marth from 318
  475/480 (unchanged); Mario/Yoshi **still stuck** at stage 1. Offline, the leg after 4 is now 10 ticks (fireball)
  and A's states price lower with the options than without (at 193: 221 against 228). The run's states camp at
  (−75, 84), guide 60 to 4, where a synthetic state of mine gets 191: the real states differ. Tracing A's route
  inside the failing run (`BTT_TRACE_ROUTE`) to see where its way is cut and what outranks it.
- Yoshi trace: A's way (up the middle by up special, double jump and the down special's rise, then a fireball at 4
  from (−8, 163)) is cut at 143, rising at (4, 70): its merit to 4 is 245 ticks (it breaks 4 124 ticks later), the
  group's best 223. The climbing field misprices the down special's rise here in both runs; A's way survives the
  plain run by ranking, and the options move which mispriced states survive. Depth 3 alone also loses 30 ticks
  (604). **Options stay opt-in.** They help on Link's course (558 → 517) and on Marth's stretches; the climbing
  guide's pricing of the down special's rise on Yoshi's course is a separate fault to fix.
- Marth, from the countdown given the system's own 598 order (9,8,7,4,3,6,5,0,1,2), beam 1500, 120 min: plain
  **676**, all options **691**. A single beam does not reproduce the loop's refined 598 either way; on this order the
  options do not help.
- Standing of the options (`--drift --outcomes --through-depth 3 --chained`, with strike/shot/phase outcomes):
  Link 558 → 517; Marth stretches from the TAS's states 487/495 → 472/478 (262) and 491/500 → 475/480 (318);
  Marth 598 order 676 → 691; Yoshi stuck. Opt-in; not a default.
- Tried the fields of break ways measured by the climbing flood (climbed()'s table seeded with their own seeds;
  ebb864810): Yoshi still stuck; Link **524** (plain fields 517); Marth from 318 **478/483** (475/480); a table takes
  a minute or two in Python. Reverted (b364ad743): the stall on Yoshi's course is not the fields' metric.
- `frame_course`/`frame_orders --chained` pass it to every search. E28 next: E27's recipe with `--chained` (the
  fields with shots among their seeds), the loop unaided from the 598.

### E28. Mario from the 598 with the cost-to-go fields (started 2026-12-17 12:10)

`course-55-mario-marth-ibg`: E27's recipe plus `--chained`; a fresh copy of `mario-marth-ibg-surveyed.pkl` (the loop
surveys shots again for their outcomes, strikes, and phases). 18 h, `--target 580`, 28 G cap. No order or line given.
- E28 round 1 (1 h 20 min, 20.0 G peak): the model's three tries (2,1,5,0,4,6,3,7,8,9; 2,1,5,0,4,6,3,7,9,8;
  2,1,5,0,6,3,4,7,8,9) given up; 598 kept. Descent-01 base 598 (same stages). Running.
- **E28 descent-01: 583 (458 frames, 7.63), unaided.** The descent from the 598 asked 9,8,7,5,4,3,6,0,1,2 (5 moved
  ahead of 4,3,6) and it came to 583 (9@171 8@223 7@297 5@346 4@410 3@446 6@461 0@513 1+2@582): under RTA's 591, 3
  over TAS's 580. E27 (`--outcomes` without `--chained` or shot outcomes) asked the same first eight, then 8,9,7,…, and
  its 2.5 h ran out; E28's asks ran faster (the 583 was its ninth, at 2.27 h). Next ask 9,8,7,5,4,3,6,0,2,1 reached its ninth target at 550 against 579 and was given up. Pared (354
  → 221 changes), captured: `beam-mario-marth-ibg-458-01` **matched_terminal**; registered; Lua export verified
  (7 s 38 subframes), `local/lua-out/mario-marth-ibg-7-63.lua`. E28 continues (refining the 583).
- E28 round 2's pass along the 583 (`refined-02-0.pass.json`): **581** (456 frames, 7.60): ties the TAS (7.60);
  beating it needs ≤580 (7.58). Descent-02 from the 581 running.
- E28 descent-02 (2.5 h from the 581): 13 asks; one more 581 by another order (9,7,8,5,4,3,6,0,1,2, `try-00-020.json`),
  nothing under. Round 3's pass along it ran 1 h with no result. **Stopped 2026-12-17 21:15 at the user's request**
  (move to other pairings); 9 h of 18 used. Best stays 581 (ties TAS, not captured); verified best 583 (7.63).

## Ganondorf on his own course, vanilla (goal set 2026-12-17)

New goal: match or beat RTA 4.43 (266 frames, ≤391 ticks; beat ≤390) and TAS 4.31 (259 frames, ≤384; beat ≤383) on
Ganondorf/Ganondorf, standard rules, case `ganondorf-ganondorf-cal-01`. A frontier test for courses where nearly every
target moves. Never searched before on this branch. IBG stays off: the user (12-17) expects no gain from it here; neither record uses it
or depends on its absence.

### The course, walked (diagnostic, `scratch/gg/track.py`, `lines.py`, `idle.py`)

- A closed box: walls at x ±95 from y −170 to 70, ceilings sloping to y 110; open below (the pit). Three fixed blocks
  (x −70..−50, −20..20, 50..70; y −10..0) and a row of 40-wide platforms at y 51.5, 120 apart, that move.
- Ganondorf stands at (0, 0) on the middle block. Nine targets move, all on one 900-tick cycle; 4 stands at (0, 62.5).
- Targets 0, 3, 6 and 7 jump from one side to the other off-course (480 units in a tick); 0, 1, 2, 3, 5, 6 are inside
  the box only for a window. Within the first 1,200 ticks, inside the box:
  0: 125–174, 440–624; 1: 125–241, 557–; 5: 128–258, 578–; 2: 216–355, 666–; 6: 279–448, 729–; 3: 341–517;
  7: 125–349, 390–462, 482–; 4, 8, 9 always (9 rises and falls on x −80 from y −97 to 26).
- So a record run (≤391) takes 0 within its first 50 ticks, 1 and 5 by ~250, and 3 in its last ~45 ticks. A miss
  costs a whole cycle (450+ ticks). The window survey surveys a cycle at 10 phases: 90 ticks a phase here, while
  targets cross 100+ units in that time.

### E29. Baseline: E22's recipe unchanged, from nothing (started 2026-12-17 21:30)

`course-56-ganondorf-ganondorf`: E22's flags (course-51's), fresh vocabulary, no seed, `--target 383`, 12 h, alone,
28 G cap. Question: where does the current loop stall on a course of timed windows?
- **Stopped inside its survey** (22:31, 1 h, nothing kept; folder `scratch/gg/course-56-stopped-in-survey`): see
  mistakes. `window_survey` now follows presses only with `--follow` (the loop passes it with `--outcomes`) and
  surveys targets on one cycle together, a press's marks naming every target it broke. Mewtwo's IBG case: places
  identical to E22's for all five targets, 80 s against 177 s.
- Restarted from an empty folder 2026-12-17 22:34, same script.
- E29 round 1 (2 h): the model's three orders, 0 first in one: 0,9,1,5,2,6,4,3,8,7 **given up at 401 without breaking
  0**; 2,6,4,8,7,3,5,1,0,9 → 769; 1,5,2,6,8,7,3,4,0,9 → **557** (0 on its second window, at 493). Lane a's beam
  held 1 state and 1 expansion a tick from tick 60 to 180 (`frontier` 1, `expansions` +20 per 20 ticks): the
  countdown fault above. Fix checked: a fresh vocabulary on lane a's order breaks 0 at tick **87** (a press as the
  countdown ends, from the middle block). E29 stopped (~00:45) in its refinement; folder
  `scratch/gg/course-56-round1-countdown-vocab`. Restarted 00:58 from an empty folder with the fix.
- E29 restarted, round 1 (2.7 h, 26.0 G peak, no `room` events): 1,5,2,6,8,7,3,4,0,9 → 562 (refined **557**);
  2,6,4,8,7,3,5,1,0,9 → 805; 0,9,1,5,2,6,4,3,8,7 → 880 (0@87 now, then 9 at 310: 1 and 5 left the box meanwhile,
  taken on their next windows ~560). Descent-01 from the 557 (1,5,2,8,6,7,3,4,0,9: 0 on its second window, at ~493).
  The order model prices a leg to a moving target from where it will be, by distance through no walls: a target
  outside the box is a long walk, not a wait for its window, and 9 before 1/5 looked cheap.
- E29 descent-01: 557 → **541** at 1.4 h (1,5,2,7,8,6,3,4,0,9; 7 ahead of 8: 1@127 5@140 2@205 7@226 8@~307
  6@335 3@364, 0 on its second window, 9 last at 540). Moving 0 to the front is one target moved nine places, last
  among the fewest disturbed.
- E29 descent-01: 541 → **411** at 1.9 h (286 frames, 4.76): 0 moved to the front by the descent's passed-by queue
  (0,1,5,2,7,8,6,3,4,9; 0@87 1@135 5@148 2@209 7@213 8@307 6@336 3+4@358 9@410). RTA ≤391 is 20 ticks off.
- E29 descent-01 ended at its 2.5 h: **410** (0,1,5,2,7,8,6,3,9,4). Walked (`scratch/gg/walk.py`): 0@~90 1@148 5@155
  7@205 2@218, an up special and fall to 8@310 (17, 72), onto a platform: 4@330 6@336, 3@366 from (−60, 32), then a
  43-tick fall to 9@409 at (−80, −64). Target 9 rises at x −80 from y −77 (325) to 26 (375) and falls back: taken
  on its rise beside 3, the route ends ~370.
- Why the beam missed it: the window survey presses once a phase (ticks 130 + 90k). Phase 4 (360–449) holds only
  where 9 breaks from just after tick 400, falling; at 360–375 it is 100 units higher. A phase's places are one
  tick's, applied to ninety. Finer phases multiply the guide's tables (5.9 G here at 10 phases); pressing at
  several ticks of each phase keeps the table count. Built opt-in: `window_survey --every`, `frame_course
  --cycle-every`. E30 (next, after E29): E29's recipe with `--cycle-every 15`, from nothing.
- E29 round 2 refined the 410 to **408** (283 frames, 4.73); descent-04 (phase 2) found nothing sooner in 1.5 h.
  **Stopped 08:13** (7.2 h of 12) to run E30; E29's curve for comparison: 557 at 2.7 h, 541 at 4.1 h, 411/410 at
  4.6 h, 408 at ~6 h. Route kept as `scratch/gg/e29-408.json` (not captured: over RTA).
### E30. E29 with every phase pressed every 15 ticks (started 2026-12-18 08:12)

`course-57-ganondorf-ganondorf`: E29's script plus `--cycle-every 15`, fresh vocabulary, no seed, 12 h, 28 G cap.
Question: with a phase's places covering its whole span, does the beam take 9 on its rise beside 3, and does the
loop beat E29's curve?
- E30 survey: 585 s (E29's 108 s); places 769–1,566 a target (E29's 330–971). Target 9 in phase 4 (360–449):
  **121 places, y −72 to 48, 42 at y ≥ 0** (E29: 12 places, y −72 to −48, none on its rise).
- E30 round 1 (2.9 h, 25.8 G peak): the same three orders as E29's. 0,9,1,5,… → 490 (E29: 880), taking 1 and 5 on
  their first window (found 0,1,5,6,2,9,4,3,8,7), refined **480**; 1,5,2,… → 557 (E29 562); 2,6,4,… → 788 (805).
  E29 at the same point: 557.
- E30 descent-01: 480 → 476 → 475 → 455 → **453** at 5.1 h (0,1,5,6,9,2,3,7,4,8: 6 before 2, 9 early); E29 was at
  411 by then in its 0,1,5,2,7,8,6,… family. Which family a descent holds decides more than the survey: two loops
  compared by hours cannot isolate it. **Stopped 13:17**; route kept `scratch/gg/e30-453.json`.
- Controlled A/B instead (`scratch/gg/ab`): one beam (the loop's search settings, beam 1500, 90 min) on E29's own
  best order 0,1,5,2,7,8,6,3,9,4 from the countdown, fresh vocabulary with only the windows: E29's survey (plain) vs
  E30's (dense). Sequential, alone.
- **A/B result: plain 553, dense 609; neither takes 9 on its rise.** Plain: 3@358, 9@552; dense: 3@380, 9@608.
  Dense's states for 9 at tick 440 stood at (−56, −64), priced 5 ticks from the break, and never broke it: a
  phase's places pooled over 90 ticks tell the beam a place is good for the whole phase when it was good at one
  tick of it (9 crosses 120 units in that time). Plain is wrong the other way (one tick's places for 90).
  `--cycle-every` alone is not the fix: the phase must be short.
- Built (opt-in): `window_survey --phases N`; `frame_beam --pin` keeps each phase's goal on the guide field of the
  phase's own time alone (fine phases on every field would be 90 × 9 goals × ~21 platform layouts of tables);
  `frame_course --cycle-phases/--pin`, `frame_orders --pin`. `windowed()` now takes phases soonest first and stops
  at the best so far (exact: no way to a phase takes less than until it comes). Tests pass, unchanged results.
  Next: the same A/B order with 90 phases of 10 ticks, pressed every 5 (`scratch/gg/voc-fine.pkl`), `--pin`.
- Fine-phase survey (`--phases 90 --every 5`): 29 min; 3,021–8,153 places a target; tables 3.9 G with `--pin` (E29's
  10 phases on every field: 5.9 G). Same A/B order with fine phases and `--pin`: **691** (3@381, 9@620): worse.
- 9's track at tick grain: up from −77 (300) to 26 (350), down to −77 (400), then slowly to −97 by ~470. Fine places
  for 9 exist only for ticks 300–440 (none below y −72: none from the pit); outside that 9 is out of reach. So 9 is
  a window target too, 300–440, and 3 enters at ~341: the end of a record run is 9 and 3 inside ~340–440 on the left.
  The A/B premise (9 on its rise after 3) was wrong; see mistakes. Rerun on E29's 410 break order
  0,1,5,7,2,8,4,6,3,9: plain vs fine + `--pin`.
- A/B on the 410's break order 0,1,5,7,2,8,4,6,3,9: plain **553** (3@401, 9@552), fine + `--pin` **544** (3@398,
  9@543). Both take the first eight on the same ticks within a few and both lose 9: 3 at ~400 leaves 9 (out of reach
  after ~440, low over the pit) to its next window. A single beam does not reproduce the loop's 410 (3@366, 9@409:
  found by descent and passes). Fine phases: no measurable gain in a single beam; not adopted.
- Where E29/E30 leave the frontier test: the course is a schedule of windows (0 ≤174; 1 ≤241; 5 ≤258; 2 216–355;
  6 279–448; 3 from ~341; 9 300–440; 7, 4, 8 open). The unchanged loop reaches 408 in 6 h once the countdown fault is
  fixed; its order model sees no windows (round 1 put 9 before 1 and 5, 0 last), and the descent found 0-first
  only by its passed-by queue. The beam's end game (9 and 3 together inside ~340–440 on the left) is found by
  refinement, not by search.

### Window-aware order model (user's choice, 2026-12-18)

`frame_orders --phased` (opt-in; `frame_course --phased`): a pair into a moving target is priced from the window
survey: the way to each phase's places (fit, or pace), plus the press-to-break ticks, plus the wait until that phase
comes; phases with no places are no way. Three faults found while checking it, each fixed before the next check:
- A leg from a moving target began at the target's track position: behind the wall (target 2 at tick 200 is at
  x 118). Fixed: a leg begins where the last was priced to (`landed`), else the phase's places.
- The survey places the fighter in any open air, including beyond the walls: target 3 breaks from x 104–184
  before tick 180, a straight line from the floor. Fixed: travel is never less than the difference in guide
  distance (round the walls) from where the fighter first moves (those places: ~550 units; inside the box: <120).
- Before any fit the pace prices a fall like a run (1 unit a tick): the leg 3→9 at 360 misses 9's window. Left: the
  fit after round 1 has a fall at ~0.4 of a run.
Checks (no searches learned, fine survey): the dry run's first picks went from 1,5,2,6,8,7,3,4,0,9 (330; 0 second
to last) to 0,7,5,1,4,8,6,2,3,9 and kin (350; 0 first, 1/5 early, 3 and 9 last on the left). Estimates of the eight
orders E29/E30 searched: the two slowest (788, 805) rank last (plain: 805 ranked first); E29's best (408) ranks
third at 561 (the 3→9 leg above). `test_frame_orders` passes.

### E31. E29 with `--phased` on the fine survey (started 2026-12-18 16:19)

`course-58-ganondorf-ganondorf`: E29's recipe plus `--cycle-phases 90 --cycle-every 5 --pin --phased`, fresh
vocabulary, no seed, 12 h, 28 G cap. Compare with E29 (557 / 541 / 411 / 408 at 2.7 / 4.1 / 4.6 / 6 h) and E30.
- E31 survey 29 min. Round 1 (3.0 h, 23.7 G peak): lane c took the model's top pick 0,7,5,1,4,8,6,2,3,9 → 859, again
  844: 0@87 7@143 5@163, then 1 not until 541. Ganondorf broke 5 at x ~50; 1, 25 units ahead of 5 and leaving at
  1.5 a tick, was 40 units off and out at 241. The model priced 5→1 at ~5 ticks (their places overlap) with no
  account of the fighter's lag after the break while the target runs: a pair of targets moving together is
  taken trailing one first (E29: 1@148, 5@155), not the leading one. Lanes a/b (orders apart from c):
  8,1,5,4,… → **539** (found 4,8,1,5,6,3,2,9,7,0; 0 last), 5,1,7,… → 877. E29 at the same point: 557.
- E31 descent-01 (2.5 h from the 539): 537 → 522 → **479** (0 moved to the front: 0,4,8,1,5,6,2,9,3,7). Round 2 asked
  no new orders (refined 475); descent-04: **422** at ~7.5 h (0,4,8,1,5,6,2,9,7,3). E29 at 6 h: 408.

### Hazard boosts (user's question, 2026-12-18)

The user asked whether damage boosts from hazards are weighed in a route's cost. They are not, except by chance:
the simulation applies every hit (damage, knockback, hitstun, standard-mode intangibility); the beam keeps a
boosted state only when one happens to touch a hurting line and scores well; the guide prices a hurting wall as
a wall, and the order model knows nothing of them. Ganondorf's course hurts on its box's walls and ceiling (joint
0, `grTGanon`'s records). **E29's 408 rides one**: a 10% hit off the right wall at 272 (85, 45) in its up special,
thrown back up and left, 8 broken at 310 from (17, 72). E31's 522 is hit at 436 (−90, −7); E30's 453 never.
E16 (2026-12-12, `research/forecast-wip`) surveyed throws and added them to the guide (`Field.leap`): no gain on
Marth's or Mewtwo's courses. Ported to a worktree (`research/launch-port`, 3be410023, without E16's forecast
logging) for a test here after E31: survey, then a controlled beam on the 408's break order with and without them.
- **E31 ended 02:43** (10.4 h, idle rounds): **420** (0,4,8,1,5,6,2,9,7,3, refined from descent-04's 422). E29: 408 in 6 h.
  Not better. **Why the model barely mattered: `--after-descent 0`** (E18's recipe, in E29–E31) asks the model for
  orders in round 1 only; later rounds refine, and descents rank neighbours by their own queues (own, few, passed,
  turned), never by the model. So `--phased` chose round 1's three orders, before any fit, and nothing after: E31
  tested the window-aware model unfitted only. Its first pick failed on the 1/5 pair (above). To matter after round
  1 the model must rank the descent's neighbours, or be asked again after descents (`--after-descent N`).
- Ported launches merged (9731b05a0). `launch_survey.py` on Ganondorf's course (ticks 130, 250, 370): 206 throws
  in 8 s, 185 inside the box, most off the ceiling; the right wall at (88, 48) carries the fighter to (−21, 0) in 61.
- **Launch A/B** (one beam, the 408's break order 0,1,5,7,2,8,4,6,3,9, fresh vocabulary, E29's windows, alone):
  without **553** (same as the earlier plain-b: the beam is deterministic and `windowed()`'s early stop exact);
  with **561**, but ahead from target 2 on: 8@349 vs 362, 3@**381** vs 401, and it **rides the 408's right-wall hit
  at 272** (no hit without). Both lose 9 after 3 (552, 560): the single beam's end-game fault, in both arms. Mixed:
  the guide's throws took the boost on purpose and gained 20 ticks by target 3; the end decides the total.

### E32. E29 with the course's throws in the guide (started 2026-12-19 03:32)

`course-59-ganondorf-ganondorf`: E29's script plus `--launch-survey` (launch_survey at ticks 130, 250, 370 into the
vocabularies, kept through the pool; every search's guide takes them, `frame_beam --launches` on by default where
surveyed). Fresh vocabulary, no seed, 12 h, 28 G cap. Against E29 (557 / 541 / 411 / 408 at 2.7 / 4.1 / 4.6 / 6 h).
- E32 launched 03:41: launch survey ran in the loop (206 throws), every round-1 search logs `launches` 206; the pooled
  vocabulary keeps them (`pool()` now carries `launches` as it does `windows`).
- **Offline: would the model rank a descent's winning neighbour early?** (`scratch/gg/hoped.py`: the model fitted on
  the descent's base route, each of its 200 neighbours ranked by `chain()`, plain and `--phased` on the fine survey.)
  E29's base 557: the 0-to-front move (its 411) ranks **3rd** plain, **1st** phased (the descent asked it 11th, at
  1.9 h). E31's base 537: 0-to-front (its 479) ranks **134th** plain, **47th** phased, while the top picks are
  hoped at 385–394 (the base is 537): one route's fit is far too hopeful of untried pairs. One case for, one
  against: not enough to put the model in the descent's queue. Not built.
- E32 round 1 (2.8 h, 27.4 G peak of 28 G, one `room` event): E29's three orders again: 1,5,2,… → 545 (E29 562),
  refined **539**; 2,6,4,… → 698 (805); 0,9,1,5,… → 858 (880; 9 then 1/5 missed, as E29). E29 here: 557.
- E32 descent-01 (2.4 h from the 539): 15 asks, nothing sooner. The passed-by queue asked 0 to the front at 1.3 h
  (0,1,5,8,4,2,7,6,3,9): ahead of the base through six targets (268 vs 304), then 6 at 408 (base's stage 337) and
  9 at 478, the last target unbroken by the base's 538: dropped. E29's descent kept its 0-to-front ask (411).
- Reading across E29–E32: each loop is one sample, and its course is decided by whether a descent keeps the
  0-first family; E29 did at 1.9 h, E31 at 2.4 h, E32 not in its first descent. The features' effects show in
  controlled tests (launches: 20 ticks ahead by target 3; fine phases: none), not in single loops.
- **E32 stopped 08:52** (5.1 h, 539, descent-02 begun) for the user's record-order diagnostic. Not comparable to E29.

### The record's order, as the user described it (diagnostic, 2026-12-19)

The user described the record (no inputs): jab 0; one right-facing up air through 7 and the pair beside it; turn,
back air on the low target coming out of the right wall, trading with the spikes and boosted left; a rising up
air on the bouncing target; one double-jump up air taking 3 as it emerges and 9 with its end, trading with the
spikes; boosted off, the last two. Matched to the tracks: 0; 7, then 1 and 5 (together at y 14, 25 apart); 2
(enters at y 7, x 88 at 220); 6 (in from the left ~280, y 8–61); 3 (−96, 73) and 9 (−80, 17) at ~340; 4 and 8.
Order **0,7,1,5,2,6,3,9,4,8** (the pair's and the last two's order not stated). Diagnostic only: never a seed,
never registered or counted as the system's.
- **Model (fresh, no searches learned):** plain prices it 858, outside its top 2,000 (its picks: 330, 0 second
  to last); `--phased` 415–423, ranked 560th–811th (its picks: 350). By leg, phased: 0→7 57, 2→6 **91**, 9→4 **46**:
  the legs the record crosses by the wall's throw and the spike trade's slide, and the up air that takes three.
  The model has no throws in its travel, and no move that breaks several targets.
- **Descent distance:** 3 moves from E29's 408 (8/4 swapped; 7 ahead of 1, 5; the run 4, 8 moved to the end), 3
  from E31's 420, 4 from E32's 539. Each step is kept only if sooner alone.
- **Beams given the order** (loop's search settings, from the countdown, fresh vocabulary, E29's windows; one
  run each, so noisy). Without the throws: **746** (record 384–391). Walked: 0 at 87; an up air takes 7 at 150 with
  1 directly below it untouched, and 1 and 5 fall at 196, 46 ticks later (the record takes all three in one up
  air). 2 at 250 from the floor, then 6 at 336 and 3 at 362 from the top platform, not the record's low line.
  The ceiling hits it at 367 and throws it right; 9, at the left wall and falling, is out of reach by ~395 and
  waits for its next window (617). With the throws: 7 at 143, then the beam's lead lands at 180 and never catches
  1 (the pair runs left at ~1.45 a tick); it gave up at 544. The guide's throw edges did not help.
- **Why the system does not find the record:** the model's legs have no throws and no move that breaks several
  targets, so it prices the order 25+ ticks dear and the round never tries it; the descent is three greedy
  moves away and keeps a move only if sooner alone; and the beam, even handed the order, takes each target at
  its soonest and arrives where the next cheap target is, not where the record's states are (low, left, damaged
  and intangible), so it misses the shared breaks (7+1+5, 3+9) the record is built on. The last is the larger
  fault: a correct order gives 746 here.


## Popo on Luigi's course (second frontier pairing, set 2026-12-19)

The user's second frontier test, for higher-order planning on a course of many moving targets: Ice Climbers
(Popo alone, as Target Test loads them) on Luigi's course, standard rules. RTA 3.20 (192 frames), TAS 2.95
(177 frames); the user's sheets agree. Bars: **RTA ≤317 ticks, beaten at ≤316; TAS ≤302, beaten at ≤301.**

### The course (diagnostic, `scratch/pl/track.py`, `lines.py`, `pct.py`)

- Case `ice-climbers-on-luigi-cal-01`: calibration captured (Force Stage), native matched over its 240 ticks.
- A closed box, x ±70, floor y −70 (a 10-wide notch at x 0 to −80), ceiling 70, a 10×10 block at the centre.
  Popo stands on the block's right edge, (5, 5), at GO.
- All ten targets move, one 2400-tick cycle: bouncing paths across the box, about 0.5 to 2 units a tick. 4 sits
  near (55, −65), 8 drifts along the ceiling, 2 rises and falls under the block at x 0, 7 stays left of x −28.
- Three flippers move about the box. A touch deals 1% and throws: Fox's element route is thrown from (0.7, 26)
  at 96 to (54, −56) by 131. `launch_survey` keeps such throws, but surveys them at fixed ticks, so a moving
  flipper's throws are kept where it stood then.
- A run lasts ~300 ticks; the default window survey cuts the 2400-tick cycle into 10 phases of 240 ticks and
  presses once per phase, so a run sees two samples (breaks at ~125–165 and ~365–405), each standing for its whole
  phase while the targets cross much of the box.

### E33. Baseline: E29's recipe unchanged, from nothing (started 2026-12-19)

`local/tour/course-60-ice-climbers-luigi.sh`, unit `btt-course-60`, 27 G cap, `--target 301`, a fresh vocabulary
(Popo has none, so the first searches learn it), with the shot survey (ice shot) and `--cycles` at their defaults.
- First searches (round 1, 1 h): 0,2,5,4,9,8,1,7,6,3 → 502; 9,4,0,2,5,3,6,7,1,8 → 554; 1,8,6,7,9,4,0,2,5,3 → 651.
  Each breaks four to seven targets by ~180–290, then chases the last few for 150–300 ticks. The shot survey
  measured at tick 130 alone (`phased` empty): shots at moving targets are priced from where they stood then.
- **Killed by OOM** at 1 h 20 min (27 G cap, three passes at once; see mistakes). Restarted from an empty folder as
  **E33b** (`course-61-ice-climbers-luigi`, unit `btt-course-61`, 28 G cap, `--room 8`), otherwise unchanged.
- E33b round 1 (3.8 h, 23.9 G peak, 291 `room` events, so its passes ran narrower than E29's): the first searches
  repeat E33's to the tick (502, 554, 651: same orders, deterministic); passed to 500, 471, 528; the 471
  (broken 5,9,0,4,2,6,3,7,1,8; 5+9 and 1+8 each in one move) refined to **451**. Bars 317 / 302.
- **The order model's ranking idled the arena for 20–90 minutes a lane** after its last pass (lane c: search done
  13:39, report 15:09, nothing else running). `ranked()` walks every order, cutting a beginning only once it costs
  more than the fifth-best whole order; in a small box every leg costs about the same, so it cuts little of the
  10! orders, and a leg's price depends on the tick it starts, so the cache rarely hits. One lane's fit gave
  falling a negative weight (−0.18 a unit): three routes are too few to fit four weights to.
- E33b descent 1 (2.5 h, base 457 with ways, guide-only base gave up; 456 at best): nothing under 451. Round 2
  refined the 456 to 451 by another order (5,0,4,9,2,6,3,7,8,1). Descent 2 began 18:44.
- **The 451 audited** (`leg_audit.py`): six targets by 221 (5+9 in one move at 113, then 0, 4, 2, 6), then 3 at 260
  and the last three across the box: 1 at 336 (76 ticks, from (−36, −36) to (42, 36)), 8 at 401 (65; the way 2.3
  times the straight line, up to the ceiling) and 7 at 450 (49, back to the left wall). 190 of its 366 ticks after
  GO go to the last three. Ice shots took 0 and 4 only. The 30 of 50 ticks held for 2 are likely a wait under the block
  for 2 to come down.
- E33b descent 2 (base: round 1's 500, 0,4,2,5,9,1,8,7,3,6): base 500 with ways, guide-only gave up; eight asks
  gave up or came behind (552), then ask 10 (asked 0,4,5,2,9,1,8,7,3,6) came to **391** at 21:05: broken
  5,0,4,9,2,7,8,1,6,3. Audited: four targets by 142 (5 at 112, then 0, 4, 9 by ice shots in 30 ticks), 2 at 201
  (33 ticks held under the block), 7 at 241, 8 and 1 seven ticks apart (307, 314, at (30, 44)), then down to the
  floor for 6 (378) and 3 (390). Shots in seven of ten legs (the 451 used two). Round 3 refining it.
- Round 3 refined the 391 to 383; round 4 to **376** (and the 451's order to 440). The loop ended itself at 22:22
  (10.5 h of 12; a further descent phase would not fit). **E33b final: 376 ticks / 251 frames (4.18)**, from
  nothing, RTA (3.20, ≤317) and TAS (2.95, ≤302) not reached: 59 and 74 ticks short.
- Captured `pared.json` (376) as `beam-ice-climbers-luigi-251-01`: **matched_terminal**. Registered
  (`runs/ice-climbers/luigi-targets/`).
- **Lua export blocked: the route depends on the RNG and the export's boot does not reproduce the capture's.** The
  export's source playback left target 0 standing (the ice shot at 132 missed). Its tick-1 RNG is `d976c41e`; the
  capture's (and the calibration's) `9021e5ad`. Natively, the route replayed from the export's seed fails the same
  way (0 unbroken, 4 at 136 for 138), so the route itself is seed-sensitive; the RNG advances every tick from 112,
  when the first ice shot is out. Every earlier export also booted to another RNG than its capture (79474984 at
  tick 1 against each capture's own), and passed only because those routes drew nothing random; lua-exports.md's
  limits say as much. A seed-sensitive route needs the export to boot to the capture's RNG; not attempted.
- **Lua export fixed (45dd20c60, delegated):** the game seeds its RNG from the emulator's tick count at boot, so
  the capture runtime, the Lua runtime and a user's Dolphin each start from another seed. Every table now carries a
  Set RNG Seed code (a hook at the end of `gm_801B6428` writing the origin's own seed, the value the capture held
  there and the native engine starts from), and an export is blocked unless its playback starts with the
  capture's RNG. The 376 exports and verifies: `local/lua-out/ice-climbers-luigi-4-18.lua`. The user's own seed
  code sets one seed per fighter, at match start, after the point native starts from; not used. Unrelated, still
  open: a synthetic Sheik walk's table starts 125 frames late (InputSaver), failing as before the change.

## Intercept pricing (user's choice, 2026-12-19)

After both frontier tests the user chose, of three proposals, pricing each moving target by when the fighter can
meet it on its track; full-order lookahead and multi-target credit are noted as follow-ups. The user asked for
innovation here.

- **What was wrong.** The guide seeds each target's field from its whole tracked path (1500 ticks): on Luigi's
  course four of the 376's ten legs were priced at 0 ticks from where the route stood. The window survey stands
  in for time with ten 240-tick phases; the beam's chain prices each leg from where the target before it is
  *now*; the order model fits distance to a target's place at the leg's end.
- **`native/intercept.py`.** For each moving target and each sample tick T (every 3), a flood of the course from
  its place at T, seeded also from where known routes stood to hits and from shots as places relative to the
  target at the break. Ticks to meet it from (x, y) at t: the first T with `d_T(cell) / pace ≤ T − t`. Built in
  9–15 s for Luigi's course, kept with the guide's tables. Checked on the 376's legs (no search): at pace 1.8,
  27/27, 20/18, 41/43, 54/59, 18/14, 47/44 ticks actual/intercept, where whole-track distance said 0 for four.
- **Pace.** Calibrated from known routes' legs (each leg's least pace at which it is met in the ticks it took;
  the median), else the fighter's fastest measured speed (Popo: fall 1.6). Not the guide's pace, which is made
  over whole-track distances and is slower than the fighter goes.
- **Shots as relative places.** `shot_survey` now keeps every break as the place less the target's place at the
  break, with the ticks from the press (5,603 Ice Shot and 7,606 Blizzard places on Luigi's course), and keeps
  moving targets out of its standing places (the bug above).
- **Wired in (`--intercept`, frame_beam, frame_orders, frame_course):** the beam's merit for a moving target (held
  to no less than the climbing guide's way to its track); its chain's legs on a clock, each from where the target
  before will be when it breaks; the order model's pairs into a moving target. `--rank-width` replaces the order
  model's exhaustive walk with a bounded beam over beginnings (the walk idled the arena up to 90 min a lane).
- **A/B (`scratch/pl/ab`), the 376's broken order 5,0,4,9,2,7,8,1,6,3, beam 1500, 90 min, from the countdown:**
  A = E33b's vocabulary, no intercept; B = `--intercept` with the corrected survey (intercept pace 1.6, the
  fighter's fall speed, no route known). **A 382, B 381.** B took 2 at 189 (A 206; the 376 held there), 7 at 239
  (243), 8 at 286 (292), 1 at 306 (307), then 6 and 3 a tick ahead. With the order given, the later targets'
  own timing takes back a lead: the pricing barely moves a fixed order. What it should move is which orders are
  chosen. (A single first search on this order is already 382 against the loop's refined 376.)
- **Order model offline on the 376** (`scratch/pl/rankcheck.py`): intercept pace calibrated from its ten legs 1.69;
  its own order estimated at 376 (it took 376); `--rank-width` 3000 ranks in 0.2 s (exhaustive: up to 90 min). Its
  picks begin 9,2,… at 278, under the TAS: optimistic (a target beside the one before is a free leg), as hopes are
  until calibrated by searches.

### E34. E33b with intercept pricing (started 2026-12-19 23:35)

`local/tour/course-62-ice-climbers-luigi.sh`, unit `btt-course-62`: E33b's command plus `--intercept --rank-width
3000`, from nothing, fresh vocabulary (the fixed survey: relative shot places, none standing), 28 G, `--room 8`,
12 h, `--target 301`. Against E33b: 451 at round 1 (3.8 h), 391 at descent 2 (~9.2 h), 376 at 10.5 h.
- E34 round 1 first searches (all three done by 00:15, ~40 min, no `room` events): 0,4,9,5,2,6,3,7,8,1 → 457;
  8,0,9,1,7,3,5,6,2,4 → 444; 3,7,2,5,0,9,8,1,4,6 → 414 (E33b: 502, 554, 651, over an hour). Passes: 414 → 403,
  457 → 456, **444 → 365** (01:07, 1.5 h in; E33b's final was 376 at 10.5 h). The 365 (240 frames, 4.00), audited:
  broken 8,1,0+9,7,2+5,3,6,4: 8 by an ice shot from beside the start (121), 1 at 154, 0 and 9 together by a shot
  at 180, 7 at 204, 2 and 5 together at 266, 3 at 283, then 77 ticks across to 6 on the right floor (360) and 4
  beside it (364). Three paired breaks; the one long leg is to 6. Another family from E33b's (5,0,4,9,…).
- E34 round 1 recorded at ~01:55 (2.3 h with its refinement; E33b 3.8 h): the 365's order refined 365 → 348 →
  **345** (220 frames, 3.66): 8,1,0+9 as before, then 7 at 206, 2 at 215, 5 at 252, 3 at 273, 6 at 340 (67 ticks
  across), 4 at 344. RTA (≤317) 28 short, TAS (≤302) 43. Descent 1 began. Lanes wrote reports within minutes of
  their passes (`--rank-width`; E33b idled up to 90 min).
- E34 descent 1 (base 343 with ways; guide-only gave up; asks 2–4 gave up): ask 10 (8,1,0,9,7,5,3,2,6,4) came to
  **329** (204 frames, 3.40) at 04:23, 4.8 h in: 8,1,0+9 as before, 7 at 224, 3 by an ice shot (30 ticks
  flying) at 254 and 5 a tick later, 2 and 6 together at 287, 4 at 328 (41 ticks, 13 held). The 67-tick leg to
  6 is gone into a pair. RTA (≤317) 12 short, TAS (≤302) 27.
- E34 round 2 (05:07, 5.5 h): the 329 refined to **323** (198 frames, 3.30): 7 at 220, 5 by an ice shot at 254, 3
  at 258, 2 and 6 together at 282, 4 at 322 (40 ticks, 13 held). RTA (≤317) 6 short, TAS (≤302) 21. Descents of
  the 403 and 456 families skipped (too far behind); descent 4 from the 323 began.
- E34 round 3 (~08:10, 8.6 h): descent 4's 322 (8,1,0,9,7,5,3,2,6,4, ask 11 and the base alike) refined to
  322 → **320** (195 frames, 3.25) by the trim (a held tick at 191, a two-tick drop at 193). Same order as round
  2. RTA (≤317) 3 short, TAS (≤302) 18. Descent 5 began.
- E34 descent 5 (base 320; 08:15–10:45) found nothing under 320. Round 4 (11:21, 11.8 h) refined its 323
  (8,1,0,9,7,3,5,2,6,4) to **319** (194 frames, 3.23), audited: 8 at 121, 1 at 154, 0+9 by one shot at 180, 7
  at 221, 3+5 by one ice shot (31 ticks flying) at 255, 2+6 together at 293, 4 at 318. Four paired breaks.
  RTA (≤317) 2 short, TAS (≤302) 17. Round 5 (a pass of the 319) began inside the hours; peak 27.5 G of 28.
- Round 5 (11:21–12:15, inside the hours; the loop then ended itself, 12.7 h): the 319 passed to 319; the 320
  (8,1,0,9,7,5,3,2,6,4) passed to **317** (192 frames, 3.20). Pared and audited: 8 at 121, 1 at 153, 0+9 by one
  shot at 177, 7 at 218, 3 by an ice shot (30 ticks flying) at 248, 5 at 253, 2+6 together at 291, 4 at 316.
  **E34 final: 317 ticks (3.20), equal to the RTA; not under it (≤316), TAS (≤302) 15 short.** E33b: 376.
- Captured `pared.json` as `beam-ice-climbers-luigi-192-01`: **matched_terminal** (317 of 317). Registered;
  Lua export verified (`local/lua-out/ice-climbers-luigi-3-20.lua`, seed code carried).
- What intercept pricing changed: every E34 route from round 1 on broke 8 then 1 from the start and paired
  0+9 with one shot; E33b's routes began with 5,0,4 and its best kept a 33-tick hold under the block. The first
  round alone came to 345 (E33b 451), and lanes no longer idled on the ranking (`--rank-width`). After round 2
  (323) the gains came from passes and trims of two orders that differ only in 3 and 5; descents 4 and 5 returned
  nothing under 322. Still 11 ticks held before the 0+9 shot and 9 before 7.

## Whole-order lookahead (user's choice B, 2026-12-20)

The user chose B next, with C (co-break credit) a possible follow-up depending on what B shows.

- **Diagnostic first (`scratch/pl/b/tail.py`).** On the 317's own breaks, the clocked rest of the order (frame_beam's
  chain on --intercept, pace 1.69) from each break moved by d = −9..12 ticks. The finish is far from 1:1 with
  the break: 1 broken up to 6 ticks later finishes no later; 0+9 up to 9 later the same; 7 three to six later
  finishes 3 sooner (a moving target breaks where it has come to, nearer the next). The estimates from each
  break sit 3–9 ticks under the route's actual tails. The beam ranks states through their next two targets
  (`--through-depth 2`), so it sees none of this: being early always looks better.
- **`frame_beam --whole F` (864e0f37f).** A share of the beam (F of it) ranked by a state's ticks through every
  target left, each met on the intercept clock where it will be when the one before is down; the other shares
  unchanged, so what it adds can be told apart. Needs --intercept. Passed through frame_orders and
  frame_course. Synthetic tests: a later state ahead through three targets and behind through two; the share
  keeps its five of fifty and none without the clock or the share.
- **Fixed-order A/B (12:36, 90 min each, arena 14, 14 G, `scratch/pl/b/`).** E34's final order
  (8,1,0,9,7,5,3,2,6,4) from nothing with a copy of E34's vocabulary each, --intercept; arm W adds --whole 0.2.
  The earlier fixed-order A/B (intercept or not, on E33b's order) came to 382 and 381.

- **Matrix 1 (12:36–14:10), E34's order from nothing, one run each:** A (intercept only) 335 at beam 1500, 342 at
  1400; W (--whole 0.2) 342 / **442**; --whole 0.1 335; --whole 0.2 --whole-sided 340 / 335; T (--through-depth 10,
  the next-two share ranked through the whole order instead) 346. Five runs end on one 335 route (8 127, 1 171,
  0+9 194, 7 233, 3+5 267, 2+6 309, 4 334). Beam width alone moves a run 7 ticks; no arm beat 335.
  - W at 1400's 442: by tick 200 its best state for 7 was 124 ticks off (A's 16). The clocked chain began the
    leg after a state's target at the target's own place; states that broke 0+9 from the side away from 7 looked
    as good as any and filled the share. **`--whole-sided` (stand()):** that leg from the target's place moved
    toward the fighter as far as it is known to strike from (span/2), or from the fighter where the target is
    already down. Synthetic test added. Sided, the 1400 run came to 335.
  - The 335 against the 317 (same order): 17–18 ticks behind from 1 on (1 at 171 against 153), parallel after.
    The gap is the opening, not the tail. T alone found the 317's opening (8 117, 1 141, 0+9 177) and lost it
    from 7 on (unsided).
- Matrix 2 (14:15): --whole-sided now applies to the --through chain too; T sided and A sided, at 1500 and 1400.
- **Matrix 2 (14:15–15:25):** A sided (--whole-sided on the next-two chain) 365 / 335; T sided 439 / 438.

  | E34's order, one run each | beam 1500 | 1400 |
  |---|---|---|
  | A: --intercept | 335 | 342 |
  | A sided | 365 | 335 |
  | W: --whole 0.2 | 342 | 442 |
  | --whole 0.1 | 335 | |
  | W sided | 340 | 335 |
  | T: --through-depth 10 | 346 | |
  | T sided | 439 | 438 |

  **No arm beat 335; every collapse (438–442) is one leg, to 7, of 103–118 ticks** from the right of the box
  (w14 at (32, −3), ts10 at (23, 54)); A takes 39 from the centre. Sidedness was not the cause.
- **Why (`scratch/pl/b/leg7.py`, `legs.py`): the leg model under the clocked chain is far off, by target.** Over
  every leg of seven routes (the 317, the 376, five arms), actual ticks against the intercept at pace 1.69 (with
  shots): targets 0, 8, 9 0.87–0.96 of it, 4 1.04, 3 and 5 1.2–1.4, **1 2.4, 7 2.9, 6 3.2, 2 4.8**. The leg to 7
  from (32, −3): intercept 47, climbing guide 33, actual 104; from the centre 16 / 12 / 39. The climbing guide is
  lower still, so bounding by it would not help. The underpriced targets are the ones taken after a shot or a
  move that holds the fighter: a leg runs from the last break, and the model prices travel, not the move's end.
  A chain through the whole order sums nine such figures and ranks by where they err most: the share kept the
  states the model priced too low.
- **A regression of E34's own:** on --intercept the clocked chain prices each leg by `onto()` before the known
  legs (`leg()`, the fewest ticks a known route took between two targets), so a search with ways ranks by the
  model even where it has measured the leg.
- --whole and --whole-sided stay in (off by default). B as built is not worth a loop on this course.
- **Learned leg costs (user's choice, 15:35): the data first (`scratch/pl/b/legrows.py`, 14 routes, 13 distinct,
  130 legs).** Leave-one-route-out, each leg's ticks from the last break against the intercept: no correction MAE
  15.3 (median 9); a per-target added offset **9.3 (5.0)**; per pair 9.7; per-target ×  13.5; affine 9.8. But
  how often two legs into one target are put in the right order (5+ ticks apart): 0.61 uncorrected and no
  better with any correction (0.55–0.59); from where the fighter can first act after the break, 0.54. Legs of
  kept routes are survivors (the beam kept the states whose legs went well), so this understates the beam's
  own ranking; it does not show the estimate ranks well either.
- What a per-target offset changes: the clock of a chain's later legs (40% less error), not which of two states
  making for one target is ahead, and not which order is (every order has every target). Per-pair offsets do
  rank orders.
- **The order model already learns its legs** (frame_orders.Costs): measured pairs first (`tried()`, for moving
  targets only a measurement found about where the leg would be), the intercept only for untried pairs, and
  `short`, an offset over every untried pair learned from what they cost over hope. The regression of
  measured legs set aside is the beam's clocked chain alone. Left of "learned leg costs": `short` per target, and
  the beam's chain taking a measured leg in place of the model's.

## Co-break pricing (C, user's choice, 2026-12-20)

The user chose C aimed at order choice over the small leg-cost fixes.

- **Co-breaks on Luigi's course (`scratch/pl/b/cobreak.py`).** Same-tick breaks in the known routes: 0+9 (7–13
  units apart, by a shot from 44–83 off), 2+6 (4–10 apart, struck from 8–18). 3+5 by one shot up to 5 ticks
  apart (30–45 apart). Pairs within 20 units of each other on the tracks: 0+4 from 85 (71 ticks), 5+9 from 106,
  2+5 from 154, 0+9 165–215, 0+1 from 224, 2+6 from 271, 3+5 from 278, 1+9 from 310, 4+6 from 379, among others.
- **`--joint` (69ef60005).** `intercept.joint(a, b, …)`: the first sample at which the two are within 2 × REACH
  (24) of each other and a place is in time for both (the greater of their floods there). frame_orders: the
  estimate (a walk over the order taking one target or two), the chain (from the stand two targets back) and
  the bounded ranking (grows a beginning by two at once) take a pair by one leg where sooner. The exhaustive walk
  is unchanged. Synthetic tests: crossing targets met together at ~47 ticks, never once past; an order with the
  pair adjacent priced as one leg, apart as two, and first in the ranking.
- **Dry run on E34's state** (`frame_orders --dry`, `scratch/pl/c/`): plain's picks 280–300 (top 9,5,4,0,1,8,7,3,2,6
  at chain 280); joint's top six the same 5/9/4 opening family at 277 (plain priced them 292–294). The model hopes
  20–40 ticks under any route found. Estimates there depend on the order the model is asked in (`landed`, set
  by windowed() and read by left_from()): one order's estimate moved 283 → 286 between the runs.
- **What the order model decided in E34:** round 1's three orders only. Rounds 2–5 were passes of the best (due),
  and descents pick neighbours without the model. So an order model change acts on round 1 and nothing after,
  in E34's shape.
- Test (16:55): the joint model's picks searched whole as arm A was (beam 1500, E34's vocabulary): 5,9,4,0,1,8,
  7,3,2,6; 9,5,4,0,1,8,7,3,2,6; 8,9,0,7,3,5,1,4,2,6. Against 335 for E34's order there.
- **The picks searched (16:55–17:50): 5,9,4,0,1,8,7,3,2,6 → 400; 9,5,4,0,… → 407; 8,9,0,7,3,5,1,4,2,6 → 420**,
  against 335 for E34's order. The 400 audited: 9 at 96, 5 at 113, 4 at 140, 0 at 170, every target on its
  own; then 56 ticks to 8 and 38 to 6. Not one of the pairs the model priced was taken: the model hoped 277
  of orders built round pairs the beam has no reason to set up.
- **The beam side (`frame_beam --joint`, `together()`):** a state's ticks through its target and the next may be
  by the one move that takes both (intercept.joint from where the state is, held to the climbing guide for
  either), and on from there on the clock; whichever is sooner. Synthetic test added. frame_orders and
  frame_course pass --joint to every search. Test (17:55): the 400's order and E34's (335), each with --joint.
- **Beam side, results (18:20):** E34's order with --joint 335, the same route as without. The 400's order with
  --joint **453**: still no pair taken (9 93, 5 108, 4 140, 0 168, each alone), then 102 ticks to 3 from the
  top right. Neither side of C moved a route on this course.
- **Where B and C leave it.** Thirteen B runs, three model picks and two C runs: nothing beat 335 for a search
  from nothing on one order, and every new ranking or pricing that moved a run moved it later. The parts these
  rest on, the leg model (how long a fighter takes to a moving target) and now the pair model, price what the
  beam does not do: the routes that work take their pairs by the beam's own finding (E34's 0+9, 2+6 and 3+5 all
  came from searches and passes, not from the model). E34's 317 came from passes of a found order. All of
  --whole, --whole-sided and --joint stay in the code, off by default.

## Popo on Luigi's course with IBG (user's request, 2026-12-20)

The user asked for a clean-slate run with IBG on. Neither reference run uses it, and IBG wouldn't change
either of them, so the bars are the same: RTA ≤317 ticks, TAS ≤302. What IBG could add here: the three moving
flippers hit for 1% with long throws, and in standard play each hit leaves the fighter intangible
for 90 ticks after its next motion change. IBG skips that grant, so two flipper boosts close together become
possible. The search doesn't price boosts on purpose (see "Hazard boosts"); a boost is kept only when a beam
state happens to take one and scores well.

### E35. E34's recipe on the IBG case (started 2026-12-20 18:55)

Case `ice-climbers-on-luigi-ibg-cal-01` was calibrated today: both boots agree, `matched_interval` 240, seed
1526872630 (standard 1526230591). The run uses `local/tour/course-63-ice-climbers-luigi-ibg.sh` under unit
`btt-course-63`. Its command is E34's with nothing changed except the case, the folder and a fresh vocabulary
(`ice-climbers-luigi-ibg-63.pkl`, absent at launch): 28 G cap, 12 h, `--target 301`. The flags added since
E34 (`--whole`, `--joint`) are off by default. Because the seed differs, E34's
deterministic first searches won't repeat; compare E35 with E34's timeline (round 1 at 345 after 2.3 h; 317 at
12.7 h).
- **First searches (all done by 19:38, ~40 min):** 8,0,9,1,7,3,5,6,2,4 → **323** (lane c); the other two lanes
  402 and 460. E34 searched the same order in its round 1 and got 444. The 323 is broken 8,1,0+9,3,7,5,6,2,4
  (replayed): 8 at 117, 1 at 149, 0+9 at 175, 3 at 200, 7 at 210, 5 at 240, 6 at 251, 2 at 292, 4 at 322.
- **The 323 depends on IBG** (`scratch/pl/ibg/hits.py`). It takes four flipper hits: at 112 (1%, at (19, 42)),
  117 (2%), 122 (1%) and 156, in motion 86 each time. The first three come within ten ticks, around the
  first break (116). Replayed on the standard case, the same pads take only the 112 hit and the route doesn't
  finish (outcome 0). The two cases' seeds also differ, so this replay alone can't tell how much of the
  failure comes from the seed; the hits it skips are IBG's to give.
- **Round 1 (21:31, 2.6 h): 304 ticks, 179 frames, timer 2.99.** This beats RTA (≤316) and is 2 ticks short
  of the TAS (≤302). The route came from the 323's pass and is broken in the same order, 8,1,0+9,3,7,5,6,2,4 (replayed):
  8 at 117, 1 at 152, 0+9 at 176, 3 at 198, 7 at 202, 5 at 253, 6 at 267, 2 at 269 and 4 at 303. It takes six flipper hits, at
  112, 115, 117, 120, 153 and 224, four of them within eight ticks.
  Pared (`scratch/pl/ibg/r304-pared.json`), captured as `beam-ice-climbers-luigi-ibg-179-01`: **matched_terminal**
  (304 of 304). Registered. The Lua export waits for the loop's final route. E35 continues (descent 1).

- **Mistake: I first logged both routes' breaks from the search logs' `stages`.** Those ticks mark when any
  state in the beam first reached k breaks, not the kept route's own breaks. Corrected above from replays
  (`sim` `break_order`; ticks as E34's audits). The 304's run notes were corrected the same way. E34's
  audits were already replays.
- **Descent 1 (21:31–00:02):** searching the base again whole gave **303**. Thirteen neighbours were tried and
  none finished sooner. Round 2 is refining the 303.

- **Mistake: E35 was killed for memory at 04:00 (9.1 h of 12, 28 G peak).** I kept E34's 28 G cap, though E34
  peaked at 27.5 G of it, with only 30 G on the host. Round 3's two passes of the 303 ran side by side, each
  halving its states once `tidy.room()` (which reads the cgroup cap) fell under 8 G. Together they still
  reached 28 G. Not resumed: the 3 h left were passes of a route that round 2 had already passed with no
  gain, and descent 4 (2.5 h, 29 asks from the 303) ended on its base. Next loop on this host: 26 G, or
  one pass at a time.
- **E35 final: 303 ticks, 178 frames, timer 2.97** (descent 1's base, 00:02, ~5 h in). Broken
  8,1,0+9,3,7,5,6,2,4: 8 at 117, 1 at 152, 0+9 at 176, 3 at 198, 7 at 202, 5 at 251, 6 at 267, 2 at
  269, 4 at 302. The same six flipper hits as the 304. Pared, captured as `beam-ice-climbers-luigi-ibg-178-01`:
  **matched_terminal** (303 of 303). Registered. Lua `local/lua-out/ice-climbers-luigi-ibg-2-97.lua`,
  outcome verified, with the IBG and Set RNG Seed codes. That is 0.23 s under RTA (3.20) and one frame
  over the TAS (2.95, 177 frames). E34 on the standard case: 317 at 12.7 h.

### Follow-ups after E35 (agreed with the user, 2026-12-21)

The user's thoughts on routing courses with many moving targets: iterate to find the bottleneck, rebuild
around the limiting section, invest earlier to set it up, and route outward from a high-value kernel. These
are thoughts to iterate on, not directives. The user chose the IBG case first (E35's corpus, 304 as the
bar), then the standard case once something gains. Everything stays objective and transferable, with no
semantic labels such as "flipper hit" or "multi-break": bottlenecks and kernels are measured from the
system's own routes, never chosen by an agent. Each follow-up gets a synthetic test before its arm, and
the gate entry of every touched test runs before its commit.

- **F1. Bottleneck map, then a descent queue from it.** The corpus is every route E35's searches wrote: round
  searches, passes and descent tries, each with its break ticks. For each break in the best route, the lag
  is its tick less the earliest tick any corpus route reached the same set of broken targets (the same state
  of the course, reached by another way). The legs ranked by lag are the bottlenecks. First as analysis; if
  the worst leg holds most of the lag, add a descent queue, `lagging`, that asks first for the neighbours
  that move the targets around that leg. Test: a descent from E35's final best with and without the
  queue, at equal hours, one at a time.
- **F2. Measured lookahead at bottlenecks.** B's idea with the search, not the leg model, as judge. At
  the stage before a bottleneck leg, take the cut's most varied states (a few tens) and run a small beam
  from each through the next one or two targets. Keep the states whose measured continuation is soonest.
  Test: fixed-order arms from nothing on E35's final order (beam 1500, as B's matrix), with and without,
  plus a pass of the best.
- **F3. Kernels.** A kernel is a stretch of a corpus route that reaches its set of broken targets
  earliest, by the widest margin over every other corpus route, whatever caused it. Forward: search the rest of the
  course from the kernel's end state, every order of the targets left. Backward: reach the kernel's entry
  (its place and speed at its tick) by prefixes that break other targets before it, the entry being a
  goal priced like a moving target (intercept's floods from a place at a tick). The design is written in
  this log before any code; build and test follow without a further check (the user's choice).

### F1 (2026-12-21, during E35)

- **The map** (`scratch/pl/f1/lag.py`, routes replayed; E35's 31 routes so far): the 304 is 1 tick behind the
  soonest the corpus has all ten (the 303). Lag builds over legs to 1 (+7), 3 (+10), 5 (+15) and 6 (+13), and
  peaks at 28 with eight targets down (266 against 238). No one leg holds most of it, so the plan's leg queue
  isn't indicated as written.
- **The comparison needs the same set.** A first version ranked neighbours by any state on their way that
  the corpus had sooner than the base had as many targets. It put ten asks on "9 alone at 88 against 8
  alone at 116": different sets of targets down are different courses left, and comparing them needs a
  model. Only the same set reached sooner by another order needs none.
- **Built: `order_descent --known`** (loop: `--descend-known`, the loop's own folder). The corpus is
  every search log's stages: each stage's first tick, as the set of the order's first k targets, and the
  order that had it. Where some search had the base's first k targets down sooner by another order, the
  descent asks for that order followed by the base's rest. Such an order may be several moves from the base,
  and it's asked first in each round of the queues, at most 10 (`KNOWN`). The search judges it as usual,
  from the base's frontier where they part. Synthetic test `test_order_descent.py` (gate entry
  `order_descent`).
- On E35's descent 1 as it stood, it asks one order (8,1,9,0,…). On E34's folder, read at its end, it asks
  2–4 a base. That's hindsight: those folders hold searches that came later.

### F3 design (2026-12-21, before code)

**What counts as a kernel, with no model.** Any route a search wrote (complete or reached) is replayed,
and each of its breaks is a state: the set of targets down, the tick, and the route to there. Different
sets of targets down are different courses left, so only states with the same set are compared. A
kernel is the earliest route-backed state for its set S: the soonest the system has had exactly those
targets down, whatever got it there (a shot, a pass, two targets in one move, a hit off a hazard).
Every kernel has a route that reaches it.

**F3a, forward (built first).** From each kernel with two or three targets left, search every order of
those targets from the kernel's route at its tick (`frame_beam --route R --from-tick t --order …`, which
keeps R's inputs before t). Settings and frozen vocabulary are the loop's. The result is the soonest
completion known from that kernel. This generalises the descent's `--suffixes`, which only finishes a
neighbour that led the base with the base's own set, to every kernel in the corpus. The arm runs every
kernel on E35's corpus at its end, and a finish sooner than E35's best is captured.
The cost is about 2–6 searches per kernel, each over 40–80 ticks.

**F3b, backward (only if F3a or the data say kernels matter).** A kernel's stretch is fixed in time
(the targets and flippers move on fixed tracks), so it can be met like a moving target. Its entry, the
place and speed at the tick its stretch begins, becomes a goal priced by intercept's floods from a
place at a tick. A search reaches that entry by any targets first (a different S'), then runs the
stretch's targets on from there. The stretch's inputs can't be replayed from a different state, so the
search finds the stretch again from where it meets the entry. This needs a goal kind the beam doesn't
have yet; the design is to be written in full before any code.

### F2 results (2026-12-21)

Harness `scratch/pl/f2/lookahead.py`, unit `btt-f2` (26 G, 17 G peak, 46 min). The source is descent 1's base
frontier, stage 7 (tick 237, before target 5), from the search that found the 303. Of its 8277 states, 1393
have six down. The harness picks 24 of those, each farthest from those picked before it by place and speed,
and searches each alone (beam 300) to `--until`. It keeps the 4 soonest and runs a full beam (1500, the
303's settings and frozen vocabulary) from those alone.
- **Control, the whole frontier: 303**, the 303 again to the tick (the search is deterministic).
- **Two targets ahead (to 8 down): 301 ticks, 176 frames, timer 2.93. That beats the TAS (2.95) by a frame.**
  Kept states measured 238, 246, 249, 249. Broken 8,1,0+9,3,7,5,6,2,4: 5 at 252, 6 at 253, 2 at 266, 4 at
  300 (the 303: 5 at 251, 6 at 267, 2 at 269, 4 at 302). The same six flipper hits. Pared, captured as
  `beam-ice-climbers-luigi-ibg-176-01`: **matched_terminal** (301 of 301). Registered. Lua
  `local/lua-out/ice-climbers-luigi-ibg-2-93.lua`, outcome verified.
- **To the end (four ahead): 303.** Kept states measured 305, 309, 314, 315 (beam 300 each to the end).
- **What this does and doesn't show.** One gain, from one frontier. The two arms kept different states (only
  node 187 is in both), and the arm measured further ended later. The gain may come from the measurement
  or from narrowing the beam to a few varied states. Control next: four of the same 24 picks at random,
  three draws, and the measured arm with 8 kept.
- **Controls (04:51–05:09):** four of the same 24 picks at random, none measured: **304, 330, 315** (seeds 1–3).
  The measured arm keeping 8: **301** (the same route). So narrowing alone loses (every draw is later than the
  whole frontier's 303), and keeping the states measured soonest over two targets gains. Measuring to the
  end with a beam of 300 kept other states and didn't gain. A narrow beam over four targets is a poorer
  measure than over two.
- Next: the same at every other stage of this search (3–9), to see whether the gain is local to the
  bottleneck the map named (stage 7) or general.
- **Stage sweep (05:10–07:15), two ahead, 4 kept, against the 303:** stage 3 **330**, 4 **355**, 5 **327**,
  6 **318**, 7 **301**, 9 **310**. Stage 8 shares stage 7's frontier, because 5 and 6 first fell on one tick
  (238), so the 301 is that stage's test too. (The harness crashed there; it now looks ahead from the states
  with the most targets down short of the stage.) Only the stage the map named gains. Narrowing to four
  states early costs the beam its spread for every target after, so this lookahead belongs at a
  bottleneck, not everywhere.
- **Transfer queued, standard case:** E34's descent-4 base (322, the order of E34's 317), whose map puts the
  largest leg lag into target 7 (stage 5, +15) and the next into 2 (stage 8, +6). Arms: stage 5 with a
  control, then stage 8.
- **Transfer, standard case (07:15–07:58):** control (whole frontier) **322**, E34's base again to the tick.
  Stage 5 (the largest leg lag): **327**, with kept states measured 227, 227, 229, 231. Stage 8: **322**.
  No gain. **Where F2 stands:** at the stages the map names, one gain (IBG stage 7, 303 → 301, which
  beats the TAS), one tie and one loss. Every stage it didn't name lost. At the stage that gained,
  random picks lost three times out of three. A real effect there, not yet a method. Not built into the
  loop; the harness stays in scratch.

### F3a results (2026-12-21, 07:59–08:17)

`scratch/pl/f3/forward.py` read 393 routes (E35 and F2's), 56 states and 9 kernels with 2–3 left, earliest
first: 238 with 8,1,0,9,3,7,5 and with 5+6 down, 242, 247, 253, 257, 261, 263 and 266. Their remaining
targets in every order gave 46 searches, each from the kernel's route at its tick, beam 1500, every
stage due by 299. **None finished in time**: each was late by tick 300, most a target or two short. The
earliest state of a set isn't a good place to go on from. The 238 with 5 and 6 down is the state the
303's search had and couldn't finish from, as F1 and F2 had found. Being soonest to a set leaves out where
the fighter is. So F3b, which needs kernels to matter, isn't built. Kernels may still matter defined
another way; the next definition would need data, not a guess.

### F1 test (started 2026-12-21 08:20)

`scratch/pl/f1d/run.sh`, unit `btt-f1d` (26 G). Two descents from the 301's order (8,1,0,9,3,7,5,6,2,4), each
with E35's descent settings (2.5 h, arena 30, 3 jobs, `--turned 6 --stale 15 --both --suffixes`, the same
three ways led by the 301, E35's vocabulary frozen), one after the other. The first is plain; the second
adds `--known` with E35's, F2's and F3a's folders as its corpus.
- **Mistake: the first try was killed for memory at 10:14** (26 G, after 1.9 h and 6 asks). I lowered the
  cap to 26 G but kept E35's three searches at once, without checking a descent's peak. Its base gave 301
  again. Restarted 10:16 with two searches at once in both arms (`--jobs 2`), otherwise unchanged; the
  partial run is kept as `f1d/plain-oom`.
- **F1 test result (10:15–15:15, peak 25.9 G of 26):** plain **301**, 9 asks, no better; `--known` **301**, 9
  asks, no better. The corpus offered one known order (8,1,9,0,3,7,5,6,2,4: the corpus had 0, 1, 8 and 9 down by
  that order sooner than the base's own stage-4 tick). It kept pace to 8 down (239 against 238)
  and was given up at target 2 (267 against 259). **No gain.** On this corpus the same-set comparison finds
  almost nothing: nearly every route in it descends from the 301's order, so its states are the base's own.
  The queue stays in the code, off by default; it needs a corpus of different orders to say anything.

### Where the follow-ups leave Popo on Luigi's course (IBG)

**301 (2.93) beats the TAS (2.95), found by F2's measured lookahead at the stage F1's map named.** The
controls show that measuring there gains where random picks lose; it is not yet a method (one gain, one tie
and one loss at mapped stages, none on the standard case). F1's queue and F3a found nothing. F3b isn't
built. Two memory kills (E35 at 28 G, the first F1 try at 26 G with three jobs): this host's searches need a
measured peak before a cap is chosen.

### F2 again, on the 301 (2026-12-21 20:03–20:48)

The user chose step 1: map the 301's own search (the F1 test's plain base, the 301 again, frontiers saved)
and look ahead at its bottlenecks. The map: the largest leg lag is still into target 5 (stage 7, +13), then
into 3 (stage 5, +10). On host-24 (the user's steered-RNG commits; host-23 is refused by the arena):
control (whole frontier) **301**, the same route. Stage 7 **301**, kept 238, 246, 249, 249. Stage 5 **312**.
**No gain: the lookahead took one step and doesn't repeat.** Its tally at mapped stages: one gain, two ties,
two losses.

## Game & Watch on Luigi's and Ganondorf's courses (user's choice, 2026-12-21)

The user wants transfer tests for map plus lookahead: a new fighter on Luigi's course, then Ganondorf's
course. Settings: IBG on with steered RNG (Chef's arc; leaving Judge's roll out is intentional). TAS 2.55 on
Luigi's (153 frames: ≤278 ticks to match, ≤277 to beat) and 3.72 on Ganondorf's. Both are in
`runs/records.json`. Cases `game-and-watch-on-luigi-ibg-rng-cal-01` and `-ganondorf-ibg-rng-cal-01`: both
boots agree, `matched_interval` 240. **Shorter loops (agreed):** on E35, E34 and E29 almost every gain came
by about 5–6 h (E35 nothing after 5 h; E34 6 ticks after 5.5 h; E29 408 at 6 h). So each loop gets
`--hours 5.5`, enough for round 1, the first descent (whose base saves the frontiers F2 needs) and its
refinement, then map and lookahead.

### E36. Game & Watch on Luigi's course, IBG, steered (started 2026-12-21 20:50)

`local/tour/course-64-game-and-watch-luigi-ibg.sh`, unit `btt-course-64`: E35's command on the G&W case, host-24,
fresh vocabulary, `--hours 5.5`, `--descend-jobs 2`, 26 G, `--target 277`.
- **E36 ended 02:26 (5.6 h, 25.8 G peak of 26): 341 ticks, 216 frames, 3.60**, against the TAS's 2.55 (153 frames).
  First searches (50 min): 8,9,0,1,4,6,3,2,5,7 → 343; 3,7,0,2,5,6,4,1,9,8 → 355; 1,7,5,2,0,8,9,4,6,3 → 387.
  Round 1 (3.8 h, twice E35's) refined 343 → 341 (order 8,0,9,4,1,6,2,5,3,7) and 355 → 351. Round 2
  (1.8 h) kept nothing sooner. No descent fit in 5.5 h. So for F2, the 341's order was searched once
  with its frontiers saved (`scratch/gw/f2/base.sh`, the loop's settings, the 341 as its way).
- **F2 on E36 (02:56–03:50).** The 341's order was searched once with frontiers saved (341 again). **The route
  map is flat**: its 15-route corpus (no descents) has no state sooner than the 341's own, so it names
  nothing. The map needs the varied routes descents leave. The search's own first ticks were used instead,
  where the beam had k targets down against where the route did. Those are where E35's bottleneck also
  showed (238 against 267). Lag grows most into target 1 (stage 5: 223 against 241) and into 5 (stage 8: 271
  against 286). Control **341**; stage 5 **343** (kept measured 264–270); stage 8 **352**. **No gain: F2
  doesn't carry over to Game & Watch here.** At mapped stages so far: 1 gain, 2 ties, 4 losses.
- **F2 on E29's 408 (Ganondorf's course, standard; descent-4 base frontiers; host-24; 03:55–04:47).** Map: the
  largest leg lag is into target 1 (stage 2, +10; the beam had it at 135, the route at 150), then into 4 (stage
  7, +6). Control **408** (E29's base again, on today's build). Stage 2 **408**; stage 7 **408**. No gain.
  **F2 at mapped stages, all pairings: 1 gain (Popo IBG stage 7), 4 ties, 4 losses.** The 301 stands as
  F2's one result; as a method it doesn't transfer to another fighter or another course.

### E37. Game & Watch on Ganondorf's course, IBG, steered (started 2026-12-22 04:50)

`local/tour/course-65-game-and-watch-ganondorf-ibg.sh`, unit `btt-course-65`: E36's command on the
`game-and-watch-on-ganondorf-ibg-rng-cal-01` case, fresh vocabulary, 5.5 h, 26 G, `--target 347` (the TAS's
3.72 is 223 frames, 348 ticks).
- **E37 stopped by the user at 6.0 h (10:50): 369 ticks, 244 frames, timer 4.06**, against the TAS's 3.72
  (348 ticks). First searches (~1 h): 0,7,5,1,8,6,2,9,3,4 → 379; 1,5,0,4,6,2,9,3,8,7 → 413; 4,1,5,7,8,6,2,9,3,0
  → 421. Round 1 (1.8 h) passed the 379 to **369**, broken 0,1,5,7,8,2+6,9,3,4: 0 at 88, 1 at 144, 5 at 148,
  7 at 164, 8 at 223, 2+6 at 311 (an 88-tick leg), 9 at 336, 3 at 350, 4 at 368. Rounds 2 and 3 (4.2 h) kept
  nothing sooner, and no descent ran. The user stopped it here: long stretches of rounds without gain
  suggest a local minimum, and variance or noise should be tried to get out of one (a follow-up to
  consider). Pared, captured as `beam-game-and-watch-ganondorf-ibg-244-01`: **matched_terminal** (369 of 369).
  Registered. As for E36, the 369's order is searched once with its frontiers saved for map and lookahead.
- **F2 on E37 (11:50–13:14).** The 369's order was searched once with frontiers saved (369 again). The route
  map (66 routes, the moves of rounds 2–3) puts the largest leg lag into target 1 (stage 2, +10). The
  search's own first ticks put it at stage 6 (258 against the route's 311). Control **369**; stage 2
  **412**; stage 6 **387**.

### Conclusion of the transfer test (2026-12-22)

| Pairing | Mapped stages | Result against its control |
|---|---|---|
| Popo, Luigi's, IBG (303, then 301) | 3 | 1 gain (303 → 301), 1 tie, 1 loss |
| Popo, Luigi's, standard (E34's 322) | 2 | 1 tie, 1 loss |
| G&W, Luigi's, IBG (341) | 2 | 2 losses |
| Ganondorf, his own course (E29's 408) | 2 | 2 ties |
| G&W, Ganondorf's, IBG (369) | 2 | 2 losses |

**F2 at mapped stages: 1 gain, 4 ties, 6 losses. It doesn't transfer to another fighter or course, and on
the course where it gained it gave one step and no more.** At the one stage that gained, measured picks
beat random picks three times out of three, so the measurement did something there. But narrowing the
beam to a few states costs it the spread it needs everywhere else. The harness stays in scratch, and
nothing of F2 goes into the loop.

What these runs did show:
- IBG with flipper chains gave Popo's 301 (beats the TAS).
- Loops reach most of their result in 2–5 h.
- E36 and E37 stalled after round 1 (341 against TAS 278; 369 against 348) and spent their later rounds on
  passes that gained nothing. The user reads such stalls as a local minimum to escape with variance or
  noise; that's the proposed next direction.

## Ranking noise and search speed (user's choice, 2026-12-23)

The user chose ranking noise as a cheap experiment against stalls, and asked that search speed and
throughput be looked at critically too: faster high-level results may help search everywhere.

**Noise already exists as `frame_beam --soft`.** An extra share of the beam is drawn at random from a group's
states not kept, each weighted e^(−ticks behind the best through its next targets / `--heat`), seeded by
`--seed`. It was tried once before on a single opening (navigation history) and never against a stall.
So the test needs no code: E37's stalled 369 is searched again as its base was (`scratch/gw/g2/base.sh`,
369 at seed 0), first with `--seed 1` alone (does the seed change anything without soft?), then `--soft 0.2`
at heat 25 and 50, seeds 1–3 each (`scratch/gw/noise/run.sh`, unit `btt-noise`, one at a time; a search
peaks at 12–13 G).

**Where a search's time goes** (seven logs: E35, E36, E37, F2, E29). Settling (following each committed
state to where it can act, 3–5 ways) is 60–75% of every search; expanding 12–20%; keeping and rerooting
little. A cProfile of the 301's kept arm (257 s, main process): 88 s waiting on workers (`epoll`);
about 55 s decoding their replies (`arena.state_of` 7.8 M calls, `_parse`, `unpack_from`, `format`); 21 s
sending and `madvise`; the rest is `expand`, `settle`, `physical` and `cell_key`. **The director is the
bottleneck.** While it decodes and ranks, the 30 workers wait. A base search used about 19 of the 32 cores
on average (8.9 CPU-h in 28 min), E35 about 22. Overlapping that work could give up to about 1.5×. A change
there must leave a search's result and expansion count the same (to be tested on the 301's arm).
- **Noise results (08:55–12:24), E37's 369 order searched again as its base was (369 at seed 0):** `--seed 1`
  alone **369** (1333 s). `--soft 0.2 --heat 25`, seeds 1–3: **365, 352, 366** (1741–1919 s). `--heat 50`:
  **355, 364, 363**. **Six of six below 369**, by 4 to 17 ticks, at about 40% more time. The 352 (227 frames,
  timer 3.78, the TAS 3.72) breaks 0,1,5,7,4,8,2+6,9,3: 0 at 88, 1 at 147, 5 at 153, 7 at 161, **4 at 203 on
  the way** (the 369 left it last), 8 at 212, 2+6 at 311, 9 at 335, 3 at 351. Pared, captured as
  `beam-game-and-watch-ganondorf-ibg-227-01`: **matched_terminal** (352 of 352). Registered.
- **Control needed:** `--soft 0.2` keeps 20% more states, so a plain beam of 1800 (1500 + 20%) is run. Then
  noise on E36's stalled 341 (heat 25, seeds 1–3, with its own seed-1 control) for transfer
  (`scratch/gw/noise/run2.sh`, unit `btt-noise2`).
- **Controls and transfer (13:12–16:09).** The 369 at **beam 1800**, no noise: **369** (1560 s). Keeping 20%
  more states gains nothing; the noise is what gained. E36's 341 order searched again as its base was:
  `--seed 1` alone **341** (1771 s); noise at heat 25, seeds 1–3: **341, 341, 341** (2222–2753 s). **No gain
  there.**
- **Where noise stands:** on E37's stalled search it gained six of six, 4 to 17 ticks, against a seed control
  and a width control. On E36's it gained none of three. A real effect, and the first of these follow-ups
  that moved a search on a second fighter. But one stall of two, so not yet a general escape. Costs about
  40% more time per search (more states drawn, then followed).
- **Stall escape built (`frame_course --noise N`, off by default, commit dae7a0bc4).** After a round that keeps
  nothing, the best order is searched again with `--soft`/`--heat` (defaults 0.2, 25) and seeds 1..N, one at a
  time on the whole arena. Anything sooner is refined and kept. A best is noised once. It has a synthetic test in
  `test_frame_course.py`, but no real loop has used it yet.

**Mistake: "the director is the bottleneck" above is wrong.** cProfile inflated per-call costs. A leaner
`state_of` (bound defaults, no per-record dict building beyond the fields) timed on the 301's arm, twice each,
alternating: old 227.4 and 229.1 s, new 228.2 and 227.7 s, with the same route (hash 7ba74d4d58f74a30) and
5418430 expansions in all four. No gain, reverted. A wall-clock sampler (`scratch/perf/sampler.py`, the main
thread's stack every 5 ms, 228 s, 31212 samples) puts **156 s of the 228 in `select`, waiting on workers**,
139 s of it inside settle's programs. The director's own work (expand, cell keys, decoding, release, cut,
scores) is about 72 s. So workers are the critical path most of the time. Yet they are 45% busy overall
(3100 worker CPU-s over 30 × 228), about 20 of 30 even while the director waits. Each `Arena.run` waits for its
slowest batch, and batches are cut by payload bytes, while a settle program runs 1 to 90 ticks. The bounds:
perfect balance alone would take the wait from 156 s to about 103 s (3100 / 30); that plus overlapping the
director's 72 s gives about 105 s, **2.2× at most** on this arm with the same work.

**Width sweep, with ways (`scratch/perf/width/run.sh`, 16:30–19:09).** One order searched whole from the origin
with the ways its loop had (which include the route it re-finds), wall time and ticks:

| | 1500 | 1000 | 500 | 1500, `--steers 3` |
|---|---|---|---|---|
| G&W, Ganondorf's (369 order) | 369, 1338 s | 369, 1013 s | 369, 569 s | 369, 1253 s |
| Popo, Luigi's, IBG (303 order) | 304, 1890 s | 302, 1339 s | 304, 629 s | 302, 1601 s |

In this regime (a pass over a known route) a beam of 500 loses nothing at a third of the time, and 1000 or
three steers found 302 where 1500 found 304. Width does not order results here. But the ways held the answer,
so this says nothing about discovery. A control without ways (G&W 1500/1000/500, Popo 1500/500) is running
(`width/run2.sh`, unit `btt-width2`), then a scheduling trace of the 301's arm, fixed shares against guided
(shrinking) ones (`perf/sched.py`, unit `btt-sched`).

**Width without ways (`width/run2.sh`, 19:14–20:13).** The same orders searched as a first search is, no ways:

| | 1500 | 1000 | 500 |
|---|---|---|---|
| G&W, Ganondorf's | **351**, 695 s | 385, 618 s | 355, 282 s |
| Popo, Luigi's, IBG | 350, 886 s | – | 370, 349 s |

- **In discovery, width is not monotone and is not free.** On G&W, 500 came within 4 ticks of 1500 at 40% of
  the time, while 1000 was 34 behind. On Popo, 500 was 20 behind. Single searches: the spread between settings
  is as large as noise's spread between seeds.
- **Ways roughly double a search's time:** G&W 1338 s with ways against 695 s without; Popo 1890 against 886.
  They paid off on Popo (304 against 350). On G&W they cost both time and ticks: the no-ways search found
  **351**, where the same order with ways re-found 369. This used E37's final tables. E37's round 1 searched
  this order with ways and earlier tables, so the two differences are confounded.
- **The 351** (226 frames, timer 3.77, TAS 3.72) breaks in the 352's order, 0,1,5,7,4,8,2+6,9,3: 0 at 88,
  1 at 149, 5 at 153, 7 at 162, 4 at 213, 8 at 225, 2+6 at 308, 9 at 330, 3 at 350. Pared, captured as
  `beam-game-and-watch-ganondorf-ibg-226-01`: **matched_terminal** (351 of 351). Registered. Lua
  `local/lua-out/game-and-watch-ganondorf-ibg-3-77.lua`, outcome verified.

**Scheduling (`perf/sched.py`, a traced copy of `Arena.run`, 20:13–20:17).** The 301's arm, twice each,
alternating; same route all four times:

| | wall | settle programs busy | after the last batch went out (N) | batches (N) |
|---|---|---|---|---|
| fixed shares (as committed) | 228.8, 228.5 s | 82% | 33 s | 14707 |
| guided (a share of what is left / 2 workers, floor 1/32) | 223.1, 222.7 s | 90% | 11 s | 24992 |

Expanding's calls (B) are 55% busy either way: their 5.4 M replies of 182 bytes (1 GB) are read and decoded by
the director while workers wait for their next share. Keeping's calls (K) are 84%. Guided batches are
committed (987e9fb3b); gate entries arena and frame_beam pass, and the committed code gives the same route
in 223.2 s. **That is 2.7%**: within a call the workers were already mostly busy. Most of the idle capacity is
the director's 72 s between calls, when no request is out.

**Mistake: the 2.2× bound above counted 32 hardware threads as 32 cores.** The host is a 16-core Ryzen 9 9950X3D
with SMT, and a worker's CPU-seconds on a shared core do less work. **Concurrent searches
(`perf/pair.sh`, 20:31–20:41):** two copies of the 301's arm at once, 15 workers each (as the loop's later rounds
split the arena), took **311 s for both**, against 446 s one after the other: **1.43× throughput**, each search
1.39× slower. With 30 workers each (60 on 32 threads), 313 s: oversubscribing gains nothing, and each search used
3470 CPU-s against 2950 at 15 workers. The same route all four times; peak 16.8 G for the pair (an arm from a
frontier; whole searches peak at 12–13 G each).

### Speed item 3: director/worker overlap (design, for the user's decision)

Within one search, a tick's work is a chain: expand (B), settle and promise (N), scores and cut, keep (K) and
release. Each needs the whole of the one before. Expanding's children are lodged two to a cell across every
parent, and only the survivors are settled. Settling every child as its reply arrives would mean
speculation: rollouts for children lodging would drop. N is already 90% busy and the cores are shared, so
speculation would slow it. The director's own 72 s (release 8, scores' pool 6.5, decoding B replies about 10,
building and parsing requests about 15, cell keys and the rest) can be cut, not overlapped. The cuts in view:
release folded into the workers' next request (about 3%) and slimmer B replies (part of 27 s at 55% busy).
**About 10% on a lone search, at some cost in complexity.** The cores, not the director, are the ceiling for
anything bigger.

What moves throughput instead, ranked by measured size:
1. **Narrower beams where a route is known** (refinement passes): 500 re-found both routes at a third of the
   time (369 and 304; one search each). Needs a loop A/B before it is a default.
2. **Two searches at once on half arenas** where the loop now runs one on the whole arena (round 1's picks,
   `--noise` seeds, F2 arms): 1.43× throughput. Memory caps it: two whole searches peak at 24–26 G against the
   26 G cap, so it needs a measured peak first.
3. **Worker-side cost** (the native per-tick step, its state hash and undo): every search scales with it. It
   has not been profiled since 11-28 (`profiling-without-perf`: the LD_PRELOAD sampler).
Not proposed: oversubscribing (measured no gain) and speculative settling (adds work to busy cores).

### Width A/B, worker profile and Peach on Luigi's course (user's choice, 2026-12-23)

**Correction:** the width sweep above was called "a pass over a known route". It was not the loop's refinement pass
(`--route --band 2`, beam 1000) but a whole-order search with the best route among its ways, which is what descent
bases, round searches of the best order and `--noise` seeds are. Refinement passes at 500 are untested.

**Plan (agreed).** Stage 1: 14 loop searches of E35, E36 and E37, rebuilt from their logs (`perf/ab1/rebuild.py`,
checked by parsing back to the recorded arguments), each at its loop width and at 500, with 30 workers and the
loop's final vocabulary frozen. It records ticks or given up, wall time and memory peak (unit `btt-ab1`). Stage 2:
two loops of 3 h from scratch, today's widths against the narrow ones that held, on G&W/Ganondorf's and then
Peach/Luigi's. **Rule fixed beforehand:** narrow becomes the default only if it reaches the wide loop's best in half
the time or less, or beats it, on both pairings.

**Peach on Luigi's course** (IBG and steered pull, user's choice; TAS 2.45, RTA 2.90, from the user):
`peach-on-luigi-ibg-rng-cal-01` is `matched_interval` over 240 ticks. A shakedown (the loop's first round only, fresh
vocabulary, `tour/course-66-peach-luigi-ibg-shake.sh`, unit `btt-shake`) started 21:22, before stage 1.

**Worker profile (perf, the 301's arm, 21:11–21:22; `perf/prof`).** 3647 CPU-s in 223.6 s, 376 of them the
kernel's. 2.27 instructions a cycle: compute, not memory stalls. Share of worker samples (flat profile, 1.8 M samples
over all processes; grouped by function name, so approximate):

| | share |
|---|---|
| animation, joints, matrices | 27% |
| collision with the course | 24% |
| math (sin, cos, sqrt) | 9% |
| hit collision, items, fighter, course, other game code | 18% |
| **kernel: page faults, allocation, their lock** | **8%** |
| **diagnostics and emitters** | **5.6%** |
| kernel: written-page scan | 3% |
| arena copies (undo, load, save) | 3% |
| **archive parsed at each motion change** (`ftData_80085CD8`) | **2.5%** |
| state record and hash | 0.6% |

- **The simulation is flat** (largest function 5.7%, `mpRemap2d`), so only the compiler can speed it broadly.
- **The faults are mostly keeps.** Call stacks put nearly all fault time in `save`'s copy, and 125 M faults over
  249 k keeps is about 500 each, a whole image. `Arena.release` gives a slot's pages back (`MADV_REMOVE`), so the
  next keep has the kernel allocate them all again, under one lock (4.2% of samples alone). The director also spends
  7.8 s of its wall time making those calls.
- Call-graph shares are not quoted: unwinding breaks at the arena's own stack. Only callers were read from it.
- The scan and undo that led in November are now about 6% together.

**Peach shakedown (21:22–23:27, stopped once it had answered; `course-66`).** Three first searches from a fresh
vocabulary, the loop's own orders, 10 workers each: **426** (3585 s), **481** (4616 s), **509** (4411 s). TAS 272, RTA 299.
Peak 25.0 GiB for the three, under a 26 GiB cap: no room to spare. The 426 (301 frames, 5.01) is
**matched_terminal** (426 of 426) and registered as `beam-peach-luigi-ibg-301-01`; Lua
`local/lua-out/peach-luigi-ibg-5-01.lua`, outcome verified. It makes no pull. The re-searches were cut
short, so nothing is known of what ways do here. Test builds ran on two low-priority threads during it, so its times are approximate.
- **Bug: the search cannot ask for a Bob-omb from a full-down press.** `rng_steer.steered` asks at stick (24, -80),
  meaning to land at 23 of 80. It truncates to 22, inside the deadzone, and an ordinary turnip comes. Scanned natively
  (`scratch/peach/scan.py`): from full down, 25–26 is the Bob-omb, 27–36 Mr. Saturn, 40 and up the Beam Sword.
  Mr. Saturn and the sword are asked rightly. The same on `peach-on-peach-rng-cal-01`. Not yet checked in Dolphin.
- **Gap: throws have no price.** The shot survey found 0 places for Peach. It presses a special and follows what flies,
  and a pull leaves the item in her hand. The search can throw but is led to no throw.

**Speed changes written, not timed (branch `research/worker-speed`, 048526cee; unit `btt-speed`, after stage 1).** Arena
slots keep their pages; quiet ticks skip printing-only work (every check that can stop a run stays, so less than the
5.6%); and a profile-guided build, trained on 41 registered runs with Popo/Luigi's (the timed pairing) held out. Full
observations of 24 runs, one a pairing, are the same bytes from both new builds as from host-24. The arena's own branches
cannot train a build: undo takes back the counters with the rest of memory.

### Peach's items (user's choice, 2026-12-23): fixes, and the throw design for the user's decision

**Written on `research/peach-items` (worktree), to be built, gated and captured once the queued runs end:**
- The Bob-omb is asked for from any press (X worked out from Y; 25 from full down).
- **Thrown items survive landing** (user's request). `it_8026DDFC` and `it_8026DE98` destroy a thrown item on its *first*
  floor contact if `HSD_Randi(4) == 0` (ItCo.dat x48 = 0x44), and always on its fourth throw. The code
  (`0426DE60 4800001C`, `0426DEFC 4800001C`) keeps the draw and passes over its zero, so a seed can replace it later. The
  fourth-throw rule stays. The code moves the boot seed: new calibrations, and the 426 captured again.

**Measured natively (host-24, `scratch/peach/fly.py`, `sword.py`, `throws.py`, `probe.py`):**
- **The search cannot throw a Beam Sword.** A swings it; Z throws it, and the search's buttons are none, X, A, B, L.
- One sword throw from the start broke **three** targets: 4 at 44, 1 at 82, 9 at 91 ticks (air, forward). Peach can act
  again after 23. Another broke three over 214 ticks. Swords were still out after 700.
- **Strong and tilt throws are told apart by how long the stick has been held** (user's point, confirmed): on the ground a
  tap within 3 ticks is strong and 4 or more is not; in the air the change falls between 6 and 10. Turnip, up from the
  ground: 2.60 against 1.86 units a tick. In the air with no direction, Z drops the item and A throws it forward. On the ground a held
  direction also starts a dash or a jump, which is a throw of its own.
- **A partial stick is the other way to a tilt throw** (user's correction; `scratch/peach/tilt.py`, A pressed on the stick's first
  tick). On the ground, of 80: sideways 24 to 62 is a tilt and 64 up is strong; up and down, 24 to 52 and 54 up. The search's
  half sticks (40) give all four ground tilts at once. In the air it does not carry over: any fresh stick of 24 or more threw strong,
  and only the forward tilt comes without holding (A with no direction). Back, up and down tilts in the air were seen only with the
  direction held first, 10 ticks but not 6.
- **Bomb-boost works natively:** a Bob-omb thrown down from 4 to 16 units up hits Peach after 11 to 13 ticks (25%), and she rises
  to 15 to 22 above the floor.
- Peach can be placed anywhere with an item in hand and throws it from there.

**Design.** Nothing names an item to the search; each is known by what its throws are measured to do.
1. *Buttons.* Z joins the pads, tried only from a state that holds an item, so every other fighter's search is as it was.
2. *Telling states apart.* While an item is held: which item (in the vocabulary's kind and the cell) and whether the
   stick's tap is fresh on each axis (in the cell), since those decide what a throw does. On the ground the half sticks reach both
   kinds from any state; the tap matters for the air's tilts and for a full stick already held.
3. *Throw survey.* From a base state per item in hand, the shot survey's grid with each throw as a "special": strong, tilt (half stick on the ground, held in the air),
   forward, back, up, down, drop. Followed until the item is spent or settles, not 150 ticks.
4. *Pricing.* Every target here moves. A break before the first bounce is kept relative to the target, as shots are. One after a
   bounce depends on the terrain, so it is kept by place and time and surveyed at sample ticks across a run. A state
   without the item also pays for the pull.
5. *Following.* An item in flight is already credited with what it will break, several targets too; the 120-tick look-ahead
   grows to cover the sword.
6. *Bomb-boost, after 1–5.* The launch survey (where a hit throws the fighter) run with a Bob-omb in hand.

**Mistake: first searches were rebuilt with a trained, frozen vocabulary (stage 1 of the width A/B, found 23:50).** A loop's
first-round searches start with no kinds learned and learn as they go. The rebuild forced `--frozen` and the loop's final
vocabulary on every search. The first pair's wide run showed it: E35's first search of 8,0,9,1,7,3,5,6,2,4 came to **323**
with 43.0 M expansions, and rebuilt so to **455** with 19.9 M. (The build differs too, host-23 against host-24.)
- **Stage 1:** 7 of the 14 were affected, all round searches. Descents and refinement passes run frozen in the loop, and
  Popo's and E36's pass still have the very vocabulary they ran with (E37's pass has the loop's final one). The queue was rewritten (`ab1/run2.sh`, `list2.txt`): first
  searches begin from the surveys alone and learn, repeat searches go on from what the first at the same width learned, and the
  moved-order search learns from the loop's final vocabulary. The first pair is kept as what a frozen vocabulary does.
- **"Width without ways" above has the same fault.** Those searches (G&W 351, 385, 355; Popo 350, 370) also ran frozen on
  final vocabularies. They compare widths under conditions no loop uses, and say nothing yet of discovery. The G&W 351 itself
  stands: it is captured and matched.
- **To follow up:** one search, but 132 ticks is a lot. A trained vocabulary halves a search's work and may be pruning
  inputs it needs. Descents, passes and `--noise` all run frozen.
- **Wrong (12-24, 01:30): the vocabulary's kinds were not the cause.** Rebuilt to learn from nothing, the same search came to
  **451**, about the frozen 455, at 2.7 times the work. All three rebuilt first searches part from their originals by tick 100,
  G&W's too (347 for 343, 384 for 379), which ran on this same build. What they share is my reset vocabulary: it dropped the
  kinds and kept the shots searches had learned (540 places for Popo, whose survey found none). Queued after stage 1
  (`ab1/why.sh`): the search with those dropped, and on E35's own code and build, to tell that from a regression.

**Peach, design steps 1 and 2 written (`research/peach-items`, d494dea16), not yet built.** Z joins the buttons of a fighter that
comes by items (Peach alone so far). The state record gains the item in hand and whether a throw now would be strong; kinds,
cells and niches tell states apart by them. With nothing in hand every one of those is what it was.

**Stage 1, first searches so far (01:34).** Learning from the surveys, wide (1500) against 500:

| | 1500 | 500 |
|---|---|---|
| Popo, Luigi's | 451, 1423 s, 9.4 G | 453, 594 s, 3.7 G |
| G&W, Luigi's | **347**, 1579 s, 11.5 G | 409, 665 s, 3.4 G |
| G&W, Ganondorf's (a) | **384**, 955 s, 8.6 G | 952, 1069 s, 4.2 G |
| G&W, Ganondorf's (b) | **413**, 1119 s, 8.2 G | 418, 493 s, 3.6 G |

**Descent neighbours (03:30)**, E35's, from its frontiers and vocabulary; "–" is given up at its deadline:

| | E35, in the loop | 1500 alone | 500 alone |
|---|---|---|---|
| 01/002 | 311 | –, 722 s, 15.4 G | –, 315 s, 8.7 G |
| 01/015 | 312 | –, 672 s, 14.7 G | **303**, 297 s, 8.5 G |
| 01/003 | – | –, 758 s, 17.3 G | –, 327 s, 8.7 G |
| 04/020 | – | –, 716 s, 14.7 G | –, 295 s, 5.9 G |

- **Free memory has been setting the loop's beam.** `--room 8` lets go of every other state of a cut while the host has under
  8 GB to give, and logs `room`. **38 of E35's 44 searches were cut so** (E36: 5 of 10; E37: 4 of 56; Peach's shakedown: 5 of 6).
  01/002 kept 4292 states in the loop where it keeps about 9000 alone, and completed there and not here. So a loop's
  "1500" was often nearer half that, a search's result has depended on what else was running, and a loop cannot be repeated exactly.
- **Consequence for the kept slots (speed item 1):** pages held by freed slots count against `room`. It must count them as
  free, or the change would narrow a loop's searches.

**Refinement passes (05:25), 1000 against 500:** Popo's 303 stays 303 (1805 s, 16.9 G; 969 s, 8.7 G) and G&W/Luigi's 341 stays 341
(2520 s, 14.0 G; 1419 s, 7.3 G). **These say little:** both passes gained nothing in their loops either, a poor choice of mine. Two that did gain are to
follow the speed timing (`ab1/run3.sh`): E35's 323 to 304 and E34's 365 to 348.

**G&W/Ganondorf's refinement pass (07:21): width mattered.** At 1000 alone it took E37's 369 to **353** (1289 s, 11.4 G); at 500 it kept 369
(867 s, 6.9 G). In the loop the same pass at 1000 had kept 369. It was not faithful in one thing: its own vocabulary is gone, and the loop's final one was
read in its place. **Popo's repeat search:** 388 at 1500 (2700 s, 17.2 G), 390 at 500 (1108 s, 6.7 G); 384 in the loop.

**Found: stale shot places mislead every search after the first on courses whose targets move (09:16).** E35's first search, rebuilt
with the shots its loop had learned left out, comes to **325** on today's code and build (323 in E35, 451 with them). No regression.
- **Cause:** `Beam.shot` keeps where a shot broke a target from, except a target that moves. It knew those by `self.phases`, which is empty
  with `--intercept`. So since intercept pricing came in, each search has left places for targets that had moved on (Popo on Luigi's
  540, G&W on Luigi's 310, G&W on Ganondorf's 614 with those of its one standing target), and the guide takes a place as good for
  good. The shot survey drops such places on purpose.
- **Reach:** every search that read a loop's vocabulary in E34 to E37: repeat searches, later rounds, passes, descents, `--noise`, F2.
  One search's worth is measured (126 ticks); what it cost the loops is not known.
- **Fixed** on `research/peach-items`: none is recorded, and those already in a vocabulary are dropped when it is read. To be tested
  after the speed timing on descents and passes.
- **Stage 1:** both widths of a pair had the same places, so pairs stand, but all but `clean` ran misled. Popo's first-search pair
  (451, 453) is to be run again without them.

**Stage 1's last pairs:** G&W/Luigi's repeat search 353 at both widths (4053 s, 16.9 G; 1583 s, 6.5 G). The moved-order search was given up at both.

**Speed items 1 to 3, timed (09:16–09:49).** The 301's arm, two rounds alternating, each change on top of the last; one route and
5418430 expansions in all eight, peak 10.1 to 10.2 G throughout:

| | wall | against the last |
|---|---|---|
| today's code and build | 221.0, 220.6 s | |
| slots keep their pages | 209.1, 209.8 s | -5.1% |
| printing-only work skipped | 207.5, 207.5 s | -0.9% |
| profile-guided build | 205.1, 204.2 s | -1.4% |

The first two are kept: **6.0%**, against the ceiling of about 14% set for items 1, 3 and archive caching together. The profile-guided build is dropped: 1.4% is little for training
replays in every build. My "often 10 to 30%" did not hold here. With guided batches the arm has gone from 228.5 s to 207.5: 9%.

**E35's own code and build** give its first search again exactly: 323, 42979327 expansions. A search is repeatable where memory does not cut it.

### Peach's items built (2026-12-24)

**Merged into the working branch and gated on `build/host-25`** (78 of 78): kept arena slots and quiet ticks, stale shots dropped, Z and the item
in hand, the throw survey and its pricing, the Bob-omb's stick, the landing code. The gate caught three faults of mine before any search ran: the arena's
C side held the old record size, an option was read where it may be absent, and a helper shared its name with a local.

**Dolphin checks, all matched on every tick** (new calibrations `peach-on-peach-rng-cal-02`, `peach-on-luigi-ibg-rng-cal-02`):
the three pulls as the search asks from full down; a sword that survives its landing (`rng-sword-lands-01`, 523 ticks: without the code, natively, it goes
after 102); an air tilt by holding (`peach-air-tilt-01`); a boost throw with the main stick (`peach-boost-throw-01`); a bomb-boost (`peach-bomb-boost-01`);
and the 426 again. The pulls and the landing are floors, in place of three captured without the landing code, which no longer load.

**Throw survey, first run** (`scratch/peach/survey.sh`, tick 264, grain 8, 146 s for four items). Found by trying, as designed: down special
gives all four, each 30 ticks from the press; nine throws on the ground and nine in the air each way (ten with a sword, all but one on Z).
Throws that broke something, by how many targets:

| | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| turnip | 7405 | 252 | | | |
| Bob-omb | 9448 | 2404 | 5 | | |
| Mr. Saturn | 12541 | 428 | | | |
| Beam Sword | 6017 | 4554 | 2515 | 1456 | 3 |

**Running:** the shakedown's first round again with all of this (`course-67`, unit `btt-peach`), against 426, 481 and 509. Its orders may differ. Then what the
stale shots cost (`ab1/fix/run.sh`, unit `btt-fix`): stage 1's searches again on the fixed code.

**Peach's round with throws (`course-67`, 10:20–12:18, stopped): no gain, and no item ever pulled.** First searches **429** and **506**, the third
past 605 on its ninth stage. (Shakedown: 426, 481, 509; on the two orders both ran, 506 against 481, and past 605 against 509.) Neither route holds an item.
- **Cause, a fault in my pricing:** a target's ticks were held to no less than the climbing guide's way to it, throws included. A throw was
  so never worth more than walking there.
- **Fixed** (`research/peach-items`): throws have clocks of their own, not held to that way, and the sooner of going and throwing is taken. From the
  start of the course, target 8 is 427 ticks by going and 139 by throwing, the pull included.
- **Memory:** 382 cuts by `--room` over the three (26 in the shakedown). Each item's clock keeps answers in every process of a search, 27 of them. They now keep a
  tenth as many each. The runs are not a fair comparison for it.
- **Running (`peach/one.sh`):** the shakedown's 426 order alone on 30 workers, with the throw survey and without it.

**The shakedown's 426 order alone, with the throw survey and without (12:36–13:48):** **424** (2320 s, 10.2 G) against **450** (2080 s, 8.8 G), no memory cuts.
**The gain is not her items': neither route pulls one.** So the 26 ticks are the pricing's side effect or chance.
- **Why (`peach/where.py`, beam 400 to stage 5):** the search makes some hundred new pulls a tick and the cut keeps almost none before the fourth
  target. A pull is 30 ticks of standing now for a throw later, and states rank by the ticks to their next target: holders stand 20 to 60 behind.
- **Trying `--hold`** (off by default): a share of each group's beam for states with an item in hand, as `--safe` keeps one for states on the ground, and the
  pull's own ticks as leeway against the stage after. The same search with a fifth (`one.sh hold20`).

**`--hold` 0.2 (15:11): 429**, 4244 s, 13.0 G, and still no pull in the route. Kept, holders do not win by the merits there are.
**Would a throw pay? It breaks targets far sooner (`peach/worth.py`); that this pays was not shown, see 17:20.** On the 424 itself, from the ticks she stands able on a floor (12 of them past tick 130): pulling at 192 and throwing a
sword back breaks 6 at **238**, where the route has it at 423; thrown up it breaks 0 at 249 (285) and 6 at 304. A Bob-omb, a Mr. Saturn or a turnip thrown back
takes 6 within two ticks of that.
- **Why no search sees it:** 6 is last in the order, and a target broken out of turn moves no stage and no merit a cut ranks by. What a thrower gains is at the end.
- **Next:** `--whole`, an option from the C experiments that failed on Popo: a share ranked by the ticks through *every* target left, where a target gone is a leg gone. With `--hold` 0.1 and
  `--whole` 0.2 (`one.sh both`).

**`--hold` 0.1 with `--whole` 0.2 (16:13): 375** (3377 s, 11.4 G, no memory cuts), against 424 on the same order and start: **49 ticks**. It breaks 8 out of turn, before 9: 1+3 at 109,
7 at 143, 2+5 at 176, 0 at 265, 8 at 282, 9 at 332, 4+6 at 374. Pared, `beam-peach-luigi-ibg-250-01` (250 frames, timer 4.16): **matched_terminal** (375 of 375). Registered. Lua
`local/lua-out/peach-luigi-ibg-4-16.lua`, outcome verified. **Still no pull.** She stands able on a floor for only four ticks past 130 on this route.
- **Control running:** `--whole` 0.2 alone (`one.sh whole`), to tell which share did it.
- `--whole` was tried for Popo on Luigi's course (experiment C) and gained nothing, but searches that read a loop's vocabulary then had its stale shot places (09:16). It is worth trying again on
  the fixed code.

**Control (17:20): `--whole` 0.2 alone, 428** (2661 s, 9.7 G). One order, one start, one search each:

| no throw survey | survey | survey, hold 0.2 | survey, whole 0.2 | survey, hold 0.1 and whole 0.2 |
|---|---|---|---|---|
| 450 | 424 | 429 | 428 | **375** |

**Neither share gains alone, and the 375 holds no item, so the hold share cannot have done it directly.** Either the two together keep something each alone does not, or the 375 is one lucky
draw: changing any share changes every cut after it, as ranking noise did on E37 (369 to 352–366). One search each cannot tell. The route stands; the credit given the whole share above does not.
**The same doubt falls on other single comparisons here.** With stale shots dropped, G&W/Ganondorf's refinement pass kept 369 (1437 s), where with them it had found 353.

**Mistake: "throws would pay a great deal" (15:15) was not shown.** `worth.py` compares when a throw breaks a target with when the route does. Target 6, taken at 238 for 423, falls in the route to the *same move* as 4, on
its last tick. With 6 gone early 4 is still to be taken there, so the route is no shorter for it, and the pull and throw cost some fifty ticks. What a throw is worth is the ticks to the end of what is left after it.

**Design, for the user's decision: throws tried on a found route.** The order model prices pairs of targets and cannot see a throw, and a cut sees it late. So let the engine say, as F2's lookahead did:
1. *Where.* Along a route, from the ticks the fighter can act on a floor or come down to one in a few, each way to an item and each surveyed throw is run, as `worth.py` does (a minute or two).
2. *Which.* Of those, a few that leave different sets of targets standing, by the model's ticks for the order of what is left, not by how soon each breaks.
3. *What it is worth.* The rest searched from each, at a narrow beam and given up when it falls behind the route's own time to the end.
4. *Kept* only if the whole is sooner. It is then a route like any other, refined and learned from.
Nothing is chosen by hand, and nothing names an item. F2's record is the caution: one gain in eleven.

**Refinement passes that gained in their loops, stale shots dropped (19:19):** E35's 323 comes to **309** at 1000 (1689 s, 15.4 G) and at 500 (950 s, 9.2 G); E34's 365 to **345** at both
(1714 s, 14.1 G; 873 s, 7.2 G). In the loops, with stale shots and half the arena, 304 and 348. G&W/Ganondorf's pass stays 369 at both. So far, on the fixed code, a pass at 500 has
found what 1000 has, three of three, in a little over half the time.
**Queued behind these (`peach/seeds.sh`):** the 426's order with the survey alone and with both shares, seeds 1 and 2 each, to tell the 375 from luck.

### The throw step (user's go-ahead, 2026-12-24 evening)

`native/throw_step.py` (`research/throw-step`), as in the design above. Along a route it lets the fighter come down to a floor (four ways, up to 48 ticks), makes each surveyed way to an item there and
every throw after it, prices what each leaves, and searches the rest from the soonest six at beam 500, given up at the route's own ticks.
- **Dry run on the 375 (80 s, 8 workers):** 33 places, 2011 throws that break something.
- **Its first pricing was useless:** by the search's own clock (`Beam.onto`) six targets were 13 ticks away. Two targets near each other are taken there for one move, and the best of every order strings such
  hopes together. Priced leg by leg from where each target will be, the clock says of the route itself within 8% of what it took, from every tick asked.
- **Its best guess on the 375 is 387,** a sword at 189 that takes 5 and 6. No gain is expected there. The 424 has more room. Both are queued behind the seeds (`peach/steps.sh`).

**More on the fixed code:** G&W/Luigi's first search 343 at 1500 (1100 s) and 438 at 500 (570 s): narrow loses again on a first search.

**Stage 1 on the fixed code, complete (21:09).** Stale shots dropped, host-25, one search each, no memory cuts; "–" is given up at its deadline. With the stale shots in brackets:

| | wide | 500 |
|---|---|---|
| first search, Popo/Luigi's | **325** (451) | 498 (453) |
| first search, G&W/Luigi's | **343** (347) | 438 (409) |
| descent neighbour 01/002 | – (–) | – (–) |
| descent neighbour 01/003 | **302** (–) | – (–) |
| descent neighbour 01/015 | – (–) | **303** (303) |
| descent neighbour 04/020 | – (–) | – (–) |
| pass, E35's 323 | 309 | 309 |
| pass, E34's 365 | 345 | 345 |
| pass, G&W/Ganondorf's 369 | 369 (353) | 369 (369) |

- **First searches need the width.** On both codes together 500 is far behind on four of six (by 62, 95, 173 and 568 ticks) and within 5 on two.
- **Refinement passes do not,** three of three level, in a little over half the time.
- **Descent neighbours:** each width finishes one the other gives up (302 and 303 from a 303 base). At 500 a search takes 2.2 to 2.4 times less time and about half the memory or less, so more of them fit in an hour.
- **What the fix is worth:** a great deal on Popo's first search, one descent neighbour won, one pass 16 ticks worse, little otherwise. Right in principle, and not shown to be large beyond the first.
- **For stage 2:** first and round searches at 1500 as now; descents and passes at 500.

### Stage 2 of the width A/B (user's go-ahead, 2026-12-24; queued behind the seeds and the throw step, unit `btt-stage2`)

Four loops from nothing, one after another, on code frozen at b00c97d9e (`perf/stage2`), build host-25: G&W on Ganondorf's (`course-68` wide, `course-69` narrow), then Peach on Luigi's
(`course-70` wide, `course-71` narrow, both with `--throws`). Wide: order searches 1500, passes 1000, descents 1500. Narrow: 1500, 500, 500 (`--descend-beam`, new). `perf/st2/curve.py` gives each loop's
best against its hours. **Rule, as fixed on 12-23:** narrow becomes the default only if it reaches the wide loop's best in half the time or less, or beats it, on both.
- **Changed from the plan: 4 h a loop, not 3,** and one descent of 1.25 h. At 3 h no descent fits, and descents are most of what differs.
- **Found on the way: E36 and E37 never made a descent.** They asked for three of 2.5 h at once and had 5.5 h, so the loop passed them over without a word.
- One loop an arm. The wide arm may be cut by memory where the narrow is not, which is part of what is compared; `curve.py` counts the searches cut.

**Repeat seeds, Peach's 426 order (01:11, 12-25).** One start, beam 1500, alone:

| seed | throw survey | with `--hold` 0.1 and `--whole` 0.2 |
|---|---|---|
| 0 | 424 | 375 |
| 1 | 421 | 425 |
| 2 | 429 | 401 |
| mean, time | 425, 2490 s | 400, 3930 s |

With the shares two of three come well under anything without them, and one does not. They spread a search's results wider, downward so far, at 1.6 times the time. Suggestive on three seeds, and no
more. The 401 holds a pull (below); the other five do not.

**The first item in a found route (01:15).** The 401 (seed 2, both shares) pulls a Beam Sword at 312, steered, and throws it up from a fall at 346. At 388 it breaks **8 from 137 units from Peach**, 11 from the sword,
while she takes 4 and 6 at the other end of the course (386). 9 falls at 400. `beam-peach-luigi-ibg-276-01`: **matched_terminal** (401 of 401), registered as that and not as a best.
- **`--hold` counted her parasol.** It is an item in her hand (kind 103) all through her up special, so part of the share went to up specials, in every run with it above. It now counts only items the
  survey knows a way to. What the shares did in the seeds is so not known to be the items' doing, but for this one route.

**The throw step, run (00:42–01:58): no gain, 0 of 12.** On the 424, six tries at beam 500 in 58 minutes; on the 375, six in 37. All were given up at the route's own ticks.
- **Nearest:** a sword pulled at 198 of the 424 takes 0 and 6, and nine targets are down at **351**. The tenth is 8, the far one, and it is not reached by 424. (The 401 found since has the sword take 8.)
- **Faults of the choosing:** four of the 12 were the same throw a tick or a step apart (two are allowed to a set of targets left, and these are what fill it). All were pulled between 188 and 208, the one
  stretch of floor either route has that the pricing likes. One throw is tried at a time, and the order after it is the clock's guess.
- **On the 375** each try was some 40 ticks behind by its next target and never made it up.
- **Not joined to the loop.** The one item in a found route came from the beam's shares instead, unprompted. Next is those, with `--hold` corrected, over seeds; the step stays as a tool.

**Stage 2 began at 01:58** with G&W on Ganondorf's, wide.

**Stage 2, G&W/Ganondorf's, wide (`course-68`, 01:59 to about 05:45): 350.** 385 at 0.52 h, 360 at 1.62, 351 at 1.64 (both refinement passes), **350** at 2.82 from the descent, nothing after. 31 searches, 8 cut by
memory, peak 21.6 G. The pairing's best by one tick: `loop-game-and-watch-ganondorf-ibg-225-01` (225 frames, timer 3.75, TAS 3.72), **matched_terminal** (350 of 350), registered. Lua
`local/lua-out/game-and-watch-ganondorf-ibg-3-75.lua`, outcome verified. (The check took under a minute beside the narrow loop.) E37, before the shot fix, made 369 in six hours and no descent.
**The narrow loop's mark:** 350 by 1.41 h, or anything sooner.

**Stage 2, G&W/Ganondorf's, narrow (`course-69`, 05:47–10:05): 358.** 412 at 0.50 h, 372 at 0.53, 370 at 2.36 (a refinement pass), 367 and then **358** at 4.28 (its last pass and the trim after it).
(*Corrected 11:45: first written, and told the user, as 370, read twenty minutes before the loop ended.*) **Wide 350, narrow 358: the rule asked 350 in half the time or
better, on both pairings, so narrow does not become the default,** whatever Peach's loops say.

| | wide | narrow |
|---|---|---|
| first round (alike by design), three searches | 385, 412, 492 | 372, 412, 874 |
| first round took | 1.32 h | 1.97 h |
| cuts by memory in it, by search | 34 to 278 | 0 to 500 |
| first refinement of its best | 385 to 351 | 372 to 370 |
| last refinement | none sooner | 370 to 358 |
| descent neighbours, finished | 11, 6 (350, 351, 351, 369, 370, 383) | 10, none |

- **Memory, not width, set the loops apart first.** The two rounds were given the same settings and vocabulary, and differ by what memory cut and when. The narrow loop's third search was cut 500 times, came to 874,
  and its repeat held the round to 1.97 h: 39 minutes that the wide loop spent on its descent.
- **After that the narrow parts did worse too:** a pass at 500 took 2 ticks where one at 1000 took 34, and no neighbour finished in the descent; but its second pass, from the same 370 after the descent, took 12 with its trim. From different routes, so none is a measure of width alone.
- **Three searches at 1500 do not fit in 26 G.** Each wants 9 to 14 G by itself; `--room 8` starts letting go of states at 18 G for all three. Every loop's first round here has run so.

**Stage 2, Peach on Luigi's, wide (`course-70`, 10:05–15:03, ended): 414.** 421 at 1.42 h, 415 at 4.67 and 414 at 4.95 (a refinement pass and its trim). One round and its passes took the whole time: **no descent**,
and no item in the route. All seven searches were cut by memory (7 to 215 times), peak 25.5 G; one gave up, one came to 709. Her best stays 375, from a search alone on the host. The narrow loop was
skipped (user), the rule being settled by G&W's. **Stage 2's verdict: the widths stay as they are.**
- A search of hers costs most of an hour and a half here with two beside it, against 40 minutes alone (424). Items in flight are followed for 240 ticks and each item has a clock.

**A first round two searches at a time (`course-72`, G&W on Ganondorf's, `--first-jobs 2 --rounds 1`, 15:03–18:14): 357.** 412 at 0.47 h, 385 at 0.52, 369 at 1.19 (a repeat search), 361 at 3.05 and 357 at 3.15 (a deep
pass and its trim). Peak 22.7 G. Cuts by memory a search, against stage 2's two rounds of three at once:

| | three at once | two at once |
|---|---|---|
| first two first searches | 34 and 84; 0 and 75 | 0 and 0 |
| the third | 125; 500 | 108 |
| repeats | 160, 278, 122; 220, 118, 163 | 28, 195, 0 |

Better and not cured: `--room 8` lets states go from 18 G used under a ceiling of 26, and two repeat searches come to that. The third order was a poor one in all three rounds (492 and 424, 874 and 871, 951 and 423).

**The shares with `--hold` corrected, seeds 0 to 2 (18:14–22:24): 397, 432, 371.** With the three before, both shares over six searches: 375, 425, 401, 397, 432, 371, mean 400, 4480 s. Without: 424, 421, 429,
mean 425, 2490 s. **Four of six come under every search without them, by 20 to 50 ticks; two come over all of them.** At 1.8 times the time, two plain searches for one would gain little: they fall within 8 ticks of each other.
The share is worth having for Peach. It has not been tried on another fighter since the shots were fixed.

**371, her best, and by her items (`beam-peach-luigi-ibg-246-01`, 246 frames, timer 4.10): matched_terminal** (371 of 371), registered, Lua `local/lua-out/peach-luigi-ibg-4-10.lua` verified. A Beam Sword pulled at
88 and thrown back at 126 breaks **3, 7 and 5** (132, 179, 249), she 35 to 57 units from each. A Mr. Saturn pulled at 143 is beside 2 and 1 as they fall. Both pulls steered. Three of these six routes hold a pull.

### Where things stand (2026-12-25, for the user's step back)

**Asked for since 12-23 and what came of it**
- *Ranking noise:* gains on one stall of two; an option of the loop (`--noise`), off by default.
- *Speed:* 9% on the timed arm (guided batches, kept slots, quiet ticks). Leaner decoding, a profile-guided build and oversubscribing gained too little or nothing. Two searches at once do 1.43 times the work.
- *Beam widths:* 500 is far behind on most first searches, level on passes, mixed on descents; a loop so came to 358 against 350. Widths stay.
- *Peach:* item code, throws, landing code and the survey, matched in Dolphin; 426 to 371.
- *Throw step:* 0 of 12.

**Found on the way, and larger than what was asked**
- Stale shot places at moving targets, since intercept pricing (E34 on): 451 against 325 on one search. Fixed.
- Free memory sets the beam: 38 of E35's 44 searches. Better with `--first-jobs 2`, not cured.
- E36 and E37 never made a descent. Fixed; the first loop to make one on Ganondorf's course took 351 to 350 by it.
- One search is one draw: like searches differ by 8 ticks at the least and by 60 with the shares.

**Pairings of this stretch:** Popo/Luigi's 2.93 (TAS 2.95, ahead); G&W/Ganondorf's 3.75 (3.72); G&W/Luigi's 3.60 (2.55); Peach/Luigi's 4.10 (2.45).

**Next, as proposed:** 1. a budget of memory per search in place of `--room`'s halving. 2. Ganondorf's course with G&W again at two at a time, two frames from the TAS. 3. G&W on Luigi's from nothing: its 341 is from
before the shot fix and without a descent. 4. Peach's loop with the shares, her searches alone or in twos. 5. The shares on Popo or G&W, three seeds.

### Memory by a count of states (user's choice, 2026-12-25 evening)

**What was wrong:** `--room` watches what the host has free and lets every other state go below it. A search's beam so depended on its neighbours, and half went where a tenth would do.
**What replaces it:** over 44 searches run alone, of three fighters, the peak goes by the most states held: 8.7 G at 3,487, 13.8 at 6,000, 18.2 at 10,504. So `frame_course --memory` shares a total out by workers
(`frame_beam --worker-gb`), and a search holds at most (its share less 4 GB) at 1.75 GB a thousand, the best of every group kept. `--room` stays as the last guard.
**Tested (`ab1/mem`, 22:45–23:44) on two passes that had wanted 8,047 and 7,488 states,** 15 workers and 12.5 GB each, one ceiling of 26:

| | ticks | expansions | time | over its count | cut by `--room` |
|---|---|---|---|---|---|
| E35's pass, alone | 314 | 25152509 | 1440 s | 140 ticks | 0 |
| the same beside another | 314 | 25152509 | 1980 s | 140 ticks | 0 |
| E34's pass, beside it | 344 | 25988390 | 2090 s | 137 ticks | 0 |

**The same search, event for event** (209 rows, times apart). Peak for the two together 17.2 G. Unlimited and alone they had come to 309 and 345. The count is on the safe side by some 4 GB a
search for Popo; Peach's states are the heaviest and what it is set by. Gate: all tests pass (`frame_course` again after its new test's own mistake).

**Paused here (user, 2026-12-25).** Next is other pairings and frontier tests. Left open, in the order proposed: G&W on Luigi's from nothing (its 341 is from before the shot fix and without a descent); G&W on
Ganondorf's again, two frames from the TAS; a full loop of Peach's with `--hold 0.1 --whole 0.2`; the shares on another fighter; bomb-boosts and catching.
**Recommended for a new loop:** `--memory 25 --first-jobs 2 --intercept --cycles --rank-width 3000 --order-beam 1500`, descents that fit (`--descend 1 --descend-hours 1.25` in 4 h or more), `--noise 3`.

## Bowser on Ice Climbers' course, from nothing (2026-12-26)

The user's frontier test: a pairing no search had touched, with a long record (RTA 14.10, 971 ticks; no TAS listed), and a fighter with no vocabulary. Standard rules, steered flame, case
`bowser-on-ice-climbers-rng-cal-01`, the recommended settings without `--intercept` (one target of ten moves), `course-73`.

**The first search to complete came to 946 ticks: 821 frames, 13.68** (`beam-bowser-ice-climbers-821-01`, pared, `matched_terminal` over all 946, registered, Lua `local/lua-out/bowser-ice-climbers-13-68.lua` verified).
Order 1 0 2 7 4 6 5 3 9 8, the loop's own second pick, up the course and ending at the top. It took 9,140 s at a beam of 1500 on 15 workers.
The search beside it (0 2 7 6 9 8 3 5 4 1, the top before the way down) had seven targets at 746 when the loop was stopped, where the first had seven at 699.

**What the pairing showed of the system:**
- **The shot survey did not scale.** Fired from every open place, a tall course costs half a million placings for each target, phase and outcome: hours, and 17 GB. Now swept by blocks and whole only about what breaks:
  the same places as the dense survey on Mario's (Yoshi's) and Pichu's (Samus's) cases, 2.1 to 2.6 times sooner, and 18 minutes here for a flame's outcomes.
- **A tick here is dear for want of nothing.** A seventh of it kept the lists of islands that only CPU players and the hookshot read, and more looked articles up for the course's fifty items. Without them a tick
  takes a fifth to a third less processor time, every state the same (`build/host-26`).
- **A state of Bowser's is followed long.** His up special leaves him helpless, and on this course he seldom lands within the horizon of 90 ticks. A first search so takes two and a half hours, and a loop's whole first round would take some eight.

**Refined once: 898 ticks, 773 frames, 12.88** (`beam-bowser-ice-climbers-773-01`, `matched_terminal`, Lua `bowser-ice-climbers-12-88.lua` verified), 1.22 s under the record.

| Step | Ticks | Time |
|---|---:|---:|
| First search (beam 1500, 15 workers) | 946 | 2.5 h |
| Trimmed | 942 | 10 min |
| The loop's two passes side by side at 1000, stopped at tick 240 of 942 | none | 36 min, over 3 h to go |
| One pass at 500 with the whole arena (`--band 2`) | 904 | 45 min |
| Trimmed | 898 | 11 min |

- The pass took target 5 before 4, out of its turn by the band, and so came to order 1 0 2 7 5 4 6 3 9 8: the first route's leg to 5 was its worst (152 ticks, 27 held).
- Target 6 is broken by a breath of flame in both routes, its fourteen draws made with the steering code on. Whether a plain roll would do as well is not tried.
- Stopped there: the goal was met, and no second order was refined, so 898 is one shape refined once and not a floor. On this course Ganondorf's first order went from 931 to 870 over several passes,
  and the orders that came to lead were from later rounds.
- `native/shot_survey.py`'s sweep, the build and the vocabulary (`local/tour/bowser-vocabulary.pkl`) are there for a full loop.

### The full loop, and other shapes (2026-12-26 to 12-27)

**Unattended: 12.88 to 12.55** (878 ticks, 753 frames, `beam-bowser-ice-climbers-753-01`, `matched_terminal`, Lua `bowser-ice-climbers-12-55.lua` verified). Passes and descents at 500, orders at 1000.

| | Ticks |
|---|---|
| `course-75`, from the 898 and his vocabulary: the first order anew, and along itself | 901, 893 |
| Its refinement; the 898's own | 891; 896 |
| A descent of 2.5 h: its base, and eight neighbours, none sooner | 889 |
| Trimmed (`beam-bowser-ice-climbers-763-01`, 12.72, `matched_terminal`) | 888 |
| `course-76`, no seed, three orders far apart, the climb's orders named as claimed: 0 2 7 6 9 8 3 5 4 1; 2 7 4 5 9 8 3 6 0 1; 7 6 5 3 8 9 4 2 0 1 | 969, 1077, 969 |
| The two of 969 refined: the first (0 2 7 6 3 9 8 5 4 1) by a pass and a trim; the third | 882, **878**; 954 |

- **The climb was a local minimum and no search near it said so.** Its passes, its descent and its trims came to 896 to 888. The top first and down after was 23 ticks behind the climb's own first search (946), and one pass took 87 from it.
  Two first searches of 969 came to 878 and 954: **a first search does not rank shapes.** Stopped at the first round's ticks the winner would have been dropped.
- **A fault in seeded loops, fixed:** the first round's seed was ranked by the order model's estimate (383 for 898), a bar that shut out every route the round found.
- Passes of 969-tick routes at 500 on 15 workers took two and a half hours, side by side.
- `course-76` was stopped after its first round. No descent has been made from the 878, and it has been passed once.

**The user's suggestion, not unattended: target 6 last.** From the 888's fifth break (488), all known routes as ways, a frozen copy of the vocabulary, 2 h 45 min in all:

| Order | First search | Pass | Trim | Second pass |
|---|---:|---:|---:|---:|
| 1 0 2 7 4 5 3 8 9 6 | 892 | 883 | **882** | nothing |
| 1 0 2 7 4 5 3 9 8 6 | 911 | | | |

882 ticks, 757 frames, `user-order-bowser-ice-climbers-757-01`: under the climb it parts from by 6 and over the 878 by 4. It is kept in `local/tour/user-order-six-last` and is no seed, way or vocabulary for the loops.

### A descent from the 878 (2026-12-27): 843 ticks, 11.97

`course-76` resumed (`--descend 1 --descend-hours 3`, passes and descents at 500, then one refinement), the 888 climb given as a known way, the user's order not. 4 h 48 min.

| | Order | Ticks |
|---|---|---:|
| The 878's order searched anew, the descent's base | 0 2 7 6 3 9 8 5 4 1 | 869 |
| Its fifth neighbour, 8 before 9 | 0 2 7 6 3 8 9 5 4 1 | 854 |
| Trimmed; the sooner of two passes; trimmed | the same | 853, 850, **843** |

`beam-bowser-ice-climbers-718-01`, 718 frames, `matched_terminal`, Lua `bowser-ice-climbers-11-97.lua` verified: 2.13 s under the RTA record.

- **The neighbour that won was 68 ticks behind at its sixth target** (615 against 547) and 14 to the good at the ninth: 8 taken from the way up, with 9, 5 and 4 under it on the fall.
  Orders judged at every stage against the base would have lost it; the descent holds a neighbour only from where both have broken the same targets.
- Seven other neighbours were tried, three of them of the new order; none came through. The 854's other neighbours are not asked.
- The passes led by 15 ticks at the ninth target and by 3 at the last. Then the fall to target 1 is the whole of what is left (119 ticks).

**The 11.97 without the flame code:** the same inputs on the plain boot's own seed end on the same frame (`bowser-ice-climbers-718-no-code-01`, `matched_terminal`). Of 2,000 seeds replayed natively, 93% do; the rest leave target 5.

### The user's order, target 1 first (2026-12-27): 803 ticks, 11.30, not unattended

The user's suggestion: the 11.97's order with 1 taken first in place of last, `1 0 2 7 6 3 8 9 5 4`. Searched from the origin at 1000 with the unattended routes as ways and a frozen copy of the vocabulary: 822 in 88 minutes. Trimmed: 822.
A pass at 500: 803 (its second seed came to the same route: a frozen pass draws nothing by seed). Trimmed: 803.

`user-order-bowser-ice-climbers-678-01`, 678 frames, `matched_terminal` on the plain origin, Lua `bowser-ice-climbers-11-30.lua` verified. No flame in it. Kept in `local/tour/user-order-one-first`; no seed, way or vocabulary for the loops.

| Leg, ticks | to 0 | 2 | 7 | 6 | 3 | 8 | 9 | 5 | 4 | 1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 11.97 | 134 | 94 | 76 | 77 | 109 | 115 | 39 | 47 | 32 | 119 |
| 1 first | 228 (1 at 118) | 95 | 87 | 88 | 38 | 155 | 39 | 44 | 28 | |

- 1 first costs 94 ticks at target 0 and saves the last leg's 119. The way from 6 by 3 to 8 is another line, 193 ticks for 224: 3 is struck in the rise of the up special, in place of from the moving platform.
- **The loops had not come to it.** Moving 1 from last to first disturbs every stage, so a descent asks for it last if at all, and the climb's family, which begins with 1, had been searched only with 8 at its end.

## Bowser on Ness's course, from nothing (2026-12-27 to 12-28)

The user's second frontier test: a wide course (x −150 to 150, y −130 to 200 with ground, ten fixed targets, none moving) and a long record (RTA 14.33, 860 frames, 985 ticks; no TAS listed). Standard rules, steered
flame, case `bowser-on-ness-rng-cal-01`, `course-77`: no seed, his vocabulary from the unattended loops on Ice Climbers' course, no order given by hand. Orders at 1000, passes at 500.

**14.31: 984 ticks, 859 frames, one frame under the record** (`beam-bowser-ness-859-01`, pared, `matched_terminal` over all 984, registered, Lua `local/lua-out/bowser-ness-14-31.lua` verified). It breaks 1 2 3 9 7 8 0 5 6 4.

| Asked for | First search | Trimmed | One pass at 500 |
|---|---:|---:|---:|
| 1 2 3 9 8 7 0 5 6 4 | 1182 | 1127 | **984** |
| 5 6 7 8 0 9 1 2 3 4 | 1174 | 1089 | 1054 (then 1042) |
| 2 3 1 6 5 0 9 7 8 4 | 1190 | | |

- Where the pass gained: 2 and 3 on one tick (131 apart in the first search), and 9 from there in 172 ticks for 212. Two of its inputs steer the flame, so it needs the flame's code as it stands.
- **Target 4 is a dead end.** It hangs in a pocket under a ledge; Bowser takes it through the wall as he falls past, and nothing is below him. The first round's three orders all had it before the end.
  The model charged each failure to one pair, because a last double jump comes nearer the next target by the guide. A target after whose break no state ever stood is now one the search cannot leave
  (`frame_orders.stranded`): of the earlier loops' logs it picks out three the old test had flagged on Samus's and Zelda's courses, and two
  older ones of Samus's that ended at the same stage as hers there. The next picks had 4 last by themselves.
- A first round's search that gives up now has another in its place, and one that waited its turn goes by what those before it met.
- **Shield drops broke every search of a fighter with a steered code** (since 9d3c44d9b): the drop's pad is past the vocabulary's table where a steered roll is asked for. Five searches ended so within minutes of a shield on
  the middle platform, and the loop took them for a round that kept nothing. Both fixed; a round whose searches all fail ends the loop. The two faults and the restart cost some hour and a half.
- Time from the first launch: 5 h 20 min to the route, about 3 h 45 min of it from the last restart.

**13.72: 948 ticks, 823 frames** (`beam-bowser-ness-823-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-ness-13-72.lua` verified), the same order, 37 frames under the record. The 984 trimmed to 975. The descent's own
base, that order searched anew from the origin by the known routes' ways, came to 960; none of its twelve neighbours came through in 2.7 h. Refined: 956, 953, 948.

- Two neighbours stood level or ahead late and lost the end: 8 before 7 (868 for 869 at the ninth target), and 0 before 7 (638 for 730 at the seventh).
- Its slowest legs are 9 to 7 (203 ticks, 3.2 times the straight way: he falls below the middle platform and climbs again) and 8 to 0 (155, out of the shaft).

**12.99: 904 ticks, 779 frames** (`beam-bowser-ness-779-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-ness-12-99.lua` verified), 81 frames under the record. It breaks 1 2 3 7 9 8 0 5 6 4. By the second descent
(3 h, 21 neighbours answered), its base the 960:

| | Order | Ticks |
|---|---|---:|
| 1 after 2 and 3 | 2 3 1 9 7 8 0 5 6 4 | 951 |
| 7 before 9 | 2 3 1 7 9 8 0 5 6 4 | 934 |
| Trimmed; the sooner of two passes (1 came first again); trimmed | 1 2 3 7 9 8 0 5 6 4 | 924, 905, **904** |

- **The move that won was 115 ticks behind at its fourth target** (457 for 342): he climbs past 9 to the top for 7 and takes 9 and 8 on the way down on the inside, by claws through the walls, where the 948 climbed twice and went down
  the shaft. As on Ice Climbers' course, a neighbour far behind where it parts was the one worth having. The first descent had asked 7 before 9 of the 960 and lost it.
- No flame: it makes no draw, and natively it plays the same to the tick on the plain boot (`bowser-on-ness-cal-01`), so it needs no code. The capture was made with the code on.
- The loop ended by its hours (11 h 45 min from its last launch). It was still gaining: the 904's neighbours are unasked, and of other shapes only `5 6 7 8 0 9 1 2 3 4` was refined (1042).

## Bowser on Kirby's course, from nothing (2026-12-29)

The user's third frontier test: RTA 11.21 (797 ticks or fewer beat it; no TAS listed). Standard rules, steered flame, case `bowser-on-kirby-rng-cal-01`, no target moves. Ness's settings (orders at 1000, passes and descents at
500), his vocabulary from the unattended loops, no seed. `course-78` and `course-79` were stopped for the faults below; `course-80` is the loop.

**10.73: 769 ticks, 644 frames, 0.48 s under the record** (`beam-bowser-kirby-644-01`, pared, `matched_terminal` over all 769, registered, Lua `local/lua-out/bowser-kirby-10-73.lua` verified). A first search, not refined yet.
It breaks 1 8 4 6 5 3 0 2 7 9: target 1 through its wall from the ledge on its left at 173, and 9 from below at the end, falling.

| | Order | Ticks |
|---|---|---:|
| First to complete; refined twice | 8 4 6 5 3 1 0 2 7 9 | 858, 850, 837 |
| A descent of 2 h, eight neighbours | none sooner | 846 |
| A round of passes, the attack survey lost (below) | 8 4 5 6 3 1 0 2 7 9 | 835 |
| The survey on, detours priced | **1 8 4 6 5 3 0 2 7 9** | **769** |

- **How far it was unattended.** The order and every input are the loop's. The user, looking at the 858, asked whether the system knew that 1 can be hit through the wall from the left; the attack survey (`--strikes`), off in every
  recommended setting, was turned on for that, and the order search changed to make use of it. Without the question the loop would have gone on round the right: three searches and a descent had.
- **Faults found, each general, each with a test:**
  - A teeter at an edge was no free state to the runner or the beam, and a state's end was handed on past its own tick: 140 ticks of the best of a beam standing at an edge (2b5115b7f, host-30).
  - A fighter's climbs were measured under the roof the course starts it beneath, and the best of any course kept only for each build. On Kirby's course both of his jumps came to 31.6 for 57.7. On Luigi's no fighter had an aerial
    jump (Popo, Game & Watch, Peach): **their searches there were all made so** (fd5470b4e).
  - The climbing guide rounded height and climb down apart, so a climb that makes a floor by two units closed as the fighter left the ground for it (62bb16e68).
  - A search given up was charged at the last target it was asked for and not the last it broke (d74b827e7).
  - The passes asked for a target only where the path crosses a place it breaks from; a few steps aside now counts, there and back (06da14475). With the survey and without this the model's orders were the same as without either.
  - A resumed loop's survey was lost in the merge of its vocabularies (6eb2a4e81): a round of 2 h 35 min went without it.
  - A pair given up from one side of a target was held against it from the other (da2010944): the order that won had been given 84 ticks to break its first target in.
- Two flame places stay unexplained: at target 8 from inside the hollow left wall, where a search hovered 270 ticks and fired nothing.
- From the first launch to the route: 13 h 45 min, more than half of it on the faults.

**10.28: 742 ticks, 617 frames, 0.93 s under the record** (`beam-bowser-kirby-617-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-kirby-10-28.lua` verified): the 769 trimmed (760), the sooner of two passes (743), trimmed (742).
Natively it ends on the same frame on the plain boot (`bowser-on-kirby-cal-01`), the flame's rolls the game's own and target 8 two ticks later. Slowest legs: 7 to 9 (165, under the block and up), 5 to 3 (123), 6 to 5 (108).

**10.01: 726 ticks, 601 frames, 1.20 s under the record** (`beam-bowser-kirby-601-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-kirby-10-01.lua` verified), by the loop's rounds after the 742, order
8 1 4 6 5 3 0 2 7 9. It makes no random draw and natively plays the same on the plain boot.

| Round | Order | Ticks | Time |
|---|---|---|---:|
| 6 | 1 8 4 6 5 3 0 2 7 9 | 742 to 736 | 60 min |
| 7 | 8 1 4 6 5 3 0 2 7 9; the same with 2 before 0 | 730 to 728; 733 to 729 | 92 min |
| 8 | the first of them | 727 to 726 | 99 min |
| 9 | the second | 729 to 726 | 62 min |

Two orders at 726 and three neighbours given up: about the floor of this shape by this search. What is left is long in 7 to 9 (160), 5 to 3 (123) and 6 to 5 (113).

**9.99: 724 ticks, 599 frames** (`beam-bowser-kirby-599-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-kirby-9-99.lua` verified), the unattended best: the same order from the origin with ranking noise, seed 1 724 and seed 2 726
(round 10, 3 h 17 min with a refinement that gained nothing). `course-80` ended there by its count of rounds. His vocabulary from it is `local/tour/bowser-vocabulary.pkl`.

### The same from nothing and untouched (`course-81`, 2026-12-30): stopped at 863, undecided

`course-80` had a hand on it: restarts, records mended, faults fixed between its rounds. `course-81` was its check: a new folder, the vocabulary from before Kirby's course, `course-80`'s last settings with the attack survey on, code
committed before it began (61943bb30), and nothing done to it. Stopped by the user after 6 h of 16, in its fourth round, to go on to another pairing.

| Round | Best | Orders |
|---|---:|---|
| 1 | 942 | 8 4 6 5 1 2 0 3 7 9 at 1025, two given up with 9 in their middle |
| 2 | 867 | the same passed; 8 4 6 1 5 2 0 3 7 9 at 1016 |
| 3 | **863** | the same |
| 4, stopped | | **1 8 4 6 5 2 0 3 7 9**, target 1 broken at 166, and 8 4 5 6 1 2 0 3 7 9 |

It did not beat the record in that time, and whether it would have is not known. It did come unaided to taking target 1 first, by its own fourth round, which was what the question had led to in `course-80`. The folder can be
resumed with its script (`course-81-bowser-kirby-clean.sh`).

### Peach's chosen pulls, kept or merged (2026-12-30): undecided over three seeds

From 12-21 to aa26f2e0b the beam compared a pull's outcomes by where they ended and not by the item in hand, and merged them (`Beam.alike`). Paired check of the fix on Luigi's course: `peach-on-luigi-ibg-rng-cal-03`, build host-31,
order 3 7 2 5 0 9 8 1 4 6, beam 500, `--hold 0.1 --whole 0.2`, throws surveyed, no seed route. "Merged" puts the old comparison back and changes nothing else.

| Seed | Items kept apart | Merged |
|---|---|---|
| 0 | none: given up at 721, 7th target never broken | 417 |
| 1 | **405** | 427 |
| 2 | 420 | 446 |

- **No verdict on route times.** Two seeds are 22 and 26 ticks sooner and one does not finish; single searches vary by tens of ticks. The fix stands because the merge was wrong, not because of these.
- **The merge did not keep items out of routes.** All three merged routes pull two or three times and hold a Bob-omb, Saturn or Sword. It lost some choices at some pulls; it does not explain her earlier results by itself.
- Seed 0 hovered 57 to 86 units' worth of guide from target 8 for 380 ticks. Whether keeping up to four items for each place crowds places out of a beam of 500 is a guess, not tested.
- **No bomb boost in any of the six:** she is at 0% throughout. Nothing leads the search to one.
- The 405 (4.67, two Swords) is `matched_terminal` in Dolphin over all 405 (`peach-luigi-pull-405-01`), the first found route from a start with both of her item rules. 371 stays the best; not registered.

## Peach on Samus's course, from nothing (2026-12-30 to 01-01): 7.20, RTA 7.50 beaten

The user's choice, for her items and to see whether a search finds bomb-boosts by itself. RTA 7.50 (450 frames: 574 ticks beat it), no TAS listed. Standard rules (IBG was not asked for), steered pulls kept through hits
(`peach-on-samus-rng-cal-01`). Two platforms far out move, no target does. Loop `course-83`, vocabulary from her loop on Luigi's course. **Beaten by `course-86`: 557 ticks, 432 frames, 7.20** (`beam-peach-samus-432-01`, `matched_terminal`, registered, Lua verified); [below](#plans-built-round-her-throws).
`course-83` itself came to 673 ticks, 9.13 (`beam-peach-samus-548-02`, `matched_terminal`, registered):

| When (hours of loop) | Best | By |
|---|---:|---|
| 0.8 | 745 | first search of 3 4 9 6 2 1 0 8 7 5, one of three (923; one given up) |
| 4 | 708 | refinement in two rounds |
| 6.5 | 677 | first descent: 3 4 5 6 9 2 1 0 8 7 at 690, trimmed |
| 14 | **673** | order 3 4 5 9 6 2 1 8 0 7, searched with noise and refined |

- **Her items carry it, unprompted.** A sword from beside the start breaks 5 behind her, a Bob-omb thrown up from the start platform breaks 1 from 112 units under it, and a turnip pulled while the bomb flies helps end it with 8, 0 and 7 in 18 ticks.
- **Not an untouched run.** The loop was restarted with faults mended between its rounds, and its settings changed; no order or input was given to it.

**Faults found and mended**
- Throws were priced at targets that move and at no others, and `--hold` and `--whole` did nothing without one (a4828db30).
- A search's scorers were never sent what is in hand: a fighter with an item was priced as one without, 30 ticks behind. So since 12-24, on Luigi's course as well (a4828db30).
- The throw survey pressed ground throws before the fighter had landed: three found of nine or ten (a4828db30).
- A target one search could not leave was held against it from every side (98331f901); moving the first target counted the countdown as saved (ea6319102); a descent's asks given up were forgotten, and no beginning
  was gone on from unless a whole route had the same targets down in the same place (53459d3f2).
- **The thrown Bob-omb was 28% too large in the engine** (26b284e95): the pull wrote its scale through the turnip's struct, where a pointer is wider on the host. On a graze it broke a target a tick early. Seen only because the route
  was put to Dolphin. A ratchet case holds it. Every search before build host-32 threw such bombs.

**Tried and left out:** a throw's flight reckoned as overlapping the leg after it, at a pace of 1 and of 1.46, and half the `--hold` share ranked by the whole course. On one order from one opening: 776, 792 and 846, against a search given up at 745 without.
One order, one start each.

**Memory:** two searches of hers at beam 1500 do not fit in 27 G. Round 6 was stopped by the kernel, after 169 and 91 cuts for want of room.

**Bomb-boost, natively** (`scratch/peach-samus/boost3.py`), from holding the bomb on the start platform, by a jump and double jump into a landing with the bomb let go on the way, the hit 21 ticks on and the next item in hand:

| Damage before | Acts at | Where |
|---|---|---|
| 0% | 69 | 29 to 57 across, up to 16 above; running and jumping covers 73 across by then |
| 25% | 50 to 85 | 58 above and 49 across at 63, or 121 across at 85 |
| 50% and over | 41 to 48 | up to 62 above, some 50 across |

The first is a loss and the ones after are quick. Nothing in a search gives damage a worth, and none has been found by one.

### Plans built round her throws

`course-83` chose an order first and used items where they happened to help. The record needs the reverse: an order that exists only because one sword takes several targets. `throw_plan.py` reckons the whole course at once
from surveyed throws (each with the set of targets it breaks) and guide distances, and a loop's first round searches its best few (`--plans`).
Two parts of it are the user's points, built before the run that used them: **a thrown item can be caught and thrown again**, and **a throw within 3 frames of an air dodge keeps the dodge's height**.

| Loop | Best | What it showed |
|---|---:|---|
| `course-84` | 611 (8.10, `beam-peach-samus-486-01`, matched, not registered) | plans alone are worth 60 ticks over `course-83`, in 3 h 20 min. Restarted once at its descents, for two searches sharing a name (14cd051bb) |
| (a plan by hand) | 615 (8.16, `beam-peach-samus-490-01`, matched, not registered) | a plan searched outside any loop, started by an agent |
| `course-85` | 637, stopped after an hour | a search left its plan: it broke by hand one of two targets the plan gave to one throw, and threw away every air dodge before the throw could follow |
| **`course-86`** | **557 (7.20)** | the same from nothing on aaf4b3980, with both mended. 573 (7.46) by the second plan of its first round, 66 minutes after the start; 558 trimmed; 557 by a pass. It ended by itself after 3 h 41 min |

- **The route carries out its plan throw for throw.** The plan (549 ticks, second of the list) gave three swords six targets, and so does the route. The first is thrown up and breaks 1, is caught in the air over the start and thrown on
  out of an air dodge (3 ticks in), breaks 2 at 279 and, falling, 5 at 469. The second breaks 6. The third, also thrown out of an air dodge (1 tick in), breaks 0 at 412 and, falling, 7 at 493. She breaks 8, 3, 4 and 9 herself.
- **The boost is what the throw at 2 and 5 rests on.** Of 46,080 ways of throwing the caught sword, 4,006 break both, all of them boosted. It adds 7.6 units of height.
- **How unattended.** No seed, order or input was given, and the loop was never restarted or touched. The planner was written while working on this course, its catches and boosts at the user's suggestion, and her vocabulary came from her loop on
  Luigi's course. One run from one start: how often it would come out so is not known.
- **No bomb-boost.** The route takes no damage and pulls no Bob-omb. Nothing in a plan or a search gives being launched a worth, so this does not show that a bomb-boost is no use here.

**Its four plans**

| Estimate | Search | |
|---:|---:|---|
| 548 | 794 | two targets left at 456, sooner than any other; then the stall below |
| 549 | **573** | |
| 564 | 650 | |
| 579 | 623 | |

An estimate says little of which plan will do best: one of four came under the record, and the spread of searches is far wider than that of plans.

- **A search can wait beside a throw it never makes.** In the 548 the leading states stood at about 6 ticks from target 9 by their price from tick 500 to 625, a Mr. Saturn in hand. From the route's state at 502, 252 of 5,400 crude
  falls and throws break 9 and the soonest does so at 567; the search did at 676 (`scratch/peach-samus/stall9.py`). Why it waits is not established.
- **The plan's allowance for a boost is smaller than a boost:** one cell of the grid, 4 units, against 7.6 measured. So some throws it could plan with are left out.
- **Plans need still targets.** Every target on Luigi's course moves, so nothing here helps Peach there.

## Peach on Fox's course (2027-01-01), stopped short of the record

The user's pairing, RTA 8.40 (628 ticks or fewer), with IBG and, at the user's asking, the C-stick. Stopped by the user the same day: progress with Peach had slowed, and she is to be taken up again later from the ground up. **No route was captured or registered.**

| Loop | Best | What it showed |
|---|---:|---|
| `course-87` | 932 (13.45, not captured) | its first plan (719) gave up at target 4; its second (730) kept to its plan for some 600 ticks, but for a throw at 1 and 2 planned at 495 and made at 734 |
| `course-88` | none | the same with targets given in the order they are made sure of; stopped within the hour |

The soonest plan was 726, some 100 ticks over what the record asks, so the plans and not only the searches fell short.

**Made on the way, and kept**
- **The C-stick as an origin mode** (`--cstick`, cf2669ecd): the four cardinals, and any direction for ASDI on the last tick of hitlag, by the user's rule. It attacks and throws without the 40-frame wait that A and Z put on the next catch in the air. Matched in Dolphin over 870 and 263 ticks.
- **Plans** know that wait, climb by a boost throw and by specials onto floors, go on with something else while an item is in the air, and take the course's throws (burners) as ways. A climb beside target 4 that an agent had called
  impossible was shown by the user to be possible with a boost throw: climbs are to be tried with items before they are ruled out.
- **`--flown`** counts a target broken from the throw that breaks it. 755 against 855 on one plan of Samus's course.
- **Blocks were hollow on the guide's map on 24 of 25 courses** (7490a3388): surveys stood fighters inside them and searches stood at their walls. Surveys and searches from before it, on any course, had this.

**Open, for when she is taken up again:** nothing values damage, which makes the next launch longer, or being launched by her own bombs; burners are surveyed at no damage only; the user's own 6.57 on Samus's course (kept apart from the search)
shows a plan the system did not find; and Samus's course has not been searched on the corrected map.

## Bowser on Pichu's course, from nothing (started 2027-01-01)

The user's next pairing: RTA 7.70, 462 frames, so 586 ticks or fewer beat it. No TAS is listed. Standard rules, steered flame, case `bowser-on-pichu-rng-cal-01` (calibration matched over its 240 ticks). Targets 1, 7, 8 and 9 move.
`course-89`: no seed, order or route; his vocabulary from the unattended loops on Ice Climbers', Ness's and Kirby's courses. `--cycles --intercept` for the moving targets, `--strikes` for the six that stand still; orders at 1500, passes and descents at 500.

- The first start ended in a minute: the frozen tree had no link to the captures, three surveys failed, and the loop went on past two of them without a word. A survey that fails now ends the loop.
- The second start's searches ended as they began: a constant added for Peach's falling items (813a67fb8) had the name of one that says where a fighter is set aside while its projectile flies, so no fighter with a projectile could be searched.
  Nothing tested had both. `test_frame_beam.py` now refuses a name given twice at the top of any module; it found a second, of no great effect.
- The third, at 23:48, is the run.

**7.48: 574 ticks, 449 frames, 13 frames under the record** (`beam-bowser-pichu-449-01`, pared, `matched_terminal` over all 574, registered, Lua `local/lua-out/bowser-pichu-7-48.lua` verified), 3 h 10 min after the start, untouched since. It breaks 3 9 4 8 7 1 2 5 6 0, 7 and 1 by one move.

| | Ticks |
|---|---:|
| Round 1, three orders from nothing | 707, 712, 717 |
| The first two refined | 622, 684 |
| First descent's base, the 622's order from nothing at 500 | 762 |
| 5 before 2 at the end | 722 |
| 7 before 1 | 620 |
| The right side turned about, 2 5 6 0 for 0 6 5 2 (`--descend-turned`) | **574** |

It is a descent's search and not refined. No flame in it: it makes no draw.

**7.15: 554 ticks, 429 frames, 33 frames under the record** (`beam-bowser-pichu-429-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-pichu-7-15.lua` verified), 4 h 30 min in. The same descent took 0 before 6 at 564 and had eight more asks without a gain; round 2 refined it: trimmed 562, passes 555 and 554, which went back to 6 before 0. The second descent goes on from it.

**7.11: 552 ticks, 427 frames, 35 frames under the record** (`beam-bowser-pichu-427-01`, `matched_terminal`, registered, Lua `local/lua-out/bowser-pichu-7-11.lua` verified), the loop's best. `course-89` ended by its hours at 10:17, 10 h 29 min from its start, never touched.

- **The order is settled as far as one change of it goes.** From the 553, 21 changes over two descents and nine orders of the model's found nothing sooner, and a pass and a trim took nothing off.
- **Noise from the origin** came to 553 and 552: two searches that share nothing but the order end a tick apart, so what is left is in another order or in something the search does not do, and not in more passes.
- **Where the time goes:** the way from 8 to 1 and 7 (111 ticks) and from 7 to 2 (91) are the longest, each about twice the straight line; then 5 (71), 4 (65), 6 (36) and 0 (32). 3 falls at 112 and 9 at 137.
- **The right side first** (0 6 2 5 1 7 8 4 9 3) was refined once, at 684, and not descended from: over 6% behind.
- No flame: no draw is made, and natively the route ends on the same frame on the plain boot (`bowser-on-pichu-cal-01`, calibration matched).

### A search's route lost as it ended (found 2027-01-02)

A search's helpers are forked from it and had its handler for a request to end, which raises an exit. Raised in a helper in the moment between its work and its own end, the exit
unwound the stack the helper was forked on and let go what was the search's: its scratch folder, which the search then wrote its finished route to.
In a stand-in the folder went 22 times in 12,392, and in 12,465 never once a helper told to end does so at once (`tidy.mortal`, held by `test_tidy.py`).

**Nineteen searches since November ended so**, found by the error in their logs: passes, searches of orders and descents, in loops on Marth's, Yoshi's, Samus's, Link's, Luigi's, Mewtwo's, Ice Climbers' and Pichu's courses.
Each counted as having found nothing. One was `course-89`'s (`descent-01/try-01-007`): it ended at about tick 655 where its base stood at 722, and its order was found again 20 minutes later by another way.
What the others would have been worth is not known.
