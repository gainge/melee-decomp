"""Exercise the pinned upstream saver through its real Lua boundary adapter.

The optional Lua executable is built from the TASLabz bundled Lua 5.3.1;
no game image or emulator process is needed for these tests.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import lua_export as E
from lua_inputs import parse

LUA = E.V.ROOT / 'build/lua-dolphin/lua'


@unittest.skipUnless(LUA.is_file(), 'build the pinned bundled Lua CLI for upstream adapter tests')
class SaverBoundaryTests(unittest.TestCase):
    def extract(self, count, append):
        installed, _ = E.L.runtime()
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            scripts = folder / 'Sys/Scripts'
            (scripts / 'inputfiles').mkdir(parents=True)
            shutil.copy2(installed / 'upstream/Sys/Scripts/input_saver.lua', scripts)
            (folder / 'export-config.lua').write_text("return {mode='extract'}")
            (folder / 'extract.request').write_text(
                "return {scene_frame=963,count=%d,append_final=%s,high=0x02400000,low=0x30808080}" %
                (count, str(append).lower()))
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
            return parse((scripts / 'inputfiles/inputs.lua').read_text()), json.loads((folder / 'extracted.json').read_text())

    def test_appends_distinct_final_input_across_saver_padding_boundaries(self):
        for count in (170, 499, 500, 501, 1499, 1500, 1501, 1502, 1923):
            with self.subTest(count=count):
                original, _ = self.extract(count, False)
                inclusive, evidence = self.extract(count, True)
                self.assertEqual(inclusive, original + [['all', 1, 'A', 48, 128, 128, 128]])
                self.assertEqual(sum(c[1] for c in inclusive), evidence['recorded_frames'] + 1)
                self.assertTrue(evidence['appended_final'])


if __name__ == '__main__':
    unittest.main()
