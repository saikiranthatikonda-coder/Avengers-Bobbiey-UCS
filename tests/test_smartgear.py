"""SMART DEVICES (smartgear.py, static/smartgear.js): the catalogue tells the truth, Bluetooth packets are read as the standard says, and a lost signal is said."""
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402

import healthlink as hl  # noqa: E402
import rights  # noqa: E402
import smartgear as sg  # noqa: E402

JS = ROOT / "static" / "smartgear.js"
NODE = shutil.which("node")


def run(c):
    return asyncio.run(c)


class Catalogue(unittest.TestCase):
    def test_every_entry_is_complete(self):
        self.assertEqual(len(sg.BY), len(sg.CATALOG), "a key is there twice")
        js = JS.read_text(encoding="utf-8")
        acts = set(re.findall(r"(\w+): \"", js[js.index("const DO = {"):js.index("const PLACES")]))
        for g in sg.CATALOG:
            with self.subTest(g["key"]):
                self.assertIn(g["way"], sg.WAYS)
                self.assertIn(g["family"], sg.FAMILIES)
                self.assertTrue(g["steps"] and all(g["steps"]))
                self.assertTrue(not g["src"] or g["src"].startswith("https://"))
                self.assertTrue(set(filter(None, g["do"].split(","))) <= acts, g["do"])
                for word, act in (("CONNECT AN IPHONE", "iphone"), ("CONNECT AN ANDROID", "android"), ("CONNECT BY BLUETOOTH", "bluetooth")):
                    if word in " ".join(g["steps"]):
                        self.assertIn(act, g["do"], "a button the steps name is there")
                if g["way"] == "no":
                    self.assertTrue(g["why"], "what cannot be connected says why")
                    self.assertFalse(g["gives"])
                else:
                    self.assertTrue(g["gives"] and g["do"], "what connects says what comes and has a button")
                if g["way"] == "phone":
                    self.assertTrue(g["late"], "delayed data says so")
                text = " ".join([g["name"], g["gives"], g["why"], g["late"], *g["steps"]])
                for bad in ("(s)", "!", "\u2014"):
                    self.assertNotIn(bad, text)
        self.assertEqual({g["family"] for g in sg.CATALOG}, set(sg.FAMILIES))
        self.assertEqual({g["way"] for g in sg.CATALOG}, set(sg.WAYS))

    def test_the_hard_truths(self):
        self.assertEqual(sg.BY["raybandisplay"]["way"], "no")
        self.assertIn("whole internet", sg.BY["raybandisplay"]["why"])
        self.assertEqual((sg.BY["rayban"]["way"], sg.BY["tag"]["way"], sg.BY["carplay"]["way"]), ("no", "no", "no"))
        self.assertIn("forbid giving its data to AI", sg.BY["oura"]["why"])
        self.assertEqual(sg.BY["ultrahuman"]["way"], "key")

    def test_search(self):
        for q, key in (("oura", "oura"), ("my Galaxy Watch", "galaxywatch"), ("ray-ban display", "raybandisplay"), ("airpods", "earbuds"), ("omron", "bp"), ("tesla model 3", "tesla"), ("polar h10", "strap"), ("vision pro", "visionpro"), ("quest 3", "quest"), ("whoop", "whoop"), ("tata", "othercar")):
            self.assertEqual(sg.search(q)[0]["key"], key, q)
        self.assertEqual(sg.search("zzz"), [])
        self.assertEqual(sg.search(""), [])
        self.assertIsNone(sg.one("bread"))
        self.assertIsNone(sg.one("os"))                                  # a beginning is no name


