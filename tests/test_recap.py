"""Check which facts the player can support without looking at private logs."""
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/build.py"
spec = importlib.util.spec_from_file_location("loopscope_build", SCRIPT)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def review(*events):
    steps = []
    for i, event in enumerate(events, 1):
        edits = [{"path": "example.py"}] if "edit" in event else []
        commands = [{"cmd": cmd, "exit_code": code} for cmd, code in event.items() if cmd != "edit"]
        steps.append({"step": i, "calls": [{"commands": commands, "edits": edits}]})
    return build.test_recap({"steps": steps})


class RecapTests(unittest.TestCase):
    def test_exact_retry_and_separate_suite(self):
        recap = review({"pytest -k rows": 0}, {"pytest -k rows": 1}, {"edit": True},
                       {"pytest -k rows": 0}, {"pytest": 0})
        self.assertEqual(recap["state"], "repeat")
        self.assertEqual([(x["step"], x["role"]) for x in recap["points"]],
                         [(1, "earlier"), (2, "failed"), (3, "edit"), (4, "repeat")])

    def test_different_suite_is_not_a_retry(self):
        recap = review({"pytest -k rows": 1}, {"edit": True}, {"pytest -k parser": 0})
        self.assertEqual(recap["state"], "different")
        self.assertEqual(recap["points"][-1]["role"], "different")

    def test_failed_retry_and_missing_results(self):
        self.assertEqual(review({"pytest": 1}, {"pytest": 0}, {"pytest": 2})["state"], "failed")
        self.assertEqual(review({"pytest": 1}, {"pytest": None})["state"], "unknown")
        self.assertEqual(review({"edit": True}, {"pytest": None})["state"], "unknown")

    def test_nextest_run_and_its_alias_are_execution(self):
        for cmd in ("cargo nextest run -p parser", "cargo nextest r -p parser"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({cmd: 1}, {cmd: 0})["state"], "repeat")

    def test_later_edit_invalidates_old_result(self):
        recap = review({"pytest": 1}, {"edit": True}, {"pytest": 0}, {"edit": True})
        self.assertEqual(recap["state"], "unverified")
        self.assertEqual([x["step"] for x in recap["points"]], [1, 4])

    def test_no_order_assumed_within_a_step(self):
        self.assertEqual(review({"edit": True, "pytest": 0})["state"], "unverified")
        self.assertEqual(review({"pytest": 1, "go test": 0})["state"], "failed")

    def test_edits_without_failure(self):
        self.assertEqual(review({"edit": True}, {"python3 -m unittest": 0})["state"], "test")
        self.assertEqual(review({"edit": True})["state"], "unverified")

    def test_irrelevant_commands_are_ignored(self):
        self.assertIsNone(review({"git status": 1}, {"echo pytest": 0}, {"pytest || true": 0}))
        self.assertIsNone(review({"pytest": 0}))
        self.assertIsNone(review())
