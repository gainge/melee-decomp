# Run viewer

A browser page, served from the devbox, for browsing and playing back discovered
Target Test runs on any fighter/course pairing. It grows out of the
[stage viewer](native/README.md) (`stage_view.py`), which proved the pattern:
Python evaluates the model and ships plain documents, the page only draws. The
[native plan](native-plan.md) governs what the engine models; nothing here adds
scope to it.

## What a run is

A run is one stock from spawn to a score or a failure, defined entirely by its
inputs. The project already has that object: `btt.route.v1`, one port-1 controller
record per scene tick from a named origin (a qualified case's start state, which
fixes the pairing, seed, controller history and IBG mode; a seed chosen for the run is named beside it). Every search, refinement,
splice and capture writes it (`best.json`, `route.json`), its SHA-256 is the
identity qualifications and captures bind to, and `route.py` replays it on a
native build. The viewer keeps it as the payload and does not invent a second
input encoding.

What the route lacks is a place in a catalogue: a name, the pairing in words,
what its author measured, and what evidence backs it. That is the envelope:

```json
{
  "schema": "btt.run.v1",
  "name": "gx-steered-826-01",
  "fighter": "ganondorf", "course": "fox-targets",
  "route": {"schema": "btt.route.v1", "origin": "ganondorf-gx-cal-01", "pads": ["0040000080808080", "..."]},
  "claimed": {"match_frames": 826, "centiseconds": 1377, "outcome": 6, "scene_ticks": 951},
  "evidence": {"status": "matched_terminal", "validation": "local/routes/gx-steered-826-01/validation.json"},
  "source": {"kind": "experiment", "path": "research/target-test/experiments/ganondorf-fox", "commit": "e6147eadf",
             "route_path": "local/ganondorf-fox/opening-sdi-join07/best.json"},
  "tags": ["record-campaign"], "notes": "...", "created": "2026-11-09"
}
```

- `route` is inline, so a run file is self-contained and survives `local/` not
  travelling between hosts (a 1000-tick route is about 20 KB).
- `claimed` is what the writer measured. The viewer replays every run and shows
  its own numbers; a disagreement is flagged, never silently resolved.
- `evidence.status` is one of `prediction` (native only), `captured` (a Dolphin
  capture exists) or the validation's own status (`matched_interval`,
  `matched_terminal`, a divergence). It is read from the registered
  `local/routes/<name>/validation.json` when one is named, so the viewer cannot
  claim more than the capture pipeline did.
- Run files live under version-controlled `research/target-test/runs/<fighter>/<course>/<name>.json`.
  Registering a run is writing that file; `run_view.py register` does it from any
  `best.json` (origin → pairing, report → claimed, `local/routes` → evidence).

The viewer recursively scans local search and refinement outputs by default,
including `best.json`, `route.json`, and named JSON routes nested under `local/`.
It accepts route/run schemas, skips files larger than 2 MiB and ignores runtime,
capture and export storage. Extra `--scan [LABEL=]DIR` roots are recursive too.
Unregistered routes need no Dolphin verification to appear: they are predictions
unless existing capture evidence matches their route hash. Discovery is read-only.
Partially written JSON is retried on the next refresh.

## Playback document

Replaying a route on the native build yields `btt.run-view.v1`: per tick the
fighter's position, velocity, motion id, animation frame, facing, ground/air,
damage, jumps, the broken-target mask, match frame, timer seconds and
subframes; per tick the live items (targets, projectiles, pulled items) from the
server's `I` reply; and, from its read-only fighter reply ('F'), the fighter's
silhouette: ECB diamond, hurt capsules, active hit capsules and the current animation
name. The game refreshes hurt positions only when a hitbox is near, so the reply
applies each hurt capsule's bone transform itself, as the collision pass does. Asking
for the silhouette every tick leaves the run's state and hash unchanged.
The stage comes from `stage_view.load_course` (lines, moving joints, targets,
camera and blast frame), so stage animation is the model's and the fighter is
the engine's. Documents are cached by route SHA-256 and build digest under
`build/run-viewer/cache/`; a replay of a 1000-tick route takes a few seconds.

Motion labels come from the decomp's `ftCommon_MotionState` enum
(`src/melee/ft/kinds/ftCommon/forward.h`) and the fighter's own enum where one
exists, then the `// ftXx_MS_Name = N` annotations of its motion table, with the
engine's animation name beside it; a fighter without names shows its animation name
and numeric id.

Replay output is native-only: the page labels it so and shows the evidence
status next to every number.

## Page

One page, two regions:

