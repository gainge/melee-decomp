#!/usr/bin/env python3
"""Steered RNG's registry: each code hooks the instruction the game has there, asks through a C-stick the
fighter cannot feel, and is what a steered capture request carries. That the codes and the native agree is
the floors' to say (the rng_codes cases of coverage/ratchet-floors.json)."""
from pathlib import Path
import math
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'scripts')]
import definitions
import dtm_intake as intake
import rng_steer as RS
from test_dtm_intake import movie

DOL = HERE.parent / 'local/extracted/sys/main.dol'


def dol_word(data, address):
    header = struct.unpack_from('>54I', data)
    for offset, start, size in zip(header[:18], header[18:36], header[36:54]):
        if start <= address < start + size:
            return struct.unpack_from('>I', data, offset + address - start)[0]
    raise ValueError(f'{address:08x} is in no section')


def hooks(lines):
    """[(address, words)] of a code's C2 blocks."""
    out, at = [], 0
    while at < len(lines):
        head, count = (int(word, 16) for word in lines[at].split())
        assert head >> 24 in (0xC2, 0xC3), lines[at]
        words = [int(word, 16) for line in lines[at + 1:at + 1 + count] for word in line.split()]
        assert len(words) == 2 * count
        out.append((0x80000000 | head & 0x1FFFFFF, words))
        at += 1 + count
    return out


