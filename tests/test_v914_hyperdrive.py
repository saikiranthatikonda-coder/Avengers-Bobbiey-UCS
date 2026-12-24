"""v9.14: HYPERDRIVE (fast voice computer control), AI FRONTIER (what changed in AI), MODEL ARENA.

No test touches the real mouse, keyboard, browser or network: HYPERDRIVE runs through a fake
executor, FRONTIER through a fake fetch, the ARENA through fake model callers."""

import asyncio
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import arena  # noqa: E402
import frontier  # noqa: E402
import hyperdrive as hd  # noqa: E402


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def ctx(**st):
    log = []
    return {"state": dict(st), "audit": lambda a, d="": log.append((a, d)), "commander": lambda: True,
            "host_only": lambda r: True, "_log": log}


class Parse(unittest.TestCase):
    def kinds(self, text):
        p = hd.parse(text)
        return None if p is None else [a["type"] for a in hd.validate(p)]

    def test_instant_commands(self):
        self.assertEqual(self.kinds("scroll down 3"), ["scroll"])
        self.assertEqual(self.kinds("new tab"), ["key"])
        self.assertEqual(self.kinds("press ctrl+shift+t"), ["key"])
        self.assertEqual(self.kinds("go to github.com"), ["open_url"])
        self.assertEqual(self.kinds("open notepad then type hello then press enter"), ["open_app", "type", "key"])
        self.assertEqual(self.kinds("Hyperdrive, volume up"), ["key"])
        self.assertEqual(self.kinds("wait 2 seconds"), ["wait"])

    def test_search_targets(self):
        a = hd.validate(hd.parse("search for qwen 4 on youtube"))[0]
        self.assertTrue(a["url"].startswith("https://www.youtube.com/results?search_query=qwen+4"))
        self.assertIn("google.com/search?q=local+llm", hd.validate(hd.parse("search for local llm"))[0]["url"])

    def test_anything_vague_goes_to_the_agent(self):
        self.assertIsNone(hd.parse("book me a flight to Pune next friday"))
        self.assertIsNone(hd.parse("new tab then reply to the last email politely"))   # one part needs the agent

    def test_a_text_to_be_written_is_not_typed_word_for_word(self):
        for t in ("write a poem about rain", "type a short note to the team", "write to Asha that I am late", "write three lines about tea",
                  "write a summary of this page", "type hello in the search box"):         # the last one names a field: the agent finds it
            self.assertIsNone(hd.parse(t), t)
        for t, want in (("type hello world", "hello world"), ('write "a poem about rain"', "a poem about rain"), ("type the quick brown fox", "the quick brown fox"),
                        ("type I will reply tomorrow", "I will reply tomorrow"), ("enter text to do", "to do")):
            self.assertEqual(hd.parse(t), [{"type": "type", "text": want}])

    def test_protected_shortcuts_refused(self):
        with self.assertRaises(Exception):
            hd.validate(hd.parse("press ctrl+alt+delete"))


class Gate(unittest.TestCase):
    def verdict(self, text):
        return hd.gate(hd.validate(hd.parse(text)))[0]

    def test_plain_actions_run(self):
        self.assertEqual(self.verdict("scroll down"), "run")
        self.assertEqual(self.verdict("new tab then go to github.com"), "run")

    def test_type_then_enter_gets_a_countdown(self):
        self.assertEqual(self.verdict("type hello then press enter"), "countdown")

    def test_credentials_never_instant(self):
        self.assertIn(self.verdict("type my password is hunter2"), ("agent", "refuse"))


class Runtime(unittest.TestCase):
    def make(self):
        c = ctx()
        h = hd.Hyperdrive(c)
        done = []

        async def fake(a):
            done.append(a)
            return True, "OK"
        h.executor = fake
        return h, done, c

    def test_instant_run_is_timed_and_audited(self):
        h, done, c = self.make()
        r = asyncio.run(h.go("new tab then scroll down 2"))
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "instant")
        self.assertEqual([a["type"] for a in done], ["key", "scroll"])
        self.assertEqual(len(r["run"]["steps"]), 2)
        self.assertIsNotNone(r["run"]["ms"])
        self.assertTrue(any(a == "hyperdrive.instant" for a, _ in c["_log"]))
        self.assertEqual(h.snapshot()["stats"]["actions"], 2)

    def test_countdown_cancel_runs_nothing(self):
        h, done, _ = self.make()

        async def go():
            r = await h.go("type hello then press enter")
            self.assertEqual(r["mode"], "countdown")
            self.assertTrue(h.decide(r["pending"]["id"], now=False)["ok"])
            await asyncio.sleep(hd.COUNTDOWN_S + 0.4)
        asyncio.run(go())
        self.assertEqual(done, [])
        self.assertEqual(h.stats["cancelled"], 1)

    def test_countdown_now_runs(self):
        h, done, _ = self.make()

        async def go():
            r = await h.go("type hello then press enter")
            h.decide(r["pending"]["id"], now=True)
            await asyncio.sleep(0.5)
        asyncio.run(go())
        self.assertEqual([a["type"] for a in done], ["type", "key"])

    def test_agent_path_uses_the_supervised_engine_with_tier(self):
        class Eng:
            def __init__(self):
                self.settings, self.task, self.got = {"long_edge": 1280}, {"notes": []}, None

            def status(self):
                return "idle"

            async def submit_task(self, text, source="", **kw):
                self.got, self.kw = (text, source), kw
                return {"ok": True, "task_id": "t1", "adapter": "fake"}
        h, done, c = self.make()
        eng = Eng()
        c["state"]["computeruse"] = eng
        r = asyncio.run(h.go("reply to the last email politely", tier="fastest"))
        self.assertEqual(r["mode"], "agent")
        self.assertEqual(eng.got, ("reply to the last email politely", "hyperdrive"))
        self.assertEqual((eng.kw["long_edge"], eng.kw["settle"]), (hd.TIERS["fastest"]["long_edge"], hd.TIERS["fastest"]["settle"]))
        self.assertEqual(eng.settings["long_edge"], 1280)      # v10: the speed of one task no longer changes the settings of all others
        self.assertTrue(eng.task["notes"])
        self.assertEqual(done, [])


