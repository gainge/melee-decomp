#!/usr/bin/env python3
"""Build and solve bounded random-CSS cold-boot movies for pinned Dolphin."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import struct

from make_input_movie import make_movie

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'research/target-test/local/css-dtm/mario_random_css.dtm'
MOD = 1 << 32
RTC_OFFSET = 129
TICKS_PER_SECOND = 40500000
GECKO = '041BFA20 3860000F'
SLUGS = ['dr-mario', 'mario', 'luigi', 'bowser', 'peach', 'yoshi',
         'donkey-kong', 'captain-falcon', 'ganondorf', 'falco', 'fox', 'ness',
         'ice-climbers', 'kirby', 'samus', 'zelda', 'link', 'young-link',
         'pichu', 'pikachu', 'jigglypuff', 'mewtwo', 'game-and-watch', 'marth', 'roy']


def sha(data):
    return hashlib.sha256(data).hexdigest()


def number(value):
    if isinstance(value, str):
        value = int(value, 16)
    else:
        value = int(value)
    if not 0 <= value < MOD:
        raise ValueError('RNG seeds must be unsigned 32-bit values')
    return value


def advance(seed):
    return (seed * 214013 + 2531011) % MOD


def selected_icon(seed_before):
    return 25 * (advance(seed_before) >> 16) // 65536


def template_hash(movie):
    copy = bytearray(movie)
    copy[RTC_OFFSET:RTC_OFFSET + 8] = bytes(8)
    return sha(copy)


def validate_movie(movie, source=False):
    if len(movie) < 256 or (len(movie) - 256) % 8:
        raise ValueError('DTM must have a complete header and eight-byte records')
    if movie[:10] != b'DTM\x1aGALE01' or movie[10] or movie[12]:
        raise ValueError('Cold-boot GameCube GALE01 DTM required')
    if movie[11] != (15 if source else 1):
        raise ValueError('Expected source four-controller or generated one-controller mask')
    if struct.unpack_from('<Q', movie, 21)[0] != (len(movie) - 256) // 8:
        raise ValueError('DTM input count does not match payload')
    if not source and movie[137]:
        raise ValueError('Generated movies must use external pinned runtime configuration')


def record(button=0, y=128):
    return struct.pack('<H6B', 0x4000 | button, 0, 0, 128, y, 128, 128)


def baseline(source, startup=1200, up=40, settle=120, a=6,
             start_delay=120, start=12, records=10000):
    validate_movie(source, source=True)
    # Source includes origin samples and unrelated controllers. Recognize its
    # semantic P1 up and final A; reconstruct the sequence using pinned encoding.
    decoded = list(struct.iter_unpack('<H6B', source[256:]))
    if not any(r[4] >= 240 for r in decoded) or not any(r[0] & 2 for r in decoded):
        raise ValueError('Source lacks the expected up movement and A selection')
    lengths = [startup, up, settle, a, start_delay, start]
    if min(lengths) < 0 or up == 0 or a == 0 or start == 0:
        raise ValueError('Timing must be nonnegative with nonzero up, A and Start')
    if sum(lengths) >= records:
        raise ValueError('Timing must leave a neutral movie tail')
    header = bytearray(make_movie(records)[:256])
    header[RTC_OFFSET:RTC_OFFSET + 8] = source[RTC_OFFSET:RTC_OFFSET + 8]
    payload = (record() * startup + record(y=248) * up + record() * settle
               + record(2) * a + record() * start_delay + record(1) * start
               + record() * (records - sum(lengths)))
    movie = bytes(header) + payload
    validate_movie(movie)
    return movie, {'startup_polls': startup, 'up_polls': up, 'settle_polls': settle,
                   'a_polls': a, 'start_delay_polls': start_delay,
                   'start_polls': start, 'input_records': records,
                   'selection_poll': startup + up + settle,
                   'start_poll': startup + up + settle + a + start_delay}


def source_mappings():
    css = ROOT / 'src/melee/mn/mncharsel.c'
    forward = ROOT / 'src/melee/ft/forward.h'
    player = ROOT / 'src/melee/pl/player.c'
    gm = ROOT / 'src/melee/gm/gm_1601.c'
    ground = ROOT / 'src/melee/gr/stage.c'
    gr_forward = ROOT / 'src/melee/gr/forward.h'
    enums = forward.read_text()
    ck = {name: int(code, 16) for code, name in re.findall(
        r'/\* ([0-9A-F]{2}) \*/ (CKind_\w+)', enums)}
    ft = {name: int(code, 16) for code, name in re.findall(
        r'/\* ([0-9A-F]{2}) \*/ (Ft_Kind_\w+)', enums)}
    icons = css.read_text().split('static CSSIcon icons[25 + 1] = {', 1)[1].split('\n};', 1)[0]
    kinds = re.findall(r'ICONHUD_\w+,\s*(CKind_\w+)', icons)
    fighters = dict(re.findall(r'/\* (CKind_\w+)\s*\*/\s*\{ (Ft_Kind_\w+)', player.read_text()))
    table = gm.read_text().split('} lbl_803D5168[] = {', 1)[1].split('\n};', 1)[0]
    stages = {}
    for stage, kind in re.findall(r'\{ (0x[0-9A-Fa-f]+), (0x[0-9A-Fa-f]+) \}', table):
        stages.setdefault(int(kind, 16), int(stage, 16))
    gr_kinds = {name: int(code, 16) for code, name in re.findall(
        r'/\* 0x([0-9A-F]{2}) \*/ (Gr_Kind_\w+)', gr_forward.read_text())}
    stage_table = ground.read_text().split('struct StageIdMapEntry stage_id_map[] = {', 1)[1].split('\n};', 1)[0]
    stage_ids = re.findall(r'\{ (Gr_Kind_\w+),', stage_table)
    if len(kinds) != 25:
        raise ValueError('Expected 25 source CSS icons')
    mapped = [dict(name=slug, icon_index=i, ckind=ck[k], ftkind=ft[fighters[k]],
                   external_stage=stages[ck[k]], stage=gr_kinds[stage_ids[stages[ck[k]]]])
              for i, (slug, k) in enumerate(zip(SLUGS, kinds))]
    return mapped, {str(p.relative_to(ROOT)): sha(p.read_bytes())
                    for p in (css, forward, player, gm, ground, gr_forward)}


def draw_count(initial, before, limit=1000000):
    seed = initial
    for count in range(limit + 1):
        if seed == before:
            return count
        seed = advance(seed)
    raise ValueError('No matching RNG draw count within one million draws; inspect seed capture')


def fixture_binding(result):
    keys = ('executable_sha256', 'save_sha256', 'gecko_config_sha256', 'runtime_config_sha256')
    binding = {k: result['fixture_identity'][k] for k in keys}
    if not all(re.fullmatch(r'[0-9a-f]{64}', binding[k]) for k in keys):
        raise ValueError('Fixture hashes must be SHA-256 values')
    return binding


def solve(result, movie, recipe):
    validate_movie(movie)
    if result['status'] != 'random_css_startup_observed':
        raise ValueError('Successful random CSS course startup capture required')
    if result['movie_sha256'] != sha(movie) or result['template_sha256'] != template_hash(movie):
        raise ValueError('Captured movie or template identity differs')
    if recipe['movie_sha256'] != sha(movie):
        raise ValueError('Baseline recipe identity differs')
    if result.get('source_sha256', recipe['source_sha256']) != recipe['source_sha256']:
        raise ValueError('Captured source identity differs from baseline recipe')
    time = struct.unpack_from('<Q', movie, RTC_OFFSET)[0]
    if result['recording_start_time'] != time:
        raise ValueError('Captured RTC differs from movie')
    selection = result['random_selection']
    if len(selection['icon_states']) != 25 or any(state < 2 for state in selection['icon_states']):
        raise ValueError('All 25 CSS icons must be unlocked for random hot-zone selection')
    initial, before = number(result['rng_initial']), number(selection['rng_before'])
    count = draw_count(initial, before)
    index = selected_icon(before)
    if index != selection['icon_index']:
        raise ValueError('Observed character draw differs from the LCG prediction')
    if 'rng_after_character' in selection and number(selection['rng_after_character']) != advance(before):
        raise ValueError('Character selection consumed an unexpected RNG draw')
    mappings = source_mappings()[0]
    if any(result['gameplay'][k] != mappings[index][k] for k in ('ftkind', 'stage')):
        raise ValueError('First gameplay identity differs from selected character/course')
    binding = fixture_binding(result)
    step = pow(214013, count, MOD) * TICKS_PER_SECOND % MOD
    profiles = {}
    for offset in range(86400):
        candidate_before = (before + step * offset) % MOD
        chosen = selected_icon(candidate_before)
        mapping = mappings[chosen]
        if mapping['name'] not in profiles:
            profiles[mapping['name']] = dict(mapping, recording_start_time=time + offset,
                rng_initial=(initial + TICKS_PER_SECOND * offset) % MOD,
                rng_before=candidate_before, status='predicted')
        if len(profiles) == 25:
            break
    if len(profiles) != 25:
        raise ValueError('One-day timestamp search did not cover all 25 icons')
    return {'schema_version': 1, 'status': 'predicted_requires_clock_sensitivity_validation',
            'source_sha256': recipe['source_sha256'], 'template_sha256': template_hash(movie),
            'baseline_movie_sha256': sha(movie), 'fixture_identity': binding,
            'provenance': {'runtime_config_sha256': binding['runtime_config_sha256']},
            'calibration': {'recording_start_time': time, 'rng_initial': initial,
                            'rng_before': before, 'rng_draw_count': count,
                            'clock_step': step, 'search_seconds': offset + 1},
            'profiles': profiles,
            'limitations': ['Constant startup tick offset and draw count require changed-RTC observation.',
                           'Unexecuted profiles are predictions.',
                           'Sheik requires Zelda plus held A at spawn; not a clock-only profile.']}


def write_movie(path, movie, recipe):
    sidecar = path.with_suffix('.json')
    if path.exists() or sidecar.exists():
        raise ValueError('Preserve existing movies and recipes; choose a new output')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(movie)
    sidecar.write_text(json.dumps(recipe, indent=2) + '\n')


def resolve_movie_path(path):
    path = Path(path)
    resolved = path if path.is_absolute() else ROOT / path
    # The capture cleanup moved retained evidence without rewriting its manifests.
    legacy = ROOT / 'research/target-test/local/gdb-r21'
    if not resolved.exists() and resolved.is_relative_to(legacy):
        resolved = ROOT / 'research/target-test/local/captures' / resolved.relative_to(legacy)
    return resolved


def portable_movie_path(path):
    path = path.resolve()
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def verify(manifest, results):
    verified = copy.deepcopy(manifest)
    mappings = source_mappings()[0]
    calibration = manifest['calibration']
    observations = list(verified.get('observations', []))
    for result in results:
        if result['status'] != 'random_css_startup_observed':
            raise ValueError('Successful startup observation required')
        if result.get('runtime_closed') is not True or result.get('stable_installation_unchanged') is not True:
            raise ValueError('Owned runtime must be closed and stable installation unchanged')
        if result['template_sha256'] != manifest['template_sha256']:
            raise ValueError('Observed movie template differs from calibrated profile')
        if fixture_binding(result) != manifest['fixture_identity']:
            raise ValueError('Observed startup fixture differs from calibrated profile')
        if result['source_sha256'] != manifest['source_sha256']:
            raise ValueError('Observed source movie differs from calibrated profile')
        selection = result['random_selection']
        if len(selection['icon_states']) != 25 or any(state < 2 for state in selection['icon_states']):
            raise ValueError('Observed random selection requires all 25 icons unlocked')
        delta = result['recording_start_time'] - calibration['recording_start_time']
        initial = (calibration['rng_initial'] + TICKS_PER_SECOND * delta) % MOD
        before = (calibration['rng_before'] + calibration['clock_step'] * delta) % MOD
        if number(result['rng_initial']) != initial or number(selection['rng_before']) != before:
            raise ValueError('Changed-RTC startup seed differs from calibrated clock prediction')
        icon = selected_icon(before)
        if selection['icon_index'] != icon:
            raise ValueError('Observed random character differs from calibrated prediction')
        mapping = mappings[icon]
        if any(result['gameplay'][k] != mapping[k] for k in ('ckind', 'ftkind', 'stage')):
            raise ValueError('Observed first-tick fighter/course differs from prediction')
        if number(selection['rng_after_character']) != advance(before):
            raise ValueError('Character selection consumed an unexpected RNG draw')
        if 'ckind' in selection and selection['ckind'] != mapping['ckind']:
            raise ValueError('Observed CSS character kind differs from decomp mapping')
        if 'ckind_table' in selection and selection['ckind_table'] != [m['ckind'] for m in mappings]:
            raise ValueError('Observed CSS character table differs from decomp mapping')
        profile = verified['profiles'][mapping['name']]
        if result['recording_start_time'] == profile['recording_start_time']:
            profile['status'] = 'dolphin_observed'
        observation = {'recording_start_time': result['recording_start_time'],
                       'name': mapping['name'], 'icon_index': icon,
                       'rng_initial': initial, 'rng_before': before,
                       'ckind': mapping['ckind'], 'ftkind': mapping['ftkind'], 'stage': mapping['stage'],
                       'movie_sha256': result['movie_sha256'],
                       'trial_result_sha256': result.get('_result_sha256'),
                       'trial_result_path': result.get('_result_path'),
                       'runtime_closed': True, 'stable_installation_unchanged': True}
        if observation not in observations:
            observations.append(observation)
    verified['observations'] = observations
    verified['status'] = ('clock_sensitivity_validated' if any(
        o['recording_start_time'] != calibration['recording_start_time'] for o in observations)
        else 'baseline_observed')
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    base = sub.add_parser('baseline')
    base.add_argument('--source', type=Path, default=SOURCE)
    base.add_argument('--output', type=Path, required=True)
    for name, default in [('startup', 1200), ('up', 40), ('settle', 120), ('a', 6),
                          ('start-delay', 120), ('start', 12)]:
        base.add_argument('--' + name + '-polls', type=int, default=default)
    base.add_argument('--records', type=int, default=10000)
    solver = sub.add_parser('solve')
    solver.add_argument('--trial', type=Path, required=True)
    solver.add_argument('--output', type=Path, required=True)
    gen = sub.add_parser('generate')
    gen.add_argument('--profiles', type=Path, required=True)
    gen.add_argument('--character', choices=SLUGS, required=True)
    gen.add_argument('--output', type=Path, required=True)
    check = sub.add_parser('verify')
    check.add_argument('--profiles', type=Path, required=True)
    check.add_argument('--trial', type=Path, nargs='+', required=True)
    check.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'baseline':
            source = args.source.read_bytes()
            movie, timing = baseline(source, args.startup_polls, args.up_polls,
                                     args.settle_polls, args.a_polls, args.start_delay_polls,
                                     args.start_polls, args.records)
            recipe = {'schema_version': 1, 'status': 'candidate_requires_runtime_validation',
                      'movie_sha256': sha(movie), 'source_sha256': sha(source),
                      'recording_start_time': struct.unpack_from('<Q', movie, RTC_OFFSET)[0],
                      'template_sha256': template_hash(movie), 'expected': None,
                      'fixture_identity': None, 'timing': timing,
                      'semantic_source': 'P1 upward movement, release, A; pinned reconstruction with appended Start'}
            write_movie(args.output, movie, recipe)
        elif args.command == 'solve':
            if args.output.exists():
                raise ValueError('Preserve existing profile manifests')
            result_path = args.trial / 'result.json' if args.trial.is_dir() else args.trial
            result = json.loads(result_path.read_text())
            path = Path(result['movie_path'])
            if not path.is_absolute():
                path = ROOT / path
            recipe = json.loads(path.with_suffix('.json').read_text())
            manifest = solve(result, path.read_bytes(), recipe)
            manifest['baseline_movie_path'] = portable_movie_path(path)
            manifest['provenance']['trial_result_sha256'] = sha(result_path.read_bytes())
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(manifest, indent=2) + '\n')
        elif args.command == 'verify':
            if args.output.exists():
                raise ValueError('Preserve existing profile manifests')
            manifest = json.loads(args.profiles.read_text())
            results = []
            for trial in args.trial:
                result_path = trial / 'result.json' if trial.is_dir() else trial
                result = json.loads(result_path.read_text())
                result['_result_sha256'] = sha(result_path.read_bytes())
                result['_result_path'] = portable_movie_path(result_path)
                results.append(result)
            verified = verify(manifest, results)
            verified.setdefault('provenance', {})['parent_profiles_sha256'] = sha(args.profiles.read_bytes())
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(verified, indent=2) + '\n')
        else:
            manifest = json.loads(args.profiles.read_text())
            movie = bytearray(resolve_movie_path(manifest['baseline_movie_path']).read_bytes())
            if sha(movie) != manifest['baseline_movie_sha256']:
                raise ValueError('Baseline movie changed after calibration')
            expected = manifest['profiles'][args.character]
            struct.pack_into('<Q', movie, RTC_OFFSET, expected['recording_start_time'])
            if template_hash(movie) != manifest['template_sha256']:
                raise ValueError('Profile changes must affect only the RTC field')
            recipe = {'schema_version': 1, 'status': 'predicted_requires_runtime_validation',
                      'movie_sha256': sha(movie), 'source_sha256': manifest['source_sha256'],
                      'recording_start_time': expected['recording_start_time'],
                      'template_sha256': manifest['template_sha256'], 'expected': expected,
                      'fixture_identity': manifest['fixture_identity'],
                      'profiles_sha256': sha(args.profiles.read_bytes())}
            write_movie(args.output, movie, recipe)
        print(json.dumps({'output': str(args.output), 'command': args.command}))
    except (ValueError, KeyError, OSError, struct.error) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
