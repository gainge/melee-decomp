#!/usr/bin/env python3
"""Compare route-quality runs without hiding failed or missing attempts.

Ratios use only common cold-verified completions, alongside unconditional
completion counts and the full paired table. Seeds within a pairing are not
independent evidence of transfer to a new course.
"""
import argparse
import json
from pathlib import Path
import statistics


def indexed(rows):
    found = {}
    for row in rows:
        key = row['case'], row['seed']
        if key in found:
            raise ValueError(f'duplicate case/seed: {key}')
        found[key] = row
    return found


def verified_frames(row):
    if not row or row.get('returncode') != 0:
        return None
    replay = row.get('best_replay', {})
    frames = row.get('best_frames')
    if (replay.get('agrees') is True and replay.get('stop_reason') == 'completed'
            and replay.get('match_frames') == frames):
        return frames
    return None


def compare(baseline, candidate, keys, proposal_budget=20_000_000):
    baseline, candidate = indexed(baseline), indexed(candidate)
    rows = []
    for case, seed in keys:
        a, b = baseline.get((case, seed)), candidate.get((case, seed))
        if a is not None and b is not None:
            for field in ('suite_sha256', 'case_sha256', 'executable_sha256'):
                if not a.get(field) or a.get(field) != b.get(field):
                    raise ValueError(f'incompatible {field} for {case}, seed {seed}')
        x, y = verified_frames(a), verified_frames(b)
        if a is None or b is None:
            outcome = 'missing_pair'
        elif x is not None and y is not None:
            outcome = 'faster' if y < x else 'slower' if y > x else 'tie'
        elif x is not None:
            outcome = 'lost_completion'
        elif y is not None:
            outcome = 'gained_completion'
        else:
            outcome = 'neither_completed'
        rows.append(dict(case=case, seed=seed, baseline_frames=x, candidate_frames=y,
                         baseline_present=a is not None, candidate_present=b is not None,
                         baseline_proposal_ticks=a.get('program_ticks') if a else None,
                         candidate_proposal_ticks=b.get('program_ticks') if b else None,
                         both_reached_proposal_budget=bool(a and b and
                             (a.get('program_ticks') or 0) >= proposal_budget and
                             (b.get('program_ticks') or 0) >= proposal_budget),
                         outcome=outcome,
                         frames_saved=x - y if x is not None and y is not None else None,
                         ratio=y / x if x is not None and y is not None else None,
                         candidate_native_stops=b.get('native_stop_count') if b else None))
    ratios = [r['ratio'] for r in rows if r['ratio'] is not None]
    full_ratios = [r['ratio'] for r in rows if r['ratio'] is not None and r['both_reached_proposal_budget']]
    return dict(schema='btt.route-quality-comparison.v1', declared_slots=len(keys),
                baseline_attempts=sum(r['baseline_present'] for r in rows),
                candidate_attempts=sum(r['candidate_present'] for r in rows),
                baseline_completions=sum(r['baseline_frames'] is not None for r in rows),
                candidate_completions=sum(r['candidate_frames'] is not None for r in rows),
                missing_baseline=sum(not r['baseline_present'] for r in rows),
                missing_candidate=sum(not r['candidate_present'] for r in rows),
                outcomes={k: sum(r['outcome'] == k for r in rows) for k in
                          ('faster', 'slower', 'tie', 'lost_completion', 'gained_completion', 'neither_completed', 'missing_pair')},
                median_ratio_common_completions=statistics.median(ratios) if ratios else None,
                common_completions=len(ratios), pairs=rows,
                both_budget_common_completions=len(full_ratios),
                median_ratio_both_budget_common_completions=statistics.median(full_ratios) if full_ratios else None,
                interpretation='Exploratory paired observations, not a significance test. Coverage uses all declared slots; missing attempts are separate from observed failure. Runs stopped by wall backstop did not receive the full proposal budget. Native replay is not Dolphin parity.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', type=Path, default=Path(__file__).parent / 'puzzles/route-quality-v1.json')
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--select', default='', help='declared subset of suite case IDs')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    suite = json.loads(args.suite.read_text())
    names = [c['id'] for c in suite['cases'] if not args.select or c['id'] in args.select.split(',')]
    if not names or (args.select and set(args.select.split(',')) != set(names)):
        parser.error('unknown or empty selection')
    keys = [(name, seed) for name in names for seed in suite['seeds']]
    result = compare(json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text()), keys,
                     suite['discovery']['program_ticks'])
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'pairs'}))


if __name__ == '__main__':
    main()