class Sentences(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = hl.Health(Path(self.tmp.name))
        self.st = {"healthlink": self.h, "rbac": {"role": "commander"}}

    def tearDown(self):
        self.h.close()
        self.tmp.cleanup()

    def say(self, t):
        r = run(sg.intent(self.st, t, t.lower()))
        return r and r["say"]

    def test_readings(self):
        self.assertIn("I have no heart rate reading", self.say("What's my heart rate?"))
        self.assertEqual(self.h.rows(), 0)
        self.h.set["keep"] = True
        now = time.time()
        self.h.add([hl.sample("heart_rate", 61, "bpm", now - 600), hl.sample("bp_sys", 118, "mmHg", now - 9000), hl.sample("bp_dia", 76, "mmHg", now - 9000)], "garmin")
        self.assertEqual(self.say("Jarvis, what is my pulse right now?"), "Your last heart rate is 61 beats per minute, measured 10 minutes ago, from Garmin.")
        self.assertIn("118 over 76", self.say("what's my blood pressure?"))
        self.h.feed("Strap", "live", [hl.sample("heart_rate", 77, "bpm", now)])
        self.assertIn("77 beats per minute right now, from Strap", self.say("my heart rate"))
        r = run(sg.intent(self.st, "what's my heart rate", "what's my heart rate"))
        self.assertEqual(r["private"], "own", "the engine sends it only to who may hear it (rights.py)")
        self.assertNotIn("do", r)
        self.assertNotIn("run", r)

    def test_the_sentence_names_the_source_of_its_figure(self):
        self.h.set["keep"] = True
        now = datetime.combine(date.today(), datetime.min.time()).timestamp() + 13 * 3600
        self.h.now = lambda: now
        day = now - 13 * 3600
        self.h.add([hl.sample("steps", 9000, "count", now - i * 86400 - 60, day - i * 86400) for i in range(4)], "iphone")
        self.h.add([hl.sample("steps", 4000, "count", now, day)], "garmin")
        self.assertEqual(self.say("how many steps today"), "9,000 steps today, as iPhone reported just now.")
        self.h.delete("iphone")
        self.h.add([hl.sample("steps", 9000, "count", now - i * 86400 - 60, day - i * 86400) for i in range(1, 5)], "iphone")
        self.assertEqual(self.say("how many steps today"), "4,000 steps today, as Garmin reported just now.")

    def test_nobody_else_hears_a_figure(self):
        self.h.set["keep"] = True
        self.h.add([hl.sample("heart_rate", 61, "bpm", time.time())], "garmin")
        self.assertIn("61", self.say("my heart rate"))
        self.st["rbac"]["role"] = "observer"
        self.assertNotIn("61", self.say("my heart rate"))
        self.st["rbac"]["role"] = "commander"
        t = rights.ORIGIN.set(("p1", "Phone", False))                      # a phone that may only see and ask
        try:
            self.h.set["agents"]["garmin"] = True
            self.assertNotIn("61", self.say("my heart rate"))
            self.assertNotIn("61", json.dumps(run(sg.read(self.st, "my heart rate", True))))
        finally:
            rights.ORIGIN.reset(t)
        self.assertIn("61", json.dumps(run(sg.read(self.st, "my heart rate", True))))

    def test_can_i_connect(self):
        self.assertIn("through your phone", self.say("Can I connect my Oura ring?"))
        self.assertIn("No, not directly", self.say("does bucs work with Ray-Ban Meta?"))
        self.assertIn("one key", self.say("how do I connect my Ultrahuman ring to BUCS?"))

    def test_other_questions_go_to_the_agents(self):
        for t in ("what is a normal heart rate?", "why is my heart rate so high?", "what's my heart rate zone for running", "can I connect my phone", "can you connect the dots for me", "how do I connect my printer to a proxy server in Linux", "what is the pulse of the nation",
                  "how many steps to make bread", "write a poem about my heart rate", "how did I sleep through the alarm", "can I use my card in Japan", "what's my weight in the project"):
            self.assertIsNone(self.say(t), t)


class Agents(unittest.TestCase):
    def test_what_the_reader_tells(self):
        with tempfile.TemporaryDirectory() as d:
            h = hl.Health(Path(d))
            st = {"healthlink": h, "glance": sg.Glance(Path(d) / "g.json")}
            h.set["keep"] = True
            h.add([hl.sample("heart_rate", 61, "bpm", time.time())], "garmin")
            h.feed("Asha's strap", "live", [hl.sample("heart_rate", 66, "bpm", time.time())])
            r = run(sg.read(st, "how is my heart rate?", True))
            self.assertNotIn("readings", r)
            self.assertIn("has not allowed", r["readings_note"])
            self.assertNotIn("Asha", json.dumps(r))
            h.set["agents"]["garmin"] = True
            self.assertIn("61 bpm", json.dumps(run(sg.read(st, "how is my heart rate?", True)), ensure_ascii=False))
            self.assertNotIn("61", json.dumps(run(sg.read(st, "which devices are connected?", True))))
            r = run(sg.read(st, "how is my heart rate?", False))
            self.assertNotIn("devices", r)
            self.assertNotIn("readings", r)
            h.close()


class Page(unittest.TestCase):
    def ask(self, commander=True, ip="127.0.0.1", path="/api/smartgear"):
        with tempfile.TemporaryDirectory() as d:
            h = hl.Health(Path(d))
            h.set["keep"] = True
            h.feed("Strap", "live", [hl.sample("heart_rate", 66, "bpm", time.time())], 80)
            h.new_address("My phone", "iphone")
            app, st = FastAPI(), {"healthlink": h, "glance": sg.Glance(Path(d) / "g.json")}
            host = lambda r: r.client.host == "127.0.0.1"
            home = types.SimpleNamespace(states={"sensor.a_heart_rate": {"s": "70", "a": {"unit_of_measurement": "bpm"}, "t": 1}}, name=lambda e: e)

            async def audit(*a):
                pass
            app.include_router(sg.build_router({"state": st, "audit": audit, "commander": lambda: commander, "host_only": host, "hands": host, "home": lambda: home}))

            async def go():
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 5)), base_url="http://127.0.0.1") as c:
                    return await c.get(path)
            r = run(go())
            h.close()
            return r

    def test_cards(self):
        d = self.ask().json()
        by = {c["kind"]: c for c in d["cards"]}
        self.assertEqual(set(by), {"bluetooth", "inbox", "home"})
        b = by["bluetooth"]
        self.assertEqual((b["state"], b["battery"], b["values"][0]["text"], b["values"][0]["ago"]), ("live", 80, "66", "just now"))
        self.assertEqual((by["inbox"]["state"], by["inbox"]["says"], by["inbox"]["values"]), ("waiting", "nothing has arrived yet", []))
        self.assertNotIn("hash", json.dumps(d))

    def test_private(self):
        for kw in ({"commander": False}, {"ip": "100.64.0.8"}):
            r = self.ask(**kw)
            self.assertEqual(r.status_code, 403)
            self.assertNotIn("Strap", r.text)
        self.assertEqual(self.ask(ip="100.64.0.8", path="/api/smartgear/home").status_code, 403)
        self.assertEqual(self.ask(path="/api/smartgear/home").json()["items"][0]["type"], "heart_rate")


