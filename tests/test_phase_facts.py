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

    def test_flow_indexes_ordered_steps_once_and_keeps_exact_cards(self):
        steps = CountedSteps([
            {"step": n, "calls": [call([("pytest", n % 3), ("echo", None)], [str(n % 4)])]}
            for n in range(1, 129)
        ])
        phases = [{"title": str(i), "steps": [i * 8 + 1, i * 8 + 8]} for i in range(16)]
        phases += [{"title": "overlap", "steps": [11, 33]}, {"title": "empty", "steps": [300, 301]}]
        article = {"phases": phases}
        expected = build.flow(article, {"steps": list(steps)}, False)
        steps.visits = 0
        actual = build.flow(article, {"steps": steps}, False)
        self.assertEqual(actual, expected)
        self.assertLessEqual(steps.visits, len(steps))

    def test_flow_keeps_original_command_order_for_unsorted_steps(self):
        steps = [{"step": n, "calls": [call([("pytest", code)])]}
                 for n, code in [(2, 1), (1, 0), (2, None)]]
        result = build.flow({"phases": [{"title": "Stage", "steps": [1, 2]}]}, {"steps": steps}, False)
        self.assertIn('class="dot retried"', result)
        self.assertIn("1 failed", result)
        self.assertIn("3 test runs", result)
