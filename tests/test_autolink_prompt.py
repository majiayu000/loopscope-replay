"""A leading Markdown autolink is request text, not a context wrapper."""
import sys
import unittest

from test_codex_turn_prompts import prompt, row
from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    from prompts import claude_prompt, codex_prompt, codex_response_prompt
finally:
    sys.path.pop(0)


def requests(text):
    response = row("response_item", type="message", role="user", content=[{"text": text}])
    return (codex_prompt(prompt(text)), codex_prompt(prompt(text, False)),
            codex_response_prompt(response), claude_prompt({"type": "user", "message": {"content": text}}))


class MarkdownAutolinkPrompt(unittest.TestCase):
    def test_leading_link_is_retained_verbatim(self):
        for text in ("<https://example.org/> Explain this", "  <HTTP://example.org/a?q=1#b>"):
            with self.subTest(text=text):
                self.assertEqual(requests(text), (text,) * 4)

    def test_wrappers_and_unclosed_or_malformed_links_remain_filtered(self):
        for text in ("<INSTRUCTIONS>content", "<system-reminder>metadata",
                     "<https://example.org", "<https://example.org/ two>", "<https://>"):
            with self.subTest(text=text):
                self.assertEqual(requests(text), ("",) * 4)
