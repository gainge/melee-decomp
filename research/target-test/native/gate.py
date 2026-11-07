#!/usr/bin/env python3
"""Behavioral gate: rebuild the native harness from the current tree and run the
retained Dolphin-capture comparisons against the fresh build.

The harness compiles src/ with host GCC, so a match-preserving cleanup can still
change native behavior. The gate replaces source hashing: behavior is checked
against frozen captures, A/B/A determinism and (in the default tier) an
ASan/UBSan build.

Everything is written under --out-root (ignored build/ by default); nothing is
written into tracked paths. Each run gets its own timestamped report directory.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import datetime
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ASSET_ROOT = ROOT / 'research/target-test/local/extracted/files'
STALE_MARKER = 'may predate the source tree'
SKIP_MARKER = 'skip:'   # a test without its fixture prints this and exits 0


def skip_reason(output):
    """The reason a passing test gave for skipping its checks, if it did."""
    return next((line.strip()[len(SKIP_MARKER):].strip() for line in output.splitlines()
                 if line.strip().startswith(SKIP_MARKER)), None)
TAIL_LINES = 40

PROBE = 'scene-start-probe'
TRANSITION = 'wait-transition-probe'
SKELETON = 'skeleton'


@dataclass(frozen=True)
class Test:
    name: str
    script: str
    # Flags record which optional arguments the script accepts.
    exe: str = PROBE
    report: bool = True
    stdout: bool = False
    rounds: bool = False
    compare: bool = False
    backend_dir: bool = False
    output_dir: bool = False
    sanitize_flag: bool = False
    quick: bool = False
    note: str = ''


TESTS = [
    Test('fighter_structure', 'test_fighter_structure.py', compare=True,
         note='setup isolation, shared assets, full-reference floors (coverage/ratchet-floors.json) and Mario fireball hit at 165'),
    Test('iteration', 'test_iteration_gate.py', compare=True, note='acknowledged DTM streaming, first failure and verified caching'),
    Test('command_decode', 'test_command_decode.py', exe='command-decode-test', quick=True,
         note='every fighter archive motion script decodes with the native decoder; skips without assets'),
    Test('article_survey', 'test_article_survey.py', exe='article-survey-test', quick=True,
         note='every fighter archive article converts with the generic converter or is reported; registered fighters must convert; skips without assets'),
    Test('host_headers', 'test_host_headers.py', quick=True,
         note='host header overrides apply, and reversed bit-field structs decode integers as on the GameCube'),
    Test('attribute_layout', 'test_attribute_layout.py', quick=True,
         note='every fighter archive attribute float word, typed by its C struct, is finite; skips without assets'),
    Test('dtm_cases', 'test_dtm_cases.py', compare=True,
         note='cold-boot intake/mapping contracts, raw 512-tick capacity and rejection checks'),
    Test('validation_cases', 'test_validation_cases.py', compare=True, quick=True,
         note='versioned contracts, retained adapters and source/build inventory'),
    Test('course_backend', 'test_integrated_course_backend.py', backend_dir=True, quick=True,
         note='cold backend vs success447/failure177 captures, bounded 176'),
    Test('course_replay', 'test_course_replay.py', rounds=True, compare=True, quick=True,
         note='CourseSession success447/failure177 vs captures, A/B/A'),
    Test('course_search', 'test_course_search.py', rounds=True, compare=True,
         note='branch search scoring, A/B/A'),
    Test('route', 'test_route.py',
         note='every qualified case as a route origin: recorded route ends as its case does, generated movies and pads round-trip; skips without cases'),
    Test('route_server', 'test_route_server.py',
         note='fork-snapshot branches print exactly what cold runs print after the snapshot tick; a native stop in a branch keeps the snapshot; kept snapshots branch as the server does; skips without cases'),
    Test('trim', 'test_trim.py',
         note="route trimming on the end of Fox's recorded route: completes sooner, cold run agrees, worker count does not change the edits; skips without cases"),
    Test('shortcuts', 'test_shortcuts.py',
         note='grounded-window Mario shortcut preserves target order, rejects failed suffixes, and cold-replays; bounded native-only regression'),
    Test('shortcut_pipeline', 'test_shortcut_pipeline.py', report=False, output_dir=True,
         note='optional discovery refinement preserves first routes and prefixes, handles completion and accounts for native failures'),
    Test('techniques', 'test_techniques.py',
         note="every fighter's hops leave the ground after its own jump squat, wavedashes land on the dodge tick, shield drops fall through platforms; skips without cases"),
    Test('navigation', 'test_navigation.py',
         note='movement options execute jumps and air dodges, motion telemetry matches frame replay, local refinement is reproducible, intermediate arrivals replay'),
    Test('sim', 'test_sim.py',
         note='simulation wrapper: deterministic tick and program steps replay by pads, forked episodes are independent, observations are well-formed, calibrated attributes order as physics does; skips without cases'),
    Test('envelopes', 'test_envelopes.py',
         note="projectile envelopes: synthetic reach seeding and covering, then Fox's measured envelope has lasers beyond strike range, its covering strike replays and breaks nothing it should not; skips without cases"),
    Test('families', 'test_families.py',
         note="advantage-weighted proposal families: direction classes, technique classes, bandit weights; a short family-weighted Fox search credits families reproducibly; skips without cases"),
    Test('mined', 'test_mined.py',
         note="mined macros: state classes, signatures, the mining rules on a synthetic log and library draws; a short logged Fox search mines a library that a second search replays reproducibly; skips without cases"),
    Test('graph', 'test_graph.py',
         note="floor goals and the floor graph: a search toward every other floor from Fox's standing state is reproducible, its landing replays onto its floor, a one-floor graph build verifies and prices its edges; skips without cases"),
    Test('geometry', 'test_geometry.py', quick=True,
         note='synthetic wall, floor, ceiling and platform guidance; no game assets needed'),
    Test('fobj', 'test_fobj.py', quick=True,
         note="joint animation key streams: every track of every course archive decodes and re-encodes to the same keys, Fox's moving target keys, synthetic float tracks sample where their points say; course archives optional"),
    Test('virtual_stage', 'test_virtual_stage.py',
         note="virtual stages: Fox's (moving targets, hazards), Pichu's (bound moving platforms), Young Link's (flippers), Zelda's and Sheik's recordings replay exactly through the trailer, generated moving, sloped and void stages (targets with no floor beneath), composed pieces and rotated stage elements load as written, a fighter runs up a 45-degree floor, and an easy moving stage is searched; skips without cases"),
    Test('stage_elements', 'test_stage_elements.py', quick=True,
         note="stage elements without the engine: box unions merge into outlines (holes too), transforms keep areas, the default alcove rebuilds Fox's line for line, and every element under random knobs, mirrors, rotations and scales validates with each edge of the kind its direction implies, and the pieces and voids presets compose valid stages whose piece records match their targets and spawn"),
    Test('landings', 'test_landings.py', quick=True,
         note="landing zones and search moves: slopes chain into flat runs as one zone, platforms and blocks are their own, positions find their zone, cells link to their stored ancestors by pad prefix and zone changes come out with their ticks; no game assets needed"),
    Test('macro', 'test_macro.py', quick=True,
         note="the macro planner: the cost model's jump budget and tiers, a small stage (platform, a ledge only the rising special reaches, a pit target, a moving one) planned through all ten targets no slower than random orders, the DP equal to the best order of a re-plan's last three targets from an airborne state, an observed move becoming an edge, a target past every reach left out and a moving target's phase windows; no game assets needed"),
    Test('reachability', 'test_reachability.py', quick=True,
         note="the optimistic reachability fill: Fox's course reachable everywhere, a thin sealed cell only through its shell and a thick one not at all, a target above the rise budget out of reach, and under 3 s a generated stage; course archives optional"),
    Test('stage_view', 'test_stage_view.py', quick=True,
         note="stage viewer: the page's offsets (Python and, under node, JavaScript) rebuild expected_lines and target positions on every frame of generated stages and animated courses, split labels, overlays, the stage_elements contract, the server's API and path guard and the self-contained export; no build needed"),
    Test('learn_harness', 'test_learn_harness.py', quick=True,
         note="learned-navigation harness without the engine: ledger statistics and censored pairing, report rows, the held-out suite emitter and split ranges, and the generator's frame, headroom, joint grouping and moving blocks"),
    Test('meso', 'test_meso.py',
         note="meso tasks on the engine: landings become tasks whose moved spawn stands the fighter on the start landing, a zone goal is reached exactly on standing on its landing, the scripted climb makes a 90-unit climb reproducibly, and an EnvBatch over the curriculum steps, resets and returns every world; skips without the qualified Fox case"),
    Test('meso_demos', 'test_meso_demos.py',
         note="meso demonstrations on the engine: ActionsV2 and ActionsV3 decoding reproduce pads exactly and name what they cannot express (v3 recovers analog airdodges, chained dodges, held specials and shield drops), an oracle move lands before its archived child, decodes and replays to the same tick and state while a held special is dropped and counted, the scripted episode is rl_meso.rollout's own, shards round-trip and held-out suites are refused; skips without the qualified Fox case or numpy"),
    Test('meso_train', 'test_meso_train.py',
         note="meso training on the engine: v2-to-v3 widening keeps v2 action probabilities in proportion, a v3 run warm-starts from v2 and exports, a v2 trainer refuses v3 checkpoints and demos, task lists derive in parallel and reload from their cache, demonstration shards load (a wrong width is refused), PPO with a value warm-up, start-world rotation and a decaying demonstration loss runs on three tiny stages and the demonstration loss falls, the checkpoint (task_kind meso) reloads, warm-starts and exports to an agreeing numpy policy, and the evaluation report holds every task's policy, script and random outcomes with per-band and oracle summaries; skips without torch, numpy or the qualified Fox case"),
    Test('rl_train', 'test_rl_train.py',
         note="the target navigator's trainer through its command line: a stage-suite folder built by the oracle search on an easy generated stage, a tiny ActionsV2 run that evaluates every iteration and exports, and an ActionsV3 run warm-started from it that widens the heads, logs the provenance, evaluates with the wide action set, saves the v3 schema and exports a policy the search loads as a v3 target navigator; skips without torch, numpy or the qualified Fox case"),
    Test('learn', 'test_learn.py',
         note="learned navigation on the engine: archive-tree pads replay to their logged states, a critic-guided, a policy-proposing and a meso-proposing search (rollouts toward the macro planner's next landing, rows tagged meso) are each reproducible for their seed, a checkpoint of another task kind or action set is refused, ActionsV2 hold and release edges, fixed-seed episodes step identically and replay cold; skips without cases or numpy"),
    Test('item_effects', 'test_item_effects.py', compare=True,
         note='Mario cape retirement cancels pending effects without changing RNG; exact search reproducers and cross-build replay'),
    Test('ground_death', 'test_ground_death.py', compare=True,
         note='original positional bottom death while grounded on moving floors; search reproducers and cross-build replay'),
    Test('item_death', 'test_item_death.py', compare=True,
         note='original death cleanup releases a held item (Peach turnip on Ganondorf\'s course); search reproducer and cross-build replay'),
    Test('bg_flash', 'test_bg_flash.py', compare=True,
         note='subaction background flash is display-only and answered with nothing; Fox smash search reproducer and cross-build replay'),
    Test('self_bomb_death', 'test_self_bomb_death.py', compare=True,
         note='deaths holding a pulled bomb and after a self-inflicted bomb hit take the original release, bonus and HUD paths; Young Link search reproducers and cross-build replay'),
    Test('article_hit', 'test_article_hit.py', compare=True,
         note='a fighter striking its own article (Link detonating a bomb by hand) is observed as a fighter-to-item collision; search reproducer and cross-build replay'),
    Test('search', 'test_search.py',
         note="archive search from Fox's recorded route: reproducible for its seed, archived routes replay to their states, the best route's cold run completes as reported; skips without cases"),
    Test('puzzles', 'test_puzzles.py',
         note="navigation puzzles cut from Fox's recording: a prefixed, goal-bound search is reproducible with and without the pools and its solving route replays; skips without cases"),
    Test('target_search', 'test_target_search.py', rounds=True, compare=True, quick=True,
         note='B90 vs no-B target search, tick 150'),
    Test('replay', 'test_replay.py', rounds=True, compare=True,
         note='input-prefix replay through 140'),
    Test('route447', 'test_integrated_route447.py', stdout=True, quick=True,
         note='full route through completion vs four references'),
    Test('route399', 'test_integrated_route399.py', stdout=True),
    Test('route315', 'test_integrated_route315.py', stdout=True),
    Test('route214', 'test_integrated_route214.py', stdout=True),
    Test('route188', 'test_integrated_route188.py', stdout=True),
    Test('failure', 'test_integrated_failure.py', stdout=True, quick=True,
         note='bottom death 176, course failure terminal 177'),
    Test('fighter_hit', 'test_integrated_fighter_hit.py', stdout=True),
    Test('fighter_hit171', 'test_integrated_fighter_hit171.py', stdout=True, quick=True,
         note='attack loops, hits, L-cancel through 171'),
    Test('target', 'test_integrated_target.py', stdout=True, quick=True,
         note='first projectile target hit through 150'),
    Test('input', 'test_integrated_input.py'),
    Test('tick', 'test_integrated_tick.py'),
    Test('landing', 'test_integrated_landing.py'),
    Test('intro', 'test_integrated_intro.py'),
    Test('integrated', 'test_integrated.py'),
    Test('platform_numeric', 'test_platform_numeric.py', quick=True),
    Test('ground_numeric', 'test_ground_numeric.py', report=False, sanitize_flag=True,
         quick=True, note='own SDK normalize probe plus 106-tick course route floor normals'),
    Test('quat_numeric', 'test_quat_numeric.py', report=False, sanitize_flag=True,
         quick=True, note='own SDK PSMTXQuat probe vs Dolphin quaternion joint matrices (skeleton capture)'),
    Test('numeric_audit', 'test_numeric_audit.py', quick=True,
         note='original fused/sqrt/trig numerics per compiled function vs coverage/numeric-allowlist.json'),
    Test('course', 'test_course.py'),
    Test('scene', 'test_scene.py'),
    Test('neutral', 'test_neutral.py', exe=TRANSITION),
    Test('transition', 'test_transition.py', exe=TRANSITION, report=False),
    Test('fighter', 'test_fighter.py', exe=SKELETON, report=False, note='component'),
    Test('skeleton', 'test_skeleton.py', exe=SKELETON, report=False, note='component'),
    Test('wait', 'test_wait.py', exe=SKELETON, report=False, note='component'),
]
BY_NAME = {t.name: t for t in TESTS}


def command(test, build, reports, variant, quick, other_build):
    cmd = [sys.executable, '-B', str(HERE / test.script),
           '--executable', str(build / test.exe), '--asset-root', str(ASSET_ROOT)]
    base = reports / f'{variant}-{test.name}'
    if test.report:
        cmd += ['--report', str(base.with_suffix('.json'))]
    if test.stdout:
        cmd += ['--stdout', str(base.with_suffix('.stdout'))]
    if test.backend_dir:
        cmd += ['--stdout-dir', str(base) + '-raw']
    if test.output_dir:
        cmd += ['--output-dir', str(base)]
    if test.rounds:
        cmd += ['--rounds', '1' if quick else '3']
    if test.compare and other_build is not None:
        cmd += ['--compare-executable', str(other_build / test.exe)]
    if test.sanitize_flag and variant == 'sanitize':
        cmd += ['--sanitize']
    return cmd


def run_test(test, cmd, log_path, env):
    start = time.monotonic()
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    elapsed = time.monotonic() - start
    output = proc.stdout + proc.stderr
    log_path.write_text(output)
    return proc.returncode, elapsed, output


def build(out, sanitize, cc):
    cmd = [sys.executable, '-B', str(HERE / 'build_skeleton.py'), '--out', str(out), '--cc', cc]
    if sanitize:
        cmd.append('--sanitize')
    start = time.monotonic()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return proc.returncode, time.monotonic() - start, proc.stdout + proc.stderr


def tail(text):
    return '\n'.join('      ' + line for line in text.rstrip().splitlines()[-TAIL_LINES:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quick', action='store_true',
                        help='optimized build only, reduced test set and rounds')
    parser.add_argument('--list', action='store_true', help='list tests and exit')
    parser.add_argument('--only', nargs='+', metavar='NAME', help='run only these tests')
    parser.add_argument('--skip-build', action='store_true',
                        help='reuse --build-dir (optimized) and its "-sanitize" sibling')
    parser.add_argument('--build-dir', type=Path,
                        help='optimized build directory to reuse with --skip-build; '
                             'a sibling <dir>-sanitize is used for the sanitized tier when present')
    parser.add_argument('--out-root', type=Path, default=ROOT / 'build',
                        help='builds go to <out-root>/native-gate[-sanitize]; '
                             'reports to <out-root>/native-gate-runs/<timestamp>/')
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 1,
                        help='parallel tests (default: cpu count)')
    parser.add_argument('--no-sanitize', action='store_true', help='skip the sanitized tier')
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()

    if args.list:
        for t in TESTS:
            print(f'{t.name:18s} {"quick " if t.quick else "      "}{t.script}  {t.note}')
        return 0
    names = args.only or [t.name for t in TESTS if t.quick or not args.quick]
    unknown = [n for n in names if n not in BY_NAME]
    if unknown:
        parser.error(f'unknown test(s): {", ".join(unknown)} (see --list)')
    tests = [BY_NAME[n] for n in names]
    if not ASSET_ROOT.is_dir():
        parser.error(f'asset root missing: {ASSET_ROOT}')
    if args.skip_build and not args.build_dir:
        parser.error('--skip-build requires --build-dir')

    out_root = args.out_root.resolve()
    opt_dir = (args.build_dir.resolve() if args.skip_build else out_root / 'native-gate')
    san_dir = opt_dir.with_name(opt_dir.name + '-sanitize')
    use_san = not args.quick and not args.no_sanitize
    if args.skip_build and use_san and not san_dir.is_dir():
        print(f'note: {san_dir} absent; sanitized tier skipped')
        use_san = False
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    reports = out_root / 'native-gate-runs' / stamp
    reports.mkdir(parents=True)

    failures = []
    build_times = {}
    if not args.skip_build:
        jobs = [('optimized', opt_dir, False)] + ([('sanitize', san_dir, True)] if use_san else [])
        print(f'building {", ".join(j[0] for j in jobs)} from current tree ...', flush=True)
        with ThreadPoolExecutor(len(jobs)) as pool:
            futures = {pool.submit(build, d, s, args.cc): (n, d) for n, d, s in jobs}
            for future in as_completed(futures):
                name, directory = futures[future]
                code, elapsed, output = future.result()
                build_times[name] = elapsed
                (reports / f'build-{name}.log').write_text(output)
                status = 'ok' if code == 0 else 'FAIL'
                print(f'  build {name:10s} {status}  {elapsed:6.1f}s  {directory}')
                if code:
                    failures.append(f'build {name}')
                    print(tail(output))
        if failures:
            print(f'\nGATE FAIL: {", ".join(failures)}')
            return 1

    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0',
               UBSAN_OPTIONS='print_stacktrace=1')
    variants = [('optimized', opt_dir, san_dir if use_san else None)]
    if use_san:
        variants.append(('sanitize', san_dir, None))
    work = []
    for variant, directory, other in variants:
        for t in tests:
            tag = 'opt' if variant == 'optimized' else 'sanitize'
            # The optimized run already executes a compare test on the sanitized
            # build and checks the two builds agree; its other checks do not
            # depend on the executable.
            if tag == 'sanitize' and t.compare:
                continue
            work.append((t, tag, command(t, directory, reports, tag, args.quick, other)))

    print(f'running {len(work)} test runs, {args.jobs} parallel; reports: {reports}', flush=True)
    results = []
    wall = time.monotonic()
    with ThreadPoolExecutor(args.jobs) as pool:
        futures = {pool.submit(run_test, t, cmd, reports / f'{tag}-{t.name}.log', env): (t, tag)
                   for t, tag, cmd in work}
        for future in as_completed(futures):
            t, tag = futures[future]
            code, elapsed, output = future.result()
            results.append((t, tag, code, elapsed, output))
            reason = skip_reason(output) if code == 0 else None
            status = 'FAIL' if code else 'SKIP' if reason else 'PASS'
            print(f'  {status}  {tag:8s} {t.name:18s} {elapsed:6.1f}s' + (f'  ({reason})' if reason else ''),
                  flush=True)
            if code:
                failures.append(f'{tag}:{t.name}')
                print(tail(output), flush=True)
    wall = time.monotonic() - wall

    stale = sorted({f'{tag}:{t.name}' for t, tag, _, _, out in results if STALE_MARKER in out})
    if stale:
        print(f'note: stale-source RuntimeWarning emitted by {", ".join(stale)}; '
              'the executable may predate the tree (rebuild)')
    skipped = sorted(f'{tag}:{t.name}' for t, tag, code, _, out in results if code == 0 and skip_reason(out))
    passed = len(results) - len([r for r in results if r[2]]) - len(skipped)
    print(f'\nbuild: ' + (', '.join(f'{k} {v:.1f}s' for k, v in build_times.items()) or 'skipped')
          + f'; tests: {wall:.1f}s wall; {passed}/{len(results)} passed, {len(skipped)} skipped')
    if failures:
        print(f'GATE FAIL: {", ".join(sorted(failures))}')
        return 1
    # Skips are not failures (a fixture may be absent on this host), but a pass
    # must not hide them.
    print('GATE PASS' + (f' with {len(skipped)} skipped: {", ".join(skipped)}' if skipped else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
