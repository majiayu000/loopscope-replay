"""Serialize a validated replay report to its existing output path."""
import json
import os
import stat
from pathlib import Path


def require_distinct_output(destination, *inputs):
    """A misspelled output must not replace a source or another name for it."""
    try:
        output_stat = os.stat(destination)
    except FileNotFoundError:
        return
    for source in inputs:
        if os.path.samestat(output_stat, os.stat(source)):
            raise SystemExit(f"output must differ from input: {source}")


def write_report(run, destination):
    # Stream the report instead of materializing a second full copy as text.
    with Path(destination).open("w", encoding="utf-8") as output:
        if not stat.S_ISREG(os.fstat(output.fileno()).st_mode):
            # Preserve the single-write behavior for non-regular destinations.
            output.write(json.dumps(run, ensure_ascii=False, indent=1))
        else:
            try:
                json.dump(run, output, ensure_ascii=False, indent=1)
            except UnicodeEncodeError:
                # A single UTF-8 write used to leave an empty file on encoding
                # failure. Do not retain a partial report from streaming.
                output.seek(0)
                output.truncate()
                raise
