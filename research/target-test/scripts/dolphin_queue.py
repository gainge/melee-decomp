"""Shared Dolphin capture queue between ext4 agents and the Windows-side launcher.

Agents submit typed jobs into `local/dolphin-queue/`; one watcher drains them
serially through the stable launcher (`-Plan`, then the capture) and records the
outcome. Imports stay with the requesting agent.
"""

import argparse
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SCHEMA = "btt.dolphin-job.v1"
STATES = ("pending", "held", "running", "done", "failed", "cancelled")
TRIAL = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PARAMETERS_FILE = re.compile(r"[a-z0-9-]+\.json")
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
SCRIPTS = Path(__file__).resolve().parent
TARGET_TEST = SCRIPTS.parent
# The ext4 clone's `local` is a symlink into the Windows checkout, so resolving it
# finds both the shared queue and the checkout whose scripts the launcher runs.
LOCAL = (TARGET_TEST / "local").resolve()
WINDOWS_ROOT = LOCAL.parents[2]
SYNC_BRANCH = "research/target-test"
SYNC_REMOTE = "linux"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict:
    # Windows PowerShell writes launcher records with a UTF-8 byte order mark.
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data: dict) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def git(root: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def registry_entry(scripts: Path, probe: str) -> dict | None:
    return read_json(scripts / "launch-probes.json")["probes"].get(probe)


class Queue:
    def __init__(self, root: Path):
        self.root = root
        for name in (*STATES, "trials", "logs", "tmp"):
            (root / name).mkdir(parents=True, exist_ok=True)

    def find(self, trial: str) -> tuple[str, Path] | None:
        for state in STATES:
            path = self.root / state / f"{trial}.json"
            if path.exists():
                return state, path
        return None

    def move(self, job: dict, source: str, target: str) -> Path:
        job["state"] = target
        job.setdefault("history", []).append({"state": target, "utc": now()})
        destination = self.root / target / f"{job['trial']}.json"
        write_json(destination, job)
        (self.root / source / f"{job['trial']}.json").unlink()
        return destination

    def submit(self, job: dict) -> Path:
        trial = job["trial"]
        # O_EXCL on a per-trial marker reserves the name across concurrent submitters;
        # the launcher separately refuses any trial that already has evidence.
        try:
            os.close(os.open(self.root / "trials" / trial, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError as exc:
            raise ValueError(f"Trial {trial} was already queued; use a fresh trial") from exc
        job["state"] = "pending"
        job["history"] = [{"state": "pending", "utc": job["submitted_utc"]}]
        temporary = self.root / "tmp" / f"{trial}.json"
        write_json(temporary, job)
        destination = self.root / "pending" / f"{trial}.json"
        os.replace(temporary, destination)
        return destination

    def pending(self) -> list[dict]:
        jobs = [read_json(path) for path in (self.root / "pending").glob("*.json")]
        return sorted(jobs, key=lambda job: (job["submitted_utc"], job["trial"]))


def build_job(probe: str, trial: str, parameters: dict | None, parameters_file: str | None,
              requester: str | None, note: str | None, repo: Path, local: Path) -> dict:
    if not TRIAL.fullmatch(trial):
        raise ValueError("Trial must be lowercase words separated by single hyphens")
    entry = registry_entry(repo / "research/target-test/scripts", probe)
    if entry is None:
        raise ValueError(f"Probe {probe} is not registered in this checkout")
    if parameters is not None and parameters_file is not None:
        raise ValueError("Use inline parameters or a parameters file, not both")
    if parameters_file is not None:
        if not PARAMETERS_FILE.fullmatch(parameters_file):
            raise ValueError("Parameters file must be a basename in local/captures/launch-requests/")
        if not (local / "captures/launch-requests" / parameters_file).is_file():
            raise ValueError(f"Missing launch-requests/{parameters_file}")
    if parameters is not None and not isinstance(parameters, dict):
        raise ValueError("Parameters must be one JSON object")
    commit = git(repo, "rev-parse", "HEAD")
    committed = git(repo, "show", f"{commit}:research/target-test/scripts/launch-probes.json", check=False)
    if not committed or json.loads(committed)["probes"].get(probe) != entry:
        raise ValueError(f"Probe {probe} registration is not committed at HEAD; commit it before queueing")
    return {
        "schema": SCHEMA,
        "trial": trial,
        "probe": probe,
        "runner": entry,
        "commit": commit,
        "parameters": parameters,
        "parameters_file": parameters_file,
        "requester": {
            "name": requester or os.environ.get("DOLPHIN_QUEUE_REQUESTER") or getpass.getuser(),
            "cwd": str(Path.cwd()),
            "branch": git(repo, "branch", "--show-current", check=False),
        },
        "note": note,
        "submitted_utc": now(),
    }


class Watcher:
    def __init__(self, queue: Queue, windows_root: Path, auto_run: set[str], launcher=None, sync=None):
        self.queue = queue
        self.windows_root = windows_root
        self.windows_scripts = windows_root / "research/target-test/scripts"
        self.local = windows_root / "research/target-test/local"
        self.auto_run = auto_run
        self.launcher = launcher or self.run_launcher
        self.sync = sync or self.fast_forward

    def lock(self) -> None:
        path = self.queue.root / "watcher.lock"
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        while True:
            try:
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                held = read_json(path)
                if held.get("boot_id") == boot and Path(f"/proc/{held['pid']}").exists():
                    raise RuntimeError(f"Another watcher is running (pid {held['pid']})")
                # Same-boot dead pid or a previous boot: the holder cannot still run.
                path.unlink()
        with os.fdopen(descriptor, "w") as stream:
            json.dump({"pid": os.getpid(), "boot_id": boot, "started_utc": now()}, stream)
        self.lock_path = path

    def unlock(self) -> None:
        self.lock_path.unlink(missing_ok=True)

    def heartbeat(self, state: str, trial: str | None = None) -> None:
        write_json(self.queue.root / "heartbeat.json",
                   {"pid": os.getpid(), "state": state, "trial": trial, "utc": now(),
                    "auto_run": sorted(self.auto_run)})

    def recover(self) -> None:
        for path in (self.queue.root / "running").glob("*.json"):
            job = read_json(path)
            job["error"] = ("Watcher stopped during this job; its launcher record may be "
                            "incomplete. Inspect it and submit a fresh trial.")
            self.queue.move(job, "running", "failed")

    def fast_forward(self, job: dict) -> str:
        root = self.windows_root
        if git(root, "branch", "--show-current") != SYNC_BRANCH:
            raise RuntimeError(f"Windows checkout is not on {SYNC_BRANCH}")
        if git(root, "status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError("Windows checkout has local changes; not fast-forwarding")
        # Only the shared branch tip is merged, never a requester's worktree commit, so
        # the Windows checkout keeps tracking the ext4 research branch.
        git(root, "fetch", SYNC_REMOTE, SYNC_BRANCH)
        tip = git(root, "rev-parse", f"{SYNC_REMOTE}/{SYNC_BRANCH}")
        git(root, "merge", "--ff-only", tip)
        return tip

    def ensure_runner(self, job: dict) -> dict:
        if registry_entry(self.windows_scripts, job["probe"]) == job["runner"]:
            return {"synced": False}
        before = git(self.windows_root, "rev-parse", "HEAD")
        tip = self.sync(job)
        entry = registry_entry(self.windows_scripts, job["probe"])
        if entry != job["runner"]:
            raise RuntimeError(f"Windows registry entry for {job['probe']} is {entry} after syncing to "
                               f"{SYNC_REMOTE}/{SYNC_BRANCH}; job expects {job['runner']}. Land the "
                               f"runner registration on {SYNC_BRANCH} first")
        return {"synced": True, "from": before, "to": tip}

    def launcher_command(self, job: dict, parameters_file: str | None) -> list[str]:
        # powershell.exe -File exits 0 for a missing script, which would read as success.
        if not (self.windows_scripts / "dolphin-launch.ps1").is_file():
            raise RuntimeError(f"No launcher at {self.windows_scripts}")
        script = subprocess.run(["wslpath", "-w", str(self.windows_scripts / "dolphin-launch.ps1")],
                                capture_output=True, text=True, check=True).stdout.strip()
        command = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                   "-Probe", job["probe"], "-Trial", job["trial"]]
        if parameters_file:
            command += ["-ParametersFile", parameters_file]
        return command

    def run_launcher(self, command: list[str], log: Path) -> int:
        with open(log.with_suffix(".out"), "wb") as out, open(log.with_suffix(".err"), "wb") as err:
            return subprocess.run(command, stdout=out, stderr=err, cwd=self.windows_root).returncode

    def parameters_file(self, job: dict) -> str | None:
        if job["parameters"] is None:
            return job["parameters_file"]
        name = f"{job['trial']}-queue.json"
        path = self.local / "captures/launch-requests" / name
        text = json.dumps(job["parameters"], indent=2) + "\n"
        if path.exists() and path.read_text(encoding="utf-8") != text:
            raise RuntimeError(f"launch-requests/{name} exists with different content")
        path.write_text(text, encoding="utf-8")
        return name

    def run(self, job: dict) -> None:
        trial = job["trial"]
        path = self.queue.move(job, "pending", "running")
        self.heartbeat("running", trial)
        logs = self.queue.root / "logs" / trial
        logs.mkdir(exist_ok=True)
        outcome = {"started_utc": now(), "logs": str(logs)}
        try:
            outcome["sync"] = self.ensure_runner(job)
            command = self.launcher_command(job, self.parameters_file(job))
            outcome["command"] = command
            outcome["plan_exit"] = self.launcher(command + ["-Plan"], logs / "plan")
            if outcome["plan_exit"]:
                raise RuntimeError(f"-Plan failed; see {logs / 'plan.err'}")
            write_json(path, {**job, "outcome": outcome})
            outcome["capture_exit"] = self.launcher(command, logs / "capture")
            completion = self.local / "dolphin-launcher" / trial / "completion.json"
            outcome["completion"] = read_json(completion) if completion.exists() else None
            result = self.local / "captures" / trial / "result.json"
            outcome["result"] = str(result) if result.exists() else None
            if outcome["capture_exit"] or outcome["result"] is None:
                raise RuntimeError(f"Capture failed; see {logs / 'capture.err'} and the launcher record")
            state = "done"
        except Exception as exc:  # every failure is reported back to the requester
            job["error"] = str(exc)
            state = "failed"
        outcome["finished_utc"] = now()
        job["outcome"] = outcome
        self.queue.move(job, "running", state)

    def step(self) -> bool:
        for job in self.queue.pending():
            if job.get("schema") != SCHEMA:
                job["error"] = f"Unsupported schema {job.get('schema')}"
                self.queue.move(job, "pending", "failed")
            elif job["probe"] not in self.auto_run and "approved" not in job:
                self.queue.move(job, "pending", "held")
            else:
                self.run(job)
                return True
        return False

    def watch(self, interval: float, once: bool) -> None:
        self.lock()
        try:
            self.recover()
            while True:
                ran = self.step()
                if once and not ran:
                    return
                if not ran:
                    self.heartbeat("idle")
                    time.sleep(interval)
        finally:
            self.unlock()


def load_auto_run(path: Path) -> set[str]:
    return set(read_json(path)["auto_run"])


def summary(job: dict) -> dict:
    keys = ("trial", "probe", "state", "submitted_utc", "error")
    data = {key: job.get(key) for key in keys if job.get(key) is not None}
    data["requester"] = job["requester"]["name"]
    outcome = job.get("outcome") or {}
    for key in ("result", "capture_exit", "logs"):
        if key in outcome:
            data[key] = outcome[key]
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-root", type=Path, default=LOCAL / "dolphin-queue")
    commands = parser.add_subparsers(dest="command", required=True)
    submit = commands.add_parser("submit", help="Queue one launcher run")
    submit.add_argument("--probe", required=True)
    submit.add_argument("--trial", required=True)
    submit.add_argument("--parameters", help="Inline JSON object of runner parameters")
    submit.add_argument("--parameters-file", help="Existing basename in local/captures/launch-requests/")
    submit.add_argument("--requester", help="Who is asking (default $DOLPHIN_QUEUE_REQUESTER or user)")
    submit.add_argument("--note")
    status = commands.add_parser("status", help="Show one job, or list all jobs")
    status.add_argument("trial", nargs="?")
    status.add_argument("--full", action="store_true")
    wait = commands.add_parser("wait", help="Block until a job is done, failed, held or cancelled")
    wait.add_argument("trial")
    wait.add_argument("--timeout", type=float, default=3600)
    wait.add_argument("--interval", type=float, default=10)
    cancel = commands.add_parser("cancel", help="Withdraw a pending or held job")
    cancel.add_argument("trial")
    approve = commands.add_parser("approve", help="Release a held job (interactive, user only)")
    approve.add_argument("trial")
    watch = commands.add_parser("watch", help="Drain the queue serially (one watcher at a time)")
    watch.add_argument("--interval", type=float, default=5)
    watch.add_argument("--once", action="store_true", help="Exit once the queue is empty")
    watch.add_argument("--policy", type=Path, default=SCRIPTS / "dolphin-queue-policy.json")
    args = parser.parse_args()
    queue = Queue(args.queue_root)
    try:
        if args.command == "submit":
            parameters = json.loads(args.parameters) if args.parameters is not None else None
            repo = TARGET_TEST.parents[1]
            job = build_job(args.probe, args.trial, parameters, args.parameters_file,
                            args.requester, args.note, repo, LOCAL)
            print(json.dumps({"trial": args.trial, "job": str(queue.submit(job))}))
        elif args.command == "status":
            if args.trial:
                found = queue.find(args.trial)
                if found is None:
                    raise ValueError(f"No job {args.trial}")
                job = read_json(found[1])
                print(json.dumps(job if args.full else summary(job), indent=2))
            else:
                jobs = [read_json(p) for s in STATES for p in (queue.root / s).glob("*.json")]
                for job in sorted(jobs, key=lambda j: j["submitted_utc"]):
                    print(json.dumps(summary(job)))
                heartbeat = queue.root / "heartbeat.json"
                print(json.dumps({"watcher": read_json(heartbeat) if heartbeat.exists() else None}))
        elif args.command == "wait":
            deadline = time.monotonic() + args.timeout
            while True:
                found = queue.find(args.trial)
                if found is None:
                    raise ValueError(f"No job {args.trial}")
                if found[0] not in ("pending", "running"):
                    job = read_json(found[1])
                    print(json.dumps(job, indent=2))
                    sys.exit({"done": 0, "failed": 1, "held": 2, "cancelled": 4}[found[0]])
                if time.monotonic() > deadline:
                    print(json.dumps({"trial": args.trial, "state": found[0], "timeout": True}))
                    sys.exit(3)
                time.sleep(args.interval)
        elif args.command == "cancel":
            found = queue.find(args.trial)
            if found is None or found[0] not in ("pending", "held"):
                raise ValueError("Only pending or held jobs can be cancelled")
            queue.move(read_json(found[1]), found[0], "cancelled")
        elif args.command == "approve":
            found = queue.find(args.trial)
            if found is None or found[0] != "held":
                raise ValueError("Only held jobs can be approved")
            # Approval is the user's decision; a prompt on a real terminal keeps it out of
            # non-interactive agent shells.
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                raise ValueError("approve must be run interactively by the user")
            job = read_json(found[1])
            print(json.dumps(job, indent=2))
            if input(f"Type the trial name to approve {job['probe']}: ").strip() != args.trial:
                raise ValueError("Not approved")
            job["approved"] = {"by": getpass.getuser(), "utc": now()}
            queue.move(job, "held", "pending")
        elif args.command == "watch":
            Watcher(queue, WINDOWS_ROOT, load_auto_run(args.policy)).watch(args.interval, args.once)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
