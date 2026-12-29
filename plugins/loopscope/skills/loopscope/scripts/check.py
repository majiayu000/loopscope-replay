#!/usr/bin/env python3
"""Check an article against its run before publishing.

Usage: python3 check.py RUN.json ARTICLE.json

1. Every number in the article must appear in run.json (as a field or inside logged
   text) or in article["external"] with a source, allowing for the rounding shown.
   Small counts (<= 20) and numbers inside `code` spans are exempt.
2. No local paths, emails or secret-looking strings, in the article or in run.json.
3. Every step note refers to a step that exists (missing notes are only reported).
4. A headline, a plain summary (task, result) and ordered stages exist, without jargon.
   Use no stages without observed steps, one stage for one step, and 2-6 stages otherwise.
5. Text budgets (warnings only): short headline, summary, stage and step titles; at most 5 uncertain items.
Exits non-zero and lists each problem with its location.
"""
import math
import re
import sys
from bisect import bisect_left
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from build import (article_date, article_description, article_language, inline_code_delimiters, is_chinese_language, read_replay_json,
                   require_section_lists, require_run_steps, require_step_notes, require_tags, require_titles, uncertain_items, widget_problems)
from privacy import require_clean

GROUPED_INTEGER = r"(?:\d{1,3}(?:,\d{3})+|\d{1,3}(?:\u00a0\d{3})+|\d{1,3}(?:\u202f\d{3})+)"
NUMBER = re.compile(r"(?<![\w.])([+\-−]?)\$?((?:" + GROUPED_INTEGER + r"|\d+)(?:\.\d+)?|\.\d+)"
                    r"([eE][+\-−]?\d+)?(?![\w.]*\.\d)")
GROUP_MARKS = str.maketrans("", "", ",\u00a0\u202f")
MONEY_PRECISION = re.compile(r"\$(?:" + GROUPED_INTEGER + r"|\d*)\.\d{4,}")
DECIMAL_DIGIT = re.compile(r"\d")
JARGON = re.compile(r"(?i)\b(tokens?|cache[ds]?|caching|reasoning|prefix|rollout|run\.json)\b|缓存|推理|前缀|上下文窗口")


