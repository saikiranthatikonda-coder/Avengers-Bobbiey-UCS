"""v9.11: the live link heals itself and BUCS runs 24/7 until it is stopped by hand.

No test touches the real power settings, console or Startup folder: the keep-awake call,
the console API and the Startup folder are all replaced with fakes or temp folders."""

import asyncio
import ctypes
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import alwayson  # noqa: E402
from hub import Hub  # noqa: E402


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class HubOverflow(unittest.TestCase):
    def test_slow_tab_keeps_its_subscription(self):
        async def go():
            h = Hub()
            q = h.subscribe()
            for i in range(600):                     # more than the 500-message queue
                await h.broadcast({"type": "t", "i": i})
            return h, q
        h, q = asyncio.run(go())
        self.assertIn(q, h.subscribers, "a full queue must not silently unsubscribe the tab")
        self.assertEqual(q.qsize(), 500)
        self.assertEqual(q.get_nowait()["i"], 100, "the oldest messages are the ones dropped")


class KeepAwakeFake(unittest.TestCase):
    def test_holds_and_releases_the_power_request(self):
        calls = []
        k = alwayson.KeepAwake(setter=lambda f: calls.append(f) or 1)
        k.start()
        for _ in range(50):
            if calls:
                break
            time.sleep(0.02)
        self.assertTrue(k.active)
        self.assertEqual(calls[0], alwayson.ES_CONTINUOUS | alwayson.ES_SYSTEM_REQUIRED)
        k.stop()
        self.assertFalse(k.active)
        self.assertEqual(calls[-1], alwayson.ES_CONTINUOUS, "stopping gives the PC its normal sleep back")


class FakeKernel:
    def __init__(self, mode):
        self.mode, self.set_to = mode, None

    def GetStdHandle(self, n):
        return 7

    def GetConsoleMode(self, h, ref):
        ctypes.cast(ref, ctypes.POINTER(ctypes.c_uint32)).contents.value = self.mode
        return 1

    def SetConsoleMode(self, h, mode):
        self.set_to = mode
        return 1


class QuickEdit(unittest.TestCase):
    def test_quickedit_switched_off(self):
        k = FakeKernel(0x01F7)                       # typical console: QuickEdit on
        self.assertTrue(alwayson.disable_quickedit(k))
        self.assertFalse(k.set_to & alwayson.ENABLE_QUICK_EDIT_MODE)
        self.assertTrue(k.set_to & alwayson.ENABLE_EXTENDED_FLAGS)

    def test_already_off_is_left_alone(self):
        k = FakeKernel(0x0087)
        self.assertFalse(alwayson.disable_quickedit(k))
        self.assertIsNone(k.set_to)


