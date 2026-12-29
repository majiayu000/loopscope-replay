#!/usr/bin/env python3
"""Render run.json + article.json into one self-contained HTML page.

Usage: python3 build.py RUN.json ARTICLE.json -o index.html
"""
import argparse
import html
import json
import math
import re
import shlex
from bisect import bisect_left, bisect_right
from datetime import date
from functools import lru_cache
from pathlib import Path

ASSET = Path(__file__).resolve().parent.parent / "assets" / "player.html"
WIDGETS = {"context": '<div class="bars" id="context-bars"></div>', "costs": '<table id="cost-table"></table>'}


_SURROGATE = re.compile(r"[\ud800-\udfff]")


def has_unpaired_surrogate(value):
    if isinstance(value, str):
        return not value.isascii() and _SURROGATE.search(value) is not None
    if isinstance(value, dict):
        return any(has_unpaired_surrogate(k) or has_unpaired_surrogate(v)
                   for k, v in value.items())
    if isinstance(value, list):
        return any(has_unpaired_surrogate(v) for v in value)
    return False


def read_replay_json(path, source):
    """Keep Python-only numeric constants out of the offline player's JSON."""
    def finite_number(token):
        number = float(token)
        if not math.isfinite(number):
            raise SystemExit(f"{source}: expected a finite JSON number")
        return number

    data = json.loads(Path(path).read_text(encoding="utf-8-sig"),
                      parse_float=finite_number, parse_constant=finite_number)
    if has_unpaired_surrogate(data):
        raise SystemExit(f"{source}: expected valid Unicode text, found an unpaired surrogate")
    return data


def article_language(article):
    lang = article.get("lang", "zh-CN")
    if not isinstance(lang, str) or not lang.strip():
        raise SystemExit("lang: expected a non-empty language tag")
    return lang.strip()


def article_description(article):
    value = article.get("description", "")
    if not isinstance(value, str):
        raise SystemExit("description: expected text")
    return value


def article_date(article):
    """An undated article is valid; any supplied date must be canonical."""
    if "date" not in article:
        return None
    value = article.get("date")
    if isinstance(value, str):
        try:
            # Newer Python versions also parse compact and ISO week dates.
            if date.fromisoformat(value).isoformat() == value:
                return value
        except ValueError:
            pass
    raise SystemExit("date: expected a calendar date in YYYY-MM-DD format")


def is_chinese_language(lang):
    """Select Chinese for the case-insensitive primary subtag."""
    return lang.partition("-")[0].lower() == "zh"


def inline_code_delimiters(text):
    """Yield the opening and closing matches of each rendered code span."""
    delimiters = list(re.finditer(r"`+", text))
    if len(delimiters) < 2:
        return
    # Index the nearest same-length closing delimiter without rescanning text
    # after every unmatched opening run.
    nearest = {}
    closing = [None] * len(delimiters)
    for i in range(len(delimiters) - 1, -1, -1):
        width = delimiters[i].end() - delimiters[i].start()
        closing[i], nearest[width] = nearest.get(width), i
    i = 0
    while i < len(delimiters):
        j = closing[i]
        if j is None:
            i += 1
            continue
        yield delimiters[i], delimiters[j]
        i = j + 1


def inline(text):
    """Escape HTML and convert matching backtick runs to inline code."""
    safe = html.escape(text, quote=False)
    pieces, cursor = [], 0
    for left, right in inline_code_delimiters(safe):
        pieces.extend((safe[cursor:left.start()], "<code>",
                       safe[left.end():right.start()], "</code>"))
        cursor = right.end()
    if not pieces:
        return safe
    pieces.append(safe[cursor:])
    return "".join(pieces)


def sections(items):
    out = []
    for sec in items:
        if sec.get("heading"):
            out.append(f"<h2>{inline(sec['heading'])}</h2>")
        out += [f"<p>{inline(p)}</p>" for p in sec.get("paragraphs", [])]
        if sec.get("widget"):
            out.append(WIDGETS[sec["widget"]])
    return "\n".join(out)


def require_section_lists(art):
    """Reject non-lists before the checker or renderer iterates their characters or keys."""
    for part in ("before", "after"):
        items = art.get(part, [])
        if not isinstance(items, list):
            raise SystemExit(f"{part}: expected a list of sections")
        for i, sec in enumerate(items):
            if not isinstance(sec, dict):
                raise SystemExit(f"{part}[{i}]: expected a section object")
            paragraphs = sec.get("paragraphs", [])
            where = f"{part}[{i}].paragraphs"
            if not isinstance(paragraphs, list):
                raise SystemExit(f"{where}: expected a list of paragraphs")
            for j, paragraph in enumerate(paragraphs):
                if not isinstance(paragraph, str):
                    raise SystemExit(f"{where}[{j}]: expected text")


