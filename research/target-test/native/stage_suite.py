#!/usr/bin/env python3
"""Stage suites: generated stages labelled by the search as an oracle.

A learned navigator trains and is judged on virtual stages, which need labels
the generator cannot give: whether the stage can be completed at all and how
hard it is. `build` generates stages for a seed range (virtual_stage.py,
deterministic per seed; or jitters a declared source course), runs the default search on each as an oracle
(search.py --virtual-stage, first completion, a branch-tick cap; a second
oracle seed only where the first fails; `--defer-seeds` runs the first seed
on every stage before `--resume-seeds` runs the rest where it failed, so a
first pass is usable early), and records per stage the oracle's
result: solvable "yes" when any oracle seed completed, "unknown" otherwise
(never "impossible": the search is not complete), the branch ticks to
completion as the difficulty label, each target's earliest break anywhere in
the archive, and the stage's feature counts. `emit` turns the solved stages
of a manifest into a benchmark suite (benchmark.py), stratified by parameter
kind and taken in seed order, so the selection is declared rather than
chosen after the fact.

`relabel` closes the expert-iteration loop: a search carrying a learned
navigator (`--policy`) runs as a second oracle on a training suite's unsolved
stages, under the suite's own budget and flags, into `relabel-<tag>-s<seed>/`
beside the default oracle's runs. A completion marks the stage solvable and
names what solved it (`solved_by`); `difficulty` stays the default oracle's
measure, since a run with rollouts is priced on another scale, and the entry
records the policy's path and hash. Held-out suites are refused: a stage
labelled by a navigator can train its successor but never judge it.

`improve` runs the search for time rather than for a first completion on a
training suite's solved stages: discovery continues to its budget, keeping
the fastest completion on the in-game timer, and shortcut refinement follows
(`--shortcut-passes`); a learned navigator may propose. The run lands in
`improve-<tag>-s<seed>/` and the labels keep `best_known`, the fastest route
of every run on the stage (its timer, frames, run and route file), so
training can learn from the best route known rather than the first found.

Seed ranges are checked against the declared split (learn-split-v1.json):
a held-out suite draws only held-out seeds and a training set only training
seeds. Everything here is native-only training and evaluation data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys

import ledger as L
import virtual_stage as V
from dtm_intake import ROOT, require
from puzzles import find_origin

SCHEMA = 'btt.stage-suite.v1'
STAGES = ROOT / 'research/target-test/local/search/stages'
SEARCH = Path(__file__).resolve().parent / 'search.py'
LATEST_JITTER = 'v2'
PARAMS = {'default': V.Params(), 'static': V.STATIC, 'easy': V.EASY, 'easy-moving': V.EASY_MOVING,
          'sloped': V.SLOPED, 'sloped-static': V.SLOPED_STATIC, 'voids': V.VOIDS, 'voids-static': V.VOIDS_STATIC,
          'pieces': V.PIECES, 'pieces-static': V.PIECES_STATIC, 'voids2': V.VOIDS2, 'voids2-static': V.VOIDS2_STATIC,
          'pieces2': V.PIECES2, 'pieces2-static': V.PIECES2_STATIC}


def repo_path(path):
    """Relative to the repository when inside it (the checkouts differ), else absolute.

    The unresolved form is tried first: when `local/` is a symlink out of the
    checkout, resolving would make every stage path absolute and host-specific.
    """
    from iteration_cache import portable
    return portable(path)


def split_range(split, jitter=False):
    """A split's seed range; held-out jitters draw from their own range, and
    training jitters share the training generator range."""
    value = json.loads(L.SPLIT.read_text())
    key = {'held_out': 'held_out_jitter_seeds' if jitter else 'held_out_generator_seeds',
           'training': 'training_generator_seeds'}[split]
    low, high = value[key]
    return low, high


def jitter_source(course):
    """A course may seed jitters only when the split names it a jitter source."""
    value = json.loads(L.SPLIT.read_text())
    require(course in value['jitter_sources'] and course not in value['held_out_courses'],
            f'{course} is not a declared jitter source (held-out courses never seed training or evaluation stages)')


def make_stage(args, seed, params):
    """The stage for a seed: generated, or a jitter of the source course
    (draws continue on the seed's stream until one keeps its invariants)."""
    if not args.course:
        return V.generate(random.Random(seed), params, name=f'{args.params}-{seed}')
    rng = random.Random(seed)
    for _ in range(20):
        try:
            return V.jitter(args.source, rng, V.JITTERS[getattr(args, 'jitter', LATEST_JITTER)], frame=args.frame,
                            name=f'jitter-{args.course}-{seed}')
        except ValueError:
            continue
    raise ValueError(f'no valid jitter of {args.course} in 20 draws')


def features(geometry):
    """Counts a difficulty analysis groups stages by."""
    described = geometry.describe()
    target_joints = {geometry.pairs[slot] for slot in V.TARGET_SLOTS if slot in geometry.pairs}
    moving_targets = sum(1 for index in target_joints if geometry.animated(index))
    return {'lines': described['lines'], 'collision_joints': described['collision_joints'],
            'bindings': described['bindings'], 'hazard_lines': described['hazard_lines'],
            'flippers': described['flippers'], 'moving_targets': moving_targets,
            'moving': described['bindings'] > 0 or moving_targets > 0 or described['tracks'] > 0,
            **({'pieces': [p['element'] for p in geometry.pieces]} if geometry.pieces else {})}


def earliest_breaks(archive):
    """Each target's earliest break tick among the archive's cells."""
    found = {}
    for cell in archive['cells']:
        for slot in range(10):
            if cell['mask'] >> slot & 1 and (slot not in found or cell['tick'] < found[slot]):
                found[slot] = cell['tick']
    return {str(slot): tick for slot, tick in sorted(found.items())}


def oracle(stage_path, origin, folder, seed, args, prefix='oracle', first_solution=True):
    """One search run on a stage as `<prefix>-s<seed>/` under its folder,
    and its summary: to the first completion, or (`first_solution` off) to
    the budget for the fastest one."""
    output = folder / f'{prefix}-s{seed}'
    report = output / 'report.json'
    if not report.exists():
        if output.exists():
            output.rename(output.with_name(output.name + '.interrupted'))
        argv = [sys.executable, '-B', str(SEARCH), '--case', str(origin.case_path),
                '--build-dir', str(args.build_dir), '--output', str(output), '--seed', str(seed),
                '--workers', str(args.workers), '--minutes', str(args.minutes),
                '--max-program-ticks', str(args.max_program_ticks)] + (['--first-solution'] if first_solution else []) + [
                '--virtual-stage', str(stage_path)] + list(args.search_flag)
        with (folder / f'{prefix}-s{seed}.log').open('w') as log:
            code = subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
        if code != 0 or not report.exists():
            return {'seed': seed, 'error': code}
    value = json.loads(report.read_text())
    first = value.get('first') or {}
    completed = value.get('best_tick') is not None and bool(first)
    archive = json.loads((output / 'archive.json').read_text())
    levels = {int(k): v for k, v in value['levels'].items()}
    return {'seed': seed, 'completed': completed, 'cost': first.get('program_ticks') if completed else None,
            'first_tick': first.get('tick') if completed else None, 'targets': max(levels, default=0),
            'best_centiseconds': value.get('best_centiseconds') if completed else None,
            'best_frames': value.get('best_frames') if completed else None,
            'route': value.get('refined_route') or ('best.json' if completed else None),
            'program_ticks': value['program_ticks'], 'seconds': value['seconds'],
            'native_stops': value.get('native_stop_count', 0), 'failures': value.get('failures'),
            'earliest_breaks': earliest_breaks(archive), 'executable_sha256': value.get('executable_sha256')}


def build(args):
    low, high = split_range(args.split, jitter=bool(args.course))
    if args.course:
        jitter_source(args.course)
        args.source = V.from_course(args.asset_root, args.course)
        args.frame = V.course_frame(args.asset_root, args.course)
        args.params = f'jitter-{args.course}'
    require(low <= args.first and args.first + args.count - 1 <= high,
            f'seeds {args.first}..{args.first + args.count - 1} leave the {args.split} range {low}..{high}')
    origin = find_origin(args.origin)
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    meta = output / 'suite.json'
    settings = {'origin': origin.id, 'params': args.params, 'course': args.course, 'split': args.split,
                'max_program_ticks': args.max_program_ticks, 'minutes': args.minutes,
                'oracle_seeds': args.oracle_seeds, 'search_flags': list(args.search_flag)}
    if args.course:
        settings['jitter'] = args.jitter
    if meta.exists():
        held = json.loads(meta.read_text())
        held.setdefault('course', None)      # suites built before jitter sources and search flags
        held.setdefault('search_flags', [])
        if held.get('course'):
            held.setdefault('jitter', 'v1')     # suites built before jitter versions
        require(held == settings, f'{output} was built with other settings: {held}')
    else:
        meta.write_text(json.dumps(settings, indent=1) + '\n')
    params = None if args.course else PARAMS[args.params]
    for seed in range(args.first, args.first + args.count):
        folder = output / str(seed)
        stage_path = folder / 'stage.json'
        prior = json.loads((folder / 'labels.json').read_text()) if (folder / 'labels.json').exists() else None
        if prior is not None:
            # Only a deferred stage's remaining oracle seeds are left to run.
            if not (args.resume_seeds and prior.get('pending_seeds')):
                continue
            geometry = V.Geometry.from_json(json.loads(stage_path.read_text()))
            runs, seeds = prior['oracle'], prior['pending_seeds']
        else:
            try:
                geometry = make_stage(args, seed, params)
            except ValueError as error:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / 'labels.json').write_text(json.dumps({'seed': seed, 'generator_failure': str(error)}) + '\n')
                print(json.dumps({'seed': seed, 'generator_failure': str(error)}), flush=True)
                continue
            folder.mkdir(parents=True, exist_ok=True)
            stage_path.write_text(json.dumps(geometry.to_json(), indent=1) + '\n')
            runs, seeds = [], args.oracle_seeds[:1] if args.defer_seeds else args.oracle_seeds
        for oracle_seed in seeds:
            result = oracle(stage_path, origin, folder, oracle_seed, args)
            runs.append(result)
            if result.get('completed'):
                break
        solved = [r for r in runs if r.get('completed')]
        tried = {r['seed'] for r in runs}
        pending = [] if solved else [s for s in args.oracle_seeds if s not in tried]
        labels = {'seed': seed, 'params': args.params, 'stage_sha256': hashlib.sha256(stage_path.read_bytes()).hexdigest(),
                  'features': features(geometry), 'oracle': runs,
                  'solvable': 'yes' if solved else 'unknown',
                  'difficulty': min(r['cost'] for r in solved) if solved else None,
                  # A crashed oracle run is not evidence the stage is hard.
                  'oracle_errors': sum('error' in r for r in runs),
                  'best_known': best_known(folder),
                  **({'pending_seeds': pending} if pending else {})}
        (folder / 'labels.json').write_text(json.dumps(labels, indent=1) + '\n')
        print(json.dumps({'seed': seed, 'solvable': labels['solvable'], 'difficulty': labels['difficulty'],
                          'targets': max((r.get('targets', 0) for r in runs), default=0),
                          'moving': labels['features']['moving']}), flush=True)
    return None if args.no_manifest else manifest(output)


