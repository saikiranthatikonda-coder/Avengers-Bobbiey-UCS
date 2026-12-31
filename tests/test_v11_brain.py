"""v11 · what BUCS understands: private stores stay out of a prompt that is not about them, dates and clock times mean what was said, "please" loses nothing,
a slow or broken store does not silence what stands beside it. Everything here is made up; nothing asks the internet and nothing acts."""

import asyncio
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import atomicio  # noqa: E402
import dashboard_context as dc  # noqa: E402
import devices  # noqa: E402,F401  (first: it loads the drivers)
import drv_ir  # noqa: E402
import dumbthings as du  # noqa: E402
import finder  # noqa: E402
import intelligence as xi  # noqa: E402
import intents  # noqa: E402
import mobilesections  # noqa: E402
import movement  # noqa: E402
import normal  # noqa: E402
import odds  # noqa: E402
import powersense  # noqa: E402
import premortem  # noqa: E402
import smartgear  # noqa: E402
import tactical  # noqa: E402
import trackrecord  # noqa: E402
import tripwires  # noqa: E402
from tests import test_v101_sentences as old  # noqa: E402

NODE = shutil.which("node")
NOW = datetime(2026, 12, 31, 15, 0).timestamp()                                    # a Thursday
run = asyncio.run


async def silent(*a, **k):
    raise OSError("no internet in a test")


