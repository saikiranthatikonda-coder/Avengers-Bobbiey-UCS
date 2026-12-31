"""v11.1 · SKYDATA: the free sources read from saved real answers (31 Dec 2026, Pune and London), the sun, the clocks, the runs. No question leaves this PC."""
import asyncio
import datetime
import json
import math
import pathlib
import struct
import sys
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import skydata as sky  # noqa: E402
import unzstd  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "sky"
run = asyncio.run
DAY = 1798675200                                                          # 31 Dec 2026, 00:00 UTC


def clean():
    for d in (sky._cache, sky._silent, sky._flying):
        d.clear()


class Sun(unittest.TestCase):
    def test_rise_and_set(self):
        up, down = sky.rise_set(DAY - 19800, 18.52, 73.86)
        clock = lambda t, o: time.strftime("%H:%M", time.gmtime(t + o))      # noqa: E731
        self.assertEqual((clock(up, 19800), clock(down, 19800)), ("07:06", "18:08"))
        up, down = sky.rise_set(DAY - 3600, 52.52, 13.4)
        self.assertEqual((clock(up, 3600), clock(down, 3600)), ("08:17", "16:01"))
        self.assertEqual(sky.rise_set(DAY, 78.2, 15.6), (None, None))        # Svalbard in December: no sunrise is made up

    def test_uv_and_cloud(self):
        self.assertEqual(sky.uv(-.1, 0, 18), 0)
        self.assertGreater(sky.uv(.9, 0, 18), 9)
        self.assertLess(sky.uv(.9, 100, 18), sky.uv(.9, 0, 18) / 2)
        clear = sky.clear_light(DAY + 5 * 3600, DAY + 8 * 3600, 18.5, 73.9)
        self.assertEqual(round(sky.cloud(28, 40, 350, clear, clear)), 0)
        self.assertGreater(sky.cloud(28, 90, 430, clear * .25, clear), 95)


class Clocks(unittest.TestCase):
    def test_the_zone_of_a_place(self):
        for a, b, z in ((18.52, 73.86, "Asia/Kolkata"), (15.49, 73.83, "Asia/Kolkata"), (27.7, 85.3, "Asia/Kathmandu"), (52.5, 13.4, "Europe/Berlin"), (39.7, -105, "America/Denver"), (0, -140, "Etc/GMT+9")):
            self.assertEqual(sky.zone(a, b), z)
        self.assertEqual(sky.offset("Etc/GMT+9", DAY), -9 * 3600)


class Forecast(unittest.TestCase):
    def setUp(self):
        clean()
        self.addCleanup(clean)
        self.asked, self.silent = [], ()

        async def text(url, timeout=20):
            self.asked.append(url)
            if any(x in url for x in self.silent):
                raise sky.Silent("The weather service gave no usable answer.")
            return (FX / "gfs_pune.csv").read_text(encoding="utf-8") if "pacioos" in url else "[]"

        async def raw(url, rng=""):
            self.asked.append(url)
            return None
        for n, f in (("_text", text), ("_raw", raw)):
            p = mock.patch.object(sky, n, f)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(sky.time, "time", lambda: DAY + 6.5 * 3600)
        p.start()
        self.addCleanup(p.stop)

    def test_six_hour_means_are_taken_apart(self):
        t = [DAY + 3 * 3600 * i for i in range(1, 5)]                       # 03, 06, 09, 12 h UTC
        self.assertEqual(sky.unmix(t, [1, 2, 4, 3]), [1, 3, 4, 2])
        self.assertEqual(sky.unmix(t[1:], [2, 4, 3]), [None, 4, 2])          # without the step before nothing is guessed

    def test_one_question_and_the_place_is_not_in_it(self):
        d = run(sky.answer("forecast", {"latitude": 18.5204, "longitude": 73.8567, "timezone": "auto", "timeformat": "unixtime", "forecast_days": 2, "hourly": "temperature_2m,weather_code,precipitation,uv_index,is_day"}))
        gfs = [u for u in self.asked if "pacioos" in u]
        self.assertEqual(len(gfs), 1)
        self.assertNotRegex(" ".join(self.asked), r"18\.52|73\.8")
        h = d["hourly"]
        self.assertEqual((h["time"][0], h["time"][1] - h["time"][0], len(h["time"])), (DAY - 19800 if (DAY - 19800) in h["time"] else h["time"][0], 3600, len(h["temperature_2m"])))
        day = [v for v, t in zip(h["temperature_2m"], h["time"]) if t < DAY + 18 * 3600]
        self.assertTrue(8 < min(day) < 22 < max(day) < 36, day)
        self.assertEqual({c for c in h["weather_code"]} - {0, 1, 2, 3}, set())       # a dry winter day
        self.assertEqual([u for u, x in zip(h["uv_index"], h["is_day"]) if not x and u > .1], [])

    def test_gusts_nobody_gave_are_not_made_up(self):
        d = run(sky.answer("forecast", {"latitude": 18.52, "longitude": 73.86, "hourly": "wind_gusts_10m", "forecast_days": 1}))
        self.assertEqual(set(d["hourly"]["wind_gusts_10m"]), {None})

    def test_silence_is_an_error_and_not_asked_again_at_once(self):
        self.silent = ("pacioos", "aviationweather")
        for _ in range(2):
            with self.assertRaises(sky.Silent) as c:
                run(sky.answer("forecast", {"latitude": 18.52, "longitude": 73.86, "current": "temperature_2m"}))
        self.assertNotRegex(str(c.exception), r"http|Error")
        self.assertEqual(sum("pacioos" in u for u in self.asked), 1)


