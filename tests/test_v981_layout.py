"""v9.8.1 · layout regressions: header rows keep their buttons inside the card, strips never hide or crush content."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STYLE = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
S98 = (ROOT / "static" / "sections98.css").read_text(encoding="utf-8")
MAP = (ROOT / "static" / "immersivemap.css").read_text(encoding="utf-8")


def rule(css, selector):
    """Every declaration block for an exact selector, joined."""
    return " ".join(m.group(1) for m in re.finditer(re.escape(selector) + r"\s*\{([^}]*)\}", css))


class WeatherHeader(unittest.TestCase):
    def test_refresh_button_stays_inside(self):
        self.assertIn("flex-wrap: wrap", rule(STYLE, ".weather-head"))
        self.assertIn("min-width: 0", rule(STYLE, ".weather-meta"))
        self.assertIn("flex: 0 0 22px", rule(STYLE, ".weather-meta .ghost-btn"))
        self.assertIn("text-overflow: ellipsis", rule(STYLE, ".weather-head .mini-card-title"))

    def test_icon_buttons_never_shrink(self):
        self.assertIn("flex-shrink: 0", rule(STYLE, ".ghost-btn.spin, .ghost-btn.ce-gbtn"))


class Strips(unittest.TestCase):
    def test_tab_strips_wrap_instead_of_hiding_buttons(self):
        self.assertIn("flex-wrap: wrap", rule(S98, "#pv-filt"))
        self.assertNotIn("overflow-x: auto", rule(S98, "#pv-filt"))
        self.assertIn("flex-wrap: wrap", rule(MAP, ".im-modes"))
        self.assertNotIn("overflow-x: auto", rule(MAP, ".im-modes"))

    def test_world_clocks_equal_columns(self):
        self.assertIn("repeat(5, minmax(0, 1fr))", rule(STYLE, ".world-clocks"))

    def test_map_chips_end_with_ellipsis(self):
        self.assertIn("text-overflow: ellipsis", rule(STYLE, ".gm-chip"))

    def test_phone_strips_two_up(self):
        self.assertRegex(STYLE, r"@media \(max-width: 480px\) \{\s*\.status-strip, \.diag-strip \{ grid-template-columns: repeat\(2")


if __name__ == "__main__":
    unittest.main()