def evidence_numbers(text):
    # Every numeric match requires a decimal digit. Most narrative text has
    # none; avoid both the Han substitution and the full matcher for it.
    if not DECIMAL_DIGIT.search(text):
        return iter(())
    if text.isascii():
        return NUMBER.finditer(text)
    # Han prose often has no spaces around counts. Keep match offsets intact
    # and retain the existing boundaries for identifiers like Python312.
    return NUMBER.finditer(re.sub(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", " ", text))


def evidence_number(match):
    """Return the scaled value and the precision of its last written digit."""
    sign, magnitude, exponent = match.groups()
    try:
        number = Decimal(magnitude.translate(GROUP_MARKS) + (exponent or "").replace("−", "-"))
    except InvalidOperation:
        return math.nan, 0
    value = float(number)
    if value == 0 and number:
        return math.nan, 0  # An unrepresentable measurement is not evidence of zero.
    return (-value if sign in ("-", "−") else value), -number.as_tuple().exponent


def mask_inline_code(text):
    """Hide rendered code spans from numeric checks without shifting offsets."""
    parts, cursor = [], 0
    for opening, closing in inline_code_delimiters(text):
        start, end = opening.start(), closing.end()
        parts.extend((text[cursor:start], " " * (end - start)))
        cursor = end
    if not parts:
        return text
    parts.append(text[cursor:])
    return "".join(parts)


def numbers_in(value, found):
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        try:
            found.add(float(value))
        except OverflowError:
            # JSON integers can exceed the floating-point evidence domain.
            # Like non-finite values, they cannot support a numeric claim.
            return
    elif isinstance(value, str):
        for m in evidence_numbers(value):
            found.add(evidence_number(m)[0])
    elif isinstance(value, dict):
        for v in value.values():
            numbers_in(v, found)
    elif isinstance(value, list):
        for v in value:
            numbers_in(v, found)


def texts(article, notes):
    """(location, text) pairs for everything a reader sees."""
    for key in ("title", "description", "lede", "player_title", "footer"):
        if article.get(key):
            yield key, article[key]
    for part in ("before", "after"):
        for i, sec in enumerate(article.get(part, [])):
            if sec.get("heading"):
                yield f"{part}[{i}].heading", sec["heading"]
            for j, p in enumerate(sec.get("paragraphs", [])):
                yield f"{part}[{i}].paragraphs[{j}]", p
    if article.get("headline"):
        yield "headline", article["headline"]
    for i, u in enumerate(notes):
        yield f"uncertain[{i}]", u
    for key, text in (article.get("summary") or {}).items():
        yield f"summary.{key}", text
    for i, ph in enumerate(article.get("phases", [])):
        yield f"phases[{i}].title", ph.get("title", "")
        yield f"phases[{i}].body", ph.get("body", "")
    for step, note in article.get("steps", {}).items():
        yield f"steps.{step}.title", note.get("title", "")
        yield f"steps.{step}.body", note.get("body", "")
    for label, text in article.get("labels", {}).items():
        yield f"labels.{label}", text


def supported(x, decimals, allowed):
    """Check the closest values in the sorted, expanded evidence index."""
    if not math.isfinite(x):
        return False
    half_unit = 0.5 * 10.0 ** min(-decimals, 308)
    # Allow binary roundoff at a decimal midpoint, without adding a fixed
    # error floor or widening a displayed unit smaller than the float spacing.
    spacing = math.ulp(x)
    tol = half_unit + (min(1e-9, spacing) if spacing < half_unit else 0)
    pos = bisect_left(allowed, x)
    return any(abs(allowed[i] - x) <= tol
               for i in (pos - 1, pos) if 0 <= i < len(allowed))


def main():
    run = read_replay_json(sys.argv[1], "run.json")
    article = read_replay_json(sys.argv[2], "article.json")
    require_clean(run, "run.json")
    require_clean(article, "article.json")
    require_run_steps(run)
    require_step_notes(article)
    require_section_lists(article)
    require_tags(article)
    require_titles(article)
    article_description(article)
    if not isinstance(article.get("headline", ""), str):
        raise SystemExit("headline: expected text")
    summary = article.get("summary", {})
    if not isinstance(summary, dict):
        raise SystemExit("summary: expected an object with task and result")
    for key, value in summary.items():
        if not isinstance(value, str):
            raise SystemExit(f"summary.{key}: expected text")
    notes = uncertain_items(article)
    allowed = set()
    numbers_in(run, allowed)
    numbers_in(article_date(article), allowed)
    problems = list(widget_problems(article))
    # Facts from outside the log (a PR number, a later re-run) must name their source.
    external = article.get("external", [])
    if not isinstance(external, list):
        problems.append("external: expected a list of facts")
        external = []
    for i, fact in enumerate(external):
        if not isinstance(fact, dict):
            problems.append(f"external[{i}]: expected an object with a value and source")
            continue
        source = fact.get("source")
        if not isinstance(source, str) or not source.strip():
            problems.append(f"external[{i}]: {fact.get('value')!r} has no source")
        else:
            numbers_in(fact.get("value"), allowed)
    # Index finite evidence once, including the existing percentage/cents rule.
    allowed = sorted({v for v in allowed if math.isfinite(v)} |
                     {v * 100 for v in allowed if 0 < abs(v) < 1})
    # The evidence set is now fixed. Repeated displayed quantities often recur
    # in summaries and step notes; cache by value and shown precision.
    @lru_cache(maxsize=1024)
    def has_evidence(value, decimals):
        return supported(value, decimals, allowed)

    for where, text in texts(article, notes):
        # Step bodies retain the article's inline-code evidence exemption.
        plain = (where in ("description", "player_title") or where.startswith("labels.") or
                 (where.startswith("steps.") and where.endswith(".title")))
        prose = text if plain else mask_inline_code(text)
        for m in MONEY_PRECISION.finditer(prose):
            problems.append(f"{where}: {m.group(0)!r} is too precise; round money to two or three significant digits")
        for m in evidence_numbers(prose):
            x, decimals = evidence_number(m)
            if decimals <= 0 and abs(x) <= 20:
                continue
            if not has_evidence(x, decimals):
                start = max(0, m.start() - 20)
                problems.append(f"{where}: {m.group(0)!r} not found in run.json (…{text[start:m.end() + 20]}…)")
    steps = {str(s["step"]) for s in run["steps"]}
    covered = set()
    for step in article.get("steps", {}):
        if step not in steps:
            problems.append(f"steps.{step}: no such step in run.json")
    # The story must come first and be readable without knowing how agents bill or cache.
    if not article.get("headline", "").strip():
        problems.append("headline: missing; one sentence on what happened and how it ended")
    for key in ("task", "result"):
        if not summary.get(key, "").strip():
            problems.append(f"summary.{key}: missing; say in one plain sentence what the agent was asked to do and what came of it")
    phases = article.get("phases", [])
    if not run["steps"]:
        if phases:
            problems.append("phases: use no stages when no steps were recorded")
    elif len(run["steps"]) == 1:
        if len(phases) != 1:
            problems.append(f"phases: {len(phases)} given; use one stage for a one-step replay")
    elif not 2 <= len(phases) <= 6:
        problems.append(f"phases: {len(phases)} given; group the steps into 2 to 6 stages")
    last = 0
    for i, ph in enumerate(phases):
        rng = ph.get("steps")
        if not (isinstance(rng, list) and len(rng) == 2 and all(isinstance(x, int) for x in rng)):
            problems.append(f"phases[{i}].steps: must be [first, last] step numbers")
            continue
        a, b = rng
        if not (str(a) in steps and str(b) in steps and a <= b):
            problems.append(f"phases[{i}].steps: {rng} is not a valid step range")
        elif a <= last:
            problems.append(f"phases[{i}].steps: {rng} overlaps or goes back before the previous stage")
        else:
            covered.update(str(s["step"]) for s in run["steps"] if a <= s["step"] <= b)
        last = max(last, b)
    # Notes are optional, but phase evidence must account for every observed step.
    uncovered = sorted(steps - covered, key=int)
    if uncovered:
        problems.append(f"phases: uncovered steps: {', '.join(uncovered)}")
    for where, text in [("headline", article.get("headline", ""))] + [(f"summary.{k}", v) for k, v in summary.items()] + \
            [(f"phases[{i}].{k}", ph.get(k, "")) for i, ph in enumerate(phases) for k in ("title", "body")]:
        hit = JARGON.search(text)
        if hit:
            problems.append(f"{where}: {hit.group(0)!r} is jargon; keep the story plain and leave tokens, caching and reasoning to the appendix")
    # Text budget for a 30-second read: warnings, not failures.
    zh = is_chinese_language(article_language(article))
    unit = 1 if zh else 2.5            # Latin text needs about 2.5x the characters
    budget = [("headline", [article.get("headline", "")], 60), ("summary", list(summary.values()), 90),
              ("phases[].title", [ph.get("title", "") for ph in phases], 14),
              ("phases[].body", [ph.get("body", "") for ph in phases], 70),
              ("steps[].title", [n.get("title", "") for n in article.get("steps", {}).values()], 20),
              ("uncertain[]", notes, 70)]
    warnings = [f"{name}: {len(t)} chars, over {int(limit * unit)}; trim or move detail down the page: {t[:24]!r}…"
                for name, texts_, limit in budget for t in texts_ if len(t) > limit * unit]
    if len(notes) > 5:
        warnings.append(f"uncertain: {len(notes)} items; keep the 5 that change a conclusion")
    for i, ph in enumerate(phases):
        if "inferred" in ph and not isinstance(ph["inferred"], bool):
            problems.append(f"phases[{i}].inferred: must be true or false")
    for w in warnings:
        print(f"warning: {w}")
    missing = sorted(steps - set(article.get("steps", {})), key=int)
    if missing:
        print(f"note: steps without an annotation (shown without one): {', '.join(missing)}")
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    print("ok: article checks passed and no configured privacy patterns matched")


if __name__ == "__main__":
    # Warnings and evidence errors include excerpts from the UTF-8 article.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
