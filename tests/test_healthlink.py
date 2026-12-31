"""HEALTH LINK (healthlink.py): what is kept, what is refused, who may read it, and that a phone's address can only write."""
import asyncio
import base64
import csv
import io
import json
import re
import sys
import tempfile
import time
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402

import healthlink as hl  # noqa: E402

NOON = datetime.combine(date(2026, 12, 20), datetime.min.time()).timestamp() + 12 * 3600


def run(c):
    return asyncio.run(c)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "u"
        self.t = NOON
        self.h = self.new()

    def new(self, fetch=None):
        return hl.Health(self.dir, fetch, lambda: self.t)

    def tearDown(self):
        self.h.close()
        self.tmp.cleanup()

    def on(self):
        self.h.set["keep"] = True
        return self.h

    def add(self, kind, v, t=None, src="iphone", unit="", **kw):
        return self.h.add([hl.sample(kind, v, unit, self.t if t is None else t, **kw)], src)


class Reading(unittest.TestCase):
    def test_numbers_and_times(self):
        self.assertEqual([hl.number(x) for x in ("72", "72,5", "1,234.5", "1.234,5", " 98 %", 7, None, True, "abc", float("nan"))], [72, 72.5, 1234.5, 1234.5, 98, 7, None, None, None, None])
        self.assertEqual(hl.number("7,204", True), 7204)
        z = datetime(2026, 2, 6, 22, 30).timestamp()
        self.assertEqual(hl.when("2026-02-06 22:30:00"), z)                       # no zone: this PC's own
        a = hl.when("2026-12-20T10:00:00+05:30")
        self.assertEqual({hl.when(x) for x in ("2026-12-20 04:30:00 +0000", "2026-12-20T04:30:00Z", "2026-12-20T04:30:00.000Z", a, a * 1000, str(int(a)))}, {a})
        for bad in ("20 Dec 2026 at 10:00", "", None, "2026-13-40", True, "2026-12-20T25:00:00Z"):
            self.assertIsNone(hl.when(bad), bad)

    def test_units(self):
        self.assertAlmostEqual(hl.convert("weight", 154, "lb"), 69.853, 2)
        self.assertAlmostEqual(hl.convert("body_temperature", 98.6, "°F"), 37, 3)
        self.assertAlmostEqual(hl.convert("glucose", 5.5, "mmol/L"), 99.09, 1)
        self.assertAlmostEqual(hl.convert("spo2", 0.97, "%"), 97)
        self.assertAlmostEqual(hl.convert("sleep", 7.5, "hr"), 450)
        self.assertAlmostEqual(hl.convert("bp_sys", 16, "kPa"), 120.01, 1)
        for kind, v, u in (("weight", 70, ""), ("weight", 70, "stones"), ("heart_rate", 400, "bpm"), ("spo2", 20, "%"), ("glucose", 95, None)):
            with self.assertRaises(hl.Bad, msg=(kind, v, u)):
                hl.convert(kind, v, u)


