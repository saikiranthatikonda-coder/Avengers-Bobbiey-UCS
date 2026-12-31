"""GLANCE (smartgear.py, static/glance.*): who may open it, which cards a device gets, and that it can do nothing but read."""
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402

import healthlink as hl  # noqa: E402
import smartgear as sg  # noqa: E402

NODE = shutil.which("node")
FAR = "100.64.0.9"


def run(c):
    return asyncio.run(c)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t, self.asked, self.links = 1_800_000_000.0, [], [{"url": "https://pc.example.ts.net/m", "secure": True}]
        self.h = hl.Health(Path(self.tmp.name))
        self.g = sg.Glance(Path(self.tmp.name) / "g.json", lambda: self.t)
        self.silent, self.role = False, True

        async def read(section):
            self.asked.append(section)
            if self.silent:
                return {"ok": False, "unavailable": "the weather service did not answer"}
            return {"weather": {"ok": True, "source": "Open-Meteo", "as_of": "10:00", "temp_c": 27.4, "label": "Clear", "city": "Pune", "high_c": 31, "low_c": 18}, "agenda": {"ok": True, "connected": True, "events": [{"title": "<b>Review</b>", "start": "2026-12-20T11:00", "minutes_until": 42}]},
                    "incidents": {"ok": True, "open_incidents": []}, "news": {"ok": True, "headlines": []}, "together": {"ok": True, "devices": []}}[section]

        async def links():
            return {"links": self.links}

        async def audit(*a):
            pass
        self.app = FastAPI()
        host = lambda r: r.client.host == "127.0.0.1"
        self.app.include_router(sg.build_router({"state": {"healthlink": self.h, "glance": self.g}, "audit": audit, "commander": lambda: self.role, "host_only": host, "hands": host, "links": links, "read": read, "home": lambda: None}))

    def tearDown(self):
        self.h.close()
        self.tmp.cleanup()

    def ask(self, method, path, ip=FAR, base="https://pc.example.ts.net", **kw):
        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=(ip, 5)), base_url=base) as c:
                return await c.request(method, path, **kw)
        return run(go())

    def allow(self, name="Headset"):
        w = self.ask("POST", "/api/glance/hello", json={"name": name}).json()
        self.ask("POST", "/api/smartgear/glance/decide", "127.0.0.1", json={"id": w["id"], "allow": True})
        r = self.ask("POST", "/api/glance/claim", json={"id": w["id"], "key": w["key"]})
        return {"cookie": f"{sg.COOKIE}={r.cookies[sg.COOKIE]}"}


