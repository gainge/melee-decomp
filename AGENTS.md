# Project preferences

## Python environments

The user prefers a virtual environment wherever practical for this project.
This preference applies to all agents working in this repository.

- Use the repository-local `.venv` for Python tooling and dependency installs.
  Create it with `python3 -m venv .venv` if it does not exist.
- In WSL/Linux, prefer explicit commands such as `.venv/bin/python` and
  `.venv/bin/python -m pip install ...` so activation is not required.
- For native Windows Python, use a separate `.venv-windows` environment and
  its `Scripts/python.exe`; do not share a virtual environment across OSes.
  The Target Test tooling targets Linux; working from Windows, see the archived
  [Windows and WSL hosts](research/target-test/archive/windows-wsl.md) notes.
- Do not install project dependencies globally or use `pip --target` as the
  default. If virtual environments are unavailable, explain the limitation
  before choosing a fallback.
- Keep virtual environments, downloaded dependencies, and extracted game
  assets out of version control. Record reproducible dependency requirements
  and setup commands with the tooling that needs them.

Recorded from the user's explicit instruction on 2026-09-11.

## Target Test native harness

For `research/target-test`, follow the current
[bounded native plan](research/target-test/native-plan.md). Native implementation
is the primary work; Dolphin supplies targeted regression evidence. Historical
reference-campaign gates (see [archive.md](research/target-test/archive.md)) do not block
starting the port. Preserve prior evidence and the runner sources each capture
executed; do not resume the broad legacy capture campaign by default.

