"""Labels: the code, the address, the QR picture, the size on a tag, and what a card says. A label shows and never switches."""

import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devicesafe  # noqa: E402
import labels  # noqa: E402

D = dt.date(2026, 12, 30)


class Labels(unittest.TestCase):
    def test_codes_are_long_clear_and_never_twice(self):
        seen = {labels.new_code() for _ in range(500)}
        self.assertEqual(len(seen), 500)
        for c in list(seen)[:50]:
            self.assertEqual(labels.clean_code(c), c)
            self.assertFalse(set(c) & set("01OIL"))
        c = next(iter(seen))
        self.assertEqual(labels.clean_code(f"https://pc.example.ts.net/label#{c}"), c)
        self.assertEqual(labels.clean_code(labels.spoken(c).lower()), c, "typed by hand from the sticker")
        for bad in ("", None, "abc", "../../etc", "K7MP2WQX4", "K7MP2WQX4DD", "O000000000"):
            self.assertEqual(labels.clean_code(bad), "")

    def test_the_address_is_the_lasting_encrypted_one_when_there_is_one(self):
        wifi, tail = {"url": "http://10.0.0.5:8765/m", "secure": False}, {"url": "https://pc.example.ts.net/m", "secure": True}
        self.assertEqual(labels.base([wifi, tail]), ("https://pc.example.ts.net", labels.STEADY))
        self.assertEqual(labels.base([wifi]), ("http://10.0.0.5:8765", labels.MOVES))
        self.assertEqual(labels.base([{"url": "javascript:alert(1)", "secure": True}]), ("", labels.NONE))

    def test_the_code_is_behind_the_hash_so_no_server_log_has_it(self):
        from urllib.parse import urlsplit
        x = labels.label({"id": "t1", "name": "Kettle", "label": "K7MP2WQX4D"}, "https://pc.example.ts.net")
        u = urlsplit(x["url"])
        self.assertEqual((u.path, u.query, u.fragment), ("/label", "", "K7MP2WQX4D"))
        self.assertTrue(x["qr"].startswith("<svg"))
        self.assertIsNone(labels.label({"id": "t1", "name": "K", "label": "K7MP2WQX4D"}, "")["qr"])

    def test_another_code_gives_another_picture(self):
        import qr
        m = qr.matrix("https://pc.example.ts.net/label#K7MP2WQX4D")
        self.assertEqual(len(m), len(m[0]))
        self.assertEqual([m[0][i] for i in range(7)], [1] * 7)
        self.assertNotEqual(m, qr.matrix("https://pc.example.ts.net/label#K7MP2WQX4E"))

    def test_how_much_room_a_tag_needs(self):
        self.assertEqual(labels.tag("https://pc.example.ts.net/label#K7MP2WQX4D")["bytes"], len("pc.example.ts.net/label#K7MP2WQX4D") + 7)
        self.assertIn("NTAG213", labels.tag("https://a.b/label#x")["fits"])
        self.assertIn("504", labels.tag("https://" + "a" * 200)["fits"])
        self.assertEqual(labels.tag("https://" + "a" * 900)["fits"], "")


class Dates(unittest.TestCase):
    def test_when_a_chore_is_due(self):
        f = lambda **k: labels.due(k, D)      # noqa: E731
        self.assertEqual((f(every=30, last="2026-12-01")["days"], f(every=30, last="2026-12-01")["state"]), (1, "soon"))
        self.assertEqual(f(every=30, last="2026-12-01")["says"], "due tomorrow")
        self.assertEqual((f(every=30, last="2026-11-29")["says"], f(every=30, last="2026-11-29")["state"]), ("due since 1 day", "late"))
        self.assertEqual(f(every=30, last="2026-11-30")["says"], "due today")
        self.assertEqual((f(every=30)["state"], f(every=30)["says"]), ("due", "never done yet"))
        self.assertEqual(f(every=0, last="2026-12-29")["says"], "last done yesterday")
        self.assertEqual(f(every=30, last="2026-12-29", next="2027-06-01")["next"], "2027-06-01", "a date set by hand counts")
        self.assertEqual(f(every=365, last="2026-12-01")["state"], "ok")

    def test_a_warranty(self):
        self.assertEqual(labels.warranty({"warranty": "2027-01-10"}, D)["state"], "soon")
        self.assertEqual(labels.warranty({"warranty": "2026-12-29"}, D)["says"], "ended on 29 December 2026")
        self.assertIsNone(labels.warranty({"warranty": "soon"}, D))


class Cards(unittest.TestCase):
    def test_no_card_of_something_risky_offers_a_switch(self):
        for load, (_, rule) in devicesafe.LOADS.items():
            says = labels.risky({"load": load})
            self.assertEqual(says is None, rule == "free" and load != "", load)
        self.assertIsNotNone(labels.risky({}))

    def test_a_card_says_nothing_about_power_or_presence(self):
        c = labels.card({"id": "t1", "name": "Iron", "load": "iron", "label": "K7MP2WQX4D", "power": {"w": 5}, "remote": "r1", "jobs": [], "log": []}, D)
        self.assertEqual(set(c) & {"power", "remote", "label", "w"}, set())


if __name__ == "__main__":
    unittest.main()
