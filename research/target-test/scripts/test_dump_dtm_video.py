import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from dump_dtm_video import encode, prepare, sha256, validate_recovery, launcher_arguments, cleanup_export


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires WSL FFmpeg')
class VideoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='dtm video ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def ffmpeg(self, *arguments):
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', *map(str, arguments)], check=True)

    def test_encode_split_resolutions_with_audio_and_preserve_output(self):
        frames = self.root / 'User/Dump/Frames'
        audio = self.root / 'User/Dump/Audio'
        frames.mkdir(parents=True)
        audio.mkdir(parents=True)
        for index, size in ((10, '320x240'), (2, '640x480')):
            self.ffmpeg('-f', 'lavfi', '-i', f'color=c=blue:s={size}:r=60', '-frames:v', '6',
                        '-c:v', 'ffv1', frames / f'GALE01_2026-10-14_12-00-00_{index}.avi')
        self.ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '0.3',
                    audio / 'GALE01_test_dspdump.wav')
        (self.root / 'result.json').write_text(json.dumps({
            'schema': 'btt.dtm-video.v1', 'status': 'dumped', 'audio_requested': True}))
        output = encode(self.root)
        metadata = json.loads(subprocess.check_output([
            'ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-of', 'json', str(output)]))
        video = next(s for s in metadata['streams'] if s['codec_type'] == 'video')
        self.assertEqual((video['width'], video['height']), (640, 480))
        self.assertEqual(int(video['nb_read_frames']), 12)
        self.assertTrue(any(s['codec_type'] == 'audio' for s in metadata['streams']))
        before = output.read_bytes()
        with self.assertRaisesRegex(ValueError, 'Preserve existing'):
            encode(self.root)
        self.assertEqual(output.read_bytes(), before)
        self.assertEqual(list(frames.glob('*.avi')), [])
        self.assertEqual(list(audio.glob('*.wav')), [])
        self.assertEqual(list(self.root.glob('encode-*/*.mp4')), [])
        self.assertTrue(list(self.root.glob('encode-*/decode-check.log')))
        manifest = json.loads(next(self.root.glob('encode-*/result.json')).read_text())
        self.assertEqual(manifest['cleanup']['status'], 'complete')

    def test_rejected_capture_cannot_be_encoded(self):
        (self.root / 'result.json').write_text(json.dumps({'status': 'rejected'}))
        with self.assertRaisesRegex(ValueError, 'successful'):
            encode(self.root)

    def test_failed_encoding_keeps_raw_dumps(self):
        frames = self.root / 'User/Dump/Frames'
        frames.mkdir(parents=True)
        raw = frames / 'GALE01_test_0.avi'
        raw.write_bytes(b'corrupted input for decoder failure')
        (self.root / 'result.json').write_text(json.dumps({
            'schema': 'btt.dtm-video.v1', 'status': 'dumped', 'audio_requested': False}))
        with self.assertRaisesRegex(ValueError, 'ffmpeg failed'):
            encode(self.root)
        self.assertEqual(raw.read_bytes(), b'corrupted input for decoder failure')
        self.assertFalse((self.root / 'video.mp4').exists())

    def test_recover_observed_end_below_header_frame_count(self):
        # Actual fox-capture-01 counters: valid read-only playback ended at 1972,
        # while the DTM's header declared 1977. Keep the rejection on disk intact.
        frames = self.root / 'User/Dump/Frames'
        frames.mkdir(parents=True)
        self.ffmpeg('-f', 'lavfi', '-i', 'color=c=blue:s=320x240:r=60', '-frames:v', '6',
                    '-c:v', 'ffv1', frames / 'GALE01_test_0.avi')
        header = bytearray(256)
        header[:10] = b'DTM\x1aGALE01'
        header[13:21] = (1977).to_bytes(8, 'little')
        (self.root / 'input.dtm').write_bytes(header + b'\0' * 8)
        result = {'schema': 'btt.dtm-video.v1', 'status': 'rejected',
                  'error': 'Movie stopped before its declared frame count',
                  'movie_at_boot': [1, 2, 1248, 37, 156], 'movie_at_end': [1, 0, 0, 1972, 15629],
                  'movie_sha256': sha256(self.root / 'input.dtm'), 'audio_requested': False}
        result_file = self.root / 'result.json'
        result_file.write_text(json.dumps(result))
        for name in ('installation-before.json', 'installation-after.json'):
            (self.root / name).write_text('{"Dolphin.exe":"same"}')
        before = result_file.read_bytes()
        output = encode(self.root, recover=True, keep_dumps=True)
        self.assertTrue(output.is_file())
        self.assertEqual(len(list(frames.glob('*.avi'))), 1)
        self.assertEqual(result_file.read_bytes(), before)
        manifest_path = next(self.root.glob('encode-*/result.json'))
        good_video = output.read_bytes()
        output.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'missing or changed'):
            cleanup_export(self.root, manifest_path)
        self.assertEqual(len(list(frames.glob('*.avi'))), 1)
        output.write_bytes(good_video)
        self.assertGreater(cleanup_export(self.root, manifest_path), 0)
        self.assertEqual(result_file.read_bytes(), before)
        self.assertEqual(output.read_bytes(), good_video)
        self.assertEqual(cleanup_export(self.root, manifest_path), 0)
        result['isolation_error'] = 'Installation changed'
        with self.assertRaisesRegex(ValueError, 'isolation'):
            validate_recovery(self.root, result)
        del result['isolation_error']
        result['movie_at_end'][1] = 2
        with self.assertRaisesRegex(ValueError, 'movie end'):
            validate_recovery(self.root, result)

    def test_launcher_selects_corrected_runner(self):
        arguments = launcher_arguments('video-test', Path('video-test.json'))
        self.assertEqual(arguments[arguments.index('-Probe') + 1], 'dtm-video-v2')

    def test_prepare_arbitrary_filename_and_match_reference(self):
        movie = self.root / 'My movie (1).dtm'
        header = bytearray(256)
        header[:10] = b'DTM\x1aGALE01'
        header[137] = 1
        movie.write_bytes(header + b'\0' * 8)
        local = self.root / 'local'
        request, parameters = prepare(movie, 'video-test', local=local)
        self.assertEqual(json.loads(request.read_text()), parameters)
        self.assertEqual((local / 'captures' / parameters['MovieName']).read_bytes(), movie.read_bytes())
        with self.assertRaisesRegex(ValueError, 'Reference'):
            reference = local / 'captures' / 'reference'
            reference.mkdir()
            (reference / 'result.json').write_text('{"status":"observed","movie_sha256":"wrong"}')
            prepare(movie, 'video-next', reference='reference', local=local)


if __name__ == '__main__':
    unittest.main()
