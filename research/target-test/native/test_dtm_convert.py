#!/usr/bin/env python3
"""DTM conversion: detection, route construction, claims and the code registry.

Committed cases use synthetic movies shaped like the user's recordings (one poll
per frame, the player on port 2, an off-centre physical controller, idle
controllers on other ports, doubled origin reads). The user's own movies stay
local: when copies sit in local/conversions/fixtures/, their analysis is checked
against dtm_convert_fixtures.json.
"""
import hashlib
import json
from pathlib import Path
import struct
import unittest

import dtm_convert as C
import extra_codes as X
import route as R

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[0] / 'local/conversions/fixtures'
EXPECTED = HERE / 'dtm_convert_fixtures.json'
UCF_SHA256 = '0d6ee6ab71b2be09fba5e7347c8a3fd3e72bb8e740512ddcc9206a92176f3305'

ORIGIN = (0, 3, 1, 130, 130, 127, 127)           # an off-centre physical pad
IDLE_A, IDLE_C = (0, 60, 61, 130, 118, 124, 116), (0, 69, 27, 122, 113, 122, 140)
NEUTRAL = (0, 0, 0, 128, 128, 128, 128)
ANCHOR, START, ENABLED = 100, 170, 85


class CanonicalOrigin:
    """route.Origin.pad needs only the canonical boot's controller calibration."""
    pad_origin = bytes(48)
    pad = R.Origin.pad


def raw(sdk_stick=(0, 0), sdk_cstick=(0, 0), sdk_triggers=(0, 0), flags=0, origin=ORIGIN):
    """The record a controller calibrated at `origin` sends for these SDK values."""
    x, y = (v + origin[3 + i] for i, v in enumerate(sdk_stick))
    cx, cy = (v + origin[5 + i] for i, v in enumerate(sdk_cstick))
    left, right = (v + origin[1 + i] if v else origin[1 + i] for i, v in enumerate(sdk_triggers))
    return (flags, left, right, x, y, cx, cy)


def player_script(groups=600):
    """Port 2: idle, Start out of the character select, Start held into
    gameplay, then a jump, a C-stick flick and an analog-only shield."""
    rows = [raw() for _ in range(groups)]
    for g in range(60, 64):
        rows[g] = raw(flags=C.START)
    for g in range(ANCHOR, START + 87):            # held from the CSS into tick 87
        rows[g] = raw(flags=C.START)
    first = START + ENABLED - 1
    rows[first] = raw((-80, 0), flags=0x8 | C.START)   # jump left on the first live tick
    rows[first + 10] = raw((-80, 0), (0, 100))     # C-stick up
    rows[first + 20] = raw(sdk_triggers=(162, 0))  # analog-only shield
    rows[first + 21] = raw((0, -51), sdk_triggers=(160, 0))
    hops(rows, first + 40)                         # the rest of a run
    return rows


def hops(rows, first):
    """Enough deliberate input after `first` for the port to be detected."""
    for i in range(40):
        rows[first + 4 * i] = raw((80 if i % 2 else -80, 0), flags=0x8 if i % 3 == 0 else 0x2)


