# Record push: experiment log (from 2026-12-09)

Goal: the unattended system discovers and refines routes that beat RTA and TAS on three
pairings, with machinery that transfers across fighters and courses. Context:
[route-discovery-handoff.md](route-discovery-handoff.md). Branch `research/route-search-records`.

Ticks = frames + 125. The score is floor(frames × 100 / 60) centiseconds, so a bar is the most frames
whose score is under the record's.

| Pairing | RTA | TAS | Beat RTA at | Beat TAS at | Best at start | From nothing at start |
|---|---|---|---|---|---|---|
| Mario, Marth's (IBG) | 7.78 | 7.60 | ≤591 | ≤580 | 598 (7.88) | 689 |
| Pichu, Samus's | 6.55 | 6.25 | ≤517 | ≤499 | 498 (6.21), by a descent from a model pick | 506 |
| Ganondorf, Mewtwo's | 5.99 | 4.62 | ≤484 | ≤402 | none | none |

## Mistakes and surprises (read first)

- **Score rounding.** The score is floor(frames × 100 / 60) (`runs/*`: 373 frames = 621 cs). I first
  set bars by rounding; the handoff's "498 = 6.22" is really 6.21. Check a bar against a registered
  run's `claimed` block before using it.
- **A filter after an enumeration is not free.** The openings rule first lived in `Apart.__contains__`,
  which `ranked()` asks only of whole orders: a pick then took over 10 minutes (most of 10! walked).
  Pruned at the walk's first step, 23 s. Time a dry run of any change to the order picker.
- **`--save-frontiers` with `--ways` crashed** (E2's first start, 8 min lost): a state that rode a known
  route carries pads the search's own list lacks, and the frontier indexed pads by identity. Fixed
  (b5cf354ff). Launch a new combination of flags on a short stretch before a long run.

## Experiments

### E1. Ganondorf on Mewtwo's from nothing, current system (started 2026-12-09 23:30)

Transfer baseline: the most mature fighter on a course it has never seen. `course-40-ganondorf-mewtwo`,
arena 30, the handoff's settings (`--apart 0.33 --descend 2 --descend-hours 3`, beam 1500), 10 h.
Note: from round 1 the host was only ~52% busy (three searches of 10 workers; each director is serial).

### E2. Mario on Marth's (IBG): descent from the 598 route's order, with known ways (started 2026-12-09 23:45)

Question: can the descent better the system's own best order once its searches go by the known routes'
ways? Until now a descent searched by the guide alone (no `--ways`), so its base was a first search
(763 against a refined 739 in the handoff). Built: `order_descent --ways`, loop `--descend-ways N`
(off by default). Run beside E1 on the idle half: `descent-e2-mario-marth`, order 9,8,7,4,3,6,5,0,1,2,
ways = registered system routes 598/609/652/689, arena 12, jobs 2, 6 h, MemoryMax 9 G.

Also built, not yet run: `frame_course --descend-jobs` (neighbours searched at once; a bench showed four
searches of 8 workers do 2.2× one of 30), and `--apart` now also requires different first targets
(dry run on Marth's: openings 9, 1 and 5, where course-38's three all opened at 5; on Samus's, Pichu:
3,5,4,9,6,2,1,0,8,7 / 6,9,4,5,7,8,0,2,1,3 / 1,2,4,9,6,3,5,7,8,0, where course-36 refined two orders
opening at 3).
