# Route discovery and refinement: handoff (2026-12-09)

Where the unattended route system stands, what was learned getting here, and what to do next.
The full evidence is in [navigation-history.md](navigation-history.md); the runbook is
[course-loop.md](../course-loop.md).

## Goal and ground rules

Find and refine Break the Targets routes competitive with the best known times, unattended.

- No agent-chosen orders, constraints, inputs or grafts as system inputs. Records, splits and
  TAS descriptions are for comparison only.
- A native route is a prediction until its Dolphin capture matches. Evidence statuses come from
  the capture pipeline, never by hand.
- Hand probes are diagnostics; routes found with a hand-chosen order are not registered as
  system results.
- Learned value functions or RL only after discussion with the user.
- IBG is off unless the user says so (Mario on Marth's uses the IBG case).

## Results

Ticks are frames + 125. All routes below are captured, matched and registered.

| Pairing | Best | From nothing, unattended | Known times |
|---|---|---|---|
| Pichu, Samus's | 498 (6.22) `beam-pichu-samus-373-01` | 506 (6.35) `loop-pichu-samus-381-01` | RTA 6.55 |
| Mario, Link's | 509 (6.40) `beam-mario-link-384-01` | 512 (6.45) `loop-mario-link-387-01` | RTA 6.67, TAS 6.11 |
| Mario, Marth's (IBG) | 598 (7.88) | 689 (9.40) `loop-mario-marth-ibg-564-01` | RTA 7.78 |

The user has not yet watched the 498 and 506 Pichu routes.

## How the system works now

1. **Course loop** (`native/frame_course.py`): surveys the fighter's moves and shots, proposes
   orders from a pairwise cost model (`frame_orders.py`), searches them (`frame_beam.py`, beam
   1500) and refines the soonest.
2. **Order descent** (`native/order_descent.py`, `--descend N --descend-hours H` in the loop):
   takes the soonest orders and betters each one move at a time. A neighbouring order is
   searched from the base search's saved frontier where the two part, and is given up when it
   falls behind the base search. No cost model is involved: search is judged against search.
3. **Refinement** (`polish.py` and the loop's passes), then capture (`route_capture.py`) and
   registration (`run_view.py register`).

Diagnostics: `leg_audit.py` (where a route spends its ticks), `BTT_TRACE_PLACES`,
`BTT_TRACE_SETTLE`.

## What was learned

- **An order's cost is known only by searching it.** The pairwise model's sums are not what
  routes run: a shot in flight makes the next leg cheap, and neighbouring orders can lie 90
  ticks apart. Model-ranked neighbour walks, explore-first picks and the order sketch all failed
  as order choosers. Opening pace does not predict totals.
- **The first search is nearly the answer for its order.** Beam 1500 lands within about 1% of
  what hours of refinement reach, so the leverage is in which orders get searched.
- **Most winning order changes are small.** Of 14 moves taken on Samus's course, 12 were adjacent
  swaps and 2 moved three targets.
- **Asked order and broken order differ on most routes.** Asking for the route's own break order
  is a cheap first try and has paid up to 41 ticks.
- **Same targets broken is not the same position.** Pichu's 498 order arrives 26 ticks late at
  its seventh target and leaves 34 sooner. The descent allows a neighbour to be 30 ticks late
  where it first rejoins. That figure rests on two cases and costs time elsewhere.
- **On Link's course the order is not the gap.** The system finds the TAS order (last two
  targets reversed) by itself; the remaining 16 or so ticks are in fine movement, most of it
  between the fourth and eighth targets.
- **Throughput.** The search's look-ahead is about 96% of engine ticks; roughly 40% of wall time
  is a single-threaded director. Two loops side by side do about 1.4 times the work of one for
  opening rounds, but starve the descent, which already splits its workers.
- **Tested and left out:** narrow-beam screening of neighbours (a quarter of the cost, but
  discards marginal winners), three-way steering, hold pricing on Mario (neutral).

## Known weaknesses

- Descent tries take 5–15 minutes at full workers and 15–50 at half, so three hours covers a
  small share of 200 neighbours.
- A descent's base is a fresh search of its order and can start behind the refined route the
  order came from (763 against 739 on Marth's).
- Polish compares search credit ticks with route break ticks, which flatters shots.
- From nothing, Marth's course is 91 ticks behind the earlier best; its first round alone took
  seven hours.
- C-stick support is deferred.

## Suggested next steps

1. Rerun Mario on Marth's alone at full workers with a longer budget (about 16 hours, four per
   descent).
2. Start a descent from the refined route's own frontiers rather than a fresh base search.
3. Gather more descents before tuning the 30-tick allowance or the queue mix.
4. Fix the polish credit-against-break comparison.

## Practical notes

- Branch `research/target-test`; work is committed locally and not pushed (no push credentials
  on the host).
- Searches use `build/host-23/native-gate`; `build/host-22` is stale.
- Long runs go in `systemd-run --user` units with absolute paths and a memory limit; background
  waits end after two hours and need re-issuing.
- Run outputs are under `local/tour/` (`course-36` Pichu, `course-37` Link, `course-38` Marth).

## Update 2026-12-11 (record push)

Work since this handoff is logged in [record-push-log.md](record-push-log.md) (branch
`research/route-search-records`): experiments, results and the mistakes made on the way.

| Pairing | Best now | Records |
|---|---|---|
| Ganondorf, Mewtwo's | **412** (4.78) `beam-ganondorf-mewtwo-287-01` | RTA 5.99 beaten; TAS 4.62 needs ≤402 |
| Pichu, Samus's | **498** (6.21) `loop-pichu-samus-373-01`, from nothing | RTA 6.55 and TAS 6.25 beaten |
| Mario, Marth's (IBG) | 598 (7.88), unchanged | RTA 7.78 needs ≤591, TAS 7.60 ≤580 |

What changed in the descent and the loop (flags in [course-loop.md](../course-loop.md#recommended-settings)):
searches by the known routes' ways, or by the guide alone where that base is sooner (`--descend-ways`,
`--descend-both`); a queue of runs turned about by climbing saved (`--descend-turned`); asks ended by a sooner
neighbour asked again; phases from the best with refinement between (`--descend-again`, `--descend-stale`,
`--descend-near`); escapes from skipped bases and near misses (`--escape`, `--descend-suffixes`); no model
rounds after descents (`--after-descent 0`).

Open: Ganondorf's 412 is bound at the end by target 9's cycle (every faster prefix waits for it); Mario's 598
is a floor of single moves in both descent regimes tried.

## Update 2026-12-12

Details and mistakes in [record-push-log.md](record-push-log.md) (E10–E17).

| Pairing | Best | Bars (RTA / TAS) |
|---|---|---|
| Pichu, Samus's | 498, from nothing | both beaten |
| Ganondorf, Mewtwo's | **410** (4.75) `loop-ganondorf-mewtwo-285-01`, from nothing in 16 h (E18) | ≤484 beaten / ≤402 |
| Mario, Marth's (IBG) | 598; from nothing with the new loop 613 (E14+E19, the 598's order; the old loop's 689) | ≤591 / ≤580 |

- Both floors ride a throw by the course: Ganondorf's by lines that hurt (`grTMewtwo_802224B4`), Mario's by a flipper.
  Leads made elsewhere (polish, descents, other families) meet the route again at the throw. A launch survey fed
  to the guide (`research/forecast-wip`, `launch_survey.py`) did not help: neutral on Mario, worse on Ganondorf.
- Moving targets: the cycle survey missed every target on Mewtwo's course (799-tick cycle); fixed, and the loop can
  survey them first (`--cycles`).
- A quarter to a half of descent hours go to asks whose lead (same targets broken sooner) did not hold. A forecast
  (tick + the cut's own ticks to the next target) tells a shot's lead apart and fails at the course's throws.
- Open question for the user: mismatch TASes may use the C-stick code (`cstick-single-player-code`), which the port
  does not model.
- What made the from-nothing runs: `--cycles`, the descent with ways, the turned queue, `--both`, later phases, and an
  escape held to near misses with 70% of targets down and skipped bases within 15% of the best.

## Update 2026-12-14: Ganondorf on Mewtwo's with IBG

| Pairing | Best | Bars (RTA / TAS) |
|---|---|---|
| Ganondorf, Mewtwo's (IBG) | **393** (4.46) `loop-ganondorf-mewtwo-ibg-268-01`, from nothing in 9 h (E22) | ≤483 / ≤401, both beaten |

- The loop that made the standard 410 (E18's settings) ran unchanged on a new IBG case: round 1 520, refined 494,
  descents to 424 and 400, refined to 393. Captured and matched.
- The score is seconds × 100 + 99 × subframes // 59. Earlier notes used floor(frames × 100 / 60), which put
  Ganondorf's bars one tick loose (484 / 402); the other pairings' bars were right.