class Pass(Base):
    def test_a_stranger_gets_nothing(self):
        r = self.ask("GET", "/api/glance/feed")
        self.assertEqual((r.status_code, r.json()["pair"]), (403, True))
        self.assertEqual(self.asked, [])
        self.assertEqual(self.ask("GET", "/api/glance/feed", headers={"cookie": f"{sg.COOKIE}=abc.def"}).status_code, 403)

    def test_only_the_operator_allows(self):
        w = self.ask("POST", "/api/glance/hello", json={"name": "Headset"}).json()
        self.assertRegex(w["code"], r"^\d{4}$")
        c = {"id": w["id"], "key": w["key"]}
        self.assertTrue(self.ask("POST", "/api/glance/claim", json=c).json()["waiting"])
        self.assertEqual(self.ask("POST", "/api/smartgear/glance/decide", json={"id": w["id"], "allow": True}).status_code, 403, "not from the device itself")
        self.assertTrue(self.ask("POST", "/api/glance/claim", json=c).json()["waiting"])
        self.ask("POST", "/api/smartgear/glance/decide", "127.0.0.1", json={"id": w["id"], "allow": True})
        self.assertFalse(self.ask("POST", "/api/glance/claim", json={**c, "key": "0" * 48}).json()["ok"], "another device cannot take it")
        r = self.ask("POST", "/api/glance/claim", json=c)
        self.assertTrue(r.json()["ok"])
        self.assertNotIn("pass", r.json())
        k = r.headers["set-cookie"]
        for flag in ("HttpOnly", "SameSite=lax", "Secure"):
            self.assertIn(flag, k)
        self.assertNotIn(r.cookies[sg.COOKIE].split(".")[1], self.g.store.read_text(encoding="utf-8"), "only a fingerprint is kept")
        self.assertFalse(self.ask("POST", "/api/glance/claim", json=c).json()["ok"], "it works once")

    def test_a_strange_key_is_a_no_and_no_fault(self):
        w = self.ask("POST", "/api/glance/hello", json={"name": "Headset"}).json()
        r = self.ask("POST", "/api/glance/claim", json={"id": w["id"], "key": "\u00e9" * 5})
        self.assertEqual((r.status_code, r.json()["ok"]), (200, False))
        self.assertEqual(self.ask("GET", "/api/glance/feed", headers={b"cookie": sg.COOKIE.encode() + b"=a.\x80\xff"}).status_code, 403)

    def test_no_and_too_late(self):
        w = self.g.hello("x")
        self.ask("POST", "/api/smartgear/glance/decide", "127.0.0.1", json={"id": w["id"], "allow": False})
        self.assertFalse(self.g.claim(w["id"], w["key"])["ok"])
        w = self.g.hello("x")
        self.t += sg.ASK_SEC + 1
        self.assertTrue(self.g.claim(w["id"], w["key"])["over"])
        self.assertEqual(self.g.items, [])

    def test_the_code_to_scan_works_once_for_five_minutes(self):
        self.assertEqual(self.ask("POST", "/api/smartgear/glance/link").status_code, 403)
        r = self.ask("POST", "/api/smartgear/glance/link", "127.0.0.1").json()
        self.assertEqual((r["url"], r["secure"]), ("https://pc.example.ts.net/glance", True))
        raw = self.g.new_link()
        self.assertIsNone(self.g.by_link("wrong", "x"))
        self.assertTrue(self.g.by_link(raw, "x"))
        self.assertIsNone(self.g.by_link(raw, "x"))
        raw = self.g.new_link()
        self.t += sg.ASK_SEC + 1
        self.assertIsNone(self.g.by_link(raw, "x"))
        self.links = []
        self.assertEqual(self.ask("POST", "/api/smartgear/glance/link", "127.0.0.1").json()["need"], "mobile")

    def test_requests_are_limited(self):
        codes = [self.ask("POST", "/api/glance/hello", json={"name": "x"}) for _ in range(12)]
        self.assertEqual(sum(r.status_code == 200 and r.json()["ok"] for r in codes), 3)
        self.assertEqual(codes[-1].status_code, 429)

    def test_a_pass_ends(self):
        c = self.allow()
        self.assertEqual(self.ask("GET", "/api/glance/feed", headers=c).status_code, 200)
        self.t += sg.KEEP_SEC + 5
        self.assertEqual(self.ask("GET", "/api/glance/feed", headers=c).status_code, 403)
        c = self.allow()
        self.ask("POST", "/api/smartgear/glance/edit", "127.0.0.1", json={"id": self.g.items[-1]["id"], "forget": True})
        self.assertEqual(self.ask("GET", "/api/glance/feed", headers=c).status_code, 403)

    def test_the_number_of_a_device_is_no_pass(self):
        self.allow()
        i = self.g.items[0]["id"]
        for raw in ("", "x", self.g.items[0]["hash"]):
            self.assertEqual(self.ask("GET", "/api/glance/feed", headers={"cookie": f"{sg.COOKIE}={i}.{raw}"}).status_code, 403, raw)

    def test_the_pass_opens_nothing_else(self):
        c = self.allow()
        for p in ("/api/smartgear", "/api/smartgear/home"):
            self.assertEqual(self.ask("GET", p, headers=c).status_code, 403)
        for p in ("link", "edit", "decide"):
            self.assertEqual(self.ask("POST", "/api/smartgear/glance/" + p, headers=c, json={"id": self.g.items[0]["id"], "cards": ["heart"]}).status_code, 403)


