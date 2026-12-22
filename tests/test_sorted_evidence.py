"""Numeric evidence queries visit only nearby sorted values."""
import math
import random
import unittest

from test_evidence_lookup_work import check


class CountedValues(list):
    visits = 0

    def __iter__(self):
        for value in super().__iter__():
            self.visits += 1
            yield value

    def __getitem__(self, index):
        self.visits += 1
        return super().__getitem__(index)


class SortedEvidence(unittest.TestCase):
    def test_absent_value_avoids_scanning_every_evidence_number(self):
        evidence = CountedValues(range(100, 4100))
        self.assertFalse(check.supported(5000, 2, evidence))
        self.assertLessEqual(evidence.visits, 20)

    def test_nearby_queries_match_original_numeric_rules(self):
        rng = random.Random(31)
        allowed = [0, -4, 37.25, 0.4321, math.inf, -math.inf, math.nan]
        allowed += [rng.uniform(-500, 500) for _ in range(200)]
        allowed += [rng.random() for _ in range(50)]
        evidence = sorted({v for v in allowed if math.isfinite(v)} |
                          {v * 100 for v in allowed if 0 < v < 1})
        queries = [37.3, 37.30, 43.21, math.inf, -math.inf, math.nan]
        queries += [rng.uniform(-500, 500) for _ in range(250)]
        queries += [v for v in evidence]
        for value in queries:
            for decimals in (0, 1, 2, 4, 8):
                tol = 0.5 * 10 ** -decimals + 1e-9
                expected = any(abs(v-value) <= tol or
                               (0 < v < 1 and abs(v*100-value) <= tol)
                               for v in allowed)
                with self.subTest(value=value, decimals=decimals):
                    self.assertEqual(check.supported(value, decimals, evidence), expected)
