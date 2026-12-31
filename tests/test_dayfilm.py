"""DAY FILM (dayfilm.py): every number equals its records, empty scenes vanish, private lines never appear, the same records give the same film.

Made-up records in temporary stores only; no network, no real state file."""
import json
import re
import sys
import tempfile
import unittest
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import audit  # noqa: E402
import dashboard_context as dc  # noqa: E402
import dayfilm as F  # noqa: E402
import intents  # noqa: E402
import rights  # noqa: E402
import timemachine  # noqa: E402
import trackrecord  # noqa: E402

D0 = datetime(2026, 12, 30)                                  # a Wednesday, made up from here on
NOW = (D0 + timedelta(hours=22, minutes=10)).timestamp()
at = lambda h, m=0, back=0: (D0 - timedelta(days=back) + timedelta(hours=h, minutes=m)).timestamp()      # noqa: E731


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bucs-film-"))
        p = mock.patch.object(audit, "FILE", self.tmp / "audit.log")
        p.start()
        self.addCleanup(p.stop)
        self.lines: list[dict] = []
        self.st: dict = {"rbac": {"role": "commander"}}
        self.st["audit"] = audit.Audit()
        self.tm = self.st["timemachine"] = timemachine.TimeMachine(self.st, db=self.tmp / "tm.db", now=lambda: NOW)
        self.addCleanup(self.tm.conn.close)
        self.st["trackrecord"] = trackrecord.Record(self.st, store=self.tmp / "predictions.json", now=lambda: NOW)

    def log(self, t, action, detail, role="commander"):
        self.lines.append({"ts": t, "operator": "Example Person", "role": role, "action": action, "detail": detail})
        (self.tmp / "audit.log").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in self.lines) + '{"ts": 17, "acti', encoding="utf-8")      # half a line after a power cut

    def order(self, t, text="open the calculator", source="text", how="ok", name="app.open"):
        self.log(t, "action." + name, f"{source}: {text} → {how}")

    def awake(self, *hours, back=0):
        for h in hours:
            for m in range(0, 60, 5):
                self.tm.metric("defcon", 5, ts=at(h, m, back) + 1)

    def a_day(self, back=0):
        for h, n in ((8, 1), (9, 3), (11, 2), (15, 5), (18, 1), (21, 1)):
            for i in range(n):
                self.order(at(h, 3 + i * 7, back), source=("text", "voice", "ui")[i % 3], how="failed" if i == 1 else "ok")
        self.log(at(11, 40, back), "swarm.run", "plan the terrace in Pune")
        self.log(at(15, 50, back), "computeruse.task.done", "t1 · 7 steps · The table of Mangalwar Peth is filled in")
        self.log(at(15, 45, back), "computeruse.approval.approve", "t1 press Save in the form of Asha")
        self.log(at(16, 5, back), "agent.ask", "@VISION: explain the invoice of Asha")
        self.awake(*range(8, 22), back=back)

    async def film(self, key="today", words=False, now=NOW):
        return await F.film(self.st, key, words, now)

    @staticmethod
    def scene(f, sid):
        return next((s for s in f["scenes"] if s["id"] == sid), None)

    @staticmethod
    def value(f, what):
        return next((s["value"] for s in f["sources"] if s["what"] == what), None)


