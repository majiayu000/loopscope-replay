"""Run the CLI chain in an ASCII locale as well as UTF-8 mode."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class UnicodePipeline(unittest.TestCase):
    def test_checker_prints_utf8_diagnostics_in_an_ascii_locale(self):
        # Text budgets only warn; a localized message must not turn that into a failure.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, article = root / "run.json", root / "article.json"
            report.write_text(json.dumps({"steps": []}), encoding="utf-8")
            env = {**os.environ, "LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0",
                   "PYTHONIOENCODING": "ascii:strict"}
            for headline, status, expected in [
                ("文字核对完成。" * 10, 0, "warning: headline:"),
                ("已核对 9876 段文字。", 1, "not found in run.json"),
            ]:
                with self.subTest(headline=headline):
                    article.write_text(json.dumps({"title": "核对", "lang": "zh-CN", "headline": headline,
                                                   "summary": {"task": "核对文字", "result": "已检查"}}),
                                       encoding="utf-8")
                    result = subprocess.run([sys.executable, SCRIPTS / "check.py", report, article],
                                            capture_output=True, env=env)
                    output = result.stdout.decode("utf-8")
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIn(expected, output)
                    self.assertIn("核对", output)
                    self.assertNotIn(b"Traceback", result.stderr)

    def test_unicode_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            src = home / ".claude/projects/fixture/sample.jsonl"
            src.parent.mkdir(parents=True)
            report, notes, html = home / "run.json", home / "article.json", home / "index.html"
            rows = [
                {"type": "user", "timestamp": "2026-01-01T00:00:00Z", "cwd": tmp,
                 "message": {"content": "核对 café 的两行文字"}},
                *[{"type": "assistant", "timestamp": f"2026-01-01T00:00:0{i}Z",
                   "message": {"id": f"m{i}", "model": "example", "stop_reason": "end_turn",
                               "usage": {"input_tokens": 5, "output_tokens": 1},
                               "content": [{"type": "text", "text": word}]}}
                  for i, word in enumerate(["第一行", "第二行"], 1)],
            ]
            story = {
                "lang": "zh-CN", "date": "2026-01-01", "title": "双行回放",
                "headline": "已完成文字核对。",
                "summary": {"task": "核对文字", "result": "两行都已检查"},
                "phases": [{"title": "阅读", "steps": [1, 1]}, {"title": "确认", "steps": [2, 2]}],
            }

            def run(mode, encoding):
                env = {**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": "", "LC_ALL": "C", "PYTHONUTF8": mode,
                       "PYTHONCOERCECLOCALE": "0"}
                src.write_text("\r\n".join(json.dumps(row, ensure_ascii=False) for row in rows),
                               encoding=encoding)
                notes.write_text(json.dumps(story, ensure_ascii=False), encoding=encoding)

                def invoke(tool, *args):
                    result = subprocess.run([sys.executable, SCRIPTS / tool, *args],
                                            capture_output=True, env=env)
                    self.assertEqual(result.returncode, 0, (tool, result.stderr[-400:]))
                    return result.stdout

                invoke("extract.py", src, "--no-git-identity", "-o", report)
                invoke("check.py", report, notes)
                invoke("build.py", report, notes, "-o", html)
                selected, = json.loads(invoke("sessions.py", "--json", "--agent", "claude"))
                listing = invoke("sessions.py", "--agent", "claude").decode("utf-8")
                self.assertIn("核对 café 的两行文字", listing)
                self.assertIn(str(src), listing)
                document = html.read_text(encoding="utf-8")
                payload = document.split('id="run-data" type="application/json">')[1].split("</script>")[0]
                self.assertEqual(json.loads(payload), json.loads(report.read_bytes()))
                self.assertEqual(selected["prompt"], "核对 café 的两行文字")
                self.assertIn("第二行", document)
                return report.read_bytes(), html.read_bytes()

            normal = run("1", "utf-8")
            self.assertEqual(run("0", "utf-8-sig"), normal)
            self.assertEqual(run("0", "utf-8"), normal)


if __name__ == "__main__":
    unittest.main()
