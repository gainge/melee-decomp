# Local data

`research/target-test/local/` is untracked working storage: game assets, the pinned
Dolphin, recordings, captures and qualified cases. A fresh checkout does not contain
it, and most of it cannot be regenerated. **Never delete anything here without
asking.** Paths inside frozen checkpoints are historical and stay as written.

## Required

| Entry | Contents | Regenerable |
|---|---|---|
| `extracted/` | Game filesystem from the user's ISO; the asset root for every native run | From the ISO ([baseline](baseline.md#asset-extraction-reproduction)) |
| `dolphin-stable/` | Pinned Dolphin installation and file manifest; never move (firewall rules key on the path) | From the supplied Dolphin folder ([launcher](dolphin-launcher.md#pinned-runtime)) |
| `css-dtm/` | `marth_boot.dtm` boot movie, the random-CSS template, the regenerable `css_boot_char.dtm` and the user's original recordings in one `<character>/` directory each (names are the random-CSS profile keys) | No |
| `recordings/runs/` | Stored recordings with `provenance.json` | From the originals |
| `phase3/`, `phase5/` | Capture requests and qualified cases (current `*-v5-case`, earlier cases kept for history) | Only by re-capture |
| `qualified-recipes/` | Hash-addressed definition and clock recipe snapshots that capture requests pin | No |
| `captures/` | Dolphin capture results: the DTM references behind every qualified case, the 11 pinned calibrated-seed captures ([reference](reference/README.md)), and the memory cards the runners copy (`route-aligned-02`, `menu-02`) | Only by re-capture, which needs new pins |
| `dolphin-launcher/` | Launch records and the run lock; `platform-numeric-02` is read by `test_platform_numeric` | No |
| `baseline-main.dol`, `baseline-build.log` | Rebuilt matching DOL and build log cited by `manifests/baseline.json` | By rebuilding |
| `routes/` | Native routes and their generated DTMs, read by `route.py`, `route_capture.py` and `references.py` | Partly, by re-running searches |
| `search/` | Route-search and learned-navigation work: benchmark and puzzle runs, virtual-stage datasets (`stages/`, the largest part), meso tasks and demonstrations, trained checkpoints (`learn/`), calibration caches (`sim/`) and the driver scripts and logs behind [the search evidence log](experiments/navigation-history.md) | Only by re-running hours of search and training |
| `dolphin-queue/` | Capture queue state and per-trial logs ([launcher](dolphin-launcher.md#capture-queue)) | No (history only once empty) |

Driver scripts, logs and reports under `search/` record the absolute paths of the
host that ran them (`/home/gainge/...`, `/mnt/c/...`). They are records of what ran,
not portable entry points: substitute paths when rerunning one.

## Moving to a new host

Copy every entry above as a plain directory, plus the one legacy file a gate test
hashes, `native-root-audits/fighter-hit160-next171-independent-review-20260928T214229Z.json`;
nothing in `build/` needs to move. [devbox.md](devbox.md#move-the-data) has the
transfer command, and `scripts/check_local.py` checks the result against hashes the
repository already tracks.

## Legacy, deletable after review

Output of the retired reference-capture campaign ([archive](archive.md)), with no
current reader: `boundary-r21/`, `ring-r21/` and `writer-r21/` (about 4.6 GB),
`lua-qualification/`, `reference-projection-v1`..`v5/`,
`allocation-generations-v1/`, `two-jolt-generations-v1/`, `victim-reuse-v1/`,
`partmaps-v1/`, `pause-projection-v1/`, `hit-flag-v1/`, the downloaded Dolphin source
excerpts (`dolphin-stable-sources/`, `dolphin-phase-sources-v1/`,
`dolphin-state-sources-v1/`, `null-audio-sources-v1/`), `fighter-probe-rerun.json`,
`windows-probe/`, `build-location.json` and `dolphin-launcher-tests/` (recreated by
the launcher self-test).

`native-root-audits/` (about 3.7 GB) is review residue from earlier native work;
`retained_fighter_hit171.py` still reads one review note there, so check
before removing it. Within `captures/`, most early calibration trials are legacy;
treat any trial as needed unless a search of the native tests, `reference/` and the
registered runners shows no reader.
