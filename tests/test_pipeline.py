"""End-to-end tests on synthetic logs: extract → check → build.

Run: python3 -m unittest discover -s tests
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "loopscope" / "skills" / "loopscope" / "scripts"
FIX = Path(__file__).resolve().parent / "fixtures"


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)


def extract(fixture, tmp, repo="/Users/alice/proj"):
    out = Path(tmp) / "run.json"
    res = run("extract.py", FIX / fixture, "--repo", repo, "--home", "/Users/alice", "--no-git-identity",
              "--redact", "Alice Example", "-o", out)
    return res, (json.loads(out.read_text()) if out.exists() else None), out


def article(**over):
    a = {
        "lang": "en", "title": "Codex fixed the parser", "date": "2026-01-01",
        "headline": "Codex fixed the parser after one failing test run.",
        "summary": {"task": "Fix the parser.", "result": "The parser was fixed and the tests pass."},
        "phases": [{"title": "Reproduce", "body": "Ran the tests.", "steps": [1, 2]},
                   {"title": "Fix and confirm", "body": "Edited the parser.", "steps": [3, 4]}],
        "steps": {"1": {"title": "Run the tests", "body": "The first call read 20,000 tokens."}},
    }
    a.update(over)
    return a


class CodexExtract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.res, self.run, self.path = extract("codex.jsonl", self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_steps_turns_and_prompts(self):
        self.assertEqual(self.res.returncode, 0, self.res.stderr)
        d = self.run["derived"]
        self.assertEqual(d["steps"], 4)
        self.assertEqual([t["prompt"] for t in d["turns"]], ["Fix the parser in /repo", "Now run the tests again"])
        self.assertEqual(self.run["task"], "Fix the parser in /repo")
        self.assertEqual(d["active_s"], 31.0)          # 20 s + 11 s, not the hour between turns
        self.assertEqual(self.run["status"], "finished")
        self.assertFalse(self.run["automated"])

    def test_costs_and_server_miss(self):
        d = self.run["derived"]
        self.assertAlmostEqual(d["cost_usd"]["total"], 0.0748 + 0.0178 + 0.089 + 0.0172, places=4)
        events = {s["step"]: s["cache_event"] for s in self.run["steps"] if s["cache_event"]}
        self.assertEqual(events[1]["type"], "cold_start")
        self.assertEqual(events[3]["type"], "server_miss")
        self.assertAlmostEqual(events[3]["extra_cost_usd"], 0.0756, places=4)
        self.assertNotIn(4, events)                      # an hour-long gap, yet the cache still hit

    def test_commands_edits_and_redaction(self):
        d = self.run["derived"]
        self.assertEqual(d["failed_commands"], 1)
        self.assertEqual((d["files_edited"], d["lines_added"], d["lines_removed"]), (1, 2, 1))
        cmds = [m for s in self.run["steps"] for c in s["calls"] for m in c["commands"]]
        personal = next(m for m in cmds if "notes.md" in m["cmd"])
        self.assertIsNone(personal["output"])            # file outside the repo: size only
        text = self.path.read_text()
        self.assertNotIn("/Users/alice", text)
        self.assertNotIn("secret plans", text)
        self.assertIn("/repo/src/parser.rs", text)
        self.assertNotIn("AB12CD34EF", text)              # signing identity with team ID
        self.assertNotIn("Alice Example", text)           # --redact
        self.assertIn("<signing identity>", text)

    def test_refuses_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            res, data, _ = extract("codex_email.jsonl", tmp)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("possible secret or email", res.stderr)
        self.assertIsNone(data)


class ClaudeExtract(unittest.TestCase):
    def test_incomplete_pricing_keeps_replay_without_a_partial_total(self):
        for missing in ("model", "usage", "all_usage", "output_tokens"):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as tmp:
                rows = [json.loads(line) for line in (FIX / "claude.jsonl").read_text().splitlines()]
                for row in rows:
                    if row["type"] == "assistant" and (missing == "all_usage" or row["message"]["id"] == "m2"):
                        if missing == "output_tokens":
                            row["message"]["usage"].pop(missing)
                        else:
                            row["message"].pop("model" if missing == "model" else "usage")
                session = Path(tmp) / "sample.jsonl"
                session.write_text("\n".join(map(json.dumps, rows)))
                result, replay, _ = extract(session, tmp)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(replay["derived"]["steps"], 3)
                self.assertIsNone(replay["steps"][1]["cost_usd"])
                if missing != "all_usage":
                    self.assertGreater(replay["steps"][0]["cost_usd"], 0)
                for key in ("cost_usd", "cost_pct", "token_pct"):
                    self.assertNotIn(key, replay["derived"])

    def test_metadata_can_arrive_across_fragments_of_one_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = [json.loads(line) for line in (FIX / "claude.jsonl").read_text().splitlines()]
            first, second = [row["message"] for row in rows if row.get("message", {}).get("id") == "m1"]
            first.pop("model")
            first["usage"].pop("output_tokens")
            second["usage"].pop("input_tokens")
            session = Path(tmp) / "fragments.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)))
            result, replay, _ = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(replay["steps"][0]["model"], second["model"])
            self.assertEqual(replay["derived"]["steps"], 3)
            self.assertGreater(replay["derived"]["cost_usd"]["total"], 0)
            self.assertNotIn("_usage_fields", replay["steps"][0])

    def test_explicit_zero_usage_is_not_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = [json.loads(line) for line in (FIX / "claude.jsonl").read_text().splitlines()]
            for row in rows:
                if row["type"] == "assistant":
                    row["message"]["usage"] = {"input_tokens": 0, "output_tokens": 0}
            session = Path(tmp) / "zero.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)))
            result, replay, _ = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(replay["derived"]["cost_usd"]["total"], 0)
            self.assertTrue(all(value == 0 for value in replay["derived"]["token_pct"].values()))

    def test_dedup_cache_writes_and_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            res, r, _ = extract("claude.jsonl", tmp)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(r["agent"], "Claude Code")
        d = r["derived"]
        self.assertEqual(d["steps"], 3)                  # m1 is logged twice but is one API call
        s1 = r["steps"][0]
        self.assertEqual((s1["input"], s1["cached"], s1["write_1h"]), (14002, 10000, 4000))
        self.assertAlmostEqual(s1["cost_usd"], (2 * 4 + 10000 * 0.2 + 4000 * 8 + 300 * 20) / 1e6, places=6)
        self.assertGreater(d["cost_usd"]["cache_write"], d["cost_usd"]["fresh"])
        self.assertEqual(d["failed_commands"], 1)
        self.assertEqual((d["files_edited"], d["lines_added"], d["lines_removed"]), (1, 1, 1))
        self.assertEqual(d["turns"][0]["prompt"], "Explain the build failure")
        self.assertEqual(r["context"][0]["label"], "attachment.skill_listing")
        self.assertEqual(r["status"], "unfinished")    # last line has no end_turn and the file is old


class CheckAndBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        _, _, self.run_path = extract("codex.jsonl", self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, art):
        path = Path(self.tmp.name) / "article.json"
        path.write_text(json.dumps(art))
        return run("check.py", self.run_path, path), path

    def test_good_article_passes_and_builds(self):
        res, path = self.check(article())
        self.assertEqual(res.returncode, 0, res.stdout)
        out = Path(self.tmp.name) / "index.html"
        built = run("build.py", self.run_path, path, "-o", out)
        self.assertEqual(built.returncode, 0, built.stderr)
        page = out.read_text()
        self.assertNotRegex(page, r"__[A-Z_]+__")
        self.assertIn('class="dot retried"', page)       # stage 1 had a failure, the session moved on
        self.assertNotRegex(page, r"https?://(?!github\.com)[^\"'\s]+\.(js|css)")

    def test_player_title_checks_backticked_prices_as_plain_text(self):
        result, _ = self.check(article(player_title="Estimate `$123.4567`"))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("player_title: '$123.4567' is too precise", result.stdout)
        self.assertIn("player_title: '$123.4567' not found", result.stdout)

        control, _ = self.check(article(
            player_title="Estimate `$1.23`",
            external=[{"value": 1.23, "source": "fixture"}],
        ))
        self.assertEqual(control.returncode, 0, control.stdout)

    def test_plain_step_titles_and_context_labels_check_literal_prices(self):
        for field, make in (
            ("steps.1.title", lambda v: {"steps": {"1": {"title": v}}}),
            ("labels.demo", lambda v: {"labels": {"demo": v}}),
        ):
            with self.subTest(field=field):
                result, _ = self.check(article(**make("Estimate `$123.4567`")))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(f"{field}: '$123.4567' is too precise", result.stdout)
                self.assertIn(f"{field}: '$123.4567' not found", result.stdout)
                control, _ = self.check(article(
                    external=[{"value": 1.23, "source": "fixture"}], **make("Estimate `$1.23`")))
                self.assertEqual(control.returncode, 0, control.stdout)

    def test_same_price_is_literal_in_a_label_but_example_code_in_a_step_body(self):
        result, _ = self.check(article(
            labels={"demo": "Estimate `$123.4567`"},
            steps={"1": {"body": "Example `$123.4567`; measured 976 rows."}},
        ))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("labels.demo: '$123.4567' is too precise", result.stdout)
        self.assertIn("labels.demo: '$123.4567' not found", result.stdout)
        self.assertNotIn("steps.1.body: '$123.4567'", result.stdout)
        self.assertIn("steps.1.body: '976' not found", result.stdout)

    def test_replay_preserves_template_like_text_and_missing_results(self):
        log = json.loads(self.run_path.read_text())
        text = '</script><b>__TESTS__ __FLOW__</b>'
        log['steps'][0]['messages'] = [text]
        cmds = log['steps'][0]['calls'][0]['commands']
        cmds[0]['exit_code'] = None
        cmds.append({**cmds[0], 'cmd': 'echo pytest', 'exit_code': 0})
        cmds.append({**cmds[0], 'cmd': 'pytest || true', 'exit_code': 0})
        self.run_path.write_text(json.dumps(log))
        _, path = self.check(article(title='Literal __TITLE__'))
        out = path.with_suffix('.html')
        built = run('build.py', self.run_path, path, '-o', out)
        self.assertEqual(built.returncode, 0, built.stderr)
        page = out.read_text()
        self.assertNotIn(text, page)
        self.assertIn('<title>Literal __TITLE__</title>', page)
        payload = page.split('id="run-data" type="application/json">')[1].split('</script>')[0]
        self.assertEqual(json.loads(payload)['steps'][0]['messages'], [text])
        tests = json.loads(page.split('const tests = ')[1].split(';')[0])
        self.assertEqual([x for x in tests if x[0] == 1], [[1, None]])
        self.assertIn('No result', page)

    def test_nextest_discovery_does_not_count_as_test_execution(self):
        log = json.loads(self.run_path.read_text())
        for step, cmd, code in zip(log["steps"], (
            "cargo nextest run", "cargo nextest list",
            "cargo nextest archive --archive-file tests.tar.zst", "cargo nextest --version",
        ), (1, 0, 0, 0)):
            step["calls"] = [{"commands": [{"cmd": cmd, "exit_code": code}], "edits": []}]
        self.run_path.write_text(json.dumps(log))
        _, path = self.check(article())
        out = path.with_suffix(".html")
        built = run("build.py", self.run_path, path, "-o", out)
        self.assertEqual(built.returncode, 0, built.stderr)
        page = out.read_text()
        recap = json.loads(page.split("const recap = ")[1].split(";")[0])
        self.assertEqual(recap, {"points": [{"step": 1, "role": "failed", "code": 1}], "state": "failed"})
        tests = json.loads(page.split("const tests = ")[1].split(";")[0])
        self.assertEqual(tests, [[1, 1]])
        self.assertIn("1 test run", page)
        self.assertNotIn("2 test runs", page)

    def test_synthetic_replay_is_reproducible(self):
        demo = ROOT / 'examples' / 'csv-replay'
        log, story = demo / 'run.json', demo / 'article.json'
        checked = run('check.py', log, story)
        self.assertEqual(checked.returncode, 0, checked.stdout)
        out = Path(self.tmp.name) / 'replay.html'
        built = run('build.py', log, story, '-o', out)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertEqual(out.read_bytes(), (demo / 'index.html').read_bytes())
        self.assertTrue(json.loads(log.read_text()).get('synthetic'))
        page = out.read_text()
        self.assertIn('模拟演示', page)
        self.assertIn('id="share"', page)
        self.assertIn('id="seek"', page)
        self.assertIn('const tests = [[4, 1], [6, 0], [9, 1], [12, 0], [13, 0]]', page)

    def test_rejects_made_up_number(self):
        res, _ = self.check(article(steps={"1": {"title": "Run the tests", "body": "It read 20,500 tokens."}}))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("20,500", res.stdout)

    def test_requires_headline_and_plain_story(self):
        res, _ = self.check(article(headline="", summary={"task": "Fix the parser.", "result": "Cache hit 90%."}))
        self.assertIn("headline: missing", res.stdout)
        self.assertIn("is jargon", res.stdout)

    def test_story_requires_visible_text_in_each_required_field(self):
        res, _ = self.check(article(headline=" \t ", summary={"task": "\n", "result": "\u3000"}))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for field in ("headline", "summary.task", "summary.result"):
            self.assertIn(f"{field}: missing", res.stdout)

        res, _ = self.check(article(headline="  Parser repaired.  ",
                                    summary={"task": "\tFix the parser.", "result": "Done.\n"}))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_story_reports_non_text_values_at_their_fields(self):
        for fields, where in (({"headline": 123}, "headline"), ({"summary": []}, "summary"),
                              ({"summary": {"task": None, "result": "Done."}}, "summary.task"),
                              ({"summary": {"task": "Review.", "result": True}}, "summary.result")):
            with self.subTest(where=where):
                res, _ = self.check(article(**fields))
                self.assertEqual(res.returncode, 1)
                self.assertIn(f"{where}: expected", res.stderr)
                self.assertNotIn("Traceback", res.stderr)

    def test_rejects_overprecise_money(self):
        res, _ = self.check(article(steps={"1": {"title": "Run", "body": "It cost $0.074800."}}))
        self.assertIn("too precise", res.stdout)

    def test_rejects_bad_stage_ranges(self):
        res, _ = self.check(article(phases=[{"title": "A", "body": "", "steps": [2, 3]},
                                            {"title": "B", "body": "", "steps": [3, 9]}]))
        self.assertIn("phases[1].steps", res.stdout)


if __name__ == "__main__":
    unittest.main()
