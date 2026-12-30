"""The mark in the panel is the mark in assets/."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Brand(unittest.TestCase):
    def test_the_panel_draws_the_published_mark(self):
        qml = (ROOT / "Logo.qml").read_text()
        for name in ("mark.svg", "mark-small.svg", "icon.svg", "banner.svg"):
            path = re.search(r' d="([^"]+)"', (ROOT / "assets" / name).read_text()).group(1)
            self.assertIn(f'"{path}"', qml, name)


if __name__ == "__main__":
    unittest.main()
