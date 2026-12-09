"""v9.8 · SCREEN LINK: digital screens. Offline: no window is opened, nothing is cast, Windows'
project mode is never changed and no key is pressed; the TV is a stand-in."""
import asyncio
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import intents  # noqa: E402
import screens as S  # noqa: E402


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def engine(clock=None, state=None):
    return S.Screens(state or {}, store=pathlib.Path(tempfile.mkdtemp()) / "screens.json", now=clock or Clock())


class Pairing(unittest.TestCase):
    def test_local_screen_registers_directly(self):
        e = engine()
        r = e.hello(True, "127.0.0.1", "monitor", "", "DELL U2720Q")
        self.assertTrue(r["paired"])
        self.assertTrue(e.authorised(r["id"], True, ""))
        self.assertEqual(e.listing()[0]["kind"], "monitor")

    def test_tv_pairs_only_with_the_owners_approval(self):
        clk = Clock()
        e = engine(clk)
        h = e.hello(False, "192.168.1.50")
        self.assertFalse(h["paired"])
        code = h["code"]
        self.assertEqual(len(code), 6)
        self.assertTrue(set(code) <= set(S.CODE_ALPHABET))
        self.assertEqual(e.hello(False, "192.168.1.50")["code"], code)          # a reload keeps its code
        self.assertFalse(e.poll(code, "192.168.1.50")["paired"])                # not approved yet
        self.assertFalse(e.poll(code, "192.168.1.66")["ok"])                     # another device can't take it
        a = e.approve(code.lower(), "Living room TV")
        self.assertTrue(a["ok"])
        p = e.poll(code, "192.168.1.50")
        self.assertTrue(p["paired"])
        did, token = p["id"], p["token"]
        self.assertTrue(e.authorised(did, False, token))
        self.assertFalse(e.authorised(did, False, "wrong"))
        self.assertFalse(e.authorised(did, False, ""))
        self.assertFalse(e.poll(code, "192.168.1.50")["ok"])                     # one-time
        # only a hash of the pass is stored; the pairing survives a restart
        saved = e.store.read_text(encoding="utf-8")
        self.assertNotIn(token, saved)
        self.assertIn(S._h(token), saved)
        e2 = S.Screens({}, store=e.store, now=clk)
        self.assertTrue(e2.authorised(did, False, token))
        # revoke
        self.assertTrue(e2.remove(did))
        self.assertFalse(e2.authorised(did, False, token))
        self.assertNotIn(did, json.loads(e2.store.read_text(encoding="utf-8"))["displays"].__repr__())

    def test_codes_expire_and_are_limited(self):
        clk = Clock()
        e = engine(clk)
        code = e.hello(False, "10.0.0.2")["code"]
        clk.t += S.CODE_TTL + 1
        self.assertFalse(e.approve(code)["ok"])
        for i in range(S.MAX_PENDING):
            self.assertTrue(e.hello(False, f"10.0.1.{i}")["ok"])
        self.assertFalse(e.hello(False, "10.0.2.1")["ok"])

    def test_unknown_code_and_display(self):
        e = engine()
        self.assertFalse(e.approve("ZZZZZZ")["ok"])
        self.assertFalse(e.authorised("nope", True, ""))
        self.assertFalse(e.update("nope", view="radar")["ok"])