def relabel(args):
    """The learned navigator's search as a second oracle on every unsolved
    stage of training suites; one relabel per policy hash per stage."""
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    suites, provenance = training_suites(args.suite, args.policy)
    policy = Path(args.policy).absolute()
    tag = args.tag or policy.stem
    jobs = []
    for suite, settings, origin in suites:
        search = SimpleNamespace(build_dir=args.build_dir, workers=args.workers,
                                 minutes=args.minutes if args.minutes is not None else settings['minutes'],
                                 max_program_ticks=args.max_program_ticks or settings['max_program_ticks'],
                                 search_flag=list(settings.get('search_flags', [])) + ['--policy', str(policy)])
        for labels_path in sorted(suite.glob('*/labels.json'), key=lambda p: int(p.parent.name)):
            labels = json.loads(labels_path.read_text())
            if 'generator_failure' in labels or labels['solvable'] == 'yes' or labels.get('pending_seeds'):
                continue
            if any(r['policy']['sha256'] == provenance['sha256'] for r in labels.get('relabel', [])):
                continue
            jobs.append((labels_path, origin, search))
    print(json.dumps({'tag': tag, 'policy': provenance, 'stages': len(jobs)}), flush=True)

    def run(job):
        labels_path, origin, search = job
        result = oracle(labels_path.parent / 'stage.json', origin, labels_path.parent, args.seed, search, prefix=f'relabel-{tag}')
        return labels_path, search, result

    solved = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for labels_path, search, result in pool.map(run, jobs):
            # Labels are rewritten from disk: the viewer or a build may have touched them meanwhile.
            labels = json.loads(labels_path.read_text())
            entry = {'tag': tag, 'policy': provenance, 'search_flags': search.search_flag,
                     'max_program_ticks': search.max_program_ticks, 'minutes': search.minutes, **result}
            labels.setdefault('relabel', []).append(entry)
            if result.get('completed'):
                solved += 1
                labels['solvable'], labels['solved_by'] = 'yes', tag
                labels['best_known'] = best_known(labels_path.parent)
            labels_path.write_text(json.dumps(labels, indent=1) + '\n')
            print(json.dumps({'stage': repo_path(labels_path.parent), 'completed': result.get('completed'),
                              'cost': result.get('cost'), 'targets': result.get('targets'),
                              'error': result.get('error')}), flush=True)
    for suite, _, _ in suites:
        manifest(suite)
    return {'stages': len(jobs), 'solved': solved}


