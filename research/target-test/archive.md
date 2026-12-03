# Archive

Retired documents and tooling, why they were retired, and how to recover them. Their
evidence stays valid within its recorded revision and scope; nothing here is a
prerequisite for current work. Recover any retired path with:

```sh
git show <commit>:research/target-test/<path>
git ls-tree -r --name-only <commit> research/target-test
```

Retired documents still useful to read are kept under [`archive/`](archive/):
[Windows and WSL hosts](archive/windows-wsl.md), the
[Windows Dolphin launcher](archive/dolphin-launcher.md), the
[learned controller viability study](archive/controller-study.md) (2026-10-18) and a
[brute-force search concept essay](archive/brute-force-analysis.md) (2026-10-12).

## Documentation consolidation (2026-10-04)

The documents were reorganized around the [plan's](native-plan.md#goals) medium-term
porting flow and long-term runner. Recover these from commit
**`79dcf9a05f32ba6448549427ef806e87b9366816`**:

| Retired | Content now in |
|---|---|
| `portability.md` (host experiments, dependency boundary, architecture decisions, throughput experiment) | [Plan: dependency boundary](native-plan.md#dependency-boundary) and [runner roadmap](native-plan.md#route-search-runner); host probe results remain in `experiments/host-probes-*` |
| `state-and-oracle.md` (snapshot state inventory, trace interchange, test matrix) | [Runner roadmap](native-plan.md#route-search-runner) and the implemented [contracts](native/validation.md) |
| `asset-semantics.md` (Captain Falcon attribute and motion-container probe) | Superseded by the native loaders and cast-wide gate checks; the result stays in `manifests/fighter-data-probe.json` |
| `stable-dolphin-runtime.md` | [Windows capture tooling](#windows-capture-tooling-2026-11-07) (retired with it) |
| `recording-workflow.md` | [Recordings and capture](native/dtm-validation.md) |

The same commit has the long-form versions of the trimmed documents: the phase-by-phase
plan and baseline narrative, the native README's capability tables and checkpoint
index, the fighter and course research task lists, the course extraction
specification and the frame contract's original experiment specifications.

## Retired reference-capture campaign (2026-09-11 to 2026-09-13)

The project first tried to build a complete tick-by-tick reference of original Target
Test before porting: Lua-scripted Dolphin, then instrumented builds, then the
unmodified DOL in a pinned Dolphin driven through its GDB stub. Each question became a
capture family with its own audit chain, reaching about 60 pages, 90 reports, 48
runners and a 350-test tooling suite. It was retired on 2026-09-27 because the
[native plan](native-plan.md) needs only targeted regression evidence for unpaused
fighter gameplay and physics.

Recover from commit **`75306a3029c8f09605bc88f7fbea678f39757eea`**: the feasibility
assessment, orchestration notes and task ledger; the Lua, boundary, ring and writer
reviews and validations; the GDB boundary, input, movie-edge, menu, CSS, transition,
terminal, first-target, poll-mapping, route and projection validations; the
scheduler, invocation, allocation, item-lifetime, joint-binding, phase and pause
studies; and the R21 handoff and audits. Their durable measurements are in the
[frame contract](frame-contract.md#measured-reference-facts). The removed tooling
(58 legacy runners, the audit/report/projection chains, UI state transport helpers and
`tasks.json`) is in the same commit; the decoders kept from them went with the
[retained Pichu fixtures](#retained-pichu-fixtures-2026-11-07). `scripts/lua/` (Lua-scripted
captures) was retired with the [Windows capture tooling](#windows-capture-tooling-2026-11-07).

Lessons that still apply:

- **Tick-to-poll stride is fixture-specific.** Index fixtures by measured consumed
  input per tick, never by movie poll.
- **Hash-pinned evidence chains cascade.** Pinning predecessors' scripts and documents
  stales everything downstream of an edit; checkpoints therefore record results and
  asset identities, not source hashes.
- **Observer claims stayed partial.** Uninstrumented parity, snapshot closure and
  throughput were never established by the campaign.
- **Boot path changes RNG history.** Record the gameplay-start RNG for every capture.

## Retired recording-origin experiments (2026-09-29 to 2026-10-03)

Three ways of producing user recordings were tried before settling on clock injection
into the recorded `marth_boot.dtm` (itself retired with the
[Windows capture tooling](#windows-capture-tooling-2026-11-07)):
a clock-selected canonical savestate installed in a Dolphin slot (reached Pichu parity
through tick 110; [phase2-checkpoint.json](native/phase2-checkpoint.json) keeps the
evidence, but slot staging was fragile), a synthesized single-port basis DTM, and
four-port to one-port conversion. Their scripts and runners were never committed;
only the checkpoint remains.

## Per-fighter port narratives

While the cast was being registered, the plan's roadmap and the porting playbook
carried a paragraph per fighter: what its port compiled, which shared assumptions
its data or course broke, and how each was fixed. With every fighter registered,
the generic lessons live in the playbook's
[recurring causes](native/fighter-extension.md#recurring-causes) and the
fighter-eager-port skill's hazard reference, and how to find the moves no case reaches in
[moves beyond the floors](fighters.md#moves-beyond-the-floors). Recover the narratives from
commit **`6e7c4d77c998c5ae075fa40a58ce849b9d02a3ea`** (`native-plan.md` roadmap item 3 and
`native/fighter-extension.md` section 3); per-fighter detail also stays in each
fighter's commit and in `native/coverage/<fighter>.json`.

## Windows capture tooling (2026-11-07)

The evidence through 2026-11-06 was captured on a pinned Windows Dolphin from a WSL
checkout: PowerShell runners (`run_gdb_*_vN.ps1`) with a C# movie observer, a
stable launcher with a runner registry (`launch-probes.json`, `register_probe.py`),
an approval-gated capture queue (`dolphin_queue.py`), Dolphin-side diagnostic
captures (`divergence_diagnostics.py`), frame-dump video export, and recorded boots
with clock-selected characters (`recording.py`, `inject_clock.py`,
`random_css_boot_profiles.py`, `local/css-dtm/`). Their capture requests were
schemas v1-v3 and their origins `clock_cold_boot`; the 79 floors measured on them
were archived as `coverage/ratchet-floors-windows.json`. A Linux host captures on
its own headless runtime from a generated boot ([devbox](devbox.md#capture-runtime)),
so the tooling was retired at the user's request. Recover it from commit
**`b3567fe6f785dedfcea549ce25a16d5028620b0f`**
(`research/target-test/scripts/`). Its document stays readable as
[archive/dolphin-launcher.md](archive/dolphin-launcher.md), and
[Windows and WSL hosts](archive/windows-wsl.md) keeps what the WSL setup knew and what
is known of running the current tooling from Windows.

## Retained Pichu fixtures (2026-11-07)

The first port was accepted against calibrated-seed Pichu fixtures: two retained
cases (`pichu-completion447`, `pichu-failure177`) and their route, fighter-hit,
first-target and failure gates (`native/retained_*.py`), the decoders and eleven
pinned Windows captures they read (`reference/`), and the v1 origin, input and case
contracts written for them. The captures stayed on the Windows host, and Pichu's
tour and break floors cover the same gameplay, so they were removed; the core-field
helpers live code shared with them are in `native/trace_core.py`. Recover them from
commit **`7840dcf97`**.
