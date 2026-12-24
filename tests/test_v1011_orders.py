"""v10.1.1 · an order that fails says so: no button stays locked, nothing fails in silence, and nothing claims a success it did not have."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def js(name: str) -> str:
    return (ROOT / "static" / name).read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("node"), "needs node")
class TheWayOfAnOrder(unittest.TestCase):
    """The real wrapper from app.js, with a made-up server underneath."""

    def run_js(self, body: str):
        app = js("app.js")
        wrapper = app[app.index("(() => {\n  const nativeFetch"):app.index("const $ = (s) =>")]
        helper = app[app.index("async function bucsOrder("):app.index("// the event stream's line about an order")]
        prog = """
          let now=5000;Object.defineProperty(globalThis,"performance",{value:{now:()=>now}});
          const real=globalThis.setTimeout;globalThis.setTimeout=(f,ms)=>real(f,Math.min(ms,5));
          const on={};globalThis.window=globalThis;globalThis.addEventListener=(k,f)=>{(on[k]=on[k]||[]).push(f)};
          globalThis.location={origin:"http://127.0.0.1:8765"};const notes=[];let shows="";
          globalThis.orderNote=(n,w)=>notes.push([n,w]);globalThis.document={getElementById:()=>null};
          const home={getClientRects:()=>[1],get textContent(){return shows}};
          const button=t=>{const b={textContent:t,isConnected:true,getAttribute:()=>null,matches:()=>false,closest:s=>s.startsWith("button")?b:home};return b};
          const press=(t,at)=>{if(at)now+=at;for(const f of on.click)f({target:button(t)})};
          let server=async()=>{throw new TypeError("Failed to fetch")};const asked=[];
          globalThis.fetch=(u,o)=>{asked.push([(o&&o.method)||"GET",u]);return server(u,o)};
          const answer=(d,status=200)=>async()=>new Response(JSON.stringify(d),{status,headers:{"content-type":"application/json"}});
          const wait=()=>new Promise(r=>real(r,40));
        """ + wrapper + helper + "(async()=>{" + body + "})().then(x=>process.stdout.write(JSON.stringify(x)),e=>{console.error(e);process.exit(1)});"
        r = subprocess.run(["node", "-e", prog], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-900:])
        return json.loads(r.stdout)

    def test_no_answer_comes_back_as_a_refusal(self):
        r, status, helped, get = self.run_js("""
          const r=await fetch("/api/brief/now",{method:"POST"});let get="";try{await fetch("/api/status")}catch(e){get=e.message}
          return [await r.json(),r.status,await bucsOrder("/api/earth/key",{},"DELETE"),get]""")
        self.assertEqual((r["ok"], r["lost"], status), (False, True, 503))
        self.assertIn("did not answer", r["error"]); self.assertIn("may not have been done", r["error"])
        self.assertFalse(helped["ok"])
        self.assertEqual(get, "Failed to fetch")                           # reading keeps its own ways of coping

    def test_an_abort_stays_an_abort(self):
        self.assertEqual(self.run_js("""server=async()=>{throw new DOMException("stop","AbortError")};
          try{await fetch("/api/ask",{method:"POST"});return "answered"}catch(e){return e.name}"""), "AbortError")

    def test_other_addresses_are_left_alone(self):
        self.assertEqual(self.run_js("""try{await fetch("https://example.org/x",{method:"POST"});return "answered"}catch(e){return e.message}"""), "Failed to fetch")

    def test_the_page_says_what_the_section_does_not(self):
        silent, spoken, refused, fine = self.run_js("""
          const go=async(t,s)=>{notes.length=0;press(t,9000);if(s)server=s;await fetch("/api/swarm/run",{method:"POST"});await wait();return [...notes]};
          const a=await go("BRIEF ME NOW");shows="Sorry: BUCS did not answer, so this may not have been done.";const b=await go("BRIEF ME NOW");shows="";
          const c=await go("  MINT ",answer({ok:false,error:"commander only"}));const d=await go("MINT",answer({ok:true}));return [a,b,c,d]""")
        self.assertEqual(silent[0][0], "BRIEF ME NOW"); self.assertIn("did not answer", silent[0][1])
        self.assertEqual(spoken, [])                                       # the section said it itself: not twice
        self.assertEqual(refused, [["MINT", "commander only"]])             # refused with status 200 counts too
        self.assertEqual(fine, [])

    def test_only_what_somebody_pressed(self):
        late, own, form = self.run_js("""
          press("SHOW",9000);now+=4000;await fetch("/api/forge/parse",{method:"POST"});await wait();const a=[...notes];
          for(const u of ["dashboard/screen","eyes/camera","dictate/hold","presence"]){press("SHOW",9000);await fetch("/api/"+u,{method:"POST"})}await wait();const b=[...notes];
          press("SAVE",9000);server=answer({detail:[{msg:"field required"}]},422);await fetch("/api/zones",{method:"POST"});await wait();return [a,b,notes]""")
        self.assertEqual((late, own), ([], []))
        self.assertEqual(form, [["SAVE", "field required"]])

    def test_the_answer_is_still_whole_for_the_caller(self):
        self.assertEqual(self.run_js("""server=answer({ok:false,error:"no"});press("X");const r=await fetch("/api/notes",{method:"POST"});await wait();return await r.json()"""),
                         {"ok": False, "error": "no"})


class NothingClaimsWhatDidNotHappen(unittest.TestCase):
    def after(self, src: str, start: str, claim: str) -> str:
        i = src.index(start); return src[i:src.index(claim, i)]

    def test_stop_and_cancel(self):
        f, core = js("frontier.js"), js("core.js")
        self.assertIn("return unheard(", self.after(f, "async function stop()", '"STOPPED"'))
        self.assertIn('unheard(a === "cancel" ? "NOT CANCELLED"', self.after(f, 'if ((a === "cancel"', '"CANCELLED")'))
        self.assertIn("r.ok === false", self.after(core, '$("#core-stop")', '"Stopped."'))
        src = (ROOT / "computeruse.py").read_text(encoding="utf-8")
        self.assertIn("mouse into any screen corner", src)                 # the way out that the page names exists

    def test_a_key_or_profile_that_is_still_there(self):
        self.assertIn("r.ok === false", self.after(js("earth3d.js"), "async function forgetKey()", '"key removed from this PC"'))
        self.assertIn("r.ok === false", self.after(js("app.js"), '"/api/memory/profile/clear"', '"profile cleared"'))

    def test_a_refusal_empties_no_card(self):
        app = js("app.js")
        self.assertIn("d.ok === false) return", self.after(app, "async function prodAction(", "renderProd(d)"))
        self.assertIn("d.ok === false", app[app.index("function renderHeal(d)"):][:120])

    def test_no_order_is_followed_by_a_success_nobody_checked(self):
        """`await fetch(…POST…)` with its answer thrown away, and a success line right behind it."""
        for p in sorted((ROOT / "static").glob("*.js")):
            t = p.read_text(encoding="utf-8")
            for m in re.finditer(r"(?:^|[;{]) *await fetch\([^;]*?method: *\"(?:POST|PUT|DELETE)\"[^;]*;", t, re.M | re.S):
                nxt = t[m.end():m.end() + 170]
                self.assertNotRegex(nxt.split("catch")[0], r'"ok"\)|</span> (?!not )[a-z]', f"{p.name}:{t.count(chr(10), 0, m.start()) + 1}")


class Spoken(unittest.IsolatedAsyncioTestCase):
    async def test_spoken_only_when_it_can_be_heard(self):
        import tts
        with mock.patch.object(tts.TTSPlayer, "_load_pref"):                # never the operator's own sound settings
            v = tts.TTSPlayer()
        route = next(n for n in ast.parse((ROOT / "main.py").read_text(encoding="utf-8")).body if getattr(n, "name", "") == "speak")
        route.decorator_list = []; space = {"state": {"tts": v}}
        exec(compile(ast.Module([route], []), "main.py", "exec"), space)      # this one route, without starting BUCS
        speak = space["speak"]
        said = []

        async def say(text, **k):
            said.append(text)
        v.say, v.enabled, v.muted, v.volume = say, True, False, 80
        self.assertEqual(await speak({"text": "hello"}), {"spoken": True})
        for name, value, word in (("muted", True, "muted"), ("volume", 0, "volume"), ("enabled", False, "no voice")):
            old = getattr(v, name); setattr(v, name, value)
            r = await speak({"text": "hello"}); setattr(v, name, old)
            self.assertFalse(r["spoken"]); self.assertIn(word, r["error"])
        self.assertEqual(said, ["hello"])


class NobodysAddress(unittest.TestCase):
    """BUCS ships to customers: no person's address in the program, and their commits are theirs."""

    def test_no_personal_address_in_the_program(self):
        ok = re.compile(rb"@(example\.(com|org|net)|[\w.-]*\.example|stark\.com|localhost|\d)", re.I)      # examples and package versions
        found = []
        for p in [*ROOT.glob("*.py"), *(ROOT / "static").glob("*.js"), *(ROOT / "static").glob("*.html")]:
            for m in re.finditer(rb"[\w.%+-]{2,}@[A-Za-z0-9-]+\.[A-Za-z]{2,}", p.read_bytes()):
                if not ok.search(m.group()):
                    found.append(p.name)
        self.assertEqual(sorted(set(found)), [])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_a_commit_belongs_to_whoever_owns_the_checkout(self):
        import devagent
        with tempfile.TemporaryDirectory() as d, mock.patch.object(devagent, "ROOT", d), \
                mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}):
            git = lambda *a: subprocess.run(["git", *a], cwd=d, capture_output=True, check=True, timeout=30)
            git("init", "-q"); (Path(d) / "a.txt").write_text("a"); git("add", ".")
            self.assertEqual(devagent._author(), ["-c", "user.name=BUCS", "-c", "user.email=bucs@localhost"])      # nobody known yet
            git("-c", "user.name=Asha", "-c", "user.email=asha@example.com", "commit", "-qm", "first")
            self.assertEqual(devagent._author(), ["-c", "user.name=Asha", "-c", "user.email=asha@example.com"])
            git("config", "user.email", "YOUR_EMAIL")                        # a pasted command nobody filled in is no identity
            self.assertEqual(devagent._author(), ["-c", "user.name=Asha", "-c", "user.email=asha@example.com"])
            git("config", "user.email", "me@example.com")
            self.assertEqual(devagent._author(), [])                          # set in git: git uses it by itself


if __name__ == "__main__":
    unittest.main()
