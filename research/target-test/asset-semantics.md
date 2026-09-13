# R20: Captain Falcon attribute and motion-container probe

**Outcome:** Source-directed decoding succeeds for 35 raw common attributes and one complete motion segment's archive/tree/track metadata. This is a bounded asset-format result, not a runnable fighter or animation evaluator. Revision: `800752fd81d8d6765fc2dc48584e3ded7f353289`.

## Source-to-data contract

**Observed:** `ftData_8008572C` loads the named public root from the core fighter archive (`src/melee/ft/ftdata.c:1567`), using Captain's `PlCa.dat` / `ftDataCaptain` names (`src/melee/ft/kinds/ftCaptain/ftcaptain.c:277`). The root's `+0` pointer addresses `ftCo_DatAttrs`; `+0xC` points to the submotion table (`src/melee/ft/types.h:613`). Common attributes are copied into each fighter before later adjustments (`src/melee/ft/ftchangeparam.c:152`, `:173`); raw asset values therefore must not be substituted for all effective runtime values.

**Observed:** `Fighter_WaitAnimData` has six 32-bit fields and a 24-byte stride (`src/melee/ft/types.h:886`). `ftData_80085A14` loads `PlCaAJ.dat`, then computes each nonempty segment's address as **container base + record.x4**, with size **record.x8**, storing it in `x14`; it asserts segment size at most `0x8000` (`src/melee/ft/ftdata.c:1657`). `ftData_80085E50` copies that segment, parses it as an HSD archive, and obtains the public symbol named by `record.x0` (`:1785`). Thus the whole `PlCaAJ.dat` is a container of motion archives rather than one DAT archive; top-level size mismatch in the generic parser was expected for this file. This source loader also applies to other ordinary fighter motion containers, but only Captain's selected segment was decoded in this probe.

**Observed:** Submotion index 2 is `ftCo_SM_Wait1_0` (`src/melee/ft/kinds/ftCommon/forward.h:637`). Its asset record resolves to `PlyCaptain5K_Share_ACTION_Wait1_figatree`, at container offset 0, segment size 10,009 bytes. `FigaTree` and the 12-byte `FigaTrack` layout are defined at `src/melee/lb/lbanim.h:9` and `:18`. `ftAnim_8006F4C8` consumes signed per-node track counts until -1, advances the track pointer by each count and installs tracks on selected fighter joints (`src/melee/ft/ftanim.c:594`). `lbAnim_8001E6D8` sets animation flags/end frame and creates frame objects (`src/melee/lb/lbanim.c:89`).

## Measured asset result

The decoded Wait1 tree has **60 frames**, **63 node entries**, and **124 tracks**. The embedded public symbol agrees with the core motion record. Every descriptor and stream fits inside its segment body, every followed pointer slot appears in its relocation table, and every stream is hashed. No raw motion streams or coordinates are written to the tracked report.

| Raw common attribute | Value (rounded for display) |
|---|---:|
| Initial dash velocity | 2.0 |
| Maximum dash velocity | 2.3 |
| Initial vertical jump velocity | 3.1 |
| Initial short-hop velocity | 1.9 |
| Gravity | 0.13 |
| Terminal velocity | 2.9 |
| Fast-fall velocity | 3.5 |
| Maximum jumps | 2 |
| Weight | 104 |

The [machine-readable result](manifests/fighter-data-probe.json) records all 35 exact decoded values, their source-layout offsets/types, source asset hashes, segment hash, and all track metadata/stream hashes. Floats are binary32 values decoded from big-endian bytes; printed JSON decimals preserve those values. This is not a conversion to real-world units.

## Reproduction and validation

From the repository root:

```sh
.venv/bin/python research/target-test/scripts/inspect_fighter_data.py \
  --root research/target-test/local/extracted/files \
  --output research/target-test/manifests/fighter-data-probe.json
```

The script bounds core and embedded archive tables, validates followed relocation slots, checks string termination, bounds the segment and its runtime size cap, checks the node sentinel/count limit, bounds every track stream, rejects nonfinite attributes/duration, and hashes input data. The manifest is a reproducible result tied to supplied assets, not embedded game content. Truncated archive data, out-of-body fields, and invalid pointer slots are rejected in validation checks.

## Remaining boundary

**Unresolved:** Track bytes have not been interpreted into keyframes or evaluated. No skeleton is loaded and no action-script events, character specials, item attributes or runtime modifiers are decoded. Demonstrating metadata decoding does not establish that all animation channels or collision transforms can be reproduced accurately.

The next bounded task is to decode one Wait1 track with `src/sysdolphin/baselib/fobj.c:114` (`parseFloat`), `:160` (`parsePackInfo`), and the opcode/interpolation handlers, preserving their numeric semantics. Evaluate it at fixed frames and compare against an instrumented original `HSD_FObj` execution. Then bind that track to its actual costume skeleton and compare resulting joint matrices. Do not infer bit-exact transforms from this metadata probe.
