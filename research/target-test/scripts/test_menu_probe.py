"""Rejection tests for source menu transitions and retained packet evidence."""
import json
import tempfile
import unittest
from pathlib import Path
from audit_menu_probe import audit, validate_action
from audit_gdb_inputs import digest


def example():
    return {'pc': '8022db50', 'action': 'main_confirm', 'route': '010100000000',
            'before': '00000000' + '00000000' + '0000000000000110' + '0000000000000000',
            'after': '01000000' + '00000000' + '0000000000000110' + '0000000000000000',
            'cooldown': '00' * 8, 'counters': '00' * 12, 'after_counters': '00' * 12,
            'master': '00' * 272, 'game': '00' * 272}


class MenuProbeTests(unittest.TestCase):
    def test_wrong_transition_rejected(self):
        row = example()
        validate_action(row)
        row['after'] = '06' + row['after'][2:]
        with self.assertRaisesRegex(ValueError, 'Wrong main menu transition'):
            validate_action(row)

    def test_crossed_tick_rejected(self):
        row = example()
        row['after_counters'] = '00000001' * 3
        with self.assertRaisesRegex(ValueError, 'crossed completed tick'):
            validate_action(row)

    def test_altered_packet_rejected(self):
        row = example()
        pairs = [('m8022db50,4', '38000005'), ('m80479d30,6', row['route']),
                 ('m804a04f0,18', row['before']), ('m804d6bc8,8', row['cooldown']),
                 ('m80479d58,c', row['counters']), ('m804c1fac,110', row['master']),
                 ('m804c21cc,110', row['game']), ('m8022dd24,4', 'bb61001c'),
                 ('m804a04f0,18', row['after']), ('m80479d58,c', row['after_counters'])]
        events = [event for q, v in pairs for event in
                  ({'direction': 'send', 'body': q}, {'direction': 'receive', 'body': v.upper()})]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'input.dtm').write_bytes(b'synthetic test only')
            (root / 'result.json').write_text(json.dumps({'runtime_closed': True,
                'movie_sha256': digest(root / 'input.dtm'), 'menu_actions': [row]}))
            (root / 'rsp-events.json').write_text(json.dumps(events))
            audit(root)
            events[5]['body'] = '06' + events[5]['body'][2:]
            (root / 'rsp-events.json').write_text(json.dumps(events))
            with self.assertRaisesRegex(ValueError, 'Capture payload mismatch'):
                audit(root)


if __name__ == '__main__':
    unittest.main()
