"""Self-healing watchdog: real repairs, honest escalation, grounded AI diagnosis."""

import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import selfheal  # noqa: E402


class Hub:
    def __init__(self): self.msgs = []
    async def broadcast(self, m): self.msgs.append(m)


class Feed:
    def __init__(self, ok_after_refresh=True):
        self.last_ok = 0.0; self.calls = 0; self._ok = ok_after_refresh
    async def get(self):
        self.calls += 1
        if self._ok: self.last_ok = time.time()
    fetch_top = get


class Brain:
    route_counts = {"claude": 8, "template": 2}; provider_name = None; mode = "llm"
    def __init__(self): self.prompts = []
    async def think(self, prompt, agent="jarvis", timeout=60):
        self.prompts.append(prompt); return "The weather feed is stale; it was refreshed. No action needed."


class Watchdog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(selfheal, "STATE_FILE", Path(self.tmp.name) / "selfheal.json"); self.p.start()

    def tearDown(self):
        self.p.stop(); self.tmp.cleanup()

    def run_(self, coro):
        return asyncio.run(coro)

    def test_crashed_task_is_restarted_and_stale_feeds_refreshed(self):
        async def go():
            started = []

            async def crashes():
                raise RuntimeError("boom")

            async def healthy():
                started.append(1); await asyncio.sleep(3600)
            dead = asyncio.create_task(crashes()); await asyncio.sleep(0)
            st = {"hub": Hub(), "runtime_started": True, "runtime_tasks": {"telemetry": dead},
                  "runtime_factories": {"telemetry": healthy}, "weather": Feed(), "news": Feed(), "brain": Brain()}
            sh = selfheal.SelfHeal(st)
            snap = await sh.run_checks(repair=True)
            await asyncio.sleep(0)
            alive = not st["runtime_tasks"]["telemetry"].done()
            st["runtime_tasks"]["telemetry"].cancel()
            return snap, started, alive, st
        snap, started, alive, st = self.run_(go())
        self.assertTrue(alive and started, "crashed task must be running again")
        self.assertTrue(any("restarted the 'telemetry' background task" in e["msg"] and "boom" in e["msg"] for e in snap["log"]))
        self.assertEqual(snap["checks"]["weather"]["status"], "ok")             # stale feed refreshed
        self.assertTrue(any("weather was stale; refreshed" in e["msg"] for e in snap["log"]))

    def test_no_repairs_when_auto_repair_is_off(self):
        async def go():
            st = {"hub": Hub(), "runtime_started": True, "weather": Feed(), "news": Feed()}
            sh = selfheal.SelfHeal(st)
            snap = await sh.run_checks(repair=False)
            return snap, st
        snap, st = self.run_(go())
        self.assertEqual(st["weather"].calls, 0)
        self.assertEqual(snap["checks"]["weather"]["status"], "warn")

    def test_restart_only_under_the_launcher_and_never_in_a_loop(self):
        async def go(env):
            ends, hub = [], Hub()
            sh = selfheal.SelfHeal({"hub": hub, "exit_soon": ends.append})
            with mock.patch.dict(os.environ, env, clear=False):
                await sh._restart("event_loop")
                first = list(ends)
                await sh._restart("event_loop")                     # second time inside the cooldown
            return first, ends, sh.log, [m["msg"] for m in hub.msgs if m.get("event") == "restarting"]
        os.environ.pop("BUCS_LAUNCHER", None)
        self.assertEqual(self.run_(go({}))[:2], ([], []))           # nothing to relaunch it → hold
        first, both, log, told = self.run_(go({"BUCS_LAUNCHER": "1"}))
        self.assertEqual((first, both), (["restart"], ["restart"]))  # cooldown: no restart loop
        self.assertTrue(any("already happened" in e["msg"] for e in log))
        self.assertEqual(told, ["BUCS restarts itself: it no longer answered in time."])

    def checks(self, cpu, mb, passes, apart=30.0, spin=False):
        """`passes` watchdog passes, `apart` seconds from each other, of a BUCS that uses this much. (restarts, log, last checks)"""
        import threading
        import types

        import psutil
        import travel  # noqa: F401
        ends, clock, over = [], [time.time()], threading.Event()

        def hard_work():
            while not over.is_set():
                sum(range(40000))
                time.sleep(0.001)                                    # the others get their turn

        async def go():
            sh = selfheal.SelfHeal({"hub": Hub(), "exit_soon": ends.append})
            sh._ai_ts = clock[0] + 9e9                               # no diagnosis here
            sh._proc = types.SimpleNamespace(cpu_percent=lambda x: cpu, memory_info=lambda: types.SimpleNamespace(rss=mb * 1048576), threads=psutil.Process().threads)
            for _ in range(passes):
                await sh.run_checks(repair=True)
                clock[0] += apart
            return sh
        if spin:
            threading.Thread(target=hard_work, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"BUCS_LAUNCHER": "1"}), mock.patch.object(selfheal, "time", mock.Mock(wraps=time, time=lambda: clock[0])), \
                    mock.patch("psutil.virtual_memory", lambda: types.SimpleNamespace(total=16 * 2 ** 30)), mock.patch.object(selfheal, "HERE", Path(__file__).resolve().parent):
                sh = self.run_(go())
        finally:
            over.set()
        return ends, [e["msg"] for e in sh.log], sh.checks

    def test_being_busy_is_no_failure(self):
        """Up to v10.1 BUCS restarted itself after 90 s above 90% of ONE core, in the middle of the work; writing down speech takes several."""
        ends, log, checks = self.checks(cpu=640, mb=900, passes=8, spin=True)
        self.assertEqual((ends, checks["cpu"]["status"] in ("ok", "warn"), checks["memory"]["status"]), ([], True, "ok"))
        self.assertRegex(checks["cpu"]["detail"], r"^\d+% of this computer$")
        self.assertEqual(len(log), 1, log)                          # one line, and it names who works
        self.assertRegex(log[0], r"^BUCS has been busy for \d+ s \(640% of one core\), mostly in test_selfheal\.hard_work$")

    def test_a_busy_library_is_named_by_who_waits_for_it(self):
        """Whisper works in threads of its own, and Python knows nothing about them."""
        import itertools
        import threading
        import types
        over, steps = threading.Event(), itertools.count()

        def writes_down_speech():
            while not over.is_set():
                time.sleep(0.02)                                     # inside the library: nothing of it is a waiting thread of Python

        def waits_for_work():
            over.wait()
        for f in (writes_down_speech, waits_for_work):
            threading.Thread(target=f, daemon=True).start()
        sh = selfheal.SelfHeal({})
        sh._proc = types.SimpleNamespace(threads=lambda: [types.SimpleNamespace(id=1, user_time=float(next(steps)), system_time=0.0)])
        try:
            with mock.patch.object(selfheal, "HERE", Path(__file__).resolve().parent):
                self.assertEqual(sh._busiest(), "test_selfheal.writes_down_speech")
        finally:
            over.set()

    def test_the_page_says_so_and_comes_back(self):
        js = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text(encoding="utf-8")
        part = js[js.index('case "system":'):js.index('case "update":\n')]
        for need in ('msg.event === "restarting" && !window._bucsStopping', "sysOverlay(", "escapeHTML(msg.msg)}<br>", "waitForReturn()"):
            self.assertIn(need, part)

    def test_only_memory_that_keeps_growing_restarts(self):
        self.assertEqual(self.checks(cpu=5, mb=3200, passes=9)[0], [])              # a large speech model on 16 GB
        self.assertEqual(self.checks(cpu=5, mb=6000, passes=2)[0], [])
        self.assertEqual(self.checks(cpu=5, mb=6000, passes=3)[0], ["restart"])
        self.assertEqual(self.checks(cpu=5, mb=6000, passes=9, apart=1.0)[0], [])   # impatient clicks on RUN CHECKS

    def test_ai_diagnosis_is_grounded_in_measured_checks(self):
        async def go():
            b = Brain()
            sh = selfheal.SelfHeal({"hub": Hub(), "brain": b})
            sh.checks = {"weather": {"status": "warn", "detail": "stale: 45 min old", "value": 2700, "ts": time.time()}}
            r = await sh.diagnose()
            return r, b.prompts[0]
        r, prompt = self.run_(go())
        self.assertTrue(r["ok"])
        self.assertIn("stale: 45 min old", prompt)                   # the real measurement is in the prompt
        self.assertIn("Do not invent data", prompt)


class LiveEndpoint(unittest.TestCase):
    def test_health_endpoint_reports_real_checks(self):
        from harness import IsolatedServer
        srv = IsolatedServer().start()
        try:
            snap = srv.post("/api/health/run", {})
            for k in ("event_loop", "cpu", "memory", "tasks", "scheduler"):
                self.assertIn(k, snap["checks"])
            self.assertEqual(snap["checks"]["tasks"]["status"], "ok")
            self.assertLess(snap["checks"]["event_loop"]["value"], 2000)
            self.assertFalse(snap["under_launcher"])                 # tests never self-restart
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
