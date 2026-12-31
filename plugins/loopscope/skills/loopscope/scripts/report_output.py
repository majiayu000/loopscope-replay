"""Serialize a validated replay report to the requested output path."""
import json
import math
import os
import re
import stat
from itertools import chain
from pathlib import Path

_SURROGATE = re.compile(r"[\ud800-\udfff]")


def require_distinct_output(destination, *inputs):
    """A misspelled output must not replace a source or another name for it."""
    try:
        output_stat = os.stat(destination)
    except FileNotFoundError:
        # Creating missing parents can make "new/../input" refer to the input.
        try:
            output_stat = os.stat(os.path.realpath(destination))
        except FileNotFoundError:
            return
    for source in inputs:
        if os.path.samestat(output_stat, os.stat(source)):
            raise SystemExit(f"output must differ from input: {source}")


def require_writable_json(value):
    """Do not open a destination for a report the player cannot parse."""
    if isinstance(value, dict):
        children = chain(value.keys(), value.values())
    elif isinstance(value, (list, tuple)):
        children = value
    else:
        if isinstance(value, str) and not value.isascii() and _SURROGATE.search(value):
            raise SystemExit("run.json: expected valid Unicode text, found an unpaired surrogate")
        if isinstance(value, float) and not math.isfinite(value):
            raise SystemExit("run.json: expected a finite JSON number")
        return
    for child in children:
        require_writable_json(child)


def write_report(run, destination):
    require_writable_json(run)
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Stream the report instead of materializing a second full copy as text.
    with path.open("w", encoding="utf-8") as output:
        if not stat.S_ISREG(os.fstat(output.fileno()).st_mode):
            # Preserve the single-write behavior for non-regular destinations.
            output.write(json.dumps(run, ensure_ascii=False, indent=1))
        else:
            json.dump(run, output, ensure_ascii=False, indent=1)