@unittest.skipUnless(NODE, "needs Node")
class Bluetooth(unittest.TestCase):
    def js(self, code):
        r = subprocess.run([NODE, "-e", f"const g=require({json.dumps(str(JS))});const d=a=>new DataView(new Uint8Array(a).buffer);" + code], capture_output=True, text=True, timeout=30, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_packets(self):
        """Bytes put together by hand after the GATT Specification Supplement; the exponents of IEEE 11073 are signed."""
        got = self.js("""const s=(c,a)=>g.READ[c](d(a)).samples.map(x=>[x.type,x.value,x.unit,x.t?new Date(x.t*1000).getFullYear():0]);
          const out=[s(0x2a37,[0,72]),s(0x2a37,[1,44,1]),s(0x2a37,[0x16,72,0,4]),s(0x2a37,[0x04,72]),s(0x2a37,[0,0]),
          s(0x2a5f,[0,98,0,61,0]),s(0x2a5f,[0,0xff,7,0xff,7]),s(0x2a5e,[1,98,0,61,0,0xea,7,12,20,8,30,0]),
          s(0x2a1c,[0,0x6e,1,0,0xff]),s(0x2a1c,[1,0xda,3,0,0xff]),s(0x2a1c,[0,0xff,0xff,0x7f,0]),
          s(0x2a9d,[0,0xb0,0x36]),s(0x2a9d,[1,0x28,0x3c]),s(0x2a9d,[0,0xff,0xff]),s(0x2a9c,[0,0,0xd7,0]),
          s(0x2a35,[0x06,120,0,80,0,93,0,0xea,7,12,20,8,30,0,66,0]),s(0x2a35,[0,0xff,7,0xff,7,0xff,7]),
          s(0x2a18,[2,1,0,0xea,7,12,20,8,30,0,120,0xb0,0x11]),s(0x2a18,[6,1,0,0xea,7,12,20,8,30,0,55,0xc0,0x11])];console.log(JSON.stringify(out))""")
        self.assertEqual(got, [[["heart_rate", 72, "bpm", 0]], [["heart_rate", 300, "bpm", 0]], [["heart_rate", 72, "bpm", 0]], [], [],
                               [["spo2", 98, "%", 0], ["heart_rate", 61, "bpm", 0]], [], [["spo2", 98, "%", 2026], ["heart_rate", 61, "bpm", 2026]],
                               [["body_temperature", 36.6, "°C", 0]], [["body_temperature", 98.6, "°F", 0]], [],
                               [["weight", 70, "kg", 0]], [["weight", 154, "lb", 0]], [], [["body_fat", 21.5, "%", 0]],
                               [["bp_sys", 120, "mmHg", 2026], ["bp_dia", 80, "mmHg", 2026], ["heart_rate", 66, "bpm", 2026]], [],
                               [["glucose", 120, "mg/dL", 2026]], [["glucose", 5.5, "mmol/L", 2026]]])

    def test_a_control_solution_is_no_reading_of_a_person(self):
        got = self.js("""const s=a=>g.READ[0x2a18](d(a)).samples.length;console.log(JSON.stringify([0x11,0x1a,0xa1,0x4a].map(x=>s([2,1,0,0xea,7,12,20,8,30,0,120,0xb0,x]))))""")
        self.assertEqual(got, [1, 0, 0, 0])

    def test_a_stored_reading_never_gets_the_time_of_now(self):
        """A meter hands out all it has stored: what is too old or has no usable time is left out and named, not dated today."""
        got = self.js(self.LINK + """(async()=>{const at=(y,mo,da)=>[2,1,0,y&255,y>>8,mo,da,8,30,0,120,0xb0,0x11];clock=new Date(2026,11,30,12).getTime();
          const sent=[],dev=mk({0x1808:[0x2a18,0x2a52],0x181d:[0x2a9d]});const l=new g.Link(dev,()=>{},(x,s)=>sent.push(...s.map(y=>[y.type,Math.round((clock/1000-y.t)/86400)])));
          Ch.prototype.writeValue=async()=>{};await l.open();const c=dev.chars[0x2a18];c.say(at(2026,12,29));c.say(at(2026,3,1));c.say(at(2027,6,1));c.say(at(0,0,0));const note=l.note;
          dev.chars[0x2a9d].say([2,0xb0,0x36,0xda,7,1,1,0,0,0]);dev.chars[0x2a9d].say([2,0xb0,0x36,0xea,7,3,1,8,0,0]);
          console.log(JSON.stringify({sent,note,last:l.note}))})()""")
        self.assertEqual(got["sent"], [["glucose", 1], ["weight", 0]], "a scale whose clock was never set was stepped on now; a dated reading of March was not")
        self.assertIn("left out", got["note"])
        self.assertIn("left out", got["last"])

    def test_every_unit_of_the_page_is_known_to_the_store(self):
        units = self.js("""const u=new Set();for(const [c,a] of [[0x2a37,[0,72]],[0x2a5f,[0,98,0,61,0]],[0x2a1c,[0,0x6e,1,0,0xff]],[0x2a1c,[1,0xda,3,0,0xff]],[0x2a9d,[0,0xb0,0x36]],[0x2a9d,[1,0x28,0x3c]],[0x2a9c,[0,0,0xd7,0]],[0x2a35,[0,120,0,80,0,93,0]],[0x2a35,[1,16,0,11,0,12,0]],[0x2a18,[2,1,0,0xea,7,12,20,8,30,0,120,0xb0,0x11]],[0x2a18,[6,1,0,0xea,7,12,20,8,30,0,55,0xc0,0x11]]])for(const s of g.READ[c](d(a)).samples)u.add(JSON.stringify([s.type,s.value,s.unit]));console.log(JSON.stringify([...u].map(x=>JSON.parse(x))))""")
        self.assertEqual(len(units), 14)
        for kind, v, u in units:
            hl.convert(kind, v, u)

    LINK = """
      let clock=1e12,due=[];Date.now=()=>clock;global.setTimeout=(f,ms)=>{const o={f,at:clock+ms};due.push(o);return o};global.clearTimeout=o=>{due=due.filter(x=>x!==o)};global.setInterval=(f,ms)=>{const o={f,at:clock+ms,ms};due.push(o);return o};global.clearInterval=global.clearTimeout;
      const settle=()=>new Promise(r=>setImmediate(()=>setImmediate(()=>setImmediate(r))));
      const go=async s=>{const end=clock+s*1000;for(;;){const n=due.filter(x=>x.at<=end).sort((a,b)=>a.at-b.at)[0];if(!n)break;clock=n.at;if(n.ms)n.at+=n.ms;else due=due.filter(x=>x!==n);n.f();await settle();}clock=end;};
      class Ch extends EventTarget{async startNotifications(){return this}async readValue(){return d([77])}say(a){const e=new Event("characteristicvaluechanged");Object.defineProperty(e,"target",{value:{value:d(a)}});this.dispatchEvent(e)}}
      const mk=(serves)=>{const dev=new EventTarget();Object.assign(dev,{id:"1",name:"Strap",up:true,opened:0,chars:{}});dev.gatt={async connect(){dev.opened++;if(!dev.up)throw Object.assign(new Error("x"),{name:"NetworkError"});return{async getPrimaryService(s){if(s!==0x180f&&!serves[s])throw new Error("none");return{async getCharacteristic(c){if(s!==0x180f&&!serves[s].includes(c))throw new Error("none");return dev.chars[c]=dev.chars[c]||new Ch()}}}}},disconnect(){}};dev.drop=()=>dev.dispatchEvent(new Event("gattserverdisconnected"));return dev};
    """

    def test_signal_lost_and_back(self):
        got = self.js(self.LINK + """(async()=>{const seen=[],sent=[],dev=mk({0x180d:[0x2a37]}),l=new g.Link(dev,x=>{if(seen[seen.length-1]!==x.state)seen.push(x.state)},(x,s)=>sent.push(...s.map(y=>y.value)));
          await l.open();dev.chars[0x2a37].say([0,72]);const live=[l.state,l.battery,l.values.heart_rate.v];
          await go(14);const silent=l.state;dev.chars[0x2a37].say([0,73]);const again=l.state;
          dev.up=false;dev.drop();const lost=l.state;await go(20);const tries=dev.opened;dev.up=true;await go(16);const back=l.state;
          dev.up=false;dev.drop();await go(400);const end=l.state,n=dev.opened;await go(600);
          console.log(JSON.stringify({live,silent,again,lost,tries,back,end,quiet:dev.opened===n,sent,seen}))})()""")
        self.assertEqual((got["live"], got["silent"], got["again"], got["lost"], got["back"], got["end"]), (["live", 77, 72], "silent", "live", "lost", "live", "off"))
        self.assertEqual(got["tries"], 5)                                 # the first, then after 1, 2, 4 and 8 s
        self.assertTrue(got["quiet"], "after five minutes it stops trying")
        self.assertEqual(got["sent"], [72, 73])

    def test_a_scale_that_goes_to_sleep_is_not_lost(self):
        got = self.js(self.LINK + """(async()=>{const dev=mk({0x181d:[0x2a9d]}),l=new g.Link(dev,()=>{},()=>{});await l.open();dev.chars[0x2a9d].say([0,0xb0,0x36]);dev.up=false;dev.drop();const a=l.state;l.close();const b=l.state,n=dev.opened;await go(60);console.log(JSON.stringify([a,b,dev.opened===n,l.values.weight.v]))})()""")
        self.assertEqual(got, ["asleep", "off", True, 70])

    def test_a_device_without_these_services_says_so(self):
        self.assertEqual(self.js(self.LINK + """(async()=>{const l=new g.Link(mk({}),()=>{},()=>{});await l.open();console.log(JSON.stringify([l.state]))})()"""), ["nothing"])

    def test_text_for_halo_stays_text(self):
        got = self.js("""console.log(JSON.stringify(g.haloLua('Meet "Ravi") os.exit() \\\\ now\\n frame.file.remove() ' + 'x'.repeat(40))))""")
        for l in got[2:]:
            self.assertRegex(l, r'^frame\.display\.text\("(?:[^"\\]|\\.){1,26}",\d+,\d+\)$')
        self.assertLessEqual(len(got), 9)


@unittest.skipUnless(NODE, "needs Node")
class Tiles(unittest.TestCase):
    def test_a_tile_names_the_source_of_its_own_number(self):
        code = f"const g=require({json.dumps(str(JS))});" + """const s=(a,b,how,today)=>g.whence({how,today,last:{source:a},from:b&&{source:b}});
          console.log(JSON.stringify([s("Garmin","iPhone","mean",null),s("Garmin","Garmin","mean",null),s("Garmin","iPhone","sum",{v:1}),s("Garmin","iPhone","sum",{v:1,source:"iPhone"}),s("iPhone","iPhone","sum",{v:1,source:"Garmin"}),s("Garmin","iPhone","sum",null),g.whence({how:"mean",last:null,from:{source:"iPhone"}})]))"""
        r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(json.loads(r.stdout), ["Garmin, the days from iPhone", "Garmin", "iPhone", "iPhone", "Garmin, the days from iPhone", "Garmin, the days from iPhone", "iPhone"])


class Files(unittest.TestCase):
    def test_page_rules(self):
        js, css = JS.read_text(encoding="utf-8"), (ROOT / "static" / "smartgear.css").read_text(encoding="utf-8")
        self.assertNotIn("Math.random", js)
        self.assertNotIn("\u2014", js + css)
        self.assertNotRegex(css, r":hover[^{]*\{[^}]*(?:transform|translate|scale)")
        self.assertNotIn("position: fixed", css)
        self.assertNotRegex(js, r"\(s\)[\"'` .,<]")


if __name__ == "__main__":
    unittest.main()
