"""Executable, versioned JSON contracts for BTT validation (stdlib only).

These validate document structure and cross-field invariants, not artifact contents
or gameplay parity. Retained normalized inputs must never be labeled raw movie input.
Unknown fields/versions reject so a newer contract cannot silently lose meaning.
"""
from __future__ import annotations

import re


class ContractError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ContractError(message)


def obj(value, keys, where):
    require(type(value) is dict and set(value) == set(keys.split()),
            f'{where}: expected fields {keys}')


def integer(value, low=0, high=0xffffffff):
    require(type(value) is int and low <= value <= high, 'invalid integer')


def string(value):
    require(type(value) is str and bool(value), 'nonempty string required')


def sequence(value):
    require(type(value) is list, 'array required')


def hex_bytes(value, size=None):
    require(type(value) is str and re.fullmatch(r'(?:[0-9a-f]{2})+', value)
            and (size is None or len(value) == size * 2), 'invalid hex bytes')


def artifact(value):
    obj(value, 'role path sha256', 'artifact')
    string(value['role'])
    string(value['path'])
    hex_bytes(value['sha256'], 32)


def artifacts(values):
    sequence(values)
    for value in values:
        artifact(value)
    require(len({v['role'] for v in values}) == len(values), 'duplicate artifact role')


def boundary(value):
    obj(value, 'coordinate tick phase', 'boundary')
    require(value['coordinate'] == 'scene_tick', 'unsupported boundary coordinate')
    integer(value['tick'])
    require(value['phase'] in ('before_scene_init', 'before_scene_tick',
                               'completed_scene_tick'), 'unsupported boundary phase')


def origin(value):
    obj(value, 'schema id kind qualification setup initialization boundary artifacts limits', 'origin')
    cold = value['schema'] == 'btt.origin.v2'
    require(cold or value['schema'] == 'btt.origin.v1', 'unsupported origin schema')
    string(value['id'])
    require(value['kind'] in ('clock_cold_boot', 'generated_cold_boot') if cold else
            value['kind'] in ('calibrated_fixture', 'clock_savestate'), 'invalid origin kind')
    obj(value['setup'], 'selection fighter stage costume port', 'setup')
    for n in value['setup'].values():
        integer(n)
    require(value['setup']['port'] <= 3, 'invalid controller port')
    obj(value['initialization'], 'seed seed_phase recipe clock', 'initialization')
    integer(value['initialization']['seed'])
    require(value['initialization']['seed_phase'] in
            ('before_scene_init', 'before_scene_tick', 'completed_scene_tick'), 'invalid seed phase')
    boundary(value['boundary'])
    artifacts(value['artifacts'])
    sequence(value['limits'])
    for limit in value['limits']:
        string(limit)
    if value['kind'] == 'calibrated_fixture':
        require(value['qualification'] == 'retained_fixture', 'invalid calibrated qualification')
        require(value['initialization']['recipe'] is None and
                value['initialization']['clock'] is None, 'calibrated fixture is not a clock recipe')
    else:
        require(value['qualification'] in ('candidate', 'qualified'), 'invalid origin qualification')
        string(value['initialization']['recipe'])
        integer(value['initialization']['clock'], 0, 2**64-1)
        roles = {v['role'] for v in value['artifacts']}
        # A generated boot (scripts/boot_movie.py) is its own recipe: no recorded
        # boot, clock profiles or memory card stand behind it.
        required = ({'movie', 'boot_recipe', 'boundary_observations', 'game', 'dolphin', 'configuration'}
                    if value['kind'] == 'generated_cold_boot' else
                    {'boot_movie', 'movie', 'provenance', 'clock_profiles', 'boundary_observations',
                     'game', 'dolphin', 'save', 'configuration'} if cold else
                    {'boot_movie', 'canonical_state', 'startup_input', 'boundary_observations',
                     'game', 'dolphin', 'save', 'configuration'})
        require(required <= roles,
                'clock origin missing required artifacts')
        if cold:
            require(value['initialization']['seed_phase'] == 'before_scene_init' and
                    value['boundary'] == {'coordinate': 'scene_tick', 'tick': 0,
                                          'phase': 'before_scene_init'},
                    'cold origin requires pre-initialization seed boundary')