def widget_problems(art):
    """Report unsupported or repeated appendix panels before rendering."""
    first = {}
    for part in ("before", "after"):
        for i, sec in enumerate(art.get(part, [])):
            widget = sec.get("widget")
            if widget is None or widget == "":
                continue
            where = f"{part}[{i}].widget"
            if not isinstance(widget, str) or widget not in WIDGETS:
                yield f"{where}: expected 'context' or 'costs'"
                continue
            if widget in first:
                yield f"{where}: {widget!r} already used at {first[widget]}"
            else:
                first[widget] = where


def story(art, zh):
    sm = art.get("summary") or {}
    labels = [("task", "这次的任务" if zh else "The task"), ("result", "结果" if zh else "Result"),
              ("highlight", "值得一提" if zh else "Worth knowing")]
    rows = [f'<div class="row"><b>{name}</b><span>{inline(sm[key])}</span></div>' for key, name in labels if sm.get(key)]
    return f'<div class="story">{"".join(rows)}</div>' if rows else ""


def phase_facts(run, a, b, classify=None):
    """Evidence for a stage, computed from the log rather than written by the agent."""
    classify = runs_tests if classify is None else classify
    commands = failed = tests = unknown = 0
    last_failed = False
    edits = set()
    for step in run["steps"]:
        if not a <= step["step"] <= b:
            continue
        for call in step["calls"]:
            edits.update(e["path"] for e in call["edits"])
            for command in call["commands"]:
                commands += 1
                code = command["exit_code"]
                last_failed = code not in (0, None)
                failed += last_failed
                unknown += code is None
                tests += classify(command["cmd"])
    return {"commands": commands, "edits": len(edits), "failed": failed, "tests": tests,
            "last_failed": last_failed, "unknown": unknown}


# Commands that run a test suite, not ones that merely mention a tests/ directory.
# Nextest also lists and archives tests without executing them.
# Exclude chained commands whose final exit code may mask the test result.
TEST_CMD = re.compile(
    r"^\s*(?:cd\s+[^;&|\n]+?\s*&&\s*)?(?:[A-Za-z_]\w*=\S+\s+)*(?:[\w./-]+/)?"
    r"(?P<runner>cargo (?:test|nextest (?:run|r))|pytest|python(?:3(?:\.[0-9]+)?)? -m (?:pytest|unittest)|go test|"
    r"(?:npm|pnpm|yarn|bun)(?: run)? test|vitest|jest|playwright test|make test|mvn test|gradle test|rspec|phpunit)"
    r"(?=\s|$)[^;&|\n]*\s*$"
)


HELP_OPTIONS = {"-h", "--help"}
PYTEST_NONRUN_OPTIONS = HELP_OPTIONS | {
    "--collect-only", "--collectonly", "--co",
    "--version", "--fixtures", "--funcargs", "--fixtures-per-test", "--markers",
    "--setup-only", "--setuponly", "--setup-plan", "--setupplan",
    "--cache-show",
}


# libtest takes these option values separately as well as with an equals sign.
LIBTEST_VALUE_OPTIONS = {
    "--skip", "--test-threads", "--format", "--color", "--logfile",
    "--shuffle-seed", "-Z",
}
LIBTEST_INFORMATION_OPTIONS = HELP_OPTIONS | {"--list"}


def libtest_information_only(args):
    tokens = iter(args)
    for arg in tokens:
        if arg == "--":
            break
        if arg in LIBTEST_VALUE_OPTIONS:
            next(tokens, None)
        elif arg in LIBTEST_INFORMATION_OPTIONS:
            return True
    return False


# The go command consumes separate arguments for these build/test flags.
# A flag value such as "-run -c" is not the compile-only switch.
GO_VALUE_OPTIONS = {
    "asmflags", "bench", "benchtime", "blockprofile", "blockprofilerate",
    "buildmode", "compiler", "count", "covermode", "coverpkg", "cpu",
    "cpuprofile", "exec", "fuzz", "fuzzminimizetime", "fuzztime",
    "gccgoflags", "gcflags", "installsuffix", "ldflags", "list",
    "memprofile", "memprofilerate", "mod", "modfile", "mutexprofile",
    "mutexprofilefraction", "o", "outputdir", "overlay", "p",
    "parallel", "pgo", "pkgdir", "run", "shuffle", "skip", "tags",
    "timeout", "toolexec", "trace", "vet",
}