class Store(Base):
    def test_nothing_before_the_switch(self):
        with self.assertRaises(hl.Bad):
            self.add("heart_rate", 70)
        self.h.feed("Strap", "live", [hl.sample("heart_rate", 70, "bpm", self.t)])
        self.h.flush("Strap")
        self.h.summary(), self.h.sources(), self.h.rows()
        self.assertFalse(self.dir.exists() and list(self.dir.iterdir()), "no file before KEEP is on")

    def test_kept_refused_and_counted(self):
        self.on()
        s = [hl.sample("Heart Rate", "72", "count/min", self.t - 60), hl.sample("heart_rate", 500, "bpm", self.t), hl.sample("mood", 3, "", self.t), hl.sample("weight", 70, "", self.t),
             hl.sample("steps", 5, "count", self.t + 4000), hl.sample("steps", 5, "count", self.t - 70 * 86400), hl.sample("spo2", "x", "%", self.t), hl.sample("spo2", 97, "%", "yesterday")]
        r = self.h.add(s, "iphone")
        self.assertEqual((r["kept"], r["refused"]), (1, 7))
        self.assertEqual(sum(r["why"].values()), 7)
        self.assertEqual(self.h.last("heart_rate")["v"], 72)
        self.assertEqual(self.h.rows(), 1)

    def test_sent_twice_stays_one_and_a_later_total_replaces(self):
        self.on()
        for _ in range(3):
            self.add("heart_rate", 72)
        self.assertEqual(self.h.rows(), 1)
        day = hl.when(str(date.fromtimestamp(self.t)))
        self.add("steps", 4000, self.t - 3600, unit="count", t0=day)
        self.add("steps", 5400, self.t, unit="count", t0=day)
        self.assertEqual(self.h.days("steps")["days"][-1]["v"], 5400)

    def test_overlapping_spans_are_not_added(self):
        self.on()
        t = self.t - 7200
        self.add("steps", 1000, t + 3600, t0=t)
        self.add("steps", 400, t + 1800, t0=t + 600)                         # the same walk, told in part by another record
        self.add("steps", 300, t + 5000, t0=t + 3600)
        self.assertEqual(self.h.days("steps")["days"][-1]["v"], 1300)

    def test_sources_are_never_mixed(self):
        self.on()
        for i in range(3):
            self.add("steps", 5000, self.t - i * 86400, "iphone", t0=self.t - i * 86400 - 60)
        self.add("steps", 9000, self.t, "garmin", t0=self.t - 60)
        d = self.h.days("steps")
        self.assertEqual((d["from"][0], d["days"][-1]["v"], len(d["others"])), ("iphone", 5000, 1))

    def test_a_span_that_ends_at_midnight_belongs_to_the_day_before(self):
        self.on()
        day = hl.when(str(date.fromtimestamp(self.t)))
        self.add("steps", 500, day, unit="count", t0=day - 3600)               # 23:00 to 24:00 of yesterday
        self.add("steps", 100, day + 3600, unit="count", t0=day)
        self.assertEqual([d["v"] for d in self.h.days("steps")["days"]], [500, 100])

    def test_a_figure_names_the_source_it_came_from(self):
        """The days come from the source that knows most of them, the last reading may come from another one."""
        self.on()
        for i in range(4):
            self.add("heart_rate", 60, self.t - i * 86400 - 60, "iphone")
        self.add("heart_rate", 150, self.t, "garmin")
        self.h.set["agents"] = {"iphone": True, "garmin": True}
        x = self.h.for_agents()["Heart rate"]
        self.assertEqual((x["source"], x["last_days_source"]), ("Garmin", "iPhone"))
        t = self.h.summary()["types"][0]
        self.assertEqual((t["last"]["source"], t["from"]["source"]), ("Garmin", "iPhone"))
        day = hl.when(str(date.fromtimestamp(self.t)))
        for i in range(4):
            self.add("steps", 9000, self.t - i * 86400 - 7200, "iphone", unit="count", t0=day - i * 86400)
        self.add("steps", 4000, self.t, "garmin", unit="count", t0=day)
        t = next(t for t in self.h.summary()["types"] if t["key"] == "steps")
        self.assertEqual((t["today"]["text"], t["today"]["ago"], t["today"]["source"]), ("9,000", "just now", "iPhone"))      # when it came, as the voice says it: a day value ends at midnight or whenever its message says

    def test_the_day_so_far_comes_from_the_source_that_has_it(self):
        """The first week with a new phone: the old one knows more days, but nothing of today."""
        self.on()
        day = hl.when(str(date.fromtimestamp(self.t)))
        for i in range(1, 6):
            self.add("steps", 9000, day - i * 86400 + 80000, "iphone", unit="count", t0=day - i * 86400)
        for i, v in enumerate((900, 1500, 2100, 312)):
            self.add("steps", v, day + (i + 1) * 3600, "android", unit="count", t0=day + i * 3600)
        self.assertEqual(self.h.days("steps")["from"][0], "iphone")
        t = self.h.summary()["types"][0]
        self.assertEqual((t["today"]["text"], t["today"]["source"], t["from"]["source"]), ("4,812", hl.SOURCES["android"], "iPhone"))

    def test_trend_is_arithmetic_and_needs_days(self):
        self.on()
        for i in range(1, 8):
            self.add("resting_heart_rate", 60, self.t - i * 86400)
        self.assertFalse(self.h.trend("resting_heart_rate")["ok"])
        for i in range(8, 15):
            self.add("resting_heart_rate", 64, self.t - i * 86400)
        self.add("resting_heart_rate", 99, self.t)                             # today is not a full day
        t = self.h.trend("resting_heart_rate")
        self.assertTrue(t["ok"])
        self.assertAlmostEqual(t["diff"], -4)
        self.assertIn("4 bpm lower", t["text"])
        for word in ("good", "normal", "healthy", "risk"):
            self.assertNotIn(word, t["text"])
        self.assertIn("58 bpm on average in the last 7 full days, 59 bpm in the 7 before: about the same.", self.h.weeks("resting_heart_rate", 58.4, 58.6))
        self.assertIn("5,000 steps a day on average", self.h.weeks("steps", 5000, 4000)); self.assertIn("1,000 steps more", self.h.weeks("steps", 5000, 4000))

    def test_live_becomes_one_line_a_minute(self):
        self.on()
        m = self.t - self.t % 60
        for i, v in enumerate((60, 70, 80)):
            self.t = m + i * 10
            self.h.feed("Strap", "live", [hl.sample("heart_rate", v, "bpm", self.t)], 88)
        self.assertEqual((self.h.rows(), self.h.now_values()["heart_rate"]["v"]), (0, 80))
        self.t = m + 65
        self.h.feed("Strap", "live", [hl.sample("heart_rate", 90, "bpm", self.t)])
        l = self.h.days("heart_rate")["days"][-1]
        self.assertEqual((l["v"], l["lo"], l["hi"], l["n"]), (70, 60, 80, 3))
        self.h.feed("Strap", "lost", [])
        self.assertEqual(self.h.rows(), 2)
        self.assertEqual(self.h.now_values(), {}, "a lost device has no value now")

    def test_an_old_live_value_is_not_now(self):
        self.on()
        self.h.feed("Strap", "live", [hl.sample("heart_rate", 80, "bpm", self.t)])
        self.t += hl.LIVE_FOR + 1
        self.assertEqual(self.h.now_values(), {})

    def test_single_readings_are_kept_as_they_are(self):
        self.on()
        self.h.feed("Scale", "live", [{**hl.sample("weight", 70.4, "kg", self.t), "one": True}])
        self.assertEqual(self.h.last("weight")["v"], 70.4)

    def test_old_readings_fold_into_days(self):
        self.on()
        for i in range(6):
            self.add("heart_rate", 60 + i, self.t - i * 60)
        self.add("steps", 100, self.t, t0=self.t - 60)
        self.t += (hl.RAW_DAYS + 3) * 86400
        self.assertEqual(self.h.fold(), 7)
        self.assertEqual(self.h.rows(), 2)
        d = self.h.days("heart_rate", 100)["days"][0]
        self.assertEqual((d["v"], d["lo"], d["hi"], d["n"]), (62.5, 60, 65, 6))
        self.t += hl.DAY_DAYS * 86400
        self.h.fold()
        self.assertEqual(self.h.rows(), 0)

    def test_delete_is_real(self):
        self.on()
        self.add("weight", 71.234, unit="kg", dev="KITCHEN-SCALE-XYZ")
        self.add("heart_rate", 70, src="garmin")
        self.add("bp_sys", 120), self.add("bp_dia", 80)
        self.assertEqual(self.h.delete(kind="bp_sys"), 2)
        self.assertEqual(self.h.delete(src="iphone"), 1)
        self.assertNotIn(b"KITCHEN-SCALE-XYZ", self.h.db_path.read_bytes())
        self.assertEqual(self.h.rows(), 1)
        self.assertEqual(self.h.delete(), 1)
        self.assertFalse(self.h.db_path.exists())
        self.assertEqual(self.h.summary()["types"], [])

    def test_export(self):
        self.on()
        self.add("weight", 70, unit="kg", dev="=HYPERLINK(1)")
        d = json.loads(self.h.export())
        self.assertEqual((d["samples"][0]["type"], d["samples"][0]["unit"]), ("weight", "kg"))
        rows = list(csv.reader(io.StringIO(self.h.export("csv"))))
        self.assertEqual(rows[1][9], "'=HYPERLINK(1)")

    def test_settings_survive_and_hold_no_key_of_a_phone(self):
        n = self.h.new_address("My phone", "iphone")
        self.assertTrue(self.h.keep)
        self.assertNotIn(n["key"], self.h.set_path.read_text(encoding="utf-8"))
        h = self.new()
        self.assertEqual(h.who(n["key"])["name"], "My phone")
        self.assertIsNone(h.who(n["key"] + "x"))
        for _ in range(hl.MOST_ADDRESSES - 1):
            self.h.new_address("", "android")
        with self.assertRaises(hl.Bad):
            self.h.new_address("", "android")

    def test_a_broken_settings_file_is_no_crash(self):
        self.dir.mkdir(parents=True)
        (self.dir / "healthlink.json").write_text('{"keep": "yes", "inbox": 3}', encoding="utf-8")
        h = self.new()
        self.assertFalse(h.keep)
        self.assertEqual(h.set["inbox"], [])


