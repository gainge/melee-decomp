# Windows and WSL hosts (archived)

> **Archived; not maintained.** The project ran from a Windows machine through WSL2
> until 2026-11-07, when it moved to a native Linux host and the Windows capture
> tooling was retired. This page keeps what that setup knew, for anyone working from
> Windows. The current host setup is [devbox.md](../devbox.md); nothing here is
> evidence for it or a prerequisite for current work.

## The setup through 2026-11-06

- **Development:** a WSL2 Ubuntu 22.04 checkout on the WSL filesystem, built with GCC
  11.4 and glibc 2.35 on a `6.18.33.2-microsoft-standard-WSL2` kernel
  ([host probes](../experiments/host-probes-linux.json)).
- **Captures:** a pinned Windows Dolphin (5.0-21460, the same source revision as the
  Linux runtime) run from a separate Windows checkout. WSL drove it through
  PowerShell runners, a stable launcher with a runner registry and an
  approval-gated queue ([launcher](dolphin-launcher.md)). The WSL checkout's
  `research/target-test/local` was a symlink into the Windows checkout, so both saw
  the same assets, requests and results; source files and the runner registry were
  separate copies, synchronized by hand before a capture.
- **Boots:** recorded boot movies with clock-selected characters, replaced by the
  generated force-character boot ([boot path](../devbox.md#boot-path)).
- **Evidence identity:** a Windows capture is not interchangeable with a Linux one:
  the executable identity differs, and so do the movie-manager offsets the observer
  reads. The 79 floors measured on Windows were archived as
  `native/coverage/ratchet-floors-windows.json` and removed with the tooling; the
  tooling and that file are recoverable from commit
  `b3567fe6f785dedfcea549ce25a16d5028620b0f`
  ([archive](../archive.md#windows-capture-tooling-2026-11-07)).

## Running today's tooling from Windows

The current pipeline is Linux only and has not been run under WSL since the move.
What is known:

- **Use WSL2, and keep the checkout, its `.venv` and `build/` on the WSL (ext4)
  filesystem.** A checkout under `/mnt/c` is served by 9p, where each file open or
  stat costs milliseconds (measurements below). [devbox.md](../devbox.md) then
  applies inside WSL as on any Linux host.
- **Captures:** `build_dolphin.sh` builds a headless Linux Dolphin, which would run
  inside WSL; this has not been tried. Its identity embeds its source path, so its
  captures form their own canonical set.
- **Route arena:** it needs Linux 6.7 or later (asynchronous userfaultfd write
  protection and `PAGEMAP_SCAN`). The WSL kernel recorded above meets that; check
  `uname -r` on yours. The arena refuses to start on a kernel without it.
- **Services:** the run viewer, Lua export worker and search dashboard queue are
  systemd user units ([services](../devbox.md#services)), so WSL needs systemd
  enabled (`[boot] systemd=true` in `/etc/wsl.conf`). WSL forwards localhost, so a
  Windows browser reaches the run viewer at `http://localhost:8766/` and the stage
  viewer at `http://localhost:8765/`.
- **Memory:** a WSL2 VM gets a share of the machine's memory (set in `.wslconfig`).
  The search dashboard's per-job ceiling (`BTT_SEARCH_MEMORY`) and a hand-run loop's
  `MemoryMax` must fit inside the VM, not the machine.

## Measurements on the WSL host

Iteration cost, 2026-10-06 on a 16-core machine, warm caches unless noted:

| Step | Checkout on `/mnt/c` (9p) | Checkout on ext4 |
|---|---|---|
| Hashing 2,300 sources | 29 s | 0.13 s |
| `build_skeleton.py`, cold caches | 2 min 58 s | 29 s |
| `build_skeleton.py`, warm caches, fresh out-root | 2 min 4 s | 8 s |
| `validate_case.py run`, one full reference | 12 s | 2 s |
| `gate.py`, both tiers, 70 runs | 4 min 9 s | 55 s |

On 2026-10-11, with 22 ratchet cases run in parallel, a full gate on ext4 took 68 s
(builds about 25 s, tests 40 s).

Route-server throughput ([`bench_route.py`](../native/bench_route.py); 2026-10-12,
Ryzen 7 7800X3D, 8 cores / 16 threads, WSL2, optimized build, Fox snapshot at tick
120, batches of 64 branches per worker): a cold start is 8.6 ms; a quiet tick about
0.035 ms and a fork about 0.6 ms. One worker gives about 1,500 one-tick, 960
eight-tick, 270 sixty-tick or 45 six-hundred-tick branches per second; 16 workers
about 12,300, 8,600, 2,170 and 440 (130,000 to 264,000 ticks/s for long branches).
Scaling is near linear to 4 workers and about 0.75 per thread beyond the 8 physical
cores. A server's resident set is about 13 MB.
