# Portable simulator plan

An experimental line of work on the branch `research/portable-sim`, to be consolidated
later. The simulator and its search grew up on one Linux devbox beside a headless Dolphin.
This makes them usable by someone with a Mac or a Linux machine and their own copy of the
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
| 1 | Mac build | Both hosts build from the same source with no bypasses | Built and checked on macOS; the Linux gate has yet to run on this branch |
| 2 | Starts without Dolphin | Any registered fighter starts on any of the 25 courses with only an ISO | Done: gate test `fixed_start` plays all 725 pairings, and every tool's `--case` takes one |
| 3 | Full-speed branching | The arena matches cold replays exactly on both hosts, with throughput measured on real routes | Done on macOS; Linux's half was moved to its own file unchanged and only compiled |
| 4 | Open search foundation | A small API (start, step, branch, keep, restore, batch) carries the course loop and short example strategies | Done: [`lab.py`](native/lab.py) and three [strategies](strategies/README.md), gate test `lab`. The course loop runs as a strategy but keeps its own machinery under it |
| 5 | Newcomer experience | One command sets up, checks, replays, searches and views, without systemd | Done on macOS: [`./btt`](quick-start.md), a `route-search` skill, an unverified Lua export. A fresh clone was ready in 87 seconds. Not yet tried on Linux |
| 6 | Optional evidence | Dolphin capture is an add-on, and `AGENTS.md` says so | Done: nothing in `btt` needs it. Capture itself still runs on Linux only |

## How correctness is shown without captures

The registered runs carry their inputs and results, nearly all matched in Dolphin
through completion. [`replay_runs.py`](native/replay_runs.py) (gate test `runs`) replays
them all from fixed starts and requires every claimed tick, frame, outcome and target
count. This checks the whole engine on a new host in seconds. It is weaker than the
full ratchet, which compares the state of every tick with a capture: a difference that
changes no result goes unseen. Two things are still wanted from a host that has the
captures:

- a full gate run of this branch on Linux before it is merged;
- per-tick digests of the registered runs, committed, so that any host can prove its
  build identical and not only equal in its results.

## What branching costs on a Mac

One-tick branches from 200 states along registered routes, on an M2 Pro (eight fast cores,
four slow), 2026-12-30. "Forked" is the route server's branch, which the arena replaces.

| Start | A tick | Forked branch | Arena branch, 1 worker | Branches a second, 8 workers |
|---|---|---|---|---|
| `mario@link` | 16 us | 1311 us | 36 us | 151,681 |
| `peach@luigi:ibg` | 31 us | 1743 us | 61 us | 102,539 |
| `bowser@ice-climbers` | 39 us | 2261 us | 78 us | 80,984 |

Twelve workers did no more than eight, so an arena has as many as there are fast cores.
Loading another state costs 0.1 to 0.4 ms, nearly all of it copying memory.

## What the examples do

From nothing, on the same Mac with other searches running beside them (2026-12-30, three
workers each): `beam` cleared Mario on Link's course in 13.82 after 2.2 minutes and Luigi's own in
10.53 after 1.9. A minute of `tweak` with four workers brought Mario's to 12.90. The registered best on that pairing is
6.40, so the examples are places to begin and no rival to the course loop.

## What a fixed start is

[`fixed_start.py`](native/fixed_start.py) makes a start from a fighter, a course, the
match rules and an RNG seed. The controller's state is what the game's initialization
leaves. The seed is chosen where a captured origin's is observed, and the Set RNG Seed
code puts the same seed in the real game at the same point, so a run found this way can be
captured. What differs from a record on a calibrated origin is the draws: a route that
turns on one needs its seed. Six of the 218 registered runs do, and are listed with a
seed that serves in [`run-seeds.json`](native/coverage/run-seeds.json).
