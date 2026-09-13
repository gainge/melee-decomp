# R21 boundary prototype: single-slot delivery rejected

The experimental executable publishes a copied observation record at the intended
source boundary. Lua received **4,502 consecutive records**, then detected a jump
from sequence 9006 to 9010: one publication was missed. The reader paused and the
owned emulator was closed. This rejects the single-slot transport for lossless
tracing; it does **not** establish gameplay divergence or nonperturbation.

R21 remains in progress. No Pichu gameplay record, replay completion, savestate
comparison, tracing-off comparison or throughput test was accepted in this run.
See [machine-readable evidence](experiments/boundary-probe.json) and the independent
[design/implementation review](boundary-design-review.md).

## Implemented and exercised

- `scripts/build_boundary_probe.py` verifies the baseline DOL and source trees,
  copies the existing build to a new directory and inserts
  `scripts/instrumentation/boundary.inc` into the disposable `gmscene.c`.
  Repository gameplay sources remain untouched. `--resume` checks the prepared
  source against the expected patch and checks existing copied source/config
  files; it is not a hermetic build or exhaustive toolchain attestation.
- A 256-byte volatile record is written after `HSD_GObj_RunProcs` and scene counter
  updates, immediately before `HSD_PerfSetCPUTime` in
  [gmscene.c](../../src/melee/gm/gmscene.c). A sequence starts odd during writing;
  the footer and then the even header publish the completed record. Disassembly
  confirms call placement and store order in this build. This is not a general
  proof of host/emulator memory synchronization across backends.
- Lua checks the sequence before and after copying, checks the footer, suppresses
  duplicates, rejects gaps/rewinds and pauses on errors. Sequence advances by two
  per publication, independently of eligible scene counters. The first observed
  sequence was 4; no claim is made to have captured every startup tick.
- Linker-derived record address is `0x8047A118`. The new DOL SHA-256 is
  `94709755da521521a4caf5586fbeb112de9499d1a0f5721c9486b3b1f0ae05e2`.
  Instrumentation relocates other code/data too. Original absolute addresses
  cannot be reused for general observation.

The prototype layout is 64 big-endian words. Words 0–3 are magic/sequence/schema/
length; 4–8 hold scene counters and mode/minor; 9 holds RNG; 10–26 copy controller
0's conditioned pad structure; 27–33 reserve match timer and packed stage fields;
34–49 hold fighter validity/kind/action/frame/position/velocity/buttons; 50–62 are
reserved; 63 is the commit footer. Match/fighter fields are written only in normal
Target Test gameplay and were not exercised here. Packed halfwords need an explicit
semantic schema before comparison. Match phase/outcome, final result and stronger
fighter lifetime checks remain missing. This is not the full oracle schema.

## Boot identity finding

Directly launching the DOL with `DefaultISO` eventually showed original code in
guest memory: address `0x801A45EC` held `0x38A30000`, whereas the experimental build
contains `0x3C608048`. Those runs produced no accepted boundary records and were
excluded. The root cause of the direct-DOL behavior is not established. An earlier
attempt also exposed a duplicate empty `DefaultISO` setting and the original
adapter's rejection of standalone-DOL game ID `00000000`; those setup issues were
corrected and their traces retained.

The accepted boot used a **local disc copy** prepared by
`scripts/prepare_boundary_disc.py`. The larger DOL required moving the unchanged
FST 864 bytes forward, still before the first game file. All bytes outside the
three intended edit ranges were compared to the original, covering all 1,209 FST
file extents. The original ISO was not edited. The copy's SHA-256 is
`a3431441653a2402b59f6d869de26a7d832d28d48520c967e5939127fc0805d6`.

The runtime reported GALE01 and the expected instruction fingerprint. That one
instruction is a useful tripwire, not complete executable attestation; stronger
code checks are required before interpreting correctness comparisons. Fresh boot
was used, with no cross-build savestate reuse. Cheats were off, CPUThread false,
speed capped at 1×, and saves/config/output isolated under `local/boundary-r21/`.

## Minimal failing context

The accepted stream begins at sequence 4 and ends at 9006, with unit publications
through boot, opening movie, title and main-menu states. The last accepted record
has mode 1/minor 0, scene counter 879, VI 4503, and Lua ordinal 19300. After menu
inputs intended to enter Target Test, ordinal 19752 reports sequence delta 4.
The rejected record's payload was not retained, so its destination scene is not
confirmed. Treat this as a navigation-transition delivery failure, not a confirmed
CSS or gameplay failure.

Exact runtime scripts/configs, excluded boot traces, full accepted/error trace,
last-event context and writer/call-site disassembly are in ignored
`local/boundary-r21/`. Hashes are recorded in the experiment JSON. The executed
adapter still labels its configuration flag `memory_map_loaded`; it used the
boundary configuration, not the old fixed-address memory map. Current generation
uses `boundary_config_loaded` instead.

## Next bounded iteration

Replace the single slot with a preallocated ring, retaining a commit marker on
each entry. Drain records by sequence; reject overwritten entries, impossible
sequence transitions and capacity overflow. Preserve rejected headers/payloads
and add bounded timeout/absence diagnostics. Establish capacity from observed
bursts, not by silently dropping data. Give each fresh boot/restore a host epoch
and qualify wrap/restore semantics before branching tests.

First repeat this fresh-boot/navigation fixture without gaps. Then add the missing
phase/outcome/input semantics and lifetime checks before Pichu gameplay capture.
Same-build repeatability, unchanged-build comparison and tracing nonperturbation
are separate gates. A ring fixes retention; it does not prove that the writer has
no effect on timing, allocation, RNG or gameplay. Do not benchmark yet.

## Reproduction

Use repository `.venv` and a new Linux-native temporary build directory:

```sh
.venv/bin/python research/target-test/scripts/build_boundary_probe.py --baseline /tmp/melee-baseline-jxt1kjcc --output /tmp/melee-boundary-r21
.venv/bin/python research/target-test/scripts/prepare_boundary_runtime.py --build /tmp/melee-boundary-r21
.venv/bin/python research/target-test/scripts/prepare_boundary_disc.py --iso 'PATH_TO_ORIGINAL_ISO'
```

The existing directories intentionally refuse replacement. The compiler wrapper
required execution outside the sandbox after a blocked system call; the build
then completed. After such approval, `--resume` can finish the prepared build.
Launch/inspect/close with `scripts/run_lua_probe.ps1 -Experiment boundary-r21`
and the appropriate `-Action`. This launches the verified disc copy, not the
failed direct-DOL path. Commands use `scripts/lua_probe_command.py --experiment
boundary-r21`. The current prototype intentionally reproduces the single-slot
limitation; it is not an accepted search worker.

## Ring follow-up

[The subsequent ring experiment](ring-validation.md) passed the tested delivery,
neutral/jump restoration and Lua output-cadence checks. This single-slot report
remains the historical failure evidence. C-writer nonperturbation is still open.
