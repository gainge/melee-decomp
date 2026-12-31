# Target Test native runner

A headless native build of Super Smash Bros. Melee's Break the Targets that runs the
original decompiled gameplay code against real game assets and reproduces Dolphin
bit for bit from controller input.

- **Long term:** a standalone runner for high-throughput route emulation and input
  search.
- **Current focus:** the route-search runner, validated as needed: agents capture
  DTMs generated from native routes and fix the divergences they surface. Every
  registered fighter matches its ratchet floors
  ([current state](native-plan.md#current-state)).
- **MVP scope:** unpaused human fighter gameplay and game physics. Pause, CPU AI,
  general items, rumble, the HUD and presentation-only output are excluded, except
  where they affect gameplay state, timing or shared RNG.

The [native plan](native-plan.md) is authoritative for goals, scope, rules, current
state and roadmap. Current per-recording parity is in
[`native/coverage/ratchet-floors.json`](native/coverage/ratchet-floors.json).

## Documents

| Document | Use it for |
|---|---|
| [Quick start](quick-start.md) | New here: set up on a Mac or Linux with `./btt`, replay, search, view, no Dolphin needed |
| [Agent guide](agent-guide.md) | Reasoning about a route with the simulator: what can be asked of it, what each question costs, what to know of the game |
| [Strategies](strategies/README.md) | The example searches and how to write one on the search API (`native/lab.py`) |
| [Native plan](native-plan.md) | Goals, scope and HUD/dependency boundaries, implementation rules, roadmap |
| [Portable simulator plan](portable-plan.md) | macOS support, starts without Dolphin, an open search foundation, and how a host's build is proved |
| [Native simulator](native/README.md) | Architecture, build, behavioral gate, replay/search API, evidence |
| [Route search](navigation-search.md) | Route-search architecture and rationale, status by pairing, lessons, how results are judged, earlier mechanisms, open problems and next work |
| [Course loop](course-loop.md) | Running the unattended route loop on a pairing: prerequisites, watching, stopping, capture, plateaus, another fighter |
| [Peach's techniques](peach.md) | Pulls, throws, boost throws and the rest: what is known, how, and what a search can use |
| [Search dashboard](search-dashboard.md) | Launch, monitor and control search jobs from the viewer or CLI |
| [Search evidence log](experiments/navigation-history.md) | Dated experiments, settings, seeds and run locations behind the verdicts |
| [Tethers in the search](experiments/tethers.md) | What Z does for Link, Young Link and Samus, its captures, and the searches with it and without |
| [Run viewer](run-viewer.md) | Browsing and playing back discovered runs; the `btt.run.v1` run format and how runs are registered |
| [Lua exports](lua-exports.md) | Verified Lua tables of runs for Dolphin, and converting the user's own DTMs |
| [Fighter porting playbook](native/fighter-extension.md) | Onboarding and eagerly porting a fighter |
| [Divergence loop](native/divergence-loop.md) | Validate, choose the next slice, diagnose, fix and ratchet |
| [Captures](native/dtm-validation.md) | Capture a DTM's Dolphin reference, import a case |
| [Validation contracts](native/validation.md) | Versioned origin/input/case/trace/result schemas |
| [Frame contract](frame-contract.md) | Scene tick order, callbacks, input layers, completion timing and measured facts |
| [Fighters](fighters.md) | Cast-wide mechanisms, Target Test specifics, RNG hazards and the per-fighter recording checklist |
| [Courses](courses.md) | The 25 normal courses, their archives and stage dynamics |
| [Stage element catalog](stage-elements.md) | The virtual-stage generator's element specifications and the engine facts probed for them |
| [Baseline](baseline.md) | Game, source and tool identities; build and asset extraction |
| [Local data](local-data-manifest.md) | What lives in the untracked `local/` directory |
| [Linux host setup](devbox.md) | Standing up a new Linux host: toolchain, data transfer, first gates, what does not transfer |
| [Archive](archive.md) | Retired research documents and how to recover them, including [Windows and WSL hosts](archive/windows-wsl.md) |

Machine-readable inventories live in `manifests/` and `native/coverage/`. Game assets,
recordings, captures and build outputs stay in ignored `local/` and `build/`.

## Environment and checks

Follow the repository [AGENTS.md](../../AGENTS.md): use the repository `.venv`. A new
host is set up with [devbox.md](devbox.md). From the repository root on Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r research/target-test/requirements.txt
.venv/bin/python research/target-test/scripts/validate_research.py
.venv/bin/python -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v
.venv/bin/python -B research/target-test/native/gate.py
```

`validate_research.py` checks manifests, source anchors, host-probe reports and
markdown links. `scripts/inventory_courses.py --check` reports drift between the course
manifest and `src/`. The behavioral gate rebuilds the simulator and runs every
retained Dolphin comparison; run it after any `src/` change, since host GCC compiles
`src/` and a matching-preserving cleanup can still change native behavior. The
extracted game filesystem is required for asset work
([baseline](baseline.md#asset-extraction-reproduction)).
