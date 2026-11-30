"""v9.1: CONNECTIONS HUB — sign in once (Google · Microsoft 365 · GitHub · Bluesky · Mastodon · any
ICS calendar), background sync into the agenda, the agenda change feed and the agents being told.
Offline: every provider is faked; nothing real is contacted."""
import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import connectors as cx  # noqa: E402
from agenda import Agenda  # noqa: E402

run = asyncio.run
NOW = datetime(2026, 11, 30, 10, 0)


def ics(*events):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + "".join("BEGIN:VEVENT\r\n" + e + "END:VEVENT\r\n" for e in events) + "END:VCALENDAR\r\n"


class Ics(unittest.TestCase):
    def test_recurring_exdate_allday_and_folding(self):
        text = ics("UID:1\r\nDTSTART:20261124T093000\r\nDTEND:20261124T094500\r\nSUMMARY:Daily\r\n  standup\r\nRRULE:FREQ=DAILY\r\nEXDATE:20261201T093000\r\n",
                   "UID:2\r\nDTSTART;VALUE=DATE:20261130\r\nDTEND;VALUE=DATE:20261201\r\nSUMMARY:Holiday\r\n",
                   "UID:3\r\nDTSTART:20261202T140000\r\nDURATION:PT1H30M\r\nSUMMARY:Review\\, Q4\r\nLOCATION:Room 4\r\n",
                   "UID:4\r\nDTSTART:20261203T080000\r\nSUMMARY:Gone\r\nSTATUS:CANCELLED\r\n",
                   "UID:5\r\nDTSTART:20261130T090000\r\nRRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4\r\nSUMMARY:Gym\r\n")
        ev = cx.parse_ics(text, now=NOW)
        titles = [(e["title"], e["start"].strftime("%m-%d %H:%M")) for e in ev]
        daily = [t for t in titles if t[0] == "Daily standup"]
        self.assertNotIn(("Daily standup", "12-01 09:30"), titles)               # EXDATE honoured
        self.assertIn(("Daily standup", "12-02 09:30"), titles)
        self.assertIn(("Holiday", "11-30 00:00"), titles)                        # all-day today is kept
        self.assertIn(("Review, Q4", "12-02 14:00"), titles)
        self.assertEqual(next(e for e in ev if e["title"] == "Review, Q4")["duration_min"], 90)
        self.assertNotIn("Gone", [t[0] for t in titles])
        # weekly Mon+Wed, COUNT=4 → 11-30, 12-02, 12-07, 12-09; the 7-day window holds the first three
        self.assertEqual([t[1] for t in titles if t[0] == "Gym"], ["11-30 09:00", "12-02 09:00", "12-07 09:00"])
        self.assertTrue(all(NOW - timedelta(days=1) <= e["start"] <= NOW + timedelta(days=7) for e in ev))
        self.assertTrue(daily)

    def test_utc_converted_to_local(self):
        ev = cx.parse_ics(ics("UID:z\r\nDTSTART:20261130T120000Z\r\nSUMMARY:UTC call\r\n"), now=NOW)
        from datetime import timezone
        self.assertEqual(ev[0]["start"], datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc).astimezone().replace(tzinfo=None))

    def test_link_filter_blocks_private_targets(self):
        self.assertEqual(cx.safe_https("webcal://p01-caldav.icloud.com/published/2/abc"), "https://p01-caldav.icloud.com/published/2/abc")
        for bad in ("http://localhost:8765/api", "http://127.0.0.1/x.ics", "http://192.168.1.4/x.ics", "http://10.0.0.2/x", "file:///etc/passwd",
                    "http://user:pw@example.com/x", "http://router.local/cal.ics", "http://[::1]/x"):
            self.assertIsNone(cx.safe_https(bad), bad)


