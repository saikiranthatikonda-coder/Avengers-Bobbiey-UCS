"""v11: BUCS on an iPhone's Home Screen: the ways the icon gets its own pass (pairing.py, mobile.py), and what the page must keep. A small app of its own; no Tailscale is asked."""
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import auth as auth_mod  # noqa: E402
import mobile  # noqa: E402
import pairing  # noqa: E402
import webpush  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

PHONE, PHONE6, OTHER, STRANGER = "100.101.102.103", "fd7a:115c:a1e0::1", "100.101.102.104", "100.99.99.99"
STATUS = {"BackendState": "Running", "Self": {"UserID": 7, "DNSName": "test-pc.tail0000.ts.net."},
          "Peer": {"a": {"ID": "n1", "UserID": 7, "DNSName": "test-phone.tail0000.ts.net.", "OS": "iOS", "Online": True, "TailscaleIPs": [PHONE, PHONE6]},
                   "b": {"ID": "n2", "UserID": 7, "DNSName": "test-tab.tail0000.ts.net.", "OS": "iOS", "Online": True, "TailscaleIPs": [OTHER]},
                   "c": {"ID": "n3", "UserID": 9, "DNSName": "guest.tail0000.ts.net.", "OS": "iOS", "Online": True, "TailscaleIPs": [STRANGER]}}}
TWO = hasattr(auth_mod.AuthManager, "also_phone")


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


async def seek():
    return pairing.tailnet(json.dumps(STATUS))


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        p = mock.patch.object(auth_mod, "FILE", self.dir / "auth.json")
        p.start()
        self.addCleanup(p.stop)
        self.a, self.t = auth_mod.AuthManager(), 1000.0


