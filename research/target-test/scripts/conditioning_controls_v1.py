"""Falsify the HSD model and preserve raw-only fields as real differences."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from conditioning_model_v1 import coverage, model
from make_conditioning_movie_v2 import cases


def controls(rows):
    out = []
    for label, index, key, offset in [
        ('normalized_bit', 100, 'master', 35), ('copy_repeat_count', 200, 'copy', 23),
        ('game_button_bits', 200, 'game', 1), ('adc_configuration', 100, 'pad_lib', 21),
        ('raw_axis_without_conditioning', 165, 'raw', 2)]:
        altered = copy.deepcopy(rows)
        data = bytearray.fromhex(altered[index][key])
        data[offset] ^= 1
        altered[index][key] = data.hex()
        try:
            model(altered)
        except ValueError as error:
            out.append({'case': label, 'result': 'rejected', 'reason': str(error)})
        else:
            raise ValueError('Conditioning mutation escaped: ' + label)
    altered = copy.deepcopy(rows)
    altered[160]['raw'], altered[161]['raw'] = altered[161]['raw'], altered[160]['raw']
    try:
        coverage(altered, cases())
    except ValueError as error:
        out.append({'case': 'reordered_raw_cases', 'result': 'rejected', 'reason': str(error)})
    else:
        raise ValueError('Reordered raw cases escaped')
    original = model(rows)
    for label, key, offset in [('raw_padding', 'raw', 11), ('unmodeled_cross_dir', 'game', 64)]:
        altered = copy.deepcopy(rows)
        data = bytearray.fromhex(altered[100][key])
        data[offset] ^= 1
        altered[100][key] = data.hex()
        require(model(altered) == original and first_difference(rows, altered) is not None,
                'Partial-model equality improperly masks raw difference')
        out.append({'case': label, 'result': 'raw_difference_preserved_partial_model_equal'})
    return out