class AutostartAndSetting(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.target = self.tmp / "app" / "Start BUCS.cmd"
        self.target.parent.mkdir()
        self.target.write_text("@echo off\r\n", encoding="utf-8")
        self.startup = self.tmp / "Startup"

    def make(self):
        calls = []
        keep = alwayson.KeepAwake(setter=lambda f: calls.append(f) or 1)
        auto = alwayson.Autostart(folder=self.startup, target=self.target)
        return alwayson.AlwaysOn(store=self.tmp / "alwayson.json", keep=keep, autostart=auto), calls

    def test_on_then_off(self):
        ao, calls = self.make()
        snap = ao.set(True)
        self.assertTrue(snap["on"])
        f = self.startup / alwayson.AUTOSTART_NAME
        body = f.read_text(encoding="utf-8")
        self.assertIn(alwayson.AUTOSTART_MARK, body)
        self.assertIn(str(self.target), body)
        self.assertTrue(json.loads((self.tmp / "alwayson.json").read_text())["on"])
        again, _ = self.make()
        self.assertTrue(again.on, "the setting survives a restart")
        ao.set(False)
        self.assertFalse(f.exists())
        self.assertFalse(ao.keep.active)

    def test_never_deletes_a_file_it_did_not_write(self):
        self.startup.mkdir()
        f = self.startup / alwayson.AUTOSTART_NAME
        f.write_text("someone else's script", encoding="utf-8")
        ao, _ = self.make()
        ao.set(False)
        self.assertTrue(f.exists())


class Router(unittest.TestCase):
    def client(self, host_ok=True, commander=True):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        tmp = Path(tempfile.mkdtemp())
        ao = alwayson.AlwaysOn(store=tmp / "a.json", keep=alwayson.KeepAwake(setter=lambda f: 1),
                               autostart=alwayson.Autostart(folder=tmp / "S", target=tmp / "missing.cmd"))
        state = {"alwayson": ao}
        app = FastAPI()
        app.include_router(alwayson.build_router({"state": state, "audit": lambda *a: None,
                                                  "commander": lambda: commander,
                                                  "host_only": lambda r: host_ok}))
        return TestClient(app), ao

    def test_gates_and_toggle(self):
        c, _ = self.client(host_ok=False)
        self.assertEqual(c.post("/api/system/alwayson", json={"on": True}).status_code, 403)
        c, _ = self.client(commander=False)
        self.assertEqual(c.post("/api/system/alwayson", json={"on": True}).status_code, 403)
        c, ao = self.client()
        r = c.post("/api/system/alwayson", json={"on": True}).json()
        self.assertTrue(r["ok"] and r["on"])
        self.assertFalse(r["autostart"]["supported"])        # no Start BUCS.cmd in this temp setup
        self.assertTrue(c.get("/api/system/alwayson").json()["on"])
        ao.keep.stop()


class Launchers(unittest.TestCase):
    def test_run_ps1_relaunches_and_ignores_stale_flags(self):
        s = read("run.ps1")
        self.assertIn('Remove-Item (Join-Path $upd "shutdown.flag"), (Join-Path $upd "restart.flag")', s)
        self.assertIn("if ($code -eq 0) { break }", s)
        self.assertIn("Start-Sleep -Seconds $wait", s)
        self.assertNotIn("\n    break\n}", s, "a crash must not end the loop")

    def test_sh_launcher(self):
        s = read("start-jarvis.sh")
        self.assertIn('rm -f "$UPD/shutdown.flag" "$UPD/restart.flag"', s)
        self.assertIn('sleep "$WAIT"', s)

    def test_desktop_launcher_never_gives_up(self):
        s = read("tools/desktop/bucs_launcher.py")
        self.assertIn('for stale in ("shutdown.flag", "restart.flag")', s)
        self.assertIn("wait = min(60, 2 ** max(1, quick_fails))", s)
        self.assertNotIn("code = 1\n            break", s)


class LiveLinkWiring(unittest.TestCase):
    def test_server_heartbeat_and_boot_id(self):
        s = read("main.py")
        self.assertIn('"boot": BOOT_ID, "version": _read_version()', s)
        self.assertIn('{"type": "hb", "boot": BOOT_ID}', s)
        self.assertIn("asyncio.wait_for(ws.send_json(msg), WS_SEND_TIMEOUT)", s)
        self.assertIn('"alwayson", ', s)                  # registered in FEATURE_MODULES

    def test_dashboard_reconnects_by_itself(self):
        s = read("static/app.js")
        for frag in ('window.addEventListener("online"', 'document.addEventListener("visibilitychange"',
                     'if (msg.type === "hb") return;', "function onServerBoot(", "navigator.locks",
                     "Math.min(10000, 1000 * Math.pow(1.6, wsAttempt))", "if (ws !== sock) return;",
                     'scheduleReconnect("connect-timeout")', "const AlwaysOnCtl"):
            self.assertIn(frag, s)
        self.assertIn('id="ao-toggle"', read("static/index.html"))


if __name__ == "__main__":
    unittest.main()


class ScreensShowTheDashboard(unittest.TestCase):
    """v9.12: connected screens of this PC show the real dashboard; TVs keep the summary wall."""

    def test_defaults(self):
        import screens
        self.assertEqual(list(screens.VIEWS)[0], "dashboard")
        sys.path.insert(0, str(ROOT / "tests"))
        from test_v98_screens import engine
        e = engine()
        local = e.hello(True, "127.0.0.1", "cast")["id"]
        self.assertEqual(e.displays[local]["view"], "dashboard")
        self.assertEqual(e._new("remote", "TV")["view"], "command")

    def test_panel_and_iframe(self):
        js = read("static/screenlink.js")
        self.assertIn('localStorage.getItem("screens.view.v2") || "dashboard"', js)
        self.assertIn("CONTROL WITH TOUCHPAD", js)
        self.assertIn('src="/?screen=1"', read("static/display.js"))


class TouchpadControl(unittest.TestCase):
    """v9.12: the laptop's touchpad drives the cursor on a cast TV or display window."""

    def test_receiver_accepts_only_the_two_private_channels(self):
        js = read("static/screenremote.js")
        self.assertIn("navigator.presentation && navigator.presentation.receiver", js)
        self.assertIn("e.origin !== location.origin || !window.opener || e.source !== window.opener", js)
        self.assertIn("m.bucsRemote !== 1", js)
        self.assertIn('/static/screenremote.js', read("static/display.html"))

    def test_controller_uses_pointer_lock(self):
        js = read("static/screenlink.js")
        for frag in ("requestPointerLock", 'data-sl="pad-cast"', 'data-sl="pad-win"', "cast.send(JSON.stringify(m))",
                     "lastWin.postMessage(m, location.origin)", "e.stopImmediatePropagation()"):
            self.assertIn(frag, js)
        self.assertIn(".sl-pad", read("static/screenlink.css"))