class TheCodes(Base):
    def setUp(self):
        super().setUp()
        self.p = pairing.Pairing(self.a, {}, lambda: True, seek, lambda: self.t)

    def claim(self, token, key="k" * 32, ip=PHONE, old="", name="iPhone"):
        return asyncio.run(self.p.claim(token, key, name, ip, old))

    def first(self, right="control"):
        r = self.claim(self.p.start(right))
        self.assertTrue(r["ok"], r)
        return r["raw"], self.a.phone(r["raw"])["id"]

    def test_the_link_secret_works_once_and_on_this_phone_only(self):
        raw, pid = self.first()
        s = self.p.hand(pid, PHONE)
        self.assertRegex(s, r"^h[\w-]{22}$")
        self.assertNotIn(s, repr(self.p.hands))                                     # only its hash is kept
        self.assertFalse(self.claim(s, ip=OTHER)["ok"])                             # another device of the same owner
        self.assertFalse(self.claim(s, ip=STRANGER)["ok"])
        r = self.claim(s, key="i" * 32)
        self.assertTrue(r["ok"] and r["control"])
        self.assertEqual(self.a.phone(r["raw"])["id"], pid)                          # one phone in the list, not two
        self.assertEqual(len(self.a.phone_list()), 1)
        self.assertFalse(self.claim(s, key="z" * 32)["ok"])
        self.assertTrue(self.claim(s, key="i" * 32)["ok"])                           # the answer was lost: the same icon asks again
        self.t += pairing.AGAIN_SEC + 1
        self.assertFalse(self.claim(s, key="i" * 32)["ok"])

    def test_the_same_phone_over_its_other_address(self):
        _, pid = self.first()
        self.assertTrue(self.claim(self.p.hand(pid, PHONE), ip=PHONE6)["ok"])

    def test_it_ends_and_goes_with_the_phone(self):
        _, pid = self.first()
        s = self.p.hand(pid, PHONE)
        self.t += pairing.HAND_SEC + 1
        self.assertFalse(self.claim(s)["ok"])
        s, n = self.p.hand(pid, PHONE), self.p.hand(pid, PHONE, number=True)
        self.a.drop_phone(pid)
        self.p.forget(pid)
        self.assertFalse(self.claim(s)["ok"])
        self.assertFalse(self.claim(n)["ok"])
        self.assertEqual(self.a.phone_list(), [])

    def test_the_icon_keeps_the_power_of_its_phone(self):
        _, pid = self.first("view")
        self.assertFalse(self.claim(self.p.hand(pid, PHONE))["control"])

    def test_the_number_of_the_pc(self):
        self.assertEqual(self.p.number(), "")                                       # only while a code is on the screen
        self.p.start("control")
        n = self.p.number()
        self.assertRegex(n, r"^\d{8}$")
        self.assertFalse(self.claim(n, ip=STRANGER)["ok"])
        r = self.claim(f"{n[:4]} {n[4:]}")
        self.assertTrue(r["ok"] and r["control"])
        self.assertFalse(self.claim(n, key="z" * 32)["ok"])
        self.assertEqual(self.p.joined["name"], "iPhone")
        self.p.start("view")
        n = self.p.number()
        self.t += pairing.LIVE_SEC + 1
        self.assertFalse(self.claim(n)["ok"])

    def test_guessing_ends_the_number(self):
        self.p.start("control")
        n = self.p.number()
        wrong = f"{(int(n) + 1) % 10 ** 8:08d}"
        for i in range(pairing.MISSES):                                             # from many addresses, so that no single one is locked
            self.assertFalse(self.claim(wrong, ip=f"100.70.0.{i}")["ok"])
        self.assertFalse(self.claim(n)["ok"])
        _, token = self.p.end(), self.p.start("control")
        self.assertTrue(self.claim(token, ip=OTHER)["ok"])                          # the picture still works

    def test_a_phone_that_is_in_cannot_guess_on(self):
        """Its own numbers must not give a SEE AND ASK phone new tries at the number that the PC shows for FULL CONTROL."""
        _, pid = self.first("view")
        self.p.start("control")
        n = self.p.number()
        wrong = f"{(int(n) + 1) % 10 ** 8:08d}"
        for _ in range(4):
            self.assertTrue(self.claim(self.p.hand(pid, PHONE, number=True))["ok"])                  # this also opens its locked door again
            for _ in range(4):
                self.claim(wrong)
        self.assertTrue(self.claim(self.p.hand(pid, PHONE, number=True))["ok"])
        self.assertFalse(self.claim(n)["ok"])
        self.assertFalse(self.a.phone_list()[0]["control"])

    def test_no_way_in_without_the_commander_or_after_the_code_ended(self):
        self.p.commander = lambda: False
        self.assertFalse(self.claim(self.p.start("control"))["ok"])
        self.p.commander = lambda: True
        token = self.p.start("control")

        async def slow():
            self.p.end()                                                                            # CANCEL at the PC while Tailscale is still being asked
            return await seek()
        self.p.seek = slow
        self.assertFalse(self.claim(token)["ok"])
        self.assertEqual(self.a.phone_list(), [])

    def test_one_new_way_in_ends_the_others_and_the_sign_in_goes_with_the_phone(self):
        _, pid = self.first()
        a, b = self.p.hand(pid, PHONE), self.p.hand(pid, PHONE, number=True)
        session = self.a.create_session(PHONE)
        self.assertTrue(asyncio.run(self.p.claim(a, "i" * 32, "iPhone", PHONE, "", session))["ok"])
        self.assertFalse(self.claim(b, key="z" * 32)["ok"])
        self.a.drop_phone(pid)
        self.assertFalse(self.a.verify_session(session))

    def test_one_address_is_locked_after_five(self):
        self.p.start("control")
        n = self.p.number()
        for _ in range(5):
            self.claim("00000000" if n != "00000000" else "11111111")
        self.assertIn("Too many", self.claim(n)["error"])

    @unittest.skipUnless(TWO, "auth.also_phone is put in by the integrator")
    def test_safari_and_the_icon_both_stay(self):
        safari, pid = self.first()
        icon = self.claim(self.p.hand(pid, PHONE), key="i" * 32)["raw"]
        self.assertTrue(self.a.phone(safari) and self.a.phone(icon))
        again = self.claim(self.p.start("view"), old=safari)["raw"]                  # Safari scans again: its own pass is new, the icon keeps its
        self.assertIsNone(self.a.phone(safari))
        self.assertTrue(self.a.phone(again) and self.a.phone(icon))
        self.assertFalse(self.a.phone(icon)["control"])                              # less power counts for the whole phone
        self.assertNotIn(icon, (self.dir / "auth.json").read_text())
        self.a.drop_phone(pid)
        self.assertFalse(self.a.phone(again) or self.a.phone(icon))

    @unittest.skipUnless(TWO, "auth.also_phone is put in by the integrator")
    def test_the_number_of_the_pc_does_not_make_a_second_iphone(self):
        safari, pid = self.first()
        self.p.start("control")
        r = self.claim(self.p.number(), key="i" * 32)                                # the icon has no pass, so it cannot say who it is; the device can
        self.assertEqual(self.a.phone(r["raw"])["id"], pid)
        self.assertTrue(self.a.phone(safari))
        self.p.start("control")
        self.claim(self.p.number(), key="t" * 32, ip=OTHER)                          # another device with the same name is another phone
        self.assertEqual(len(self.a.phone_list()), 2)


