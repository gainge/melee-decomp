# Project preferences

## Python environments

The user prefers a virtual environment wherever practical for this project.
This preference applies to all agents working in this repository.

- Use the repository-local `.venv` for Python tooling and dependency installs.
  Create it with `python3 -m venv .venv` if it does not exist.
- In WSL/Linux, prefer explicit commands such as `.venv/bin/python` and
  `.venv/bin/python -m pip install ...` so activation is not required.
- For native Windows Python, use a separate `.venv-windows` environment and
  its `Scripts/python.exe`; do not share a virtual environment across OSes.
- Do not install project dependencies globally or use `pip --target` as the
  default. If virtual environments are unavailable, explain the limitation
  before choosing a fallback.
- Keep virtual environments, downloaded dependencies, and extracted game
  assets out of version control. Record reproducible dependency requirements
  and setup commands with the tooling that needs them.

Recorded from the user's explicit instruction on 2026-09-11.

## R21 Dolphin execution

For future authorized R21 Dolphin captures, use the stable launcher described in
[research/target-test/r21-launcher.md](research/target-test/r21-launcher.md).
Invoke its exact documented PowerShell `-File` prefix with varying parameters so
the saved launcher approval can apply. Use `-Plan` before a new invocation.
Finalize and register new runner versions with `register_r21_probe.py`; preserve
registered/executed versions. Let existing captures finish before switching;
do not launch concurrently with legacy runners or stop another Dolphin session.
The launcher changes execution tooling, not the task's acceptance criteria.

Requested by the user in a side conversation on 2026-09-13.
