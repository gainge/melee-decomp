---
name: route-search
description: Set up and use the Break the Targets simulator through the `btt` command, on macOS or Linux and without Dolphin - replay runs, search for routes on any fighter and course, write or change a search strategy, watch and export results. Use this whenever the user wants to try the simulator, find or improve a route ("find a faster Mario run on Link's course"), asks how to search, wants a new strategy or search idea tried, or has trouble with setup or the build.
---

# Search for routes

`./btt` at the repository root does everything here. [quick-start.md](../../../research/target-test/quick-start.md)
is the user's page; read [strategies/README.md](../../../research/target-test/strategies/README.md) before writing a strategy.

1. **Check the host.** `./btt doctor`. It stops at the first thing wrong and says what puts it right,
   usually `./btt setup`. The game's disc image has to come from the user: never look for one to download.
2. **See what is known.** `./btt replay FIGHTER@COURSE` plays the best registered run of the pairing, if there is one.
   That time is what a search has to beat.
3. **Search.** `./btt search FIGHTER@COURSE --minutes N` in the background, since it runs for all of its minutes. It prints a
   line per better route and keeps the best in the folder it names. Start with a few minutes of `beam`; give what it finds to
   `--strategy tweak --route FOLDER`; for a serious attempt use `--strategy course` and hours.
   One search uses every fast core, so run one at a time.
4. **Try ideas as strategies.** A new way of searching is a new file with `search(lab, args, best)`, passed by its path. Do not
   change `native/` for one. Compare ideas on the same start with the same minutes, on two or three pairings: one result
   on one pairing says little.
5. **Show it.** `./btt view` plays runs in the browser. `./btt export ROUTE --out FILE.lua` writes a table for Dolphin.

## Say what a result is

- A route is a **prediction** until Dolphin has played it. Say so when reporting a time, and never write an evidence
  status by hand. Dolphin capture is Linux only and optional ([devbox.md](../../../research/target-test/devbox.md)).
- Judge a route by `./btt replay`, not by what a strategy printed.
- "unsupported" stops mean the route reached something the simulator does not model. The route has no score; that is not a crash to work around.
- Report the budget with the result: minutes, workers, strategy, and whether it was still improving when it ended.

To keep a route in the repository, use the `run-register` skill with `--build-dir build/btt/native-gate`.
