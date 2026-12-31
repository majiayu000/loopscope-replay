"""Write validated replay-page template substitutions in bounded chunks."""
import os
import stat
from pathlib import Path


def write_rendered_page(page, pattern, slots, destination):
    """Substitute the validated template without constructing another full report."""
    with Path(destination).open("w", encoding="utf-8") as output:
        if not stat.S_ISREG(os.fstat(output.fileno()).st_mode):
            # Keep the original single-write behavior for special destinations.
            output.write(pattern.sub(lambda m: slots[m[0]], page))
            return

        def write(text):
            # Bound the temporary UTF-8 encoding buffer for large JSON slots.
            for start in range(0, len(text), 65536):
                output.write(text[start:start + 65536])

        try:
            cursor = 0
            for match in pattern.finditer(page):
                write(page[cursor:match.start()])
                write(slots[match[0]])
                cursor = match.end()
            write(page[cursor:])
        except UnicodeEncodeError:
            # A failed single UTF-8 write formerly left an empty output.
            output.seek(0)
            output.truncate()
            raise