class Cards(Base):
    def test_figures_with_source_and_time(self):
        d = self.ask("GET", "/api/glance/feed", headers=self.allow()).json()
        self.assertEqual([c["key"] for c in d["cards"]], sg.USUAL)
        now, nxt, al, news = d["cards"]
        self.assertEqual((now["lines"][0]["big"], now["source"], now["as_of"]), ("27°", "Open-Meteo", "10:00"))
        self.assertEqual(nxt["lines"][0]["small"], "11:00 · in 42 min")
        self.assertEqual((al["lines"], al["empty"], news["empty"]), ([], "No open incident.", "No headlines yet."))

    def test_a_silent_source_is_said(self):
        self.silent = True
        for c in self.ask("GET", "/api/glance/feed", headers=self.allow()).json()["cards"]:
            self.assertEqual((c["lines"], c["gap"]), ([], "the weather service did not answer"))

    def test_several_glasses_ask_the_source_once(self):
        a, b = self.allow(), self.allow("Glasses")
        self.ask("GET", "/api/glance/feed", headers=a), self.ask("GET", "/api/glance/feed", headers=b)
        self.assertEqual(len(self.asked), len(set(self.asked)))

    def test_heart_only_when_chosen_and_encrypted(self):
        self.h.set["keep"] = True
        self.h.feed("Strap", "live", [hl.sample("heart_rate", 77, "bpm", time.time())])
        c = self.allow()
        self.assertNotIn("heart", [x["key"] for x in self.ask("GET", "/api/glance/feed", headers=c).json()["cards"]])
        self.ask("POST", "/api/smartgear/glance/edit", "127.0.0.1", json={"id": self.g.items[0]["id"], "cards": ["heart", "evil"]})
        d = self.ask("GET", "/api/glance/feed", headers=c).json()
        self.assertEqual([(x["key"], x["lines"][0]["big"]) for x in d["cards"]], [("heart", "77")])
        self.assertEqual(self.ask("GET", "/api/glance/feed", base="http://pc.example.ts.net", headers=c).json()["cards"], [])

    def test_nobody_sees_the_heart_while_an_observer_has_the_pc(self):
        self.h.set["keep"] = True
        self.h.feed("Strap", "live", [hl.sample("heart_rate", 77, "bpm", time.time())])
        c = self.allow()
        self.ask("POST", "/api/smartgear/glance/edit", "127.0.0.1", json={"id": self.g.items[0]["id"], "cards": ["heart", "next"]})
        self.assertIn("77", json.dumps(self.ask("GET", "/api/glance/feed", headers=c).json()["cards"]))
        self.role = False
        self.asked.clear()
        r = self.ask("GET", "/api/glance/feed", headers=c)
        self.assertNotIn("77", json.dumps(r.json()["cards"]))
        self.assertEqual([x["key"] for x in r.json()["cards"]], ["next"])
        self.assertEqual(self.asked, ["agenda"], "what the commander was shown a moment ago is not handed on")

    def test_the_page(self):
        r = self.ask("GET", "/glance")
        self.assertEqual(r.status_code, 200)
        self.assertIn("noindex", r.text)
        self.assertEqual(r.headers["referrer-policy"], "no-referrer")


class Files(unittest.TestCase):
    def test_it_only_reads(self):
        js = (ROOT / "static" / "glance.js").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"/api/[\w/]+", js)), {"/api/glance/feed", "/api/glance/claim", "/api/glance/hello"})
        self.assertNotIn("Math.random", js)
        size = sum((ROOT / "static" / f"glance.{x}").stat().st_size for x in ("html", "js", "css"))
        self.assertLess(size, 40_000, "glasses load it over a slow link")

    @unittest.skipUnless(NODE, "needs Node")
    def test_pure_parts(self):
        r = subprocess.run([NODE, "-e", f"""const g=require({json.dumps(str(ROOT / 'static' / 'glance.js'))});
          const I=[1,0,0,0,0,1,0,0,0,0,1,0,2,3,4,1],J=[1,0,0,0,0,1,0,0,0,0,1,0,5,6,7,1];
          console.log(JSON.stringify([g.wrap('one two three four',8,s=>s.length),g.wrap('',5,s=>s.length),g.wrap('extraordinary x',5,s=>s.length),g.turn(0,-1,4),g.turn(3,1,4),g.turn(0,1,0),[...g.mul(I,J)].slice(12)]))"""], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(json.loads(r.stdout), [["one two", "three", "four"], [], ["extraordinary", "x"], 3, 0, 0, [7, 9, 11, 1]])


if __name__ == "__main__":
    unittest.main()
