"""Reject misleading histories, partial prefixes and hidden byte differences."""
import copy
import json
import struct
import unittest
from audit_gdb_inputs import BASE
from audit_transition_probe import validate_input, prefix_comparison, first_difference, transitions, validate_fighter_input


class TransitionTests(unittest.TestCase):
    def fixture(self):
        return json.loads((BASE / 'experiments/paired-input-validation.json').read_text())['runs']['paired-01']['result']['samples']

    def test_accepted_start_history(self):
        validate_input(self.fixture())

    def test_zeroed_start_history_rejected(self):
        rows = self.fixture()
        rows[0]['copy'] = '0' * 40 + rows[0]['copy'][40:]
        with self.assertRaisesRegex(ValueError, 'history'):
            validate_input(rows)

    def test_wrong_repeat_count_rejected(self):
        rows = self.fixture()
        data = bytearray.fromhex(rows[1]['game'])
        struct.pack_into('>I', data, 20, 45)
        rows[1]['game'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'repeat'):
            validate_input(rows)

    def test_longer_prefix_is_not_length_divergence(self):
        baseline = self.fixture()
        rows = copy.deepcopy(baseline + baseline)
        for row in rows:
            row['gameplay']['control'] = {'new': 'data'}
        self.assertIsNone(prefix_comparison(rows, baseline))
        with self.assertRaisesRegex(ValueError, 'Eight-tick'):
            prefix_comparison(rows[:7], baseline)

    def test_timer_transition_and_counter_rejection(self):
        rows = self.fixture()[:4]
        for tick, row in enumerate(rows, 1):
            data = bytearray.fromhex(row['gameplay']['match'])
            data[5] = int(tick >= 2)
            frame = max(0, tick - 2)
            struct.pack_into('>IIH', data, 36, frame, 0, frame)
            row['gameplay']['match'] = data.hex()
            flags = bytearray(16)
            flags[5] = 8 if tick == 1 else 0
            row['gameplay']['control'] = {'flags': flags.hex()}
        self.assertEqual(transitions(rows), {'first_hud_tick': 2, 'first_timer_tick': 3,
                                           'first_input_reset_gate_clear_tick': 2})
        data = bytearray.fromhex(rows[3]['gameplay']['match'])
        data[39] = 3
        rows[3]['gameplay']['match'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'timer discontinuity'):
            transitions(rows)

    def test_fighter_reset_retains_held_history_without_new_press(self):
        rows = self.fixture()[:3]
        # Held X while reset -> gate opens still held -> release.
        for row, raw, flags, words in zip(rows, (0x400, 0x400, 0), (8, 16, 16),
                                          ((0,0,0x400,0,0), (0x400,0x400,0x400,0,0), (0,0x400,0x400,0,0x400))):
            row['raw'] = raw.to_bytes(2, 'big').hex() + row['raw'][4:]
            data = bytearray(80)
            struct.pack_into('>5I', data, 60, *words)
            state = bytearray(16)
            state[5] = flags
            row['gameplay']['control'] = {'input': data.hex(), 'flags': state.hex()}
        validate_fighter_input(rows)
        data = bytearray.fromhex(rows[1]['gameplay']['control']['input'])
        struct.pack_into('>I', data, 72, 0x400)
        rows[1]['gameplay']['control']['input'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'Fighter input/history'):
            validate_fighter_input(rows)

    def test_action_comparison_has_explicit_control_prefix(self):
        from compare_transition_action import compare
        metadata = {k: 'same' for k in ('dolphin_sha256','initial_save_sha256','cpu_core','cpu_thread','fixed_rtc','advance_mode','script_sha256')}
        rows = self.fixture()
        for row in rows:
            row['gameplay']['control'] = {'input': bytes(80).hex()}
        control = {**metadata, 'samples': rows}
        action = {**metadata, 'samples': copy.deepcopy(rows[:4])}
        action['samples'][1]['raw'] = '0400' + action['samples'][1]['raw'][4:]
        report = compare(control, action)
        self.assertEqual((report['control_total_ticks'],report['action_and_comparison_ticks']), (8,4))
        action['samples'][0]['raw'] = '0100' + action['samples'][0]['raw'][4:]
        with self.assertRaisesRegex(ValueError, 'before consumed action'):
            compare(control, action)

    def test_padding_difference_retained(self):
        rows = self.fixture()
        other = copy.deepcopy(rows)
        other[3]['raw'] = rows[3]['raw'][:-2] + 'ff'
        diff = first_difference(rows, other)
        self.assertEqual(diff['field'], '[3].raw')

    def test_action_contract_preserves_copy_edges(self):
        rows = self.fixture()[:4]
        previous = 0x1000
        count = None
        for row, button in zip(rows, (0, 0x400, 0x400, 0)):
            row['raw'] = button.to_bytes(2, 'big').hex() + row['raw'][4:]
            count = 45 if button != previous else count - 1
            for key in ('master', 'copy', 'game'):
                data = bytearray.fromhex(row[key])
                struct.pack_into('>6I', data, 0, button, previous, button & ~previous,
                                 button & ~previous, previous & ~button, count)
                row[key] = data.hex()
            previous = button
        self.assertEqual(validate_input(rows, True)['release_ticks'], [4])
        with self.assertRaisesRegex(ValueError, 'raw'):
            validate_input(rows)
        rows[2]['copy'] = rows[1]['copy']
        with self.assertRaisesRegex(ValueError, 'history'):
            validate_input(rows, True)

class TransitionMovieTests(unittest.TestCase):
    def test_x_encoding_and_unchanged_navigation(self):
        from make_menu_movie import build as menu
        from make_transition_movie import build, X, NEUTRAL
        # Reconstruct the calibrated recipe without requiring ignored local assets.
        actions = [[i, 6, 'Start'] for i in range(100, 1001, 100)]
        actions += [[1200,6,'Down'], [1400,6,'Down'], [1600,6,'A'], [1800,6,'A'],
                    [2200,40,'-',128,255,128,128], [2600,18,'-',255,128,128,128],
                    [2900,8,'-',0,128,128,128], [3200,6,'A'], [3600,12,'Start']]
        base = menu(actions)
        result = build(base, 3800, 20)
        begin, end = 256 + 8*3800, 256 + 8*3820
        self.assertEqual(result[:begin], base[:begin])
        self.assertEqual(result[end:], base[end:])
        self.assertEqual(result[begin:end], X * 20)
        self.assertEqual(struct.unpack('<H6B', X), (0x4008,0,0,128,128,128,128))
        self.assertEqual(result[end:end+8], NEUTRAL)
        with self.assertRaisesRegex(ValueError, 'post-Start'):
            build(base, 3600, 10)
        with self.assertRaisesRegex(ValueError, 'hash'):
            build(bytes(len(base)), 3800, 20)


if __name__ == '__main__':
    unittest.main()
