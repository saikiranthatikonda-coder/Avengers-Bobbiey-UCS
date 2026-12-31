"""v11: notifications (webpush.py). The examples of RFC 8291 and RFC 8292 are the measure; no push service is asked: `post` is injected."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import webpush as wp  # noqa: E402
from cryptography.exceptions import InvalidSignature  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402

APPLE, GOOGLE = "https://web.push.apple.com/QTestAddress", "https://fcm.googleapis.com/fcm/send/abc"
UA = wp.new_key()
AUTH = wp.b64(b"0123456789abcdef")


def sub(end=APPLE, **keys):
    return {"endpoint": end, "keys": {"p256dh": wp.public(wp.load_key(UA)), "auth": AUTH, **keys}}


def opened(body: bytes, key: str = UA, auth: str = AUTH) -> bytes:
    """What the phone does with it (RFC 8291, the receiving side), written apart from the code under test."""
    k, salt, them = wp.load_key(key), body[:16], body[21:86]
    assert body[16:21] == (4096).to_bytes(4, "big") + b"\x41"

    def d(secret, n, s, info):
        return HKDF(algorithm=hashes.SHA256(), length=n, salt=s, info=info).derive(secret)
    shared = k.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), them))
    ikm = d(shared, 32, wp.unb64(auth), b"WebPush: info\0" + wp.unb64(wp.public(k)) + them)
    text = AESGCM(d(ikm, 16, salt, b"Content-Encoding: aes128gcm\0")).decrypt(d(ikm, 12, salt, b"Content-Encoding: nonce\0"), body[86:], None)
    assert text[-1:] == b"\x02"
    return text[:-1]


def right(line: str) -> dict:
    """Checks the signature of an Authorization line and gives what it claims."""
    t, k = line[len("vapid t="):].split(", k=")
    head, body, sig = t.split(".")
    s = wp.unb64(sig)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), wp.unb64(k)).verify(encode_dss_signature(int.from_bytes(s[:32], "big"), int.from_bytes(s[32:], "big")), f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    return json.loads(wp.unb64(body))


class TheStandards(unittest.TestCase):
    def test_the_example_of_rfc_8291(self):
        # https://www.rfc-editor.org/rfc/rfc8291#section-5 and Appendix A
        out = wp.encrypt(b"When I grow up, I want to be a watermelon", "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg",
                         wp.load_key("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), wp.unb64("DGv6ra1nlYgDCS1FRnbzlw"))
        self.assertEqual(wp.b64(out), "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                         "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
        self.assertEqual(opened(out, "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94", "BTBZMqHH6r4Tts7J_aSIgg"), b"When I grow up, I want to be a watermelon")

    def test_the_example_of_rfc_8292(self):
        # https://www.rfc-editor.org/rfc/rfc8292#section-2.4 : the check used below accepts the RFC's own signature
        line = ("vapid t=eyJ0eXAiOiJKV1QiLCJhbGciOiJFUzI1NiJ9.eyJhdWQiOiJodHRwczovL3B1c2guZXhhbXBsZS5uZXQiLCJleHAiOjE0NTM1MjM3NjgsInN1YiI6Im1haWx0bzpwdXNoQGV4YW1wbGUuY29tIn0."
                "i3CYb7t4xfxCDquptFOepC9GAu_HLGkMlMuCGSK2rpiUfnK9ojFwDXb1JrErtmysazNjjvW2L9OkSSHzvoD1oA, k=BA1Hxzyi1RUM1b5wjxsn7nGxAszw2u61m164i3MrAIxHF6YK5h4SDYic-dRuU_RCPCfA5aq9ojSwk5Y2EmClBPs")
        self.assertEqual(right(line)["aud"], "https://push.example.net")
        with self.assertRaises(InvalidSignature):
            right(line.replace("i3CYb7", "i3CYb8"))

    def test_our_own_line_is_signed_and_short_lived(self):
        d = right(wp.signed(wp.load_key(wp.new_key()), "https://web.push.apple.com", 1_800_000_000))
        self.assertEqual(d["aud"], "https://web.push.apple.com")
        self.assertTrue(0 < d["exp"] - 1_800_000_000 <= 24 * 3600)
        self.assertRegex(d["sub"], r"^(mailto:|https://)")

    def test_two_messages_never_share_salt_or_key(self):
        a, b = (wp.encrypt(b"x", sub()["keys"]["p256dh"], AUTH) for _ in range(2))
        self.assertNotEqual(a[:16], b[:16])
        self.assertNotEqual(a[21:86], b[21:86])

    def test_only_the_four_push_services(self):
        for u, who in ((APPLE, "Apple"), (GOOGLE, "Google"), ("https://updates.push.services.mozilla.com/wpush/v2/x", "Mozilla"), ("https://db5p.notify.windows.com/w/?token=x", "Microsoft")):
            self.assertEqual(wp.service(u), who)
        for u in ("http://web.push.apple.com/x", "https://web.push.apple.com:8080/x", "https://127.0.0.1/x", "https://192.168.1.1/x", "https://push.apple.com.evil.example/x", "https://web.push.apple.com.evil.example/x", "https://fcm.googleapis.com.evil.example/x", "https://evil-fcm.googleapis.com/x", "https://evil.example/#web.push.apple.com/x",
                  "https://a@web.push.apple.com/x", "https://xpush.apple.com/x", "https://web.push.apple.com/", "https://web.push.apple.com/a b", "https://[bad", "", "file:///c:/x", "https://web.push.apple.com/" + "x" * 1300):
            self.assertEqual(wp.service(u), "", u)

    def test_a_message_fits_and_carries_no_hidden_signs(self):
        self.assertEqual(wp.short("a\u202eb\n\nc\x00 d", 20), "a b c d")
        self.assertEqual(wp.short("a\ud800b", 20), "a b")                                 # half a letter would end the sending
        self.assertLessEqual(len(wp.short("word " * 90, 160)), 160)
        m = wp.message("t" * 80, "ü" * 160, "https://test-pc.tail0000.ts.net/m#yes", "yes", 3)
        self.assertLess(len(wp.encrypt(m, sub()["keys"]["p256dh"], AUTH)), 4096)
        d = json.loads(m)
        self.assertEqual((d["web_push"], d["app_badge"], d["notification"]["app_badge"]), (8030, "3", "3"))


class Cards:
    def __init__(self):
        self.on = set()

    def live(self, pid):
        return pid in self.on


class Phones:
    def __init__(self):
        self.list = [{"id": "one", "control": True}, {"id": "two", "control": False}]

    def phone_list(self):
        return list(self.list)


class Sending(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t, self.out, self.code, self.more, self.q = 1_800_000_000.0, [], 201, {}, None
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = Path(self.dir.name) / "sub" / "webpush.json"
        self.cards, self.phones = Cards(), Phones()
        self.p = self.make()
        for pid, end in (("one", APPLE), ("two", GOOGLE)):
            self.assertEqual(await self.p.put(pid, sub(end), "https://test-pc.tail0000.ts.net", {}), "")

    def make(self, **kw):
        async def post(url, head, body):
            self.out.append((url, head, json.loads(opened(body))))
            if isinstance(self.code, Exception):
                raise self.code
            return self.code, self.more
        return wp.Push({"phone_cards": self.cards}, self.phones, self.store, post, lambda: self.t, lambda st: self.q, **kw)

    def titles(self):
        return [m["notification"]["title"] for _, _, m in self.out]

    async def test_a_message_goes_out_whole(self):
        self.assertEqual(await self.p.test("one"), {"ok": True})
        url, head, m = self.out[0]
        self.assertEqual(url, APPLE)
        self.assertEqual((head["Content-Encoding"], head["Urgency"], m["notification"]["tag"]), ("aes128gcm", "high", "test"))
        self.assertGreater(int(head["TTL"]), 0)
        self.assertEqual(right(head["Authorization"])["aud"], "https://web.push.apple.com")
        self.assertEqual(m["notification"]["navigate"], "https://test-pc.tail0000.ts.net/m#test")

    async def test_the_signature_is_kept_for_hours_as_apple_asks(self):
        await self.p.test("one")
        self.t += 3600
        await self.p.test("one")
        self.t += wp.RENEW_S
        await self.p.test("one")
        a = [h["Authorization"] for _, h, _ in self.out]
        self.assertEqual(a[0], a[1])
        self.assertNotEqual(a[1], a[2])

    async def test_what_waits_for_a_yes_reaches_full_control_only_and_once(self):
        self.q = {"id": "q1", "kind": "approval", "text": "restart the PC"}
        self.assertEqual(await self.p.look(), 1)
        self.assertEqual(await self.p.look(), 0)
        self.assertEqual([(u, m["notification"]["body"]) for u, _, m in self.out], [(APPLE, "restart the PC")])
        self.q = {"id": "q2", "kind": "question", "text": "Which one?"}
        self.assertEqual(await self.p.look(), 1)
        self.assertEqual(self.titles(), ["BUCS needs your yes", "BUCS asks you"])
        self.q = {"id": "q3", "kind": "working", "text": "busy"}
        self.assertEqual(await self.p.look(), 0)

    async def test_nothing_while_the_commander_role_is_off(self):
        p = self.make(commander=lambda: False)
        self.q = {"id": "q1", "kind": "approval", "text": "restart the PC"}
        self.assertEqual(await p.look(), 0)
        self.assertEqual(self.out, [])

    async def test_a_phone_with_bucs_open_gets_none_and_its_number_starts_again(self):
        await self.p.test("one")
        await self.p.test("one")
        self.assertEqual([m["app_badge"] for _, _, m in self.out], ["1", "2"])
        self.cards.on = {"one"}
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Quake", "detail": "M5"}), 1)
        self.assertEqual(self.out[-1][0], GOOGLE)
        self.cards.on = set()
        await self.p.test("one")
        self.assertEqual(self.out[-1][2]["app_badge"], "1")

    async def test_alerts_by_wish_and_never_twice(self):
        self.assertEqual(await self.p.alert({"severity": "warning", "title": "Disk"}), 0)
        self.p.wish("one", {"warn": True, "urgent": False, "words": False})
        self.assertEqual(await self.p.alert({"severity": "warning", "title": "Disk", "detail": "private words"}), 1)
        self.assertEqual(self.out[-1][2]["notification"]["title"], "BUCS")                 # the locked screen shows no words of it
        self.assertNotIn("private", json.dumps(self.out[-1][2]))
        self.assertEqual(await self.p.alert({"severity": "warning", "title": "Disk"}), 0)
        self.t += wp.AGAIN_S + 1
        self.assertEqual(await self.p.alert({"severity": "warning", "title": "Disk"}), 1)
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Fire"}), 1)  # only the second phone wants these
        self.assertEqual(self.out[-1][0], GOOGLE)
        self.assertEqual(await self.p.alert({"severity": "info", "title": "Hello"}), 0)
        self.p.wish("one", {"urgent": True})
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Disk"}), 2)  # the warning of a moment ago does not hide that it became urgent

    async def test_an_alert_with_private_words_goes_to_full_control_only(self):
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Plan of the owner", "private": True}), 1)
        self.assertEqual([u for u, _, _ in self.out], [APPLE])

    async def test_one_alert_does_not_wipe_another_from_the_screen(self):
        await self.p.alert({"severity": "critical", "title": "Quake"})
        await self.p.alert({"severity": "critical", "title": "Fire"})
        self.t += wp.AGAIN_S + 1
        await self.p.alert({"severity": "critical", "title": "Quake"})
        a = [(h["Topic"], m["notification"]["tag"], m["notification"]["navigate"].split("#")[1]) for u, h, m in self.out if u == APPLE]
        self.assertNotEqual(a[0][0], a[1][0])                                              # the push service keeps one message for each topic, the phone shows one for each tag
        self.assertNotEqual(a[0][1], a[1][1])
        self.assertEqual(a[0], a[2])
        self.assertEqual({x[2] for x in a}, {"alert"})

    async def test_the_push_service_cannot_tell_what_kind_it_is(self):
        """The Topic line is not encrypted (RFC 8030, 5.4), and the page says that the service never sees what was sent."""
        self.q = {"id": "q1", "kind": "approval", "text": "restart the PC"}
        await self.p.look()
        await self.p.ring("one")
        await self.p.alert({"severity": "critical", "title": "Quake"})
        for _, h, m in self.out:
            self.assertRegex(h["Topic"], r"^[\w-]{1,32}$")
            self.assertNotRegex(json.dumps({k: v for k, v in h.items() if k != "Authorization"}), r"yes|ring|alert|" + m["notification"]["tag"])
        other = self.make()                                                                 # another BUCS marks the same thing in another way, so no list of guesses helps
        other.key, other.data = wp.load_key(UA), {"key": UA, "phones": {}}
        self.assertNotEqual(other.mark("yes"), self.p.mark("yes"))

    async def test_what_did_not_get_out_is_tried_again(self):
        self.q = {"id": "q1", "kind": "approval", "text": "restart the PC"}
        self.code = OSError("no line")
        self.assertEqual(await self.p.look(), 0)
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Line down"}), 0)
        self.code = 201
        self.out.clear()
        self.assertEqual(await self.p.look(), 1)
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Line down"}), 2)
        self.assertEqual(self.out[0][2]["app_badge"], "1")                                  # what never arrived is not counted on the icon
        self.assertEqual(await self.p.look(), 0)
        self.code, self.q = OSError("no line"), {"id": "q2", "kind": "approval", "text": "again"}
        self.out.clear()
        for _ in range(9):
            await self.p.look()
        self.assertEqual(len(self.out), wp.TRIES)                                          # but not for ever

    async def test_a_lost_question_is_looked_for_again_by_itself(self):
        wait, wp.LATER_S = wp.LATER_S, 0.01
        self.addCleanup(setattr, wp, "LATER_S", wait)
        self.q, self.code = {"id": "q1", "kind": "approval", "text": "restart the PC"}, OSError("no line")
        await self.p.look()
        self.code = 201
        for _ in range(100):
            if len(self.out) > 1:
                break
            await asyncio.sleep(.01)
        self.assertEqual(len(self.out), 2)
        if self.p.jobs:
            await asyncio.wait(self.p.jobs, timeout=10)              # it still writes down that the message went out; the folder of this test must wait for that

    async def test_a_strange_pause_is_no_fault(self):
        self.code, self.more = 429, {"retry": "\u00b2"}
        self.assertIn("asked for a pause", (await self.p.test("one"))["error"])

    async def test_a_flood_ends(self):
        for i in range(20):
            await self.p.alert({"severity": "critical", "title": f"n{i}"})
        self.assertEqual(sum(u == APPLE for u, _, _ in self.out), wp.MOST)
        self.assertFalse((await self.p.test("one"))["ok"])
        self.t += wp.SPAN_S + 1
        self.assertTrue((await self.p.test("one"))["ok"])

    async def test_a_dead_address_is_deleted(self):
        self.code = 410
        r = await self.p.test("one")
        self.assertFalse(r["ok"])
        self.assertIn("switched its notifications off", r["error"])
        self.assertFalse(self.p.has("one"))
        self.assertNotIn("QTestAddress", self.store.read_text())

    async def test_a_pause_is_kept(self):
        self.code, self.more = 429, {"retry": "120"}
        self.assertIn("Apple asked for a pause", (await self.p.test("one"))["error"])
        self.code = 201
        self.t += 60
        self.assertFalse((await self.p.test("one"))["ok"])
        self.assertEqual(len(self.out), 1)
        self.t += 61
        self.assertTrue((await self.p.test("one"))["ok"])

    async def test_a_push_service_in_trouble_gets_a_pause_too(self):
        self.code = 503
        await self.p.test("one")
        await self.p.test("one")
        self.assertEqual(len(self.out), 1)

    async def test_a_message_never_follows_a_detour(self):
        """An allowed address that sends BUCS on to another one, for example in the home network: it does not go."""
        asked = []

        async def answer(r, w):
            asked.append((await r.readuntil(b"\r\n\r\n")).split(b" ")[1])
            w.write(b"HTTP/1.1 307 x\r\nLocation: /inside\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await w.drain()
            w.close()
        async with await asyncio.start_server(answer, "127.0.0.1", 0) as s:
            code, _ = await wp._post(f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}/x", {}, b"x")
        self.assertEqual((code, asked), (307, [b"/x"]))

    async def test_a_broken_line_speaks_plainly(self):
        self.code = OSError("[Errno 11001] getaddrinfo failed")
        e = (await self.p.test("one"))["error"]
        self.assertEqual(e, "Apple did not answer. Is this PC online?")

    async def test_a_removed_phone_is_forgotten(self):
        await self.p.forget("one")
        self.assertNotIn("QTestAddress", self.store.read_text())
        self.phones.list = []                                      # removed in another way: the next look throws it out
        self.assertEqual(await self.p.alert({"severity": "critical", "title": "Quake"}), 0)
        self.assertEqual(json.loads(self.store.read_text())["phones"], {})
        self.assertEqual(self.out, [])

    async def test_it_is_all_there_after_a_restart(self):
        p, key = self.make(), self.p.view("one")["key"]
        self.assertTrue(p.has("one"))
        self.assertEqual(p.view("one")["key"], key)                 # another key would end every subscription
        self.store.write_text("{broken")
        self.assertFalse(self.make().has("one"))
        self.assertNotIn("endpoint", json.dumps(p.view("one")))     # the address never leaves BUCS again

    async def test_bad_subscriptions(self):
        for s in (sub("https://evil.example/x"), sub(auth="AAAA"), sub(p256dh="AAAA"), sub(p256dh=wp.b64(b"\x04" + b"\x01" * 64)), {}, {"endpoint": APPLE, "keys": None}):
            self.assertTrue(await self.p.put("three", s, "https://test-pc.tail0000.ts.net", {}))
        self.assertFalse(self.p.has("three"))

    async def test_an_address_belongs_to_one_phone(self):
        await self.p.put("two", sub(APPLE), "https://test-pc.tail0000.ts.net", {})
        self.assertFalse(self.p.has("one"))

    async def test_the_loop_hears_the_hub(self):
        class Hub:
            q = asyncio.Queue()

            def subscribe(self):
                return self.q

            def unsubscribe(self, q):
                self.gone = True
        hub, wp_wait, wp.WAIT_S = Hub(), wp.WAIT_S, 0.01
        self.addCleanup(setattr, wp, "WAIT_S", wp_wait)
        t = asyncio.create_task(self.p.run(hub))
        self.q = {"id": "q1", "kind": "approval", "text": "restart the PC"}
        for m in ({"type": "talk"}, {"type": "stats"}, {"type": "talk"}, {"type": "alert", "severity": "critical", "title": "Quake"}):
            hub.q.put_nowait(m)
        for _ in range(200):
            if len(self.out) >= 3:
                break
            await asyncio.sleep(.01)
        await asyncio.sleep(.05)
        self.assertEqual(sorted(self.titles()), ["BUCS needs your yes", "Quake", "Quake"])
        t.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await t
        self.assertTrue(hub.gone)


if __name__ == "__main__":
    unittest.main()
