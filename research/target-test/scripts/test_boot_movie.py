"""Generated boot movies keep the DTM layout Dolphin and the intake read."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot_movie as bm  # noqa: E402

MD5 = bytes(range(16))


class BootMovieTests(unittest.TestCase):
    def test_header_fields_sit_at_dtm_offsets(self):
        movie = bm.movie(bm.boot(), MD5, 0x386D4380)
        polls = sum(n for n, _ in bm.boot())
        self.assertEqual(movie[:4], b'DTM\x1a')
        self.assertEqual(movie[4:10], b'GALE01')
        self.assertEqual((movie[10], movie[11], movie[12]), (0, 0x0F, 0))   # GC, four pads, cold boot
        self.assertEqual(struct.unpack_from('<Q', movie, 21)[0], polls * bm.PORTS)
        self.assertEqual(movie[81:85], b'Null')
        self.assertEqual(movie[113:129], MD5)
        self.assertEqual(struct.unpack_from('<Q', movie, 129)[0], 0x386D4380)
        # bSaveConfig, then single-core JIT with HLE audio and no memory cards.
        self.assertEqual(movie[137], 1)
        self.assertEqual((movie[139], movie[141], movie[143], movie[151]), (0, 1, 1, 0))
        self.assertEqual(movie[160], 1)                                        # bUseFMA
        self.assertEqual(movie[209:229].hex(), bm.REVISION)
        self.assertEqual(len(movie), 256 + 8 * bm.PORTS * polls)

    def test_tick_budget_outlasts_the_input(self):
        # Playback ends once emulated ticks pass the header's tick count; zero
        # ends it at boot and leaves every port disconnected.
        movie = bm.movie(bm.boot(), MD5, 0)
        polls = struct.unpack_from('<Q', movie, 21)[0] // bm.PORTS
        ticks = struct.unpack_from('<Q', movie, 237)[0]
        self.assertGreater(ticks, bm.CPU_HZ * polls // bm.POLLS_PER_SECOND)

    def test_other_ports_are_connected_and_neutral(self):
        movie = bm.movie([(3, bm.pad(['a'], stick=(128, 255)))], MD5, 0)
        groups = [movie[256 + 32 * i:256 + 32 * (i + 1)] for i in range(3)]
        for group in groups:
            flags = [struct.unpack_from('<H', group, 8 * port)[0] for port in range(bm.PORTS)]
            self.assertEqual(flags[0], bm.CONNECTED | bm.BUTTONS['a'])
            self.assertEqual(flags[1:], [bm.CONNECTED] * 3)
            self.assertEqual(group[8:16], bm.NEUTRAL)
            self.assertEqual(group[4:6], bytes([128, 255]))

    def test_sheik_keeps_the_selecting_a_held_through_start(self):
        segments = bm.boot(held_a=True)
        a = bm.BUTTONS['a']
        start = next(i for i, (_, r) in enumerate(segments) if struct.unpack('<H', r[:2])[0] & bm.BUTTONS['start'])
        before, at, after = (struct.unpack('<H', segments[i][1][:2])[0] for i in (start - 1, start, start + 1))
        self.assertTrue(before & a and at & a and after & a)


if __name__ == '__main__':
    unittest.main()