def movie(columns, mask=0xF, md5=C.GAME_MD5, savestate=0, doubled=True):
    ports = [p for p in range(4) if mask >> p & 1]
    groups = len(columns[ports[0]])
    body = bytearray()
    if doubled:
        for p in ports:
            body += C.RECORD.pack(*columns[p][0]) * 2
        start = 2
    else:
        start = 0
    for g in range(start, groups):
        for p in ports:
            body += C.RECORD.pack(*columns[p][g])
    header = bytearray(256)
    header[0:10] = b'DTM\x1aGALE01'
    header[11] = mask
    header[12] = savestate
    struct.pack_into('<QQ', header, 13, groups, len(body) // 8)
    header[113:129] = bytes.fromhex(md5)
    header[137] = 1
    header[209:229] = bytes.fromhex('4a36badb6ff3ed533c26b3b201e6d3673a2353a8')
    return bytes(header) + bytes(body)


def standard(player=None):
    player = player or player_script()
    n = len(player)
    return movie({0: [IDLE_A] * n, 1: [ORIGIN] * 2 + player[2:], 2: [IDLE_C] * n, 3: [NEUTRAL] * n})


class Detection(unittest.TestCase):
    def test_layout(self):
        a = C.analyze(C.parse(standard()))
        self.assertTrue(a['doubled_origin_reads'])
        self.assertEqual((a['port'], a['rate'], tuple(a['origin'])), (2, 1, ORIGIN))
        self.assertEqual(a['start_anchor'], ANCHOR)
        self.assertEqual(a['first_input'], START + ENABLED - 1)
        # The C-stick flick ten ticks in is the next onset, tried second in case
        # the first input was buffered.
        self.assertEqual(C.candidates(a, ENABLED)[:3], [START, START + 10, START - 1])

    def test_first_input_start_leads_outside_the_window(self):
        # A short load: gameplay starts sooner after the Start press than the window expects.
        early = ANCHOR + C.START_DELAY[0] - 5
        player = [raw() for _ in range(600)]
        for g in range(ANCHOR, ANCHOR + 5):
            player[g] = raw(flags=C.START)
        player[early + ENABLED - 1] = raw(flags=0x8)
        hops(player, early + ENABLED + 40)
        a = C.analyze(C.parse(standard(player)))
        starts = C.candidates(a, ENABLED)
        self.assertEqual(starts[0], early)
        self.assertIn(early - C.NEAR_FIRST_INPUT, starts)

    def test_buffered_first_input(self):
        # Left held from the countdown, then a jump on the first live tick.
        player = [raw() for _ in range(600)]
        for g in range(ANCHOR, ANCHOR + 5):
            player[g] = raw(flags=C.START)
        for g in range(START + 60, START + ENABLED + 20):
            player[g] = raw((-80, 0))
        player[START + ENABLED - 1] = raw((-80, 0), flags=0x8)
        hops(player, START + ENABLED + 40)
        a = C.analyze(C.parse(standard(player)))
        self.assertEqual(a['input_onsets'][:2], [START + 60, START + ENABLED - 1])
        self.assertEqual(C.candidates(a, ENABLED)[:2], [START + 60 - ENABLED + 1, START])

    def test_entered_window_bounds_every_start(self):
        a = C.analyze(C.parse(standard()))
        starts = C.candidates(a, ENABLED, {'start_window': [START + 3, START + 6]})
        self.assertEqual(starts, [START + 3, START + 4, START + 5, START + 6])
        self.assertTrue(C.uses_cstick(a, START, 300, ENABLED))
        self.assertEqual(a['warnings'], [])

    def test_two_port_mask(self):
        player = player_script()
        data = movie({0: [IDLE_A] * len(player), 1: [ORIGIN] * 2 + player[2:]}, mask=0x3)
        a = C.analyze(C.parse(data))
        self.assertEqual((a['ports'], a['port']), ([1, 2], 2))

    def test_without_doubled_reads(self):
        player = player_script()
        data = movie({0: [IDLE_A] * len(player), 1: player}, mask=0x3, doubled=False)
        a = C.analyze(C.parse(data))
        self.assertFalse(a['doubled_origin_reads'])
        self.assertEqual(a['port'], 2)

    def test_ambiguous_port_needs_override(self):
        player = player_script()
        data = movie({0: player, 1: player}, mask=0x3)
        with self.assertRaisesRegex(ValueError, 'choose the player port'):
            C.analyze(C.parse(data))
        self.assertEqual(C.analyze(C.parse(data), port=1)['port'], 1)


class Rejections(unittest.TestCase):
    def test_header(self):
        good = standard()
        for mutate, message in (
                (lambda d: d[:12] + b'\x01' + d[13:], 'savestate'),
                (lambda d: d[:113] + bytes(16) + d[129:], 'NTSC 1.02'),
                (lambda d: d[:4] + b'GALE00' + d[10:], 'NTSC movie'),
                (lambda d: d[:-3], 'payload'),
                (lambda d: b'RIFF' + d[4:], 'Dolphin movie')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                C.parse(mutate(good))
        with self.assertRaisesRegex(ValueError, '2 MiB'):
            C.parse(bytes(C.MAX_BYTES + 1))

    def test_console_events(self):
        player = player_script()
        player[300] = raw(flags=0x2000)
        with self.assertRaisesRegex(ValueError, 'reset'):
            C.parse(standard(player))

    def test_live_start_and_dpad(self):
        for flags, message in ((C.START, 'pausing'), (0x40, 'taunts')):
            player = player_script()
            player[START + 120] = raw(flags=flags)
            parsed = C.parse(standard(player))
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                C.route_pads(parsed, C.analyze(parsed), CanonicalOrigin(), START, 200, ENABLED)

    def test_short_movie(self):
        parsed = C.parse(standard())
        with self.assertRaisesRegex(ValueError, 'movie ends'):
            C.route_pads(parsed, C.analyze(parsed), CanonicalOrigin(), START, 1000, ENABLED)


class Routes(unittest.TestCase):
    def test_recentred_pads_and_transforms(self):
        parsed = C.parse(standard())
        pads, transforms = C.route_pads(parsed, C.analyze(parsed), CanonicalOrigin(), START, 200, ENABLED)
        origin = CanonicalOrigin()
        first = ENABLED - 1
        self.assertEqual(pads[0], origin.pad())                       # idle pad reads neutral
        self.assertEqual(pads[first], origin.pad(('X',), (-80, 0)))   # held Start stripped
        self.assertEqual(pads[first + 10], origin.pad((), (-80, 0), (0, 100)))
        self.assertEqual(pads[first + 20], origin.pad(('L',), (0, 0), (0, 0), (162, 0)))
        self.assertEqual(pads[first + 21], origin.pad(('L',), (0, -51), (0, 0), (160, 0)))
        kinds = {t['kind']: (t['first_tick'], t['last_tick']) for t in transforms}
        self.assertEqual(kinds['start_before_input'], (1, ENABLED - 1))
        self.assertEqual(kinds['start_held_into_gameplay'], (ENABLED, 87))
        self.assertEqual(kinds['analog_L_shield_made_digital'], (first + 21, first + 22))
        self.assertIn('recentred', kinds)

    def test_neutral_origin_is_not_recentred(self):
        player = [raw(origin=NEUTRAL, sdk_stick=(-80 if g % 2 else 0, 0)) for g in range(50)]
        data = movie({0: [IDLE_A] * 50, 1: [NEUTRAL] * 2 + player[2:]}, mask=0x3)
        parsed = C.parse(data)
        a = C.analyze(parsed, port=2)
        _, transforms = C.route_pads(parsed, a, CanonicalOrigin(), 0, 50, ENABLED)
        self.assertNotIn('recentred', {t['kind'] for t in transforms})


class Claims(unittest.TestCase):
    def test_reference_times(self):
        fox = C.claim('9.63', 125, 10000)
        self.assertEqual((fox['match_frames'], fox['timer_seconds'], fox['timer_subframes'], fox['scene_ticks']),
                         (578, 9, 38, 703))
        self.assertEqual(C.claim('7.92', 125, 10000)['scene_ticks'], 600)

    def test_undisplayable_and_long(self):
        with self.assertRaisesRegex(ValueError, 'cannot be shown'):
            C.claim('9.64', 125, 10000)
        with self.assertRaisesRegex(ValueError, 'replay limit'):
            C.claim('170.00', 125, 10000)

    def test_every_displayable_time_round_trips(self):
        shown = {C.displayed_centiseconds(sf) for sf in range(60)}
        self.assertEqual(len(shown), 60)
        for hundredths in shown:
            self.assertEqual(C.claim(f'5.{hundredths:02d}', 125, 10000)['centiseconds'], 500 + hundredths)


class Codes(unittest.TestCase):
    def test_registry(self):
        lines = X.registered('ucf')['lines']
        self.assertEqual(hashlib.sha256('\n'.join(lines).encode()).hexdigest(), UCF_SHA256)
        self.assertTrue(all(len(line) == 17 for line in lines))
        codes = X.codes_for('ganondorf', 'fox-targets', ['ucf', 'cstick', 'ucf'])
        self.assertEqual([c['name'] for c in codes][-2:], ['C-Stick in 1P', 'UCF 0.73'])
        self.assertEqual(X.extras_of('ganondorf', 'fox-targets', codes), ['cstick', 'ucf'])

    def test_unregistered(self):
        with self.assertRaisesRegex(ValueError, 'unregistered'):
            X.codes_for('ganondorf', 'fox-targets', ['shield-drop'])
        codes = X.codes_for('ganondorf', 'fox-targets') + [{'name': 'Mine', 'lines': ['04000000 00000000']}]
        with self.assertRaisesRegex(ValueError, 'registered extras'):
            X.extras_of('ganondorf', 'fox-targets', codes)


class Conversions(unittest.TestCase):
    """Preparing a conversion job, without running the emulator."""

    def setUp(self):
        import tempfile
        import lua_convert
        self.LC = lua_convert
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, self.root)
        self.sha = lua_convert.upload(standard(), self.root)['sha256']

    def request(self, **changes):
        return {'dtm': self.sha, 'fighter': 'ganondorf', 'course': 'fox-targets', 'time': '9.63',
                'extras': ['ucf', 'cstick']} | changes

    def test_requests_carry_ids_not_paths(self):
        for bad, message in (({'dtm': '../x'}, 'movie id'), ({'extras': ['mine']}, 'unregistered'),
                             ({'course': '/etc'}, 'unknown fighter or course'), ({'time': '9.6x'}, 'time'),
                             ({'overrides': {'path': '/etc'}}, 'overrides')):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, message):
                self.LC.prepare(self.request(**bad), self.root, start=False)
        normalized = self.LC.normalize(self.request(time='9.6'))
        self.assertEqual((normalized['time'], normalized['extras']), ('9.60', ['cstick', 'ucf']))

    def test_prepared_identity(self):
        if not self.LC.origin_paths(self.LC.I.setup_for('ganondorf', 'fox-targets')):
            self.skipTest('this host holds no Ganondorf/Fox start state')
        value = self.LC.prepare(self.request(), self.root, start=False, label='synthetic.dtm')
        if 'Lua runtime' in value['message']:
            self.skipTest('no Lua runtime on this host')
        self.assertEqual(value['state'], 'queued', value['message'])
        identity = json.loads((self.root / value['id'] / 'identity.json').read_text())
        self.assertEqual(identity['integration'], self.LC.E.CONVERT_INTEGRATION)
        self.assertEqual(identity['reference']['kind'], 'claimed_dolphin')
        self.assertEqual(identity['reference']['endpoint']['scene_ticks'], 703)
        self.assertEqual([c['name'] for c in identity['codes']][-2:], ['C-Stick in 1P', 'UCF 0.73'])
        self.assertEqual(value['label'], 'synthetic.dtm')
        again = self.LC.prepare(self.request(extras=['cstick', 'ucf']), self.root, start=False)
        self.assertEqual(again['id'], value['id'])
        listed = self.LC.listing(self.root)['conversions']
        self.assertEqual([row['id'] for row in listed], [value['id']])


class LocalFixtures(unittest.TestCase):
    """The user's movies, when this host holds copies."""

    def test_expected_analysis(self):
        expected = json.loads(EXPECTED.read_text())
        found = 0
        for sha, row in expected.items():
            path = FIXTURES / f'{sha}.dtm'
            if not path.is_file():
                continue
            found += 1
            a = C.analyze(C.parse(path.read_bytes()))
            with self.subTest(fixture=row['name']):
                self.assertEqual((a['port'], a['rate'], a['origin']), (row['port'], row['rate'], row['origin']))
                self.assertEqual(C.candidates(a, ENABLED)[0], row['start'])
                self.assertEqual(bool(a['cstick_groups']), row['cstick'])
        if not found:
            self.skipTest('no local fixture movies')


if __name__ == '__main__':
    unittest.main()