class Agents(Base):
    def test_only_what_was_allowed(self):
        self.on()
        self.add("heart_rate", 61, src="garmin")
        self.add("weight", 70, unit="kg", src="iphone")
        self.assertEqual(self.h.for_agents(), {})
        self.h.set["agents"]["garmin"] = True
        got = self.h.for_agents()
        self.assertEqual(list(got), ["Heart rate"])
        self.assertIn("61 bpm, measured just now", got["Heart rate"]["last"])


    def test_the_comparison_of_weeks_uses_only_what_was_allowed(self):
        self.on()
        for i in range(1, 15):
            self.add("resting_heart_rate", 60, self.t - i * 86400, "iphone")
        self.add("resting_heart_rate", 71, self.t, "garmin")
        self.h.set["agents"]["garmin"] = True
        self.assertNotIn("60", json.dumps(self.h.for_agents()))
        self.h.set["agents"]["iphone"] = True
        self.assertEqual(self.h.for_agents()["Resting heart rate"]["weeks_source"], "iPhone")


class Phones(Base):
    def take(self, body):
        x = {"kind": "iphone", "n": 0, "name": "p", "id": "1", "last": None, "said": ""}
        return self.on().take(x, body if isinstance(body, bytes) else json.dumps(body).encode())

    def iso(self, back=0):
        return datetime.fromtimestamp(self.t - back).astimezone().isoformat(timespec="seconds")

    def test_shortcut(self):
        r = self.take({"type": "heart_rate", "unit": "count/min", "values": "72\n75 count/min\n70", "dates": "\n".join(self.iso(i * 60) for i in range(3))})
        self.assertEqual(r["kept"], 3)
        with self.assertRaises(hl.Bad):
            self.take({"type": "heart_rate", "values": "72\n75", "dates": self.iso()})

    def test_single_pieces_of_a_sum_are_not_added_up(self):
        """An iPhone hands out the steps of the phone and of the watch side by side: adding them counts the same walk twice."""
        two = {"type": "step_count", "unit": "count", "values": "900\n870", "dates": f"{self.iso(1000)}\n{self.iso(990)}"}
        with self.assertRaisesRegex(hl.Bad, "Group By"):
            self.take(two)
        self.assertEqual(self.h.rows(), 0)
        self.assertEqual(self.take({**two, "dates": f"{self.iso(86400)}\n{self.iso()}"})["kept"], 2, "one total a day is fine")
        self.assertEqual(self.take({**two, "starts": f"{self.iso(1500)}\n{self.iso(1490)}"})["kept"], 2, "with their starts the overlap is known")
        self.assertIn("Group By", hl.SETUP)

    def test_health_auto_export(self):
        z = lambda b=0: datetime.fromtimestamp(self.t - b).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        r = self.take({"data": {"metrics": [
            {"name": "step_count", "units": "count", "data": [{"qty": 8500, "date": z(), "source": "Watch"}]}, {"name": "heart_rate", "units": "count/min", "data": [{"date": z(), "Min": 65, "Avg": 72, "Max": 85}]},
            {"name": "blood_pressure", "units": "mmHg", "data": [{"date": z(), "systolic": 120, "diastolic": 80}]}, {"name": "heart_rate_variability", "units": "ms", "data": [{"date": z(), "qty": 44}]},
            {"name": "sleep_analysis", "units": "hr", "data": [{"date": z(), "totalSleep": 7.5, "inBed": 8, "sleepStart": z(30000), "sleepEnd": z(3000), "inBedStart": z(31000), "inBedEnd": z(2200)}]}, {"name": "handwashing", "units": "s", "data": [{"date": z(), "qty": 25}]}]}})
        self.assertEqual((r["kept"], r["refused"]), (7, 1))
        self.assertEqual(self.h.last("sleep")["v"], 450)
        self.assertEqual(self.h.kinds(), ["heart_rate", "hrv_sdnn", "bp_sys", "bp_dia", "steps", "sleep", "in_bed"])
        self.assertEqual((self.h.days("heart_rate")["days"][0]["lo"], self.h.days("heart_rate")["days"][0]["hi"]), (65, 85))

    def test_sleep_in_pieces(self):
        at = lambda b: datetime.fromtimestamp(self.t - b).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        seg = lambda a, b, v: {"date": at(a), "start": at(a), "end": at(b), "qty": (a - b) / 3600, "value": v}
        self.take({"data": {"metrics": [{"name": "sleep_analysis", "units": "hr", "data": [seg(20000, 16400, "Core"), seg(16400, 15500, "Awake"), seg(15500, 11900, "REM")]}]}})
        self.assertAlmostEqual(self.h.days("sleep")["days"][-1]["v"], 120)

    def test_pieces_of_one_night_stay_one_night(self):
        """A night that began before midnight belongs to the morning as a whole, and the last sleep is the night, not its last piece."""
        day = hl.when(str(date.fromtimestamp(self.t)))
        at = lambda h: datetime.fromtimestamp(day + h * 3600).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        seg = lambda a, b, v: {"date": at(a), "start": at(a), "end": at(b), "qty": b - a, "value": v, "source": "Watch"}
        night = [seg(-2, -0.5, "Core"), seg(-0.5, 1, "Deep"), seg(1, 1.5, "Awake"), seg(1.5, 6, "REM")]
        r = self.take({"data": {"metrics": [{"name": "sleep_analysis", "units": "hr", "data": night[::-1] + [seg(-2, -1.8, "Asleep"), seg(10, 11, "Core")]}]}})
        self.assertEqual(r["kept"], 2, "the night and the nap")
        self.assertEqual([(d["day"], d["v"]) for d in self.h.days("sleep")["days"]], [(str(date.fromtimestamp(self.t)), 510)])
        self.assertEqual([r[0] for r in self.h.db().execute("SELECT v FROM sample ORDER BY t DESC")], [60, 450])

    def test_health_connect(self):
        i = self.iso
        r = self.take({"timestamp": i(), "app_version": "1", "timezone": "x", "steps": [{"count": 120, "start_time": i(600), "end_time": i(300)}], "heart_rate": [{"time": i(60), "avg": 71.5, "min": 60, "max": 90, "bpm": 71.5}],
                       "oxygen_saturation": [{"percentage": 97, "time": i()}], "blood_glucose": [{"mmol_per_liter": 5.5, "time": i()}], "distance": [{"meters": 900, "start_time": i(600), "end_time": i(300)}],
                       "sleep": [{"session_end_time": i(1000), "duration_seconds": 7200, "stages": [{"stage": "STAGE_TYPE_DEEP", "duration_seconds": 5400}, {"stage": "STAGE_TYPE_AWAKE", "duration_seconds": 1800}]}],
                       "deleted": [{"type": "steps", "id": "x"}], "hydration": [{"liters": 1}]})
        self.assertEqual((r["kept"], r["refused"]), (7, 0))
        self.assertEqual((self.h.last("sleep")["v"], self.h.last("in_bed")["v"]), (90, 120))
        self.assertAlmostEqual(self.h.last("distance")["v"], 0.9)

    def test_sleep_without_stages_is_only_time_in_bed(self):
        self.take({"timestamp": self.iso(), "sleep": [{"session_end_time": self.iso(), "duration_seconds": 28800, "stages": []}]})
        self.assertIsNone(self.h.last("sleep"))
        self.assertEqual(self.h.last("in_bed")["v"], 480)

    def test_rubbish(self):
        for b in (b"<html>", b"\xff\xfe", b"3", b'"x"'):
            with self.assertRaises(hl.Bad, msg=b):
                self.take(b)
        self.assertTrue(self.take(b'{"test": true}')["test"])
        for b in ({"data": {"metrics": [None, {"name": None, "data": [1]}]}}, {"steps": [1, None, {}]}, {"samples": [None, {"type": ["x"], "value": {}}]}, []):
            self.assertEqual(self.take(b)["kept"], 0)


    def test_a_message_of_another_form_is_refused_in_words(self):
        for b in (b'{"data":{"metrics":[{"name":"steps","data":5}]}}', b'{"sleep":[{"stages":4}]}', b"[" * 100000):
            with self.assertRaises(hl.Bad, msg=b[:60]) as e:
                self.take(b)
            self.assertNotRegex(str(e.exception), r"object|iterable|recursion|int")
        big = b'{"samples":[{"type":"steps","value":1' + b"0" * 400 + b',"time":"' + self.iso().encode() + b'"}]}'
        self.assertEqual(self.take(big)["why"], {"no number": 1})
        self.assertEqual(self.take({"type": "steps", "unit": "count", "values": 0, "dates": self.iso()})["kept"], 1)


