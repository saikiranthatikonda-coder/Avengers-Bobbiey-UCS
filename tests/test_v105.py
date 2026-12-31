"""v10.5: the second shelf of connections (links_more.py) and the sections for the phone app (mobilesections.py). No network, no real files."""

import asyncio
import json
import re
import shutil
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
import links  # noqa: E402
import links_more  # noqa: E402
import mobilesections as ms  # noqa: E402

run = asyncio.run


def answers(table):
    async def f(method, url, **kw):
        f.asked.append((method, url, kw))
        for m, part, code, body in table:
            if m == method and part in url:
                return code, body if isinstance(body, str) else json.dumps(body), {}
        return 404, "", {}
    f.asked = []
    return f


FILL = {"url": "https://my.example", "token": "K3Y-SECRET-9f", "user": "someone", "password": "P-SECRET-9f", "site": "acme", "repo": "you/project", "flow": "deploy.yml", "phone": "123456789012", "to": "919800000000", "room": "R1", "base": "app1", "table": "Tasks"}
OWN = {"signal": {"user": "+919800000000"}, "steam": {"user": "76561197960287930"}, "stripe": {"token": "rk_live_SECRET-9f"}, "obsidian": {"url": ""}, "joplin": {"url": ""}, "npm": {"repo": "react"}, "pypi": {"repo": "fastapi"}, "bark": {"token": "KSECRET9f"}}


class MoreLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def make(self, table, state=None):
        self.f = answers(table)
        return links.Links(state if state is not None else {}, self.tmp / "links.json", self.f)

    def body(self, s):
        b = {f[0]: FILL.get(f[0], "x") for f in s["fields"]}
        b.update(OWN.get(s["key"], {}))
        return b

    def test_there_are_many_and_each_is_complete(self):
        self.assertGreaterEqual(len(links.SERVICES), 130)
        self.assertEqual(len({s["name"] for s in links.SERVICES}), len(links.SERVICES))
        self.assertEqual(set(links.GROUPS), set(links.ORDER))
        for s in links.SERVICES:
            self.assertTrue(callable(s.get("check") or s.get("read")), s["key"])
            self.assertTrue(s["name"] and s["reads"] and s["where"] and s["fields"], s["key"])
            self.assertNotIn("—", s["reads"] + s["where"], s["key"])

    def test_every_one_refuses_a_wrong_key_and_saves_nothing(self):
        for s in links_more.MORE:
            if [f[0] for f in s["fields"]] == ["url"] and "read" not in s:
                continue                                                        # a webhook has no key: its address is the key
            if not any(f[2] for f in s["fields"]):
                continue
            ln = self.make([(m, "", 401, "") for m in ("GET", "POST", "PUT")])
            r = run(ln.connect(s["key"], self.body(s)))
            self.assertFalse(r["ok"], s["key"])
            self.assertEqual(ln.data, {}, s["key"])
            self.assertNotIn("SECRET", r["error"], s["key"])

    def test_nonsense_as_an_answer_never_breaks_and_is_never_taken_for_a_key_that_works(self):
        for s in links_more.MORE:
            for junk in ([], {}, "<html>hello</html>", {"data": None}, [None], {"result": 5}):
                ln = self.make([(m, "", 200, junk) for m in ("GET", "POST", "PUT")])
                r = run(ln.connect(s["key"], self.body(s)))
                self.assertIn("ok", r, s["key"])
                if isinstance(junk, str) and "GET" in {a[0] for a in self.f.asked}:            # a sign-in page is not the service
                    self.assertFalse(r["ok"], s["key"])
                if r["ok"]:
                    row = next(x for x in ln.public()["links"] if x["id"] == r["id"])
                    self.assertNotIn("SECRET", json.dumps(ln.public()), s["key"])
                    self.assertTrue(row["account"] is not None, s["key"])

    def test_reading(self):
        soon = time.strftime("%Y-%m-%dT10:00:00Z", time.gmtime(time.time() + 86400))
        cases = {
            "airtable": ([("GET", "whoami", 200, {"id": "usr1"}), ("GET", "app1", 200, {"records": [{"id": "r", "fields": {"Name": "Paint the door"}, "createdTime": soon}]})], "Paint the door", "new in 30 days", 1),
            "gitea": ([("GET", "/user", 200, {"login": "me"}), ("GET", "notifications", 200, [{"id": 4, "subject": {"title": "Fix it", "type": "Issue"}, "repository": {"full_name": "a/b"}}])], "Fix it", "unread", 1),
            "pagerduty": ([("GET", "incidents", 200, {"incidents": [{"id": "P", "status": "triggered", "title": "Disk full", "service": {"summary": "db"}}]})], "Disk full", "open incidents", 1),
            "toggl": ([("GET", "time_entries", 200, [{"id": 1, "duration": -5, "description": "Write", "start": soon}, {"id": 2, "duration": 3600, "description": "Call", "start": links_more.day() + "T01:00:00Z"}]), ("GET", "/me", 200, {"fullname": "Me"})], "Write", "hours today", 1.0),
            "stripe": ([("GET", "balance", 200, {"available": [{"amount": 12345, "currency": "usd"}, {"amount": 500, "currency": "jpy"}], "pending": []})], None, "available", "123.45 USD, 500 JPY"),
            "emby": ([("GET", "Info", 200, {"ServerName": "Home"}), ("GET", "Sessions", 200, [{"Id": "a", "NowPlayingItem": {"Name": "Dune"}, "DeviceName": "TV"}, {"Id": "b"}])], "Dune", "devices", 2),
            "grocy": ([("GET", "info", 200, {"grocy_version": {"Version": "4"}}), ("GET", "volatile", 200, {"due_products": [{"product_id": 1, "product": {"name": "Milk"}, "best_before_date": "2026-12-30"}], "overdue_products": [{"product_id": 2, "product": {"name": "Curd"}, "best_before_date": "2026-12-01"}], "missing_products": [1, 2]})], "Curd", "past its date", 1),
            "portainer": ([("GET", "users/me", 200, {"Username": "me"}), ("GET", "endpoints", 200, [{"Id": 1, "Name": "nas", "Status": 1, "Snapshots": [{"RunningContainerCount": 7, "StoppedContainerCount": 1}]}])], "nas", "running", 7),
            "gatus": ([("GET", "statuses", 200, [{"key": "a", "name": "web", "results": [{"success": True}, {"success": False}]}, {"key": "b", "name": "db", "results": [{"success": True}]}])], "web does not answer", "down", 1),
            "uptimerobot": ([("POST", "getMonitors", 200, {"stat": "ok", "pagination": {"total": 80}, "monitors": [{"id": 1, "friendly_name": "shop", "status": 9}, {"id": 2, "status": 2}]})], "shop does not answer", "watched", 80),
            "jenkins": ([("GET", "api/json", 200, {"jobs": [{"name": "app", "jobs": [{"name": "main", "fullName": "app/main", "color": "red"}, {"name": "dev", "fullName": "app/dev", "color": "blue"}]}, {"name": "x", "color": "blue"}]})], "app/main", "jobs", 3),
            "hubspot": ([("POST", "deals/search", 200, {"total": 412, "results": [{"id": 1, "properties": {"dealname": "Big one"}, "createdAt": soon}]})], "Big one", "deals", 412),
            "steam": ([("GET", "Summaries", 200, {"response": {"players": [{"personaname": "me"}]}}), ("GET", "Recently", 200, {"response": {"games": [{"appid": 1, "name": "Portal", "playtime_2weeks": 90}]}})], "Portal", "hours in two weeks", 1.5),
            "splitwise": ([("GET", "current_user", 200, {"user": {"first_name": "Me"}}), ("GET", "friends", 200, {"friends": [{"id": 1, "first_name": "Asha", "balance": [{"amount": "12.0", "currency_code": "INR"}]}, {"id": 2, "first_name": "Even", "balance": []}]})], "Asha", "open with", 1),
            "moonraker": ([("GET", "query", 200, {"result": {"status": {"print_stats": {"state": "printing"}, "display_status": {"progress": .42}}}})], None, "done %", 42.0),
            "kodi": ([("POST", "jsonrpc", 200, {"result": []})], None, "playing now", 0)}
        for key, (table, title, fact, value) in cases.items():
            st = {"connectors": types.SimpleNamespace(feed={})}
            ln = self.make(table, st)
            r = run(ln.connect(key, self.body(links.BY[key])))
            if key == "kodi":                                                       # its check wants a name back; an empty list has none
                self.assertFalse(r["ok"])
                continue
            self.assertTrue(r["ok"], (key, r))
            row = next(x for x in ln.public()["links"] if x["id"] == r["id"])
            self.assertIsNone(row["error"], key)
            self.assertEqual(row["facts"].get(fact), value, (key, row["facts"]))
            if title:
                self.assertEqual(st["connectors"].feed["link:" + r["id"]][0]["title"], title, key)

    def test_messages_go_to_yourself_in_each_service_shape(self):
        want = {"whatsapp": ("json", lambda b: b["to"] == "919800000000" and b["text"]["body"].endswith("hello")), "signal": ("json", lambda b: b["recipients"] == [b["number"]]), "line": ("json", lambda b: b["messages"][0]["text"].endswith("hello")),
                "pushbullet": ("json", lambda b: b["type"] == "note" and b["body"] == "hello"), "feishu": ("json", lambda b: b["content"]["text"].endswith("hello")), "dingtalk": ("json", lambda b: "BUCS" in b["text"]["content"]), "bark": ("json", lambda b: b["body"] == "hello"),
                "powerautomate": ("json", lambda b: b["source"] == "BUCS"), "ghactions": ("json", lambda b: b == {"ref": "trunk"}), "memos": ("json", lambda b: b["visibility"] == "PRIVATE"), "joplin": ("json", lambda b: "hello" in b["body"]), "habitica": ("json", lambda b: b["type"] == "todo")}
        url = {"feishu": "https://open.larksuite.com/x", "dingtalk": "https://oapi.dingtalk.com/x", "powerautomate": "https://a.logic.azure.com/x"}
        any_ = {"ok": True, "display_phone_number": "+91", "displayName": "b", "name": "n", "default_branch": "trunk", "memos": [], "items": [], "data": {"profile": {"name": "me"}}}
        for key, (part, right) in want.items():
            ln = self.make([("GET", "accounts", 200, ["+919800000000"]), ("GET", "tasks/user", 200, {"data": []}), ("GET", "", 200, any_), ("POST", "", 200, {})])
            r = run(ln.connect(key, {**self.body(links.BY[key]), **({"url": url[key]} if key in url else {})}))
            self.assertTrue(r["ok"], (key, r))
            r = run(ln.send("T", "hello", to=r["id"]))
            self.assertTrue(r["ok"], (key, r))
            m = [a for a in self.f.asked if a[0] == "POST"][-1]
            self.assertTrue(right(m[2][part]), (key, m))

    def test_several_projects_stand_side_by_side_and_are_asked_once_an_hour(self):
        ln = self.make([("GET", "", 200, {"stargazers_count": 5})])
        t = [1000.0]
        ln.now = lambda: t[0]
        for r in ("a/one", "a/two", "a/one"):
            self.assertTrue(run(ln.connect("ghrepo", {"repo": r}))["ok"])
        self.assertEqual(sorted(x["name"] for x in ln.public()["links"]), ["a/one", "a/two"])
        cid = next(iter(ln.data))
        self.assertFalse(ln.due(cid))
        t[0] += 3601
        self.assertTrue(ln.due(cid))

    def test_a_service_without_a_key_never_says_it_refused_one(self):
        ln = self.make([("GET", "", 403, "")])
        self.assertNotIn("key", run(ln.connect("ghrepo", {"repo": "a/b"}))["error"].replace("Docker", ""))

    def test_full_keys_and_far_addresses_are_refused(self):
        for key, body in (("stripe", {"token": "sk_live_x"}), ("obsidian", {"token": "k", "url": "https://evil.example"}), ("joplin", {"token": "k", "url": "http://127.0.0.1.evil.example"}), ("feishu", {"url": "https://open.feishu.cn.evil.example/x"}), ("ghactions", {"repo": "a/b/../c", "flow": "x.yml", "token": "k"}), ("whatsapp", {"phone": "1/../x", "token": "k", "to": "919800000000"}), ("dockerhub", {"repo": "../../x"})):
            ln = self.make([(m, "", 200, {}) for m in ("GET", "POST")])
            self.assertFalse(run(ln.connect(key, body))["ok"], key)
            self.assertEqual(self.f.asked, [], key)

    def test_a_friendly_200_that_says_no_is_a_no(self):
        for key, url, no in (("dingtalk", "https://oapi.dingtalk.com/x", {"errcode": 310000, "errmsg": "keywords not in content"}), ("wecom", "https://qyapi.weixin.qq.com/x", {"errcode": 93000}), ("feishu", "https://open.larksuite.com/x", {"code": 19001, "msg": "bad"})):
            ln = self.make([("POST", "", 200, no)])
            r = run(ln.connect(key, {"url": url}))
            self.assertTrue(r["ok"])
            r = run(ln.send("T", "x", to=r["id"]))
            self.assertFalse(r.get("sent"), key)
            self.assertIn("refused", json.dumps(r), key)
        ln = self.make([("POST", "", 200, {"code": 7})])                                     # your own flow may answer what it likes
        r = run(ln.connect("windmill", {"url": "https://w.example/x"}))
        self.assertTrue(run(ln.send("T", "x", to=r["id"]))["ok"])

    def test_wrong_keys_that_look_right(self):
        for key, table in (("azuredevops", [("GET", "", 203, "<html>sign in</html>")]), ("memos", [("GET", "/memos", 200, {"memos": []}), ("GET", "", 401, ""), ("POST", "", 401, "")]), ("bark", [("GET", "/ping", 200, {"code": 200}), ("GET", "/register", 400, {})]), ("zabbix", [("POST", "", 200, {"error": {"data": "Not authorised"}})])):
            ln = self.make(table)
            r = run(ln.connect(key, self.body(links.BY[key])))
            self.assertFalse(r["ok"], key)
            self.assertNotIn("SECRET", r["error"])

    def test_older_zabbix_gets_its_token_the_old_way(self):
        async def f(method, url, **kw):
            j = kw["json"]
            return 200, json.dumps({"result": "6.0.30"} if j["method"] == "apiinfo.version" else {"result": []} if j.get("auth") else {"error": {"data": "Not authorised"}}), {}
        ln = links.Links({}, self.tmp / "links.json", f)
        self.assertEqual(run(ln.connect("zabbix", self.body(links.BY["zabbix"])))["account"], "Zabbix 6.0.30")

    def test_a_secret_address_is_not_shown(self):
        ln = self.make([])
        self.assertTrue(run(ln.connect("pipedream", {"url": "https://eoSECRET1.m.pipedream.net"}))["ok"])
        self.assertNotIn("eosecret1", json.dumps(ln.public()).lower())

    def test_money_has_its_own_decimals(self):
        b = {"available": [{"amount": 5000, "currency": "kwd"}, {"amount": 5000, "currency": "ugx"}, {"amount": 500, "currency": "jpy"}], "pending": []}

        async def q(*a, **k):
            return b
        self.assertEqual(run(links_more.stripe_read(q, {"token": "rk_x"}))["facts"]["available"], "5.000 KWD, 50.00 UGX, 500 JPY")

    def test_free_plans_are_not_used_up(self):
        ln = self.make([])
        ln.data = {"a": {"key": "airtable"}, "m": {"key": "monday"}, "t": {"key": "todoist"}}
        ln.live = {k: {"asked": ln.now() - 4000} for k in ln.data}
        self.assertEqual([k for k in ln.data if ln.due(k)], ["m", "t"])

    def test_a_silent_place_says_why(self):
        ln = self.make([("GET", "", 401, "")])
        self.assertIn("sign-in", run(ln.connect("traefik", {"url": "http://192.168.1.10:8080"}))["error"])
        self.assertIn("pause", run(ln.connect("npm", {"repo": "react"}))["error"])

    def test_what_is_still_to_come_does_not_push_out_what_is(self):
        import connectors
        t = time.time()
        h = connectors.Connectors({}, store=self.tmp / "c.json", public=self.tmp / "p.json")
        h.feed = {"a": [{"id": i, "ts": t + 86400 * (i + 1)} for i in range(45)], "b": [{"id": "now", "ts": t - 60}, {"id": "old", "ts": t - 9000}]}
        self.assertEqual([n["id"] for n in h.snapshot()["feed"][:3]], ["now", "old", 0])

    def test_a_site_name_can_not_leave_its_service(self):
        for said in ("acme", "https://acme.zendesk.com", "ACME", "acme/../evil", "evil.example/x"):
            self.assertRegex(links_more.sub("zendesk.com")({"site": said}), r"^https://[a-z0-9-]+\.zendesk\.com$")