def best_known(folder):
    """The fastest completed route among a stage's runs (oracle, relabel and
    improve folders alike), by the in-game timer."""
    best = None
    for report in sorted(folder.glob('*/report.json')):
        value = json.loads(report.read_text())
        timer = value.get('best_centiseconds')
        if value.get('best_tick') is None or timer is None:
            continue
        route = value.get('refined_route') or 'best.json'
        if not (report.parent / route).is_file():
            continue
        if best is None or timer < best['centiseconds']:
            best = {'centiseconds': timer, 'frames': value.get('best_frames'), 'run': report.parent.name, 'route': route}
    return best


def training_suites(suites, policy):
    """[(suite folder, suite settings, origin)] for training suites, and the
    policy's provenance when one is given."""
    out = []
    for suite in suites:
        suite = Path(suite).resolve()
        settings = json.loads((suite / 'suite.json').read_text())
        require(settings['split'] == 'training', f'{suite} is a {settings["split"]} suite: this labels training data, never judges')
        out.append((suite, settings, find_origin(settings['origin'])))
    if policy is None:
        return out, None
    policy = Path(policy).absolute()     # unresolved: local/ links into another checkout
    return out, {'path': str(policy.relative_to(ROOT)) if policy.is_relative_to(ROOT) else str(policy),
                 'sha256': L.file_sha256(policy)}


