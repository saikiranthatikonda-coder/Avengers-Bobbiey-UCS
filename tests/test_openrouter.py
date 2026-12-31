"""v11.0.1: free models at OpenRouter. The service is imitated on this PC with the answers the real one gave on 31 December 2026; nothing goes out."""
import asyncio
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import brain as brain_mod  # noqa: E402
import llm_providers  # noqa: E402
import openrouter as orr  # noqa: E402
from llm_local import LocalLLM  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KEY = "test-key-of-this-test"
GOOD = {"model": "maker/good:free", "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}], "usage": {"completion_tokens": 2}}
LISTED = {"maker/good:free": {"id": "maker/good:free", "reasoning": {"mandatory": True, "supported_efforts": ["max", "high", "low"]}, "top_provider": {"max_completion_tokens": 65536}},
          "maker/plain": {"id": "maker/plain", "reasoning": None}}


def used_up(at):
    e = {"error": {"message": "Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day", "code": 429,
                   "metadata": {"headers": {"X-RateLimit-Reset": str(int(at * 1000))}, "limit_source": "openrouter_free_tier_daily"}}}
    return 429, e, {"X-RateLimit-Limit": "50", "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(at * 1000))}


class Service:
    """Answers the questions one after the other with what it was given; the last answer stays."""

    def __init__(self):
        self.asked, self.answers, outer = [], [], self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.out(200, {"data": {"free_model_daily_requests": {"used": 38, "limit": 50, "remaining": 12}}}, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.asked.append(body)
                self.out(*(outer.answers.pop(0) if len(outer.answers) > 1 else outer.answers[0]))

            def out(self, code, d, head):
                raw = d.encode() if isinstance(d, str) else json.dumps(d).encode()
                self.send_response(code)
                for k, v in head.items():
                    self.send_header(k, v)
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class Case(unittest.TestCase):
    def setUp(self):
        self.s = Service()
        self.addCleanup(self.s.close)
        orr._used_up.clear()
        self.addCleanup(orr._used_up.clear)
        for p in (mock.patch.object(orr, "models", mock.AsyncMock(return_value=LISTED)), mock.patch.object(orr, "BASE", self.s.url)):
            p.start()
            self.addCleanup(p.stop)

    def client(self, model="maker/good:free"):
        return orr.OpenRouter(base_url=self.s.url, model=model, api_key=KEY, isolated=True)


class Client(Case):
    def test_a_thinking_model_gets_room_and_a_free_stand_in(self):
        self.s.answers = [(200, GOOD, {})]
        c = self.client()
        self.assertEqual(asyncio.run(c.chat("hi", max_tokens=40)), "OK")
        q = self.s.asked[0]
        self.assertGreaterEqual(q["max_tokens"], 2000)
        self.assertEqual((q["reasoning"], q["models"]), ({"effort": "low"}, ["maker/good:free", "openrouter/free"]))
        self.assertIsNone(c.last_error)

    def test_a_paid_model_never_brings_another_one_and_one_that_does_not_think_stays_short(self):
        self.s.answers = [(200, GOOD, {})]
        asyncio.run(self.client("maker/plain").chat("hi", max_tokens=40))
        q = self.s.asked[0]
        self.assertEqual((q["max_tokens"], "models" in q, "reasoning" in q), (40, False, False))

    def test_the_day_is_used_up_bucs_says_until_when_and_asks_no_more(self):
        at = time.time() + 5000
        self.s.answers = [used_up(at)]
        c = self.client()
        for how in (c.chat, c.chat_stream, c.chat):
            self.assertIsNone(asyncio.run(how("hi")))
        self.assertEqual(len(self.s.asked), 1)
        self.assertIn("used up", c.last_error)
        self.assertIn(orr.clock(at), c.last_error)
        self.assertAlmostEqual(c.rests_until, at, delta=1)
        other = self.client("maker/other:free")                                         # another free model does not help: they share the day
        self.assertGreater(other.rests_until, time.time())
        self.assertEqual(self.client("maker/plain").rests_until, 0)                     # one that is paid for does
        c.wake()
        self.s.answers = [(200, GOOD, {})]
        self.assertEqual(asyncio.run(c.chat("hi")), "OK")

    def test_without_a_time_their_day_ends_at_midnight_utc(self):
        self.s.answers = [(429, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day."}}, {})]
        c = self.client()
        asyncio.run(c.chat("hi"))
        self.assertEqual(c.rests_until % 86400, 0)
        self.assertTrue(time.time() < c.rests_until <= time.time() + 86400)

    def test_everything_went_into_thinking_then_once_more_with_room(self):
        empty = {"choices": [{"message": {"content": None, "reasoning": "hm"}, "finish_reason": "length"}]}
        self.s.answers = [(200, empty, {}), (200, GOOD, {})]
        c = self.client()
        self.assertEqual(asyncio.run(c.chat("hi")), "OK")
        self.assertGreater(self.s.asked[1]["max_tokens"], self.s.asked[0]["max_tokens"])
        self.s.asked.clear()
        self.s.answers = [(200, empty, {})]
        self.assertIsNone(asyncio.run(c.chat("hi")))
        self.assertEqual(len(self.s.asked), 2)                                          # not for ever
        self.assertIn("thought about it", c.last_error)

    def test_an_extra_it_does_not_know_is_left_out(self):
        self.s.answers = [(400, {"error": {"code": 400, "message": "reasoning is not supported"}}, {}), (200, GOOD, {})]
        self.assertEqual(asyncio.run(self.client().chat("hi")), "OK")
        self.assertNotIn("reasoning", self.s.asked[1])
        self.assertNotIn("models", self.s.asked[1])

    def test_every_refusal_has_a_reason_without_the_key_and_without_program_words(self):
        for code, word in ((401, "key"), (402, "credit"), (404, "privacy"), (429, "too many"), (502, "could not run"), (503, "could not run"), (418, "refused")):
            self.s.answers = [(code, {"error": {"code": code, "message": "sk-or-v1-0123456789abcdef is wrong"}}, {})]
            c = self.client()
            self.assertIsNone(asyncio.run(c.chat("hi")))
            self.assertIn(word, c.last_error)
            for bad in ("sk-or", KEY, "Traceback", "HTTPStatusError", "Client error"):
                self.assertNotIn(bad, c.last_error)

    def test_a_refusal_inside_a_good_answer_is_a_refusal(self):
        self.s.answers = [(200, {"error": {"code": 502, "message": "Provider returned error"}}, {})]
        c = self.client()
        self.assertIsNone(asyncio.run(c.chat("hi")))
        self.assertIn("could not run", c.last_error)

    def test_a_stream_with_its_comments_and_one_that_ends_in_a_refusal(self):
        line = lambda d: "data: " + json.dumps(d) + "\n\n"
        ok = ": OPENROUTER PROCESSING\n\n" + line({"model": "maker/b:free", "choices": [{"delta": {"reasoning": "hm", "content": ""}}]}) + \
            line({"choices": [{"delta": {"content": "Hel"}}]}) + line({"choices": [{"delta": {"content": "lo"}, "finish_reason": "stop"}]}) + line({"choices": [], "usage": {"completion_tokens": 2}}) + "data: [DONE]\n\n"
        self.s.answers = [(200, ok, {})]
        c, said = self.client(), []

        async def delta(t):
            said.append(t)
        self.assertEqual(asyncio.run(c.chat_stream("hi", on_delta=delta)), "Hello")
        self.assertEqual((said, c.served), (["Hel", "lo"], "maker/b:free"))
        self.s.answers = [(200, line({"error": {"code": 429, "message": "slow down"}, "choices": [{"delta": {"content": ""}, "finish_reason": "error"}]}), {})]
        self.assertIsNone(asyncio.run(c.chat_stream("hi")))
        self.assertIn("too many", c.last_error)
        self.assertLess(c.rests_until, time.time() + 121)

    def test_how_many_are_left_comes_from_the_service(self):
        self.assertEqual(asyncio.run(self.client().left()), {"used": 38, "limit": 50, "remaining": 12})

    def test_the_local_ai_is_asked_as_before(self):
        self.s.answers = [(200, {"choices": [{"message": {"content": "<think>hm</think>Yes"}, "finish_reason": "stop"}]}, {})]
        c = LocalLLM(base_url=self.s.url, model="small", isolated=True)
        self.assertEqual(asyncio.run(c.chat("hi", system="be brief", max_tokens=33)), "Yes")
        self.assertEqual(self.s.asked[0], {"model": "small", "messages": [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}], "max_tokens": 33, "temperature": 0.4})


class Thinking(unittest.TestCase):
    def test_what_is_asked_for_each_kind_of_model(self):
        t = lambda **r: orr.thinking({"reasoning": r})
        self.assertEqual(orr.thinking(None), (None, False))
        self.assertEqual(t(mandatory=False, default_enabled=False), (None, False))      # asking would switch it on
        self.assertEqual(t(mandatory=True), (None, True))                               # "none" would be refused
        self.assertEqual(t(mandatory=False, supported_efforts=["high", "medium", "none"]), ({"effort": "none"}, True))
        self.assertEqual(t(mandatory=False), ({"enabled": False}, True))


class WhoIsAsked(Case):
    def brain(self, model="maker/good:free"):
        import local_brain
        b = brain_mod.Brain(claude_bin="__none__", local_brain=local_brain.LocalBrain(), local_llm=None)
        b.mode, b.provider, b.provider_name = "local", self.client(model), "openrouter"
        return b

    def test_own_work_leaves_the_free_questions_to_the_operator(self):
        self.s.answers = [(200, GOOD, {})]

        async def go(model, own):
            brain_mod.OWN_WORK.set(own)
            b = self.brain(model)
            return (await b.stream("hi"))[1], await b.think("hi")
        path, _ = asyncio.run(go("maker/good:free", True))
        self.assertEqual((path, self.s.asked), ("template", []))
        path, said = asyncio.run(go("maker/good:free", False))
        self.assertEqual((said, len(self.s.asked)), ("OK", 2))
        self.s.asked.clear()
        asyncio.run(go("maker/plain", True))                                            # a paid model was chosen for everything
        self.assertEqual(len(self.s.asked), 2)

    def test_an_order_from_the_microphone_loop_counts_as_asked(self):
        import realtime
        seen = []

        async def go():
            brain_mod.OWN_WORK.set(True)
            e = realtime.Engine({})
            with mock.patch.object(realtime.Engine, "_emit", mock.AsyncMock(side_effect=lambda *a, **k: seen.append(brain_mod.OWN_WORK.get()))):
                await e._run(realtime.Command(id="1", text="", source="voice"), False, None)
        try:
            asyncio.run(go())
        except Exception:
            pass
        self.assertEqual(seen[0], False)

    def test_no_ai_left_says_why_instead_of_a_phrase(self):
        self.s.answers = [used_up(time.time() + 5000)]
        b = self.brain()
        said, path = asyncio.run(b.stream("hello"))
        self.assertEqual(path, "template")
        self.assertIn("used up", said)
        self.assertEqual(b.stand_in()[0], "BUCS without an AI model")
        self.assertIn("used up", b.stand_in()[1])
        import connection
        s = connection.think({"brain": b})
        self.assertIn("used up", json.dumps(s))

    def test_the_whole_server_marks_its_own_work(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        life = src[src.index("async def lifespan("):]
        self.assertIn("OWN_WORK.set(True)", life[:200])
        self.assertIn("OWN_WORK.set(True)", life[life.index("async def start_runtime"):][:900])


class Switch(Case):
    def test_the_list_shows_the_reason_and_test_asks_again(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(orr, "ours", lambda u: True):
            b = mock.Mock(mode="llm")
            r = llm_providers.ProviderRegistry(b, LocalLLM(base_url="http://127.0.0.1:9/v1", model="x", isolated=True), Path(d) / "p.json")
            self.assertTrue(r.upsert("OpenRouter", self.s.url, "maker/good:free", KEY)["ok"])
            self.assertNotIn("note", r.get("openrouter"))
            self.s.answers = [used_up(time.time() + 5000)]
            res = asyncio.run(r.test("openrouter"))
            self.assertFalse(res["ok"])
            self.assertIn("used up", res["reply"])
            p = r.get("openrouter")
            self.assertIn("used up", p["note"])
            self.assertNotIn(KEY, json.dumps(r.list()))
            self.s.answers = [(200, GOOD, {})]
            self.assertTrue(asyncio.run(r.test("openrouter"))["ok"])
            self.assertNotIn("note", r.get("openrouter"))

    def test_only_openrouters_own_address_gets_its_client(self):
        self.assertTrue(orr.ours("https://openrouter.ai/api/v1"))
        for u in ("https://openrouter.ai.example.com/v1", "https://api.groq.com/openai/v1", "", None):
            self.assertFalse(orr.ours(u))

    def test_a_new_key_starts_with_a_free_choice(self):
        self.assertTrue(orr.is_free(llm_providers.PRESETS["openrouter"]["model"]))


if __name__ == "__main__":
    unittest.main()