class Orders(unittest.TestCase):
    def test_a_note_and_a_swarm_say_only_what_happened(self):
        import intents
        import swarm
        kept = []

        async def add(t):
            kept.append(t)
            return {"ok": len(kept) < 2, "error": "500 notes are the limit: delete one first"}

        async def go():
            st = {"note_add": add, "app": object()}
            r = await intents.match(st, "Take a note: Buy Oat Milk, 2 litres")
            self.assertEqual(kept, [])                                              # matching alone never writes
            self.assertEqual(await r["run"](None), "Noted.")
            self.assertEqual(kept, ["Buy Oat Milk, 2 litres"])
            r = await intents.match(st, "note to self: x y z")
            self.assertIn("500 notes", await r["run"](None))
            self.assertFalse(r["action"]["ok"])
            r = await intents.match(st, "take a note: " + "long " * 50)
            self.assertIn("did not save", await r["run"](None))
            self.assertEqual(len(kept), 2)
            swarm.get(st).busy = True
            r = await intents.match(st, "swarm: plan my week")
            self.assertIn("already running", await r["run"](None))
            self.assertFalse(r["action"]["ok"])
            r = await intents.match({**st, "rbac": {"role": "viewer"}}, "swarm: plan my week")
            self.assertIn("Only the commander", r["say"])
        run(go())

    def test_what_is_typed_into_a_section_of_the_app_arrives(self):
        import intents
        import places
        from test_v101_sentences import find, world

        async def go():
            for key, want, x in (("swarm", "swarm", "plan my week"), ("productivity", "note", "buy milk"), ("scout", "scout", "solar panels"), ("watch", "watch", "example.com"), ("weather", "weather", "Goa")):
                r = await intents.match(world(), ms.ASK[key][1].replace("{x}", x))
                self.assertEqual((r or {}).get("intent"), want, key)
        with mock.patch.object(places, "find", find):                               # no question to a map service
            run(go())


    def test_through_the_real_engine(self):
        """intents.match alone does not show whether the engine ever runs what it found."""
        import realtime
        kept = []

        async def add(t):
            kept.append(t)
            return {"ok": True}

        async def go():
            async def broadcast(m):
                pass
            eng = realtime.Engine({"note_add": add, "app": object(), "hub": types.SimpleNamespace(broadcast=broadcast)})
            eng._audit = lambda *a, **k: asyncio.sleep(0)                                    # nothing into the operator's log
            c = await eng.submit("take a note: call mom, book the hotel and send the letter", source="text", speak=False, wait=True)
            self.assertEqual((c.reply, c.error or None, kept), ("Noted.", None, ["call mom, book the hotel and send the letter"]))
        run(go())

    def test_what_is_a_note_and_what_is_a_text_to_write(self):
        import intents
        st = {"note_add": self.never, "app": object()}

        async def go():
            for q, t in {"take a note buy oat milk": "buy oat milk", "take a note: on Friday pay the rent": "on Friday pay the rent", "make a note that the code is 12": "the code is 12", "write a note saying back at 5": "back at 5",
                         "note: for Asha, call back": "for Asha, call back", "note to self: about time": "about time", "take a note: is it open on Sunday?": "is it open on Sunday?"}.items():
                self.assertEqual((intents._NOTE.match(q) or intents._NOTE_BARE.match(q))["t"], t, q)
                self.assertEqual((await intents.match(st, q))["intent"], "note", q)
            for q in ("write a quick note thanking the team for their work", "write a note explaining quantum physics to a child", "write a note apologising to Priya", "note down the main points of this article", "take a note from my meeting with Asha",
                      "make a note about the history of Pune", "take a note of this", "take a note and send it to Asha", "note that the door is blue"):
                self.assertNotEqual((await intents.match(st, q) or {}).get("intent"), "note", q)
            for q in ("run the swarm again", "start the swarm please", "start swarm mode", "start the mission swarm tomorrow", "start the swarm view", "send the swarm home"):
                self.assertNotEqual((await intents.match(st, q) or {}).get("intent"), "swarm", q)
        run(go())

    @staticmethod
    async def never(t):
        raise AssertionError("matching must not write")

    def test_a_yes_answers_the_question_that_was_read(self):
        import sidekick
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        told = []
        ctl = types.SimpleNamespace(pending={"kind": "approval", "action": "Send", "reason": "mail to Asha", "since": 1000.001})
        eng = types.SimpleNamespace(ctl=ctl, decide=lambda w: told.append(w) or {"ok": True})
        st = {}
        app = FastAPI()
        app.include_router(sidekick.build_router({"state": st, "commander": lambda: True, "host_only": lambda r: True, "hands": lambda r: True, "audit": lambda *a: None}))
        with mock.patch.object(sidekick.talk, "cu", lambda s: eng), mock.patch.object(sidekick.talk, "cu_active", lambda s: True), TestClient(app) as c:
            old = sidekick.pending(st)["id"]
            ctl.pending = {"kind": "approval", "action": "Delete", "reason": "all files", "since": 1002.5}
            self.assertFalse(c.post("/api/sidekick/decide", json={"id": old, "yes": True}).json()["ok"])
            self.assertFalse(c.post("/api/sidekick/decide", json={"id": "cu", "yes": True}).json()["ok"])
            self.assertEqual(told, [])
            self.assertTrue(c.post("/api/sidekick/decide", json={"id": sidekick.pending(st)["id"], "yes": True}).json()["ok"])
            self.assertEqual(told, ["approve"])