class FrontierLogic(unittest.TestCase):
    def test_relevance_rules(self):
        self.assertEqual(frontier.relevance("open-source computer use agent")[0]["section"], "HYPERDRIVE")
        self.assertIn("LOCAL AI", [r["section"] for r in frontier.relevance("Qwen GGUF quantized for ollama")])
        self.assertLessEqual(len(frontier.relevance("agent mcp gguf voice vision rag")), 2)

    def test_snapshot_marks_new_and_filters(self):
        tmp = Path(tempfile.mkdtemp()) / "frontier.json"
        f = frontier.Frontier({}, path=tmp)
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        later = []

        async def fetch(url, params=None):
            if "search" in url:
                return {"items": later + [{"full_name": "a/agentic", "html_url": "https://github.com/a/agentic", "description": "multi-agent swarm",
                                   "stargazers_count": 50, "created_at": now_iso, "topics": ["llm"]},
                                  {"full_name": "spam/uncensored-ai", "html_url": "x", "description": "", "stargazers_count": 999}]}
            if "releases" in url:
                return {"tag_name": "v1", "html_url": "https://github.com/x/r", "published_at": now_iso, "body": "## New\n* local inference"}
            return [{"id": "org/m-GGUF", "tags": ["gguf", "license:mit"], "pipeline_tag": "text-generation", "likes": 3},
                    {"id": "x/nsfw-model", "tags": []}]
        f.fetch = fetch
        s = asyncio.run(f.snapshot())
        names = [r["name"] for r in s["repos"]["items"]]
        self.assertEqual(names, ["a/agentic"])
        self.assertEqual([m["name"] for m in s["models"]["items"]], ["org/m-GGUF"])
        self.assertEqual(s["models"]["items"][0]["ollama"], "hf.co/org/m-GGUF")
        self.assertEqual((s["new_count"], [r["new"] for r in s["repos"]["items"]]), (0, [False]))       # v10.1: the first list is where "new" starts
        later.append({"full_name": "b/fresh", "html_url": "https://github.com/b/fresh", "description": "a new agent", "stargazers_count": 80, "created_at": now_iso})
        f.cache.clear()
        s = asyncio.run(f.snapshot())
        self.assertEqual((s["new_count"], [(r["name"], r["new"]) for r in s["repos"]["items"]]), (1, [("b/fresh", True), ("a/agentic", False)]))
        f.mark_seen([r["id"] for r in s["repos"]["items"]])
        f.cache.clear()
        s2 = asyncio.run(f.snapshot())
        self.assertFalse(s2["repos"]["items"][0]["new"])
        self.assertTrue(tmp.exists())

    def test_no_release_is_only_said_when_github_said_so(self):
        import httpx
        f = frontier.Frontier({}, path=Path(tempfile.mkdtemp()) / "f.json")
        f.cfg["watch"] = ["x/none", "x/slow", "x/ok"]
        out = {"x/none": httpx.HTTPStatusError("x", request=httpx.Request("GET", "http://a"), response=httpx.Response(404)), "x/slow": httpx.ReadTimeout("")}

        async def fetch(url, params=None):
            if "releases" in url:
                bad = next((e for k, e in out.items() if k in url), None)
                if bad:
                    raise bad
                return {"tag_name": "v1"}
            return {"items": []} if "search" in url else []
        f.fetch = fetch
        s = asyncio.run(f.snapshot())
        names = {r["repo"]: r["name"] for r in s["releases"]["items"]}
        self.assertEqual((names["x/none"], names["x/slow"], names["x/ok"]), ("no published release", "release unknown: no answer in time", "v1"))
        self.assertEqual(s["new_count"], 0)
        out["x/ok"] = out["x/none"] = out["x/slow"] = httpx.ConnectError("[Errno 11001] getaddrinfo failed")     # offline: the last list stays, with the reason
        f.cache["releases"]["ok_at"] = 1.0
        s = asyncio.run(f.snapshot())
        self.assertEqual({r["repo"]: r["name"] for r in s["releases"]["items"]}, names)
        self.assertEqual(s["releases"]["error"], "not reachable (no internet connection?)")

    def test_failed_source_keeps_last_list(self):
        f = frontier.Frontier({}, path=Path(tempfile.mkdtemp()) / "f.json")
        calls = {"n": 0}

        async def fetch(url, params=None):
            calls["n"] += 1
            if calls["n"] > 6:
                raise RuntimeError("offline")
            if "search" in url:
                return {"items": [{"full_name": "a/b", "html_url": "u", "stargazers_count": 1}]}
            if "releases" in url:
                return {"tag_name": "v1"}
            return []
        f.fetch = fetch
        f.cfg["watch"] = ["x/y"]
        asyncio.run(f.snapshot())
        f.cache["repos"]["ok_at"] = 1.0                 # expire
        s = asyncio.run(f.snapshot())
        self.assertEqual(len(s["repos"]["items"]), 1)
        self.assertIn("offline", s["repos"]["error"])

    def test_watch_validation(self):
        f = frontier.Frontier({}, path=Path(tempfile.mkdtemp()) / "f.json")
        self.assertFalse(f.set_watch(["not a repo"])["ok"])
        r = f.set_watch(["https://github.com/ollama/ollama", "bad", "x/y"])
        self.assertEqual(r["watch"], ["ollama/ollama", "x/y"])


