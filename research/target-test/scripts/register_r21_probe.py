"""Add an immutable runner identity to the R21 launcher's registry (no execution)."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


def register(scripts: Path, runner_name: str) -> tuple[str, bool]:
    if not re.fullmatch(r"run_gdb_[a-z0-9_]+_v[0-9]+\.ps1", runner_name):
        raise ValueError("Expected a versioned run_gdb_*_vN.ps1 basename")
    runner = scripts / runner_name
    if runner.is_symlink() or not runner.is_file():
        raise ValueError("Runner must be a regular file directly in scripts")
    source = runner.read_bytes()
    if b"r21_stable_support_v1.ps1" not in source:
        raise ValueError("Only stable R21 capture runners are supported")
    # This is identity registration, not a security audit of executable code.
    probe = runner_name.removeprefix("run_gdb_").removesuffix(".ps1").replace("_", "-")
    entry = {"runner": runner_name, "sha256": hashlib.sha256(source).hexdigest()}
    registry_path = scripts / "r21-launch-probes.json"
    lock = scripts / ".r21-launch-probes.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ValueError("Registry is locked; do not remove another registration's lock") from exc
    temporary = None
    try:
        os.close(descriptor)
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        if registry.get("schema_version") != 1 or not isinstance(registry.get("probes"), dict):
            raise ValueError("Unsupported registry")
        previous = registry["probes"].get(probe)
        if previous is not None:
            if previous != entry:
                raise ValueError("Registered runner changed; preserve it and create a new version")
            return probe, False
        registry["probes"][probe] = entry
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=scripts,
                                         prefix=".r21-registry-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(registry, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, registry_path)
        temporary = None
        return probe, True
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        lock.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", required=True, help="Reviewed, finalized runner basename")
    args = parser.parse_args()
    try:
        probe, added = register(Path(__file__).resolve().parent, args.runner)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps({"probe": probe, "added": added}))


if __name__ == "__main__":
    main()
