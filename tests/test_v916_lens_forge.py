"""v9.16 · AI LENS (explain any section) and ROUTINE FORGE (AI on a schedule in plain English).
Pure-logic and static tests: no network, no real AI, nothing drives the mouse or keyboard."""
import asyncio
import json
import re
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import forge  # noqa: E402
import lens  # noqa: E402

read = lambda p: (ROOT / p).read_text(encoding="utf-8")
CORE = set("""#02060d #000206 #c8e6ff #6b94b4 #50fa7b #ffb86c #ff5555 #00d9ff #4dffff #ff7a00
#c084fc #818cf8 #0d3a5a #1f6fa8 #0b2540 #000 #000000 #fff #ffffff""".split())
HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")


class FakeBrain:
    def __init__(self, mode="llm", reply="In short: all good.\n- CPU 42%"):
        self.mode, self.reply, self.calls, self.provider = mode, reply, [], None

    async def think(self, prompt, system=None, agent="jarvis", timeout=60):
        self.calls.append({"prompt": prompt, "system": system, "agent": agent})
        return self.reply


class LensExtract(unittest.TestCase):
    def test_readings_and_alerts_word_for_word(self):
        ex = lens.extract("CPU 42%\nDisk error on drive D\nREFRESH\nno errors recorded\n0 stale\n3 down")
        self.assertIn("CPU 42%", ex["readings"])
        self.assertEqual(ex["alerts"], ["Disk error on drive D", "3 down"])
        self.assertNotIn("REFRESH", ex["readings"])            # button labels are skipped

    def test_zero_counts_and_explanations_are_not_alerts(self):
        ex = lens.extract("0 errors\n0 down\nno threats\nEach feed is graded on the age of its last good reading against the "
                          "refresh budget: fresh within it, stale beyond, down failing now.")
        self.assertEqual(ex["alerts"], [])


class LensExplain(unittest.TestCase):
    def run_(self, st, text="CPU 42%\nDisk error on D", title="PC HEALTH"):
        return asyncio.run(lens.Lens(st).explain("pc", title, text))

    def test_offline_never_invents(self):
        r = self.run_({"brain": FakeBrain(mode="offline")})
        self.assertTrue(r["ok"]); self.assertEqual(r["mode"], "facts")
        self.assertIn("No AI is connected", r["answer"])
        self.assertEqual(r["readings"], ["CPU 42%"]); self.assertEqual(r["alerts"], ["Disk error on D"])

    def test_ai_gets_only_the_panel_text_and_a_strict_rule(self):
        b = FakeBrain()
        r = self.run_({"brain": b})
        self.assertEqual(r["mode"], "ai"); self.assertEqual(r["answer"], b.reply)
        c = b.calls[0]
        self.assertIn("Disk error on D", c["prompt"]); self.assertIn("PC HEALTH", c["prompt"])
        self.assertIn("Use ONLY that text", c["system"]); self.assertEqual(c["agent"], "vision")

    def test_empty_and_loading(self):
        self.assertFalse(self.run_({"brain": None}, text="  ")["ok"])
        r = self.run_({"brain": FakeBrain(mode="offline")}, text="OSINT\nconnecting to feeds\nloading")
        self.assertIn("still loading", r["answer"])

    def test_cache_reuses_identical_text(self):
        b = FakeBrain(); L = lens.Lens({"brain": b})
        async def two():
            await L.explain("a", "T", "CPU 1%\nok"); return await L.explain("a", "T", "CPU 1%\nok")
        r = asyncio.run(two())
        self.assertTrue(r.get("cached")); self.assertEqual(len(b.calls), 1)

    def test_text_is_capped(self):
        b = FakeBrain(); asyncio.run(lens.Lens({"brain": b}).explain("a", "T", "x1 " * 9000))
        self.assertLess(len(b.calls[0]["prompt"]), lens.MAX_TEXT + 600)


