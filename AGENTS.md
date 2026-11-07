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
starting the port. Preserve prior evidence and registered/executed runners; do not
resume the broad legacy capture campaign by default.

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

Validation is as-needed. Every registered fighter matches its recording through
completion; further evidence comes from routes the harness produces. Agents may run
the full loop unattended: generate a DTM from a native route, capture it through the
queue, import it, fix the divergences it surfaces, register the case and raise its
floor. A native route is a prediction until its capture matches. Comprehensive
moveset recording does not block runner or search work.

Mismatch pairings are in scope: any registered fighter on any of the 25 normal
courses, captured with the Force Stage gecko code on top of the generated
force-character boot (on Linux hosts; recorded 2026-11-07, see
[boot path](research/target-test/devbox.md#boot-path)). `GrTSk.dat` stays out of scope. The wireframe fighters (via the
force-character code) follow once ported. Each pairing uses one canonical clock. An
RNG outcome a route needs may be forced by a registered gecko code in capture with a
matching native override, or reached by searching inputs, delays or clock; a native
override with no capture-side equivalent is search guidance, never evidence.

Requested by the user on 2026-10-12.

## Dolphin capture execution

For future authorized Dolphin captures, use the stable launcher described in
[research/target-test/dolphin-launcher.md](research/target-test/dolphin-launcher.md).
Invoke its exact documented PowerShell `-File` prefix with varying parameters so
the saved launcher approval can apply. Use `-Plan` before a new invocation.
Finalize and register new runner versions with `register_probe.py`; preserve
registered/executed versions. Let existing captures finish before switching;
do not launch concurrently with legacy runners or stop another Dolphin session.
The launcher changes execution tooling, not the task's acceptance criteria.

Requested by the user in a side conversation on 2026-09-13.

Agents outside the Windows checkout (the ext4 clone and its worktrees) request
captures through the [capture queue](research/target-test/dolphin-launcher.md#capture-queue)
instead of invoking the launcher themselves: submit a job with a fresh trial and a
`--requester` naming the agent, `wait` for it, then import its result yourself.
Unattended runs are limited to the probes in `dolphin-queue-policy.json`; other
probes wait for the user's interactive approval. Do not approve jobs, edit the
policy, run a second watcher or remove `watcher.lock`.

Requested by the user on 2026-10-07.

On a Linux host (such as the devbox), captures run on the host's own headless
Dolphin ([Linux host setup](research/target-test/devbox.md#capture-runtime)), and the
Windows launcher, capture queue and approval rules above do not apply: agents run
captures directly, with no approval or queueing step. Until the Linux capture runner
is in place, stop at the capture request and report it, and treat native routes as
predictions. The old `local/` corpus is not copied to a Linux host; captures from its
runtime form a new canonical set. The host compiler is the toolchain, with no
containers. New hosts are set up and checked with that document.

Recorded on 2026-11-07 for the move to a Linux devbox.
