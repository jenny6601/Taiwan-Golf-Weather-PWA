import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import push_cache_snapshot


class PushCacheSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.previous_cwd = os.getcwd()
        os.chdir(self.tempdir.name)

    def tearDown(self):
        os.chdir(self.previous_cwd)
        self.tempdir.cleanup()

    def write_candidate(self, generated_at):
        Path("index.json").write_text(
            json.dumps({"generated_at": generated_at}), encoding="utf-8"
        )

    @staticmethod
    def completed(args, stdout="", returncode=0):
        return subprocess.CompletedProcess(args, returncode, stdout, "")

    def test_newer_snapshot_uses_force_with_lease(self):
        self.write_candidate("2026-11-29T23:00:00+00:00")
        previous = json.dumps({"generated_at": "2026-11-29T22:00:00+00:00"})
        responses = [
            self.completed(["git", "ls-remote"], "abc123 refs/heads/course-cache\n"),
            self.completed(["git", "fetch"]),
            self.completed(["git", "show"], previous),
            self.completed(["git", "push"]),
        ]
        with patch.object(push_cache_snapshot, "run", side_effect=responses) as mocked:
            with patch.object(sys, "argv", ["push_cache_snapshot.py", "course-cache"]):
                with redirect_stdout(io.StringIO()):
                    result = push_cache_snapshot.main()
        self.assertEqual(result, 0)
        push_args = mocked.call_args_list[-1].args[0]
        self.assertIn("--force-with-lease=refs/heads/course-cache:abc123", push_args)

    def test_older_or_equal_snapshot_is_skipped_successfully_without_push(self):
        self.write_candidate("2026-11-29T22:00:00+00:00")
        previous = json.dumps({"generated_at": "2026-11-29T22:00:00+00:00"})
        responses = [
            self.completed(["git", "ls-remote"], "abc123 refs/heads/course-cache\n"),
            self.completed(["git", "fetch"]),
            self.completed(["git", "show"], previous),
        ]
        with patch.object(push_cache_snapshot, "run", side_effect=responses) as mocked:
            with patch.object(sys, "argv", ["push_cache_snapshot.py", "course-cache"]):
                with redirect_stderr(io.StringIO()):
                    result = push_cache_snapshot.main()
        self.assertEqual(result, 0)
        self.assertEqual(mocked.call_count, 3)


if __name__ == "__main__":
    unittest.main()