class Control(unittest.TestCase):
    def tv(self, e):
        code = e.hello(False, "192.168.1.9")["code"]
        e.approve(code, "TV")
        return e.poll(code, "192.168.1.9")["id"]

    def test_views_messages_identify(self):
        clk = Clock()
        e = engine(clk)
        did = self.tv(e)
        self.assertTrue(e.update(did, view="radar")["ok"])
        self.assertFalse(e.update(did, view="dashboard")["ok"])               # the full dashboard never goes to a TV
        self.assertFalse(e.update(did, view="../etc")["ok"])
        e.update(did, message="Dinner is ready", seconds=5, identify=True)
        d = e.touch(did)
        self.assertEqual(d["message"]["text"], "Dinner is ready")
        clk.t += 10
        self.assertIsNone(e.touch(did)["message"])                            # messages expire
        loc = e.hello(True, "127.0.0.1", "window")["id"]
        self.assertTrue(e.update(loc, view="dashboard")["ok"])
        self.assertEqual(e.set_all("alerts"), 2)

    def test_offline_local_windows_are_forgotten(self):
        clk = Clock()
        e = engine(clk)
        e.hello(True, "127.0.0.1", "window")
        did = self.tv(e)
        clk.t += 300
        ids = [d["id"] for d in e.listing()]
        self.assertEqual(ids, [did])                                          # the TV stays (offline) until removed
        self.assertFalse(e.listing()[0]["online"])

    def test_feed_is_curated(self):
        class Sys:
            latest = {"cpu": 12.0, "mem": 40.0, "disk": 50.0, "net_up": 1.0, "net_down": 2.0}

        class Th:
            def snapshot(self):
                return {"risk_score": 7, "level": "low", "events": [{"title": "t", "severity": "low", "stage": "active",
                                                                     "category": "x", "ts": 1, "cond": "secret"}]}

        class Ag:
            def snapshot(self):
                return {"name": "JARVIS", "status": "idle", "history": ["private"], "role": "r"}

        e = engine(state={"sysmon": Sys(), "threats": Th(), "team": {"j": Ag()}})
        did = e.hello(True, "127.0.0.1", "window")["id"]
        self.assertEqual(e.displays[did]["view"], "dashboard")   # v9.12: screens of this PC show the live dashboard
        e.update(did, view="command")
        f = run(e.feed(e.touch(did)))
        self.assertEqual(f["vitals"]["cpu"], 12.0)
        self.assertEqual(f["threats"]["events"][0]["title"], "t")
        self.assertNotIn("cond", f["threats"]["events"][0])
        self.assertNotIn("history", f["agents"][0])
        self.assertNotIn("token_hash", json.dumps(f))


class Wiring(unittest.TestCase):
    def test_module_panel_and_perimeter(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('"screens"', main)
        self.assertIn('path == "/display" or path.startswith("/api/screens/display/")', main)
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for s in ('id="screens-mount"', "screenlink.js", "screenlink.css"):
            self.assertIn(s, html)
        self.assertTrue((ROOT / "static" / "display.html").exists())
        src = (ROOT / "screens.py").read_text(encoding="utf-8")
        # every owner action is gated to the commander on this PC
        for route in ("/api/screens/approve", "/api/screens/project", "/api/screens/wireless"):
            i = src.index(f'@r.post("{route}")')
            self.assertIn("_gate(request)", src[i:i + 300])
        self.assertIn("httponly=True", src)
        self.assertEqual(S.STORE.parent.name, ".update")
        js = (ROOT / "static" / "display.js").read_text(encoding="utf-8")
        self.assertNotIn("Math.random", js)

    def test_project_modes_allow_list(self):
        self.assertFalse(S.project("rm -rf")["ok"])
        self.assertEqual(set(S.PROJECT_MODES), {"clone", "extend", "external", "internal"})


class Voice(unittest.TestCase):
    def test_show_view_on_screens(self):
        e = engine()
        e.hello(True, "127.0.0.1", "monitor")
        r = run(intents.match({"screens": e}, "Jarvis, show the radar on the TV"))
        self.assertEqual(r["intent"], "screens")
        self.assertEqual(e.listing()[0]["view"], "radar")
        r = run(intents.match({"screens": e}, "which screens are connected"))
        self.assertIn("radar", r["say"])
        r = run(intents.match({}, "put the alerts on the big screen"))
        self.assertIn("No screens", r["say"])
        u = run(intents.match({}, "scroll to screen link"))["ui"][0]
        self.assertEqual(u["target"], "screens")


if __name__ == "__main__":
    unittest.main()
