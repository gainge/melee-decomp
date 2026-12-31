# Portable simulator plan

The simulator and its search grew up on one Linux devbox beside a headless Dolphin.
This plan makes them usable by someone with a Mac or a Linux machine and their own copy of the
game, usually with an agent helping, and makes Dolphin something a run can be checked
with and not something a search has to wait for.

The [native plan](native-plan.md) stays authoritative for the engine's scope and rules.
Nothing here relaxes them: the simulated game is the same game, bit for bit.

## Principles

- **One source, two hosts.** Linux (GCC) and macOS on Apple silicon (clang) build from the
  same tree with no bypassed check. Windows goes through WSL. Host differences live in
  one module per concern ([`toolchain.py`](native/toolchain.py) for the compiler and
  linker, `tidy.py` for processes and memory), never in the engine.
- **The game's disc image is the only outside requirement.** No capture, calibration or
  file from another machine is needed to start a run or a search.
- **Evidence is optional and never implied.** A result from a fixed start is a prediction.
  Only the capture pipeline's records make it more.
- **Few opinions about searching.** The foundation is starting, stepping, branching and
  keeping states quickly. The course loop is one strategy built on it.

## Phases

| # | Phase | Done when | State |
|---|---|---|---|
| 1 | Mac build | Both hosts build from the same source with no bypasses | Done: built and checked on both. The ratchet holds on Linux, every tick against the captures |
| 2 | Starts without Dolphin | Any registered fighter starts on any of the 25 courses with only an ISO | Done: gate test `fixed_start` plays all 725 pairings, every tool's `--case` takes one, and captured routes play from one exactly as from their captured origins |
| 3 | Full-speed branching | The arena matches cold replays exactly on both hosts, with throughput measured on real routes | Done on both |
| 4 | Open search foundation | A small API (start, step, branch, keep, restore, batch) carries the course loop and short example strategies | Done: [`lab.py`](native/lab.py) and three [strategies](strategies/README.md), gate test `lab`. The course loop runs as a strategy but keeps its own machinery under it |
| 5 | Newcomer experience | One command sets up, checks, replays, searches and views, without systemd | Done: [`./btt`](quick-start.md), a `route-search` skill, an unverified Lua export. A fresh clone was ready in 87 seconds on a Mac and 27 on the Linux devbox |
| 6 | Optional evidence | Dolphin capture is an add-on, and `AGENTS.md` says so | Done: nothing in `btt` needs it. Capture itself still runs on Linux only |

## How correctness is shown without captures

The registered runs carry their inputs and results, nearly all matched in Dolphin
through completion. [`replay_runs.py`](native/replay_runs.py) (gate test `runs`) replays
them all from fixed starts and requires every claimed tick, frame, outcome and target
count. This checks the whole engine on a new host in seconds.

A difference that changes no result would go unseen by that alone. So
[`run-digests.json`](native/coverage/run-digests.json) holds a running hash of everything
the engine reports of each run, noted every ten ticks, recorded on a host whose build
passes the full ratchet against the captures. The same test requires it, and says between
which ticks a run parts from it. `replay_runs.py --record` writes it anew, on such a host
only: recorded from a build nothing has checked, it would prove nothing.

On Linux four builds agree on all 175,248 ticks of the 226 runs (2027-01-02). It has yet to
be tried on macOS. A difference there can be in the engine or only in how the two C
libraries print a number, and which it is has to be found before the digests are changed.

## What branching costs

One-tick branches from 200 states along registered routes, on an M2 Pro (eight fast cores,
four slow), 2026-12-30. "Forked" is the route server's branch, which the arena replaces.

| Start | A tick | Forked branch | Arena branch, 1 worker | Branches a second, 8 workers |
|---|---|---|---|---|
| `mario@link` | 16 us | 1311 us | 36 us | 151,681 |
| `peach@luigi:ibg` | 31 us | 1743 us | 61 us | 102,539 |
| `bowser@ice-climbers` | 39 us | 2261 us | 78 us | 80,984 |

