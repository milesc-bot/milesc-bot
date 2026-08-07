import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from profilegen.config import Config, Row, load_config

SAMPLE = '''
[profile]
username = "milesc-bot"
art = """
 XX
 YY
"""

[app]
id = 6752879800

[[rows]]
label = "Building"
value = "PonderFit"

[[rows]]

[[rows]]
value = "market-recon"
'''


class LoadConfigTest(unittest.TestCase):
    def _load(self, text):
        with TemporaryDirectory() as d:
            p = Path(d) / "profile.toml"
            p.write_text(text, encoding="utf-8")
            return load_config(p)

    def test_reads_scalars(self):
        cfg = self._load(SAMPLE)
        self.assertEqual(cfg.username, "milesc-bot")
        self.assertEqual(cfg.app_id, 6752879800)
        self.assertEqual(cfg.country, "us")

    def test_defaults_applied(self):
        cfg = self._load(SAMPLE)
        self.assertEqual(cfg.max_width, 66)
        self.assertEqual(cfg.art_width, 24)
        self.assertEqual(cfg.art_offset, 2)
        self.assertEqual(cfg.label_width, 15)

    def test_art_split_into_lines_without_blank_edges(self):
        cfg = self._load(SAMPLE)
        self.assertEqual(cfg.art, (" XX", " YY"))

    def test_rows_preserve_order_and_allow_blank_and_unlabelled(self):
        cfg = self._load(SAMPLE)
        self.assertEqual(
            cfg.rows,
            (
                Row(label="Building", value="PonderFit"),
                Row(label="", value=""),
                Row(label="", value="market-recon"),
            ),
        )

    def test_config_is_frozen(self):
        cfg = self._load(SAMPLE)
        with self.assertRaises(Exception):
            cfg.username = "someone-else"


if __name__ == "__main__":
    unittest.main()
