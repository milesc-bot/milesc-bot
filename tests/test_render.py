import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from profilegen.config import Config, Row
from profilegen.render import render_block


def make_cfg(rows, art=(" AAA", " BBB"), **kw):
    defaults = dict(
        username="milesc-bot",
        app_id=1,
        country="us",
        art=art,
        art_width=24,
        art_offset=2,
        label_width=15,
        max_width=66,
        rows=tuple(rows),
        swatch="███ ███",
    )
    defaults.update(kw)
    return Config(**defaults)


class RenderBlockTest(unittest.TestCase):
    def test_header_and_rule_span_widest_body_line(self):
        cfg = make_cfg([Row("Building", "PonderFit")])
        lines = render_block(cfg, {}).split("\n")
        self.assertEqual(lines[0], " " * 24 + "milesc-bot@github")
        # body line is "Building ..... PonderFit" = 24 chars
        self.assertEqual(lines[1], " " * 24 + "─" * 24)

    def test_label_cell_is_padded_with_dots_to_label_width(self):
        cfg = make_cfg([Row("Building", "X"), Row("Company", "Y")])
        lines = render_block(cfg, {}).split("\n")
        self.assertIn("Building ..... X", lines[2])
        self.assertIn("Company ...... Y", lines[3])

    def test_empty_label_renders_continuation_indent(self):
        cfg = make_cfg([Row("Open source", "forecast-os"), Row("", "market-recon")])
        lines = render_block(cfg, {}).split("\n")
        # Build expected line: " BBB" left-justified to art_width (24),
        # followed by exactly label_width (15) spaces, followed by value
        expected = " BBB".ljust(24) + " " * 15 + "market-recon"
        self.assertEqual(lines[3], expected)

    def test_blank_row_renders_empty_line(self):
        cfg = make_cfg([Row("A", "1"), Row("", ""), Row("B", "2")], art=())
        lines = render_block(cfg, {}).split("\n")
        self.assertEqual(lines[3], "")

    def test_placeholders_resolved_from_facts(self):
        cfg = make_cfg([Row("Version", "{app_version} · {app_release_date}")])
        block = render_block(cfg, {"app_version": "1.4.4", "app_release_date": "2026-07-24"})
        self.assertIn("Version ...... 1.4.4 · 2026-07-24", block)

    def test_art_offset_places_art_below_header_and_rule(self):
        cfg = make_cfg([Row("A", "1"), Row("B", "2")], art=(" AAA", " BBB"))
        lines = render_block(cfg, {}).split("\n")
        self.assertTrue(lines[0].startswith(" " * 24))
        self.assertTrue(lines[2].startswith(" AAA"))
        self.assertTrue(lines[3].startswith(" BBB"))

    def test_art_column_padded_to_art_width(self):
        cfg = make_cfg([Row("A", "1")], art=(" AAA",))
        lines = render_block(cfg, {}).split("\n")
        self.assertEqual(lines[2].index("A ....."), 24)

    def test_no_trailing_whitespace_on_any_line(self):
        cfg = make_cfg([Row("A", "1"), Row("", ""), Row("B", "2")])
        for line in render_block(cfg, {}).split("\n"):
            self.assertEqual(line, line.rstrip())

    def test_swatch_is_last_line(self):
        cfg = make_cfg([Row("A", "1")])
        self.assertTrue(render_block(cfg, {}).endswith("███ ███"))

    def test_label_longer_than_column_degrades_to_single_space(self):
        """Test that a label at or beyond label_width - 2 renders without dots."""
        # With label_width=15, a label with 14 chars leaves dots < 1
        long_label = "AVeryLongLabel"  # 14 chars; 14 + 1 (space) + dots - 1 (space) = 15, so dots = 0
        cfg = make_cfg([Row(long_label, "X")], label_width=15)
        block = render_block(cfg, {})
        # Should render as "AVeryLongLabel X" with a single space, no dots
        self.assertIn(f"{long_label} X", block)


if __name__ == "__main__":
    unittest.main()
