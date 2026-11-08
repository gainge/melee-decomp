# Local data

`research/target-test/local/` is untracked working storage: game assets, the
capture runtime, captures and qualified cases. A fresh checkout does not contain
it; setup regenerates the assets and runtime ([devbox](devbox.md#setup)), and the
rest is regenerated only by capturing or searching again. **Never delete anything
here without asking.** Paths inside frozen checkpoints are historical and stay as
written.

## Contents

| Entry | Contents | Regenerable |
|---|---|---|
| `extracted/` | Game filesystem from the ISO; the asset root for every native run | From the ISO ([devbox](devbox.md#setup)) |
| `dolphin/` | Installed headless Dolphin runtimes and their manifests, one read-only directory per identity | By `scripts/linux-host/build_dolphin.sh`, under a new identity if the executable differs |
| `phase3/` | Capture requests (`btt.capture-request.v4`) | With their movies |
| `qualified-recipes/` | Hash-addressed definition snapshots that capture requests pin | No |
| `captures/` | Capture trials: `result.json.gz`, the movie and the runner sources each executed | Only by re-capture |
| `phase5/` | Qualified cases imported from the captures | From their captures |
| `routes/` | Native routes, their generated DTMs and capture records, read by `route.py`, `route_capture.py` and `references.py` | Partly, by re-running searches |
| `search/` | Route-search and learned-navigation work: benchmark and puzzle runs, virtual-stage datasets, meso tasks and demonstrations, trained checkpoints and calibration caches | Only by re-running search and training |

The ratchet floors pin their cases by hash, so `phase3/`, `qualified-recipes/`,
`captures/` and `phase5/` are what the gate needs beyond `extracted/`.
`scripts/check_local.py` checks what is present against hashes the repository
tracks.

Driver scripts, logs and reports under `search/` record the absolute paths of the
host that ran them. They are records of what ran, not portable entry points:
substitute paths when rerunning one.

The `local/` corpus of the earlier WSL host (recorded boots, stored recordings,
the Windows Dolphin and its captures) is not copied to a new host; evidence on a
host comes from its own runtime.
