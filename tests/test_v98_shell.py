"""v9.8 Section Shell + Live Pulse: static checks (offline, no browser)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    with open(os.path.join(ROOT, "static", name), encoding="utf-8") as f:
        return f.read()


def _strip_comments(js):
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", js)


class SectionShellTests(unittest.TestCase):
    def setUp(self):
        self.js = _read("sectionshell.js")
        self.css = _read("sectionshell.css")

    def test_files_exist(self):
        self.assertTrue(self.js.strip())
        self.assertTrue(self.css.strip())

    def test_excludes_global_map(self):
        self.assertIn('EXCLUDE_ID = "globalmap-mount"', self.js)
        # the candidate filter skips the section that is or contains the global map
        self.assertRegex(self.js, r'sec\.id === EXCLUDE_ID \|\| sec\.querySelector\("#" \+ EXCLUDE_ID\)')
        self.assertNotIn("globalmap-mount", self.css)
        self.assertNotIn("map-row", "".join(re.findall(r"PAIRS = \[.*?\];", self.js, flags=re.S)))

    def test_exposes_api(self):
        self.assertIn("window.SectionShell = {", self.js)
        for name in ("focus", "next", "prev", "collapse", "list"):
            self.assertRegex(self.js, r"window\.SectionShell = \{[^}]*\b%s\b" % name)

    def test_localstorage_wrapped_in_try(self):
        code = _strip_comments(self.js)
        uses = [m.start() for m in re.finditer(r"localStorage\.", code)]
        self.assertTrue(uses, "state should be remembered in localStorage")
        for pos in uses:
            before = code[max(0, pos - 400):pos]
            self.assertIn("try {", before, "localStorage access must be inside try/catch")

    def test_keyboard_navigation(self):
        for key in ('"ArrowRight"', '"ArrowLeft"', '"Escape"'):
            self.assertIn(key, self.js)
        self.assertIn('addEventListener("keydown"', self.js)

    def test_moves_real_node_and_resizes(self):
        self.assertIn("replaceWith(s.sec)", self.js)
        self.assertIn('new Event("resize")', self.js)

    def test_buttons_accessible_and_reduced_motion(self):
        for tag in re.findall(r"<button[^>]*>", self.js):
            self.assertIn('type="button"', tag)
        self.assertIn("prefers-reduced-motion", self.css)
        self.assertIn('role", "dialog"', self.js)


class LivePulseTests(unittest.TestCase):
    def setUp(self):
        self.js = _read("livepulse.js")
        self.css = _read("livepulse.css")

    def test_no_random_data(self):
        self.assertNotIn("Math.random", self.js)

    def test_uses_live_hub_events(self):
        self.assertIn('addEventListener("bucs-msg"', self.js)
        for t in ('"metrics"', '"net"', '"risk"', '"mic"', '"snapshot"', '"agent"'):
            self.assertIn("case %s" % t, self.js)

    def test_single_raf_paused_when_hidden(self):
        self.assertEqual(self.js.count("requestAnimationFrame("), 1)
        self.assertIn("document.hidden", self.js)
        self.assertIn("IntersectionObserver", self.js)

    def test_honest_waiting_state(self):
        self.assertIn("waiting for data", self.js)
        self.assertIn("STALE", self.js)

    def test_reduced_motion_and_no_page_hscroll(self):
        self.assertIn("prefers-reduced-motion", self.css)
        self.assertNotIn("100vw", self.css)


if __name__ == "__main__":
    unittest.main()
