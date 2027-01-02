---
name: route-search
description: Set up and use the Break the Targets simulator through the `btt` command and its Python API, on macOS or Linux and without Dolphin - look at courses and runs, ask what moves would do, work out or improve a route on any fighter and course, run or write a search strategy, watch and export results. Use this whenever the user wants to try the simulator, find or improve a route ("find a faster Mario run on Link's course"), wonders whether something is possible ("can Fox hit the left targets from the platform?"), asks how to search, wants a new strategy or search idea tried, or has trouble with setup or the build.
---

# Work out routes

`./btt` at the repository root does everything here. If anything is off, `./btt doctor` says what and how
to put it right (usually `./btt setup`). The game's disc image has to come from the user: never look for
one to download.

**Read the [agent guide](../../../research/target-test/agent-guide.md) first.** It says what can be asked of
the simulator, what each question costs and what to know of the game. The docstrings of
[`lab.py`](../../../research/target-test/native/lab.py) are the reference for the Python side.

There are two ways to a route, and they combine:

- **Reason, and ask.** Look at the course, form an idea, have the simulator say in seconds whether it
  holds, and build on what does. This is what gets to a good way round quickly.
- **Let a search run.** `./btt search START --strategy S --minutes N`, in the background. The
  [strategies](../../../research/target-test/strategies/README.md) differ in what they need: nothing
  (`beam`, and `scout`, which looks for an order), a route (`rework`, `tweak`, `relay`), a route or an order
  (`ticks`: a stretch of a route from a tick on, on every input; `relay`: several of those at once), hours (`course`).
  This is what gets the last
  ticks out of a way that is settled. A record the system is to find with no hand in it is the
  `unattended-search` skill's, and only when the user asks for one. A new way of searching is a new file, passed by its path; do not change
  `native/` for one, and compare ideas on two or three pairings with the same minutes.

Spend the user's time as they asked: a quick answer now with what would better it is often worth more than
a better one later. The two can run side by side: a search left to itself while you look at the course costs
nothing but its `--workers`, and what it finds is a route to improve on or to learn from. Look at a picture
of the course before planning a way round it.

## Say what a result is

- A route is a **prediction** until Dolphin has played it. Say so with the time, and never write an evidence
  status by hand. Dolphin capture is Linux only and optional ([devbox.md](../../../research/target-test/devbox.md)).
- Judge a route by `./btt replay`, not by what a script or strategy printed.
- "Unsupported" stops mean the route reached something the simulator does not model. The route has no score;
  that is not a crash to work around.
- Say how it was come to: your own directing, a strategy and its minutes, and whether it was still improving.

`./btt view` plays runs in the browser and `./btt export ROUTE --out FILE.lua` writes a table for Dolphin. To
keep a route in the repository, use the `run-register` skill with `--build-dir build/btt/native-gate`.
