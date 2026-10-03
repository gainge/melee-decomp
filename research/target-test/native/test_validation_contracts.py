"""Asset-free contract, coverage and comparator rejection tests."""
from copy import deepcopy
import unittest

from validation_contracts import ContractError, validate
from validation_compare import compare
from inventory_pichu import command_table, motion_rows


def documents():
    origin = {'schema': 'btt.origin.v1', 'id': 'synthetic-test', 'kind': 'calibrated_fixture',
              'qualification': 'retained_fixture', 'setup': dict(selection=24, fighter=23, stage=56, costume=0, port=0),
              'initialization': dict(seed=1, seed_phase='before_scene_init', recipe=None, clock=None),
              'boundary': dict(coordinate='scene_tick', tick=0, phase='before_scene_init'),
              'artifacts': [], 'limits': ['Synthetic unit fixture; no game evidence.']}
    inputs = dict(schema='btt.input.v1', representation='normalized_game_pad_f32', coordinate='scene_tick',
                  sampling='changes', consumption=[], records=[dict(index=1, port=0, buttons=0, axes=['00000000']*6)])
    case = dict(schema='btt.case.v1', id='synthetic', origin=origin, input=inputs, artifacts=[],
                requirements=[dict(field='x', type='f32_bits', ticks=[1, 2]),
                              dict(field='outcome', type='u32', ticks=[1, 2])],
                endpoint=dict(kind='terminal', tick=2, outcome=6), limits=origin['limits'])
    trace = dict(schema='btt.trace.v1', origin_id=origin['id'], coordinate='scene_tick',
                 phase='completed_scene_tick', observations=[
                     dict(tick=t, fields=dict(x=dict(type='f32_bits', value='00000000'),
                                             outcome=dict(type='u32', value=6 if t == 2 else 0)))
                     for t in (1, 2)])
    return case, trace, deepcopy(trace)


class Contracts(unittest.TestCase):
    def test_terminal_and_bounded(self):
        case, ref, native = documents()
        self.assertEqual(compare(case, ref, native)['status'], 'matched_terminal')
        case['endpoint'] = dict(kind='bounded', tick=2, outcome=None)
        self.assertEqual(compare(case, ref, native)['status'], 'matched_interval')

    def test_exact_float_sign_and_earliest(self):
        case, ref, native = documents()
        native['observations'][0]['fields']['x']['value'] = '80000000'
        native['observations'][1]['fields']['outcome']['value'] = 4
        result = compare(case, ref, native)
        self.assertEqual(result['status'], 'gameplay_divergence')
        self.assertEqual(result['first_failure']['tick'], 1)
        self.assertEqual(result['matched_prefix'], 0)

    def test_missing_reference_not_pass(self):
        case, ref, native = documents()
        del ref['observations'][1]['fields']['x']
        self.assertEqual(compare(case, ref, native)['status'], 'incomplete_reference')

    def test_missing_native_not_pass(self):
        case, ref, native = documents()
        native['observations'].pop()
        result = compare(case, ref, native)
        self.assertEqual(result['status'], 'protocol_failure')
        self.assertEqual(result['matched_prefix'], 1)

    def test_wrong_origin(self):
        case, ref, native = documents()
        native['origin_id'] = 'other'
        self.assertEqual(compare(case, ref, native)['status'], 'initialization_mismatch')

    def test_endpoint_must_be_observed_and_consistent(self):
        case, ref, native = documents()
        ref['observations'][1]['fields']['outcome']['value'] = 0
        self.assertEqual(compare(case, ref, native)['status'], 'incomplete_reference')
        case['requirements'].pop()
        with self.assertRaises(ContractError):
            validate(case)

    def test_after_terminal_is_error(self):
        case, ref, native = documents()
        row = deepcopy(native['observations'][-1]); row['tick'] = 3
        native['observations'].append(row)
        self.assertEqual(compare(case, ref, native)['status'], 'protocol_failure')

    def test_boolean_integer_and_unknown_version(self):
        case, ref, native = documents()
        case['origin']['initialization']['seed'] = True
        with self.assertRaises(ContractError):
            validate(case)
        ref['schema'] = 'btt.trace.v2'
        with self.assertRaises(ContractError):
            validate(ref)
        ref['schema'] = []
        with self.assertRaises(ContractError):
            validate(ref)

    def test_duplicate_tick_and_extra_field(self):
        case, ref, native = documents()
        ref['observations'][1]['tick'] = 1
        with self.assertRaises(ContractError):
            validate(ref)
        case['unexpected'] = 1
        with self.assertRaises(ContractError):
            validate(case)

    def test_clock_origin_requires_actual_state(self):
        case, _, _ = documents()
        origin = case['origin']
        origin.update(kind='clock_savestate', qualification='candidate')
        origin['initialization'].update(recipe='clock-profile-test', clock=123)
        with self.assertRaises(ContractError):
            validate(origin)
        origin['artifacts'] = [dict(role=r, path=f'test/{r}', sha256='00'*32) for r in
            ('boot_movie', 'canonical_state', 'startup_input', 'boundary_observations',
             'game', 'dolphin', 'save', 'configuration')]
        validate(origin)
        with self.assertRaises(ContractError):
            validate(case)
        case['artifacts'] = [dict(role=r, path=f'test/{r}', sha256='00'*32)
                             for r in ('movie', 'recording_state')]
        validate(case)  # Structural validity is not origin qualification.

    def test_raw_samples_and_consumption(self):
        case, _, _ = documents()
        inputs = case['input']
        inputs.update(representation='raw_gc_pad', coordinate='movie_poll', sampling='samples',
                      records=[dict(index=5, port=0, buttons=0, main=[-128, 127], cstick=[0, 0],
                                    triggers=[0, 255], analog_ab=[0, 0], error=0)],
                      consumption=[dict(sample_index=5, port=0, scene_tick=1, phase='before_scene_tick')])
        validate(inputs)
        inputs['consumption'][0]['sample_index'] = 6
        with self.assertRaises(ContractError):
            validate(inputs)

    def test_legacy_cannot_claim_poll_mapping(self):
        case, _, _ = documents()
        case['input']['coordinate'] = 'movie_poll'
        with self.assertRaises(ContractError):
            validate(case)

    def test_nonfinite_input(self):
        case, _, _ = documents()
        case['input']['records'][0]['axes'][0] = '7f800000'
        with self.assertRaises(ContractError):
            validate(case)

    def test_sparse_match_does_not_invent_prefix(self):
        case, ref, native = documents()
        for field in case['requirements']:
            field['ticks'] = [2]
        self.assertEqual(compare(case, ref, native)['matched_prefix'], 0)

    def test_command_overrides(self):
        table = command_table('table[3] = { [0 ... 2] = unsupported, [1] = implemented };', 'table[3]', 3)
        self.assertEqual([r['callback'] for r in table], ['unsupported', 'implemented', 'unsupported'])
        with self.assertRaises(ValueError):
            command_table('table[3] = { [0] = x };', 'table[3]', 3)

    def test_motion_parser_rejects_unknown_layout(self):
        with self.assertRaises(ValueError):
            motion_rows('// ftCo_MS_Test = 0\n a,b,\n}', 'synthetic.c')


if __name__ == '__main__':
    unittest.main()
