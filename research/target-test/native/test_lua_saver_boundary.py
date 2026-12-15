"""Exercise the pinned upstream saver through its real Lua boundary adapter,
and the input runner with its vendored pre-run patch.

The optional Lua executable is built from the TASLabz bundled Lua 5.3.1;
no game image or emulator process is needed for these tests.
"""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import lua_export as E
from lua_inputs import parse, parse_table, render

REPLAY = E.V.ROOT / 'build/lua-dolphin/replay'

LUA = E.V.ROOT / 'build/lua-dolphin/lua'


@unittest.skipUnless(LUA.is_file(), 'build the pinned bundled Lua CLI for upstream adapter tests')
class SaverBoundaryTests(unittest.TestCase):
    def extract(self, count, append, pre=None):
        installed, _ = E.L.runtime()
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            scripts = folder / 'Sys/Scripts'
            (scripts / 'inputfiles').mkdir(parents=True)
            shutil.copy2(installed / 'upstream/Sys/Scripts/input_saver.lua', scripts)
            (folder / 'export-config.lua').write_text("return {mode='extract'}")
            samples = ',pre={%s}' % ','.join('{%d,%d}' % sample for sample in pre) if pre else ''
            (folder / 'extract.request').write_text(
                "return {scene_frame=963,count=%d,append_final=%s,high=0x02400000,low=0x30808080%s}" %
                (count, str(append).lower(), samples))
            wrapper = E.V.TT / 'scripts/lua_export_runner.lua'
            script = f"""
ReadValue32 = function(address)
    if address == 0x804E6BF0 then return {count} end
    if address == 0x80479D60 then return 963 end
    if address == 0x8046B6C4 then return 838 end
    local offset = address - 0x804E6BF4
    assert(offset >= 0 and offset < {count} * 8, 'read beyond recorded buffer')
    return offset % 8 == 0 and 0x00400000 or 0x80808080
end
ReadValue8 = function() return 6 end
PauseEmulation = function() end
dofile({json.dumps(str(wrapper))})
onScriptStart()
onScriptUpdate()
"""
            (folder / 'test.lua').write_text(script)
            result = subprocess.run([str(LUA), 'test.lua'], cwd=folder, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            extracted = json.loads((folder / 'extracted.json').read_text())
            commands = parse((scripts / 'inputfiles/inputs.lua').read_text())
            if pre is None:
                self.assertFalse((scripts / 'inputfiles/pre.lua').exists())
                return commands, extracted
            return commands, extracted, E.saver_pre(folder, '.')

    def test_appends_distinct_final_input_across_saver_padding_boundaries(self):
        for count in (170, 499, 500, 501, 1499, 1500, 1501, 1502, 1923):
            with self.subTest(count=count):
                original, _ = self.extract(count, False)
                inclusive, evidence = self.extract(count, True)
                self.assertEqual(inclusive, original + [['all', 1, 'A', 48, 128, 128, 128]])
                self.assertEqual(sum(c[1] for c in inclusive), evidence['recorded_frames'] + 1)
                self.assertTrue(evidence['appended_final'])

    def test_pre_run_samples_get_the_savers_normalization(self):
        neutral, right, dead_zone = (0x00400000, 0x80808080), (0x00400000, 0xA8808080), (0x00400000, 0x82808080)
        a_up = (0x02400000, 0x80D08080)
        original, _ = self.extract(1923, False)
        commands, _, pre = self.extract(1923, False, [neutral, dead_zone, right, right, a_up, neutral])
        self.assertEqual(commands, original, 'pre-run samples leave the table itself unchanged')
        # Leading frames the saver reads as neutral are dropped; later ones keep their place.
        self.assertEqual(pre, [['right', 2, 168], ['all', 1, 'A', 128, 208, 128, 128], ['idle', 1]])
        _, _, pre = self.extract(1923, False, [neutral, dead_zone])
        self.assertEqual(pre, [])


def lua_runner(script, table, first, last):
    """What `script` presses for each index from `first` to `last` after
    reading `table`, one line per index."""
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        (folder / 'inputfiles').mkdir()
        (folder / 'inputfiles/table.lua').write_text(table)
        (folder / 'probe.lua').write_text(f"""
local pressed
GetScriptsDir = function() return '.' end
ReadValue8 = function() return 0 end
PressButton = function(button) pressed[#pressed + 1] = button end
SetMainStickX = function(v) pressed[#pressed + 1] = 'x' .. v end
SetMainStickY = function(v) pressed[#pressed + 1] = 'y' .. v end
SetCStickX = function(v) pressed[#pressed + 1] = 'cx' .. v end
SetCStickY = function(v) pressed[#pressed + 1] = 'cy' .. v end
local runner = dofile({json.dumps(str(script))})
runner.interpretInputFile('table')
for index = {first}, {last} do
    pressed = {{}}
    runner.executeInputs(index)
    print(index .. ' ' .. table.concat(pressed, ' '))
end
""")
        result = subprocess.run([str(LUA), 'probe.lua'], cwd=folder, capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout.splitlines()


@unittest.skipUnless(LUA.is_file() and (REPLAY / 'lua/input_runner.lua').is_file(),
                     'build the pinned bundled Lua CLI and replay checkout for runner tests')
class RunnerTests(unittest.TestCase):
    """The vendored patch applied the way the runtime installer applies it."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            'build_lua_dolphin', E.V.TT / 'scripts/linux-host/build_lua_dolphin.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        cls.temporary = tempfile.TemporaryDirectory()
        builder.stage_replay(REPLAY, Path(cls.temporary.name) / 'upstream')
        cls.patched = Path(cls.temporary.name) / 'upstream/lua/input_runner.lua'
        cls.pristine = REPLAY / 'lua/input_runner.lua'

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_table_without_pre_plays_exactly_as_upstream(self):
        commands = [['idle', 2], ['all', 1, 'AXL', 20, 230, 128, 128], ['right', 2, 208],
                    ['sticks', 1, 1, 2, 3, 4], ['up', 1, 255]]
        for table in (render(commands), (REPLAY / 'Sys/Scripts/inputfiles/pichubttinputs.lua').read_text()):
            with self.subTest(table=table[:40]):
                self.assertEqual(lua_runner(self.patched, table, -90, 520), lua_runner(self.pristine, table, -90, 520))

    def test_partial_pre_is_read_backwards_from_run_start(self):
        commands = [['idle', 1], ['all', 1, 'B', 128, 128, 128, 128]]
        pre = [['right', 2, 200], ['all', 1, 'A', 128, 60, 128, 128]]
        table = render(commands, pre)
        self.assertEqual(parse_table(table), (commands, pre))
        played = dict(line.split(' ', 1) for line in lua_runner(self.patched, table, -4, 3))
        self.assertEqual(played, {'-4': '', '-3': '', '-2': 'x200 y128 cx128 cy128', '-1': 'x200 y128 cx128 cy128',
                                  '0': 'A x128 y60 cx128 cy128', '1': 'x128 y128 cx128 cy128',
                                  '2': 'B x128 y128 cx128 cy128', '3': ''})
        # The pinned upstream runner reads the same file and ignores pre.
        upstream = dict(line.split(' ', 1) for line in lua_runner(self.pristine, table, -4, 3))
        self.assertEqual(upstream, played | {'-2': '', '-1': '', '0': ''})


if __name__ == '__main__':
    unittest.main()
