"""v10.1 · an instant answer only when BUCS understands the whole sentence; everything else goes to the agent. Instant rules run before the AI, so a rule
that takes a sentence it does not understand gives a wrong answer, or does something nobody asked for ("how do I lock my computer automatically?")."""

import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import disaster  # noqa: E402
import facts  # noqa: E402
import horizon  # noqa: E402
import intents  # noqa: E402
import places  # noqa: E402

DAYS = [{"date": f"2026-12-{24 + i}", "day": d, "label": "Clear", "high_c": 30, "low_c": 17, "rain_pct": 10, "rain_mm": 0, "uv": 6, "sunrise": "07:03", "sunset": "18:04", "wind_kmh": 9}
        for i, d in enumerate(("Thursday", "Friday", "Saturday", "Sunday", "Monday", "Tuesday", "Wednesday"))]
KNOWN = {n.lower(): n for n in ("Goa", "Delhi", "Mumbai", "London", "Tokyo", "New York", "Paris")}


class Weather:
    async def get(self, **k):
        return {"city": "Pune", "lat": 18.5, "lon": 73.9, "temp_c": 26, "label": "Clear", "code": 0, "feels_c": 27, "humidity": 47, "wind_kmh": 5, "daily": DAYS, "utc_offset_s": 19800}


class Net:
    last_latency_ms = 9

    def snapshot(self):
        return {"speed": {"ok": True, "down_mbps": 90, "up_mbps": 40}, "latency_ms": 9, "loss_pct": 0}


class Agenda:
    def snapshot(self):
        return {"source": "google", "intel": {"meetings_today": 2}, "events": [{"title": "Standup", "minutes_until": 30}], "emails": [{"subject": "Hi", "sender": "a@b.c", "priority": "priority"}]}


class Radar:
    async def snapshot(self, km):
        return {}

    def summary_text(self, snap):
        return "2 aircraft"


def world() -> dict:
    d = disaster.Disaster({}, store=Path(tempfile.mkdtemp(prefix="bucs-v101-")) / "disaster.json")
    for c in d.cache.values():
        c["last_ok"] = time.time()
    d.cache["status"]["services"] = [{"name": n, "indicator": "none", "description": "All Systems Operational", "severity": 0, "incidents": 0, "url": ""} for n in ("GitHub", "OpenAI", "Claude")]
    said = lambda t: NS(summary=lambda *a: t, summary_text=lambda *a: t, touch=lambda: None, ran_at=1)
    return {"note_add": never, "app": object(), "sysmon": NS(latest={"cpu": 12.0, "mem": 85.0, "disk": 38.0}), "weather": Weather(), "net": Net(), "agenda": Agenda(), "news": NS(recent=[{"title": "T", "source": "S"}] * 3), "radar": Radar(),
            "disaster": d, "geo": {"lat": 18.5, "lon": 73.9, "city": "Pune", "country": "India"},
            **{k: said(k) for k in ("threats", "memory", "doomsentinel", "privacy", "mesh", "correlate", "trips", "timemachine", "osint")}}


async def find(q, home="", sure=False):
    n = KNOWN.get(q.lower())
    return {"name": n, "short": n, "lat": 1.0, "lon": 2.0} if n else None


async def no_hours(self, lat, lon):
    return None, None, None, "off"


def never(*a, **k):
    raise AssertionError("a test must never act on this computer")


