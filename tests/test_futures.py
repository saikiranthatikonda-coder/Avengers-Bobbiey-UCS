"""v11.1 · 82 FUTURES: made-up runs in which one thing at a time goes wrong, the hours nobody is sent out, the clock of the place, the sentences, who sees the day."""
import asyncio
import pathlib
import sys
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import futures as F  # noqa: E402
import skydata  # noqa: E402

run = asyncio.run
T0 = 1798675200 + 3600 * 3                                              # 31 Dec 2026, 03:00 UTC = 08:30 in Pune


def answer(m, wet=0, wet_from=0, gust=20, temp=22, hole=False):
    """51 or 31 runs of 49 hours; in the first `wet` of them it rains 1 mm an hour from hour wet_from on."""
    n, h = skydata.MODELS[m]["n"], {"time": [T0 + 3600 * i for i in range(-1, 50)]}
    for r in range(n):
        s = f"_member{r:02d}" if r else ""
        h["precipitation" + s] = [1.0 if r < wet and i > wet_from else 0.0 for i in range(-1, 50)]
        h["temperature_2m" + s], h["wind_gusts_10m" + s], h["cloud_cover" + s] = [temp] * 51, [gust] * 51, [10] * 51
    if hole:
        h["precipitation"][20] = None
    return {"hourly": h, "run": T0 - 10800, "read": T0}


class Base(unittest.TestCase):
    def setUp(self):
        self.asked, self.reply = [], lambda m: answer(m)

        async def fetch(m, lat, lon, a, b, names, wait=None):
            self.asked.append((m, names))
            r = self.reply(m)
            if isinstance(r, Exception):
                raise r
            return r

        async def place(state, name):
            return {"error": f"I know no place called {name}"} if name == "Nowhere" else {"lat": 18.5204, "lon": 73.8567, "name": name or "Pune, Maharashtra"}
        p = mock.patch("intelligence.place_of", place)
        p.start()
        self.addCleanup(p.stop)
        self.st = {}
        self.f = self.st["futures"] = F.Futures(self.st, fetch=fetch, now=lambda: T0 + 600)


class Counting(Base):
    def test_every_run_is_one_future(self):
        d = run(self.f.look())
        self.assertEqual((len(d["runs"]), [m["n"] for m in d["models"]], d["place"], d["off"]), (82, [51, 31], "Pune", 19800))
        run(self.f.look())
        self.assertEqual(len(self.asked), 2)                              # from memory

    def test_a_run_with_a_hole_is_left_out(self):
        self.reply = lambda m: answer(m, hole=True)
        self.assertEqual(len(run(self.f.look())["runs"]), 80)

    def test_the_plan_ends_where_it_fails_and_says_why(self):
        self.reply = lambda m: answer(m, wet=10, wet_from=5)
        d = run(self.f.look())
        w = self.f.weigh(d, "walk", start=T0 + 7 * 3600)
        self.assertEqual((w["pick"]["hit"], w["pick"]["why"]), (62, {"rain": 20}))
        self.assertEqual(w["pick"]["breaks"][0], [8, "rain"])
        self.assertEqual(sum(b is None for b in w["pick"]["breaks"]), 62)
        self.assertEqual(w["best"][0]["hit"], 82)                        # before the rain begins
        self.assertLess(w["best"][0]["start"], T0 + 6 * 3600)

    def test_each_limit(self):
        for kw, why in (({"gust": 90}, "gust"), ({"temp": 45}, "high"), ({"temp": -3}, "low")):
            self.f.data, self.reply = None, lambda m, kw=kw: answer(m, **kw)
            w = self.f.weigh(run(self.f.look()), "walk")
            self.assertEqual((w["best"][0]["hit"], list(w["best"][0]["why"])), (0, [why]))
            self.assertIn("No good time", w["say"])

    def test_nobody_is_sent_out_at_night_and_the_stars_need_it(self):
        d = run(self.f.look(cloud=True))
        clock = lambda r: (r["t"] + 19800) % 86400 / 3600                # noqa: E731
        for act, ok in (("walk", lambda h: 6 <= h <= 21), ("laundry", lambda h: 7 <= h <= 14.5), ("stars", lambda h: h >= 19 or h <= 5)):
            hs = [clock(r) for r in self.f.weigh(d, act)["rows"] if r["hit"] is not None]
            self.assertTrue(hs and all(ok(h) for h in hs), (act, hs))

    def test_the_three_best_do_not_overlap(self):
        b = self.f.weigh(run(self.f.look()), "laundry")["best"]
        self.assertTrue(all(abs(x["start"] - y["start"]) >= 4 * 3600 for i, x in enumerate(b) for y in b[:i]))

    def test_own_limits(self):
        d = run(self.f.look())
        self.assertEqual(self.f.weigh(d, "walk", limits={"gust": 15})["best"][0]["hit"], 0)
        for bad in ({"gust": 900}, {"low": 30, "high": 20}):
            self.assertFalse(self.f.weigh(d, "walk", limits=bad)["ok"])

    def test_silence(self):
        self.reply = lambda m: skydata.Silent("The archive of the weather runs gives no usable answer.") if m == "ecmwf" else answer(m)
        d = run(self.f.look())
        self.assertEqual((len(d["runs"]), d["silent"][0]["name"]), (31, "ECMWF"))
        self.f.data, self.reply = None, lambda m: OSError("[Errno 11001] getaddrinfo failed")
        d = run(self.f.look())
        self.assertFalse(d["ok"])
        self.assertNotIn("Errno", d["error"])
        self.assertFalse(run(self.f.look("Nowhere"))["ok"])

    def test_half_an_answer_is_asked_again(self):
        self.reply = lambda m: skydata.Silent("The answer is still on its way.") if m == "ecmwf" else answer(m)
        self.assertTrue(run(self.f.look())["half"])
        self.reply = lambda m: answer(m)
        self.assertEqual(len(run(self.f.look())["runs"]), 82)

    def test_where_they_part(self):
        self.reply = lambda m: answer(m, wet=20, wet_from=9)
        d = run(self.f.look())
        self.assertEqual(F.fork(d), {"t": T0 + 9 * 3600, "wet": 40, "n": 82})
        self.assertIn("40 of them bring rain", F.summary(d, T0))
        self.assertIn("part today at 17:30: rain in 40, none in 42", F.summary(d, T0))