class ChangeFeed(unittest.TestCase):
    def ev(self, title, h, d=0):
        return {"title": title, "start": datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(days=d + 1, hours=h)}

    def test_first_sync_is_baseline_then_changes_are_reported(self):
        ag = Agenda()
        ag.set_source_events("microsoft", "Outlook", [self.ev("Board", 10), self.ev("1:1", 14), self.ev("Lunch", 12)])
        self.assertEqual(list(ag.changes), [])                                     # no flood on first sync
        ag.set_source_events("microsoft", "Outlook", [self.ev("Board", 11), self.ev("1:1", 14), self.ev("Design review", 16)])
        kinds = sorted((c["kind"], c["text"].split("“")[1].split("”")[0]) for c in ag.changes)
        self.assertEqual(kinds, [("cancelled", "Lunch"), ("moved", "Board"), ("new", "Design review")])
        self.assertTrue(all(c["source"] == "Outlook" for c in ag.changes))

    def test_sources_are_independent_and_clearable(self):
        ag = Agenda()
        ag.set_events([{"title": "G1", "start": datetime.now() + timedelta(hours=30)}])
        ag.set_source_events("ics:ab", "Family", [{"title": "F1", "start": datetime.now() + timedelta(hours=30)}])
        ag.set_events([{"title": "G1", "start": datetime.now() + timedelta(hours=30)}])          # Google re-sync keeps Family
        self.assertEqual(sorted(e.title for e in ag.events), ["F1", "G1"])
        s = ag.snapshot()
        self.assertEqual({e["title"]: e["source"] for e in s["events"]}, {"G1": "Google Calendar", "F1": "Family"})
        ag.clear_source("ics:ab")
        self.assertEqual([e.title for e in ag.events], ["G1"])

    def test_new_mail_reported(self):
        ag = Agenda()
        ag.set_source_emails("microsoft", "Outlook mail", [{"subject": "Old", "sender": "a@x.com"}])
        ag.set_source_emails("microsoft", "Outlook mail", [{"subject": "Old", "sender": "a@x.com"}, {"subject": "Contract", "sender": "Ravi <r@x.com>", "priority": "priority"}])
        self.assertEqual([c["kind"] for c in ag.changes], ["mail"])
        self.assertIn("priority mail from Ravi: Contract", ag.changes[0]["text"])

    def test_every_agent_is_told_once(self):
        import dashboard_context as dc
        ag = Agenda()
        ag.set_source_events("microsoft", "Outlook", [])
        ag.set_source_events("microsoft", "Outlook", [self.ev("Investor call", 9)])
        st = {"agenda": ag}
        dc._SEEN_CHANGES.clear()
        a1 = run(dc.context_for(st, "hello there", meta={"agent": "captain"}))
        self.assertIn("[AGENDA UPDATES", a1)
        self.assertIn("Investor call", a1)
        self.assertEqual(run(dc.context_for(st, "hello again", meta={"agent": "captain"})), "")       # told once
        self.assertIn("Investor call", run(dc.context_for(st, "hi", meta={"agent": "jarvis"})))    # each agent once


class FakeNet:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    async def __call__(self, method, url, **kw):
        self.calls.append((method, url, kw))
        for prefix, resp in self.routes:
            if url.startswith(prefix):
                return resp(kw) if callable(resp) else resp
        return 404, {}