def improve(args):
    """The search for time on every solved stage of training suites: one
    improve run per tag per stage, its summary under `improve` in the labels
    and the stage's `best_known` route refreshed."""
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    suites, provenance = training_suites(args.suite, args.policy)
    tag = args.tag or (Path(args.policy).stem if args.policy else 'default')
    jobs = []
    for suite, settings, origin in suites:
        flags = list(settings.get('search_flags', [])) + list(args.search_flag) + \
            ['--shortcut-passes', str(args.shortcut_passes)] + \
            (['--policy', provenance['path'] if Path(provenance['path']).is_absolute() else str(ROOT / provenance['path'])]
             if provenance else [])
        search = SimpleNamespace(build_dir=args.build_dir, workers=args.workers,
                                 minutes=args.minutes if args.minutes is not None else settings['minutes'],
                                 max_program_ticks=args.max_program_ticks or settings['max_program_ticks'],
                                 search_flag=flags)
        for labels_path in sorted(suite.glob('*/labels.json'), key=lambda p: int(p.parent.name)):
            labels = json.loads(labels_path.read_text())
            if 'generator_failure' in labels or labels['solvable'] != 'yes':
                continue
            if any(r['tag'] == tag and r['seed'] == args.seed for r in labels.get('improve', [])):
                continue
            jobs.append((labels_path, origin, search))
    print(json.dumps({'tag': tag, 'policy': provenance, 'stages': len(jobs)}), flush=True)

    def run(job):
        labels_path, origin, search = job
        result = oracle(labels_path.parent / 'stage.json', origin, labels_path.parent, args.seed, search,
                        prefix=f'improve-{tag}', first_solution=False)
        return labels_path, search, result

    improved = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for labels_path, search, result in pool.map(run, jobs):
            labels = json.loads(labels_path.read_text())
            before = (labels.get('best_known') or {}).get('centiseconds')
            labels.setdefault('improve', []).append({'tag': tag, 'policy': provenance, 'search_flags': search.search_flag,
                                                     'max_program_ticks': search.max_program_ticks,
                                                     'minutes': search.minutes, **result})
            labels['best_known'] = best_known(labels_path.parent)
            after = (labels['best_known'] or {}).get('centiseconds')
            improved += before is not None and after is not None and after < before
            labels_path.write_text(json.dumps(labels, indent=1) + '\n')
            print(json.dumps({'stage': repo_path(labels_path.parent), 'completed': result.get('completed'),
                              'centiseconds': result.get('best_centiseconds'), 'before': before, 'best_known': after,
                              'error': result.get('error')}), flush=True)
    for suite, _, _ in suites:
        manifest(suite)
    return {'stages': len(jobs), 'improved': improved}


