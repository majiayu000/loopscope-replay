# LoopScope site

Run the following command from the project root with Python 3.9 or later.

    python3 site/build.py

Open `dist/site/index.html` locally. The complete static site has four files. Keep them together so relative links and downloads work.

| File | Purpose |
| --- | --- |
| index.html | Interactive, English-language landing page |
| replay.html | Full English replay |
| replay-zh.html | Full Chinese replay |
| LoopScope.zip | Installable skill with both synthetic examples |

The interactive page and both full replays work offline. The repository and MP4 link to their hosted versions. The deployment branch includes the videos, preview image and a .nojekyll marker in addition to these files. It has no upload form, analytics, CDN requests or external fonts. It uses call data from the English demo and the same step selection logic as the full player. Both HTML replays embed their session data. Never replace a demo with an actual session.

## Updating a demo

Review both the article and run JSON locally, including every prompt, message, command, output and diff. Use only invented input marked `synthetic`. After reviewing the actual contents, update only the corresponding SHA-256 entries in `site/samples.json`. Rebuild each stored example with `scripts/build.py` from the skill folder and rerun the checks.

The builder validates the reviewed inputs, generates new replay pages from JSON, and assembles the ZIP from a fixed list of runtime files. A changed JSON file fails the build. Fingerprints detect changes but do not establish authorship or privacy on their own.

## Checks

    python3 -m unittest discover -s tests
    python3 site/build.py
    node tests/site.cjs
    node tests/replay.cjs

The last two commands use Playwright with Chromium. Set `CHROMIUM_PATH` if using an existing browser binary.

## Distribution

Use the four files from a successful clean build. A failed build may leave previous files on disk. The full project folder can include unrelated examples, tests, local history and scratch files. Keep those out of the site.
