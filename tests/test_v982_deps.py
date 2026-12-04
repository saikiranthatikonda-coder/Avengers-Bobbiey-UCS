"""v9.8.2 · fresh installs must get a working dependency set: a new opentelemetry-api (1.46.0) broke
fastapi 0.162's built-in telemetry so every request failed. Keep the known-good pin until fastapi is bumped."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
REQ = (ROOT / "requirements.txt").read_text(encoding="utf-8")


class Pins(unittest.TestCase):
    def test_opentelemetry_pinned_with_fastapi(self):
        fa = re.search(r"^fastapi==(\S+)", REQ, re.M)
        ot = re.search(r"^opentelemetry-api==(\S+)", REQ, re.M)
        self.assertIsNotNone(fa, "fastapi must stay pinned")
        self.assertIsNotNone(ot, "opentelemetry-api must be pinned exactly (fastapi pulls it in unpinned)")
        if fa.group(1) == "0.162.0":
            self.assertEqual(ot.group(1), "1.45.2")


if __name__ == "__main__":
    unittest.main()
