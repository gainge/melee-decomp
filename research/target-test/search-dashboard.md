# Search dashboard

Launching, following and controlling search jobs, from the browser or a terminal. The
dashboard is a page of the [run viewer](run-viewer.md) backed by its own queue service
(`btt-search`). It is an alternative to running the tools by hand: the
[course loop](course-loop.md), its main workflow, has so far been run by agents
directly, and that page has the settings that worked.

Open **Search dashboard** in the viewer header, or visit `/search`. The devbox
viewer and `native/searchctl.py` operate the same jobs. The launch form explains
each workflow, the ordinary settings, the flags its native parser accepts, and
the files a result can feed into the next search.

**First route.** Select Course loop, a fighter, a course and an origin. Leave the
seed empty to start from spawn. The settings start at the tool's parser defaults;
for a loop, add the course loop's
[recommended settings](course-loop.md#recommended-settings) under **Additional
arguments**. Choose **Preview command**, check the budget, and submit. Standard and IBG origins have distinct seeds. **Steered RNG** is on for a fighter that has an
[outcome code](native-plan.md#steered-rng), and its origins are distinct again. For a missing pairing,
**Calibrate and submit** runs the existing Dolphin calibration and comparison.
The search becomes eligible when the pipeline imports a usable case. Its
calibration details remain linked, including a divergence if one occurred.

**Refine a stretch.** Open a job, select a saved route, and choose **Use in another
search**. Frame beam accepts a completing route or a target order; a partial
route used as a prefix needs an order and a starting tick. Use Trim for input
edits, Polish for successive stretch searches, or Pare for removing ineffective
inputs from a completed route. Seed search, order search and the projectile
shot survey are also independent workflows. A shot survey updates the selected
fighter vocabulary. Shared vocabularies carry learning between jobs. A new
named vocabulary can start from a trusted file. The default starts from the
fighter’s existing `local/tour/<fighter>-vocabulary.pkl` when available. Select
an isolated copy to compare from a named vocabulary or a trusted existing
`local/tour/*.pkl` file. A fresh start learns in its own job folder.

## Allocation and recovery

One managed search runs at a time. Each search still schedules its own arena
workers and trim processes. The queue waits for recognized direct CLI searches
and shows their process trees. A direct launch can begin while a managed job
is running. Only its owner controls it. Check host load and available memory
alongside each job's requested allocation, live processes and measured memory.
The memory reading for a managed job comes from its cgroup. CPU cores in use
are sampled between updates. Queue order is editable until dispatch.

The `btt-search` user service keeps queue state in
`local/search-dashboard/jobs.sqlite`. Each attempt executes under its own
`btt-search-job-<id>.service`, with its descendants charged to the same memory
ceiling. Restarting the viewer or dispatcher preserves the running unit.
A host reboot marks an active attempt interrupted. **Resume** continues a saved
course account, keeping its output directory. **Rerun** uses a fresh directory.
**Finish current orders** applies to the displayed round and appears when a
running order search is actually listening to its stop file. The job log and
effective command remain with the attempt.

Calibration and verification use the host's existing `route_capture` pipeline
independently of search admission. A capture with a completed capture record
can resume its comparison after interruption. A result can be selected while a
search is running. The dashboard freezes its input by route hash so playback,
verification and registration all see the same inputs. Registration previews
the native replay and the evidence attached by the capture pipeline. **Write
run file** creates the catalogue entry under `runs/`. Commit it separately.

## Terminal access

From the repository root, pass native search flags after `--`. Both the CLI and
the browser accept advanced tuning arguments. Search outputs, executable paths
and worker control files are managed by the service. File-valued inputs must
resolve to trusted search artifacts. Virtual-stage training stays in its
existing CLI workflow.

```sh
ctl=research/target-test/native/searchctl.py
.venv/bin/python "$ctl" preview frame_course --fighter ganondorf --course fox-targets -- --hours 2 --arena 24
.venv/bin/python "$ctl" submit frame_course --fighter ganondorf --course fox-targets -- --hours 2 --arena 24
.venv/bin/python "$ctl" list
.venv/bin/python "$ctl" follow JOB_ID
.venv/bin/python "$ctl" stop JOB_ID
.venv/bin/python "$ctl" resume JOB_ID
```

`detail`, `move`, `cancel`, `finish-orders` and `rerun` provide the other job
controls. `select`, `verify`, `registration` (preview) and `register` accept a
route path. See each subcommand's `--help`. For a queued request that a client
might repeat, reuse its 32-character hexadecimal submission key.

## Installation and host settings

Install the units with `scripts/linux-host/install_run_viewer.sh`. This devbox
uses `build/host-24/native-gate` for searches and a 27 GiB per-job limit. Set
`BTT_SEARCH_BUILD` and `BTT_SEARCH_MEMORY` in `~/.config/btt-search.env` to
select the iteration build and memory ceiling on another host, then restart
`btt-run-viewer` and `btt-search`. A job records the executable digest. A
changed executable at the same path requires a new submission. Queue writes
use the viewer's existing trusted-LAN access and same-origin POST handling.