Twelve workers did no more than eight, so an arena has as many as there are fast cores.
Loading another state costs 0.1 to 0.4 ms, nearly all of it copying memory.

On the Linux devbox (32 threads, 2027-01-02), branches of one tick from 200 states, 64 from each, on these pairings'
soonest registered runs: 46,000, 28,000 and 21,000 a second with one worker, and some 245,000, 200,000 and 185,000 with 32.

## What the examples do

From nothing, on the same Mac, two at once with four workers each (2026-12-31): `beam` cleared Mario on
Link's course in 13.28 after 0.8 minutes and Luigi's own in 7.40 after 0.5, and bettered neither in the minute
after. The registered best on the first is 6.40, so the examples are places to begin and no rival to the course loop.

## What agents do with it

The [search API](agent-guide.md) is judged by what an agent new to it gets from a plain request: "the fastest
run you can get me in so many minutes". Opus 5.6 at medium effort, four workers, 2026-12-31, on pairings with no
registered run. All are native predictions of directed routes, one trial of each, so a small difference means nothing.

| Request | Minutes | Tools | Result |
|---|---|---|---|
| Fox on Peach's course | 15 | branching, distances and the example strategies only | 8.11 |
| | 15 | `reach`, `way`, `short`, `compare` | 7.41 |
| | 45 | the same | 7.35 |
| | 45 | with `legs`, `tour`, `trim`, `rework`, climbs in the distances | 6.23 |
| | 45 | with `relay`, `hits`, `timings`, given the 6.23 to better | 5.62 |
| Captain Falcon on Dr. Mario's | 15 | the first of all these | 7 of 10 targets |
| | 15 | the second | 20.05 |
| | 45 | as the 6.23 | 16.72 |
| | 45 | with `join`, `along`, `stages`, given a 16.36 to better | 13.38 |
| Sheik on Captain Falcon's | 15 | the first | 17.46 |
| | 15 | the second | 10.70 |
| | 45 | as the 5.62 | 9.90 |
| | 45 | as the 13.38, given a 9.85 to better | 9.83 |

What was learned of the tools:

- Time alone was worth little (7.41 to 7.35), and time with better questions to ask a good deal.
- The largest single gain, from 6.23 to 5.62, was an idea about one recovery (land on a moving platform, two jumps, a jump off a wall, a
  side special through the next target) that no search had come to. The searches made it fit and took the last ticks off. Captain Falcon's 13.38 was another: one climb of the
  left side in place of two. Where no such idea came (Sheik's 9.83), forty-five minutes were worth a frame.
- An agent's gain is in choosing an order, in saying where a leg should leave the fighter, and in seeing which stretch of a
  route is slow. What it loses is mostly to searches that fail without a reason it can use, or that lose what they found.
- A table of what legs cost is a place to begin and no more: it is measured from rest, and neither of the two last orders
  was near the top of it.
- Sooner ways through a stretch are easy to find and mostly do not fit what follows. Joining them is the work: `along` changes
  the rest of a route to fit as it goes, and `join` looks for a way into it.

## What a fixed start is

[`fixed_start.py`](native/fixed_start.py) makes a start from a fighter, a course, the
match rules and an RNG seed. The controller's state is what the game's initialization
leaves. The seed is chosen where a captured origin's is observed, and the Set RNG Seed
code puts the same seed in the real game at the same point, so a run found this way can be
captured. What differs from a record on a calibrated origin is the draws: a route that
turns on one needs its seed. Six of the 226 registered runs do, and are listed with a
seed that serves in [`run-seeds.json`](native/coverage/run-seeds.json).

Given a captured origin's seed and rules, a fixed start plays its route the same, tick for tick: of the 110 captured
routes the devbox holds, all 109 whose steered-RNG rules are today's (2027-01-02). One field differs, once, at the match's
start: the buttons let go of in the menu, which nothing after it reads.