# Standard boolean flags cannot consume the next token. An unfamiliar
# bare option might be a user-defined test flag that takes a string value.
GO_BOOL_OPTIONS = {
    "a", "asan", "benchmem", "buildvcs", "cover", "failfast", "fullpath",
    "json", "linkshared", "modcacherw", "msan", "race", "short", "trimpath",
    "v", "work", "x",
}
GO_ZERO_COUNT = re.compile(r"[+-]?0(?:(?:[xXbBoO])?_?0(?:_?0)*)?")
GO_COUNT_INTEGER = re.compile(
    r"\+?(?:0[bB]_?[01](?:_?[01])*|0[oO]_?[0-7](?:_?[0-7])*|"
    r"0[xX]_?[0-9a-fA-F](?:_?[0-9a-fA-F])*|0(?:_?[0-7])*|[1-9](?:_?[0-9])*)"
)


def go_information_only(args):
    disabled_execution = set()
    list_pattern = ""
    zero_count = invalid_count = False
    count_unambiguous = True
    bench, fuzz = "", ""
    test_args = False
    tokens = iter(args)
    for arg in tokens:
        if arg == "--":
            break
        if arg in {"-args", "--args"} and not test_args:
            test_args = True
            continue
        if not arg.startswith("-"):
            if test_args:
                break  # The test binary stops parsing at a positional argument.
            continue
        name, equals, value = arg.lstrip("-").partition("=")
        if name in {"h", "help"} and not equals:
            return True
        if test_args and not name.startswith("test."):
            if not equals:
                count_unambiguous = False
            continue
        if name in {"c", "n"} and not test_args:
            # Compile-only and dry-run are independent boolean flags.
            if not equals or value in {"1", "t", "T", "true", "TRUE", "True"}:
                disabled_execution.add(name)
            else:
                disabled_execution.discard(name)
        elif name in {"list", "test.list"}:
            list_pattern = value if equals else next(tokens, "")
        elif name in {"count", "test.count"}:
            count = value if equals else next(tokens, "")
            zero_count = GO_ZERO_COUNT.fullmatch(count) is not None
            invalid_count |= not zero_count and GO_COUNT_INTEGER.fullmatch(count) is None
        elif name in {"bench", "test.bench"}:
            bench = value if equals else next(tokens, "")
        elif name in {"fuzz", "test.fuzz"}:
            fuzz = value if equals else next(tokens, "")
        elif not equals and name.removeprefix("test.") in GO_VALUE_OPTIONS:
            next(tokens, None)
        elif not equals and name.removeprefix("test.") not in GO_BOOL_OPTIONS:
            count_unambiguous = False
    # A zero repetition count skips ordinary tests, but the benchmark
    # runner can still execute a benchmark once. Keep explicit benchmark
    # and fuzz requests eligible and respect later overrides of each flag.
    return bool(disabled_execution or list_pattern
                or (count_unambiguous and (invalid_count or (zero_count and not bench and not fuzz))))


def before_shell_comment(args):
    """Only a bare # at the start of a shell word introduces a comment."""
    # Parameter/command substitutions need a full shell parser; keep existing behavior.
    if "#" not in args or "$" in args or "`" in args:
        return args
    quote, escaped, start = None, False, True
    for i, ch in enumerate(args):
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote is not None:
            if ch == quote:
                quote = None
        elif ch in {"'", '"'}:
            quote = ch
        elif ch in " \t\n":
            start = True
            continue
        elif ch == "#" and start:
            return args[:i]
        start = False
    return args


# GNU Make's informational/planning flags can be grouped with other short
# options. Skip required option values (including a filename that starts
# with '-') and never interpret arguments after the end-of-options marker.
MAKE_NONRUN_SHORT = set("hnqtv")
MAKE_FLAG_SHORT = set("bBmdeikLprsRSw")
MAKE_VALUE_SHORT = set("CEfIoW")
MAKE_OPTIONAL_SHORT = set("jlO")
MAKE_NONRUN_LONG = {
    "--help", "--version", "--dry-run", "--just-print", "--recon", "--question", "--touch",
}
MAKE_FLAG_LONG = {
    "--always-make", "--environment-overrides", "--ignore-errors", "--keep-going",
    "--check-symlink-times", "--print-data-base", "--no-builtin-rules", "--no-builtin-variables",
    "--silent", "--quiet", "--no-silent", "--no-keep-going", "--stop", "--trace",
    "--print-directory", "--no-print-directory", "--warn-undefined-variables",
}
MAKE_VALUE_LONG = {
    "--directory", "--eval", "--file", "--makefile", "--include-dir",
    "--old-file", "--assume-old", "--what-if", "--new-file", "--assume-new",
    "--jobserver-style",
}
MAKE_OPTIONAL_LONG = {
    "--debug", "--jobs", "--load-average", "--max-load", "--output-sync", "--shuffle",
}


