"""Check numeric evidence in natural Chinese text with no word separators."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, article, extract, run


class ChineseCounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        session = Path(tmp.name) / "synthetic.jsonl"
        fixture = (FIX / "codex.jsonl").read_text(encoding="utf-8")
        session.write_text(fixture.replace("Fixed the parser.", "找到963条结果"), encoding="utf-8")
        status, _, self.run_path = extract(session, tmp.name)
        self.assertEqual(status.returncode, 0, status.stderr)

    def check(self, body):
        path = self.run_path.with_name("article.json")
        data = article(lang="zh-CN", steps={"1": {"title": "检查结果", "body": body}})
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return run("check.py", self.run_path, path)

    def test_missing_counts_are_reported_at_the_step(self):
        cases = [("读了20,500行", "20,500"), ("运行了964次", "964"),
                 ("用了37.25秒", "37.25"), ("读了963行共37.25秒", "37.25")]
        for claim, unsupported in cases:
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"steps.1.body: {unsupported!r} not found in run.json", result.stdout)

    def test_chinese_log_evidence_and_existing_exemptions(self):
        for claim in ("记录数：963 条", "共963条", "读了20,000行", "运行了2次",
                      "检查Python975和run_975", "参考https://example.invalid/v975", "查看`读了975条`"):
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 0, result.stdout)
