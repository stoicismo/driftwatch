import unittest

from driftwatch.differ import diff_texts
from driftwatch.extract import extract_text


class ExtractTests(unittest.TestCase):
    def test_title_and_block_lines(self):
        page = extract_text(
            "<html><head><title>  My   Page </title></head><body>"
            "<h1>Heading</h1><p>First paragraph.</p>"
            "<ul><li>One</li><li>Two</li></ul></body></html>"
        )
        self.assertEqual(page.title, "My Page")
        self.assertIn("Heading", page.lines)
        self.assertIn("First paragraph.", page.lines)
        self.assertIn("One", page.lines)
        self.assertIn("Two", page.lines)

    def test_scripts_and_styles_are_ignored(self):
        page = extract_text(
            "<style>p { color: red; }</style>"
            "<script>var secret = 'nope';</script><p>Visible</p>"
        )
        text = page.to_text()
        self.assertIn("Visible", text)
        self.assertNotIn("secret", text)
        self.assertNotIn("color", text)

    def test_whitespace_is_collapsed(self):
        page = extract_text("<p>too\n   much\t whitespace</p>")
        self.assertEqual(page.lines, ("too much whitespace",))

    def test_entities_are_decoded(self):
        page = extract_text("<p>Fish &amp; Chips &lt;3</p>")
        self.assertEqual(page.lines, ("Fish & Chips <3",))

    def test_nested_markup_in_paragraph(self):
        page = extract_text("<p>Read the <a href='/x'>full story</a> now.</p>")
        self.assertEqual(page.lines, ("Read the full story now.",))


class DifferTests(unittest.TestCase):
    def test_identical(self):
        summary = diff_texts("a\nb\n", "a\nb\n")
        self.assertEqual(summary.classification, "unchanged")
        self.assertEqual(summary.unified_diff, "")

    def test_minor_change(self):
        old = "\n".join(f"line {i}" for i in range(200))
        new = old.replace("line 100", "line one hundred")
        summary = diff_texts(old, new)
        self.assertEqual(summary.classification, "minor")
        self.assertEqual(summary.added_lines, 1)
        self.assertEqual(summary.removed_lines, 1)
        self.assertIn("+line one hundred", summary.unified_diff)

    def test_substantial_change(self):
        summary = diff_texts("a\nb\nc\n", "x\ny\nz\nw\n")
        self.assertEqual(summary.classification, "substantial")
        self.assertGreater(summary.added_lines, 0)


if __name__ == "__main__":
    unittest.main()
