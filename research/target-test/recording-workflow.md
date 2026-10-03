# Recording workflow

Run from the repository root in WSL. A supplied recording is a full four-port cold-boot DTM
that extends `local/css-dtm/marth_boot.dtm` with the clock of the chosen character.

## Inputs

- `local/css-dtm/marth_boot.dtm`: a recording from the project's Dolphin build (1,405 frames,
  four ports). The P1 stick moves the CSS cursor to the random-select slot, A selects
  (frames 727-728), Start is held on frames 778-795, and the rest is neutral through stage
  load. The neutral tail exists so a savestate can be made at any point of the countdown.
- `experiments/random-css-boot-profiles-qualified-v1.json`: maps each character to the DTM
  clock that makes the random selection resolve to it.

## 1. Inject the character clock

```bash
.venv/bin/python -B research/target-test/scripts/inject_clock.py research/target-test/local/css-dtm/marth_boot.dtm --character pichu
```

This changes only the clock in the header and writes `css_boot_char.dtm` beside the input,
overwriting the previous output so switching characters never accumulates files. Other
characters are predictions until a startup check observes them.

## 2. Record in Dolphin

Play `css_boot_char.dtm`, make a savestate once the stage has started loading, then record
your run from there and export the full movie. The saved DTM keeps the boot prefix; it
diverges from `marth_boot.dtm` wherever the savestate was made. The demo recordings
`pichu11_95.dtm` and `pichu21_90.dtm` in `local/css-dtm/` diverge at frame 1181.

## 3. Store

```bash
.venv/bin/python -B research/target-test/scripts/recording.py 'C:\Users\gaing\Desktop\pichu-run.dtm' --name movement-01
```

The character comes from the recording's clock. Paths may use Windows or WSL syntax;
`--name` defaults to the file stem and accepts lowercase letters, digits and single hyphens.
The run is copied to `local/recordings/runs/<character>/<name>/` with `provenance.json`
(hashes, clock, frame count, prefix length). Originals are never modified and an existing
run name is never overwritten.

Store checks the game, the four-port cold-boot layout, the absence of reset/disc events,
that the clock selects exactly one qualified character, and that every port matches
`marth_boot.dtm` through the Start release (frame 796). Inputs after that point are the
user's. This is provenance checking, not gameplay validation; Phase 3 replay establishes
the actual fighter/course and input alignment.

## 4. Qualify replay and validate natively

The [Phase 3 DTM guide](native/dtm-validation.md) documents `prepare`, the registered
`dtm-gameplay-v3` capture runner, `import-reference`, and `run --case-file`.
Both supplied Pichu runs now have successful full references at their named times.
Native gameplay parity currently ends at tick 95; controller-conditioning parity
covers their full 842/1439-tick reference intervals. Stored provenance's historical
`frames` field counts four-port poll groups, not observed gameplay or VI frames.