class TheRoutes(Base):
    def setUp(self):
        super().setUp()

        async def audit(*a):
            self.log.append(a)

        class Hub:
            async def broadcast(self, m):
                pass
        self.log, self.sent = [], []
        self.st = {"hub": Hub()}

        async def post(url, head, body):
            self.sent.append(url)
            return 201, {}
        self.st["webpush"] = webpush.Push(self.st, self.a, self.dir / "webpush.json", post, waiting=lambda s: None)
        ctx = {"state": self.st, "auth": self.a, "host_only": lambda r: r.client.host == "127.0.0.1", "commander": lambda: True, "audit": audit,
               "hands": lambda r: r.client.host == "127.0.0.1" or bool((self.a.phone(r.cookies.get("bucs_phone", "")) or {}).get("control"))}

        async def links():
            return {"links": [{"kind": "tailscale", "url": "https://test-pc.tail0000.ts.net/m", "secure": True}], "tailscale": {"funnel": False, "phones": []}, "serve": ""}
        p = mock.patch.object(mobile, "links", links)
        p.start()
        self.addCleanup(p.stop)
        self.app = FastAPI()
        self.app.include_router(mobile.build_router(ctx))
        self.st["pairing"].seek = seek
        self.pc, self.safari, self.icon = self.at("127.0.0.1", "http"), self.at(PHONE), self.at(PHONE)

    def at(self, ip, scheme="https"):
        return TestClient(self.app, base_url=f"{scheme}://test-pc.tail0000.ts.net", client=(ip, 5000))

    def number(self):
        self.assertTrue(self.pc.post("/api/mobile/pair", json={"right": "control"}).json()["ok"])
        return self.pc.post("/api/mobile/pair/number").json()["number"]

    def connect(self, c, token, key="k" * 32):
        return c.post("/api/pair", json={"token": token, "key": key, "name": "iPhone"})

    def test_the_icon_gets_in_through_its_own_address(self):
        self.assertEqual(self.safari.get("/pair?manifest=1").json()["start_url"], "/m")          # nobody yet: no secret
        self.assertEqual(self.connect(self.safari, self.number()).status_code, 200)
        r = self.safari.get("/pair?manifest=1")
        m = r.json()
        self.assertEqual((m["id"], m["display"], r.headers["cache-control"]), ("/m", "standalone", "no-store"))
        secret = m["start_url"].split("#")[1]
        self.assertEqual(self.icon.post("/api/pair", json={"want": "me"}).json()["ok"], False)
        self.assertEqual(self.connect(self.icon, secret, "i" * 32).status_code, 200)
        self.assertTrue(self.icon.post("/api/pair", json={"want": "me"}).json()["ok"])
        self.assertEqual(len(self.pc.get("/api/mobile").json()["phones"]), 1)
        self.assertNotIn(secret, json.dumps(self.log))

    def test_the_icon_gets_in_with_a_number_shown_on_the_phone(self):
        self.assertFalse(self.safari.post("/api/pair", json={"want": "number"}).json()["ok"])
        self.connect(self.safari, self.number())
        n = self.safari.post("/api/pair", json={"want": "number"}).json()["number"]
        self.assertEqual(self.connect(self.at(OTHER), n).status_code, 403)
        self.assertEqual(self.connect(self.icon, n, "i" * 32).status_code, 200)
        self.assertIn("HttpOnly", self.icon.get("/api/mobile").headers["set-cookie"])               # used again, it stays for another 90 days

    def test_only_over_https_and_never_from_the_pc(self):
        n = self.number()
        self.assertEqual(self.connect(self.at(PHONE, "http"), n).status_code, 403)
        self.assertEqual(self.connect(self.pc, n).status_code, 403)
        self.assertEqual(self.connect(self.at("127.0.0.1"), n).status_code, 403)
        self.assertEqual(self.safari.post("/api/mobile/pair/number").status_code, 403)              # the number stands at the PC only
        self.assertEqual(self.connect(self.safari, n).status_code, 200)
        m = self.at(PHONE, "http").get("/pair?manifest=1", headers={"cookie": "bucs_phone=" + self.safari.cookies["bucs_phone"]}).json()
        self.assertEqual(m["start_url"], "/m")

    def test_notifications_belong_to_the_phone(self):
        s = {"endpoint": "https://web.push.apple.com/Q1", "keys": {"p256dh": webpush.public(webpush.load_key(webpush.new_key())), "auth": webpush.b64(b"0" * 16)}}
        self.assertEqual(self.icon.post("/api/mobile/push", json={"do": "on", "sub": s}).status_code, 403)
        self.connect(self.icon, self.number())
        self.assertEqual(self.icon.post("/api/mobile/push", json={"do": "on", "sub": {**s, "endpoint": "https://127.0.0.1/x"}}).status_code, 400)
        d = self.icon.post("/api/mobile/push", json={"do": "on", "sub": s, "urgent": False}).json()
        self.assertEqual((d["on"], d["urgent"], d["by"]), (True, False, ["Apple"]))
        self.assertEqual(self.at(PHONE, "http").post("/api/mobile/push", json={"do": "on", "sub": s}, headers={"cookie": "bucs_phone=" + self.icon.cookies["bucs_phone"]}).status_code, 403)
        self.assertTrue(self.icon.post("/api/mobile/push", json={"do": "test"}).json()["ok"])
        self.st["phone_cards"].line(self.a.phone_list()[0]["id"], True)
        self.icon.get("/api/mobile")                                                                # BUCS is open there: its number starts again
        self.assertEqual(self.st["webpush"].unseen, {})
        self.st["phone_cards"].line(self.a.phone_list()[0]["id"], False)
        self.icon.post("/api/pair", json={"want": "number"})
        me = self.pc.get("/api/mobile").json()["phones"][0]
        self.assertTrue(me["push"])
        self.assertNotIn("push.apple.com", self.pc.get("/api/mobile").text)
        r = self.pc.post("/api/mobile/ring", json={"id": me["id"]}).json()                          # its page is closed: a notification goes out instead
        self.assertIn("notification", r.get("say", ""), r)
        self.assertEqual(len(self.sent), 2)
        self.pc.post("/api/mobile/forget", json={"id": me["id"]})
        self.assertNotIn("push.apple.com", (self.dir / "webpush.json").read_text())
        self.assertEqual(self.st["pairing"].hands, [])
        self.assertEqual(self.icon.get("/api/mobile/push").status_code, 403)

    def test_broken_letters_stop_nothing(self):
        """Half a letter (JSON allows it) in the name of a phone: it gets a clean name, and the list at the PC goes on working."""
        r = self.safari.post("/api/mobile/ask", content=b'{"name": "\\ud800\\u202eTab"}', headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.pc.get("/api/mobile").json()["waiting"][0]["name"], "Tab")
        i = self.safari.post("/api/mobile/ask", json={"name": "x"}).json()["id"]
        self.assertFalse(self.safari.post("/api/mobile/claim", json={"id": i, "key": "é"}).json()["ok"])
        self.assertEqual((pairing.label("\ud800 iPhone\n of\u200b me"), pairing.label("\u202e"), len(pairing.label("x" * 99))), ("iPhone of me", "phone", 32))

    def test_a_beat_without_a_battery(self):
        self.connect(self.icon, self.number())
        self.assertTrue(self.icon.post("/api/mobile/beat", json={"battery": None, "charging": False, "net": "", "ring": True, "app": "web"}).json()["ok"])
        c = self.pc.get("/api/mobile").json()["phones"][0]
        self.assertEqual((c["battery"], c["app"]), (None, "web"))                                   # unknown stays unknown