def make_information_only(args):
    tokens = iter(args)
    for arg in tokens:
        if arg == "--":
            break
        if arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            if not equals and name in MAKE_NONRUN_LONG:
                return True
            if name in MAKE_VALUE_LONG:
                if not equals:
                    next(tokens, None)
            elif name not in MAKE_OPTIONAL_LONG and (equals or name not in MAKE_FLAG_LONG):
                # An unrecognized option could consume the next argument.
                return False
        elif arg.startswith("-"):
            for i, flag in enumerate(arg[1:], 1):
                if flag in MAKE_NONRUN_SHORT:
                    return True
                if flag in MAKE_VALUE_SHORT:
                    if i == len(arg) - 1:
                        next(tokens, None)
                    break
                if flag in MAKE_OPTIONAL_SHORT:
                    break  # The remaining characters may be its value.
                if flag not in MAKE_FLAG_SHORT:
                    return False
    return False


# Playwright (Commander) consumes a required value even when it looks like
# another switch: `--grep --list` runs tests matching the text "--list".
PLAYWRIGHT_VALUE_OPTIONS = {
    "-c", "-g", "-G", "-j", "--browser", "--config", "--global-timeout", "--grep", "--grep-invert",
    "--last-failed-file", "--max-failures", "--output", "--project", "--repeat-each", "--reporter",
    "--retries", "--run-agents", "--shard", "--test-list", "--test-list-invert", "--timeout",
    "--trace", "--tsconfig", "--ui-host", "--ui-port", "--update-source-method", "--workers",
}


def playwright_list_only(args):
    tokens = iter(args)
    for arg in tokens:
        if arg == "--":
            break
        if arg == "--list":
            return True
        if arg in PLAYWRIGHT_VALUE_OPTIONS:
            next(tokens, None)
    return False


