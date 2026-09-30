#!/usr/bin/env python3
"""Focused checks for clock solving and pinned movie reconstruction."""
import copy
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import random_css_boot_profiles as p


class RandomCSSProfilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = bytearray(p.make_movie(32))
        source[11] = 15
        source[137] = 1
        struct.pack_into('<Q', source, p.RTC_OFFSET, 1790713912)
        source[256:] = (p.record(y=248) * 24 + p.record() * 4 + p.record(2) + p.record() * 3)
        cls.source = bytes(source)
        cls.movie, cls.timing = p.baseline(cls.source)
        cls.recipe = {'movie_sha256': p.sha(cls.movie), 'source_sha256': p.sha(cls.source)}

    def capture(self, count=71):
        initial = 0xDEADBEEF
        before = initial
        for _ in range(count):
            before = p.advance(before)
        index = p.selected_icon(before)
        mapping = p.source_mappings()[0][index]
        return {'status': 'random_css_startup_observed', 'rng_initial': initial,
                'movie_sha256': p.sha(self.movie), 'template_sha256': p.template_hash(self.movie),
                'recording_start_time': struct.unpack_from('<Q', self.movie, p.RTC_OFFSET)[0],
                'source_sha256': p.sha(self.source), 'runtime_closed': True,
                'stable_installation_unchanged': True,
                'random_selection': {'rng_before': before, 'rng_after_character': p.advance(before),
                                     'icon_index': index, 'icon_states': [2] * 25},
                'gameplay': {'ckind': mapping['ckind'], 'ftkind': mapping['ftkind'], 'stage': mapping['stage']},
                'fixture_identity': {k: 'a' * 64 for k in ('executable_sha256', 'save_sha256',
                    'gecko_config_sha256', 'runtime_config_sha256')}}

    def test_clock_affine_matches_direct_lcg(self):
        result = self.capture()
        manifest = p.solve(result, self.movie, self.recipe)
        self.assertEqual(manifest['calibration']['rng_draw_count'], 71)
        for seconds in [0, 1, 19, 86399]:
            direct = (result['rng_initial'] + p.TICKS_PER_SECOND * seconds) % p.MOD
            for _ in range(71):
                direct = p.advance(direct)
            affine = (result['random_selection']['rng_before']
                      + manifest['calibration']['clock_step'] * seconds) % p.MOD
            self.assertEqual(direct, affine)

    def test_coverage_and_stage_mapping(self):
        manifest = p.solve(self.capture(), self.movie, self.recipe)
        self.assertEqual(set(manifest['profiles']), set(p.SLUGS))
        self.assertEqual(manifest['profiles']['pichu']['stage'], 0x38)
        self.assertEqual(manifest['profiles']['pichu']['external_stage'], 0x31)
        self.assertEqual(manifest['profiles']['zelda']['ftkind'], 0x13)
        for profile in manifest['profiles'].values():
            self.assertEqual(p.selected_icon(profile['rng_before']), profile['icon_index'])

    def test_baseline_retains_rtc_and_semantic_inputs(self):
        self.assertEqual(self.movie[p.RTC_OFFSET:p.RTC_OFFSET + 8],
                         self.source[p.RTC_OFFSET:p.RTC_OFFSET + 8])
        self.assertEqual(self.movie[11], 1)
        self.assertEqual(self.movie[137], 0)
        records = list(struct.iter_unpack('<H6B', self.movie[256:]))
        self.assertEqual(records[1200][4], 248)
        self.assertEqual(records[1360][0], 0x4002)
        self.assertEqual(records[1486][0], 0x4001)
        self.assertEqual(records[-1], struct.unpack('<H6B', p.record()))

    def test_generated_profiles_only_change_rtc(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / 'baseline.dtm'
            p.write_movie(base, self.movie, self.recipe)
            manifest = p.solve(self.capture(), self.movie, self.recipe)
            manifest['baseline_movie_path'] = str(base)
            profiles = root / 'profiles.json'
            profiles.write_text(json.dumps(manifest))
            output = root / 'pichu.dtm'
            subprocess.run([sys.executable, '-B', str(Path(p.__file__)), 'generate',
                            '--profiles', str(profiles), '--character', 'pichu',
                            '--output', str(output)], check=True, capture_output=True)
            generated = output.read_bytes()
            self.assertEqual(generated[:p.RTC_OFFSET], self.movie[:p.RTC_OFFSET])
            self.assertEqual(generated[p.RTC_OFFSET + 8:], self.movie[p.RTC_OFFSET + 8:])
            self.assertEqual(json.loads(output.with_suffix('.json').read_text())['fixture_identity'],
                             manifest['fixture_identity'])

    def test_rejects_invalid_header_and_capture(self):
        malformed = bytearray(self.source)
        malformed[12] = 1
        with self.assertRaises(ValueError):
            p.baseline(malformed)
        configured = bytearray(self.movie)
        configured[137] = 1
        with self.assertRaises(ValueError):
            p.validate_movie(configured)
        for mutation in ['locked', 'movie', 'fixture', 'selection']:
            result = copy.deepcopy(self.capture())
            if mutation == 'locked':
                result['random_selection']['icon_states'][0] = 0
            elif mutation == 'movie':
                result['movie_sha256'] = 'b' * 64
            elif mutation == 'fixture':
                result['fixture_identity']['runtime_config_sha256'] = 'invalid'
            else:
                result['random_selection']['icon_index'] = (result['random_selection']['icon_index'] + 1) % 25
            with self.assertRaises(ValueError):
                p.solve(result, self.movie, self.recipe)

    def changed_capture(self, manifest):
        result = self.capture()
        profile = next(profile for profile in manifest['profiles'].values()
                       if profile['recording_start_time'] != result['recording_start_time'])
        result['recording_start_time'] = profile['recording_start_time']
        result['rng_initial'] = profile['rng_initial']
        result['random_selection'].update(rng_before=profile['rng_before'],
            rng_after_character=p.advance(profile['rng_before']), icon_index=profile['icon_index'])
        result['gameplay'] = {k: profile[k] for k in ('ckind', 'ftkind', 'stage')}
        return result, profile['name']

    def test_verify_changed_rtc_marks_only_observed_profile(self):
        manifest = p.solve(self.capture(), self.movie, self.recipe)
        result, name = self.changed_capture(manifest)
        verified = p.verify(manifest, [self.capture(), result])
        self.assertEqual(verified['status'], 'clock_sensitivity_validated')
        self.assertEqual(verified['profiles'][name]['status'], 'dolphin_observed')
        self.assertEqual(len(verified['observations']), 2)
        self.assertTrue(all(profile['status'] == 'predicted' for profile in manifest['profiles'].values()))
        self.assertEqual(p.verify(manifest, [self.capture()])['status'], 'baseline_observed')

    def test_verify_rejects_clock_fixture_and_lifecycle_mismatch(self):
        manifest = p.solve(self.capture(), self.movie, self.recipe)
        valid, _ = self.changed_capture(manifest)
        for mutation in ('rng', 'fixture', 'closed', 'installation', 'character_draw', 'fighter'):
            result = copy.deepcopy(valid)
            if mutation == 'rng':
                result['rng_initial'] ^= 1
            elif mutation == 'fixture':
                result['fixture_identity']['save_sha256'] = 'b' * 64
            elif mutation == 'closed':
                result['runtime_closed'] = False
            elif mutation == 'installation':
                result['stable_installation_unchanged'] = False
            elif mutation == 'character_draw':
                result['random_selection']['rng_after_character'] ^= 1
            else:
                result['gameplay']['ckind'] ^= 1
            with self.assertRaises(ValueError):
                p.verify(manifest, [result])


if __name__ == '__main__':
    unittest.main()