class Hub(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cx-"))
        self.store, self.pub = self.tmp / "connectors.json", self.tmp / "public.json"
        self.pub.write_text(json.dumps({"microsoft": {"client_id": "11111111-2222-3333-4444-555555555555"}, "github": {"client_id": ""}}))

    def hub(self, net, **st):
        return cx.Connectors({"agenda": Agenda(), **st}, store=self.store, public=self.pub, fetch=net)

    def test_bluesky_keeps_tokens_not_password(self):
        net = FakeNet([("https://bsky.social/xrpc/com.atproto.server.createSession", (200, {"accessJwt": "AJ", "refreshJwt": "RJ", "handle": "me.bsky.social"})),
                       ("https://bsky.social/xrpc/app.bsky.notification.listNotifications", (200, {"notifications": [
                           {"uri": "at://did:x/app.bsky.feed.post/3abc", "reason": "reply", "author": {"handle": "ann.bsky.social", "displayName": "Ann"},
                            "record": {"text": "great post"}, "indexedAt": "2026-11-30T09:00:00Z", "isRead": False}]}))])
        h = self.hub(net)
        self.assertFalse(run(h.connect("bluesky", {"handle": "me.bsky.social", "app_password": "hunter2"}))["ok"])   # main passwords refused
        r = run(h.connect("bluesky", {"handle": "@me.bsky.social", "app_password": "abcd-efgh-ijkl-mnop"}))
        self.assertTrue(r["ok"])
        saved = self.store.read_text()
        self.assertNotIn("abcd-efgh-ijkl-mnop", saved)
        self.assertIn("AJ", saved)
        snap = json.dumps(h.snapshot())
        self.assertNotIn("AJ", snap)
        self.assertNotIn("RJ", snap)
        self.assertEqual(h.snapshot()["feed"][0]["url"], "https://bsky.app/profile/ann.bsky.social/post/3abc")
        self.assertEqual(h.snapshot()["feed_unread"], 1)

    def test_microsoft_device_flow_and_sync_into_agenda(self):
        start = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%dT10:00:00.0000000")
        end = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%dT11:00:00.0000000")
        polls = iter([(400, {"error": "authorization_pending"}), (200, {"access_token": "MS-AT", "refresh_token": "MS-RT", "expires_in": 3600})])
        net = FakeNet([("https://login.microsoftonline.com/common/oauth2/v2.0/devicecode", (200, {"device_code": "DC", "user_code": "ABCD-1234", "verification_uri": "https://microsoft.com/devicelogin", "interval": 0, "expires_in": 900})),
                       ("https://login.microsoftonline.com/common/oauth2/v2.0/token", lambda kw: next(polls)),
                       ("https://graph.microsoft.com/v1.0/me/calendarView", (200, {"value": [{"subject": "Board meeting", "start": {"dateTime": start}, "end": {"dateTime": end},
                                                                                              "onlineMeeting": {"joinUrl": "https://teams.microsoft.com/l/meetup/x"}, "webLink": "https://outlook.office.com/x"}]})),
                       ("https://graph.microsoft.com/v1.0/me/mailFolders", (200, {"value": [{"subject": "Hello", "from": {"emailAddress": {"name": "Ravi", "address": "r@x.com"}},
                                                                                             "receivedDateTime": "2026-11-30T08:00:00Z", "webLink": "https://outlook.office.com/m"}]})),
                       ("https://graph.microsoft.com/v1.0/me/todo/lists", (200, {"value": []})),
                       ("https://graph.microsoft.com/v1.0/me", (200, {"mail": "me@contoso.com"}))])

        async def go():
            h = self.hub(net)
            r = await h.connect("microsoft", {})
            self.assertEqual((r["user_code"], r["verification_uri"]), ("ABCD-1234", "https://microsoft.com/devicelogin"))
            self.assertEqual(h.snapshot()["connectors"][1]["pending"]["user_code"], "ABCD-1234")
            for _ in range(50):
                await asyncio.sleep(0.02)
                if h.connected("microsoft") and (h.status.get("microsoft") or {}).get("last_sync"):
                    break
            return h
        h = run(go())
        self.assertTrue(h.connected("microsoft"))
        ag = h.state["agenda"]
        self.assertEqual([(e.title, e.calendar, e.meet_provider) for e in ag.events], [("Board meeting", "Outlook", "Microsoft Teams")])
        self.assertEqual([(m.subject, m.source) for m in ag.emails], [("Hello", "Outlook mail")])
        self.assertEqual(h.snapshot()["connectors"][1]["account"], "me@contoso.com")
        self.assertNotIn("MS-AT", json.dumps(h.snapshot()))

    def test_github_needs_public_app_id_and_parses(self):
        h = self.hub(FakeNet([]))
        r = run(h.connect("github", {}))
        self.assertTrue(r["needs_client_id"])
        self.assertFalse(run(h.set_client("github", "not an id"))["ok"])
        self.assertTrue(run(h.set_client("github", "Ov23liABCDEFGHIJ1234"))["ok"])
        items = cx.parse_github([{"id": "9", "reason": "review_requested", "unread": True, "updated_at": "2026-11-30T09:00:00Z",
                                  "subject": {"title": "Fix map", "url": "https://api.github.com/repos/o/r/pulls/12", "type": "PullRequest"},
                                  "repository": {"full_name": "o/r"}}])
        self.assertEqual((items[0]["url"], items[0]["kind"]), ("https://github.com/o/r/pull/12", "review requested"))

    def test_mastodon_state_is_checked(self):
        net = FakeNet([("https://mastodon.social/api/v1/apps", (200, {"client_id": "CI", "client_secret": "CS"})),
                       ("https://mastodon.social/oauth/token", (200, {"access_token": "MT"})),
                       ("https://mastodon.social/api/v1/accounts/verify_credentials", (200, {"acct": "me"})),
                       ("https://mastodon.social/api/v1/notifications", (200, []))])
        h = self.hub(net)
        r = run(h.connect("mastodon", {"instance": "https://mastodon.social/"}, "http://127.0.0.1:8765"))
        self.assertIn("redirect_uri=http%3A%2F%2F127.0.0.1%3A8765%2Fconnect%2Fmastodon%2Fcallback", r["authorize_url"])
        self.assertFalse(run(h.masto_callback("code", "forged-state"))[0])
        self.assertIn("state", h.pending.get("mastodon", {}))                    # a forged callback can't cancel the real sign-in
        self.assertFalse(h.connected("mastodon"))
        h2 = self.hub(net)
        r = run(h2.connect("mastodon", {"instance": "mastodon.social"}, "http://127.0.0.1:8765"))
        ok, msg = run(h2.masto_callback("code", h2.pending["mastodon"]["state"]))
        self.assertTrue(ok, msg)
        self.assertEqual(h2.snapshot()["connectors"][4]["account"], "@me@mastodon.social")

    def test_ics_add_rejects_private_and_disconnect_clears(self):
        body = ics("UID:1\r\nDTSTART:%s\r\nSUMMARY:Family dinner\r\n" % (datetime.now() + timedelta(days=1)).strftime("%Y%m%dT190000"))
        net = FakeNet([("https://cal.example.com/", (200, body))])
        h = self.hub(net)
        self.assertFalse(run(h.connect("ics", {"name": "x", "url": "http://192.168.0.5/cal.ics"}))["ok"])
        with mock.patch.object(cx, "_resolves_public", return_value=True):
            r = run(h.connect("ics", {"name": "Family", "url": "webcal://cal.example.com/family.ics"}))
        self.assertTrue(r["ok"], r)
        self.assertEqual([(e.title, e.calendar) for e in h.state["agenda"].events], [("Family dinner", "Family")])
        run(h.disconnect("ics", 0))
        self.assertEqual(h.state["agenda"].events, [])
        self.assertEqual(json.loads(self.store.read_text())["ics"], [])

    def test_unavailable_platforms_are_explained(self):
        names = {u["name"] for u in self.hub(FakeNet([])).snapshot()["unavailable"]}
        self.assertTrue({"X (Twitter)", "Instagram · Facebook", "WhatsApp", "LinkedIn"} <= names)


class Voice(unittest.TestCase):
    def test_phrases(self):
        import intents
        r = run(intents.match({}, "connect my outlook"))
        self.assertEqual((r["intent"], r["ui"][0]["target"]), ("connections", "connections"))
        r = run(intents.match({"agenda": Agenda()}, "what changed in my agenda?"))
        self.assertEqual(r["agent"], "captain")
        self.assertIn("No agenda changes", r["say"])
        self.assertIsNone(run(intents.match({}, "connect to wifi")))


if __name__ == "__main__":
    unittest.main()