class Case(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        drv_ir._book, du._things = drv_ir.Book(self.dir / "ir.json"), None
        for p in (mock.patch.object(du, "STORE", self.dir / "things.json"), mock.patch.object(powersense, "STORE", self.dir / "power.json")):
            p.start()
            self.addCleanup(p.stop)
        self.th = du.get({})
        self.addCleanup(setattr, du, "_things", None)
        self.addCleanup(setattr, drv_ir, "_book", None)

    def home(self):
        for name, load, place in (("Washing machine", "washer", "Utility"), ("Fridge", "fridge", "Kitchen"), ("CPAP machine", "medical", "Bedroom"), ("Gun safe", "other", "Bedroom closet")):
            t = self.th.put({"name": name, "load": load, "place": place, **({"warranty": "2028-01-01"} if name == "Fridge" else {})})
            self.th.job(t["id"], "Change the filter", 30)

    def state(self) -> dict:
        """The commander's own stores, all filled."""
        e = lambda t, h, m: NS(title=t, start=datetime.now().astimezone() + timedelta(minutes=h), duration_min=m, location="Pune", meet_link="", source="google", attendees=[], id=t, all_day=False, calendar="", status="", kind="", response="")      # noqa: E731
        st = {"rbac": {"role": "commander"}, "agenda": NS(events=[e("Visit to Dr Example", 5, 60), e("Visit to a lawyer", 20, 30)], emails=[], snapshot=lambda: {})}
        st["premortem"], st["trackrecord"] = premortem.Premortem(st, store=self.dir / "a.json"), trackrecord.Record(st, store=self.dir / "b.json")
        st["odds"], st["tripwires"] = odds.Odds(st, store=self.dir / "c.json", fetch=silent), tripwires.Tripwires(st, store=self.dir / "d.json")
        st["rivals"] = xi.Rivals(st, self.dir / "r.json")
        m = st["movement"] = movement.Movement(st, private=self.dir / "mp.json", storm_file=self.dir / "s.json", fetch=silent)
        m.mine["on"]["rhythm"] = True
        return st


class Private(Case):
    """brain-0: a general question gets nothing of the operator's own."""
    GENERAL = ("what is the best washing machine under 30000 rupees", "is the dishwasher safe for wooden spoons", "does the dishwasher kill bacteria", "what does an extended warranty cover", "is the screen damage covered under warranty", "what is infrared light",
               "how to split household chores with a roommate", "how do I read an electricity meter", "how do meter readings work", "what are everyday things made of plastic", "when do I start chemotherapy", "when do I stop taking antibiotics", "how long do I work to earn a pension",
               "when do I start school in Germany", "what is a premortem in project management", "what is a single point of failure", "what is the track record of this fund", "what are rival explanations in statistics", "what is a tripwire", "how do trip wires work",
               "does the washing machine need special detergent for wool", "is the dishwasher on sale", "does the dishwasher run on 110 volts", "which tripwire is best for camping", "is my heart rhythm normal", "how is my circadian rhythm", "how long do I work out to lose weight",
               "what is the best smart watch for sleep", "which smart ring should I buy", "what is apple health", "is it safe to take ibuprofen with alcohol")
    OWN = {"things": ("is the washing machine finished", "is the dishwasher still running", "how long will the washing machine take", "how much power is the washing machine using", "when did I last clean the washing machine", "is the fridge still under warranty", "is my car still under warranty",
                      "when does the warranty of the fridge end", "what household things do I have", "what household chores do I have", "which chores are due", "which old remotes do I have", "what was my last meter reading", "what does the electricity meter say", "show me my things", "how is the washing machine doing",
                      "which warranties of my things end soon", "About EVERYDAY THINGS: what is new?"),
           "movement": ("when do I usually start work", "when do I usually stop", "how long do I work", "how long do I work per day", "when do I use the computer", "how is my work rhythm", "any movement patterns"),
           "intelligence": ("what breaks my day", "show me a premortem for tomorrow", "are your predictions biased", "what is my track record", "what is the single point of failure in my day"),
           "tripwires": ("do my assumptions still hold", "which tripwires are armed", "how is my tripwire", "About TRIPWIRES: do they hold?", "show my tripwires"), "smartgear": ("About SMART DEVICES: which one is live?", "show me the smart devices", "which smart devices are connected", "how did I sleep", "how is my heart rate", "is my smart watch connected")}

    def test_a_general_question_reaches_no_store_of_the_operator(self):
        for q in self.GENERAL:
            self.assertEqual(set(dc.route(q)) & {*self.OWN}, set(), q)

    def test_a_question_about_the_own_things_still_does(self):
        for k, qs in self.OWN.items():
            for q in qs:
                self.assertIn(k, dc.route(q), q)

    async def test_the_prompt_itself(self):
        self.home()
        st = self.state()
        for q in ("what is the best washing machine under 30000 rupees", "when do I start chemotherapy", "what is a premortem in project management"):
            self.assertEqual(await dc.context_for(st, q, True, {"agent": "jarvis", "source": "test"}), "", q)
        b = await dc.context_for(st, "when do I usually start work", True)
        self.assertIn("my_rhythm", b)

    async def test_the_rhythm_only_when_it_is_asked_for(self):
        m = self.state()["movement"]
        self.assertNotIn("my_rhythm", await m.facts("is my cousin usually circling when I start chemotherapy at my work", True))
        self.assertIn("my_rhythm", await m.facts("how long do I work", True))

    async def test_a_medical_thing_and_a_safe_only_by_their_name(self):
        self.home()
        read = lambda q: dc.read_section({}, "things", q, True)      # noqa: E731
        for q in ("is the washing machine finished", "which chores are due", "", "is it safe to leave my washing machine on"):
            d = json.dumps(await read(q))
            self.assertIn("Fridge", d, q)
            self.assertNotIn("CPAP", d, q)
            self.assertNotIn("Gun", d, q)
            self.assertIn("left out here", d, q)
        for q in ("is the filter of my CPAP machine due", "is my CPAP due"):
            d = json.dumps(await read(q))
            self.assertIn("CPAP", d, q)
            self.assertNotIn("Gun", d, q)
        self.th.put({"name": "Safe", "load": "other", "place": "Study"})
        self.assertNotIn("Study", json.dumps(await read("is it safe to run the washing machine")))
        self.assertIn("Study", json.dumps(await read("where is my safe")))
        page = json.dumps(await mobilesections.section({}, "things", True, None))
        self.assertIn("CPAP", page)                                                # the operator's own phone page shows all of it, no model reads that

    def test_a_question_about_one_power_gets_only_that_one(self):
        st = self.state()
        self.assertIn("lawyer", str(xi.told(st, True, "what breaks my day")))
        self.assertIn("lawyer", str(xi.told(st, True, "")))
        for q in ("are your predictions biased", "what were the last weather odds", "is proof mode on"):
            self.assertNotIn("lawyer", str(xi.told(st, True, q)), q)
        self.assertIn("predictions", xi.told(st, True, "are your predictions biased"))


class Sentences(old.Exam):
    """The instant rules, in the small world of the older test."""
    test_every_sentence_goes_to_the_right_place = test_a_question_how_to_do_something_never_does_it = test_without_an_ai_the_nearest_live_answer = None

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.w = old.world()

    async def test_please_at_the_end_changes_nothing(self):
        """brain-6"""
        lost = []
        for l in (ROOT / "tests" / "fixtures" / "sentences.txt").read_text(encoding="utf-8").splitlines():
            if l and not l.startswith("#") and not l.endswith("please"):
                q = l.split("|", 1)[1].rstrip(" .?!")
                a, b = [(await intents.match(self.w, x) or {}).get("intent") for x in (q, f"{q} please")]
                if a and a != b:
                    lost.append((q, a, b))
        self.assertEqual(lost, [])
        for q in ("arm the tripwires please", "I predict the parcel arrives with 70% by Friday please", "Find the solar invoice in my files, please!"):
            self.assertIsNotNone(await intents.match(self.w, q), q)
        add = self.w["note_add"] = mock.AsyncMock(return_value={"ok": True})
        await (await intents.match(self.w, "take a note: buy milk and say please"))["run"]()
        add.assert_awaited_once_with("buy milk and say please")
        self.assertIsNone(await intents.match(self.w, "how to say please"))

    async def test_an_everyday_word_names_no_product(self):
        """brain-1"""
        gear = lambda q: smartgear.intent(self.w, q, q.lower())      # noqa: E731
        for q in ("can you use my speakers", "can you read the weather", "can you read the display", "can you use my camera", "how do I connect a camera", "how do I connect a monitor", "can I connect my monitor", "does bucs work with google", "can you use google",
                  "how do I connect my iphone", "does bucs work with android", "can I connect my samsung galaxy", "can I connect my router", "can I connect my dog", "can I connect my headphones", "can I connect my bluetooth headphones", "can I connect my AirPods", "can you use my airpods", "can you read the temperature", "can you read the humidity"):
            self.assertIsNone(await gear(q), q)
        for q, key in (("can I connect my Oura ring", "oura"), ("can I use my oura ring with bucs", "oura"), ("can I use my garmin watch with bucs", "garmin"), ("can bucs read my garmin", "garmin"), ("can I connect a printer", "printer"), ("can I connect my Meta Quest 3", "quest"), ("can I connect my Apple Watch", "applewatch"), ("can I connect my galaxy watch", "galaxywatch")):
            self.assertEqual((await gear(q))["action"]["target"], key, q)
        self.assertEqual((await intents.match(self.w, "can you read the weather"))["intent"], "weather")
        self.assertEqual((await intents.match(self.w, "can you use my speakers"))["action"]["name"], "audio.select")

    async def test_follow_up_questions_belong_to_the_conversation(self):
        """brain-5"""
        for q in ("what are my options?", "what are my options now", "what is my next move?", "next move", "is that normal for me?", "is this normal for me"):
            self.assertIsNone(await intents.match(self.w, q), q)
        for q in ("what are my tactical options?", "what is my next tactical move?", "tactical options"):
            self.assertEqual((await intents.match(self.w, q))["intent"], "tactical", q)
        for label, q in re.findall(r'\["([^"]+)", "([^"]+)"\]', re.search(r"tactical: \[(.+?)\], tripwires", (ROOT / "static" / "sectiontools.js").read_text(encoding="utf-8"))[1]):
            self.assertTrue(any(rx.match(q.rstrip("?")) for _, rx in tactical._ASKS), f"the button {label}")

    async def test_the_forecast_answers_when_the_weather_runs_do_not(self):
        """brain-4"""
        with tempfile.TemporaryDirectory() as t:
            self.w["odds"] = odds.Odds(self.w, store=Path(t) / "o.json", fetch=silent)
            self.w["odds"].settings(free=True)
            day = time.strftime("%A", time.localtime(time.time() + 2 * 86400))
            days = [{**d, "date": time.strftime("%Y-%m-%d", time.localtime(time.time() + i * 86400)), "day": time.strftime("%A", time.localtime(time.time() + i * 86400))} for i, d in enumerate(old.DAYS)]

            async def get(**k):
                return {**await old.Weather().get(), "daily": days}
            self.w["weather"] = NS(get=get)
            for q in ("what is the chance of rain tomorrow", f"what is the chance of rain on {day} afternoon"):
                say = await (await intents.match(self.w, q))["run"]()
                self.assertIn("don't answer now", say)
                self.assertIn("10% chance of rain", say)
            say = await (await intents.match(self.w, "what are the odds of wind over 40 km/h tomorrow"))["run"]()
            self.assertIn("can't work out", say)                                    # the ordinary forecast can't answer that, so nothing is made up
            with mock.patch.object(xi, "place_of", mock.AsyncMock(return_value={"error": "no place is known yet. Name one"})):
                self.assertIn("10% chance of rain", await (await intents.match(self.w, "what is the chance of rain tomorrow"))["run"]())
            self.w["odds"].settings(free=False)                                       # not chosen yet: the forecast alone, and no word about a silent service
            say = await (await intents.match(self.w, "what is the chance of rain tomorrow"))["run"]()
            self.assertIn("10% chance of rain", say)
            self.assertNotIn("answer now", say)
            say = await (await intents.match(self.w, "what are the odds of wind over 40 km/h tomorrow"))["run"]()
            self.assertIn("free for private use, or your own Open-Meteo key", say)


class Dates(unittest.TestCase):
    """brain-2: a date in the plan is the day that is watched."""

    def test_the_named_day(self):
        f = lambda s: (lambda x: x and tuple(datetime.fromtimestamp(v).strftime("%d.%m %H:%M") for v in x))(tripwires.when(s, NOW))      # noqa: E731
        for s, want in {"picnic on 5 January from 10 to 2 pm": ("05.01 10:00", "05.01 14:00"), "picnic on January 5 at 10": ("05.01 10:00", "05.01 12:00"), "picnic 2027-01-05 at 10": ("05.01 10:00", "05.01 12:00"), "video call from 4 to 5 pm on 12 January": ("12.01 16:00", "12.01 17:00"),
                        "picnic on 5/1 at 10 am": ("05.01 10:00", "05.01 12:00"), "picnic on 1/15 at 10 am": ("15.01 10:00", "15.01 12:00"), "picnic on the 5th at 10": ("05.01 10:00", "05.01 12:00"), "picnic on 5 January": ("05.01 06:00", "05.01 22:00"),
                        "trip from 5 to 8 January": ("05.01 06:00", "08.01 22:00"), "trip January 5 to 8": ("05.01 06:00", "08.01 22:00"), "trip from 30 December to 2 January": ("31.12 15:00", "02.01 22:00"), "picnic on the 5th of January in the evening": ("05.01 17:00", "05.01 22:00"),
                        "trip from January 5 to January 8": ("05.01 06:00", "08.01 22:00"), "trip from 30 December 2026 to 2 January 2027": ("31.12 15:00", "02.01 22:00"), "trip from the 5th to the 8th": ("05.01 06:00", "08.01 22:00"), "wedding on January 2 and 3": ("02.01 06:00", "03.01 22:00"),
                        "trip from 5 January 10 am to 8 January 6 pm": ("05.01 10:00", "08.01 18:00"), "trip from tomorrow to 5 January": ("01.01 06:00", "05.01 22:00"), "run at 10 January 5": ("05.01 10:00", "05.01 12:00"), "run on Jan. 5 at 10": ("05.01 10:00", "05.01 12:00"),
                        "run on 5.1.2027 at 10": ("05.01 10:00", "05.01 12:00"), "run 5/1 at 10": ("05.01 10:00", "05.01 12:00"), "run January the 5th at 10": ("05.01 10:00", "05.01 12:00"), "run on 1st at 10": ("01.01 10:00", "01.01 12:00"),
                        "call on 5 January 3 pm": ("05.01 15:00", "05.01 17:00"), "call 5 January, 15:00": ("05.01 15:00", "05.01 17:00"), "picnic on 5 January, packing tomorrow": ("05.01 06:00", "05.01 22:00")}.items():
            self.assertEqual(f(s), want, s)

    def test_a_number_before_another_word_is_no_date(self):
        for s in ("meeting with 3 marketing people tomorrow at 3 pm", "5 decisions tomorrow at 10", "10 junior players cricket tomorrow from 3 to 5 pm", "walk with 2 separate dogs tomorrow at 3 pm", "cricket tomorrow from 3 to 5 may be rained out", "meeting on the 5th floor tomorrow at 10", "finish 3/4 of the wall tomorrow at 10",
                  "march 5 km tomorrow at 10", "3 to 5 may work for cricket tomorrow", "video call with 5 august members tomorrow at 4 pm", "from 9 to 11 march tomorrow in the parade"):
            self.assertEqual(datetime.fromtimestamp(tripwires.when(s, NOW)[0]).strftime("%d.%m"), "01.01", s)

    def test_the_hours_of_a_plan(self):
        f = lambda s: tuple(datetime.fromtimestamp(v).strftime("%d %H:%M") for v in tripwires.when(s, NOW))      # noqa: E731
        for s, want in {"call tomorrow from 3 pm to 6": ("01 15:00", "01 18:00"), "call tomorrow from 9 to 5": ("01 09:00", "01 17:00"), "call tomorrow from 11 am to 2": ("01 11:00", "01 14:00"), "call tomorrow afternoon from 11 to 2": ("01 11:00", "01 14:00"),
                        "call tonight from 10 to 2": ("31 22:00", "01 02:00"), "call tonight at 1 am": ("01 01:00", "01 03:00"), "call tomorrow evening from 11 to 12": ("01 23:00", "02 00:00"), "call tomorrow from 10 pm to 2 am": ("01 22:00", "02 02:00"), "call tomorrow 3 pm": ("01 15:00", "01 17:00")}.items():
            self.assertEqual(f(s), want, s)

    def test_the_31st_is_in_a_month_that_has_one(self):
        for (y, mo, d), s, want in (((2026, 4, 20), "run on the 31st at 10", "2026-05-31"), ((2027, 1, 31), "run on the 30th at 10", "2027-03-30"), ((2026, 12, 10), "run on the 5th at 10", "2027-01-05"), ((2027, 3, 5), "run on 29/2 at 10", "2028-02-29"), ((2026, 12, 10), "run on 5/1/27 at 10", "2027-01-05")):
            self.assertEqual(datetime.fromtimestamp(tripwires.when(s, datetime(y, mo, d, 9).timestamp())[0]).strftime("%Y-%m-%d"), want, s)

    def test_29_february_is_the_next_one(self):
        now = datetime(2027, 3, 5, 9, 0).timestamp()
        self.assertEqual(datetime.fromtimestamp(trackrecord.day("29 February", now)).strftime("%Y-%m-%d"), "2028-02-29")
        self.assertIsNone(trackrecord.day("31 February", now))
        self.assertIsNone(trackrecord.day("0 March", now))

    def test_the_draft_says_the_day(self):
        d = tripwires.draft("picnic on 12 January from 10 to 2 pm", {}, NOW)
        self.assertTrue(any("12 Jan" in w["says"] for w in d["wires"]), d["wires"])


class Clocks(unittest.TestCase):
    """brain-3: a clock time belongs to the part of the day that is named with it."""

    def ask(self, s):
        o = odds.understand("what are the odds of " + s, NOW)
        return o and (*(datetime.fromtimestamp(o[k]).strftime("%d %H:%M") for k in ("start", "end")), o["place"])

    def test_hours(self):
        for s, want in {"rain tomorrow evening from 6 to 9": ("01 18:00", "01 21:00", ""), "rain tomorrow afternoon at 3": ("01 15:00", "01 16:00", ""), "rain tomorrow from 11 to 2 pm": ("01 11:00", "01 14:00", ""), "rain tonight at 8": ("31 20:00", "31 21:00", ""),
                        "rain tonight from 9 to 11": ("31 21:00", "31 23:00", ""), "rain tomorrow night at 1": ("02 01:00", "02 02:00", ""), "rain tomorrow night from 10 to 12": ("01 22:00", "02 00:00", ""), "rain tomorrow afternoon from 11 to 2": ("01 11:00", "01 14:00", ""),
                        "rain tomorrow from 11 pm to 2": ("01 23:00", "02 02:00", ""), "rain tomorrow morning at 9": ("01 09:00", "01 10:00", ""), "rain tomorrow from 5 to 8 pm in Pune": ("01 17:00", "01 20:00", "Pune"),
                        "rain tomorrow evening from 6 pm to 9": ("01 18:00", "01 21:00", ""), "rain tomorrow from 2 pm to 5": ("01 14:00", "01 17:00", ""), "rain tomorrow from 9 am to 5": ("01 09:00", "01 17:00", ""), "rain tomorrow from 11 to 2": ("01 11:00", "01 14:00", ""),
                        "rain tomorrow night at 1 am": ("02 01:00", "02 02:00", ""), "rain tonight at 1 am": ("01 01:00", "01 02:00", ""), "rain tonight from 1 to 3 am": ("01 01:00", "01 03:00", ""), "rain tomorrow night from 10 to 1 am": ("01 22:00", "02 01:00", ""),
                        "rain tomorrow from 22:00 to 8": ("01 22:00", "02 08:00", "")}.items():
            self.assertEqual(self.ask(s), want, s)

    def test_a_weekday_said_on_that_day(self):
        for s, want in {"rain on Thursday": ("31 15:00", "31 22:00", ""), "rain on Thursday at 5 pm": ("31 17:00", "31 18:00", ""), "rain on Thursday morning": ("07 06:00", "07 12:00", ""), "rain next Thursday": ("07 07:00", "07 22:00", ""), "rain on Friday": ("01 07:00", "01 22:00", "")}.items():
            self.assertEqual(self.ask(s), want, s)

    def test_the_place_or_the_time_may_come_before_the_day(self):
        for s, want in {"rain in Mumbai tomorrow": ("01 07:00", "01 22:00", "Mumbai"), "rain at 5 pm tomorrow": ("01 17:00", "01 18:00", ""), "rain in Mumbai at 5 pm tomorrow": ("01 17:00", "01 18:00", "Mumbai"), "rain in Mumbai tomorrow from 5 to 8 pm": ("01 17:00", "01 20:00", "Mumbai"),
                        "rain tomorrow in Mumbai at 5 pm": ("01 17:00", "01 18:00", "Mumbai"), "rain in Goa tomorrow in the evening": ("01 18:00", "02 00:00", "Goa")}.items():
            self.assertEqual(self.ask(s), want, s)
        for s in ("rain in Mumbai the day after tomorrow", "rain in Goa tomorrow in Pune"):      # not tomorrow, and no two places
            self.assertIsNone(self.ask(s), s)
        self.assertEqual(self.ask("rain in the morning tomorrow"), ("01 06:00", "01 12:00", ""))      # "the morning" is no place


class Home(Case):
    async def test_a_comma_that_groups_is_no_decimal_point(self):
        """brain-7"""
        t = self.th.put({"name": "Electricity meter", "load": "other"})
        self.th.meter(t["id"], "electricity")
        for said, v in {"4,512": 4512, "12,345": 12345, "123,456": 123456, "1,234,567": 1234567, "1,23,456": 123456, "4,512.3": 4512.3, "4512,345": 4512.345, "0,345": .345, "12,34": 12.34, "12 345,678": 12345.678, "4512.3": 4512.3}.items():
            t["meter"]["readings"] = []
            q = du.understand(f"the electricity meter is at {said}", self.th)
            self.assertIn("Noted", await du.answer(q, self.th), said)
            self.assertEqual(t["meter"]["readings"][-1]["v"], v, said)
        t["meter"]["readings"] = []
        r = self.th.reading(t["id"], "4,512")                                       # typed in the page it can be both: BUCS asks
        self.assertTrue(r["ask"])
        self.assertIn("4512", r["why"])
        self.assertTrue(self.th.reading(t["id"], "4,512", yes=True)["ok"])

    async def test_the_warranty_answer_is_a_sentence(self):
        """brain-12"""
        self.th.put({"name": "Fridge", "load": "fridge", "warranty": "2090-01-01"})
        r = await intents.match({}, "is the fridge still under warranty")
        self.assertEqual(r["say"], "The warranty of Fridge runs until 1 January 2090.")
        self.th.put({"name": "Oven", "load": "cooker", "warranty": "2020-01-01"})
        self.assertIn("Oven ended on", (await intents.match({}, "is the oven still under warranty"))["say"])

    async def test_a_phone_that_may_only_ask_gets_the_answer_its_page_shows(self):
        """brain-11"""
        self.home()
        w = next(t for t in self.th.all.values() if t["name"] == "Washing machine")
        self.th.power.watch(w["id"], w["name"], "washer", "plug", "0")
        with mock.patch("rights.guest", lambda: True):
            for q in ("what is due at home", "when did I last change the fridge filter", "is the fridge still under warranty"):
                r = await intents.match({}, q)
                self.assertEqual(r["action"]["name"], "things.ask", q)
                self.assertNotIn("FULL CONTROL", r["say"], q)
            for q in ("is the washing machine finished", "how much power does the washing machine use", "I changed the fridge filter"):      # when somebody is at home, and orders
                r = await intents.match({}, q)
                self.assertIn("FULL CONTROL", r["say"], q)


class Slow(Case):
    async def test_patterns_do_not_wait_for_nasa_nor_for_the_whole_store(self):
        """brain-8"""
        st = self.state()
        m, order = st["movement"], []

        async def nasa(url):
            await asyncio.sleep(3)
            raise OSError("late")
        m._fetch = nasa
        find, slow = m._find, m._slow
        m._find = lambda: (time.sleep(.1), order.append("found"), find())[2]
        m._slow = lambda: (order.append("slow"), time.sleep(1.5), slow())[2]
        t = time.perf_counter()
        d = await dc.read_section(st, "movement", "what is circling over my house", True)
        self.assertTrue(d["ok"], d)
        self.assertLess(time.perf_counter() - t, 1)
        self.assertIn("still being asked", d["storms"])
        self.assertEqual(order, ["found", "slow"])                                   # the big computation does not slow the patterns down
        for x in list(m._run.values()):
            x.cancel()


class Broken(Case):
    """brain-9: a file SQLite can't read takes down only itself, and heals."""

    def spoil(self, name):
        p = self.dir / name
        p.write_bytes(b"this is no database " * 400)
        return p

    async def test_the_overview_goes_on_and_the_old_file_is_kept(self):
        n, f, st = self.spoil("normal.db"), self.spoil("finder.db"), self.state()
        with mock.patch.object(normal, "DB", n), mock.patch.object(finder, "DB", f):
            st["normal"], st["finder"] = normal.Normal(st, n), finder.Finder(st, f)
            st["find"] = st["finder"]
            o = await xi.overview(st)
        self.assertEqual(set(o["powers"]), {"proof", "odds", "record", "premortem", "normal", "find", "rivals"})
        self.assertEqual((o["powers"]["normal"]["line"], o["powers"]["find"]["line"]), ("Switched off", "Pick a folder"))
        for p in (n, f):
            self.assertFalse(p.exists())
            self.assertTrue(p.with_name(p.name + ".broken").read_bytes().startswith(b"this is no database"))
        self.assertIn("put aside", st["normal"].look()["say"])
        self.assertIn("put aside", st["finder"].public()["why"])
        st["normal"].switch(True)                                                   # and a new one starts
        again = normal.Normal({}, n)
        self.assertTrue(again.on)
        again.conn.close()
        st["normal"].forget()
        st["finder"].forget()
        self.assertEqual([x.name for x in self.dir.glob("*.db*")], [])              # "delete everything" takes the broken one along

    def test_a_second_broken_file_does_not_replace_the_first(self):
        for i in range(2):
            p = self.spoil("normal.db")
            p.with_name("normal.db-wal").write_bytes(b"w")
            atomicio.put_aside(p)
        self.assertEqual(sorted(x.name for x in self.dir.glob("*.db*")), ["normal.db.broken", "normal.db.broken-wal", "normal.db.broken2", "normal.db.broken2-wal"])

    def test_a_locked_file_is_not_broken(self):
        p = self.dir / "normal.db"
        normal.Normal({}, p).switch(True)
        with mock.patch.object(normal.sqlite3, "connect", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertRaises(sqlite3.OperationalError):
                normal.Normal({}, p)
        self.assertTrue(p.exists())

    async def test_damage_that_shows_only_later_stays_with_its_own_power(self):
        st = self.state()
        bad = NS(look=mock.Mock(side_effect=sqlite3.OperationalError("database is locked")))
        good = finder.Finder(st, self.dir / "finder.db")
        with mock.patch.object(normal, "get", lambda s: bad), mock.patch.object(finder, "get", lambda s: good):
            o = await xi.overview(st)
        self.assertIn("can't be read", o["powers"]["normal"]["line"])
        self.assertEqual(o["powers"]["find"]["line"], "Pick a folder")

    async def test_pages_damaged_in_the_middle_are_put_aside_and_can_be_deleted(self):
        """The file still opens; only a query over its data meets the damage."""
        def spoilt():
            p = self.dir / "normal.db"
            n = normal.Normal({}, p)
            n.switch(True)
            n.conn.executemany("INSERT INTO v VALUES (?,?,?)", [("cpu", i * 3600, i % 50) for i in range(20000)])
            n.conn.commit()
            n.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            n.conn.close()
            b = bytearray(p.read_bytes())
            b[len(b) // 2:len(b) // 2 + 40000] = bytes([170]) * 40000
            p.write_bytes(b)
            return normal.Normal({}, p)
        n = spoilt()
        with self.assertRaises(sqlite3.DatabaseError):
            n.look()
        self.assertTrue(n.forget()["ok"])                                           # "delete everything" does it all the same
        self.assertEqual(list(self.dir.glob("normal.db*")), [])
        st = self.state()
        st["normal"], st["finder"] = spoilt(), finder.Finder(st, self.dir / "finder.db")
        o = await xi.overview(st)
        self.assertEqual(o["powers"]["normal"]["line"], "Switched off")
        self.assertTrue((self.dir / "normal.db.broken").exists())
        look = st["normal"].look()
        self.assertIn("put aside", look["say"])
        self.assertTrue(look["kept"])                                               # the page offers to delete what was put aside
        st["normal"].forget()
        self.assertEqual((st["normal"].look()["kept"], st["normal"].look()["why"]), (False, ""))


@unittest.skipUnless(NODE, "needs node")
class OldServer(unittest.TestCase):
    """brain-10: the new page on the server that still runs. Pressed in a real browser too; this holds the lines that say it."""
    LATER = "This part starts after BUCS itself has been restarted."

    def js(self, prog):
        r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_tactical_and_tripwires_say_it(self):
        s = (ROOT / "static" / "tactical.js").read_text(encoding="utf-8")
        gots = re.findall(r"^    const got = .+$", s, re.M)
        head = next((l for l in s.splitlines() if "const notYet = " in l), "")
        self.assertEqual(len(gots), 2)
        for got, call in ((gots[0], "got({detail:'Not Found'}, 404)"), (gots[1], "got({detail:'Not Found'}, 404)"), (gots[0], "got({detail:'Not Found'})"), (gots[1], "got({detail:'Not Found'}, 200)")):
            out = self.js(f"const el = {{}}, $ = i => el[i] = el[i] || {{hidden: true}}, put = (e, h) => e.innerHTML = h, draw = () => {{}}, esc = x => x; let d, shownAt;\n{head}\n{got}\n{call};\nconsole.log(JSON.stringify(el));")
            self.assertIn(self.LATER, json.dumps(out), got)
        self.assertFalse(out["tw-note"]["hidden"])

    def test_smart_devices_says_it_in_both_panes(self):
        s = (ROOT / "static" / "smartgear.js").read_text(encoding="utf-8")
        a, b = s.index("  const why = d"), s.index("  let stop = null, timer = 0;")
        later = next((l for l in s.splitlines() if l.strip().startswith("const LATER")), "")
        out = self.js("""let data = null, health = 1, refused = "", seen = []; const stats = () => {}, ask = stats, mine = () => seen.push(["mine", refused]), drawHealth = stats, privacy = () => seen.push(["priv", refused]); globalThis.fetch = async () => ({ json: async () => ({ detail: "Not Found" }) });
        """ + later + "\n" + s[a:b] + "\n(async () => { took({ detail: 'Not Found' }); await loadHealth(); clearTimeout(hbeat); console.log(JSON.stringify(seen)); })();")
        self.assertEqual(dict(out), {"mine": self.LATER, "priv": self.LATER})


if __name__ == "__main__":
    unittest.main()
