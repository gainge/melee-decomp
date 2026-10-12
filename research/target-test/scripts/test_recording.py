"""Cold-boot recording intake: qualified boot prefixes, clock-selected character and held-A form, immutable storage."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import recording as r

CLOCKS = {'pichu': 111, 'mario': 222, 'zelda': 333}
NEUTRAL, A, START = 0, 0x02, 0x01


def dtm(frames, clock=111, mask=15, savestate=0):
    """frames: list of P1 button words; ports 2-4 idle."""
    out = bytearray(256)
    out[:10] = b'DTM\x1aGALE01'
    out[11] = mask
    out[12] = savestate
    rows = b''.join(struct.pack('<H6B', 0x4000 | (b if p == 0 else 0), 0, 0, 128, 128, 128, 128)
                    for b in frames for p in range(4))
    struct.pack_into('<QQQ', out, 13, len(frames), len(rows) // 8, 0)
    struct.pack_into('<Q', out, 129, clock)
    return bytes(out) + rows


BOOT_FRAMES = [NEUTRAL] * 5 + [A] * 2 + [NEUTRAL] * 3 + [START] * 3 + [NEUTRAL] * 20
START_END = 5 + 2 + 3 + 3


class RecordingTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.boot = dtm(BOOT_FRAMES, clock=999)
        (root / 'boot.dtm').write_bytes(self.boot)
        profiles = {'profiles': {k: {'recording_start_time': v} for k, v in CLOCKS.items()}}
        (root / 'profiles.json').write_text(json.dumps(profiles))
        patcher = patch.multiple(r, PROFILES=root / 'profiles.json', RUNS=root / 'runs')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.directory.cleanup)
        self.root = root

    def recording(self, **kwargs):
        return dtm(BOOT_FRAMES[:START_END] + [NEUTRAL] * 4 + [A] * 3, **kwargs)

    def test_prefix_ends_at_start_release(self):
        self.assertEqual(r.boot_prefix_records(self.boot), 4 * START_END)

    def test_accepts_recording_diverging_after_start(self):
        self.assertEqual(r.validate(self.recording(), self.boot)[0], 'pichu')

    def test_selects_character_from_clock(self):
        self.assertEqual(r.validate(self.recording(clock=222), self.boot)[0], 'mario')
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            r.validate(self.recording(clock=5), self.boot)

    def test_rejects_changed_selection_inputs(self):
        data = bytearray(self.recording())
        data[256 + 8 * 4 * 5] ^= A  # drop the first A frame
        with self.assertRaisesRegex(ValueError, 'selection inputs'):
            r.validate(bytes(data), self.boot)

    def test_rejects_unsupported_layouts(self):
        for kwargs, message in [({'mask': 1}, 'four controller'), ({'savestate': 1}, 'cold-boot')]:
            with self.assertRaisesRegex(ValueError, message):
                r.validate(self.recording(**kwargs), self.boot)
        with self.assertRaisesRegex(ValueError, 'menu-button release'):
            r.validate(dtm(BOOT_FRAMES[:START_END]), self.boot)
        with self.assertRaisesRegex(ValueError, 'GALE01'):
            r.validate(b'\0' * 264, self.boot)

    def test_held_a_boot_selects_the_form(self):
        # The selection A stays held through the Start press and stage load.
        frames = [NEUTRAL] * 5 + [A] * 2 + [A] * 3 + [A | START] * 3 + [A] * 6 + [NEUTRAL] * 20
        boot = dtm(frames, clock=999)
        self.assertEqual(r.boot_prefix_records(boot), 4 * 19)
        recording = dtm(frames[:19] + [NEUTRAL] * 4 + [A] * 3, clock=333)
        self.assertEqual(r.validate(recording, boot)[0], 'sheik')
        with self.assertRaisesRegex(ValueError, 'only for Zelda'):
            r.validate(dtm(frames[:19] + [NEUTRAL] * 4, clock=111), boot)
        with self.assertRaisesRegex(ValueError, 'selection inputs'):
            r.validate(recording, self.boot)
        with patch.object(r, 'BOOTS', (self.root / 'boot.dtm', self.root / 'held.dtm')):
            (self.root / 'held.dtm').write_bytes(boot)
            self.assertEqual(r.boot_for(recording), self.root / 'held.dtm')
            self.assertEqual(r.boot_for(self.recording()), self.root / 'boot.dtm')

    def test_store_is_immutable_and_records_provenance(self):
        source = self.root / 'my_run.dtm'
        source.write_bytes(self.recording())
        result = r.store(source, boot_path=self.root / 'boot.dtm')
        self.assertEqual(result['character'], 'pichu')
        self.assertEqual(Path(result['movie']).read_bytes(), source.read_bytes())
        self.assertEqual(result['boot_prefix_polls'], 4 * START_END)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            r.store(source, boot_path=self.root / 'boot.dtm')

    @unittest.skipUnless(r.BOOT.is_file() and (r.CSS_DTM / 'pichu/pichu11_95.dtm').is_file(), 'local demo DTMs absent')
    def test_demo_recordings_validate(self):
        boot = r.BOOT.read_bytes()
        with patch.object(r, 'PROFILES', r.ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'):
            for name in ('pichu11_95.dtm', 'pichu21_90.dtm'):
                character, info, prefix = r.validate((r.CSS_DTM / 'pichu' / name).read_bytes(), boot)
                self.assertEqual(character, 'pichu')
                self.assertEqual(prefix, 4 * 796)

    @unittest.skipUnless((r.CSS_DTM / 'mario/mario12_50.dtm').is_file(), 'local Mario DTM absent')
    def test_current_boot_clock_recipe(self):
        with patch.object(r, 'PROFILES', r.ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'):
            character, info, _ = r.validate((r.CSS_DTM / 'mario/mario12_50.dtm').read_bytes(),
                                             r.BOOT.read_bytes())
        self.assertEqual(character, 'mario')
        self.assertEqual(info['clock'], 1790713927)

    @unittest.skipUnless(r.HELD_A_BOOT.is_file() and (r.CSS_DTM / 'sheik/sheik9_25.dtm').is_file(),
                         'local Sheik DTMs absent')
    def test_sheik_recording_validates(self):
        data = (r.CSS_DTM / 'sheik/sheik9_25.dtm').read_bytes()
        self.assertEqual(r.boot_for(data), r.HELD_A_BOOT)
        with patch.object(r, 'PROFILES', r.ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'):
            character, _, prefix = r.validate(data, r.HELD_A_BOOT.read_bytes())
        self.assertEqual(character, 'sheik')
        self.assertEqual(prefix, 4 * 1148)

    @unittest.skipUnless(r.PROFILES.is_file(), 'boot profiles absent')
    def test_offset_sensitive_clock_rejects(self):
        # dtm-gameplay-v5 replayed this Dr. Mario clock as Roy.
        profiles = r.ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'
        with patch.object(r, 'PROFILES', profiles):
            with self.assertRaisesRegex(ValueError, 'exactly one'):
                r.character_for_clock(1790713926)
            self.assertEqual(r.character_for_clock(1790713972), 'dr-mario')

if __name__ == '__main__':
    unittest.main()