class Airports(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads((FX / "metar_london.json").read_text())
        self.now = self.raw[0]["obsTime"] + 600

    def test_the_nearest_that_fits(self):
        got = [x for x in (sky.read_metar(m, self.now) for m in self.raw) if x]
        x = sky.nearest(got, 51.47, -.45)
        self.assertEqual((x["station"], x["temperature_2m"], x["wind_speed_10m"], x["weather_code"], x["km"]), ("EGLL", 6, 27.8, 1, 1))
        self.assertIsNone(sky.nearest(got, 48.8, 2.3))                       # Paris: none within 60 km
        self.assertIsNone(sky.nearest(got, 51.47, -.45, {"temperature_2m": 25}))      # another height or a broken sensor

    def test_an_old_report_is_none(self):
        self.assertIsNone(sky.read_metar(self.raw[0], self.now + 3 * 3600))

    def test_weather_words(self):
        for wx, code in (("+TSRA BR", 95), ("-RA", 61), ("FU", 1), ("MIFG", 1), ("FG", 45), ("VCSH", 1)):
            self.assertEqual(sky.read_metar({**self.raw[0], "wxString": wx}, self.now)["weather_code"], code, wx)


class Air(unittest.TestCase):
    def test_hours_with_a_wrong_date_are_dropped(self):
        vals, ax = sky.read_air((FX / "air_pune.txt").read_text())
        self.assertEqual(len(ax["time"]), 31)
        self.assertEqual({b - a for a, b in zip(ax["time"], ax["time"][1:])}, {3600})
        self.assertGreaterEqual(ax["time"][0], DAY - 86400)
        self.assertGreaterEqual(sum(v is None for v in vals.values()), 3)

    def test_index(self):
        self.assertEqual([sky.aqi(v, sky._PM) for v in (0, 9, 35.4, 125.4, 900, None)], [0, 50, 100, 200, 500, None])


class Runs(unittest.TestCase):
    """One real piece of NOAA's archive: rain of 31 runs around Pune, begun 31 Dec 2026."""

    def setUp(self):
        clean()
        self.addCleanup(clean)
        self.piece = (FX / "runs_piece.blosc").read_bytes()
        self.asked = []
        dims = ["init_time", "ensemble_member", "lead_time", "latitude", "longitude"]

        def var(units):
            inner = [{"name": "bytes"}, {"name": "blosc", "configuration": {"cname": "zstd"}}]
            return {"shape": [2283, 31, 181, 721, 1440], "dimension_names": dims, "data_type": "float32", "attributes": {"units": units}, "chunk_grid": {"configuration": {"chunk_shape": [1, 31, 192, 374, 368]}},
                    "codecs": [{"configuration": {"chunk_shape": [1, 31, 64, 17, 16], "codecs": inner, "index_location": "end"}}]}
        u = {"temperature_2m": "degree_Celsius", "precipitation": "kg m-2 s-1", "cloud_cover": "percent", "wind_gusts_10m": "m s-1"}
        self.meta = {"consolidated_metadata": {"metadata": {v: var(u.get(k, "x")) for k, v in sky.MODELS["noaa"]["vars"].items()}}}
        self.newest = 2282

        async def raw(url, rng=""):
            self.asked.append((url, rng))
            if url.endswith("zarr.json"):
                return json.dumps(self.meta).encode()
            if f"/c/{self.newest}/" not in url:
                return None
            if rng.startswith("-"):
                return struct.pack("<QQ", 100, len(self.piece)) * ((int(rng[1:]) - 4) // 16) + b"crc!"
            return self.piece
        p = mock.patch.object(sky, "_raw", raw)
        p.start()
        self.addCleanup(p.stop)

    def test_the_whole_piece_opens(self):
        b = unzstd.blosc(self.piece)
        import hashlib
        self.assertEqual((len(b), hashlib.sha256(b).hexdigest()[:12]), (2158592, "fb52c37497ae"))      # the same as another reader (Node's) gave

    def test_broken_pieces_are_refused(self):
        for bad in (b"", self.piece[:-9], self.piece[:200], b"\0" * 64, self.piece[:3000] + bytes(200) + self.piece[3200:]):
            with self.assertRaises(ValueError):
                unzstd.blosc(bad)

    def test_31_runs_hour_by_hour(self):
        d = run(sky.runs("noaa", 18.52, 73.86, DAY + 9 * 3600, DAY + 12 * 3600, ("precipitation",)))
        rows = sky.rows_of(d["hourly"], "precipitation")
        self.assertEqual((len(rows), d["run"], len(d["hourly"]["time"])), (31, DAY, len(rows[0])))
        self.assertTrue(all(v is not None and v >= 0 for r in rows for v in r))
        self.assertNotRegex(" ".join(u for u, _ in self.asked), r"18|73")

    def test_the_day_before_answers_until_the_new_one_is_there(self):
        self.newest = 2281
        d = run(sky.runs("noaa", 18.52, 73.86, DAY + 9 * 3600, DAY + 12 * 3600, ("precipitation",)))
        self.assertEqual(d["run"], DAY - 86400)

    def test_another_layout_is_refused_not_misread(self):
        self.meta["consolidated_metadata"]["metadata"]["temperature_2m"]["attributes"]["units"] = "K"
        with self.assertRaises(sky.Silent):
            run(sky.runs("noaa", 18.52, 73.86, DAY + 9 * 3600, DAY + 12 * 3600, ("precipitation",)))

    def test_a_step_becomes_hours(self):
        s = sky.spread("noaa", "precipitation", [math.nan, 1 / 3600, 2 / 3600], [0, 3, 6], DAY)
        self.assertEqual([s[DAY + h * 3600] for h in range(1, 7)], [1, 1, 1, 2, 2, 2])
        s = sky.spread("noaa", "cloud_cover", [None, 20, 50], [0, 3, 6], DAY)                       # 50 is the mean of six hours
        self.assertEqual((s[DAY + 3600], s[DAY + 6 * 3600]), (20, 80))
        s = sky.spread("ecmwf", "temperature_2m", [10, 16], [0, 3], DAY)
        self.assertEqual([s[DAY + h * 3600] for h in (1, 2, 3)], [12, 14, 16])
        self.assertEqual([sky.lead_hours("ecmwf", i) for i in (48, 49, 84)], [144, 150, 360])
        self.assertEqual([sky.lead_hours("noaa", i) for i in (80, 81, 180)], [240, 246, 840])


class Clouds(unittest.TestCase):
    """SKY WINDOW asks the weather service how much of the sky is covered."""
    def test_one_question_for_many_hours_and_unknown_stays_unknown(self):
        import weather
        now, asked = time.time(), []

        async def answer(kind, p, wait=None):
            asked.append(p)
            if len(asked) == 1:
                raise sky.Silent("no answer")
            return {"hourly": {"time": [int(now) + 3600 * i for i in range(4)], "cloud_cover": [10, None, 80, 90]}}
        w = weather.WeatherService()
        with mock.patch("skydata.answer", answer):
            self.assertIsNone(asyncio.run(w.clouds(18.5204, 73.8567, now)))
            self.assertIsNone(asyncio.run(w.clouds(18.5204, 73.8567, now)))      # silent: not asked again at once
            self.assertEqual(len(asked), 1)
            w._sky = None
            self.assertEqual([asyncio.run(w.clouds(18.5204, 73.8567, now + 3600 * h)) for h in (0, 2, 3, 30)], [10, 80, 90, None])
        self.assertEqual((len(asked), asked[1]["latitude"]), (2, 18.52))


class TwoSources(unittest.TestCase):
    """The first source was gone for minutes on the day this was written: the second one starts beside it, and nobody waits for a time-out."""
    ROW = {"t": 1798700400, "temperature_2m": 21.0, "precipitation": 0.0, "cloud_cover": 5}

    def ask(self, first, second):
        async def go():
            with mock.patch.multiple(sky, SOON=.05, hours=first, alone=second, zone=lambda a, b: "Etc/GMT"), mock.patch("time.time", lambda: 1798700400.0):
                return await sky.forecast(50.0, 8.0, {"hourly": "temperature_2m", "runs": False}, 5.0)
        return asyncio.run(go())

    def source(self, wait, temp):
        async def f(*a, **k):
            await asyncio.sleep(wait)
            if temp is None:
                raise sky.Silent("no answer")
            return [{**self.ROW, "temperature_2m": temp}]
        return f

    def test_who_answers(self):
        for first, second, temp, by in (((0, 1.0), (0, 2.0), 1.0, sky.PAGES["forecast"][0]), ((3, 1.0), (0, 2.0), 2.0, sky.MODELS["noaa"]["name"]), ((0, None), (.1, 2.0), 2.0, sky.MODELS["noaa"]["name"]),
                                        ((.15, 1.0), (0, None), 1.0, sky.PAGES["forecast"][0]), ((.1, 1.0), (.6, 2.0), 1.0, sky.PAGES["forecast"][0])):
            t = time.monotonic()
            d = self.ask(self.source(*first), self.source(*second))
            self.assertEqual((d["hourly"]["temperature_2m"], d["by"]), ([temp], by), (first, second))
            self.assertLess(time.monotonic() - t, 2)

    def test_a_server_known_to_be_gone(self):
        with mock.patch.dict(sky.gone, {sky.GFS.split("/")[2]: 1798700390.0}, clear=True), mock.patch.object(sky, "SOON", 3):
            t = time.monotonic()

            async def go():
                with mock.patch.multiple(sky, hours=self.source(3, 1.0), alone=self.source(0, 2.0), zone=lambda a, b: "Etc/GMT"), mock.patch("time.time", lambda: 1798700400.0):
                    return await sky.forecast(50.0, 8.0, {"hourly": "temperature_2m", "runs": False}, 5.0)
            self.assertEqual(asyncio.run(go())["by"], sky.MODELS["noaa"]["name"])
            self.assertLess(time.monotonic() - t, 1.5)

    def test_nobody_answers(self):
        with self.assertRaises(sky.Silent):
            self.ask(self.source(0, None), self.source(.1, None))

    def test_a_map_without_the_model(self):
        """The first source is silent: the airports still say what they measured, and a place without one stays empty instead of getting a neighbour's value."""
        async def grid(*a, **k):
            raise sky.Silent("no answer")

        def ask(found):
            async def ports(*a):
                return found
            with mock.patch.multiple(sky, grid=grid, airports=ports):
                return asyncio.run(sky.many([(50.0, 8.0), (52.0, 11.0)], {"current": "temperature_2m,weather_code"}))
        now = time.time()
        port = {"station": "EDXX", "name": "Example", "lat": 50.02, "lon": 8.02, "t": now - 600, "temperature_2m": 4.0, "weather_code": 3}
        a, b = ask([port])
        self.assertEqual((a["current"]["temperature_2m"], a["measured"]["station"], b["current"], b["measured"]), (4.0, "EDXX", None, None))
        with self.assertRaises(sky.Silent):
            ask([])


class Phones(unittest.TestCase):
    """What SkyTest.java and SkyTests.swift compare the phones with is what this PC makes of the same table."""
    def test_the_expected_numbers_are_the_pcs(self):
        d = pathlib.Path(__file__).parent / "fixtures" / "sky"
        la, lo, now, off = 18.52, 73.86, 1798699200, 19800               # no two grid points equally far away: which of them counts would be chance
        rows = sky.hours_of(sky._mix(sky.read_grid((d / "gfs_phone.csv").read_text(encoding="utf-8")), la, lo), la, lo)
        c, day0 = min(rows, key=lambda r: abs(r["t"] - now)), (now + off) // 86400 * 86400 - off
        day = sky._day([r for r in rows if day0 < r["t"] <= day0 + 86400], day0, la, lo)
        hm = lambda t: time.strftime("%H:%M", time.gmtime(t + off))      # noqa: E731
        self.assertEqual((d / "phone_expected.txt").read_text(encoding="utf-8").split(), [str(x) for x in (
            c["temperature_2m"], c["apparent_temperature"], c["relative_humidity_2m"], c["wind_speed_10m"], c["weather_code"], time.strftime("%Y-%m-%d", time.gmtime(day0 + off)),
            day["temperature_2m_max"], day["temperature_2m_min"], day["weather_code"], day["precipitation_probability_max"], hm(day["sunrise"]), hm(day["sunset"]))])

    def second(self, name: str, la: float, lo: float, now: int, off: int) -> str:
        """The second source of the phones (DWD through Bright Sky), worked out in another way than on the phones: day by day out of plain lists."""
        d = json.loads((pathlib.Path(__file__).parent / "fixtures" / "sky" / f"dwd_{name}.json").read_text(encoding="utf-8"))
        up = lambda v: math.floor(v + .5)                                 # noqa: E731  as Java rounds
        rows = []
        for w in d["weather"]:
            t = datetime.datetime.fromisoformat(w["timestamp"]).timestamp()
            rh = w["relative_humidity"] if w["relative_humidity"] is not None else min(100, 100 * math.exp(17.27 * w["dew_point"] / (237.7 + w["dew_point"])) / math.exp(17.27 * w["temperature"] / (237.7 + w["temperature"])))
            mm = max(.1, w["precipitation"] or 0)
            step = 0 if mm < 2.5 else 1 if mm < 7.6 else 2
            cl = w["cloud_cover"]
            code = {"thunderstorm": 95, "fog": 45, "rain": 61 + 2 * step, "snow": 71 + 2 * step, "sleet": 71 + 2 * step, "hail": 71 + 2 * step}.get(w["condition"], 0 if cl < 15 else 1 if cl < 35 else 2 if cl < 75 else 3)
            rows.append((t, w, rh, code))
        t, w, rh, code = min(rows, key=lambda r: abs(r[0] - now))
        feels = w["temperature"] + .33 * rh / 100 * 6.105 * math.exp(17.27 * w["temperature"] / (237.7 + w["temperature"])) - .7 * w["wind_speed"] / 3.6 - 4
        who = next(s for s in d["sources"] if s["id"] == w["source_id"])
        day0 = (now + off) // 86400 * 86400 - off
        days = []
        for i in range(7):
            of = [r for r in rows if day0 + i * 86400 < r[0] <= day0 + (i + 1) * 86400]
            if len(of) < (20 if i else 1):
                break
            some = [r[1]["precipitation"] for r in of if r[1]["precipitation"] is not None]
            wet = [r[3] for r in of if r[3] > 50]
            sky_ = sorted(min(3, r[3]) for r in of if math.degrees(math.asin(sky.sun(r[0], la, lo))) > -.833) or sorted(min(3, r[3]) for r in of)
            p = [r[1][k] for r in of for k in ("precipitation_probability", "precipitation_probability_6h") if r[1][k] is not None]
            days.append(f"{time.strftime('%d', time.gmtime(day0 + off + i * 86400))}/{max(wet) if wet and (sum(some) >= .5 if some else len(wet) >= 2) else sky_[len(sky_) // 2]}/"
                        f"{up(max(r[1]['temperature'] for r in of))}/{up(min(r[1]['temperature'] for r in of))}/{max(p) if p else -1}")
        rest = str(sum(day0 < r[0] <= day0 + 86400 for r in rows) < 18).lower()
        return " ".join([who["station_name"].title().replace(" ", "_") + f",_{up(who['distance'] / 1000)}_km_away", rest, str(len(days)), str(code), *(str(up(v)) for v in (w["temperature"], rh, feels, w["wind_speed"])), *days])

    def test_the_second_source_of_the_phones(self):
        want = (pathlib.Path(__file__).parent / "fixtures" / "sky" / "phone_second.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual([self.second("london", 51.5, -.1, 1798718400, 0), self.second("bengaluru", 13.0, 77.6, 1798718400, 19800)], want)


class Connect(unittest.TestCase):
    """PacIOOS leaves single connections without any answer: the next one is tried, but not for ever, and a refusal is not repeated."""
    def ask(self, *what):
        import httpx
        left, seen = list(what), []

        async def get(c, url, **k):
            seen.append(url)
            x = left.pop(0)
            if isinstance(x, Exception):
                raise x
            return httpx.Response(x, text="data")
        with mock.patch.object(httpx.AsyncClient, "get", get):
            try:
                return asyncio.run(sky._text("https://weather.example/x")), len(seen)
            except (httpx.HTTPError, sky.Silent) as e:
                return type(e).__name__, len(seen)

    def test_the_next_connection(self):
        import httpx
        no = httpx.ConnectTimeout("no answer")
        self.assertEqual(self.ask(200), ("data", 1))
        self.assertEqual(self.ask(no, 200), ("data", 2))
        self.assertNotIn("weather.example", sky.gone)
        self.assertEqual(self.ask(no, no, no, 200), ("ConnectTimeout", 3))
        self.assertIn("weather.example", sky.gone)
        self.addCleanup(sky.gone.clear)
        self.assertEqual(self.ask(httpx.ConnectError("refused"), 200), ("ConnectError", 1))
        self.assertEqual(self.ask(httpx.ReadTimeout("slow"), 200), ("ReadTimeout", 1))
        self.assertEqual(self.ask(503, 200), ("Silent", 1))


if __name__ == "__main__":
    unittest.main()