class PhoneSections(unittest.TestCase):
    def test_the_app_speaks_to_a_person_not_to_a_developer(self):
        for raw, want in (("system monitor (psutil, every 2 s) · /api/status", "system monitor (psutil, every 2 s)"), ("global map (USGS, NOAA SWPC · /api/globalmap)", "global map (USGS, NOAA SWPC)"),
                          ("network truth (netspeed.py · /api/network) · connectivity (/api/connectivity)", "network truth · connectivity"), ("live position from adsb.lol", "live position from adsb.lol")):
            self.assertEqual(ms.whence(raw), want)
        r = ms.row({"label": "Clear", "day": "Monday", "date": "2026-12-28", "high_c": 30.2})
        self.assertEqual(r["sub"], "Monday · highest 30.2 °C")
        r = ms.row({"title": "Fire", "severity": 5, "sev_label": "CRITICAL"})
        self.assertEqual((r["tag"], r["tone"]), ("critical", "bad"))

    def test_every_place_of_the_dashboard_is_in_the_app(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        t = js[js.index("const DASH_TARGETS = {"):]
        places = set(re.findall(r'(\w+): "', t[:t.index("};")]))
        same = {"map": "globalmap", "connection": "core", "zones": "incidents", "trips": "travel", "readiness": "insights", "predict": "system"}
        self.assertEqual(sorted(p for p in places if same.get(p, p) not in ms.BY), [])
        for k, (title, agent, reader, go) in ms.BY.items():
            self.assertIn(go, places, k)
            self.assertIn(agent, ms.ARMY, k)
            self.assertTrue(reader is None and k in ms.EXTRA or reader in ms.dc.SECTIONS, k)

    def test_the_buttons_come_from_the_page(self):
        m = ms.more()
        self.assertGreater(len(m), 50)
        self.assertEqual([k for k in ms.BY if not (m.get(k) or m.get(ms.BY[k][2] or ""))], [])
        for k, v in m.items():
            for b in v:
                self.assertEqual((len(b), all(isinstance(x, str) and x for x in b)), (2, True), k)

    def test_blocks_say_what_the_reader_said(self):
        b = ms.blocks({"section": "x", "ok": True, "cpu_pct": 12.345, "mem_pct": 80, "temp_c": 29.6, "booted": True, "nothing": None, "last_run": time.time(), "summary": "A sentence that is long enough to be one of its own, really.", "by_type": {"a": 4, "b": 2, "c": 0}, "empty": [], "open": [{"title": "Disk full", "severity": "critical", "at": "10:00", "url": "https://x.example/1"}, {"title": "Fine", "status": "ok"}]})
        fig = {f["k"]: f for f in next(x for x in b if x["t"] == "figures")["items"]}
        self.assertEqual((fig["CPU"]["v"], fig["CPU"]["pct"], fig["now"]["v"], fig["running"]["v"]), ("12.3%", 12.3, "29.6 °C", "yes"))
        self.assertNotIn("nothing", fig)
        self.assertRegex(fig["last run"]["v"], r"\d\d:\d\d")
        bars = next(x for x in b if x["t"] == "bars")
        self.assertEqual([(i["k"], i["of"]) for i in bars["items"]], [("a", 1.0), ("b", .5), ("c", 0.0)])
        rows = next(x for x in b if x["t"] == "rows")["items"]
        self.assertEqual((rows[0]["title"], rows[0]["tone"], rows[0]["url"], rows[1]["tone"]), ("Disk full", "bad", "https://x.example/1", "good"))
        self.assertIn("Nothing right now: empty.", [x.get("text") for x in b])

    def test_only_https_links_and_only_real_places(self):
        self.assertEqual(ms.row({"title": "x", "url": "javascript:alert(1)"})["url"], "")
        self.assertEqual([p["title"] for p in ms.points([{"lat": 1, "lon": 2, "title": "a", "severity": 5}, {"lat": None, "lon": 2}, {"title": "b"}, "x"])["items"]], ["a"])

    def test_a_silent_source_stays_silent(self):
        async def none(path):
            return {}

        async def go():
            return await ms.section({}, "weather", True, none), await ms.section({}, "radar", True, none), await ms.section({}, "brief", True, none)
        w, r, b = run(go())
        self.assertFalse(w["ok"])
        self.assertTrue(w["why"])
        self.assertEqual((w["blocks"], r["blocks"]), ([], []))
        self.assertIn("No brief yet", b["blocks"][0]["text"])

    def test_silence_is_never_zero_and_old_is_never_now(self):
        async def go():
            async def radar(path):
                return {"centre": {"label": "Pune"}, "aircraft": {"status": "error", "rows": []}, "hazards_known": False, "events": []}
            b = await ms._radar(radar)
            fig = {f["k"]: f["v"] for f in b[1]["items"]}
            self.assertEqual((fig["aircraft"], fig["events"]), ("–", "–"))
            self.assertIn("does not answer", b[2]["text"])

            async def no(path):
                return {"ok": False, "error": "only from this PC"}
            self.assertIn("on the PC", (await ms._screens(no))[0]["text"])

            async def old(state, name, *a, **k):
                return {"ok": True, "title": "x", "as_of": "2026-12-01 08:00:00", "agents": {k: {"status": "working"} for k in ms.ARMY}}
            with mock.patch.object(ms.dc, "read_section", old):
                self.assertEqual((await ms.section({}, "roster", True, no))["as_of"], "2026-12-01 08:00:00")
                self.assertEqual({i["status"] for i in (await ms.section({}, "roster", True, no))["blocks"][0]["items"]}, {"working"})
        run(go())

    def test_all_ten_agents_are_read(self):
        team = {k: types.SimpleNamespace(status="working", task="t") for k in ms.ARMY}
        d = run(ms.dc.r_missions({"orchestrator": types.SimpleNamespace(snapshot=lambda: {}), "team": team}, "", True))
        self.assertEqual(len(d["agents"]), 10)

    def test_typed_words_become_one_sentence(self):
        for k, (hint, say) in ms.ASK.items():
            self.assertIn(k, ms.BY)
            self.assertEqual(say.count("{x}"), 1, k)
            self.assertTrue(hint)


class SecondReview(unittest.TestCase):
    """What the second look before v10.5 found on the PC's side."""

    def test_an_older_memos_is_found_by_its_other_path(self):
        import links_core as core

        async def q(m, url, **k):
            if url.endswith("/auth/sessions/current"):
                return {"user": {"username": "asha"}}
            raise core.Bad(links.WHY[404])

        async def none(m, url, **k):
            raise core.Bad(links.WHY[404])
        c = {"url": "http://192.168.1.9:5230", "token": "x"}
        self.assertEqual(asyncio.run(links_more.memos_check(q, c)), "asha")
        with self.assertRaisesRegex(core.Bad, "nothing is at that address"):
            asyncio.run(links_more.memos_check(none, c))

    def test_the_how_in_a_note_belongs_to_the_note(self):
        import intents
        got = []

        async def stub(ctx, text, low):
            return None
        for name in ("i_note", "i_swarm"):
            self.assertTrue(callable(getattr(intents, name)))
        ctx = {"note_add": stub, "app": object(), "hub": None}
        with mock.patch.object(intents, "HANDLERS", [stub]):
            for said in ("take a note: ask Ben how to fix the pump", "swarm: how can I get more customers for my shop?"):
                got.append((asyncio.run(intents.match(ctx, said)) or {}).get("intent"))
            for said in ("how do I take a note?", "how do I lock my computer automatically?", "how to run a swarm for my shop"):
                self.assertIsNone(asyncio.run(intents.match(ctx, said)), said)
        self.assertEqual(got, ["note", "swarm"])

    def test_after_a_failure_a_slow_service_is_asked_again_sooner(self):
        with tempfile.TemporaryDirectory() as d:
            ln = links.Links({}, Path(d) / "links.json", None)
            now = [1_800_000_000.0]
            ln.now = lambda: now[0]
            key = next(k for k, s in links.BY.items() if s.get("every", 0) >= 21600)
            ln.data["x"] = {"key": key}
            live = ln.live["x"] = {"asked": now[0]}
            now[0] += 400
            self.assertFalse(ln.due("x"))
            live["fails"] = 1
            self.assertTrue(ln.due("x"))
            live["fails"] = 4                                         # 300 s × 8: a used-up allowance is not asked 288 times a day
            self.assertFalse(ln.due("x"))
            now[0] += 2100
            self.assertTrue(ln.due("x"))
            live["fails"] = 50
            self.assertFalse(ln.due("x"))
            now[0] += 21600
            self.assertTrue(ln.due("x"))

    def test_rows_keep_what_they_are_there_to_say(self):
        r = ms.row({"event": "Picnic", "name": "Picnic", "flags": ["heavy rain at 15:00"]})
        self.assertIn("heavy rain at 15:00", r["sub"])
        r = ms.row({"name": "open notepad", "mode": "instant", "status": "failed", "ms": 5})
        self.assertEqual((r["tag"], r["tone"]), ("failed", "bad"))
        b = ms.blocks({"extremes": {"hottest": {"name": "Khammam", "t": 38.1}, "coolest": {"name": "Adilabad", "t": 21}, "wettest": {"name": "Mulugu", "rain": 4}}})
        self.assertEqual([x["title"] for x in b[0]["items"]], ["hottest: Khammam", "coolest: Adilabad", "wettest: Mulugu"])
        self.assertEqual(ms.blocks({"your_location": {"label": "Pune", "city": "Pune"}})[0]["items"][0]["k"], "place")

    def test_without_a_place_the_radar_counts_nothing(self):
        async def q(path):
            return {"status": "no-location", "range_km": 150, "note": "Set a place first."}
        self.assertEqual(asyncio.run(ms._radar(q)), [{"t": "text", "title": "", "text": "Set a place first."}])

        async def air(path):
            return {"status": "ok", "centre": {"lat": 18.5, "lon": 73.9, "label": "Pune"}, "range_km": 150, "hazards_known": True, "events": [],
                    "aircraft": {"status": "ok", "rows": [{"label": "AXB1", "km": 4, "dir": "N", "alt_ft": None, "gs_kt": None, "lat": 18.6, "lon": 73.9}, {"label": "B", "km": 2, "dir": "S", "ground": True, "gs_kt": 0, "lat": 18.6, "lon": 73.9}]}}
        rows = next(b for b in asyncio.run(ms._radar(air)) if b.get("title") == "aircraft")["items"]
        self.assertEqual([r["sub"] for r in rows], ["4 km N", "2 km S · on the ground · 0 km/h"])

    def test_the_whole_answer_can_be_asked_for(self):
        import mobile
        cmd = types.SimpleNamespace(id="abc", reply="x" * 1500, stage="done")
        r = mobile.build_router({"state": {"engine": types.SimpleNamespace(active={}, recent=[cmd])}, "auth": None})
        f = next(x.endpoint for x in r.routes if getattr(x, "path", "") == "/api/mobile/reply/{cid}")
        self.assertEqual(len(asyncio.run(f("abc"))["reply"]), 1500)
        self.assertFalse(asyncio.run(f("nope"))["ok"])

    def test_the_build_ends_when_a_sentence_is_wrong(self):
        b = (ROOT / "android" / "build.sh").read_text(encoding="utf-8")
        self.assertRegex(b, r"(?m)^java -cp .*WordsTest$")
        w = (ROOT / ".github" / "workflows" / "android.yml").read_text(encoding="utf-8")
        self.assertIn('if [ "$USED$TALK" = successsuccess ]; then cp all/apk/bucs-unsigned.apk r/; fi', w)


class RemovedPhone(unittest.TestCase):
    """REMOVE at the PC ends everything that phone had: its pass and every sign-in of it."""

    def setUp(self):
        import auth
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        with mock.patch.object(auth, "FILE", Path(self.dir.name) / "auth.json"):
            self.a = auth.AuthManager()
        self.a._save = lambda: None

    def test_its_sign_in_ends_with_it_and_others_stay(self):
        mine, later, other = (self.a.create_session("10.0.0.2") for _ in range(3))
        raw = self.a.add_phone("one", True, mine)
        self.a.add_phone("two", False, other)
        pid = self.a.phone(raw)["id"]
        self.a.join(later, pid)
        self.assertTrue(self.a.verify_session(mine) and self.a.verify_session(later))
        self.assertTrue(self.a.drop_phone(pid))
        self.assertIsNone(self.a.phone(raw))
        self.assertEqual([self.a.verify_session(x) for x in (mine, later, other)], [False, False, True])

    def test_a_forged_sign_in_is_never_joined(self):
        good = self.a.create_session("10.0.0.2")
        self.a.join(good[:-1] + ("0" if good[-1] != "0" else "1"), "x")
        self.assertNotIn("phone", next(iter(self.a.sessions.values())))

    def test_the_thirteenth_phone_pushes_the_oldest_out_completely(self):
        first = self.a.create_session("10.0.0.2")
        self.a.add_phone("0", False, first)
        for i in range(12):
            self.a.add_phone(str(i + 1), False)
        self.assertEqual(len(self.a.data["phones"]), 12)
        self.assertFalse(self.a.verify_session(first))

    def test_the_live_line_ends_too(self):
        s = (ROOT / "main.py").read_text(encoding="utf-8")
        i = s.index("async def ws_endpoint")
        body = s[i:i + 1900]
        self.assertLess(body.index("_ws_refused(ws) == 1008"), body.rindex("await send(msg)"))


class AndroidApp(unittest.TestCase):
    """The rules the app is built by. The app itself is used on an emulator: tools/real_android.py."""
    @classmethod
    def setUpClass(cls):
        cls.src = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "android" / "src").rglob("*.java")}
        cls.man = (ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")

    def test_the_signature_fits_and_shows_every_change(self):
        import io
        import zipfile
        sys.path.insert(0, str(ROOT / "tools"))
        import android_sign as a
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        key, cert = a.identity(d / "k.key")
        self.assertEqual(a.identity(d / "k.key")[1], cert)                              # the second time it is the same key
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("classes.dex", b"x" * 2_500_000)
            z.writestr("AndroidManifest.xml", b"m")
        raw = b.getvalue()
        with self.assertRaises(ValueError):
            a.check(raw)
        ok = a.sign(raw, key, cert)
        who = a.check(ok)
        self.assertEqual(a.check(a.sign(ok, key, cert)), who)                           # signing again replaces the signature
        self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(ok)).namelist()), ["AndroidManifest.xml", "classes.dex"])
        for at in (100, 1_500_000, len(ok) - 60, len(ok) - 400):
            bad = bytearray(ok)
            bad[at] ^= 1
            with self.assertRaises(Exception):
                a.check(bytes(bad))

    def test_the_key_never_leaves_this_computer(self):
        import updater
        self.assertIn("android_signing.key", (ROOT / ".gitignore").read_text(encoding="utf-8").split())
        self.assertIn('"android_signing.key"', Path(updater.__file__).read_text(encoding="utf-8"))
        for f in ("agentos_tools.py", "devagent.py", "privacyshield.py", "secagent.py"):
            self.assertIn('"android_signing.key"', (ROOT / f).read_text(encoding="utf-8"), f)
        import doomgate
        self.assertTrue(doomgate.PRIVATE.search("android_signing.key"))

    def test_no_library_no_tracking_no_invented_numbers(self):
        for n, s in self.src.items():
            self.assertNotRegex(s, r"import (?:androidx|com\.google|kotlin)", n)
            self.assertNotRegex(s, r"Math\.random|new Random\(", n)
            self.assertNotIn("\u2014", s, n)
        self.assertNotRegex(self.man, r"CALL_PHONE|SEND_SMS|READ_SMS|READ_CALL_LOG|FINE_LOCATION|QUERY_ALL|BIND_ACCESSIBILITY|MEDIA_PROJECTION|NOTIFICATION_LISTENER")      # a call or a message is prepared, never made; no other app is read

    def test_what_comes_from_outside_never_runs(self):
        m = self.src["Main.java"]
        came = m[m.index("private void came("):m.index("private String typed")]
        self.assertEqual(came.count("order("), 1)                                       # only TODAY, and that sentence is fixed
        self.assertIn('own && a.equals("app.bucs.TODAY")) { press(0); order("what\'s on my agenda today?", false, false); }', came)
        self.assertIn('own && a.equals("app.bucs.TALK")', came)
        self.assertRegex(self.man, r'android:name="\.Press"[^>]*android:exported="false"')
        self.assertIn("isDeviceLocked()", self.src["Stay.java"])
        self.assertNotIn("Net.post", came)
        self.assertNotIn("addJavascriptInterface", "".join(self.src.values()))
        self.assertIn("setAuthenticationRequired(true)", self.src["Stay.java"])         # YES from the lock screen needs the phone unlocked

    def test_unencrypted_only_inside_the_own_network(self):
        self.assertRegex(self.src["Net.java"], r"192\\+\.168|192\.168")
        self.assertIn("not encrypted", self.src["Main.java"])
        self.assertNotIn("TrustManager", self.src["Net.java"])


if __name__ == "__main__":
    unittest.main()