class Numbers(Base):
    async def test_every_number_is_the_count_of_its_records(self):
        self.a_day()
        for i, ch in enumerate(["hazard"] * 4 + ["outage", "osint", "zone", "camera", "mesh", "agenda"]):
            self.tm.record(ch, ch, f"example {i}", 2, ref=f"e{i}", ts=at(12, i))
        f = await self.film()
        by = {s["id"]: s for s in f["scenes"]}
        self.assertEqual({x["id"]: x["value"] for x in by["numbers"]["items"]}, {"orders": 13, "missions": 1, "tasks": 1, "asks": 1, "alerts": 2, "approvals": 1})
        self.assertEqual(sum(1 for x in self.lines if x["action"].startswith("action.")), 13)
        self.assertEqual((by["busiest"]["best"], by["busiest"]["value"]), (15, 7))                     # five orders, one approval, one task
        self.assertEqual(sum(by["busiest"]["per"]), f["records"])
        self.assertEqual(f["records"], 17)
        self.assertEqual(sum(by["line"]["bins"]), 17 + 2)                                               # and the two alerts
        self.assertEqual(by["line"]["bins"][15 * 4 + 3], 2)                                            # 15:45 and 15:50
        self.assertEqual((by["world"]["total"], by["world"]["rings"]), (6, [{"label": "HAZARDS", "value": 4}, {"label": "INTERNET OUTAGES", "value": 1}, {"label": "OSINT", "value": 1}]))
        self.assertEqual((by["quiet"]["label"], by["quiet"]["value"]), ("10:00 TO 11:00", 0))
        self.assertEqual((by["highlight"]["head"], by["highlight"]["when"]), ("MISSION", "11:40"))
        for s in f["sources"]:
            self.assertTrue(s["from"] and s["how"], s)                                                 # nothing without where it came from
        for x in by["numbers"]["items"]:
            self.assertIn(x["value"], [s["value"] for s in f["sources"]])

    async def test_a_scene_without_data_is_left_out(self):
        for i in range(6):
            self.order(at(9, i * 5))
        f = await self.film()
        self.assertTrue(f["enough"])
        self.assertEqual([s["id"] for s in f["scenes"]], ["open", "line", "numbers", "end"])            # one hour is no busiest one, an order alone no highlight
        self.assertEqual([x["id"] for x in self.scene(f, "numbers")["items"]], ["orders"])              # no 0 is shown
        self.assertNotIn(0, [s["value"] for s in f["sources"]])

    async def test_too_little_says_so_and_fills_nothing_up(self):
        f = await self.film()
        self.assertEqual((f["enough"], f["scenes"], f["sources"], f["duration"]), (False, [], [], 0))
        self.assertTrue(f["say"].startswith("No record of yours for today."))
        self.order(at(9))
        for i in range(30):
            self.tm.record("hazard", "h", f"quake {i}", 3, ref=f"q{i}", ts=at(10, i))                   # the world does not make a day of yours
        f = await self.film()
        self.assertFalse(f["enough"])
        self.assertTrue(f["say"].startswith("Only 1 record of yours for today."))

    async def test_a_silent_source_is_named_and_never_nothing(self):
        self.a_day()
        self.st["timemachine"] = None
        f = await self.film()
        self.assertIsNone(self.scene(f, "world"))
        self.assertIsNone(self.scene(f, "quiet"))                                                      # nobody knows when BUCS was running
        self.assertIn("the Time Machine does not answer", [x["why"] for x in f["left"]])
        self.st["audit"] = None
        f = await self.film()
        self.assertFalse(f["enough"])
        self.assertIn("does not answer", f["say"])

    async def test_the_quietest_hour_is_one_in_which_bucs_was_running(self):
        for h in (9, 9, 12, 12, 14, 16, 18):
            self.order(at(h, 20))
        self.awake(9, 11, 12, 13, 14, 16, 18)                                                          # off at 10, 15 and 17
        q = self.scene(await self.film(), "quiet")
        self.assertEqual(q["label"], "11:00 TO 12:00")
        on = self.scene(await self.film(), "line")["on"]
        self.assertEqual([h for h in range(24) if on[h]], [9, 11, 12, 13, 14, 16, 18])                 # also in a country whose clocks stand half an hour apart

    async def test_only_what_the_commander_did_counts(self):
        for i in range(6):
            self.order(at(9, i))
        self.order(at(9, 30), source="agent")                                                          # BUCS's own work
        self.log(at(9, 31), "action.app.open", "text: open notes → ok", role="observer")
        self.log(at(9, 32), "system.start", "platform online")
        self.log(at(9, 33), "computeruse.task.start", "t2 · uia · fill in")
        self.log(at(9, 34), "computeruse.task.failed", "t2 · 1 steps · no")
        self.assertEqual((await self.film())["records"], 6)

    async def test_questions_of_today_come_from_the_engine_and_a_full_memory_says_so(self):
        def cmd(t, **k):
            return NS(**{"wall": t, "source": "text", "text": "why is the sky blue", "stage": "done", "path": "claude", "private": "", **k})
        for i in range(5):
            self.order(at(10, i))
        got = [cmd(at(12)), cmd(at(12, 1)), cmd(at(12, 2), path="fast"), cmd(at(12, 3), source="agent"), cmd(at(12, 4), private="own"), cmd(at(12, 5), stage="failed")]
        self.st["engine"] = NS(recent=deque(got, maxlen=40))
        f = await self.film()
        self.assertEqual(self.value(f, "Questions"), 2)
        self.assertIn("since 12:00", next(s["how"] for s in f["sources"] if s["what"] == "Questions"))
        self.st["engine"] = NS(recent=deque(got, maxlen=6))
        f = await self.film()
        self.assertIsNone(self.value(f, "Questions"))
        self.assertTrue(any("only the last 6 commands" in x["why"] for x in f["left"]))
        self.assertIsNone(self.value(await self.film("yesterday", now=NOW + 86400), "Questions"))       # it does not survive a restart, so it is not in yesterday

    async def test_today_only_figures_and_the_weather_without_asking(self):
        self.a_day()
        self.st["productivity"] = NS(state={"day": "2026-12-30", "focus_seconds_today": 3000.0, "tasks_done_today": 2})
        self.st["corestore"] = NS(events=lambda: [{"title": "Tea with Asha", "start_ts": at(14)}, {"title": "Later", "start_ts": at(23)}])
        self.st["agenda"] = NS(events=[NS(origin="google")])
        self.st["trackrecord"].rows = [{"who": "you", "made": at(13), "text": "x"}, {"who": "bucs", "made": at(13)}, {"who": "you", "made": at(13), "back": 1}]
        ask = mock.Mock(side_effect=AssertionError("the film asks for nothing"))
        self.st["weather"] = NS(get=ask, _stale={"18.520,73.857": ({"high_c": 29.6, "low_c": 14.2, "fetched_at": at(20)}, 0)})
        with mock.patch("travel.dashboard_location", lambda st: {"lat": 18.52, "lon": 73.857, "city": "Pune"}):
            f = await self.film()
            self.assertEqual(self.scene(f, "open")["weather"], {"high": 30, "low": 14})
            self.assertNotIn("Pune", json.dumps(f))
            self.assertIsNone(self.scene(await self.film("yesterday", now=NOW + 86400), "open").get("weather"))
        self.assertEqual([self.value(f, x) for x in ("Focus minutes", "Tasks ticked off", "Predictions", "Meetings")], [50, 2, 1, 1])
        self.assertTrue(any("connected calendar" in x["what"] for x in f["left"]))
        self.st["productivity"].state["day"] = "2026-12-29"                                            # not rolled over yet: those are yesterday's
        self.assertIsNone(self.value(await self.film(), "Focus minutes"))

    async def test_a_week_and_a_year(self):
        for b in range(0, 40):
            if b % 3:
                self.a_day(b)
        self.order(at(12, 0, 60))
        self.order((datetime(2025, 12, 31, 12)).timestamp())                                           # last year does not belong to this one
        self.tm.record("hazard", "h", "quake", 3, ref="q", ts=at(12, 0, 1))
        w = await self.film("week")
        self.assertEqual((w["title"]["date"], self.scene(w, "busiest")["unit"], len(self.scene(w, "busiest")["per"])), ("24 TO 30 DECEMBER 2026", "day", 7))
        self.assertEqual(w["records"], 4 * 17)
        self.assertEqual(len(self.scene(w, "line")["marks"]), 4)
        y = await self.film("year")
        self.assertEqual(y["title"]["date"], "SINCE 31 OCTOBER")                                       # as far as the records go back
        self.assertEqual(y["records"], 1 + 17 * sum(1 for b in range(40) if b % 3))
        self.assertIsNone(self.scene(y, "world"))
        self.assertIsNone(self.scene(y, "quiet"))
        self.assertTrue(any("too few for a year" in x["why"] for x in y["left"]))
        self.assertEqual(self.scene(y, "highlight")["head"], "YOUR FULLEST DAY")
        self.assertEqual(sum(self.scene(y, "line")["bins"]), y["records"])


