#!/usr/bin/env python3
"""V2: check research consistency, binding historical host sources to their commit.

V1 remains frozen. Its worktree-source assumption fails after source updates.
Document/source-anchor existence checks still describe the current checkout;
this is an artifact consistency check, not a semantic source review.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

REPO = Path(__file__).resolve().parents[3]
BASE = REPO / "research/target-test"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    manifests = {p.stem: json.loads(p.read_text()) for p in (BASE / "manifests").glob("*.json")}
    packets = json.loads((BASE / "tasks.json").read_text())
    tasks = {t["id"]: t for t in packets["tasks"]}
    require(len(tasks) == len(packets["tasks"]), "duplicate task ID")
    visited, visiting = set(), set()

    def visit(task_id):
        require(task_id in tasks, f"unknown dependency {task_id}")
        require(task_id not in visiting, f"dependency cycle at {task_id}")
        if task_id in visited:
            return
        visiting.add(task_id)
        task = tasks[task_id]
        require(task["status"] in packets["status_meanings"], f"invalid status: {task_id}")
        for field in ("question", "inputs", "steps", "deliverables", "acceptance", "stop_condition"):
            require(bool(task.get(field)), f"missing {field}: {task_id}")
        for dep in task["depends_on"]:
            visit(dep)
            if task["status"] == "complete":
                require(tasks[dep]["status"] == "complete", f"completed {task_id} has unfinished dependency")
        if task["status"] == "complete":
            for output in task["deliverables"]:
                require((BASE / output).is_file(), f"missing completed output {output}")
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in tasks:
        visit(task_id)
    courses = manifests["courses"]["courses"]
    assets = manifests["course-assets"]["courses"]
    require(len(courses) == 26, "expected 26 mapped courses")
    require(len({c['selected_character_id'] for c in courses}) == 26, "duplicate course character ID")
    require(sum(c["normal_css_selectable"] for c in courses) == 25, "expected 25 normal courses")
    require({c["archive"] for c in courses} == {a["archive"] for a in assets}, "asset/course coverage mismatch")
    require(len(assets) == 26 and all(a["status"] == "decoded" for a in assets), "course decode failures")
    require(all(len(a["inspection"]["target_slots_present"]) == 10 for a in assets
                if a["normal_css_selectable"]), "normal course target mapping count changed")
    require(manifests["assets"]["dol"]["status"] == "match", "DOL identity unverified")
    fighters = manifests["fighters"]
    require(fighters["normal_css_selection_count"] == 25, "fighter CSS count mismatch")
    require(fighters["playable_character_kind_count"] == 26, "fighter-kind count mismatch")

    count = 0
    def evidence_walk(value):
        nonlocal count
        if isinstance(value, dict):
            if "path" in value and "line" in value:
                source = REPO / value["path"]
                require(source.is_file(), f"missing evidence source: {source}")
                require(1 <= value["line"] <= len(source.read_text().splitlines()),
                        f"evidence line outside source: {value}")
                count += 1
            for child in value.values():
                evidence_walk(child)
        elif isinstance(value, list):
            for child in value:
                evidence_walk(child)
    for value in manifests.values():
        evidence_walk(value)
    host = json.loads((BASE / "experiments/host-probes-linux.json").read_text())
    for source, digest in host["source_sha256"].items():
        require(hashlib.sha256(subprocess.check_output(
                    ["git", "show", host["commit"] + ":" + source], cwd=REPO)).hexdigest() == digest,
                f"host experiment source differs from recorded commit: {source}")
    probes = {p["id"]: p for p in host["probes"]}
    require(probes["fixed_width_rng"]["matches_32bit_source_model"], "fixed-width RNG probe failed")
    for path in BASE.rglob("*.md"):
        if "local" in path.relative_to(BASE).parts:
            continue
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
            if "://" in target or target.startswith("#"):
                continue
            target = target.split("#", 1)[0]
            require((path.parent / target).exists(), f"broken link in {path.name}: {target}")
    print(f"Validated {len(tasks)} task packets, 25 normal/26 mapped courses, {count} source anchors, pinned host-source hashes and document links.")
    print("This validates artifact consistency, not source interpretation or gameplay parity.")


if __name__ == "__main__":
    main()
