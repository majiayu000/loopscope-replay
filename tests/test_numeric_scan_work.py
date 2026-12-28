"""Numeric evidence need not scan digit-free text with the full matcher."""
import random
import re
import sys
import unittest
from unittest.mock import patch

from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import check
finally:
    sys.path.pop(0)


class NumericScanWork(unittest.TestCase):
    def test_digit_free_evidence_skips_full_matcher(self):
        texts = [
            "Ordinary plain text describing the finished work. " * 1000,
            "记录普通生成结果并检查报告。" * 1000,
            "Symbols ½ Ⅳ² ✨ −.,—",  # numeric-looking but not Unicode decimal digits
            "",
        ]
        with patch.object(check, "NUMBER", wraps=check.NUMBER) as matcher:
            for value in texts:
                self.assertEqual(list(check.evidence_numbers(value)), [])
            self.assertEqual(matcher.finditer.call_count, 0)

    def test_matches_preserve_original_groups_and_offsets(self):
        rng = random.Random(1877)
        pieces = ["abc", " ", "\n", "测试", "读了", "行", "963", "2", ".25", "9.4e-2",
                  "−", "+", "$", "20,500", "٣٤", "１２", "²", "Ⅴ", "𠀀", "é", "😀",
                  "Python312", "run_975", "https://example.invalid/v975", "\uf900", "\u3400"]
        fixtures = pieces + ["读了963行共37.25秒", "a\u4e002", "１２e٣", "abc999"]
        fixtures += ["".join(rng.choices(pieces, k=rng.randrange(0, 25))) for _ in range(1500)]
        for text in fixtures:
            normalized = re.sub(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", " ", text)
            expected = [(m.span(), m.groups(), m.group(0)) for m in check.NUMBER.finditer(normalized)]
            result = [(m.span(), m.groups(), m.group(0)) for m in check.evidence_numbers(text)]
            self.assertEqual(result, expected, repr(text))