def inputs(value):
    require(type(value) is dict, 'input must be an object')
    if value.get('schema') == 'btt.input.v2':
        return cold_inputs(value)
    obj(value, 'schema representation coordinate sampling records consumption', 'input')
    require(value['schema'] == 'btt.input.v1', 'unsupported input schema')
    require(value['representation'] in ('normalized_game_pad_f32', 'raw_gc_pad'),
            'unsupported input representation')
    require(value['coordinate'] in ('scene_tick', 'movie_poll'), 'unsupported input coordinate')
    require(value['sampling'] in ('changes', 'samples'), 'unsupported input sampling')
    sequence(value['records'])
    require(value['records'], 'empty input timeline')
    previous = (-1, -1)
    for row in value['records']:
        raw = value['representation'] == 'raw_gc_pad'
        obj(row, 'index port buttons ' + ('main cstick triggers analog_ab error' if raw else 'axes'), 'input row')
        integer(row['index'])
        integer(row['port'], 0, 3)
        require((row['index'], row['port']) > previous, 'nonsequential input records')
        previous = row['index'], row['port']
        integer(row['buttons'], 0, 65535)
        if raw:
            for key in ('main', 'cstick', 'triggers', 'analog_ab'):
                sequence(row[key])
                require(len(row[key]) == 2, 'raw pad pair required')
                for n in row[key]:
                    integer(n, -128 if key in ('main', 'cstick') else 0,
                            127 if key in ('main', 'cstick') else 255)
            integer(row['error'], -128, 127)
        else:
            sequence(row['axes'])
            require(len(row['axes']) == 6, 'six axes required')
            for bits in row['axes']:
                hex_bytes(bits, 4)
                require(int(bits, 16) & 0x7f800000 != 0x7f800000, 'nonfinite input axis')
    sequence(value['consumption'])
    prior = -1
    identities = {(r['index'], r['port']) for r in value['records']}
    for row in value['consumption']:
        obj(row, 'sample_index port scene_tick phase', 'consumption')
        integer(row['sample_index'])
        integer(row['port'], 0, 3)
        integer(row['scene_tick'])
        require(row['scene_tick'] >= prior, 'nonsequential consumption')
        prior = row['scene_tick']
        require((row['sample_index'], row['port']) in identities, 'consumption references missing sample')
        require(row['phase'] == 'before_scene_tick', 'unsupported consumption phase')
    if value['representation'] == 'normalized_game_pad_f32':
        require(value['coordinate'] == 'scene_tick' and not value['consumption'],
                'retained normalized input has no movie-poll mapping')
        require(all(r['index'] >= 1 for r in value['records']), 'scene input starts at tick one')
    else:
        require(value['coordinate'] == 'movie_poll' and value['sampling'] == 'samples',
                'raw input requires explicit movie-poll samples')


def cold_inputs(value):
    obj(value, 'schema representation coordinate sampling startup records consumption', 'cold input')
    require(value['schema'] == 'btt.input.v2' and value['representation'] == 'observed_sdk_pad' and
            value['coordinate'] == 'scene_tick' and value['sampling'] == 'samples', 'invalid cold input encoding')
    obj(value['startup'], 'pad_lib master copy game', 'startup controller history')
    for key in ('master', 'copy', 'game'):
        hex_bytes(value['startup'][key], 272)
    hex_bytes(value['startup']['pad_lib'], 52)
    sequence(value['records'])
    require(value['records'], 'empty input timeline')
    for index, row in enumerate(value['records'], 1):
        obj(row, 'index raw', 'SDK raw input')
        integer(row['index'], 1)
        require(row['index'] == index, 'missing/nonsequential raw input')
        hex_bytes(row['raw'], 48)
    sequence(value['consumption'])
    require(len(value['consumption']) == len(value['records']), 'incomplete consumption mapping')
    for index, row in enumerate(value['consumption'], 1):
        obj(row, 'scene_tick phase sources', 'cold consumption')
        require(row['scene_tick'] == index and type(row['scene_tick']) is int and
                row['phase'] == 'before_scene_tick', 'invalid consumption boundary')
        sequence(row['sources'])
        require(row['sources'], 'unobserved raw queue source')
        for source in row['sources']:
            obj(source, 'production_sequence movie_indices', 'raw production identity')
            integer(source['production_sequence'], 1)
            sequence(source['movie_indices'])
            require(len(source['movie_indices']) == 4, 'four observed port samples required')
            for n in source['movie_indices']:
                integer(n)
            require(len(set(source['movie_indices'])) == 4, 'duplicate movie sample identity')


def typed(value):
    obj(value, 'type value', 'typed field')
    kind, data = value['type'], value['value']
    if kind == 'bool':
        require(type(data) is bool, 'boolean required')
    elif kind in ('u32', 'i32'):
        integer(data, 0 if kind == 'u32' else -2**31,
                2**32-1 if kind == 'u32' else 2**31-1)
    elif kind in ('f32_bits', 'bytes'):
        hex_bytes(data, 4 if kind == 'f32_bits' else None)
    elif kind in ('u32_array', 'f32_bits_array'):
        sequence(data)
        for v in data:
            integer(v) if kind == 'u32_array' else hex_bytes(v, 4)
    else:
        raise ContractError(f'unknown field type: {kind}')


def trace(value):
    obj(value, 'schema origin_id phase coordinate observations', 'trace')
    require(value['schema'] == 'btt.trace.v1', 'unsupported trace schema')
    string(value['origin_id'])
    require(value['phase'] == 'completed_scene_tick' and value['coordinate'] == 'scene_tick',
            'unsupported trace boundary')
    sequence(value['observations'])
    previous = -1
    for row in value['observations']:
        obj(row, 'tick fields', 'observation')
        integer(row['tick'])
        require(row['tick'] > previous, 'duplicate/nonsequential observation')
        previous = row['tick']
        require(type(row['fields']) is dict, 'fields must be an object')
        for name, field in row['fields'].items():
            string(name)
            typed(field)