def runs_tests(command):
    # A trailing shell comment has no effect on the exit status. Remove it
    # before looking for pipelines or chains, but never discard another line.
    if "#" in command and "\n" not in command and "\r" not in command:
        command = before_shell_comment(command)
    # A standalone final 2>&1 joins the output streams without masking the
    # runner's exit status. Leave pipelines, compound redirections and other
    # shell syntax outside this narrow exception.
    merge = re.search(r"[ \t]+2>&1[ \t]*\Z", command) if "2>&1" in command else None
    if merge:
        command = command[:merge.start()]
        if any(ch in command for ch in "<>\r\n"):
            return False
        try:
            shlex.split(command)
        except ValueError:
            return False
    match = TEST_CMD.match(command)
    if not match:
        return False
    runner = match["runner"]
    nonrun_options = (PYTEST_NONRUN_OPTIONS if runner.endswith("pytest")
                      else HELP_OPTIONS if runner.endswith("unittest")
                      else HELP_OPTIONS | {"--no-run"} if runner.startswith("cargo ") else ())
    args = before_shell_comment(command[match.end("runner"):])
    # Treat only unambiguous help and discovery invocations as non-runs. With
    # Vitest, list is a subcommand and can take filters and output options.
    if runner in {"playwright test", "jest", "vitest"}:
        try:
            direct_args = shlex.split(args)
        except ValueError:
            return False
        # A standalone help switch belongs to the runner. The same spelling
        # after an option or -- may instead be a filter or a forwarded value.
        help_args = direct_args[1:] if runner == "vitest" and direct_args[:1] == ["run"] else direct_args
        if len(help_args) == 1 and help_args[0] in HELP_OPTIONS:
            return False
        if ((runner == "vitest" and direct_args[:1] == ["list"])
                or (runner == "playwright test" and "--list" in direct_args and playwright_list_only(direct_args))
                or (runner == "jest" and direct_args in (["--listTests"], ["--showConfig"]))):
            return False
    if runner == "mvn test" and ("-DskipTests" in args or "-Dmaven.test.skip" in args):
        # Surefire's explicit skip switches do not run tests. Restrict this
        # to direct properties and switches that cannot consume another word:
        # e.g. the argument to -f can itself be named "-DskipTests".
        try:
            mvn_args = shlex.split(args)
        except ValueError:
            return False
        skip = {}
        for arg in mvn_args:
            if arg in {"-q", "--quiet", "-B", "--batch-mode", "-ntp", "--no-transfer-progress"}:
                continue
            if not arg.startswith("-D") or len(arg) == 2:
                break
            name, equals, value = arg[2:].partition("=")
            if name in {"skipTests", "maven.test.skip"}:
                skip.setdefault(name, set()).add(not equals or value.lower() == "true")
        else:
            if any(values == {True} for values in skip.values()):
                return False
    if runner == "gradle test" and ("-m" in args or "dry-run" in args):
        # Global -m/--dry-run plans tasks; --test-dry-run simulates this test
        # task. Only infer that no tests ran for a single unambiguous task.
        try:
            tokens = iter(shlex.split(args))
        except ValueError:
            return False
        dry_run = False
        for arg in tokens:
            if arg in {"-m", "--dry-run", "--test-dry-run"}:
                dry_run = True
            elif arg == "--tests":
                next(tokens, None)  # The filter is data, never an option.
            elif arg.startswith("--tests=") or arg in {"--no-daemon", "--rerun-tasks", "--info", "-i",
                                                       "--quiet", "-q", "--stacktrace", "-s"}:
                continue
            else:
                break  # Another task or an unfamiliar option may change the meaning.
        else:
            if dry_run:
                return False
    if runner == "rspec" and "--dry-run" in args:
        # Only an option belonging to RSpec suppresses execution. A filter,
        # option value or filename after -- may itself be named --dry-run.
        try:
            tokens = iter(shlex.split(args))
        except ValueError:
            return False
        # Ruby parses in strict order when this environment flag is set.
        strict_order = re.search(r"(?:^|\s)POSIXLY_CORRECT=", command[:match.start("runner")])
        for token in tokens:
            name, equals, _ = token.partition("=")
            if token == "--dry-run":
                return False
            if name in {"-e", "--example", "-E", "--example-matches", "-f", "--format",
                        "-o", "--out", "-r", "--require", "-t", "--tag", "-P", "--pattern",
                        "--exclude-pattern", "--order", "--seed", "--default-path"}:
                if not equals:
                    next(tokens, None)
            elif strict_order and not token.startswith("-"):
                break  # Later words are filenames rather than RSpec options.
            elif token.startswith("-") and token not in {
                "-b", "--backtrace", "-c", "--color", "--colour", "-w", "--warnings",
                "--only-failures",
            }:
                break  # -- or an unfamiliar option: do not infer a dry run.
    if runner == "make test":
        # A planning, touch or information-only invocation is not evidence
        # that the ordinary test recipe ran, regardless of its exit status.
        try:
            if make_information_only(shlex.split(args)):
                return False
        except ValueError:
            return False
    if runner in {"npm test", "npm run test"}:
        # npm's own informational option does not invoke the test script,
        # even alongside valueless quiet/silent logging flags. Leave other
        # combinations, config values and forwarded flags ambiguous.
        try:
            npm_args = shlex.split(args)
        except ValueError:
            return False
        meaningful = [arg for arg in npm_args if arg not in {"--silent", "-s", "--quiet", "-q"}]
        if len(meaningful) == 1 and meaningful[0] in {
            "-h", "--help", "-?", "--usage", "--version", "-v", "--versions",
            "--help=true", "--usage=true", "--version=true", "--versions=true",
        }:
            return False
    if runner == "go test" and ("-c" in args or "-n" in args or "list" in args or "-h" in args or "count" in args):
        try:
            if go_information_only(shlex.split(args)):
                return False
        except ValueError:
            return False
    indicators = nonrun_options
    if runner == "cargo test":
        indicators |= LIBTEST_INFORMATION_OPTIONS
    if any(option in args for option in indicators):
        try:
            tokens = iter(shlex.split(args))
            for arg in tokens:
                if arg == "--":
                    if runner == "cargo test" and libtest_information_only(tokens):
                        return False
                    break
                if arg in nonrun_options or (runner.endswith("pytest") and arg.startswith("--cache-show=")):
                    return False
        except ValueError:
            return False
    return True


def comparable_command(command):
    """Legacy/imported placeholder text also cannot establish exact equality."""
    if command.get("cmd_redacted", False) is not False:
        return False
    text = command["cmd"]
    if any(mark in text for mark in ("<redacted>", "<user>", "<signing identity>")):
        return False
    # The path replacements are ambiguous at path boundaries, but do not
    # treat ordinary names such as tests/report.py as a hidden path.
    return not re.search(r"""(?<![\w./-])(?:/repo|~)(?=$|[/\s"'])""", text)


