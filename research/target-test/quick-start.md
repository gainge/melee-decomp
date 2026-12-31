# Quick start

Break the Targets, simulated: the game's own code, run thousands of times faster than a
console, on any fighter and course, looking for a faster way round. You need a Mac with
Apple silicon or a Linux PC (Windows: Ubuntu under WSL), Python 3.11 or later, a few
gigabytes of disk and **your own disc image of Super Smash Bros. Melee, NTSC 1.02**.

## Set up

```sh
git clone <this repository> && cd melee-decomp
# put your .iso in research/target-test/resources/
./btt setup
```

It fetches two small tools, takes the game's files out of your image, builds the simulator
and proves it by replaying every registered run. It takes a few minutes, changes nothing outside this
folder and can be run again at any time. If something is off, `./btt doctor` says what, and
what to do.

The one thing it cannot install is a C compiler: `xcode-select --install` on a Mac,
`sudo apt install build-essential python3-venv` on Ubuntu.

## Use it

```sh
./btt starts                          # the fighters and courses there are
./btt map mario@link                  # a course as text and a picture
./btt replay mario@link               # play the best registered run of a pairing
./btt show mario@link                 # what that run does, target by target
./btt view                            # watch runs in the browser
./btt search mario@link               # look for a route, five minutes unless told otherwise
./btt search mario@link --strategy tweak --route build/btt/searches/<folder>
./btt export build/btt/searches/<folder> --out mario.lua
```

`FIGHTER@COURSE` names a start. Options follow colons: `peach@luigi:ibg` has the
Invincibility Bypass Glitch, `bowser@pichu:cstick` the C-stick (which single-player modes
ignore), `:seed=7` another roll of the dice.

A search keeps the best route it has found, in a folder under `build/btt/searches/`, and
can be stopped with Ctrl-C at any moment. How it looks is up to a *strategy*, a short Python
file: [strategies/README.md](strategies/README.md) lists those there are and says how to
write one. The API they share is [`native/lab.py`](native/lab.py), which works as well from a
notebook or a script of your own.

## What a result is worth

A route found here is a **prediction**. The simulator has matched Dolphin tick for tick on
over a hundred captured recordings, but a new route can reach something no recording did. To know, play
it in Dolphin: `./btt export` writes an input table for a Dolphin with Lua
([how](lua-exports.md)), and on Linux a route can be captured and compared automatically
([devbox.md](devbox.md)). Neither is needed to search.

## With an agent

The simulator answers questions fast enough to think with, and an agent that reasons about a
course (what to break last, where to shoot from) gets to a route far sooner than a search
that does not. Ask in plain words: "find a Fox run on Mario's course", "is there a quicker way
to the last three targets?", "write a strategy that goes for the far targets first". The
[agent guide](agent-guide.md) says what there is to work with, for an agent or a person; Claude Code
finds it through the `route-search` skill. `./btt doctor` is the first thing to run when something
does not work.