class Script(Base):
    async def test_thirty_to_forty_five_seconds_without_a_gap(self):
        for i in range(5):
            self.order(at(9, i))
        short = await self.film()
        self.a_day()
        self.tm.record("hazard", "h", "quake", 3, ref="q", ts=at(12))
        long = await self.film()
        for f in (short, long):
            self.assertTrue(30 <= f["duration"] <= 45, f["duration"])
            t = 0
            for s in f["scenes"]:
                self.assertAlmostEqual(s["at"], t, 2)
                t = s["at"] + s["dur"]
            self.assertAlmostEqual(t, f["duration"], 2)
        self.assertEqual((short["duration"], long["duration"]), (30, 45))

    async def test_the_same_day_gives_the_same_film(self):
        self.a_day()
        a = await self.film("yesterday", now=NOW + 86400)
        b = await self.film("yesterday", now=NOW + 86400 + 5000)
        self.assertEqual(json.dumps(a), json.dumps(b))
        self.assertEqual(json.dumps(await self.film()), json.dumps(await self.film()))
        self.a_day(1)
        self.assertNotEqual((await self.film("yesterday"))["seed"], a["seed"])

    async def test_marks_are_the_heaviest_of_their_part(self):
        self.a_day()
        m = self.scene(await self.film(), "line")["marks"]
        self.assertLessEqual(len(m), 6)
        self.assertIn(("11:40", "mission"), [(x["at"], x["label"]) for x in m])
        self.assertIn(("15:50", "computer task"), [(x["at"], x["label"]) for x in m])
        self.assertEqual([x["x"] for x in m], sorted(x["x"] for x in m))

    def test_the_moon_comes_from_the_date(self):
        self.assertGreater(F.moon(datetime(2026, 12, 24))["lit"], .97)                                 # full moon
        self.assertLess(F.moon(datetime(2026, 12, 9))["lit"], .03)                                     # new moon


