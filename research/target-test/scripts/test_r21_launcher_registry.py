import json
from pathlib import Path
import tempfile
import unittest

from register_r21_probe import register


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.scripts = Path(self.temp.name)
        self.registry = self.scripts / "r21-launch-probes.json"
        self.registry.write_text('{"schema_version":1,"probes":{}}')
        self.runner = self.scripts / "run_gdb_fixture_v1.ps1"
        self.runner.write_text("# r21_stable_support_v1.ps1\nthrow 'Do not execute'\n")

    def test_registration_and_idempotence(self):
        self.assertEqual(register(self.scripts, self.runner.name), ("fixture-v1", True))
        saved = self.registry.read_bytes()
        self.assertEqual(register(self.scripts, self.runner.name), ("fixture-v1", False))
        self.assertEqual(saved, self.registry.read_bytes())
        self.assertEqual(json.loads(saved)["probes"]["fixture-v1"]["runner"], self.runner.name)

    def test_changed_runner_cannot_refresh_identity(self):
        register(self.scripts, self.runner.name)
        saved = self.registry.read_bytes()
        self.runner.write_text("# r21_stable_support_v1.ps1\nthrow 'Changed'\n")
        with self.assertRaisesRegex(ValueError, "new version"):
            register(self.scripts, self.runner.name)
        self.assertEqual(saved, self.registry.read_bytes())

    def test_paths_and_unversioned_names_reject(self):
        for name in ("../run_gdb_fixture_v1.ps1", "/run_gdb_fixture_v1.ps1", "run_gdb_fixture.ps1"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                register(self.scripts, name)

    def test_unrelated_script_and_symlink_reject(self):
        self.runner.write_text("throw 'Unrelated'\n")
        with self.assertRaisesRegex(ValueError, "stable"):
            register(self.scripts, self.runner.name)
        link = self.scripts / "run_gdb_link_v1.ps1"
        link.symlink_to(self.runner)
        with self.assertRaisesRegex(ValueError, "regular"):
            register(self.scripts, link.name)

    def test_registration_does_not_break_other_lock(self):
        lock = self.scripts / ".r21-launch-probes.lock"
        lock.write_text("another registration")
        with self.assertRaisesRegex(ValueError, "locked"):
            register(self.scripts, self.runner.name)
        self.assertEqual(lock.read_text(), "another registration")


if __name__ == "__main__":
    unittest.main()
