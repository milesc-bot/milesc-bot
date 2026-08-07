import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from profilegen.config import Config
from profilegen.validate import ValidationError, validate_block


def make_cfg(max_width=66):
    return Config(
        username="milesc-bot",
        app_id=1,
        country="us",
        art=(),
        art_width=24,
        art_offset=2,
        label_width=15,
        max_width=max_width,
        rows=(),
        swatch="███",
    )


class ValidateBlockTest(unittest.TestCase):
    def test_accepts_a_well_formed_block(self):
        block = "milesc-bot@github\n" + "─" * 10 + "\nBuilding ..... X"
        self.assertIsNone(validate_block(block, make_cfg()))

    def test_rejects_empty_block(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block("   \n  \n", make_cfg())
        self.assertIn("empty", str(ctx.exception))

    def test_rejects_missing_header(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_block("somebody-else@github\nX", make_cfg())
        self.assertIn("milesc-bot@github", str(ctx.exception))

    def test_rejects_line_over_max_width(self):
        block = "milesc-bot@github\n" + "x" * 67
        with self.assertRaises(ValidationError) as ctx:
            validate_block(block, make_cfg(max_width=66))
        self.assertIn("67", str(ctx.exception))
        self.assertIn("line 2", str(ctx.exception))

    def test_accepts_line_exactly_at_max_width(self):
        block = "milesc-bot@github\n" + "x" * 66
        self.assertIsNone(validate_block(block, make_cfg(max_width=66)))

    def test_rejects_unresolved_placeholder(self):
        block = "milesc-bot@github\nVersion ...... {app_verison}"
        with self.assertRaises(ValidationError) as ctx:
            validate_block(block, make_cfg())
        self.assertIn("placeholder", str(ctx.exception))

    def test_width_counts_characters_not_bytes(self):
        # Box-drawing and block glyphs are multi-byte UTF-8 but one column wide.
        block = "milesc-bot@github\n" + "█" * 66
        self.assertIsNone(validate_block(block, make_cfg(max_width=66)))


if __name__ == "__main__":
    unittest.main()