def test_recap(run, classify=None):
    """Link observed steps only, using a deterministic command classifier."""
    classify = runs_tests if classify is None else classify
    def commands_backwards():
        for step in reversed(run["steps"]):
            for call in reversed(step["calls"]):
                for command in reversed(call["commands"]):
                    yield step["step"], command

    last_edit = failed = None
    rejected_nonzero = 0
    for step in reversed(run["steps"]):
        if last_edit is None and any(c["edits"] for c in step["calls"]):
            last_edit = step["step"]
        if failed is None:
            for call in reversed(step["calls"]):
                for m in reversed(call["commands"]):
                    if m["exit_code"] not in (None, 0):
                        if classify(m["cmd"]):
                            failed = (step["step"], m["cmd"].strip(), m["exit_code"], m.get("cwd_id"), comparable_command(m))
                            break
                        rejected_nonzero += 1
                if failed is not None:
                    break
        if last_edit is not None and failed is not None:
            break
    if failed is None and last_edit is None:
        return None

    # Keep at most three selected results. Scan backward in recorded order
    # rather than retaining a tuple for every test (even for unsorted steps).
    cutoff = max(last_edit, failed[0]) if last_edit is not None and failed else (
        failed[0] if failed else last_edit)
    result = repeat = earlier = None
    for n, m in commands_backwards():
        # The first scan rejected a known number of nonzero commands in
        # this same reverse traversal before finding a failing test. Skip
        # those already classified non-tests, even with unsorted steps.
        if rejected_nonzero and m["exit_code"] not in (None, 0):
            rejected_nonzero -= 1
            continue
        later = n > cutoff and (result is None or (failed and repeat is None))
        before = failed and n < failed[0] and earlier is None
        if not (later or before):
            continue
        # Missing directory IDs match each other for legacy reports only.
        same = (failed and failed[4] and comparable_command(m)
                and m["cmd"].strip() == failed[1] and m.get("cwd_id") == failed[3])
        if not ((later and (result is None or same)) or (before and same)):
            continue
        if not classify(m["cmd"]):
            continue
        test = (n, m["cmd"].strip(), m["exit_code"])
        if later:
            if result is None:
                result = test
            if same:
                repeat = test
        elif before and same:
            earlier = test
        if result is not None and (not failed or (repeat is not None and earlier is not None)):
            break

    # Strictly distinct steps are the only evidence of a retry or earlier run.
    def evidence(test, role):
        return {"step": test[0], "role": role, "code": test[2]}

    points = []
    if failed:
        if earlier and earlier[2] == 0:
            points.append(evidence(earlier, "earlier"))
        points.append(evidence(failed, "failed"))
    if last_edit is not None and (not failed or last_edit > failed[0]):
        points.append({"step": last_edit, "role": "edit"})
    if result is None:
        state = "unverified" if points[-1]["role"] == "edit" else "failed"
    else:
        role = "test" if not failed else "repeat" if repeat else "different"
        result = repeat or result
        points.append(evidence(result, role))
        state = "unknown" if result[2] is None else role
    return {"points": points, "state": state}


def flow(art, run, zh, classify=None):
    phases = art.get("phases", [])
    if not phases:
        return ""
    cards = []
    # Sorted replay steps allow range selection without scanning every
    # step for every phase. Preserve the input order for unsorted logs,
    # since the final command's result affects the card state.
    steps = run["steps"]
    numbers = [step["step"] for step in steps]
    if all(a <= b for a, b in zip(numbers, numbers[1:])):
        facts = []
        for ph in phases:
            a, b = ph["steps"]
            lo = bisect_left(numbers, a)
            hi = bisect_right(numbers, b)
            facts.append(phase_facts({"steps": steps[lo:hi]}, a, b, classify=classify))
    else:
        facts = [phase_facts(run, *ph["steps"], classify=classify) for ph in phases]
    last_active = max((i for i, f in enumerate(facts) if f["commands"]), default=-1)
    for i, (ph, f) in enumerate(zip(phases, facts)):
        a, b = ph["steps"]
        state = ("failed" if i == last_active and f["last_failed"] else
                 "retried" if f["failed"] else "unknown" if f["unknown"] else "ok")
        chips = []
        if f["failed"]:
            chips.append(f'{f["failed"]} 条命令失败' if zh else f'{f["failed"]} failed')
        if f["unknown"]:
            chips.append("缺少结果" if zh else "No result")
        if f["edits"]:
            chips.append(f'{f["edits"]} 个文件' if zh else ("1 file edited" if f["edits"] == 1 else f'{f["edits"]} files edited'))
        if f["tests"]:
            chips.append(f'{f["tests"]} 次测试' if zh else ("1 test run" if f["tests"] == 1 else f'{f["tests"]} test runs'))
        if ph.get("inferred"):
            chips.append("推测" if zh else "Inferred")
        span = f"{a:02}–{b:02}" if a != b else f"{a:02}"
        cards.append(f'<button class="dot {state}" type="button" data-phase="{i}">'
                     f'<span class="n">{i + 1:02}</span><strong>{inline(ph["title"])}</strong>'
                     f'<small>{span}</small><span class="b">{inline(ph.get("body", ""))}</span>'
                     f'<span class="ev">{" · ".join(chips)}</span></button>')
    return '<div class="flow">' + "".join(cards) + '</div>'


