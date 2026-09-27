import configparser
import unittest

from audit_null_audio_v1 import validate_audio_log, validate_config


class NullAudioTests(unittest.TestCase):
    def test_rejects_unknown_backend_spelling(self):
        initial, control = configparser.ConfigParser(), configparser.ConfigParser()
        initial.read_string('[DSP]\nBackend = Null\n[Core]\nDSPHLE = True\nMemcardAPath = trial-a')
        control.read_string('[Core]\nDSPHLE = True\nMemcardAPath = trial-b')
        with self.assertRaisesRegex(ValueError, 'Wrong Null backend'):
            validate_config(initial, control, 'trial-a', 'trial-b')
        initial['DSP']['Backend'] = 'No Audio Output'
        validate_config(initial, control, 'trial-a', 'trial-b')
        initial['Core']['DSPHLE'] = 'False'
        with self.assertRaisesRegex(ValueError, 'DSPHLE changed'):
            validate_config(initial, control, 'trial-a', 'trial-b')

    def test_rejects_fallback_even_with_complete_shutdown(self):
        log = 'Shutting down sound stream\nDone shutting down sound stream\n'
        validate_audio_log(log)
        with self.assertRaisesRegex(ValueError, 'fallback/error'):
            validate_audio_log('Unknown backend Null, using Cubeb instead.\n' + log)

    def test_rejects_silent_or_incomplete_log(self):
        with self.assertRaisesRegex(ValueError, 'Missing live'):
            validate_audio_log('')


if __name__ == '__main__':
    unittest.main()