def case(value):
    require(type(value) is dict, 'case must be an object')
    cold = value.get('schema') == 'btt.case.v2'
    obj(value, 'schema id origin input artifacts requirements endpoint limits' +
        (' expected_centiseconds' if cold else ''), 'case')
    require(cold or value['schema'] == 'btt.case.v1', 'unsupported case schema')
    string(value['id'])
    origin(value['origin'])
    inputs(value['input'])
    require((value['origin']['schema'], value['input']['schema']) ==
            (('btt.origin.v2', 'btt.input.v2') if cold else ('btt.origin.v1', 'btt.input.v1')),
            'case and nested contract versions differ')
    artifacts(value['artifacts'])
    if value['origin']['kind'] == 'clock_savestate':
        require({'movie', 'recording_state'} <= {v['role'] for v in value['artifacts']},
                'recording requires movie and actual companion state')
    sequence(value['requirements'])
    require(value['requirements'], 'case needs required observations')
    for row in value['requirements']:
        obj(row, 'field type ticks', 'requirement')
        string(row['field'])
        require(row['type'] in ('u32', 'i32', 'bool', 'bytes', 'f32_bits',
                                'u32_array', 'f32_bits_array'), 'unknown requirement type')
        sequence(row['ticks'])
        require(row['ticks'], 'requirement has no ticks')
        for tick in row['ticks']:
            integer(tick, 1)
        require(row['ticks'] == sorted(set(row['ticks'])), 'invalid requirement ticks')
    require(len({r['field'] for r in value['requirements']}) == len(value['requirements']),
            'duplicate required field')
    obj(value['endpoint'], 'kind tick outcome', 'endpoint')
    if cold:
        if value['endpoint']['kind'] == 'terminal' and value['endpoint']['outcome'] == 6:
            integer(value['expected_centiseconds'], 1)
        else:
            require(value['expected_centiseconds'] is None, 'only a completion asserts a completion time')
    integer(value['endpoint']['tick'], 1)
    require(value['endpoint']['kind'] in ('bounded', 'terminal'), 'invalid endpoint')
    if value['endpoint']['kind'] == 'bounded':
        require(value['endpoint']['outcome'] is None, 'bounded endpoint cannot claim outcome')
    else:
        integer(value['endpoint']['outcome'], 1)
        outcome = next((r for r in value['requirements'] if r['field'] == 'outcome'), None)
        require(outcome is not None and value['endpoint']['tick'] in outcome['ticks'],
                'terminal outcome must be observed')
    require(all(t <= value['endpoint']['tick'] for r in value['requirements'] for t in r['ticks']),
            'requirement beyond endpoint')
    if value['input']['coordinate'] == 'scene_tick':
        require(all(r['index'] <= value['endpoint']['tick'] for r in value['input']['records']),
                'input beyond endpoint')
    sequence(value['limits'])
    for limit in value['limits']:
        string(limit)


STATUSES = ('matched_interval', 'matched_terminal', 'invalid_case', 'initialization_mismatch',
            'input_alignment_mismatch', 'gameplay_divergence', 'unsupported_native_path',
            'incomplete_reference', 'execution_failure', 'protocol_failure')


def result(value):
    obj(value, 'schema case_id status matched_prefix first_failure provenance limits', 'result')
    require(value['schema'] == 'btt.result.v1', 'unsupported result schema')
    string(value['case_id'])
    require(value['status'] in STATUSES, 'invalid result status')
    integer(value['matched_prefix'])
    artifacts(value['provenance'])
    if value['status'].startswith('matched_'):
        require(value['first_failure'] is None, 'matched result cannot contain failure')
    else:
        failure = value['first_failure']
        obj(failure, 'tick phase field expected actual detail', 'failure')
        if failure['tick'] is not None:
            integer(failure['tick'])
            require(value['matched_prefix'] < failure['tick'] or
                    value['matched_prefix'] == failure['tick'] == 0, 'failure inside matched prefix')
        for key in ('phase', 'field', 'detail'):
            string(failure[key])
        for key in ('expected', 'actual'):
            if failure[key] is not None:
                typed(failure[key])
    sequence(value['limits'])
    for limit in value['limits']:
        string(limit)


VALIDATORS = {'btt.origin.v1': origin, 'btt.input.v1': inputs,
              'btt.case.v1': case, 'btt.trace.v1': trace, 'btt.result.v1': result,
              'btt.origin.v2': origin, 'btt.input.v2': inputs, 'btt.case.v2': case}


def validate(value):
    require(type(value) is dict and type(value.get('schema')) is str and
            value['schema'] in VALIDATORS, 'unknown schema')
    VALIDATORS[value['schema']](value)
    return value
