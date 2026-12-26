"""A long repeated test history needs no second list of result tuples."""
import tracemalloc
import unittest
from test_recap import build


class RecapMemory(unittest.TestCase):
    def test_many_later_tests_keep_only_the_selected_evidence(self):
        n = 20000
        def step(number, cmd, code, edited=False):
            return {"step": number, "calls": [{"commands": [{"cmd": cmd, "exit_code": code}],
                                               "edits": [{"path": "sample.py"}] if edited else []}]}
        rows = [step(1, "pytest -k sample", 0), step(2, "pytest -k sample", 1)]
        rows += [step(i, "pytest", 0, i == 3) for i in range(3, n+3)]
        rows.insert(-1, step(n+1, "pytest -k sample", 0))
        tracemalloc.start()
        try:
            result = build.test_recap({"steps": rows}, classify=lambda cmd: True)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result, {"state": "repeat", "points": [
            {"step": 1, "role": "earlier", "code": 0}, {"step": 2, "role": "failed", "code": 1},
            {"step": 3, "role": "edit"}, {"step": n+1, "role": "repeat", "code": 0}]})
        # One list of test tuples is currently needed for identifying the last failure.
        # No second list proportional to all the subsequent results is needed.
        self.assertLess(peak, 77*n, f"retained peak: {peak} bytes")

    def test_long_history_uses_bounded_selection_scratch(self):
        # Include a same-step result, repeated command, and a different newer
        # suite; the latest eligible exact repeat still wins.
        n = 24000
        def step(number, commands=(), edited=False):
            return {"step": number, "calls": [{"commands": [
                {"cmd": cmd, "exit_code": code} for cmd, code in commands],
                "edits": [{"path": "sample.py"}] if edited else []}]}
        rows = [step(1, [("pytest -k example", 0)]),
                step(2, [("pytest -k example", 1), ("pytest -k example", 0)]),
                step(3, edited=True)]
        rows += [step(i, [("pytest", 0)]) for i in range(4, n + 4)]
        rows += [step(n + 4, [("pytest -k example", None)]),
                 step(n + 5, [("pytest", 0)])]
        tracemalloc.start()
        try:
            result = build.test_recap({"steps": rows}, classify=lambda cmd: True)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result, {"state": "unknown", "points": [
            {"step": 1, "role": "earlier", "code": 0},
            {"step": 2, "role": "failed", "code": 1},
            {"step": 3, "role": "edit"},
            {"step": n + 4, "role": "repeat", "code": None}]})
        self.assertLess(peak, 32_000, f"selection peak: {peak} bytes")

    def test_unsorted_steps_preserve_recorded_ties_and_strict_step_bounds(self):
        def step(n, command, code, edit=False):
            return {"step": n, "calls": [
                {"commands": [{"cmd": command, "exit_code": code}],
                 "edits": [{"path": "sample.py"}] if edit else []}]}
        rows = [
            step(9, "pytest", 0),  # later by step number, earlier by recording
            step(2, "pytest", 0),
            step(5, "pytest", 1),
            step(5, "pytest", 0),  # same step cannot establish a retry
            step(3, "pytest", None),  # latest earlier result is unknown
            step(7, "echo done", 0, edit=True),
            step(8, "go test", 0),
            step(4, "echo done", 0, edit=True),  # last recorded edit
        ]
        self.assertEqual(build.test_recap({"steps": rows}), {"state": "repeat", "points": [
            {"step": 5, "role": "failed", "code": 1},
            {"step": 9, "role": "repeat", "code": 0}]})

    def test_nonzero_suffix_is_not_classified_twice(self):
        from functools import lru_cache

        def step(n, cmd, code, edit=False):
            return {"step": n, "calls": [{"commands": [{"cmd": cmd, "exit_code": code}],
                                          "edits": [{"path": "sample.py"}] if edit else []}]}
        n = 1500
        tail = [step(i + 5, f"echo information-{i}", 1) for i in range(n)]
        for has_failure in (False, True):
            with self.subTest(has_failure=has_failure):
                rows = [step(1, "pytest", 0), step(2, "pytest", 1 if has_failure else 0),
                        step(3, "echo edit", 0, edit=True), step(4, "pytest", 0)] + tail
                # Both the first and selection scans can see these nonzero
                # informational commands after the failure (or in a history
                # with no failed test); a bounded classifier cache cannot
                # retain all distinct strings.
                original = build.runs_tests
                seen = {}
                @lru_cache(maxsize=256)
                def classify(cmd):
                    seen[cmd] = seen.get(cmd, 0) + 1
                    return original(cmd)
                result = build.test_recap({"steps": rows}, classify)
                self.assertEqual(result["state"], "repeat" if has_failure else "test")
                self.assertEqual(result["points"][-1]["step"], 4)
                self.assertEqual(sum(seen.get(f"echo information-{i}", 0) for i in range(n)), n)
                self.assertTrue(all(seen.get(f"echo information-{i}") == 1 for i in range(n)))
