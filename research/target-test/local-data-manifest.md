# Local data manifest

`research/target-test/local/` is untracked (git-ignored) working storage: extracted game
assets, Dolphin installations, retained captures and audit residue. A fresh checkout does not
contain it. This page records what each entry under `local/` is, what it cost, and whether
anything current still reads it. Sizes are `du -sh` at the time this manifest was written
(2026-09-30). Nothing under `local/` was modified by the cleanup that produced this page,
except the single directory rename below.

**Rename note.** The captures directory was called `gdb-r21` (after the retired reference
campaign) until this cleanup renamed it to `local/captures`. The path literals in the runners,
launcher, `reference/capture.py` (`CAPTURE_ROOT`) and native tests use the new name. Nothing
else in `local/` was renamed.

Legend for "needed by": **native tests** = the native test suite, **new path** = the standard
CSS/RNG Gecko boot runners and launcher, **nothing** = no current reader; **legacy** entries are
safe to delete later, after user review. Never delete without asking.

## Entries directly under `local/`

| Entry | Size | Former role | Needed by |
| --- | ---: | --- | --- |
| `extracted/` | 1.4G | Files extracted from the user's ISO with DolphinTool (asset root, `files/` and `sys/main.dol`) | native tests, new path (asset root; regenerate per [baseline.md](baseline.md#asset-extraction-reproduction)) |
| `captures/` (formerly `gdb-r21/`) | 5.7G | Per-trial Dolphin captures, DTM movies and probe scripts | native tests (11 pinned captures), new path (memory-card fixtures); see breakdown below |
| `dolphin-stable/` | 66M | Pinned Dolphin `5.0-21460-7a9841c8` installation plus its manifest | new path. Never move: firewall rules key on this path |
| `dolphin-stable-sources/` | 132K | Downloaded pinned Dolphin source files (GDB stub, FileUtil, updater, ...) cited by the runtime recipe | nothing (legacy) |
| `dolphin-launcher/` | 2.3M | Launcher archive: per-trial request/completion records, run lock | native tests (`platform-numeric-02` read by `test_platform_numeric`); launcher writes new records here |
| `dolphin-launcher-tests/` | 36K | Launcher self-test scratch | nothing (recreated by the self-test) |
| `css-dtm/` | 352K | `mario_random_css.dtm` (`random_css_boot_profiles.py` source template); `marth_boot.dtm` (recording workflow boot); `pichu11_95.dtm`, `pichu21_90.dtm` (demo recordings); `css_boot_char.dtm` (regenerable `inject_clock.py` output) | new path |
| `native-root-audits/` | 3.7G | 266 entries: independent-review notes, pre-edit source copies and audit builds from the native work | native tests (`test_integrated_fighter_hit171.py` reads one review note); the rest is audit residue |
| `baseline-main.dol` | 4.3M | Rebuilt matching DOL | baseline manifest (`manifests/baseline.json`) |
| `baseline-build.log` | 72K | Full baseline build log | baseline manifest |
| `build-location.json` | 0 | Temporary-directory record of the baseline build | nothing |
| `fighter-probe-rerun.json`, `windows-probe/` | 36K, 144K | Reruns of the fighter probe and Windows layout probe | nothing (legacy) |
| `boundary-r21/` | 1.5G | Instrumented-build boundary experiment output | legacy, nothing |
| `ring-r21/` | 1.6G | Ring-buffer experiment output | legacy, nothing |
| `writer-r21/` | 1.5G | Writer-control experiment output | legacy, nothing |
| `lua-qualification/` | 210M | Lua-Dolphin neutral repeat captures | legacy, nothing |
| `reference-projection-v1` .. `-v5/` | 14M, 13M, 15M, 17M, 22M | Offline pointer-neutral projection outputs | legacy, nothing |
| `allocation-generations-v1/`, `two-jolt-generations-v1/`, `victim-reuse-v1/`, `partmaps-v1/`, `pause-projection-v1/`, `hit-flag-v1/` | 488K, 720K, 672K, 25M, 12M, 22M | Per-experiment projection JSON output | legacy, nothing (`hit_flag.py` reads `experiments/hit-flag-contract-v1.json`, not these) |
| `dolphin-phase-sources-v1/`, `dolphin-state-sources-v1/`, `null-audio-sources-v1/` | 56K, 348K, 76K | Downloaded pinned Dolphin source files (JIT, savestate/movie, audio) cited by retired experiments | legacy, nothing |

`local/boundary-r21`, `ring-r21` and `writer-r21` are named after the retired campaign and are
deliberately not renamed; they hold about 4.6G in total.

## `captures/` (formerly `gdb-r21/`)

207 entries: 123 trial directories and 84 files (31 `.dtm` movies with their `.json` recipes,
18 probe `.ps1` copies, disassembly/text notes). Trial directories by family (counts are directories):