class Sentences(Base):
    def test_understood_as_a_whole(self):
        for s, w in (("best time for a run tomorrow", ("best", "run", "tomorrow", "")), ("When can I fly my drone in Goa tomorrow?", ("best", "drone", "tomorrow", "Goa")), ("best time tomorrow for a picnic in Pune", ("best", "meal", "tomorrow", "Pune"))):
            q = F.understand(s)
            self.assertEqual((q["kind"], q["act"], q["day"], q["place"]), w, s)
        for s in ("best time to buy a phone", "best time to visit Goa", "what are futures in finance", "when can I run the backup", "when should I wash the car"):
            self.assertIsNone(F.understand(s), s)

    def test_said_and_counted(self):
        self.reply = lambda m: answer(m, wet=10, wet_from=5)
        r = run(F.intent(self.st, "best time for a walk tomorrow", ""))
        say = run(r["run"]())
        self.assertRegex(say, r"Best time for a walk: tomorrow from \d\d:30 to \d\d:30\. It works in 62 of 82 futures\. What ends the others: rain\.")
        self.assertTrue(r["action"]["ok"])


class Who(Base):
    def setUp(self):
        super().setUp()
        import premortem
        self.st["premortem"] = mock.Mock(events=lambda day: [{"title": "Secret lunch", "start": T0 + 7200, "end": T0 + 10800, "place": "Baner", "online": False}] if day == "today" else [])
        self.assertIs(premortem.get(self.st), self.st["premortem"])
        app = FastAPI()
        app.include_router(F.build_router({"state": self.st}))
        self.c = TestClient(app)

    def test_the_day_is_the_commanders_own(self):
        with mock.patch("rights.own", lambda st: True):
            d = self.c.get("/api/futures").json()
            self.assertEqual(self.c.get("/api/futures?place=Singapore").json()["plans"], [])      # another place's weather is not the operator's
        self.assertEqual((d["plans"][0]["title"], d["plans"][0]["hit"], d["n"]), ("Secret lunch", 82, 82))
        self.assertNotRegex(str({k: v for k, v in d.items() if k != "runs"}), r"18\.52|73\.8")      # no coordinates
        with mock.patch("rights.own", lambda st: False):
            self.assertEqual(self.c.get("/api/futures").json()["plans"], [])
            self.assertIn("commander only", run(run(F.intent(self.st, "in how many futures does my day hold", ""))["run"]()))

    def test_the_plan_route(self):
        d = self.c.post("/api/futures/plan", json={"act": "walk", "limits": {"gust": 50}}).json()
        self.assertEqual((d["ok"], d["n"], d["need"]["gust"]), (True, 82, 50))
        self.assertFalse(self.c.post("/api/futures/plan", json={"act": "fly"}).json()["ok"])
        self.assertEqual(self.c.post("/api/futures/plan", json={"act": "walk", "hours": 99}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