The MVP is unpaused human fighter gameplay and game physics: input, action and
animation timing, movement, collision, targets, counts, completion/failure and
timing. Pause/unpause adds no benefit to the input-search objective and is out of
scope, along with CPU AI, general item behavior (including spawning and pickups),
taunts, d-pad input, respawn, the HUD, rumble and display-only or audio output
fidelity. A run is one self-contained stock from spawn to a score or a failure:
death and the failure outcome are modeled, rebirth is not. The d-pad's only
gameplay use is taunting, so runner inputs never press it; taunt input checks stay
original and taunt entries are explicit traps. Rumble is controller
feedback with no in-game effect. The HUD is display-only: model HUD code paths only
to the extent they affect gameplay state, timing or shared RNG, using the narrowest
equivalent, and do not mirror HUD lifecycles, layout or animation (see the
[HUD boundary](research/target-test/native-plan.md#hud-boundary)).
Item-system support is limited to targets, course flippers (stage-fixed items the
shared target-stage initialization spawns) and supported fighter attacks/projectiles.
A supported article's full lifecycle (hold, throw, drop and pickup, as with Peach's
turnips) is in scope. The only general items in scope are the ones Peach's down special
can pull (Bob-omb, Mr. Saturn, Beam Sword), and only when a pull spawns them.
A run keeps one fighter: Zelda/Sheik transformation is out of scope (Zelda from
the CSS, or Sheik selected by holding A at stage load), while the other form is
still created asleep beside it, as the original does.

Retain auxiliary computations only when they affect supported gameplay state,
timing or shared RNG, implementing only the behavior required by supported
fighter and physics paths. Engine dependencies must not expand the scope;
excluded features must not become implementation milestones or acceptance criteria.

Port fighters eagerly: bring in as much of a fighter's original gameplay code as
possible up front, with explicit traps only at excluded or unimplemented subsystem
boundaries, then rely on bit-exact comparison against full qualified references to
surface mismatches. Iterate on failures as they are encountered and raise the
ratchet floors; avoid slow one-action-at-a-time admission loops. Compiled code is
still not validated code (see the
[implementation rules](research/target-test/native-plan.md#implementation-rules)).

Requested by the user on 2026-09-27; HUD boundary added on 2026-10-01; eager-port
direction added on 2026-10-03; taunts, d-pad input and respawn excluded and course
flippers admitted on 2026-10-10; Peach's article lifecycle and pulled items admitted on
2026-10-10; Zelda/Sheik transformation excluded on 2026-10-11 (see
[Scope](research/target-test/native-plan.md#scope)).

Validation is as-needed. Every registered fighter matches its ratchet floors (a
moveset tour and a three-target break on its own course, or on Mario's course for the
bonus fighters); further evidence comes
from routes the harness produces. Agents may run
the full loop unattended: generate a DTM from a native route, capture it on the
host's Dolphin, import it, fix the divergences it surfaces, register the case and raise its
floor. A native route is a prediction until its capture matches. Comprehensive
moveset recording does not block runner or search work.

Mismatch pairings are in scope: any registered fighter on any of the 25 normal
courses, captured with the Force Stage gecko code on top of the generated
force-character boot (on Linux hosts; recorded 2026-11-07, see
[boot path](research/target-test/devbox.md#boot-path)). `GrTSk.dat` stays out of scope. The bonus fighters (both wireframes and Giga Bowser,
via the force-character code) are ported and registered. Each pairing uses one canonical clock. An
RNG outcome a route needs may be forced by a registered gecko code in capture with a
matching native override, or reached by searching inputs, delays or clock; a native
override with no capture-side equivalent is search guidance, never evidence.
The Invincibility Bypass Glitch is admitted as an optional origin mode, the one
rule-changing code in scope
([IBG](research/target-test/native-plan.md#optional-invincibility-bypass-glitch-ibg));
other rule-changing codes need their own decision.

RNG outcomes of moves are steered by registered per-fighter codes
([steered RNG](research/target-test/native-plan.md#steered-rng)), on by default for the
fighters that have one. Their times are labelled and share the pairing's one record, as
IBG times do. Peach's pull keeps its control-stick code; other codes use C-stick X.

Requested by the user on 2026-10-12; IBG admitted on 2026-11-26; steered RNG on 2026-12-21.

## Portable simulator (experimental)

The simulator builds and searches on Linux x86-64 and macOS on Apple silicon (Windows
through WSL) with nothing from outside but the user's own disc image; see the
[portable plan](research/target-test/portable-plan.md). `./btt` is the way in for people
and agents ([quick start](research/target-test/quick-start.md), skill `route-search`).

- Keep both hosts building with no bypassed check. Host differences go in
  `native/toolchain.py`, `native/tidy.py` and the arena's per-host files, not the engine.
- A search or tool must not require Dolphin, a calibration or another host's files. A
  fixed start (`FIGHTER@COURSE`, a chosen seed) serves wherever a captured origin does.
- Dolphin capture is an optional check of a result, on Linux hosts. A route without one
  is a prediction and is reported as one; this does not change how evidence is recorded.
- Ways of searching are strategies (`research/target-test/strategies/`) on the search API
  (`native/lab.py`), which itself holds no opinion of how to search. The course loop is one.
- The API is for agents to reason with ([agent guide](research/target-test/agent-guide.md)).
  Add to it what lets more be asked, or asked faster: general questions of the engine, open
  arguments, answers that say why. Do not build in a way of working; an approach worth
  sharing is a strategy or an example.
- Routes a person or an agent directs (orders, waypoints, chosen moves) are allowed and are
  kept apart from what the unattended search finds: register them with
  `--source-kind directed` and say in the notes what directed them. They never seed an
  unattended run whose result is to stand as its own.

Requested by the user on 2026-12-30; agent-directed routes on 2026-12-31.

## Run viewer and run registration

Discovered runs are browsed and played back in the run viewer
([run-viewer.md](research/target-test/run-viewer.md)), which runs on the devbox as
the `btt-run-viewer` systemd user unit on port 8766. A run is a `btt.route.v1` route
inside a `btt.run.v1` envelope under `research/target-test/runs/`; register new
records and translate experiments with the `run-register` skill
(`native/run_view.py register`). Evidence statuses come from the capture pipeline's
own records and are never written by hand; replay numbers are native-only.

Requested by the user on 2026-11-09.

The viewer's `/convert` page turns the user's own DTM recordings into verified Lua
tables ([conversions](research/target-test/lua-exports.md#conversions)). A conversion
is checked in Dolphin against the claimed time, and its registered extra codes
(C-Stick in 1P, UCF 0.73) are never native or capture evidence. Conversions stay
under `local/conversions/` and are not runs.

Requested by the user on 2026-11-24.

Unattended route searches run the course loop directly, as agents have run it so far
([course-loop.md](research/target-test/course-loop.md)). Searches can be launched and
followed from the viewer's search dashboard
([search-dashboard.md](research/target-test/search-dashboard.md)), backed by the
`btt-search` user unit.

Requested by the user on 2026-12-02.

## Dolphin capture execution

Captures run on the host's own headless Dolphin
([capture runtime](research/target-test/devbox.md#capture-runtime)): agents run them
directly through `route_capture.py` (`submit`, `calibrate`, `finish`) or
`scripts/capture_gameplay.py`, with no launcher, queue or approval step. Each capture
records the runner sources it executed; a runner change is a new runner version. The
old `local/` corpus is not copied to a new host; captures from its runtime form the
canonical set. The host compiler is the toolchain, with no containers. New hosts are
set up and checked with that document.

Recorded on 2026-11-07 for the move to a Linux devbox; the Windows capture tooling
(PowerShell launcher, capture queue and registered runners) was retired on 2026-11-07
at the user's request.
