"""v9.4: accuracy audit (no unmeasured claims), speed (shared TLS context, gzip, request
coalescing, Ollama-down back-off), CI workflow efficiency. Offline."""
import asyncio
import re
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Accuracy(unittest.TestCase):
    def test_no_unmeasured_claims_in_agent_lines(self):
        src = (ROOT / "local_brain.py").read_text(encoding="utf-8") + (ROOT / "insights.py").read_text(encoding="utf-8")
        for phrase in ("All eight Avengers active", "active and synchronized.", "Diagnostics green across the board", "All units reporting on schedule",
                       "perimeter clean, feeds current", "Picture remains stable", "All realms calm", "no news source configured",
                       "The perimeter is quiet"):
            self.assertNotIn(phrase, src, phrase)

    def test_jarvis_and_captain_lines_are_measured(self):
        from datetime import datetime, timedelta
        from local_brain import LocalBrain
        lb = LocalBrain()
        lb.state = {"team": {"a": SimpleNamespace(status="idle"), "b": SimpleNamespace(status="thinking"), "c": SimpleNamespace(status="idle")},
                    "agenda": SimpleNamespace(events=[SimpleNamespace(title="Board", start=datetime.now() + timedelta(hours=2), calendar="Outlook")], source="connected")}
        seen = {lb._jarvis("") for _ in range(30)}
        self.assertTrue(all(("3 agents on station, 1 working" in s) or ("CPU" in s) or ("warming up" in s) for s in seen), seen)
        self.assertIn("Next on the calendar: Board", lb._captain(""))
        lb.state = {}
        self.assertIn("No calendar is connected", lb._captain(""))


class Speed(unittest.TestCase):
    def test_httpx_clients_share_one_tls_context_and_still_verify(self):
        import ssl
        import httpx
        import nethttp
        nethttp.install()
        t = time.perf_counter()
        for _ in range(10):
            httpx.AsyncClient(timeout=1)
        self.assertLess(time.perf_counter() - t, 1.5)                   # was 2.5–4 s for ten clients
        ctx = nethttp.shared_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        httpx.AsyncClient(verify=False)                                  # explicit choices are left alone

    def test_gzip_and_fetch_coalescing_wired(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("app.add_middleware(GZipMiddleware", main)
        self.assertLess(main.index("nethttp.install()"), main.index("app = FastAPI("))
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertLess(app.index("window.fetch = function"), app.index("const $ = (s)"))

    def test_ollama_down_backoff(self):
        import llm_local
        l = llm_local.LocalLLM()
        l.base_url = "http://127.0.0.1:9/v1"                           # nothing listens on port 9
        asyncio.run(l.running())
        t = time.perf_counter()
        self.assertEqual(asyncio.run(l.running()), [])
        self.assertLess(time.perf_counter() - t, 0.1)                   # no second ~2 s wait


class Workflows(unittest.TestCase):
    def test_tests_workflow_skips_docs_and_cancels_superseded(self):
        y = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertIn('paths-ignore: ["docs/**", "**/*.md"]', y)
        self.assertIn("cancel-in-progress: true", y)
        self.assertRegex(y, r"timeout-minutes: \d+")


if __name__ == "__main__":
    unittest.main()