class Exam(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import browser
        import win_actions
        ps = [mock.patch.object(places, "find", find), mock.patch.object(horizon.Horizon, "hourly", no_hours), mock.patch("subprocess.Popen", never), mock.patch("webbrowser.open", never)]
        ps += [mock.patch.object(win_actions, n, never) for n in ("open_app", "open_program", "switch_to", "lock_screen", "media_key", "open_folder") if hasattr(win_actions, n)] + [mock.patch.object(browser, "open_url", never)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)

    async def taken_by(self, q):
        """(rule, intent) of the first rule that takes the sentence; only looked at, never carried out."""
        low = re.sub(r"\s+", " ", q.lower()).strip()
        if intents._HOWTO.search(low) and not low.strip(" ?").endswith("how do i look"):
            return "AI", "AI"
        for text in dict.fromkeys([low, intents.normalize(q)]):
            for h in intents.HANDLERS:
                try:
                    r = await h(self.w, text, text)
                except (KeyError, TypeError, AttributeError):
                    if h.__name__ == "i_facts":
                        raise
                    r = None                                   # a part this small world does not have
                if r:
                    return h.__name__[2:], r.get("intent") or h.__name__[2:]
        return "AI", "AI"

    async def test_every_sentence_goes_to_the_right_place(self):
        self.w, wrong = world(), []
        rows = [l.split("|", 1) for l in (ROOT / "tests" / "fixtures" / "sentences.txt").read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
        self.assertGreater(len(rows), 350)
        for want, q in rows:
            rule, intent = await self.taken_by(q)
            if not {rule, intent} & set(want.split("/")):
                wrong.append(f"{q!r}: wanted {want}, got {rule}/{intent}")
        self.assertEqual(wrong, [])

    async def test_a_question_how_to_do_something_never_does_it(self):
        for q in ("how do I lock my computer automatically?", "how can I open the camera in python", "why does my volume go up by itself", "how to delete all my emails", "show me how to turn off the lights",
                  "how does youtube open videos so fast", "why is notepad opening on startup"):
            self.assertIsNone(await intents.match(world(), q), q)
        self.assertEqual((await intents.match(world(), "how do I look"))["intent"], "vision")

    async def test_without_an_ai_the_nearest_live_answer(self):
        w = world()
        r = await facts.nearest(w, "is it safe outside?")
        self.assertIn("can't judge that", r["say"])
        self.assertIn("26 degrees", r["say"])
        self.assertIsNone(await facts.nearest(w, "what is the capital of France?"))
        self.assertEqual(facts.understand("any alerts near me").topic, "hazards")
        self.assertEqual(facts.understand("who is flying over me?").topic, "planes")
        self.assertIsNone(facts.understand("who is flying the plane in top gun"))


OURS = ["the vision digest is not showing anything, fix it", "why is the agenda not loading", "add a new panel for crypto prices", "the news feed is broken",
        "fix the global map", "the dashboard has a bug", "why doesn't the weather card update", "debug the orb", "the radar panel is not updating", "remove the arena section",
        "something is wrong with the agenda panel, fix it", "implement a dark mode button on the dashboard", "jarvis, the fleet panel won't load", "fix this bug in bucs",
        "the microphone button doesn't work", "the map isn't loading", "investigate why the inbox panel is empty", "the travel section shows an error"]
NOT_OURS = ["there's a bug in my python code", "fix the error on this page of my essay", "why is my screen flickering", "is the news about the crash true",
            "investigate the weather in paris last summer", "the weather app on my phone is not working", "fix my calendar for tomorrow, move the 3 pm to 4",
            "what does error code 500 mean", "my car is broken, what now", "debug this code for me", "how do I fix a broken laptop screen",
            "there was a crash on the highway, any news", "write an apology for the server error", "the voice of the singer is broken in this song",
            "tell me about the network crash of 2008", "my printer is not working", "diagnose my cough", "a bug bit me, what should I do", "explain this error message",
            "is a broken screen repair expensive", "why is the sky not green", "help me repair my relationship", "implement quicksort in python code",
            "add a button to my html page", "remove the background section from this essay", "the calendar on my wall is broken", "why did you do it",
            "why should i apply for this job"]
APPROVALS = [("proposed", q, "dev.apply") for q in ("apply the fix", "yes, apply it", "ok do it", "go ahead", "please go ahead and apply it")] + \
            [("applied", "undo that", "dev.undo"), ("applied", "roll back the change", "dev.undo"), ("applied", "revert it please", "dev.undo"), ("applied", "keep it", "dev.keep"),
             ("applied", "looks good, keep it", "dev.keep"), ("applied", "ship it", "dev.ship")] + \
            [("proposed", "should i apply for this job", None), ("proposed", "do it yourself ideas for the garden", None), ("applied", "undo my last calendar change", None),
             ("applied", "what does it mean to roll back a law", None), ("applied", "keep it up", None)]


def workshop(stage):
    done = []

    def job(name):
        async def act(*a, **k):
            done.append(name)
            return {"ok": True, "changed": [], "tests": {"ok": True}, "summary": "", "commit": "abc", "pushed": True}
        act.__name__ = name
        return act
    return mock.Mock(job={"stage": stage} if stage else None, **{n: job(n) for n in ("apply", "undo", "ship", "keep")}), done


class Engineering(unittest.IsolatedAsyncioTestCase):
    """Work on BUCS's own code starts only when BUCS is meant, and a waiting change is approved only when nothing else is said."""

    async def test_only_requests_about_bucs_start_a_diagnosis(self):
        for stage in (None, "proposed", "applied"):
            for wanted, sentences in ((True, OURS), (False, NOT_OURS)):
                for q in sentences:
                    dev, done = workshop(stage)
                    r = await intents.match({"dev": dev}, q)
                    self.assertEqual(bool(r and r.get("intent") == "dev"), wanted, (stage, q))
                    if wanted:
                        self.assertEqual(r["action"]["name"], "dev.diagnose", (stage, q))
                    self.assertEqual(done, [], q)

    async def test_approvals(self):
        for stage, q, name in APPROVALS:
            dev, done = workshop(stage)
            r = await intents.match({"dev": dev}, q)
            got = (r.get("action") or {}).get("name") if r and r.get("intent") == "dev" else None
            self.assertEqual(got, name, (stage, q))
            if name is None:
                self.assertEqual(done, [], q)


if __name__ == "__main__":
    unittest.main()