class Makers(Base):
    def test_ultrahuman(self):
        asked = []
        a = hl.when(str(date.fromtimestamp(self.t)))

        async def fetch(method, url, headers, params=None):
            asked.append((method, url, headers, params))
            o = lambda k, **x: {"type": k, "object": {"day_start_timestamp": a, **x}}
            return 200, json.dumps({"data": {"metrics": {"2026-12-20": [o("hr", values=[{"value": 62, "timestamp": self.t - 60}, {"value": None, "timestamp": self.t}]), o("hrv", values=[{"value": 44, "timestamp": self.t - 60}]),
                o("steps", values=[{"value": 60, "timestamp": self.t}], total=180), o("night_rhr", avg=48, values=[]), o("total_sleep", value=25500, unit="seconds"), o("recovery_index", value=77), {"type": "new_thing"}, 7]}}, "status": "ok"})
        self.h.close()
        self.h = self.new(fetch)
        r = run(self.h.connect("ultrahuman", "eyJhbGciOiJIUzI1NiJ9.token"))
        self.assertEqual((r["kept"], r["refused"]), (6, 0))
        self.assertEqual(asked[0][2], {"Authorization": "eyJhbGciOiJIUzI1NiJ9.token"})
        self.assertLessEqual(asked[0][3]["end_epoch"] - asked[0][3]["start_epoch"], 7 * 86400)
        self.assertEqual((self.h.last("sleep")["v"], self.h.last("recovery")["v"], self.h.last("steps")["v"]), (425, 77, 180))
        self.assertFalse(self.h.due("ultrahuman"))
        self.t += 3600
        self.assertTrue(self.h.due("ultrahuman"))

    def test_a_refused_key_is_not_kept(self):
        async def fetch(*a, **k):
            return 401, "no"
        self.h = self.new(fetch)
        with self.assertRaises(hl.Bad) as e:
            run(self.h.connect("ultrahuman", "secret-secret-secret"))
        self.assertIn("refused this key", str(e.exception))
        self.assertNotIn("secret-secret", str(e.exception))
        self.assertEqual((self.h.set["keys"], self.h.keep), ({}, False))
        self.assertFalse(self.h.set_path.exists())

    def test_garmin(self):
        asked, day = [], str(date.fromtimestamp(self.t))
        tok = "a." + base64.urlsafe_b64encode(json.dumps({"exp": self.t + 86400}).encode()).decode().rstrip("=") + ".c"

        async def fetch(method, url, headers, params=None):
            asked.append((method, url, headers))
            if method == "POST":
                return 200, tok
            if "dailysummaries" in url:
                return 200, json.dumps({"data": [{"calendarDate": day, "movement": {"steps": 7123}, "heart": {"restingHeartRate": 55}}]})
            if "/hrv/" in url:
                return 200, json.dumps({"hrvSummaries": [{"calendarDate": day, "lastNightAvg": 48}]})
            if "/weight/" in url:
                return 500, ""
            return 204, ""
        self.h.close()
        self.h = self.new(fetch)
        r = run(self.h.connect("garmin", "garmin-personal-key"))
        self.assertEqual(r["kept"], 3)
        self.assertEqual(self.h.last("steps")["v"], 7123)
        self.assertEqual(asked[0][2]["Authorization"], "ApiKey garmin-personal-key")
        self.assertEqual(asked[1][2]["Authorization"], "Bearer " + tok)
        run(self.h.sync("garmin"))
        self.assertEqual(sum(a[0] == "POST" for a in asked), 1, "the day-long token is used again")
        self.assertNotIn(tok, self.h.set_path.read_text(encoding="utf-8"))

    def test_garmin_with_unknown_figures_says_so(self):
        tok = "a." + base64.urlsafe_b64encode(json.dumps({"exp": self.t + 86400}).encode()).decode().rstrip("=") + ".c"

        async def fetch(method, url, headers, params=None):
            return (200, tok) if method == "POST" else (200, '{"rows": [{"day": "x", "n": 4}]}')
        self.h = self.new(fetch)
        r = run(self.h.connect("garmin", "garmin-personal-key"))
        self.assertIn("no figure BUCS knows", r["said"])

    def test_it_waits_longer_after_failures(self):
        async def fetch(*a, **k):
            raise httpx.ConnectError("getaddrinfo failed")
        self.h = self.new(fetch)
        self.h.set["keys"]["garmin"] = {"key": "k"}
        for _ in range(3):
            with self.assertRaises(httpx.ConnectError):
                run(self.h.sync("garmin"))
        self.assertIn("not reachable", self.h.status["garmin"]["error"])
        self.t += 1200
        self.assertFalse(self.h.due("garmin"))
        self.t += 1300
        self.assertTrue(self.h.due("garmin"))