class ThePages(unittest.TestCase):
    def test_the_steps_are_said_exactly(self):
        t = re.sub(r"<[^>]+>", "", read("static/pair.html"))
        for words in ("Share", "Add to Home Screen", "Open as Web App"):
            self.assertIn(words, t)
        for f in ("static/pair.js", "static/mobile.js"):
            self.assertRegex(read(f), r"crossOrigin = \"use-credentials\"", f)                      # without it Safari reads the manifest as a stranger
        self.assertIn("Add to Home Screen", read("static/phonelink.js"))

    def test_text_from_outside_stays_text(self):
        for f in ("static/mobile.js", "static/pair.js", "static/sw.js"):
            s = read(f)
            self.assertNotRegex(s, r"innerHTML|insertAdjacentHTML|document\.write|\beval\(", f)
            self.assertNotIn("Math.random", s, f)

    @unittest.skipUnless(shutil.which("node"), "node is not here")
    def test_the_scripts_can_be_read(self):
        for f in ("mobile", "pair", "phonelink", "sw"):
            r = subprocess.run(["node", "--check", str(ROOT / f"static/{f}.js")], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr[:400])

    def test_it_fits_an_iphone(self):
        css, page = read("static/mobile.css"), read("static/mobile.html")
        self.assertIn("viewport-fit=cover", page)
        self.assertNotIn("user-scalable=no", page)
        for side in ("top", "right", "bottom", "left"):
            self.assertIn(f"safe-area-inset-{side}", css)
        self.assertIn("-apple-system-body", css)                                                    # the text size chosen on the phone
        self.assertIn("max(16px, 1rem)", css)                                                       # a smaller field makes Safari zoom in
        self.assertNotRegex(css, r":hover[^{]*\{[^}]*transform")
        used, made = set(re.findall(r"var\((--[\w-]+)", css)), set(re.findall(r"(--[\w-]+)\s*:", css))
        self.assertEqual(used - made - {"--c"}, set())                                              # --c is each agent's own colour, set by the page

    def test_the_five_places_of_the_android_app(self):
        nav = read("static/mobile.html").split('class="mb-nav"')[1].split("</nav>")[0]
        self.assertEqual(re.findall(r'data-tab="(\w+)"', nav), ["talk", "sections", "army", "phone", "link"])

    def test_every_push_is_shown_and_opens_bucs_only(self):
        s = read("static/sw.js")
        self.assertIn("showNotification", s)
        self.assertIn("u.origin !== location.origin", s)

    def test_no_calendar_is_not_an_empty_day(self):
        """/api/agenda says 0 events and source "disconnected" when nothing is connected: that 0 is not known, so it is not shown."""
        s = read("static/mobile.js")
        self.assertRegex(s, r'a\.source === "disconnected" && !\(a\.sources \|\| \[\]\)\.length && !a\.events_today \? c\("agenda", "TODAY", "–", "No calendar is connected\."\)')

    def test_switched_off_stays_off(self):
        """The page tells the PC its address again at each start; not after SWITCH OFF, and not an address made for another key."""
        s = read("static/mobile.js")
        again = s.split("async function pushAgain()")[1].split("\n")[0]
        self.assertIn('pref.get("push", true)', again)
        self.assertIn("mine(s, d.key)", again)
        self.assertIn('pref.set("push", false)', s.split('btn("SWITCH OFF"')[1].split("\n")[0])
        self.assertIn('pref.set("push", true)', s.split("async function subscribe")[1].split("async function pushAgain")[0])

    def test_no_number_is_asked_for_over_an_open_address(self):
        """A number works over https only (above), so an open page leads to the password instead."""
        s = read("static/pair.js")
        self.assertRegex(s, r'location\.protocol !== "https:"\) \{ location\.replace\("/login\?next=/m"\)')

    def test_plain_words(self):
        for f in ("static/pair.html", "static/mobile.html"):
            t = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->|<[^>]+>", " ", read(f), flags=re.S)
            self.assertNotRegex(t, r"!|\(s\)|—", f)


if __name__ == "__main__":
    unittest.main()