def uncertain_items(art):
    """Read complete notes; never iterate a scalar as individual bullets."""
    items = art.get("uncertain")
    if items is None:
        return []
    if not isinstance(items, list):
        raise SystemExit("uncertain: expected a list of notes")
    for i, note in enumerate(items):
        if not isinstance(note, str):
            raise SystemExit(f"uncertain[{i}]: expected text")
    return items


def uncertain(art, zh):
    items = uncertain_items(art)
    if not items:
        return ""
    head = "仍不确定" if zh else "Still uncertain"
    return f'<div class="uncertain"><b>{head}</b><ul>{"".join(f"<li>{inline(u)}</li>" for u in items)}</ul></div>'


def script_json(value):
    # JSON inside <script> must not be able to close the tag.
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def require_run_steps(run):
    if not isinstance(run, dict) or not isinstance(run.get("steps"), list):
        raise SystemExit("run.json.steps: expected a list")
    seen = set()
    for i, row in enumerate(run["steps"]):
        step = row.get("step") if isinstance(row, dict) else None
        if type(step) is not int or not 1 <= step <= 2**53 - 1:
            raise SystemExit(f"steps[{i}].step: expected a positive safe integer")
        if step in seen:
            raise SystemExit(f"steps[{i}].step: duplicate step number {step}")
        seen.add(step)
        messages = row.get("messages", [])
        if not isinstance(messages, list):
            raise SystemExit(f"steps[{i}].messages: expected a list of text messages")
        for j, message in enumerate(messages):
            if not isinstance(message, str):
                raise SystemExit(f"steps[{i}].messages[{j}]: expected text")
        # check.py also accepts a measurements-only step with no calls.
        calls = row.setdefault("calls", [])
        if not isinstance(calls, list):
            raise SystemExit(f"steps[{i}].calls: expected a list")
        missing = object()
        for j, call in enumerate(calls):
            where = f"steps[{i}].calls[{j}]"
            if not isinstance(call, dict) or not isinstance(call.get("commands"), list):
                raise SystemExit(f"{where}.commands: expected a list")
            other = call.get("other")
            if other is not None:
                if not isinstance(other, list):
                    raise SystemExit(f"{where}.other: expected a list of tool records or null")
                for k, tool in enumerate(other):
                    if not isinstance(tool, dict) or not isinstance(tool.get("type"), str):
                        raise SystemExit(f"{where}.other[{k}].type: expected text")
            edits = call.setdefault("edits", [])
            if not isinstance(edits, list):
                raise SystemExit(f"{where}.edits: expected a list")
            for k, edit in enumerate(edits):
                if not isinstance(edit, dict):
                    raise SystemExit(f"{where}.edits[{k}]: expected an object")
                if not isinstance(edit.get("path"), str):
                    raise SystemExit(f"{where}.edits[{k}].path: expected text")
                if "diff" in edit and not isinstance(edit["diff"], str):
                    raise SystemExit(f"{where}.edits[{k}].diff: expected text")
            for k, cmd in enumerate(call["commands"]):
                # bool compares equal to 0/1 in Python, but not in the JS player.
                code = cmd.get("exit_code", missing) if isinstance(cmd, dict) else missing
                if code is not None and (type(code) is not int or abs(code) > 2**53 - 1):
                    raise SystemExit(f"{where}.commands[{k}].exit_code: expected a safe integer or null")
                if not isinstance(cmd.get("cmd"), str):
                    raise SystemExit(f"{where}.commands[{k}].cmd: expected text")
                kinds = cmd.get("types")
                if kinds is not None:
                    if not isinstance(kinds, list):
                        raise SystemExit(f"{where}.commands[{k}].types: expected a list of text labels or null")
                    for n, kind in enumerate(kinds):
                        if not isinstance(kind, str):
                            raise SystemExit(f"{where}.commands[{k}].types[{n}]: expected text")