class HomeAssistant(Base):
    def home(self, **states):
        return types.SimpleNamespace(states={f"sensor.{k}": v for k, v in states.items()}, name=lambda e: e[7:].replace("_", " "))

    def test_offers_and_takes_only_what_was_ticked(self):
        S = lambda s, u=None: {"s": s, "a": {"unit_of_measurement": u} if u else {}, "t": self.t}
        ho = self.home(phone_heart_rate=S("66", "bpm"), scale_weight=S("154", "lb"), cat_weight=S("4.1", "kg"), cpu_temperature=S("50", "°C"), phone_daily_steps=S("4100", "steps"), parcel_weight=S("3"), phone_walking_heart_rate_average=S("90", "bpm"))
        self.assertEqual({x["id"][7:] for x in self.h.home_offers(ho)}, {"phone_heart_rate", "scale_weight", "cat_weight", "phone_daily_steps"})
        self.on().set["home"] = ["sensor.phone_heart_rate", "sensor.scale_weight", "sensor.phone_daily_steps"]
        self.assertEqual(self.h.take_home(ho), 3)
        self.assertEqual(self.h.take_home(ho), 0)
        self.assertAlmostEqual(self.h.last("weight")["v"], 69.853, 2)
        self.assertEqual(self.h.last("weight")["tag"], "heard")
        self.assertIn("reported", hl._when_said(self.h.last("heart_rate"), self.t))
        h2 = self.new()                                                      # after a restart the same old value is not new
        h2.set.update(self.h.set)
        self.t += 9999
        ho.states["sensor.scale_weight"]["t"] = self.t
        self.assertEqual(h2.take_home(ho), 0)
        h2.close()


