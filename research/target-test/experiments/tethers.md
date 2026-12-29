# Tethers in the search (2026-12-28)

What Z gives Link, Young Link and Samus, the Dolphin evidence for it, and what it does to their searches.
It is an option, off by default: `frame_course.py --tether` ([course loop](../course-loop.md)).

## What Z does

- **In the air, a tether, once until the fighter stands again.** It breaks targets from up to 73 units (Link), 53 (Young
  Link) and 82 (Samus) away, 9 to 27 ticks from the press. A cast that catches nothing leaves the fighter helpless.
- **Against a wall, a hang.** A press of A reels in and throws the fighter up, about 30 units over the hang.
- **On the ground, a grab**, which breaks targets in its reach.
- **With a bomb in hand** (the Links), a throw, and no tether.

## Dolphin evidence

Ten captures of short random inputs on each fighter's own course match on every tick, 3,471 in all:
`link-tether-01` to `04`, `young-link-tether-01` to `03`, `samus-tether-01` to `03`. Between them they cast at targets, hang
from walls, reel in, let go, grab, and throw and drop bombs. Four are floors. A reel-in that ends on a ledge never came up,
so nothing shows that the native game is right there.

## How the search has it

| Rule | Why |
|---|---|
| A tether already spent is part of a state | The same press does nothing until the fighter stands |
| A cast is followed by reeling in, from its first tick | Whether it will catch a wall is not known until it does, and judged by letting go every hang was worth nothing |
| A cast or grab nothing comes of is dropped | One can be begun from every state in the air, and they crowded out the states getting somewhere |
| A place counts only where the cast comes off from half the ways of moving and the fighter can act after | Most places a tether breaks a target from are flukes. Known by its best cast, one over a pit held Samus's search for 380 ticks |

## With it and without

First searches from nothing on each fighter's own course, three orders each of the model's own, `--beam 1000 --arena 15
--worker-gb 0.75`. Finishing ticks:

| | Order | Without | With | Pads tried, with against without |
|---|---|---|---|---|
| Samus | 3,6,9,4,5,7,8,0,2,1 | 888 | 887 | 1.57x |
| Samus | 3,8,0,1,2,6,9,4,7,5 | 842 | **788** | 1.76x |
| Samus | 3,7,5,4,9,6,8,0,2,1 | **1228** | 1295 | 1.70x |
| Link | 3,9,7,2,1,6,4,0,5,8 | 815 | **593** | 1.29x |
| Link | 6,4,1,2,7,9,3,0,5,8 | 674 | **543** | 1.17x |
| Link | 9,3,7,2,1,4,6,0,5,8 | 873 | **645** | 1.14x |
| Young Link | 4,5,7,6,8,9,3,0,1,2 | **1002** | given up at 6 targets | 1.70x |
| Young Link | 4,3,9,8,6,7,5,0,1,2 | **1183** | given up at none | 0.69x |
| Young Link | 4,9,7,5,6,8,3,0,1,2 | 1254 | **1112** | 1.46x |

- **The rule, set before any result:** on by default if it completes at least as many of the nine and is no later in the
  median. It completed seven of nine against nine of nine, so it is off, though it was 131 ticks sooner in the median of
  the seven both completed.
- **By fighter:** Link came sooner every time, by 131 to 228 ticks. Samus is about level. Young Link lost two of three.
- One search is one sample: the same order varies by tens of ticks for small reasons.
- At a beam of 500 the same change lost for all three fighters. Widths that narrow say little about first searches.

## Open

- What holds Young Link in his course's tube with Z.
- The guide does not price a wall tether as a way up, so a search uses one it comes by and does not make for one.
- Where the Links' bomb throws break targets from is not surveyed.
- Places ordinary attacks and projectiles strike from are also known by their best case (`strike_survey.py`,
  `shot_survey.py`), and may mislead every fighter's searches as a tether's did.

Scripts and logs: `local/scratch/tether/` (ignored by git), nine-order results in `compare4.txt`.
