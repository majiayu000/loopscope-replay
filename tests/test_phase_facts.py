"""Stage evidence should not require separate scans for commands and edits."""
import unittest

from test_recap import build


class CountedSteps(list):
    visits = 0

    def __iter__(self):
        for step in super().__iter__():
            self.visits += 1
            yield step


def call(commands, paths=()):
    return {"commands": [{"cmd": cmd, "exit_code": code} for cmd, code in commands],
            "edits": [{"path": path} for path in paths]}


class PhaseFacts(unittest.TestCase):
    def test_single_scan_counts_only_commands_and_unique_edits_in_range(self):
        steps = CountedSteps([
            {"step": 1, "calls": [call([("pytest", 1)], ["outside"])]},
            {"step": 3, "calls": [call([("pytest", 1), ("echo done", 0)], ["a"]),
                                  call([("go test", None)], ["a", "b"])]},
            {"step": 4, "calls": [call([("echo status", 2)]), call([], ["b"])]},
            {"step": 7, "calls": [call([("pytest", 0)])]},
        ])
        self.assertEqual(build.phase_facts({"steps": steps}, 3, 4),
                         {"commands": 4, "edits": 2, "failed": 2, "tests": 2,
                          "last_failed": True, "unknown": 1})
        self.assertLessEqual(steps.visits, len(steps))

    def test_no_command_or_unknown_result_is_not_a_final_failure(self):
        run = {"steps": [{"step": 1, "calls": [call([], ["a"])]},
                         {"step": 2, "calls": [call([("pytest", 1), ("pytest", None)])]}]}
        self.assertEqual(build.phase_facts(run, 1, 1),
                         {"commands": 0, "edits": 1, "failed": 0, "tests": 0,
                          "last_failed": False, "unknown": 0})
        self.assertIs(build.phase_facts(run, 1, 2)["last_failed"], False)
