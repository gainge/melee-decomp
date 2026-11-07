# Linux host setup

How to stand up the Target Test toolchain on a new Linux host, such as a remote
devbox, and what does not carry over from the original WSL2 + Windows machine.

On the original machine, native work ran in a WSL2 ext4 checkout and
`research/target-test/local` was a symlink into a Windows checkout, where the
pinned Windows Dolphin wrote captures through the PowerShell launcher and the
capture queue ([launcher](dolphin-launcher.md)). A plain Linux host keeps the native
harness, route search and learned navigation. It has no capture backend until a
Linux one is qualified ([below](#linux-capture-backend)), so routes found there stay
predictions until a capture matches them.

## What a host needs

| Component | Comes from | Notes |
|---|---|---|
| Linux x86-64, checkout on a native filesystem | — | ARM is unsupported (data layout, `char` signedness); network and 9p mounts make builds slow |
| `research/target-test` branch | `git clone` of `origin` | |
| GCC with ASan/UBSan, `python3-venv`, git, rsync | apt (`build-essential python3-venv git rsync`) | Checked by the bootstrap |
| Repository `.venv` | `requirements.txt` (ninja, libclang) | The bootstrap creates it |
| Original decomp objects (`build/GALE01/obj`, `build/binutils`) | `configure.py` + `ninja` from the user's DOL ([baseline](baseline.md#original-build-reproduction)) | `numeric_audit` disassembles them every gate |
| `orig/GALE01/sys/main.dol` | Copied from the old host or the ISO | SHA-1 `08e0bf20134dfcb260699671004527b2d6bb1a45` |
| `research/target-test/local/` | Copied ([move the data](#move-the-data)) | Most of it cannot be regenerated |
| Podman or Docker | apt | Only for the [reference toolchain](#first-gates) |
| `requirements-learn.txt` | CPU torch index | Optional; only the `rl_*.py` scripts need it |
| FFmpeg | apt | Optional; only for DTM video export |

`build/` never needs to move. It holds run outputs and the iteration cache. The
cache's objects are keyed on the compiler binary's digest, so a new host misses
them anyway.

The bootstrap script checks all of this and is safe to rerun:

```sh
research/target-test/scripts/setup_linux_host.sh                 # check only
research/target-test/scripts/setup_linux_host.sh --install-packages --build-decomp --reference-image --learn
```

## Toolchain identity

Native behavior depends on the host compiler. No compiler is pinned. Every recorded
native result, ratchet floor and contraction record so far was built with
`gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0` and glibc 2.35 on x86-64 (WSL2 Ubuntu
22.04; [host probes](experiments/host-probes-linux.json)). Three kinds of host
difference matter:

- **CPU:** none expected. The build uses no `-march` and disables contraction
  (`-ffp-contract=off`). Fused multiply-adds are explicit `fma`/`fmaf` calls, which
  round correctly on any x86-64 CPU.
- **GCC version:** a different optimizer can change behavior wherever decomp code
  relies on undefined behavior. Only the gate shows it, as later logic divergences
  ([native plan](native-plan.md)).
- **glibc headers:** the build includes the system `<math.h>`. If a newer glibc
  changes the preprocessed body of a function in the contraction record, the build
  stops with "contraction evidence is stale". The record
  (`native/coverage/fma-contraction.json`) is derived for one header set. Adopting a
  new toolchain means re-deriving it there, and a re-derived record no longer fits
  the old toolchain.

A host on a newer Ubuntu therefore runs two gates. The first runs under an Ubuntu
22.04 reference container, which separates a broken transfer from compiler drift.
The second runs on the host's own GCC.

## Before leaving the old host

1. Let captures finish. `dolphin_queue.py status` should show nothing pending or
   running.
2. Check that the Windows checkout holds nothing unique: no commits ahead of
   `research/target-test`, and no runner or registry files that differ from the
   committed ones.
3. Commit, then push the branch: `git push -u origin research/target-test`.
   `origin` is a GitHub fork of a public repository, so the branch is public. It
   holds no game data, but its frozen records contain local Windows paths and user
   names.
4. Copy the data ([below](#move-the-data)).
5. Keep the Windows checkout and its `local/` until the devbox passes both gates.

## Move the data

Copy the [required `local/` entries](local-data-manifest.md#required) as a plain
directory, about 24 GB. Leave out the legacy entries, except for the one file a gate
test hashes. From the old host's WSL shell, set `DEVBOX` (an ssh destination) and
`DEST` (the checkout path on it), then run:

```sh
SRC=/mnt/c/Users/gaing/Documents/GitHub/melee-decomp/research/target-test/local
ssh "$DEVBOX" mkdir -p "$DEST/research/target-test/local" "$DEST/orig/GALE01/sys"
rsync -a --chmod=go-w --info=progress2 --relative \
  "$SRC/./extracted" "$SRC/./css-dtm" "$SRC/./recordings" "$SRC/./phase3" "$SRC/./phase5" \
  "$SRC/./qualified-recipes" "$SRC/./captures" "$SRC/./dolphin-launcher" "$SRC/./dolphin-stable" \
  "$SRC/./dolphin-queue" "$SRC/./routes" "$SRC/./search" \
  "$SRC/./baseline-main.dol" "$SRC/./baseline-build.log" \
  "$SRC/./native-root-audits/fighter-hit160-next171-independent-review-20260928T214229Z.json" \
  "$DEVBOX:$DEST/research/target-test/local/"
rsync -a ~/melee-decomp/orig/GALE01/sys/main.dol "$DEVBOX:$DEST/orig/GALE01/sys/"
```

`--chmod=go-w` drops the world-writable modes the Windows mount reports. rsync can
resume an interrupted copy.

The ISO is needed again only to extract assets or to boot a future Linux Dolphin.
Copy it to a location outside the checkout. Its SHA-256, as pinned by every
qualified case, is
`0de05981a34156b9cedcef73c73d4244ac05cf6149ab3c9cfed917698819e464`.

`scripts/check_local.py` then checks the copy against hashes the repository already
tracks:
- every essential entry is present;
- the extracted files match `manifests/assets.json`;
- every ratchet case and the artifacts it pins match;
- the DOL matches.

The bootstrap runs it as well.

Absolute paths recorded in `local/search` and in frozen records name the old host.
This covers driver scripts, logs, reports and stage manifests written before stage
paths were made repo-relative. Case artifacts and benchmark-suite stages resolve
any recorded path under `research/target-test/` into the current checkout
(`dtm_intake.locate`). Other readers take recorded paths literally. To rerun a
historical driver script or reuse an old manifest, substitute its paths.

## Set up the devbox

```sh
git clone https://github.com/gainge/melee-decomp.git && cd melee-decomp
git switch research/target-test
git remote add upstream https://github.com/doldecomp/melee.git && git remote set-url --push upstream DISABLED
# copy local/ and the DOL (above), then:
research/target-test/scripts/setup_linux_host.sh --install-packages --build-decomp --reference-image --learn
```

`--learn` installs CPU torch from `https://download.pytorch.org/whl/cpu`. Without a
GPU, the PPO and navigator training measured in the
[search evidence log](experiments/navigation-history.md) takes longer than the
recorded wall-clock times. Treat those times as GPU figures. If a pinned package has
no wheel for the host's Python, the bootstrap reports it. Change a pin deliberately,
and record why, instead of letting the bootstrap paper over it.

## First gates

1. **Reference toolchain:**

   ```sh
   research/target-test/scripts/linux-host/reference_toolchain.sh identity
   research/target-test/scripts/linux-host/reference_toolchain.sh run -B research/target-test/native/gate.py --out-root build/ref-gate-01
   ```

   This should pass as it did on the old host. If it fails, the cause is the data or
   the checkout, not the compiler. Compare `identity` with the evidence toolchain
   above: the 22.04 image picks up GCC 11.4 patch updates.

2. **Host toolchain:**

   ```sh
   .venv/bin/python research/target-test/scripts/validate_research.py
   .venv/bin/python -m unittest discover -s research/target-test/scripts -p 'test_*.py'
   .venv/bin/python -B research/target-test/native/gate.py --out-root build/host-gate-01
   ```

   There are three outcomes:
   - **The gate passes.** The host GCC reproduces every retained comparison. Use it.
   - **The build stops with stale contraction evidence.** Re-derive the record from
     an uncontracted build (`fighter-eager-port` skill,
     `references/hazards.md`). Check that the diff only refreshes digests, then rerun
     the gate. This adopts the host toolchain for the record.
   - **Tests diverge or the sanitizer fails.** That is compiler drift. Either keep
     building with the reference toolchain or work through the divergences with the
     [divergence loop](native/divergence-loop.md) until the host gate passes.

Search and training read a build by its `--build-dir`. Builds are verified against
the source tree, not the compiler, so host-side Python can run executables that the
reference container built:

```sh
research/target-test/scripts/linux-host/reference_toolchain.sh run -B research/target-test/native/gate.py --out-root build/ref-NN
.venv/bin/python -B research/target-test/native/benchmark.py ... --build-dir build/ref-NN/native-gate
```

Whichever toolchain passes the gate is the one whose search results count. Don't mix
executables from an unqualified toolchain into benchmark comparisons.

## What does not transfer

| State | Where it lived | On a new host |
|---|---|---|
| Untracked game data and evidence | `local/` on the Windows checkout | Copied ([above](#move-the-data)); the old copy stays until the gates pass |
| DOL and ISO | `orig/GALE01/sys/main.dol`, the Windows desktop | Copied |
| Build outputs and iteration cache | `build/` (about 300 GB) | Regenerated |
| Windows Dolphin, firewall rules, saved PowerShell approval, capture queue watcher | Windows host | Not portable; replaced by the [Linux capture backend](#linux-capture-backend) |
| `windows`/`linux` git remotes and fast-forward handoff | Both clones | Replaced by `origin` |
| Host-local git excludes | `.git/info/exclude` (`**/.claude/worktrees/` and other agent runtime files) | Recreate if agents run there |
| Agent memory and settings | `~/.claude/projects/<checkout path with / as ->/memory/`, `~/.claude/settings.json`, `~/.codex` | Per user and keyed on the checkout path; copy into the new path's directory if wanted |

## Linux capture backend

Planned, not implemented. Until it is qualified, captures cannot run from a Linux
host. A capture-dependent step stops at its request and reports it. Recording a DTM
is still manual Dolphin work on any machine; `scripts/recording.py` stores the result
here.

The Windows backend's design carries over. Its implementation does not:

- **Runtime:** build Dolphin at the pinned source revision
  `a9544510468740b77cf06ef28daaa65fe247fd32` (5.0-21460) for Linux. Run it headless
  (`dolphin-emu-nogui`) with the Null video backend and no audio. It needs the same
  per-trial isolation: a fresh user directory, generated settings, and copies of the
  memory cards in `local/captures/route-aligned-02` and `menu-02`. Pin its
  executable and installation manifest the way `dolphin-stable/` pins the Windows
  build. That is a new runtime identity.
- **Observer:** port the C# GDB-stub observer and the PowerShell runners (stop at
  `0x801A4FF0` each tick, as in the [frame contract](frame-contract.md)), probably to
  Python. Register them as new runner versions with `register_probe.py`, and keep
  every registered and executed Windows runner.
- **Queue:** `scripts/dolphin_queue.py` derives the Windows checkout and
  `powershell.exe` from the `local` symlink. The watcher needs a host-agnostic
  launcher command before it can run on Linux. `native/dtm_reference.py` records the
  ISO path as a fixed Windows string; it should come from the capture.
- **Qualification:** replay the recordings behind the existing qualified cases under
  the Linux runtime. Their observations must match the Windows captures in
  `local/captures` bit for bit before any Linux capture counts as evidence. Until
  then the Linux runtime is a candidate, not a reference.
