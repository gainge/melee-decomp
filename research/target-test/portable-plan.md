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
| 3 | Full-speed branching | The arena matches cold replays exactly on both hosts, with throughput measured on real routes | Not started |
| 4 | Open search foundation | A small API (start, step, branch, keep, restore, batch) carries the course loop and short example strategies | Not started |
| 5 | Newcomer experience | One command sets up, checks, replays, searches and views, without systemd | Not started |
| 6 | Optional evidence | Dolphin capture is an add-on, and `AGENTS.md` says so | Not started |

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

## What a fixed start is

[`fixed_start.py`](native/fixed_start.py) makes a start from a fighter, a course, the
match rules and an RNG seed. The controller's state is what the game's initialization
leaves. The seed is chosen where a captured origin's is observed, and the Set RNG Seed
code puts the same seed in the real game at the same point, so a run found this way can be
captured. What differs from a record on a calibrated origin is the draws: a route that
turns on one needs its seed. Six of the 218 registered runs do, and are listed with a
seed that serves in [`run-seeds.json`](native/coverage/run-seeds.json).