- **Browse**: a filterable table of runs (fighter, course, status, time, name,
  tags, text search), sorted by time by default, grouped per pairing with the
  best run marked. An IBG badge identifies runs on an IBG origin, and a Steered RNG badge those on one with its
  fighter's [outcome code](native-plan.md#steered-rng).
  A row shows its time difference from the user-entered record for its pairing in
  `runs/records.json`. IBG times are as valid as standard ones, as on modern
  leaderboards, so a pairing has one record and one best whatever the mode; a record
  set with the glitch carries `"ibg": true` and shows an IBG note.
  **Refresh runs** scans again without reloading the page or interrupting the
  player. The list shows its refresh time and discovered-run count; **Clear
  filters** restores visibility if saved filters hide predictions or unfinished
  routes. Identical routes are hidden by default through the duplicates filter.
  Discovery does not launch a replay for every search candidate: report claims
  and existing cached results populate the table, and selecting a route replays
  it natively. Registered runs retain background replay filling.
- **Player**: canvas with the stage, targets (present/broken), items, the
  fighter silhouette, facing and motion label; a trail of recent positions; the
  input of the current tick (stick, buttons) read straight from the pad record.
  Transport: play/pause, speed, scrub, single-tick step, jump to next target
  break, with the scene tick, match frame and in-game timer (`SS.CC`, the
  score's own units) shown together. Keyboard: space, arrows, shift-arrows,
  `[`/`]` for breaks, `1`–`9` for the Nth target break (targets broken together
  take consecutive numbers) and `0` for the start.

The page is plain HTML, CSS and JavaScript with no build step, like the stage
viewer; the drawing core is small (lines by kind, targets, capsules) and kept
separate from the stage viewer's so neither page's tests depend on the other.

## Service

`run_view.py serve --host 0.0.0.0 --port 8766 --build-dir build/run-viewer/native-gate`
runs under a systemd user unit (`~/.config/systemd/user/btt-run-viewer.service`;
lingering is already enabled for the user, so it starts at boot). It binds every
interface and is reachable over the LAN and Tailscale addresses. The viewer
caches catalogue replays made with its own build (`build/run-viewer`). Search
results use the job's search build for playback. Historical loops without a
recorded build use the configured search build. Managed searches and DTM
conversions keep their outputs under `local/`. Explicit dashboard registration
writes a run envelope under `research/target-test/runs/`.

## Registering runs (skill)

A skill, `run-register`, tells an agent how to add a run when a record is found
or an experiment finishes: run `run_view.py register ROUTE --name --notes
[--report] [--tags]`, check the replay agrees with the claim, commit the run
file. It also covers translating an existing experiment's routes (its results
or qualification files) in bulk, and what never to do (edit a route's pads,
mark evidence the capture pipeline did not produce).

## Lua exports

Registered and discovered runs offer **Prepare Lua export** in their details; it
runs on a separate low-priority worker. Once independent Dolphin playback verifies
the outcome, exact internal timer and endpoint targets, **View Lua** (with **Copy
Lua**) and **Download Lua** become available, with **Download input_runner.lua** beside
a table that carries [pre-run inputs](lua-exports.md#pre-run-inputs). This **Lua outcome
verified** label does not change the run's native capture evidence. Setup, the CLI and compatibility limits
are in [Lua exports](lua-exports.md).

## DTM conversions

`/convert`, linked from the viewer header, turns a recording made on the user's own
Dolphin into a verified Lua table. This workflow uses standard origins. Lua
exports of native routes inherit IBG from the route's origin. [Conversions](lua-exports.md#conversions).

1. Upload a cold-boot movie and review what was detected: player port, poll rate,
   controller origin, start anchor and C-stick use.
2. Choose the pairing and the claimed time.
3. Tick the codes the run was recorded with. C-Stick in 1P is ticked when the movie
   uses the C-stick and UCF 0.73 by default; a choice made on the page wins, then
   detection, then the browser's last choice.
4. Follow the job. Each start tried is shown, then the input changes and the
   verification.

The page is plain HTML/JS like the viewer, with no installable app. Results stay in
the page's list of conversions, never in the browse table.

## Search dashboard

The viewer also serves the [search dashboard](search-dashboard.md) at `/search`, for
launching and following search jobs and verifying and registering what they find.

## Tests

`test_run_view.py` runs in the gate (`run_view`). The optional
`native/test_run_view_browser.py --out LOCAL_DIRECTORY` checks live refresh discovery,
prediction playback, changing/removing a route, and preserving the player's selected
tick, with the same Playwright setup as the Lua export browser check. Its temporary
route stays in ignored local storage and is removed on exit.
