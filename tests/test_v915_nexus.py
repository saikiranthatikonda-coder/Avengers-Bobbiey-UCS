"""v9.15 · COMMAND NEXUS, one design language (dashboard palette everywhere), offline-brain
context leak fix. Static and pure-logic tests only: nothing drives the mouse or keyboard."""
import re
import subprocess
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_brain import LocalBrain  # noqa: E402

# the dashboard's core design: style.css :root + JARVIS theme + status + agent identities (agents.py)
CORE = set("""#02060d #000206 #c8e6ff #6b94b4 #50fa7b #ffb86c #ff5555 #00d9ff #4dffff #ff7a00
#c084fc #818cf8 #0d3a5a #1f6fa8 #0b2540 #3b82f6 #ff6b00 #c74545 #a78bfa #22c55e #facc15
#e879f9 #2bd46f #f2c14e #1f8a4c #fff #ffffff #000 #000000""".split())
HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")
read = lambda p: (ROOT / p).read_text(encoding="utf-8")


class OfflineBrainContext(unittest.TestCase):
    CTX = ("[DASHBOARD FACTS — read now\n• Weather: 24°C\n]\n"
           "[LIVE TELEMETRY — measured now: CPU 8% · memory 83%. Use only these figures.]\n"
           "[COMMANDER CONTEXT — private profile supplied by the operator.]\nName: Someone\n"
           "[Projects] private detail\n[END COMMANDER CONTEXT]\n"
           "TEAM MEMORY (what other agents recently learned/did — use only if relevant):\n"
           "- [WIDOW · reply] headline\n\n")

    def test_question_survives_and_context_is_dropped(self):
        self.assertEqual(LocalBrain.user_text(self.CTX + "what can hyperdrive do"), "what can hyperdrive do")
        self.assertEqual(LocalBrain.user_text("plain question"), "plain question")
        self.assertEqual(LocalBrain.user_text("[LIVE TELEMETRY — x]\nhow hot is the cpu"), "how hot is the cpu")
        self.assertEqual(LocalBrain.user_text(self.CTX), "")

    def test_fallback_never_echoes_context_or_private_profile(self):
        lb = LocalBrain.__new__(LocalBrain)          # no sysmon/news needed for JARVIS's echo path
        lb.sysmon = None; lb.news = None; lb.state = {}
        reply = lb.for_agent("jarvis", self.CTX + "what can hyperdrive do")
        self.assertIn("No AI model is connected", reply)          # v9.20: says why, instead of quoting the question back
        for leak in ("LIVE TELEMETRY", "COMMANDER CONTEXT", "private detail", "DASHBOARD FACTS", "TEAM MEMORY"):
            self.assertNotIn(leak, reply)


class Nexus(unittest.TestCase):
    def test_wired_into_dashboard(self):
        html = read("static/index.html")
        self.assertIn('/static/nexus.js?v=', html)
        self.assertIn('/static/nexus.css?v=', html)
        self.assertIn('rel="icon"', html)                 # no more favicon 404

    def test_actions_use_the_gated_endpoints_only(self):
        js = read("static/nexus.js")
        for ep in ("/api/hyperdrive/go", "/api/ask", "/api/swarm/run", "/api/arena/run"):
            self.assertIn(ep, js)
        self.assertNotIn("/api/computeruse/act", js)      # never bypasses HYPERDRIVE's gate
        self.assertNotIn("Math.random", js)
        self.assertIn('goSection("hyperdrive-mount")', js)  # a countdown shows the CANCEL button

    def test_agent_colours_match_agents_py(self):
        js = read("static/nexus.js")
        src = read("agents.py")
        pairs = re.findall(r'\(\s*"(\w+)",\s*"[^"]+",\s*"[^"]+",\s*"(#[0-9a-fA-F]{6})"', src)
        self.assertEqual(len(pairs), 10)                   # all ten agents found
        for aid, col in pairs:
            self.assertIn(f'["{aid}", ', js)
            self.assertRegex(js, rf'\["{aid}", "[^"]+", "{col}"\]')

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_fuzzy_ranking(self):
        js = read("static/nexus.js")
        fn = re.search(r"function score[\s\S]*?\r?\n  }\r?\n", js).group(0)
        prog = fn + """
const r = (q, t) => score(q, t);
console.log(JSON.stringify([r('truth','truth engine · live data accuracy'), r('truth','audio link · talk to the dashboard · bluetooth'),
  r('frontr','frontier'), r('osint','osint theatre'), r('zzz','frontier')]));"""
        out = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=30).stdout
        a, b, c, d, e = __import__("json").loads(out)
        self.assertEqual(a, 100); self.assertEqual(d, 100)
        self.assertEqual(b, 0); self.assertEqual(e, 0)
        self.assertGreater(c, 24)


class OneDesignLanguage(unittest.TestCase):
    def test_new_sections_use_dashboard_tokens(self):
        for f in ("static/nexus.css", "static/frontier.css", "static/orchestra.css"):
            off = {h.lower() for h in HEX.findall(read(f))} - CORE
            self.assertEqual(off, set(), f)

    def test_website_palette_is_the_dashboard_palette(self):
        html = read("docs/index.html")
        root = re.search(r":root\{(.*?)\}", html, re.S).group(1)
        for tok, val in (("--bg", "#02060d"), ("--ink", "#c8e6ff"), ("--dim", "#6b94b4"), ("--cy", "#00d9ff"),
                         ("--vio", "#818cf8"), ("--gold", "#ffb86c"), ("--grn", "#50fa7b"), ("--red", "#ff5555"),
                         ("--stark", "#ff7a00")):
            self.assertRegex(root, rf"{tok}:\s*{val}\b")
        self.assertIn("'Orbitron'", root); self.assertIn("'Rajdhani'", root); self.assertIn("'Share Tech Mono'", root)
        for drift in ("#8b7cf8", "#6ee7ff", "#7ff7ff", "#ffb35c", "#39ff9f", "#ff4d8d", "#ffd23f", "#04060c"):
            self.assertNotIn(drift, html.lower())

    def test_banner_wordmark_uses_dashboard_title_gradient(self):
        svg = read("docs/assets/readme/banner.svg")
        self.assertRegex(svg, r'stop-color="#c084fc"/><stop offset="\.3" stop-color="#818cf8"/><stop offset="\.65" stop-color="#00d9ff"/><stop offset="1" stop-color="#4dffff"/>')


if __name__ == "__main__":
    unittest.main()
