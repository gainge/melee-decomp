# Reference decoders and pinned oracle captures

The native tests compare the standalone simulation against a small set of retained
Dolphin captures. This directory holds the only decoder and model code those tests
still need, extracted symbol-for-symbol (logic unchanged) from the retired audit
scripts. Everything else those scripts did (packet-stream audits, runner and host
attestations, per-experiment validation reports) is history, recoverable from git
commit `75306a3029c8f09605bc88f7fbea678f39757eea`.

The captures are frozen evidence. Nothing in this directory regenerates them.

## Modules

| Module | Provides | Used by |
| --- | --- | --- |
| `capture.py` | `CAPTURE_ROOT` (the single place the capture directory is named), `PINNED_RESULT_SHA256`, `load_capture(name)`, `digest`, `require` | native tests, other reference modules |
| `decode.py` | `unhex`, `word`, `pointer`, `first_difference`, `exact`, `joint`, `cut`, `integer` | the models below |
| `projectile_hit.py` | `view(raw)`: causal first-projectile-hit view (with `bind_hit` and field helpers) | `test_integrated_target.py` |
| `item_lifetimes.py` | `lifetime_ledger(raw)`, `mutation(...)` (victim-array leaf semantics), `live_subject`, `victim_bytes` | `test_integrated_fighter_hit.py` and the 171/188/214/315/399/447 route tests through it |
| `hit_flag.py` | `flag(value)`, `verify_binary()`: original-DOL proof of the primary HitCapsule +0x134 flag bit | `test_integrated_fighter_hit.py` and the later route tests |

`hit_flag.verify_binary` needs `orig/GALE01/sys/main.dol`, which is checked against the contract's SHA-1.

## Pinned captures

Each `result.json` under `local/captures/<name>/` (the location is `capture.CAPTURE_ROOT`)
is SHA-256 pinned in the reading test and mirrored in `capture.PINNED_RESULT_SHA256`.

| Capture | sha256 | Read by native tests |
| --- | --- | --- |
| transition-01 | `074ef9ff3a5caf3dea1999dcfa090138c3f46298b58c664fe13f813d5fdd95a4` | test_platform_numeric, test_integrated_intro, test_integrated_landing |
| stable-neutral-01 | `527d380f1e0e260de587c0d93dd8c7522f72b83c37d4760ef0c9092403e889ec` | test_platform_numeric, test_integrated_intro |
| platform-numeric-02 | `393135e6d46933b915688f2ca7aa33053e2629ad2ed3e2f513a40afd1ca39f67` | test_platform_numeric, test_ground_numeric |
| movement-route-01 | `9fa45b99a7bf839a83e15451edee5c3b10720154ca7c2e204e3ba9870048c4a8` | test_integrated_target (via references), test_ground_numeric, fighter-hit and route tests, course backend |
| movement-route-02 | `07590e2fe4e0c9ae4ff535a56cae9b28ef9e1eb77802d9eae10ffd8f74ed32b1` | test_integrated_target (via references), fighter-hit and route tests, course backend |
| projectile-hit-01 | `5ebb23649e77c8a4ef243a484259c73c9599ca16e497b6e317ce3d0a979de600` | test_integrated_target, fighter-hit and route tests, test_target_search, course backend and fixtures |
| projectile-hit-02 | `92ce014bb5d8d8a3be0ed5561fe0537148e585ada563fcc18c1da2a3bb179f4f` | same as projectile-hit-01 |
| state-edge-control-01 | `8ef30c06fd3a852fcc8d64fe2b9d9baeab3b8a5fc02bd8d0c05d5aeeb302d6bf` | test_replay, test_integrated_input |
| held-replay-02 | `c041262bbd4cd8550531279856d40b1e7b8cd4154b3668b6be056833861b7aa1` | test_replay, test_integrated_input |
| terminal-trace-01 | `090c4a4428de65424d9266dcd9fd67d2bcd69639120af8cc1a43cddfa3743b19` | test_integrated_failure, course backend |
| terminal-trace-02 | `afc3defadab968f891132e891ed7121d76d1508185e22a34c095e916ce3ba406` | test_integrated_failure |

## Checking the extraction

The extracted modules must return exactly what the original audit modules returned on
the same captures. To re-verify, call the same functions the native tests call
(`view` on both projectile-hit captures; `lifetime_ledger` and `mutation` on all four
route/projectile captures; `flag` and `verify_binary`; the `decode` helpers on real
and synthetic inputs), canonicalise the results as sorted JSON and compare digests
between the original modules (recoverable from commit
`75306a3029c8f09605bc88f7fbea678f39757eea`) and these. The end-to-end check is the
native suite that reads the captures:

```sh
.venv/bin/python -B research/target-test/native/test_integrated_course_backend.py \
  --executable build/<iteration>/native-gate/scene-start-probe \
  --asset-root research/target-test/local/extracted/files \
  --stdout-dir <scratch>/backend-out --report <scratch>/backend.json
```

Use scratch report paths outside `native/`; the checkpoint files there are preserved
records.

## Follow-up worth doing

These oracles were captured through a calibrated startup path (fixed seed and
shortcut boot), not the standard character-select/RNG path a player takes.
Re-capturing them through the standard CSS/RNG Dolphin path (the
`random-css-startup` and `gecko-boot` runners) would replace calibrated-seed
fixtures with menu-to-match oracles and is valuable follow-up work. Any re-capture
needs new pins here; keep the existing captures until the new ones qualify.
