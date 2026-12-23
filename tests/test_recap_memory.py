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