class Registry(unittest.TestCase):
    def test_codes_end_with_the_instruction_they_replace(self):
        if not DOL.is_file():
            self.skipTest('no extracted main.dol')
        dol = DOL.read_bytes()
        for fighter in RS.FIGHTERS:
            for address, words in hooks(RS.code_for(fighter)[1]):
                with self.subTest(fighter=fighter, address=hex(address)):
                    self.assertEqual(words[-1], 0)      # the handler's branch back
                    # The draw's call is the instruction before (Randi, Randf).
                    call = dol_word(dol, address - 4)
                    target = (address - 4 + (call & 0x3FFFFFC) - (0x4000000 if call & 0x2000000 else 0)) & 0xFFFFFFFF
                    self.assertEqual((call >> 26, call & 3), (18, 1))
                    self.assertIn(target, (0x80380580, 0x80380528))
                    original = dol_word(dol, address)
                    if fighter != 'peach' or address != 0x8011D08C:
                        body = [word for word in words[:-1] if word != 0x60000000]
                        self.assertEqual(body[-1], original)
                    else:       # its compare is made inside, one of two ways
                        self.assertIn(original, words)

    def test_steering_is_under_the_fighters_deadzone(self):
        for site in RS.SITES.values():
            self.assertLessEqual(site.options, RS.MAX_OPTIONS)
        self.assertLessEqual(struct.unpack('f', struct.pack('f', RS.MAX_OPTIONS / 80))[0], 0.28)

    def test_flame_words_are_draws_the_game_can_make(self):
        self.assertEqual((RS.DRAWS[0], RS.DRAWS[-1]), (0, 65535))
        self.assertEqual([struct.unpack('>f', struct.pack('>I', word))[0] * 65536 for word in RS._DRAW_WORDS],
                         list(RS.DRAWS))

    def test_a_landing_takes_the_branch_the_roll_decides(self):
        """Each 04 line turns a `bne` just after the draw's compare into a branch to the same place."""
        rule = RS.LANDING
        text = RS.apply(rule.source, (HERE.parents[2] / rule.source).read_text())
        self.assertEqual(text.count('native_steer_landing('), len(rule.lines))
        for line in rule.lines if DOL.is_file() else ():
            head, word = (int(part, 16) for part in line.split())
            address, dol = 0x80000000 | head & 0x1FFFFFF, DOL.read_bytes()
            self.assertEqual((head >> 24, dol_word(dol, address - 4)), (0x04, 0x2C030000))     # cmpwi r3, 0
            self.assertEqual((dol_word(dol, address) >> 16, word >> 26), (0x4082, 18))         # bne; b
            self.assertEqual(dol_word(dol, address) & 0xFFFC, word & 0x3FFFFFC)

    def test_a_hold_takes_out_the_branch_to_the_drop(self):
        """The 04 line is the `blt` after the damage's compare, which alone leads from the draw to the drop."""
        rule = RS.HOLDING
        self.assertEqual(RS.apply(rule.source, (HERE.parents[2] / rule.source).read_text()).count('native_steer_dropped('), 1)
        if DOL.is_file():
            (line,), dol = rule.lines, DOL.read_bytes()
            head, word = (int(part, 16) for part in line.split())
            address = 0x80000000 | head & 0x1FFFFFF
            self.assertEqual((head >> 24, word), (0x04, 0x60000000))
            self.assertEqual([dol_word(dol, address + at) for at in (-8, -4, 0)], [0x483136ED, 0x7C03F000, 0x41800038])

    def test_a_pull_lands_in_its_items_range(self):
        for down in range(-80, -40):
            for outcome, (low, high) in enumerate(((0.28, 0.3), (0.3, 0.4), (0.4, 1)), 1):
                x = RS.pull_stick(outcome, down)
                value = int(x * min(1, 80 / math.hypot(x, down))) / 80
                self.assertTrue(low < value <= high, (down, outcome, x, value))

    def test_patches_apply_once(self):
        root = HERE.parents[2]
        for site in RS.SITES.values():
            text = RS.apply(site.source, (root / site.source).read_text())
            self.assertIn('native_steer_', text)
            with self.assertRaises(ValueError):
                RS.apply(site.source, 'nothing to patch')
        self.assertEqual(RS.apply('src/none.c', 'as it was'), 'as it was')

    def test_registered_fighters(self):
        self.assertLessEqual(set(RS.FIGHTERS), set(definitions.FIGHTERS))
        with self.assertRaises(ValueError):
            RS.code_for('ganondorf')

    def test_request_carries_exactly_the_fighters_code(self):
        import dolphin_linux
        with tempfile.TemporaryDirectory() as tmp, patch.object(dolphin_linux, 'runtime', return_value={
                'identity': 'test', 'manifest_sha256': '0' * 64}):
            dtm = Path(tmp) / 'boot.dtm'
            dtm.write_bytes(movie())
            request = intake.prepare_generated(dtm, 'luigi', 'rng', Path(tmp) / 'request', bounded_ticks=3, rng_codes=True)
            self.assertEqual(intake.load_generated_request(request), request)
            name, lines = RS.code_for('luigi')
            self.assertEqual(request['gecko'], intake.gecko_for('luigi') + [{'name': name, 'lines': lines}])
            both = intake.gecko_for('luigi', ibg=True, rng_codes=True)
            self.assertEqual(both, intake.gecko_for('luigi', ibg=True) + [{'name': name, 'lines': lines}])
            for altered in (dict(request, gecko=intake.gecko_for('luigi')), dict(request, rng_codes=1), dict(request, rng_codes=False),
                            {k: v for k, v in request.items() if k != 'rng_codes'}):
                with self.assertRaises(ValueError):
                    intake.load_generated_request(altered)

    def test_a_start_keeps_the_rules_it_was_captured_with(self):
        import dolphin_linux
        every = RS.rules_now('peach')
        self.assertEqual(every, ('landing', 'holding'))
        with tempfile.TemporaryDirectory() as tmp, patch.object(dolphin_linux, 'runtime', return_value={
                'identity': 'test', 'manifest_sha256': '0' * 64}):
            dtm = Path(tmp) / 'boot.dtm'
            dtm.write_bytes(movie())
            for name, rules in (('now', None), ('before', ('landing',)), ('first', ())):
                request = intake.prepare_generated(dtm, 'peach', name, Path(tmp) / name, bounded_ticks=3, rng_codes=True, rules=rules)
                self.assertEqual(intake.load_generated_request(request), request)
                self.assertEqual(RS.rules_in(request['gecko']), every if rules is None else rules)
            other = dict(request, gecko=request['gecko'] + [{'name': RS.HOLDING.name, 'lines': ['0406CE9C 4E800020']}])
            with self.assertRaises(ValueError):
                intake.load_generated_request(other)

    def test_request_of_a_chosen_seed_carries_the_code_that_sets_it(self):
        import dolphin_linux
        with tempfile.TemporaryDirectory() as tmp, patch.object(dolphin_linux, 'runtime', return_value={
                'identity': 'test', 'manifest_sha256': '0' * 64}):
            dtm = Path(tmp) / 'boot.dtm'
            dtm.write_bytes(movie())
            request = intake.prepare_generated(dtm, 'luigi', 'seed', Path(tmp) / 'request', bounded_ticks=3, rng_seed=0x24FB246)
            self.assertEqual(intake.load_generated_request(request), request)
            self.assertEqual(request['gecko'], intake.gecko_for('luigi') + [RS.seed_code(0x24FB246)])
            for altered in (dict(request, rng_seed=1), dict(request, rng_seed=None), dict(request, rng_seed='1'),
                            {k: v for k, v in request.items() if k != 'rng_seed'}):
                with self.assertRaises(ValueError):
                    intake.load_generated_request(altered)
            with self.assertRaises(ValueError):
                intake.prepare_generated(dtm, 'luigi', 'bad', Path(tmp) / 'bad', bounded_ticks=3, rng_seed=1 << 32)

    def test_a_chosen_seeds_case_is_no_pairings_start(self):
        import json
        import route as R
        with tempfile.TemporaryDirectory() as tmp, patch.object(R, 'ROUTES', Path(tmp)), \
                patch.object(R, 'current', lambda path: path.stem != 'older'):
            for name, mode in (('boot', {}), ('chosen', {'rng_seed': 7}), ('older', {'rng_codes': True}), ('steered', {'rng_codes': True})):
                (Path(tmp) / name).mkdir()
                (Path(tmp) / name / 'validation.json').write_text(json.dumps({'case_file': f'{name}.json'}))
                (Path(tmp) / name / 'capture.json').write_text(json.dumps({'calibration': True, 'setup': 1, **mode}))
            names = lambda **asked: [path.stem for path in R.calibrated_cases(1, **asked)]
            self.assertEqual(names(), ['boot'])
            self.assertEqual(names(rng_codes=True), ['steered'])
            self.assertEqual(names(rng_seed=7), ['chosen'])
            self.assertEqual(names(rng_seed=8), [])
            self.assertEqual(names(ibg=None), ['boot', 'chosen', 'older', 'steered'])      # by id, for a run that names it


if __name__ == '__main__':
    unittest.main(argv=sys.argv[:1])     # the gate's own arguments are for tests with an executable
