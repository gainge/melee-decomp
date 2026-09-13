# Experiment ledger

Each result is bounded by its tested input and implementation. Static inspection
and compilation do not establish gameplay fidelity.

| ID | Hypothesis / stop condition | Result or next action |
|---|---|---|
| E01 | User executable matches pinned baseline; stop on hash mismatch | Extracted DOL SHA-1 equals `08e0bf20134dfcb260699671004527b2d6bb1a45`; see `../manifests/assets.json` |
| E02 | Original host types preserve 32-bit RNG/layout; stop after eight calls and representative layouts | Rejected on Linux; temporary width correction fixes only the tested RNG sequence. `host-probes-linux.json` |
| E03 | A width-only fix makes archive parsing host-compatible; stop at empty synthetic big-endian archive | Rejected: header conflicts, pointer width, byte order. `host-probes-linux.json` |
| E04 | Source-described course tables decode consistently from supplied DATs; stop on bounds/nonfinite/reference error | All 26 mapped archives decode; see `../manifests/course-assets.json`. Static geometry and slot counts only, no animated world-space validation |
| E05 | Native Windows changes the ABI findings | Completed: original u32/s32 are 4 bytes and eight RNG values match; pointers remain 8 bytes and host is little endian. `host-probes-windows.txt` |
| E06 | Original source rebuild matches expected DOL | Completed: rebuilt DOL matches expected SHA-1; byte-identical source tree used in Linux-native temporary directory. See baseline report |
| E11 | Source-defined fighter attributes and embedded motion metadata can be decoded | Completed: 35 Captain Falcon attributes, Wait1 60 frames / 63 nodes / 124 tracks. `../manifests/fighter-data-probe.json`; no track evaluation |
| E12 | Supplied Lua resources can reduce reference-adapter work | Static review complete: hashes/APIs/replay pitfalls in `../lua-reference-review.md`; no gameplay executed |
| E13 | Lua replay can yield coherent, repeatable observations and restore branches | R21L partial: three neutral 600-scene-group projections repeat; completed-tick selector rejected. Route, tracing off/on and A/B/A deferred at timing stop gate. See [qualification](../lua-adapter-qualification.md) |
| E14 | A single committed boundary slot delivers every tick | Rejected: 4,502 consecutive records then one missed publication; [R21 prototype](../boundary-probe.md). Ring-buffer retention is next; no gameplay parity tested |
| E15 | A bounded ring retains copied observations and supports repeatable restored branches | Pass within tested scope: [ring validation](../ring-validation.md), neutral/jump/A-B-A and Lua output cadence; C writer remained enabled |
| E16 | Interior C ring capture changes selected endpoints in the same executable | Bounded equality: neutral through 600, X through 60; original active X/120 rejected, separate game-over X/120 arms match. [Writer control](../writer-control-validation.md). Shared observer and original-build parity remain untested |
| E17 | Original code can stop at the selected source boundary | Startup capability passes 3 and 12 stops with debugger mode; three earlier failures retained. [Debugger boundary](../gdb-boundary-validation.md). No Target Test or nonperturbation claim |
| E18 | Original raw queue consumption can be paired with completed ticks | 32 startup pairs captured; four connected fixed-clock runs match all captured fields under observer controls. [Input validation](../gdb-input-validation.md). No active-gameplay claim |
| E19 | Synthetic movie input yields repeatable observed button edges | Two 12-tick traces match all fields; three X press/hold/release cycles each. [Edge corpus](../movie-edge-validation.md). Pichu navigation still fails and is not a gameplay fixture |
| E07 | Trace instrumentation preserves reference behavior | R21 ring delivery and bounded same-build branch checks pass; Interior-writer endpoint controls also match; full observer nonperturbation and unchanged-build comparison remain pending. Replay 3 fixed inputs twice from identical state with instrumentation off/on; compare input consumption, target events and completion frame. Stop on first divergence |
| E08 | Proposed presentation removals preserve gameplay | Pending E07. Remove one subsystem in an experimental build; compare same corpus plus RNG-dependent moves. Any divergence rejects that removal |
| E09 | Snapshot restores the full executable state closure | Pending a runnable slice and E07. Same-input repeat; A/B/A branches; fresh-start versus restore; worker isolation. Reject on first divergent gameplay field |
| E10 | Standalone branch evaluation outperforms reference | Pending E09 and a matching candidate. Matched branch-length/worker sweep specified in `../portability.md`; no speedup claim from host microprobes |

## Asset extraction reproduction

Use the supplied DolphinTool executable's `extract` subcommand. In native Windows
shell syntax (replace placeholders with paths):

```text
DolphinTool.exe extract -i "GAME.iso" -o "REPO\research\target-test\local\extracted" -q
```

Then from the repository root in WSL:

```sh
.venv/bin/python research/target-test/scripts/inspect_assets.py --root research/target-test/local/extracted --output research/target-test/local/assets-rerun.json
.venv/bin/python research/target-test/scripts/inspect_courses.py --root research/target-test/local/extracted --output research/target-test/local/courses-rerun.json
```

`inspect_assets.py` validates top-level archive table bounds and names; it does not
validate relocation targets or decode motion containers. The 33 general `.dat`
inspection errors are recorded rather than silently ignored. In the fighter
reference subset, all 27 rejected files are motion containers. Do not treat these
as corruption or rewrite their headers to make the parser accept them.

Synthetic parser tests: `.venv/bin/python -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v`.

Disc format offsets were cross-checked against Dolphin's primary source:
[DiscUtils.cpp](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/DiscIO/DiscUtils.cpp)
and [FileSystemGCWii.cpp](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/DiscIO/FileSystemGCWii.cpp).
Extraction itself used the installed DolphinTool, not a newly written ISO parser.

E20: [Menu calibration](../menu-calibration.md), with
[audited actions and schedules](menu-calibration.json): normal original-DOL
Target Test menu entry; rejected prefixes retained; not gameplay parity.

E21: [CSS calibration](../css-calibration.md) and [snapshot evidence](css-calibration.json):
first CSS state, copy-input layer and movie-block alignment; not Pichu gameplay.

E22: [Original-DOL Pichu initialization](../pichu-initialization.md), with
[two audited eight-tick captures](pichu-initialization.json): exact recorded
guest-state equality; initial regression corpus, not full reference qualification.

E23: [Paired Pichu input/state](../paired-input-validation.md), with
[two audited eight-tick captures](paired-input-validation.json): all sampled
raw queue, master/copy/game and gameplay fields match across 0/100 ms observation
pauses. Shared gameplay matches E22. First-tick CSS Start-release history is
retained. Timer activation, non-neutral gameplay and full R21 remain open.

E25: [Stable Dolphin runtime](../stable-dolphin-runtime.md), with
[versioned qualification](stable-dolphin-runtime-v1.json): three identical
eight-tick captures on one pinned executable path with fresh user directories.
Untouched Windows Security prompt and unfocused execution did not block the
tested local debugger/capture. Actual bind is wildcard IPv4; no firewall changes
were applied by the agent. Shared host GPU cache limits remain explicit.

E24: [Timer and control transitions](../transition-validation.md), with
[versioned evidence](transition-validation-v1.json): four matching neutral240
traces and two matching action160 traces. Input-effective X/KneeBend at85, JumpF
at88, HUD at124 and timer at125. An earlier pulse is suppressed by fighter input
reset; the longer action attempt remains rejected at phase/outcome tick177.
Stable-path automation qualification preceded resumed long captures.