class Loop(Base):
    def test_one_silent_source_does_not_stop_the_others(self):
        """A full store, a broken Home Assistant or one refused key: the rest is still asked, and old readings still fold."""
        self.on()
        self.h.set.update(home=["sensor.x_weight"], keys={"ultrahuman": {"key": "k"}, "garmin": {"key": "k"}})
        asked = []

        async def sync(src):
            asked.append(src)
            raise hl.Bad("no")
        self.h.sync, self.h.fold = sync, lambda: asked.append("fold")
        self.h.take_home = lambda home: 1 / 0
        self.assertTrue(run(hl.turn(self.h, {}, None, home=lambda: object())))
        self.assertEqual(asked, ["fold", "ultrahuman", "garmin"])


class Routes(Base):
    def app(self, commander=True, host=lambda r: r.client.host == "127.0.0.1", hands=None, links=None):
        self.said = []
        app, st = FastAPI(), {"healthlink": self.h, "hub": types.SimpleNamespace(broadcast=self._cast)}

        async def audit(a, d=""):
            self.said.append((a, d))

        async def none():
            return {"links": links or []}
        app.include_router(hl.build_router({"state": st, "audit": audit, "commander": lambda: commander, "host_only": host, "hands": hands or host, "links": none,
                                            "auth": types.SimpleNamespace(phone=lambda raw: {"id": "p1", "name": "Phone"} if raw == "good" else None)}))
        return app

    async def _cast(self, m):
        self.said.append(m)

    def ask(self, app, method, path, ip="127.0.0.1", base="http://127.0.0.1:8765", **kw):
        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 5)), base_url=base) as c:
                return await c.request(method, path, **kw)
        return run(go())

    def test_who_may_read(self):
        self.on()
        self.add("heart_rate", 61)
        pages = ["/api/healthlink", "/api/healthlink/type/heart_rate", "/api/healthlink/export"]
        for app, ip in ((self.app(), "100.64.0.9"), (self.app(commander=False), "127.0.0.1")):
            for p in pages:
                r = self.ask(app, "GET", p, ip)
                self.assertEqual(r.status_code, 403, p)
                self.assertNotIn("61", r.text)
            for p in ("settings", "key", "address", "delete", "live", "sync", "key/remove", "address/remove"):
                self.assertIn(self.ask(app, "POST", "/api/healthlink/" + p, ip, json={"source": "garmin", "id": "x", "all": True, "keep": False}).status_code, (403,), p)
        self.assertEqual(self.h.rows(), 1)
        self.assertTrue(self.h.keep)
        full = self.app(hands=lambda r: True)                              # a phone with FULL CONTROL reads, but deletes and exports nothing
        self.assertEqual(self.ask(full, "GET", pages[0], "100.64.0.9").status_code, 200)
        self.assertEqual(self.ask(full, "GET", pages[2], "100.64.0.9").status_code, 403)
        self.assertEqual(self.ask(full, "POST", "/api/healthlink/delete", "100.64.0.9", json={"all": True}).status_code, 403)
        d = self.ask(self.app(), "GET", pages[0]).json()
        self.assertEqual((d["types"][0]["last"]["text"], d["readings"]), ("61", 1))

    def test_the_address_only_writes(self):
        app = self.app(links=[{"url": "https://pc.example.ts.net/m", "secure": True}])
        r = self.ask(app, "POST", "/api/healthlink/address", json={"kind": "iphone", "name": "iPhone"}).json()
        self.assertEqual(r["url"], "https://pc.example.ts.net/api/healthlink/in")
        self.assertTrue(r["qr"].startswith("<svg"))
        body = {"samples": [{"type": "heart_rate", "value": 70, "unit": "bpm", "time": self.t}]}
        out = dict(ip="100.64.0.9", base="https://pc.example.ts.net")
        go = lambda key, **k: self.ask(app, "POST", "/api/healthlink/in", json=body, headers={"Authorization": f"Bearer {key}"}, **{**out, **k})
        a = go(r["key"])
        self.assertEqual((a.status_code, a.json()["kept"]), (200, 1))
        self.assertEqual(set(a.json()), {"ok", "kept", "refused", "why"}, "an answer never carries a reading")
        self.assertEqual(go(r["key"], base="http://192.0.2.4:8765").status_code, 403, "never over an open connection")
        self.assertEqual(self.ask(app, "GET", "/api/healthlink", headers={"Authorization": f"Bearer {r['key']}"}, **out).status_code, 403)
        self.assertEqual(self.ask(app, "GET", "/api/healthlink/in", **out).status_code, 405)
        self.assertNotIn(r["key"], json.dumps(self.said, default=str))
        self.ask(app, "POST", "/api/healthlink/address/remove", json={"id": r["id"]})
        self.assertEqual(go(r["key"]).status_code, 403)
        for _ in range(12):
            last = go("wrong-key")
        self.assertEqual(last.status_code, 429)
        self.assertEqual(go(r["key"], ip="100.64.0.10").status_code, 403, "another device is not locked out by it")

    def test_no_encrypted_address_no_key(self):
        r = self.ask(self.app(links=[{"url": "http://192.0.2.4:8765/m", "secure": False}]), "POST", "/api/healthlink/address", json={"kind": "iphone"}).json()
        self.assertEqual((r["ok"], r["need"], self.h.set["inbox"]), (False, "mobile", []))

    def test_keep_off_and_size(self):
        n = self.h.new_address("x", "android")
        self.h.set["keep"] = False
        head = {"X-BUCS-Key": n["key"]}
        r = self.ask(self.app(), "POST", "/api/healthlink/in", json={"samples": [{"type": "steps", "value": 1, "time": self.t}]}, headers=head)
        self.assertEqual(r.status_code, 409)
        self.assertFalse(self.h.db_path.exists())
        self.on()
        r = self.ask(self.app(), "POST", "/api/healthlink/in", content=b"[" + b" " * hl.MOST_BYTES + b"]", headers=head)
        self.assertEqual(r.status_code, 422)
        self.assertIn("too big", r.json()["error"])

    def test_the_app_on_a_remembered_phone(self):
        self.on()
        body, go = {"samples": [{"type": "steps", "value": 900, "unit": "count", "start": self.t - 600, "end": self.t}]}, lambda c, base: self.ask(self.app(), "POST", "/api/healthlink/phone", "100.64.0.9", base, json=body, headers={"cookie": f"bucs_phone={c}"})
        self.assertEqual(go("bad", "https://x").status_code, 403)
        self.assertEqual(go("good", "http://x").status_code, 403)
        self.assertEqual(go("good", "https://x").json()["kept"], 1)
        self.assertEqual(self.h.last("steps")["src"], "app")

    def test_news_carry_no_value(self):
        self.on()
        self.ask(self.app(), "POST", "/api/healthlink/settings", json={"agents": {"garmin": True, "evil": True}})
        self.assertIn({"type": "gear"}, self.said)
        self.assertEqual(self.h.set["agents"], {"garmin": True})

    def test_the_page_for_the_phone_holds_nothing(self):
        r = self.ask(self.app(), "GET", "/healthlink/setup", "100.64.0.9")
        self.assertEqual(r.status_code, 200)
        self.assertIn("connect-src 'self'", r.headers["content-security-policy"])
        self.assertNotIn("http://", r.text)

    def test_a_maker_is_not_asked_twice_in_a_minute(self):
        asked = []

        async def fetch(*a):
            asked.append(a)
            return 500, ""
        self.h.fetch = fetch
        self.on().set["keys"]["ultrahuman"] = {"key": "k" * 20}
        app = self.app()
        said = [self.ask(app, "POST", "/api/healthlink/sync", json={"source": "ultrahuman"}).json()["error"] for _ in range(2)]
        self.assertEqual(len(asked), 1)
        self.assertIn("less than a minute", said[1])
        run(hl.turn(self.h, {}, None))
        self.assertEqual(len(asked), 1, "and the loop waits as well")

    def test_no_python_text_in_an_error(self):
        async def fetch(*a, **k):
            raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")
        self.h.fetch = fetch
        r = self.ask(self.app(), "POST", "/api/healthlink/key", json={"source": "ultrahuman", "key": "a-long-enough-key"}).json()
        self.assertFalse(r["ok"])
        self.assertNotRegex(r["error"], r"Errno|getaddrinfo|Error")
        self.assertNotIn("a-long-enough", json.dumps(r))


class Words(unittest.TestCase):
    def test_texts_for_people(self):
        self.assertNotIn("\u2014", (ROOT / "healthlink.py").read_text(encoding="utf-8"))
        page = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)>.*?</\1>", "", hl.SETUP))
        for bad in ("(s)", "!", "\u2014"):
            self.assertNotIn(bad, page, bad)

    def test_when_said(self):
        now = NOON
        self.assertEqual([hl.ago(now - s, now) for s in (5, 60, 180, 7200)], ["just now", "1 minute ago", "3 minutes ago", "2 hours ago"])
        self.assertTrue(hl.ago(now - 86400, now).startswith("yesterday at"))
        self.assertEqual(hl.show("sleep", 425), "7 h 5 min")


if __name__ == "__main__":
    unittest.main()
