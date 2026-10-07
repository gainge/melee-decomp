import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from dolphin_queue import Queue, Watcher, build_job, read_json

ENTRY = {"runner": "run_gdb_fixture_v1.ps1", "sha256": "ab" * 32}


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.repo = base / "repo"
        self.scripts = self.repo / "research/target-test/scripts"
        self.scripts.mkdir(parents=True)
        self.registry({"fixture-v1": ENTRY, "manual-v1": ENTRY})
        (self.scripts / "dolphin-launch.ps1").write_text("throw 'Do not execute'\n")
        git(self.repo, "init", "-q")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "init", "--allow-empty")
        git(self.repo, "add", ".")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "registry")
        self.local = self.repo / "research/target-test/local"
        (self.local / "captures/launch-requests").mkdir(parents=True)
        self.queue = Queue(base / "queue")
        self.calls = []
        self.synced = []
        self.exits = {"plan": 0, "capture": 0}

    def registry(self, probes):
        (self.scripts / "launch-probes.json").write_text(json.dumps({"schema_version": 1, "probes": probes}))

    def job(self, probe="fixture-v1", trial="fixture-01", **kwargs):
        options = dict(parameters={"CaseName": "x"}, parameters_file=None, requester="agent-a", note=None)
        options.update(kwargs)
        return build_job(probe, trial, repo=self.repo, local=self.local, **options)

    def launcher(self, command, log):
        stage = log.name
        self.calls.append((stage, command))
        if stage == "capture" and not self.exits["capture"]:
            trial = command[command.index("-Trial") + 1]
            (self.local / "captures" / trial).mkdir(parents=True)
            (self.local / "captures" / trial / "result.json").write_text("{}")
            record = self.local / "dolphin-launcher" / trial
            record.mkdir(parents=True)
            (record / "completion.json").write_text('{"exit": 0}', encoding="utf-8-sig")
        return self.exits[stage]

    def watcher(self, auto_run=("fixture-v1",)):
        return Watcher(self.queue, self.repo, set(auto_run), launcher=self.launcher,
                       sync=lambda job: self.synced.append(job["trial"]) or "tip")

    def test_runs_plan_then_capture_and_records_result(self):
        self.queue.submit(self.job())
        self.assertTrue(self.watcher().step())
        state, path = self.queue.find("fixture-01")
        job = read_json(path)
        self.assertEqual(state, "done")
        self.assertEqual([stage for stage, _ in self.calls], ["plan", "capture"])
        self.assertEqual(self.calls[0][1][-1], "-Plan")
        self.assertIn("fixture-01-queue.json", self.calls[1][1])
        self.assertTrue(job["outcome"]["result"].endswith("captures/fixture-01/result.json"))
        self.assertEqual(job["outcome"]["completion"], {"exit": 0})
        params = self.local / "captures/launch-requests/fixture-01-queue.json"
        self.assertEqual(json.loads(params.read_text()), {"CaseName": "x"})
        self.assertEqual(self.synced, [])

    def test_plan_failure_skips_capture(self):
        self.exits["plan"] = 1
        self.queue.submit(self.job())
        self.watcher().step()
        state, path = self.queue.find("fixture-01")
        self.assertEqual(state, "failed")
        self.assertEqual([stage for stage, _ in self.calls], ["plan"])
        self.assertIn("-Plan failed", read_json(path)["error"])

    def test_capture_without_result_fails(self):
        self.exits["capture"] = 1
        self.queue.submit(self.job())
        self.watcher().step()
        self.assertEqual(self.queue.find("fixture-01")[0], "failed")

    def test_unlisted_probe_is_held_until_approved(self):
        self.queue.submit(self.job(probe="manual-v1"))
        self.assertFalse(self.watcher().step())
        state, path = self.queue.find("fixture-01")
        self.assertEqual(state, "held")
        self.assertEqual(self.calls, [])
        job = read_json(path)
        job["approved"] = {"by": "user"}
        self.queue.move(job, "held", "pending")
        self.assertTrue(self.watcher().step())
        self.assertEqual(self.queue.find("fixture-01")[0], "done")

    def test_registry_mismatch_syncs_then_fails_if_still_different(self):
        self.queue.submit(self.job())
        self.registry({})
        self.watcher().step()
        state, path = self.queue.find("fixture-01")
        self.assertEqual((state, self.synced), ("failed", ["fixture-01"]))
        self.assertIn("Land the runner registration", read_json(path)["error"])
        self.assertEqual(self.calls, [])

    def test_trials_are_single_use_and_fifo(self):
        self.queue.submit(self.job(trial="fixture-02"))
        self.queue.submit(self.job(trial="fixture-01"))
        with self.assertRaisesRegex(ValueError, "fresh trial"):
            self.queue.submit(self.job(trial="fixture-01"))
        self.watcher().step()
        self.assertEqual(self.queue.find("fixture-02")[0], "done")
        self.assertEqual(self.queue.find("fixture-01")[0], "pending")

    def test_interrupted_job_fails_on_recovery(self):
        self.queue.submit(self.job())
        self.queue.move(self.queue.pending()[0], "pending", "running")
        self.watcher().recover()
        state, path = self.queue.find("fixture-01")
        self.assertEqual(state, "failed")
        self.assertIn("fresh trial", read_json(path)["error"])

    def test_missing_launcher_fails_without_running(self):
        self.queue.submit(self.job())
        (self.scripts / "dolphin-launch.ps1").unlink()
        self.watcher().step()
        state, path = self.queue.find("fixture-01")
        self.assertEqual((state, self.calls), ("failed", []))
        self.assertIn("No launcher", read_json(path)["error"])

    def test_submit_validation(self):
        with self.assertRaisesRegex(ValueError, "not registered"):
            self.job(probe="missing-v1")
        with self.assertRaisesRegex(ValueError, "Trial"):
            self.job(trial="Bad_Trial")
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.job(parameters=None, parameters_file="absent.json")
        self.registry({"fixture-v1": ENTRY, "manual-v1": ENTRY, "dirty-v1": ENTRY})
        with self.assertRaisesRegex(ValueError, "not committed"):
            self.job(probe="dirty-v1")


if __name__ == "__main__":
    unittest.main()