class ArenaLogic(unittest.TestCase):
    def test_round_vote_and_scoreboard(self):
        a = arena.Arena({}, path=Path(tempfile.mkdtemp()) / "arena.json")

        async def fast(p):
            return "short answer"

        async def slow(p):
            await asyncio.sleep(0.05)
            return "a longer answer here"

        async def broken(p):
            raise RuntimeError("down")
        a.callers = {"fast": fast, "slow": slow, "broken": broken}
        r = asyncio.run(a.run("what is 2+2"))
        self.assertTrue(r["ok"])
        rnd = r["round"]
        self.assertEqual(rnd["fastest"], "fast")
        self.assertEqual(rnd["answers"][-1]["id"], "broken")
        self.assertFalse(a.vote(rnd["id"], "broken")["ok"])
        v = a.vote(rnd["id"], "slow")
        self.assertTrue(v["ok"])
        self.assertEqual(v["board"][0]["id"], "slow")
        a.vote(rnd["id"], "fast")                          # changing the pick moves the win
        b = {x["id"]: x for x in a.scoreboard()}
        self.assertEqual((b["fast"]["wins"], b["slow"]["wins"]), (1, 0))

    def test_prompt_limits(self):
        a = arena.Arena({}, path=Path(tempfile.mkdtemp()) / "a.json")
        a.callers = {}
        self.assertFalse(asyncio.run(a.run("hi"))["ok"])


class Wiring(unittest.TestCase):
    def test_registered_mounted_and_voice(self):
        main = read("main.py")
        for m in ("hyperdrive", "frontier", "arena"):
            self.assertIn(f'"{m}"', main)
        html = read("static/index.html")
        for m in ("hyperdrive-mount", "frontier-mount", "arena-mount", "/static/frontier.js", "/static/frontier.css"):
            self.assertIn(m, html)
        self.assertIn("i_hyperdrive, i_computeruse", read("intents.py"))

    def test_private_files_documented(self):
        self.assertIn('".update" / "frontier.json"', read("frontier.py"))
        self.assertIn('".update" / "arena.json"', read("arena.py"))

    def test_hyperdrive_reuses_the_computer_use_gate(self):
        src = read("hyperdrive.py")
        self.assertIn("core.check_action", src)
        self.assertIn("core.validate_action", src)
        self.assertIn('ctx["host_only"](request)', src)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from harness import IsolatedServer
        cls.srv = IsolatedServer().start(timeout=180)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def test_hyperdrive_state_and_refusal(self):
        self.assertIn(self.srv.get("/api/hyperdrive")["tier"], hd.TIERS)
        r = self.srv.post("/api/hyperdrive/go", {"text": "press ctrl+alt+delete"})   # refused: nothing runs
        self.assertFalse(r["ok"])

    def test_frontier_answers_even_offline(self):
        d = self.srv.get("/api/frontier", timeout=90)
        self.assertTrue(d["ok"])
        for k in ("repos", "releases", "models"):
            self.assertIn("items", d[k])

    def test_arena_lists_contenders(self):
        d = self.srv.get("/api/arena")
        self.assertTrue(any(c["id"] == "ollama" for c in d["contenders"]))


if __name__ == "__main__":
    unittest.main()
