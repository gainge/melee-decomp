"""Asset-free contract, coverage and comparator rejection tests."""
from copy import deepcopy
import unittest

from validation_contracts import ContractError, validate
from validation_compare import compare
from fighter_inventory import command_table, motion_rows


def documents():
    """A synthetic two-tick generated-boot case, its reference and a native trace."""
    roles = ('movie', 'boot_recipe', 'boundary_observations', 'game', 'dolphin', 'configuration')
    artifacts = [dict(role=r, path=f'test/{r}', sha256='00'*32) for r in roles]
    origin = {'schema': 'btt.origin.v2', 'id': 'synthetic-test', 'kind': 'generated_cold_boot',
              'qualification': 'qualified', 'setup': dict(selection=24, fighter=23, stage=56, costume=0, port=0),
              'initialization': dict(seed=1, seed_phase='before_scene_init', recipe='synthetic', clock=0),
              'boundary': dict(coordinate='scene_tick', tick=0, phase='before_scene_init'),
              'artifacts': artifacts, 'limits': ['Synthetic unit fixture; no game evidence.']}
    inputs = dict(schema='btt.input.v2', representation='observed_sdk_pad', coordinate='scene_tick',
                  sampling='samples', startup=dict(pad_lib='00'*52, master='00'*272, copy='00'*272, game='00'*272),
                  records=[dict(index=t, raw='00'*48) for t in (1, 2)],
                  consumption=[dict(scene_tick=t, phase='before_scene_tick',
                                    sources=[dict(production_sequence=t, movie_indices=[4*t, 4*t+1, 4*t+2, 4*t+3])])
                               for t in (1, 2)])
    case = dict(schema='btt.case.v2', id='synthetic', origin=origin, input=inputs, artifacts=artifacts,
                requirements=[dict(field='x', type='f32_bits', ticks=[1, 2]),
                              dict(field='outcome', type='u32', ticks=[1, 2])],
                endpoint=dict(kind='terminal', tick=2, outcome=6), expected_centiseconds=3,
                limits=origin['limits'])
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
        case.update(endpoint=dict(kind='bounded', tick=2, outcome=None), expected_centiseconds=None)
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

    def test_origin_requires_generated_boot_artifacts(self):
        case, _, _ = documents()
        validate(case)
        case['origin']['artifacts'] = case['origin']['artifacts'][1:]
        with self.assertRaises(ContractError):
            validate(case)

    def test_input_needs_every_tick_mapped(self):
        case, _, _ = documents()
        case['input']['consumption'].pop()
        with self.assertRaises(ContractError):
            validate(case)
        case, _, _ = documents()
        case['input']['consumption'][0]['sources'][0]['movie_indices'][1] = 4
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