class ForgeParse(unittest.TestCase):
    def ok(self, text):
        p = forge.parse(text); self.assertTrue(p["ok"], (text, p)); return p

    def test_schedules(self):
        self.assertEqual(self.ok("every weekday at 8am brief me")["schedule"], {"kind": "days", "days": [0, 1, 2, 3, 4], "hh": 8, "mm": 0})
        self.assertEqual(self.ok("every day at 7:30 pm ask captain what's next")["schedule"]["hh"], 19)
        self.assertEqual(self.ok("every 2 hours ask doom if anything threatens me")["schedule"], {"kind": "every", "every_min": 120})
        self.assertEqual(self.ok("on mondays at 9 plan my week")["schedule"]["days"], [0])
        self.assertEqual(self.ok("at noon on weekends what should I cook")["schedule"], {"kind": "days", "days": [5, 6], "hh": 12, "mm": 0})
        self.assertEqual(self.ok("every evening catch me up")["schedule"]["hh"], 19)
        self.assertEqual(self.ok("hourly brief me")["schedule"]["every_min"], 60)

    def test_jobs(self):
        self.assertEqual(self.ok("every weekday at 8am brief me")["job"]["kind"], "brief")
        j = self.ok("every day at 7pm ask Captain what is left for Tomorrow")["job"]
        self.assertEqual((j["kind"], j["agent"], j["prompt"]), ("ask", "captain", "what is left for Tomorrow"))   # casing kept
        self.assertEqual(self.ok("@thor every evening will it rain tomorrow")["job"]["agent"], "thor")
        self.assertEqual(self.ok("every friday at 17:00 run a mission to review my week")["job"], {"kind": "mission", "goal": "review my week"})
        self.assertEqual(self.ok("on mondays at 9 plan my week")["job"]["kind"], "mission")
        self.assertEqual(self.ok("every day at 9 how many feeds are stale")["job"]["agent"], "jarvis")

    def test_refusals(self):
        for t in ("every day at 9 open youtube", "every weekday at 6pm send email to boss", "every 30 minutes click refresh",
                  "every day at 10 buy bitcoin", "every day at 8 and then delete my downloads", "on fridays at 5 pay the bill"):
            p = forge.parse(t)
            self.assertFalse(p["ok"], t); self.assertIn("HYPERDRIVE", p["error"])

    def test_bad_input(self):
        self.assertIn("15 minutes", forge.parse("every 5 minutes brief me")["error"])
        self.assertFalse(forge.parse("daily at 25:00 brief me")["ok"])
        self.assertIn("say when", forge.parse("brief me")["error"])
        self.assertFalse(forge.parse("hi")["ok"])

    def test_next_run(self):
        mon_7 = datetime(2026, 12, 14, 7, 0).timestamp()                     # a Monday
        s = {"kind": "days", "days": [0, 1, 2, 3, 4], "hh": 8, "mm": 0}
        self.assertEqual(datetime.fromtimestamp(forge.next_run(s, mon_7)), datetime(2026, 12, 14, 8, 0))
        fri_9 = datetime(2026, 12, 18, 9, 0).timestamp()
        self.assertEqual(datetime.fromtimestamp(forge.next_run(s, fri_9)), datetime(2026, 12, 21, 8, 0))   # skips the weekend
        self.assertEqual(forge.next_run({"kind": "every", "every_min": 30}, 1000.0), 1000.0 + 1800)


class ForgeScheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "forge.json"

    def test_due_routine_fires_once_and_lands_in_inbox(self):
        rt = forge.Routines({}, path=self.tmp)
        now = [datetime(2026, 12, 14, 7, 59, 50).timestamp()]
        rt.clock = lambda: now[0]
        fired = []
        async def ex(r):
            fired.append(r["id"]); return {"ok": True, "mode": "facts", "text": "- CPU 4% [S1]", "facts": [{"text": "CPU 4%", "source": "psutil"}]}
        rt.executor = ex
        r = rt.add("every weekday at 8am brief me")["routine"]
        self.assertEqual(asyncio.run(rt.tick()), 0)
        now[0] += 15
        self.assertEqual(asyncio.run(rt.tick()), 1)
        self.assertEqual(asyncio.run(rt.tick()), 0)                     # not twice
        self.assertEqual(fired, [r["id"]])
        self.assertEqual(rt.results[0]["text"], "- CPU 4% [S1]")
        self.assertEqual(datetime.fromtimestamp(r["next_run"]), datetime(2026, 12, 15, 8, 0))
        saved = json.loads(self.tmp.read_text(encoding="utf-8"))
        self.assertEqual(len(saved["routines"]), 1); self.assertEqual(len(saved["results"]), 1)

    def test_paused_routines_and_no_burst_after_downtime(self):
        rt = forge.Routines({}, path=self.tmp)
        r = rt.add("every 15 minutes brief me")["routine"]
        rt.toggle(r["id"], False)
        rt.clock = lambda: time.time() + 10 * 86400
        rt.executor = lambda r: (_ for _ in ()).throw(AssertionError("paused routine ran"))
        self.assertEqual(asyncio.run(rt.tick()), 0)
        rt2 = forge.Routines({}, path=self.tmp)                          # restart: next run is in the future
        self.assertGreater(rt2.items[0]["next_run"], time.time())

    def test_limits_and_delete(self):
        rt = forge.Routines({}, path=self.tmp)
        ids = [rt.add(f"every day at {h}:00 brief me")["routine"]["id"] for h in range(forge.MAX_ROUTINES)]
        self.assertFalse(rt.add("every day at 23:30 brief me")["ok"])
        self.assertTrue(rt.delete(ids[0])["ok"]); self.assertFalse(rt.delete("nope")["ok"])

    def test_ask_without_ai_says_so(self):
        rt = forge.Routines({"brain": FakeBrain(mode="offline")}, path=self.tmp)
        r = rt.add("every day at 9 ask jarvis what's new")["routine"]
        res = asyncio.run(rt._execute(r))
        self.assertFalse(res["ok"]); self.assertIn("No AI is connected", res["text"])

    def test_ask_with_ai_uses_the_agent(self):
        b = FakeBrain(reply="Two meetings.")
        rt = forge.Routines({"brain": b}, path=self.tmp)
        r = rt.add("every day at 9 ask captain what's on today")["routine"]
        res = asyncio.run(rt._execute(r))
        self.assertEqual(res["text"], "Two meetings."); self.assertEqual(b.calls[0]["agent"], "captain")


class Wiring(unittest.TestCase):
    def test_registered_and_mounted(self):
        m = read("main.py")
        self.assertRegex(m, r'"arena", "lens", "forge"[,)]')
        self.assertIn('"app": app', m)
        h = read("static/index.html")
        for s in ('id="forge-mount"', "/static/forge.js", "/static/forge.css"):
            self.assertIn(s, h)
        self.assertTrue((ROOT / "routines.py").read_text(encoding="utf-8").startswith('"""Autonomous routines.'))   # untouched

    def test_frontend_safety(self):
        js = read("static/forge.js")
        self.assertNotIn("Math.random", js)
        self.assertNotIn("/api/hyperdrive/go", js); self.assertNotIn("/api/computeruse", js)
        self.assertIn("window.Lens", js)
        nx = read("static/nexus.js")
        self.assertIn('kind: "lens"', nx); self.assertIn('kind: "forge"', nx)

    def test_tokens_only(self):
        off = {h.lower() for h in HEX.findall(read("static/forge.css"))} - CORE
        self.assertEqual(off, set(), off)

    def test_private_file_is_gitignored(self):
        gi = read(".gitignore")
        self.assertTrue(re.search(r"^/?\.update/?\s*$", gi, re.M) or ".update/" in gi)


if __name__ == "__main__":
    unittest.main()
