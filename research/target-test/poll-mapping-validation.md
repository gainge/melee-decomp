# Consumed movie polls and the route-timing discrepancy — 2026-09-12

Two fresh marker trials reproduce the same consumed-poll mapping and every retained
sample, damage event and serial diagnostic under 0/100 ms observation pauses.
[Versioned evidence](experiments/poll-marker-validation-v1.json) preserves commands,
packet ranges, script/movie/settings hashes, host checks and the prior corpus.

| Completed tick | Consumed movie poll (zero-based) | Original command entry (one-based) |
| --- | --- | --- |
| 85 | 3900 | 1 |
| 107 | 3944 | 23 |
| 108 | 3945 | 23 |
| 126 | 3981 | 41: idle |
| 127 | 3983 | 42: down |
| 150 | 4029 | 65 |

All other adjacent consumed-poll strides in the measured 85–150 window are two.
The one-poll stride at 107→108 explains why the original linear prediction placed
down at 126 while actual input arrived at 127. Identical idle commands hid the
earlier difference. This measures selected source-poll identities; it does not
measure every intermediate SI transaction or establish its scheduling cause.
The original candidate movie, recipe and rejected prediction remain unchanged.

The separate marker movie changes only record bytes 6–7 for polls 3900–4049,
encoding unique C-stick coordinates from (1,1) through (15,10). Its SHA-256 is
`64334fe2cc5636be0d20fdfad33fced8bba516b62df314dc1115bf2b14dafcb0`.
The accepted candidate remains
`8164467529e4244004aadc91190aae6eb4792ec67098fa6c333c6149165f4520`.

Every retained gameplay field and both first-target damage records equal the
original unmarked first-hit capture. Full raw and controller records intentionally
differ at the marker spans: raw bytes [4,6), and each master/copy/game controller
block's bytes [26,28) and [40,48). Removing exactly those spans yields equality of
all remaining fields, including padding, pointers, RNG, queue state and histories.
The two marker repeats also match without removing any sample field. This bounded
result does not establish equality of unobserved state.

Read-only SDK diagnostics at every raw capture show AnalogMode `0x300`, Spec 5
and zero origins for all four ports. The source-backed origin addresses and
mode-dependent decoding now have runtime evidence for this fixture. The marker
values remain below the directional ADC threshold; fighter deadzone filtering is
consistent with the observed unchanged fighter input. Other serial modes, trigger
behavior and larger stick markers remain outside this validation.

## Reproduction and next step

Use fresh names and run sequentially from the Windows repository root:

```powershell
& .\research\target-test\scripts\run_gdb_poll_marker_v1.ps1 -Trial marker-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-poll-marker-v1.dtm -Count 180 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_poll_marker_v1.ps1 -Trial marker-new-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-poll-marker-v1.dtm -Count 180 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_poll_marker_v1.py marker-new-01
```

Both trials are closed. Installation, source save and default Dolphin settings/
registry checks pass. External NVIDIA cache metadata changes and the wildcard
listener remain limitations. No Windows Security title appeared in sampled checks;
no prompt was touched and no system firewall configuration was changed.

Use measured consumed raw input indexed by gameplay tick as the fixture contract.
A movie poll is not a tick API. The bounded discrepancy is reconciled sufficiently
to extend the unchanged DTM candidate and observe its actual outcome; it does not
qualify faithful Lua-route transport or predict a successful clear. The subsequent
route probe must retain all target changes, final flag, outcome poll and result.