| Family | Dirs | Notes |
| --- | ---: | --- |
| startup / input / movie / css / menu / navigation | 5 / 6 / 2 / 5 / 4 / 6 | Early debugger-boundary, raw-input, edge-movie, CSS and menu calibration trials. Legacy. `menu-02` is still needed (see below) |
| paired / transition / transition-x / stable / stable-x / stable-neutral / null-audio | 2 / 3 / 2 / 3 / 2 / 1 / 1 | Eight-tick and timer/control captures; `transition-01` and `stable-neutral-01` are pinned |
| first-target / poll-marker / route-geometry / route-extent / route-aligned / route-endpoint | 2 / 2 / 1 / 1 / 3 / 1 | Corrected route: `route-aligned-02` card still needed |
| terminal-trace / terminal-endpoint | 2 / 1 | Natural failure; `terminal-trace-01/02` pinned, `terminal-endpoint-01` unneeded (see below) |
| conditioning / fighter-input / ground-movement (slow, fast, plain) / movement-route | 5 / 3 / 7 / 2 | Input and movement fixtures; `movement-route-01/02` pinned |
| gameplay-phases / phase-items / partmaps / joint-bindings / item-lifetimes / scheduler / invocation / allocation / two-jolt / pause | 2 / 3 / 2 / 2 / 2 / 3 / 2 / 3 / 3 / 3 | Per-experiment full-route captures. Legacy |
| projectile-hit | 2 | Both pinned |
| state-edge-control / state-edge-replay / held-replay / state-transport / phase-alignment / completed-observer / ui-log-test | 1 / 2 / 2 / 3 / 1 / 1 / 1 | Save/load and observer studies; `state-edge-control-01` and `held-replay-02` pinned |
| platform-numeric / rng-bank7 / rng-failure | 2 / 1 / 1 | `platform-numeric-02` pinned; the RNG captures are control reads (below) |
| random-css-baseline / random-css-pichu / gecko-boot / gecko-pichu / gecko-input-offset | 2 / 1 / 2 / 3 / 1 | Standard-path startup trials; keep for the new path |

### Still needed (do not delete)

The 11 pinned captures, each `result.json` SHA-256 pinned in `reference/capture.py`
(`PINNED_RESULT_SHA256`; details in [reference/README.md](reference/README.md)):

| Capture | Size |
| --- | ---: |
| `transition-01` | 86M |
| `stable-neutral-01` | 23M |
| `platform-numeric-02` | 19M |
| `movement-route-01` | 74M |
| `movement-route-02` | 74M |
| `projectile-hit-01` | 62M |
| `projectile-hit-02` | 62M |
| `state-edge-control-01` | 21M |
| `held-replay-02` | 39M |
| `terminal-trace-01` | 22M |
| `terminal-trace-02` | 22M |

Other trials and files read by kept runners or tests:

- `route-aligned-02/User/GC/MemoryCardA.USA.raw` (32M trial dir): retained post-run card copied
  into every fresh `User` directory by the random-CSS and Gecko-boot runners.
- `menu-02/runtime/User/GC/MemoryCardA.USA.raw` (82M trial dir): card used by the
  `platform-numeric-v2`, `rng-bank7-v2` and `rng-failure-v1` runners.
- `rng-bank7-01` (21M) and `rng-failure-01` (22M): outputs of the current RNG runners; not read
  by native tests. The runners read control results from `projectile-hit-01` and
  `terminal-trace-01` respectively (both pinned above).
- `terminal-endpoint-01` (18M): no kept reader after the terminal evidence chain was dropped
  (verified by search of native tests, `reference/` and kept scripts). Legacy, safe to delete
  after review.
- Movies: `pichu-route-aligned-v1.dtm` (Gecko movie base), `pichu-calibration-v3.dtm`,
  `pichu-transition-x-v3.dtm`, `pichu-gecko-aligned-v1.dtm`, `random-css-baseline-v1.dtm`.
  `css-dtm/mario_random_css.dtm` is the random-CSS template.
- The `launch-requests/` subdirectory named by the launcher is created on demand; none exists now.

This legacy inventory predates the cold-boot DTM workflow. Also preserve every
artifact pinned by the current [native checkpoints](native/README.md#checkpoint-index),
including qualified DTM references and their recipe snapshots. Do not infer that
an unlisted capture is unused or safe to delete.

Phase5 additionally pins `css-dtm/mario12_50.dtm`,
`recordings/runs/mario/mario12-50/`, `phase3/mario12-50/capture-request.json`,
`captures/phase5-mario-reference-01/result.json`, and the Mario/Pichu bounded cases
under `phase5/`. Keep their dependencies under `qualified-recipes/` and the
referenced full case/reference files. [phase5-checkpoint.json](native/phase5-checkpoint.json)
records exact artifact hashes and the final regression reports under ignored
`build/`. These inputs and extracted game assets remain outside version control.

## Regenerating

`extracted/` regenerates from the ISO (see [baseline.md](baseline.md)). `dolphin-stable/` needs the
supplied Dolphin folder for first installation ([stable-dolphin-runtime.md](stable-dolphin-runtime.md)).
The captures cannot be regenerated as-is; re-capturing through the standard CSS/RNG path would
create new oracles that need new pins ([reference/README.md](reference/README.md)).
