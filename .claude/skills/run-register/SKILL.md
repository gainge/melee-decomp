---
name: run-register
description: Register a discovered Break the Targets run (a btt.route.v1 route from a search, splice, refinement or capture) as a btt.run.v1 run file so the run viewer (research/target-test/run-viewer.md) lists and plays it, or translate an existing experiment's routes into run files. Use this whenever a new best route or record is found for any fighter/course pairing, when the user asks to "add this run to the viewer", "register the route", "publish the 13.77", or wants an experiment's results browsable.
---

# Register a run

A run is one `btt.route.v1` route (origin + one controller pad per scene tick)
inside a `btt.run.v1` envelope: name, pairing, the author's claim, the evidence
status the capture pipeline recorded, and where it came from. Run files are
committed under `research/target-test/runs/<fighter>/<course>/<name>.json`. The
viewer rescans that folder on every request, so a new file shows up without a
restart. [run-viewer.md](../../../research/target-test/run-viewer.md) is the
design document; `research/target-test/native/run_view.py --help` the tool.

## Register one route

From the repository root, with the repository `.venv`:

```sh
.venv/bin/python -B research/target-test/native/run_view.py register ROUTE_OR_DIR \
    --name NAME --tags tag1,tag2 --notes "what this route is and how it was found" \
    --source-path research/target-test/experiments/<experiment> --source-commit <sha>
```

- `ROUTE_OR_DIR` is a route file (`best.json`, `route.json`), a run directory
  holding one (its `report.json` supplies the claim) or a registered
  `research/target-test/local/routes/<name>` directory (its `capture.json`
  claim and `validation.json` status are used). The name defaults to the
  directory's name; names are lowercase `[a-z0-9._-]`.
- The route is replayed on `build/run-viewer/native-gate` and the claim must
  agree on frames and outcome. Without that build, make it once:
  `.venv/bin/python -B research/target-test/native/gate.py --out-root build/run-viewer --quick`.
  `--no-replay` records a claim unchecked (say so in the notes); `--allow-mismatch`
  keeps a claim the replay contradicts, which is only right when the note explains
  why (a different build, a known divergence).
- A route that a person or an agent directed (an order, waypoints or moves of their choosing)
  takes `--source-kind directed`, and its notes say what directed it. What the unattended
  search found by itself does not.
- `--report FILE` names the claim's source when it is not beside the route. Any
  report shape the project writes is read (`final`, `best.state`, `prediction`).
  A horizon or a failure has frames but no time.
- The printed line is the record: the run file, the pairing, the claim and the
  evidence status. Commit the run file.
- On a host whose build passes the full gate, record the new run's digests, which
  other hosts prove their builds by, and commit them with it:
  `replay_runs.py --executable <build>/scene-start-probe --record`.
  If it cannot reach its claim from a fixed start, it turns on a draw: give it a seed
  in `native/coverage/run-seeds.json`.

## Translate an experiment

For an experiment whose results list routes (a `results.json`,
`qualifications.json` or a folder of run directories), register each completed
route the same way, in a loop, naming them after the experiment's own names and
tagging them with the experiment. Routes already captured (`local/routes/<name>`)
are the better source, since their evidence status comes with them. The viewer
also scans unregistered run directories live (`serve --scan LABEL=DIR`), so
in-flight work needs no registration; register what is worth keeping across hosts.

## What a run file never does

- Its pads are never edited: a different route is a different run with its own
  name. The viewer recomputes the route hash and refuses a mismatch.
- Its evidence status is never written by hand: `prediction` until the capture
  pipeline records a capture or a match for that route hash
  (`local/routes/*/capture.json`, `validation.json`). Registering does not
  qualify anything; replay numbers are native-only.
- `claimed` is what the author measured; the viewer shows its own replay beside
  it and flags disagreement rather than resolving it.

## Checking

`run_view.py index [--scan LABEL=DIR]` prints the catalogue as the viewer sees
it. `research/target-test/native/test_run_view.py` is the contract test (in the
gate as `run_view`). The viewer runs as the `btt-run-viewer` systemd user unit
on port 8766 (`scripts/linux-host/install_run_viewer.sh`).