class Private(Base):
    SECRET = ("Mango", "Asha", "invoice", "Pune", "terrace", "Mangalwar", "Example Person", "calculator")

    async def test_no_word_until_show_words_is_on(self):
        self.a_day()
        self.tm.record("zone", "wind", "Farm of Asha: wind", 3, ref="z", ts=at(20))
        self.tm.record("hazard", "quake", "M5 near Pune", 3, ref="h", ts=at(20))
        for key in F.RANGES:
            t = json.dumps(await self.film(key))
            for w in self.SECRET:
                self.assertNotIn(w, t, key)
        t = json.dumps(await self.film(words=True))
        self.assertIn("plan the terrace in Pune", t)
        self.assertIn("M5 near Pune", t)
        self.assertNotIn("Example Person", t)

    async def test_private_lines_never_appear_and_are_not_counted(self):
        self.a_day()
        before = await self.film()
        self.order(at(10, 5), "(private)", "voice", name="tripwire.set")
        self.log(at(10, 6), "talk.approved", rights.VEILED)
        self.log(at(10, 7), "agent.ask", "@VISION: (private)")
        self.order(at(10, 8), "find the Mango papers in my files", name="app.open")                     # somebody forgot the mark: the sentence itself says it
        self.log(at(10, 9), "swarm.run", "set a tripwire for the Mango deal tomorrow at 4 pm")
        self.order(at(10, 10), "Mango reading", name="health.steps")
        self.tm.record("zone", "x", "tripwire for the Mango deal tomorrow", 3, ref="p", ts=at(10, 11))
        for words in (False, True):
            f = await self.film(words=words)
            self.assertEqual(f["records"], before["records"])
            self.assertNotIn("Mango", json.dumps(f))
            self.assertNotIn("(private)", json.dumps(f))
        self.assertEqual(json.dumps(await self.film()), json.dumps(before))                            # not even a trace of their time

    async def test_keys_in_words_are_masked(self):
        self.a_day()
        self.log(at(21, 30), "swarm.run", "use sk-ant-api03-" + "A1b2C3d4" * 6 + " for it")
        self.assertNotIn("A1b2C3d4A1b2", json.dumps(await self.film(words=True)))

    async def test_only_the_operator_gets_it(self):
        import httpx
        from fastapi import FastAPI
        self.a_day()
        role, app = [True], FastAPI()
        app.include_router(F.build_router({"state": self.st, "commander": lambda: role[0]}))
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(c.aclose)
        with mock.patch.object(F.time, "time", lambda: NOW):
            self.assertTrue((await c.get("/api/dayfilm")).json()["enough"])
            self.assertEqual((await c.get("/api/dayfilm?range=<script>")).json()["range"], "today")
            tok = rights.ORIGIN.set(("p1", "a phone", False))                                          # signed in, without FULL CONTROL
            try:
                r = await c.get("/api/dayfilm?words=1")
                self.assertEqual((r.status_code, sorted(r.json())), (403, ["error", "ok"]))
                no = await F.intent(self.st, "show me the film of my day", "")
                self.assertEqual((no["say"], no.get("ui")), (F.NOBODY, None))
                with self.assertRaises(dc.Unavailable):
                    await dc.r_dayfilm(self.st, "", True)
            finally:
                rights.ORIGIN.reset(tok)
            role[0], self.st["rbac"]["role"] = False, "observer"
            self.assertEqual((await c.get("/api/dayfilm")).status_code, 403)
            self.assertEqual((await F.intent(self.st, "play my year", ""))["say"], F.NOBODY)

    async def test_what_agents_and_live_messages_get(self):
        self.a_day()
        with mock.patch.object(F.time, "time", lambda: NOW), rights.reading() as box:
            r = await dc.r_dayfilm(self.st, "", True)
            self.assertEqual(box.private, rights.OWN)                                                  # an answer made from it is only for who may hear it
            self.assertEqual(r["orders"], 13)
            for w in self.SECRET:
                self.assertNotIn(w, json.dumps(r))
            i = await F.intent(self.st, "make a film of my day", "")
        self.assertEqual((i["private"], i["action"]["name"], i["ui"][1]["range"]), (rights.OWN, "dayfilm.play", "today"))
        tok = rights.ORIGIN.set(("p1", "a phone", False))
        try:
            self.assertIsNone(rights.heard(self.st, i["ui"][1]))
        finally:
            rights.ORIGIN.reset(tok)

    async def test_it_writes_nothing(self):
        self.a_day()
        was = {p.name: p.read_bytes() for p in self.tmp.glob("*.log")}
        for key in F.RANGES:
            await self.film(key, True)
        self.assertEqual({p.name: p.read_bytes() for p in self.tmp.glob("*.log")}, was)
        self.assertFalse((self.tmp / "predictions.json").exists())
        src = (ROOT / "dayfilm.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r"atomic_write|httpx|urllib|open\(|\.metric\(|\.record\(|\.normal\b|healthlink")


class Sentences(unittest.IsolatedAsyncioTestCase):
    def test_what_is_a_film_of_yours(self):
        for q, want in {"show me the film of my day": "today", "Jarvis, show me the film of my day, please": "today", "make a film of my week": "week", "play my year": "year", "make a movie of yesterday": "yesterday", "play my day": "today",
                        "can you make a film of the last seven days?": "week", "make today's film": "today", "play my day film": "today", "film of my day": "today", "make a film about this year with BUCS": "year"}.items():
            self.assertEqual(F.understand(q), want, q)
        for q in ("show me the film of the year", "movie of the week", "make a film about solar panels", "play my year in review playlist", "make a film about my day at school", "watch a film with me", "play my music", "play the day", "film my day",
                  "what is a day film?", "show me my day", "make a film of my life", "the film of my day was boring"):
            self.assertIsNone(F.understand(q), q)

    async def test_the_buttons_of_the_section_are_understood(self):
        js = (ROOT / "static" / "sectiontools.js").read_text(encoding="utf-8")
        rows = re.findall(r'\["([^"]+)", "([^"]+)"\]', re.search(r"dayfilm: \[(.+?)\]\],", js)[1] + "]")
        self.assertEqual([F.understand(q) for _, q in rows], ["today", "yesterday", "week", "year"])
        self.assertLess(intents.HANDLERS.index(intents.i_dayfilm), intents.HANDLERS.index(intents.i_hyperdrive))      # "play …" is also a key of the player


class Page(unittest.TestCase):
    def setUp(self):
        self.js, self.css, self.html = ((ROOT / "static" / n).read_text(encoding="utf-8") for n in ("dayfilm.js", "dayfilm.css", "index.html"))

    def test_the_phone_apps_never_say_saved(self):
        """Their window has no downloads."""
        self.assertIn("const can = !APP && typeFor()", self.js)
        self.assertIn("if (!S.view || APP) return", self.js)

    def test_the_house_rules(self):
        self.assertNotIn("Math.random", self.js)
        self.assertNotIn("setInterval", self.js)
        self.assertNotIn("(s)", re.sub(r"\w\(s\)", "", self.js))
        self.assertNotIn("position: fixed", self.css)
        for block in self.css.replace("}", "}\n").splitlines():
            if ":hover" in block:
                self.assertNotRegex(block, r"transform|translate|scale\(")
        for f in ("dayfilm.js", "dayfilm.css"):
            self.assertIn(f"/static/{f}?v=", self.html)
        self.assertIn('id="dayfilm-mount"', self.html)

    def test_nothing_leaves_and_words_are_never_kept(self):
        self.assertEqual(re.findall(r"fetch\(`([^?`]+)", self.js), ["/api/dayfilm"])
        self.assertEqual(self.js.count("fetch("), 1)
        self.assertNotRegex(self.js, r"https?://|XMLHttpRequest|sendBeacon|WebSocket|navigator\.share")
        self.assertIn('k === "words" ? " data-own"', self.js)                                          # only the operator's own press shows words
        self.assertRegex(self.js, r'd\.sw === "words"\) \{ S\.words = !S\.words; load\(S\.range\); \}')      # not through keep()
        self.assertIn("words: false", self.js)
        self.assertIn('class="df-side" data-stays', self.js)
        self.assertIn('id="df-under" data-stays', self.js)
        self.assertIn("#dayfilm-mount", (ROOT / "static" / "agentlink.js").read_text(encoding="utf-8"))

    def test_one_face_drawn_by_the_orb_itself(self):
        orb = (ROOT / "static" / "orb.js").read_text(encoding="utf-8")
        self.assertIn("window.BucsOrb = { mount, film,", orb)
        self.assertIn("BucsOrb.film(", self.js)
        self.assertNotRegex(self.js, r"drawImage\([^)]*(?:Image|\.png|\.jpg)|new Image")


if __name__ == "__main__":
    unittest.main()