def manifest(output):
    settings = json.loads((output / 'suite.json').read_text())
    stages, failures = [], []
    for path in sorted(output.glob('*/labels.json'), key=lambda p: int(p.parent.name)):
        labels = json.loads(path.read_text())
        if 'generator_failure' in labels:
            failures.append(labels)
            continue
        stages.append(dict(labels, stage=repo_path(path.parent / 'stage.json')))
    value = {'schema': SCHEMA, **settings, 'split_sha256': L.split_sha256(), 'stages': stages,
             'generator_failures': failures,
             'totals': {'stages': len(stages), 'solvable': sum(s['solvable'] == 'yes' for s in stages),
                        'moving': sum(s['features']['moving'] for s in stages),
                        'moving_solvable': sum(s['features']['moving'] and s['solvable'] == 'yes' for s in stages),
                        'pending_seeds': sum(bool(s.get('pending_seeds')) for s in stages),
                        'oracle_errors': sum(bool(s.get('oracle_errors')) for s in stages)}}
    (output / 'manifest.json').write_text(json.dumps(value, indent=1) + '\n')
    print(json.dumps(value['totals']))
    return value


def emit(args):
    """A benchmark suite from manifests' solved stages, taken in seed order
    per stratum (`--take kind=count`, kind being a manifest's parameter kind,
    optionally split as kind:moving or kind:static)."""
    stages = []
    for path in args.manifest:
        value = json.loads(path.read_text())
        require(value['schema'] == SCHEMA and value['split'] == 'held_out', f'{path} is not a held-out stage suite')
        stages += [dict(s, origin=value['origin']) for s in value['stages'] if s['solvable'] == 'yes']
    items = []
    for spec in args.take:
        stratum, _, count = spec.partition('=')
        kind, _, motion = stratum.partition(':')
        pool = [s for s in stages if s['params'] == kind and
                (not motion or s['features']['moving'] == (motion == 'moving'))]
        pool.sort(key=lambda s: s['seed'])
        require(len(pool) >= int(count), f'{stratum}: only {len(pool)} solved stages for {count}')
        items += [{'name': f"{s['params']}-{s['seed']}", 'origin': s['origin'], 'stage': s['stage'],
                   'difficulty': s['difficulty'], 'features': s['features']} for s in pool[:int(count)]]
    suite = {'schema': 'btt.bench-suite.v1', 'name': args.name, 'note': args.note,
             'manifests': [repo_path(p) for p in args.manifest],
             'split_sha256': L.split_sha256(), 'seeds': args.seeds, 'max_program_ticks': args.max_program_ticks,
             'minutes': args.minutes, 'workers': args.workers, 'items': items}
    args.output.write_text(json.dumps(suite, indent=1) + '\n')
    print(json.dumps({'items': len(items), 'output': str(args.output)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build', help='generate stages and label them with the oracle')
    b.add_argument('--origin', required=True, help='origin case id whose pairing hosts the stages')
    b.add_argument('--params', choices=sorted(PARAMS), default='default')
    b.add_argument('--course', help='jitter this real course (a declared jitter source) instead of generating')
    b.add_argument('--jitter', choices=sorted(V.JITTERS), default=LATEST_JITTER,
                   help='jitter version (a seed reproduces only within one)')
    b.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    b.add_argument('--split', choices=('held_out', 'training'), required=True)
    b.add_argument('--first', type=int, required=True, help='first stage seed')
    b.add_argument('--count', type=int, required=True)
    b.add_argument('--oracle-seeds', type=lambda s: [int(x) for x in s.split(',')], default=[1, 2])
    b.add_argument('--max-program-ticks', type=int, default=3_000_000)
    b.add_argument('--minutes', type=float, default=5.0)
    b.add_argument('--workers', type=int, default=os.cpu_count() or 1)
    b.add_argument('--build-dir', type=Path, required=True)
    b.add_argument('--output', type=Path, required=True)
    b.add_argument('--defer-seeds', action='store_true',
                   help='run only the first oracle seed now; an unsolved stage keeps the rest as pending_seeds')
    b.add_argument('--resume-seeds', action='store_true',
                   help="run labelled stages' pending oracle seeds (after --defer-seeds)")
    b.add_argument('--no-manifest', action='store_true',
                   help='leave the manifest to a later `manifest` call (concurrent builds of one suite)')
    b.add_argument('--search-flag', action='append', default=[],
                   help='extra search.py flag for every oracle run (e.g. --log-branches for a training dataset)')
    r = sub.add_parser('relabel', help='run a learned navigator\'s search as a second oracle on unsolved stages')
    r.add_argument('--suite', type=Path, action='append', required=True, help='training stage-suite folder')
    r.add_argument('--policy', type=Path, required=True, help='exported navigator (search.py --policy)')
    r.add_argument('--tag', help='run folder and solved_by name (default: the policy file\'s stem)')
    r.add_argument('--build-dir', type=Path, required=True)
    r.add_argument('--seed', type=int, default=1)
    r.add_argument('--workers', type=int, default=4)
    r.add_argument('--jobs', type=int, default=4, help='searches side by side')
    r.add_argument('--max-program-ticks', type=int, help="default: the suite's")
    r.add_argument('--minutes', type=float, help="default: the suite's")
    i = sub.add_parser('improve', help='search solved stages for time, keeping each stage\'s best known route')
    i.add_argument('--suite', type=Path, action='append', required=True, help='training stage-suite folder')
    i.add_argument('--policy', type=Path, help='exported navigator to propose with (search.py --policy)')
    i.add_argument('--tag', help="run folder name (default: the policy file's stem, or 'default')")
    i.add_argument('--build-dir', type=Path, required=True)
    i.add_argument('--seed', type=int, default=1)
    i.add_argument('--workers', type=int, default=4)
    i.add_argument('--jobs', type=int, default=4, help='searches side by side')
    i.add_argument('--max-program-ticks', type=int, help="default: the suite's")
    i.add_argument('--minutes', type=float, help="default: the suite's")
    i.add_argument('--shortcut-passes', type=int, default=2, help='refinement passes after discovery')
    i.add_argument('--search-flag', action='append', default=[], help='extra search.py flag (repeatable)')
    m = sub.add_parser('manifest', help='rebuild a suite folder\'s manifest from its labels')
    m.add_argument('--output', type=Path, required=True)
    e = sub.add_parser('emit', help='write a benchmark suite from held-out manifests')
    e.add_argument('--manifest', type=Path, action='append', required=True)
    e.add_argument('--take', action='append', required=True, help='kind[:moving|:static]=count')
    e.add_argument('--name', required=True)
    e.add_argument('--note', default='')
    e.add_argument('--seeds', type=lambda s: [int(x) for x in s.split(',')], default=[11])
    e.add_argument('--max-program-ticks', type=int, default=3_000_000)
    e.add_argument('--minutes', type=float, default=5.0)
    e.add_argument('--workers', type=int, default=15)
    e.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'build':
        args.build_dir = args.build_dir.resolve()
        args.output = args.output.resolve()
        build(args)
    elif args.command in ('relabel', 'improve'):
        args.build_dir = args.build_dir.resolve()
        (relabel if args.command == 'relabel' else improve)(args)
    elif args.command == 'manifest':
        manifest(args.output.resolve())
    else:
        emit(args)


if __name__ == '__main__':
    main()
