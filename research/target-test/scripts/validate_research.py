#!/usr/bin/env python3
"""Check research artifact consistency: manifests, source anchors, host probes and doc links.

Anchor existence and markdown links describe the current checkout. This is an artifact consistency check, not a
semantic source review.

All failures are collected and reported together so one stale anchor does not
hide others.
"""
import json
from pathlib import Path
import re
import sys

REPO = Path(__file__).resolve().parents[3]
BASE = REPO / "research/target-test"


def main():
    errors = []

    def require(condition, message):
        if not condition:
            errors.append(message)

    manifests = {p.stem: json.loads(p.read_text()) for p in (BASE / "manifests").glob("*.json")}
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

    def evidence_walk(name, value):
        nonlocal count
        if isinstance(value, dict):
            if "path" in value and "line" in value:
                source = REPO / value["path"]
                if not source.is_file():
                    errors.append(f"missing evidence source in {name}.json: {value['path']}")
                elif not 1 <= value["line"] <= len(source.read_text().splitlines()):
                    errors.append(f"evidence line outside source in {name}.json: {value}")
                count += 1
            for child in value.values():
                evidence_walk(name, child)
        elif isinstance(value, list):
            for child in value:
                evidence_walk(name, child)

    for name, value in manifests.items():
        evidence_walk(name, value)

    host = json.loads((BASE / "experiments/host-probes-linux.json").read_text())
    probes = {p["id"]: p for p in host["probes"]}
    require(probes["fixed_width_rng"]["matches_32bit_source_model"], "fixed-width RNG probe failed")

    for path in sorted(BASE.rglob("*.md")):
        if "local" in path.relative_to(BASE).parts:
            continue
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
            if "://" in target or target.startswith("#"):
                continue
            target = target.split("#", 1)[0]
            require((path.parent / target).exists(), f"broken link in {path.name}: {target}")

    if errors:
        for message in sorted(set(errors)):
            print("FAIL:", message, file=sys.stderr)
        sys.exit(1)
    print(f"Validated 25 normal/26 mapped courses, {count} source anchors, host probes and document links.")
    print("This validates artifact consistency, not source interpretation or gameplay parity.")


if __name__ == "__main__":
    main()