def require_step_notes(art):
    """The player indexes annotations by recorded step number, never list position."""
    notes = art.get("steps", {})
    if not isinstance(notes, dict):
        raise SystemExit("article.steps: expected an object keyed by step number")
    for number, note in notes.items():
        where = f"article.steps.{number}"
        if not isinstance(note, dict):
            raise SystemExit(f"{where}: expected a step note object")
        for field in ("title", "body"):
            if field in note and not isinstance(note[field], str):
                raise SystemExit(f"{where}.{field}: expected text")


def require_tags(art):
    """Keep metadata tags as complete text items, never characters or keys."""
    tags = art.get("tags", [])
    if not isinstance(tags, list):
        raise SystemExit("tags: expected a list of tags")
    for i, tag in enumerate(tags):
        if not isinstance(tag, str):
            raise SystemExit(f"tags[{i}]: expected text")


def require_titles(art):
    """Do not publish an empty heading or an unnamed stage button."""
    fields = [("title", art.get("title"))]
    fields.extend((f"phases[{i}].title", ph.get("title")) for i, ph in enumerate(art.get("phases", [])))
    for where, title in fields:
        if not isinstance(title, str) or not title.strip():
            raise SystemExit(f"{where}: expected a non-empty title")


def main():
    from privacy import require_clean
    from report_output import require_distinct_output

    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("article")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args()
    require_distinct_output(args.out, args.run, args.article)
    run = read_replay_json(args.run, "run.json")
    art = read_replay_json(args.article, "article.json")
    require_clean(run, "run.json")
    require_clean(art, "article.json")
    require_run_steps(run)
    require_step_notes(art)
    require_section_lists(art)
    require_tags(art)
    problems = list(widget_problems(art))
    if problems:
        raise SystemExit("\n".join(problems))
    date_text = article_date(art)
    lang = article_language(art)
    zh = is_chinese_language(lang)
    require_titles(art)
    head = [f"<title>{html.escape(art['title'])}</title>"]
    if date_text is not None:
        head.append(f'<meta name="date" content="{date_text}">')
    head.append(f'<meta name="description" content="{html.escape(article_description(art))}">')
    if art.get("tags"):
        head.append(f'<meta name="tags" content="{html.escape(", ".join(art["tags"]))}">')
    if art.get("draft", True):
        head.append('<meta name="draft" content="true">')
    page = ASSET.read_text(encoding="utf-8")
    # Classifications are shared by phase cards, recap and player metadata.
    classify = lru_cache(maxsize=256)(runs_tests)
    byline = f"<span>{date_text}</span>" if date_text is not None else ""
    if run.get("synthetic") is True:
        byline += '<span class="demo">' + ("模拟演示" if zh else "Synthetic demo") + "</span>"
    slots = {
        "__LANG__": html.escape(lang),
        "__HEAD__": "\n".join(head),
        "__BYLINE__": byline,
        "__AGENT__": html.escape(run["agent"]),
        "__TITLE__": inline(art["title"]),
        "__LEDE__": inline(art.get("headline") or art.get("lede", "")),
        "__STORY__": story(art, zh),
        "__FLOW__": flow(art, run, zh, classify),
        "__APPENDIX__": "用量与费用" if zh else "Usage and cost",
        "__UNCERTAIN__": uncertain(art, zh),
        "__BEFORE__": sections(art.get("before", [])),
        "__PLAYER_TITLE__": html.escape(art.get("player_title", "")),
        "__AFTER__": sections(art.get("after", [])),
        "__FOOTER__": inline(art.get("footer", "")),
        "__RUN_JSON__": script_json(run),
        "__ARTICLE_JSON__": script_json({k: art.get(k, default) for k, default in
                                         (("steps", {}), ("labels", {}), ("phases", []))}),
        "__RECAP__": script_json(test_recap(run, classify)),
        "__TESTS__": script_json([[s["step"], cmd["exit_code"]] for s in run["steps"]
                                  for call in s["calls"] for cmd in call["commands"]
                                  if classify(cmd["cmd"])]),
    }
    # Substitute the template once. Log text can contain literal __NAME__ tokens.
    pattern = re.compile(r"__[A-Z_]+__")
    leftover = set(pattern.findall(page)) - slots.keys()
    if leftover:
        raise SystemExit(f"unreplaced placeholders: {sorted(set(leftover))}")
    page = pattern.sub(lambda m: slots[m[0]], page)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(page, encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
