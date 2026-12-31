"""v11 · the six new sections under the hand: nothing typed is lost, no button stays dead, nothing waits in silence, and no agent answers a question that was asked of the person.

The sections run unchanged in Node, in the small page of tests/minidom.js. The server is a made-up one: nothing real is asked or changed."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def read(name: str) -> str:
    return (ROOT / "static" / name).read_text(encoding="utf-8")


START = """
const {page,wait}=require(DOM), now=Date.now()/1000, $=s=>document.querySelector(s), press=async s=>{(typeof s==="string"?$(s):s).click();await wait(15)}, clone=x=>JSON.parse(JSON.stringify(x));
let mode="ok";                                                    // "no": every order is refused, "lost": no answer
const site=(id,file,get,post)=>{const p=page(`<div id="${id}"></div>`,(u,b)=>b===null?get(u):mode==="no"?[{ok:false,error:"REFUSED"},403]:mode==="lost"?null:post?post(u,b):{ok:true});p.load("dashhands.js");p.load(file);globalThis.DASH_TARGETS={here:"#"+id};return p};
const hands=m=>window.DashHands.work({target:"here",...m});
"""
THINGS = """const T={ok:true,full:true,host:true,things:[{id:"a",name:"Lamp",load:"light",what:"a light",place:"Hall",remote:"r1",jobs:[{id:"j1",what:"Dust it",says:"due",state:"due"}],ideas:[],log:[]}],
 remotes:[{id:"r1",box:"x1",buttons:[]}],boxes:[{id:"x1",name:"Hall box",families:[]}],due:[],running:[],news:[],tell:{voice:false,alerts:false},loads:{light:{name:"a light"}},families:[],tables:[],money:"₹",price:null,watts:null,today:null};
const p=site("things-mount","dumbthings.js",()=>T,()=>({ok:true,id:"a"}));await wait(20);const f=n=>$(`#th-desk [name=${n}]`),v=n=>f(n)?f(n).value:null,submit=k=>press(`#th-desk form[data-form=${k}] [type=submit]`);"""
RIVALS = """const board=(id,q)=>({id,q,busy:false,hyps:[],ev:[],result:{say:"Nothing yet.",note:"n",sums:{},order:[],same:[],pillars:[],open:0}});
const D={ok:true,boards:[],examples:["Why is it slow?"],limit:"l"};const S={ok:true,here:true,ai:null,powers:{proof:{line:"l"},rivals:{line:"l"}}};
const p=site("intelligence-mount","intelligence.js",u=>u.endsWith("/rivals")?D:u==="/api/intelligence"?S:{ok:true},(u,b)=>({ok:true,board:D.boards[0]}));
await wait(20);const open=async()=>{Intelligence.show("rivals");await wait(20)},add=k=>$(`[data-add=${k}] input`);"""
FIND = """const F={ok:true,folders:[{name:"Docs",path:"C:/Docs",files:3}],files:3,passages:9,left:{},usual:[],run:{busy:true,step:"reading",done:1,all:3},limit:"l"},sent=[];
const p=site("intelligence-mount","intelligence.js",u=>u.endsWith("/find")?F:{ok:true,here:true,powers:{find:{line:"l"}}},(u,b)=>{sent.push([u,b]);return {ok:true}});await wait(20);Intelligence.show("find");await wait(20);const leave=()=>$("[data-leave]");"""
GEAR = """const G={ok:true,keep:true,glance_cards:{},waiting:[{id:"w1",code:"1234",name:"Headset"}],cards:[{id:"garmin",kind:"key",name:"Garmin",way:"key",state:"ok",says:"fine",values:[],cards:[]}]},t={key:"heart_rate",label:"Heart rate",unit:"bpm",how:"mean",days:[],trend:{ok:false,have:[0,0]},last:{t:now,ago:"now",text:"70"}};
const H={ok:true,here:true,keep:true,readings:5,raw_days:30,types:[t],sources:[{key:"bluetooth",agents:false,readings:5}],inbox:[]},K={ok:true,label:"Heart rate",unit:"bpm",how:"mean",days:[],last:[]};let old=false;
const p=site("smartgear-mount","smartgear.js",u=>old?[{detail:"Not Found"},404]:u.startsWith("/api/healthlink/type")?K:u==="/api/healthlink"?H:u==="/api/smartgear"?G:{ok:false});await wait(20);"""
TACT = """const item={id:"i1",n:1,title:"Storm near Pune",sev:2,score:40,word:"WATCH",own:false,km:9,dir:"N",brg:1,sum:[],options:[],via:"x"};
const D={ok:true,full:true,generated:now,seen:0,since:"look",since_t:now,counts:{ACT:0,WATCH:1,KNOW:0},sources:[{key:"a",go:"x",name:"A",side:"w",state:"ok",n:1}],answering:1,dark:[],hidden:0,head:"One thing",place:null,items:[item],more:0,changes:[],changes_more:0,cases:[],ai:{on:true,here:false,name:"Cloud AI"},
 moves:[{label:"Acknowledge",why:"w",do:{decide:"d1"}}]};
const p=site("tactical-mount","tactical.js",()=>D);await wait(20);"""
WIRES = """const plan=(id,state="armed")=>({id,name:"Plan "+id,state,until:now+9e3,wires:[{says:"dry",state:"holds"}],open:[],voice:false,alerts:false});
const D={ok:true,full:true,counts:{plans:2,holds:2,broken:0,unknown:0},ai:{on:false},offers:[],draft:null,senses:{},plans:[plan("a"),plan("b")],log:[]};
const p=site("tripwires-mount","tactical.js",()=>D);await wait(20);"""
MOVE = """const gate={left:900,limit:1000,by:[],resets_at:now,radar_every_s:20,mil_every_s:60,refused:0,key:false,url:"https://adsb.lol/"},D={ok:true,mine:true,generated:now,patterns:[],gate,mil:{},storms:{},store:{positions:5,keep_days:7},on:{},place:null,sources:{},usual:{},errors:[],hours:Array.from({length:24},()=>({t:now,n:null,median:null}))};
globalThis.askBucs=()=>{};const p=site("movement-mount","movement.js",u=>u==="/api/movement"?D:null,()=>({ok:true,...gate}));await wait(20);"""


@unittest.skipUnless(shutil.which("node"), "needs Node")
class Page(unittest.TestCase):
    def run_js(self, body: str, before: str = ""):
        prog = f"const DOM={json.dumps(str(ROOT / 'tests' / 'minidom.js'))};" + START + "(async()=>{" + before + body + "})().then(x=>{process.stdout.write(JSON.stringify(x));process.exit(0)},e=>{console.error(e);process.exit(1)});"
        r = subprocess.run(["node", "-"], input=prog, capture_output=True, text=True, encoding="utf-8", timeout=40)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)


class NothingTypedIsLost(Page):
    def test_a_refused_form_of_everyday_things_stays_filled(self):
        for how in ("no", "lost"):
            with self.subTest(how):
                name, notes, said = self.run_js(f"""await press("[data-a=new]");p.type(f("name"),"Fan in the hall");p.type(f("notes"),"A long note");mode="{how}";await submit("thing");return [v("name"),v("notes"),$(".th-say").textContent]""", THINGS)
                self.assertEqual((name, notes), ("Fan in the hall", "A long note")); self.assertTrue(said)

    def test_a_refused_chore_and_a_refused_button_name_stay(self):
        self.assertEqual(self.run_js("""await press(".th-t");await press("[data-t=card]");p.type(f("what"),"Change the bulb");mode="no";await submit("job");const a=v("what");
          await press("[data-t=remote]");p.type(f("label"),"DIM");await submit("learn");await wait(20);return [a,v("label")]""", THINGS), ["Change the bulb", "DIM"])

    def test_a_refused_infrared_box_stays(self):
        self.assertEqual(self.run_js("""await press("[data-a=boxes]");p.type(f("name"),"Hall box");p.type(f("host"),"not an address");mode="no";await submit("box");await wait(20);const a=[v("name"),v("host")];mode="ok";await submit("box");await wait(20);return [...a,v("host")]""", THINGS), ["Hall box", "not an address", ""])

    def test_the_list_that_comes_again_empties_no_form(self):
        self.assertEqual(self.run_js("""await press("[data-a=new]");p.type(f("name"),"Fan");f("name").blur();p.push("/api/things",T);const a=v("name");
          f("name").value="";p.push("/api/things",{...T,loads:{light:{name:"a light"},fan:{name:"a fan"}}});return [a,$("#th-desk select").options.length]""", THINGS), ["Fan", 3])      # nothing typed: it is drawn anew as before

    def test_a_done_form_empties_and_leaves_the_others_alone(self):
        self.assertEqual(self.run_js("""await press(".th-t");await press("[data-t=card]");p.type(f("what"),"Change the bu");await press("#th-desk [data-a=done]");const a=v("what");await submit("job");
          await press("[data-a=new]");p.type(f("name"),"Fan");await submit("thing");return [a,v("what"),v("name")]""", THINGS), ["Change the bu", "", None])

    def test_a_form_that_is_still_on_its_way_is_not_filled_again(self):
        """ADD answers slowly, and DONE is pressed meanwhile: the chore was added, so its field is empty."""
        self.assertEqual(self.run_js("""await press(".th-t");await press("[data-t=card]");const o=bucsOrder;globalThis.bucsOrder=async(u,b)=>{if(u.endsWith("/job"))await wait(80);return o(u,b)};
          p.type(f("what"),"Change the bulb");await submit("job");await press("#th-desk [data-a=done]");await wait(160);return v("what")""", THINGS), "")

    def test_half_a_sentence_in_rivals_survives_the_minute_and_a_refusal(self):
        self.assertEqual(self.run_js("""D.boards=[board("b1","one"),board("b2","two")];await open();p.type(add("explanation"),"The bill was not");p.push("/api/intelligence",S);
          const a=[add("explanation").value,document.activeElement===add("explanation")];mode="no";await press("[data-add=explanation] button");a.push(add("explanation").value,$("#xi-p-rivals .xi-no").textContent);
          await press("[data-board=b2]");a.push(add("explanation").value);p.type(add("explanation"),"x");mode="ok";await press("[data-add=explanation] button");a.push(add("explanation").value);return a""", RIVALS),
            ["The bill was not", True, "The bill was not", "REFUSED.", "", ""])                                            # a sentence belongs to its own question

    def test_the_cursor_stays_in_the_middle_of_the_sentence(self):
        self.assertEqual(self.run_js("""D.boards=[board("b1","one")];await open();p.type(add("evidence"),"The bill not paid");add("evidence").setSelectionRange(8,8);const was=add("evidence");p.push("/api/intelligence",S);
          return [add("evidence")!==was,add("evidence").selectionStart,document.activeElement===add("evidence")]""", RIVALS), [True, 8, True])

    def test_a_refused_question_leaves_the_half_explanation_of_the_open_one(self):
        self.assertEqual(self.run_js("""D.boards=[board("b1","one")];await open();p.type(add("explanation"),"The bill was not");p.type($("#xi-rq"),"Why is it cold");mode="no";await press("#xi-p-rivals .xi-go");await wait(20);
          return [$("#xi-rq").value,add("explanation").value,$("#xi-p-rivals .xi-no").textContent,!!$("#xi-p-rivals .xi-wait")]""", RIVALS), ["Why is it cold", "The bill was not", "REFUSED.", False])

    def test_a_refused_question_stays_and_says_why(self):
        self.assertEqual(self.run_js("""await open();p.type($("#xi-rq"),"Why is the kitchen cold");mode="no";await press("#xi-p-rivals .xi-go");await wait(20);return [$("#xi-rq").value,$("#xi-p-rivals .xi-no").textContent]""", RIVALS), ["Why is the kitchen cold", "REFUSED."])

    PREMORTEM = """const E=[1,2,3].map(i=>({id:"e"+i,title:"T"+i,start:now+i*3600,end:now+i*3600+600,place:"Pune"})),X={ok:true,n:3,linked:true,say:"s",limit:"l",at:now,points:[],top:null,events:E,sources:[],silent:[],clash:[],blank:[],needs:[],ask:[{pair:"a",from:"A",to:"B",gap:60},{pair:"b",from:"B",to:"C",gap:60}]};
          const p=site("intelligence-mount","intelligence.js",u=>u.includes("/premortem")?X:{ok:true,here:true,powers:{premortem:{line:"l"}}},(u,b)=>{X.ask=X.ask.filter(w=>w.pair!==b.pair);return {ok:true}});await wait(20);Intelligence.show("premortem");await wait(20);"""

    def test_the_minutes_of_the_second_way_stay(self):
        self.assertEqual(self.run_js("""p.type($(".xi-ask[data-pair=a] input"),"35");p.type($(".xi-ask[data-pair=b] input"),"50");await press(".xi-ask[data-pair=a] button");await wait(20);return [...document.querySelectorAll(".xi-ask input")].map(i=>i.value)""", self.PREMORTEM), ["50"])

    def test_half_of_what_the_day_leans_on_stays(self):
        self.assertEqual(self.run_js("""const t=()=>$(".xi-need input"),c=()=>[...document.querySelectorAll(".xi-need [type=checkbox]")].map(i=>i.checked);$(".xi-need").parentElement.open=true;p.type(t(),"The pass");c();document.querySelectorAll(".xi-need [type=checkbox]")[1].click();
          p.type($(".xi-ask[data-pair=a] input"),"35");await press(".xi-ask[data-pair=a] button");await wait(20);const a=[t().value,c(),$(".xi-need").parentElement.open];await press(".xi-need button");await wait(20);return [...a,t().value,c()]""", self.PREMORTEM),
            ["The pass", [False, True, False], True, "", [False] * 3])

    def test_a_pasted_key_stays_until_it_is_saved(self):
        self.assertEqual(self.run_js("""await press("#mv-gate");const k=()=>$("#mv-key").key;p.type(k(),"made-up");k().blur();p.push("/api/movement",D);const a=[k().value];mode="no";await press("#mv-key [type=submit]");k().blur();p.push("/api/movement",D);a.push(k().value);
          mode="ok";await press("#mv-key [type=submit]");a.push(k().value);return a""", MOVE), ["made-up", "made-up", ""])


class NoQuestionIsWipedAway(Page):
    def test_a_folder_can_be_taken_away_while_it_is_read(self):
        self.assertEqual(self.run_js("""await press(leave());p.push("/api/intelligence/find",F);const a=leave().textContent;await press(leave());p.push("/api/intelligence/find",F);return [a,sent,leave().textContent]""", FIND),
                         ["TAKE AWAY?", [["/api/intelligence/find/leave", {"path": "C:/Docs"}]], "✕"])

    def test_the_row_is_drawn_again_after_the_question(self):
        self.assertFalse(self.run_js("""await press(leave());p.push("/api/intelligence/find",{...F,run:{busy:false}});await wait(4300);return $("[data-act=look]").disabled""", FIND))

    def test_deleting_the_tracks_can_be_confirmed(self):
        self.assertEqual(self.run_js("""const b=()=>$("[data-forget]");await press(b());p.push("/api/movement",D);const a=b().textContent;await press(b());p.push("/api/movement",{...D,store:{positions:0}});return [a,p.asked.filter(x=>x[0]==="/api/movement/forget").length,!!b()]""", MOVE), ["PRESS AGAIN: GONE FOR GOOD", 1, False])


class TheFocusStays(Page):
    def test_the_sixty_days_do_not_collapse(self):
        self.assertEqual(self.run_js("""await press("[data-tab=health]");await wait(20);await press("[data-kind]");await wait(20);const c=()=>$("#sg-kind [data-kind]");c().focus();const L=H.types[0].last;L.ago="1 min ago";
          let low=9e9;const own=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(document.body),"innerHTML");p.push("/api/smartgear",G);for(let i=0;i<30;i++){await wait(10);low=Math.min(low,$("#sg-kind").children.length)}
          return [$("#sg-health").innerText.includes("1 min ago"),low,document.activeElement===c()]""", GEAR), [True, 1, True])

    def test_allow_is_not_drawn_again_and_never_moves_to_another_device(self):
        same, kept, other = self.run_js("""const b=$("[data-allow=w1]"),s=$("#sg-stats button");b.focus();p.push("/api/smartgear",G);const a=[b.isConnected&&s.isConnected,document.activeElement===b];
          G.waiting=[{id:"w2",code:"9",name:"Another"}];p.push("/api/smartgear",G);a.push(document.activeElement.dataset.allow||"");return a""", GEAR)
        self.assertEqual((same, kept, other), (True, True, ""))

    def test_the_switches_of_privacy_keep_it(self):
        self.assertEqual(self.run_js("""await press("[data-tab=privacy]");await wait(20);const b=()=>$("[data-agent=bluetooth]");b().focus();const first=b();p.push("/api/smartgear",G);await wait(250);const a=[b()===first,document.activeElement===b()];
          H.readings=6;H.sources[0].readings=6;p.push("/api/smartgear",G);await wait(250);return [...a,b()!==first,document.activeElement===b()]""", GEAR), [True, True, True, True])

    def test_the_arrows_belong_to_the_map_first(self):
        js = read("sectionshell.js")
        funcs = js[js.index("  function onEsc(e)"):js.index("  /* v10.2: somebody goes")]
        order = re.findall(r'(?:document|window)\.addEventListener\("keydown", (\w+)(, true)?\)', js[js.index("  function onEsc(e)"):])
        got = self.run_js(f"""const went=[],next=()=>went.push("next"),prev=()=>went.push("prev"),close=()=>{{}},toggleIndex=()=>{{}};page('<div id="ov"><canvas></canvas><button>x</button><input></div>',()=>null);const ov=$("#ov");{funcs}
          for(const [f,c] of {json.dumps([[n, bool(c)] for n, c in order])})addEventListener("keydown",eval(f),c);
          $("canvas").addEventListener("keydown",e=>{{went.push("map");e.preventDefault()}});const key=(s,k)=>$(s).dispatchEvent(new Event("keydown",{{bubbles:true,key:k}}));
          key("canvas","ArrowRight");key("button","ArrowRight");key("button","ArrowLeft");key("input","ArrowRight");return went""")
        self.assertEqual(got, ["map", "next", "prev"])


class TheWeatherRuns(Page):
    def test_off_until_the_person_chose_the_access(self):
        self.assertEqual(self.run_js("""const O={ok:true,ready:false,free:false,paid:false,budget:1500,used:0,terms:"t",kinds:{dry:{say:"it stays dry",limit:.2,unit:"mm",fixed:true}},limit:"l",last:null,home:""},sent=[];
          const p=site("intelligence-mount","intelligence.js",u=>u.endsWith("/odds")?O:{ok:true,here:true,powers:{odds:{line:"l"}}},(u,b)=>{sent.push([u,b]);if("free" in b){O.free=O.ready=b.free}return {...O}});await wait(20);Intelligence.show("odds");await wait(30);
          const a=[],see=()=>a.push([!!$("[data-act=free]"),$("[data-act=ask]").disabled,$("[data-act=nofree]").hidden]);see();a.push((await hands({do:"press",name:"I use it privately"})).ok,sent.length);await press("[data-act=free]");await wait(30);see();await press("[data-act=nofree]");await wait(30);see();
          a.push(sent.map(x=>x[1].free));delete O.ready;await Intelligence.show("odds");return a"""), [[True, True, True], False, 0, [False, False, False], [True, True, True], [True, False]])


    def test_the_saved_access_is_named_and_goes_piece_by_piece(self):
        name, shown, sent, alone = self.run_js("""const O={ok:true,ready:true,free:false,paid:true,own_address:true,key_saved:true,base_saved:true,host:"weather.example.com",budget:null,used:0,terms:"With your own key, through weather.example.com.",kinds:{dry:{say:"it stays dry",limit:.2,unit:"mm",fixed:true}},limit:"l",last:null,home:""},sent=[];
          const p=site("intelligence-mount","intelligence.js",u=>u.endsWith("/odds")?O:{ok:true,here:true,powers:{odds:{line:"l"}}},(u,b)=>{sent.push(b);if(b.drop==="base"){O.base_saved=false}return {...O}});await wait(20);Intelligence.show("odds");await wait(30);
          const see=()=>["key","base"].map(k=>!$(`[data-drop=${k}]`).hidden),name=$("#xi-terms").textContent,shown=see();await press("form[data-form=key] [type=submit]");await wait(20);const none=sent.length;
          await press("[data-drop=base]");await press("[data-drop=base]");await wait(30);return [name,shown,[none,...sent],see()]""")
        self.assertEqual((name, shown, sent, alone), ("With your own key, through weather.example.com. A key is saved.", [True, True], [0, {"drop": "base"}], [True, False]))      # an empty SAVE sends nothing


class StormsAreShownWithTheirTime(Page):
    def test_a_list_that_waits_and_a_list_that_is_old(self):
        waits, old, sub, fresh = self.run_js("""const st={known:true,fetched_at:now-8*3600,error:"NASA EONET is still being asked",storms:[],errors:[],active:0,days:60,note:"n"};D.storms={active:0,known:true,fetched_at:st.fetched_at,error:st.error};
          await press("[data-tab=storms]");await wait(20);const a=$("#mv-list").innerText;p.push("/api/movement",clone(D));p.push("/api/movement/storms",st);const b=$("#mv-list").innerText,c=$("#mv-sub").textContent;
          p.push("/api/movement/storms",{...st,error:null});return [a,b,c,$("#mv-list").innerText]""", MOVE)
        self.assertIn("NASA EONET is still being asked", waits)
        self.assertRegex(old, r"List from .*\d\d:\d\d.*NASA EONET is still being asked")
        self.assertRegex(sub, r"list from .*\d\d:\d\d")
        self.assertNotIn("List from", fresh)

    def test_a_damaged_store_is_told(self):
        a, b = self.run_js("""const a=$("#mv-src").innerText;p.push("/api/movement",{...clone(D),store:{positions:5,keep_days:7,aside:now-60}});return [a,$("#mv-src").innerText]""", MOVE)
        self.assertNotIn("damaged", a)
        self.assertRegex(b, r"The kept tracks were damaged\. They were put aside, and new ones are collected since .*\d\d:\d\d")


class AnotherPersonSitsDown(Page):
    def test_the_readings_go_at_once(self):
        before, at_once, asked, after = self.run_js("""T.things[0].meter={kind:"power",unit:"kWh",count:1,readings:[{t:now-60,v:4512,by:"typed"}]};p.push("/api/things",clone(T));await press(".th-t");const all=()=>$("#things-mount").innerText.replace(/\\s/g,""),a=all().includes("4512")||(await press("[data-t=meter]"),all().includes("4512"));
          const n=p.asked.length;T.full=false;T.things[0].meter={...T.things[0].meter,readings:[]};window.dispatchEvent(new Event("bucs-msg",{detail:{type:"sync",topic:"enterprise"}}));const b=all().includes("4512");await wait(30);return [a,b,p.asked.length>n,all().includes("4512")]""", THINGS)
        self.assertEqual((before, at_once, asked, after), (True, False, True, False))


class TheCardOfALabel(Page):
    def test_notes_that_are_not_for_this_phone_are_named_once(self):
        html = read("label.html")
        script = html[html.index("<script>") + 8:html.rindex("</script>")]
        card = {"id": "a", "name": "Boiler", "what": "a boiler", "place": "Hall", "jobs": [], "keys": [], "log": [], "veiled": True, "notes": "", "warranty": None, "manual": "", "model": ""}
        text = self.run_js(f"""const html={json.dumps(html[html.index("<body"):html.index("<script>")])};page(html,()=>({{ok:true,code:"ABCD2345",may:false,card:{json.dumps(card)}}}));location.hash="#ABCD2345";(0,eval)({json.dumps(script)});await wait(40);return $("#card").innerText""")
        self.assertEqual(text.count("There are notes"), 1, text)


class NoButtonStaysDeadOrSilent(Page):
    def test_approve_and_ask_now_work_again_after_a_refusal(self):
        for how in ("no", "lost"):
            with self.subTest(how):
                self.assertFalse(self.run_js(f"""mode="{how}";await press("[data-decide]");await wait(20);return $("[data-decide]").disabled""", TACT))
                self.assertFalse(self.run_js(f"""mode="{how}";const b=$("[data-sync]");await press(b);await wait(30);return $("[data-sync]").disabled""", GEAR))

    def test_mark_as_seen_says_why_not(self):
        self.assertEqual(self.run_js("""mode="no";await press("#tac-seen");return notes""", TACT), [["MARK AS SEEN", "REFUSED"]])

    def test_the_header_of_an_open_plan_is_no_button(self):
        self.assertEqual(self.run_js("""const h=()=>[...document.querySelectorAll(".tw-t")],two=h().map(b=>b.disabled);D.plans=["a","b","c","d"].map(x=>plan(x));p.push("/api/tripwires",D);const four=h().map(b=>b.disabled),was=h()[0].getAttribute("aria-expanded");await press(h()[0]);
          return [two,four,was,h()[0].getAttribute("aria-expanded")]""", WIRES), [[True, True], [False] * 4, "false", "true"])

    def test_every_section_says_that_the_server_is_older(self):
        old = '"/api/tactical":[{detail:"Not Found"},404]'
        for name, mount, file, where in (("TACTICAL", "tactical-mount", "tactical.js", "#tac-top"), ("TRIPWIRES", "tripwires-mount", "tactical.js", "#tw-note"), ("MOVEMENT", "movement-mount", "movement.js", "#mv-sub"), ("SMART DEVICES", "smartgear-mount", "smartgear.js", "#sg-mine")):
            for answer, want in ((old.split(":", 1)[1], "after BUCS itself has been restarted"), ('[{ok:false,error:"Only at this PC."},403]', "Only at this PC.")):
                with self.subTest(name, answer=answer):
                    self.assertIn(want, self.run_js(f"""globalThis.askBucs=()=>{{}};const p=site("{mount}","{file}",()=>{answer});await wait(30);return $("{where}").innerText"""))
        texts = self.run_js("""old=true;const q=site("smartgear-mount","smartgear.js",()=>[{detail:"Not Found"},404]);await wait(30);const a=[];for(const k of ["health","privacy","mine"]){await press(`[data-tab=${k}]`);await wait(20);a.push($(k==="privacy"?"#sg-priv":"#sg-"+k).innerText)}return a""", GEAR)
        for t in texts:
            self.assertIn("after BUCS itself has been restarted", t)

    def test_an_own_bluetooth_device_is_seen_with_an_older_server_too(self):
        text = self.run_js("""old=true;const q=site("smartgear-mount","smartgear.js",()=>[{detail:"Not Found"},404]);await wait(30);SmartGear.links.set("x",{id:"x",name:"Chest strap",state:"live",values:{heart_rate:{v:71,unit:"bpm",t:now}},battery:50,note:"",trail:[]});
          SmartGear.show("mine");await wait(20);return $("#sg-mine").innerText""", GEAR)
        self.assertIn("after BUCS itself has been restarted", text); self.assertIn("Chest strap", text); self.assertIn("71", text)

    def test_the_line_passes_the_status_on(self):
        self.assertEqual(self.run_js("""page("",()=>[{detail:"Not Found"},404]);delete window.bucsLine;window.WebSocket=class{constructor(){throw 0}};const real=setTimeout;globalThis.setTimeout=(f,ms)=>real(f,Math.min(ms,5));
          (0,eval)(require("fs").readFileSync(DOM.replace(/tests.minidom.js$/,"static/liveline.js"),"utf8"));const got=[];bucsLine.watch("/api/x",30,(d,s)=>got.push(s));await wait(60);bucsLine.watch("/api/x",30,(d,s)=>got.push(s));return got""".replace("wait(60)", "new Promise(r=>real(r,60))")), [404, 404])


class TheQuestionIsAskedOfThePerson(Page):
    """dashhands.js is the one door through which agents and spoken orders reach the buttons."""

    def questions(self) -> dict:
        """The words of every button that asks once more, in every section."""
        out = {}
        for f in sorted((ROOT / "static").glob("*.js")):
            js = f.read_text(encoding="utf-8")
            for rx in (r'\b\w+(?:\.dataset)?\.(?:sure|armed) = "1";[^}]*?textContent = "([^"]+)"', r'(?<![.\w])sure === [\w.]+ \? "([A-Z][^"]+)"', r'\bsure\(b, "([^"]{2,28})"', r'class="hd-chip bad" data-allow="no"[^>]*>([^<]+)<', r'id="ph-go">([^<]+)<', r'data-y="[^>]*>([^<$]+)<'):
                for m in re.finditer(rx, js):
                    out.setdefault(m[1], f.name)
        return out

    def test_no_question_of_any_section_is_answered(self):
        q = self.questions()
        self.assertGreaterEqual(set(q), {"TAKE AWAY?", "DELETE?", "DELETE ALL?", "REMOVE?", "SURE?", "REALLY REMOVE?", "SURE? REMOVE", "CONFIRM DELETE", "PRESS AGAIN TO REMOVE", "PRESS AGAIN: GONE FOR GOOD", "CONFIRM — PLACE CALL", "YES, DELETE", "NO", "REFUSE"})
        got = self.run_js(f"""const p=site("m","dashhands.js",()=>null),out=[];let hits=0;for(const t of {json.dumps(list(q))}){{const b=document.createElement("button");b.textContent=t;b.addEventListener("click",()=>hits++);$("#m").innerHTML="";$("#m").append(b);
          for(const sure of [false,true])for(const m of [{{do:"press",name:t}},{{do:"on",name:t}},{{do:"choose",text:t}}]){{const r=await hands({{...m,sure}});if(r.ok||!/your own click/.test(r.error||""))out.push([t,r])}}}}return [out,hits]""")
        self.assertEqual(got, [[], 0])

    def test_marks_and_frames_count_without_any_words(self):
        got = self.run_js("""const p=site("m","dashhands.js",()=>null);let hits=0;const a=[];
          for(const h of ['<button data-sure="1">✕ gone</button>','<button data-armed="1">gone</button>','<button class="sure">gone</button>','<div role="alertdialog"><button>gone</button></div>','<div data-own><button>gone</button></div>','<button aria-label="gone">DELETE THIS FOR GOOD?</button>']){$("#m").innerHTML=h;$("#m button").addEventListener("click",()=>hits++);a.push((await hands({do:"press",name:"gone",sure:true})).ok)}return [a,hits]""")
        self.assertEqual(got, [[False] * 6, 0])

    def test_two_presses_in_a_row_delete_nothing_in_a_section_that_nobody_knows_yet(self):
        first, second, hits = self.run_js("""const p=site("m","dashhands.js",()=>null);let gone=0;$("#m").innerHTML="<button>THROW IT ALL</button>";const b=$("#m button");b.addEventListener("click",()=>{if(b.textContent==="WELL?")gone++;else b.textContent="WELL?"});
          const a=await hands({do:"press",name:"throw it all"}),c=await hands({do:"press",name:"well"});return [a,c,gone]""")
        self.assertIn("asks once more", first["say"]); self.assertFalse(second["ok"]); self.assertEqual(hits, 0)

    def test_switch_it_on_is_no_way_round_either(self):
        self.assertEqual(self.run_js("""const p=site("m","dashhands.js",()=>null);let gone=0;$("#m").innerHTML="<button>THROW IT ALL</button>";const b=$("#m button");b.addEventListener("click",()=>{if(b.textContent==="WELL?")gone++;else b.textContent="WELL?"});
          await hands({do:"on",name:"throw it all"});return [(await hands({do:"on",name:"well"})).ok,(await hands({do:"press",name:"well"})).ok,gone]"""), [False, False, 0])

    def test_a_button_that_becomes_a_question_at_the_last_moment(self):
        self.assertEqual(self.run_js("""const p=site("m","dashhands.js",()=>null);let n=0;$("#m").innerHTML="<button>TIDY UP</button>";const b=$("#m button");b.addEventListener("click",()=>n++);setTimeout(()=>{b.dataset.sure="1"},40);return [(await hands({do:"press",name:"tidy up"})).ok,n]"""), [False, 0])

    def test_take_over_is_the_persons_click(self):
        self.assertRegex(read("computeruse.js"), r'data-own data-decide="takeover"')

    def test_a_headline_is_no_question(self):
        """The words of a link are those of its writer. It only leads somewhere."""
        titles = ["Officials confirm rain in Pune", "Is Bengaluru really the fastest city", "No, the bridge is not closed", "Stop the presses?"]
        self.assertEqual(self.run_js(f"""const p=site("m","dashhands.js",()=>null);$("#m").innerHTML={json.dumps(titles)}.map(t=>`<a href="https://example.org/">${{t}}</a>`).join("")+'<a href="#" role="button">REALLY REMOVE</a><div data-own><a href="https://example.org/">Mine</a></div>';
          return [...document.querySelectorAll("a")].map(e=>window.DashHands.own(e))"""), [False] * 4 + [True, True])

    def test_the_folder_of_find_anything(self):
        got = self.run_js("""const a=await hands({do:"press",name:"take docs away"});await press(leave());const c=await hands({do:"press",name:"take away"}),n=sent.length;await press(leave());return [a.ok,c.ok,n,sent.length]""", FIND)
        self.assertEqual(got, [False, False, 0, 1])                                        # the owner's own hand works

    PROOF = """const sent=[];const p=site("intelligence-mount","intelligence.js",()=>({ok:true,here:true,powers:{proof:{line:"l"}},ai:{ready:true,name:"AI"}}),(u,b)=>{sent.push(b);return {ok:false,error:"x"}});await wait(30);const files=()=>$("#xi-files");"""

    def test_an_agent_never_sends_private_files_with_a_question(self):
        got = self.run_js("""const a=[(await hands({do:"on",name:"my files"})).ok,files().checked];await hands({do:"type",name:"your question",text:"What is in my contracts"});await hands({do:"press",name:"answer with proof"});a.push(sent.pop().files);
          files().click();await hands({do:"type",name:"your question",text:"And my letters"});for(const m of [{do:"press",name:"answer with proof"},{do:"enter",name:"your question"}])a.push((await hands(m)).ok);a.push(sent.length);
          await press("#xi-p-proof [data-form=ask] .xi-go");a.push(sent.pop().files,files().checked);return a""", self.PROOF)
        self.assertEqual(got, [False, False, False, False, False, 0, True, False])          # ticked by hand it goes along, for one question

    def test_private_words_are_known_without_a_mark(self):
        self.assertEqual(self.run_js("""const p=site("m","dashhands.js",()=>null);$("#m").innerHTML='<label><input type="checkbox"> USE MY FOLDERS</label><label><input type="checkbox"> NEWS</label>';return [(await hands({do:"on",name:"use my folders"})).ok,(await hands({do:"on",name:"news"})).ok]"""), [False, True])

    def test_the_lines_about_the_owners_day_too(self):
        got = self.run_js("""const c=()=>$("#tac-mineok"),a=[(await hands({do:"on",name:"also send the lines about my own day"})).ok,c().checked];c().click();a.push(c().checked,(await hands({do:"press",name:"put it in words"})).ok);
          await press("[data-act=ai]");await wait(20);a.push(p.asked.filter(x=>x[0]==="/api/tactical/explain").map(x=>x[1].mine),c().checked);return a""", TACT)
        self.assertEqual(got, [False, False, True, False, [True], False])

    def test_enter_does_not_go_round_the_button(self):
        self.assertEqual(self.run_js("""const p=site("m","dashhands.js",()=>null);let n=0;$("#m").innerHTML='<form><input type="text" aria-label="Address"><button data-own>SAVE</button></form>';$("form").addEventListener("submit",()=>n++);const r=await hands({do:"enter",name:"address"});$("form button").click();return [r.ok,n]"""), [False, 1])

    def test_ordinary_buttons_are_pressed_as_before(self):
        labels = [t for t in re.findall(r'"([A-Z][A-Z\' ]{2,38}\??)"', read("sectiontools.js"))] + ["REMOVE", "PAUSE", "NEWS", "SHOW ALL", "NO LIMIT", "YES BANK", "WHAT CHANGED?", "AI: FILL OPEN CELLS", "LOOK NOW", "MY PLACES"]
        self.assertGreater(len(labels), 40)
        self.assertEqual(self.run_js(f"""const p=site("m","dashhands.js",()=>null);$("#m").innerHTML={json.dumps(labels)}.map(t=>`<button>${{t}}</button>`).join("");return [...document.querySelectorAll("button")].filter(b=>window.DashHands.own(b)).map(b=>b.textContent)"""), [])

    def test_the_other_way_to_a_button_asks_the_same_door(self):
        js = read("agentlink.js")
        self.assertIn("window.DashHands.own(best)", js[js.index("function press(m)"):js.index("best.click()")])
        self.assertRegex(read("index.html"), r'class="pp-acts" data-own')                  # shut down: opened by anyone, answered by hand


class Phone(unittest.TestCase):
    def test_a_device_that_is_away_is_not_shown_as_good(self):
        import mobilesections as ms
        tone = lambda s: ms.tone({"state": s})
        self.assertEqual([tone(s) for s in ("not connected now", "not running", "not ready", "no longer connected", "not yet connected", "connected", "running", "offline")], ["warn"] * 5 + [ "good", "good", "bad"])

    def test_the_name_of_a_closed_section_can_be_read(self):
        """The bar with 32 px buttons takes half of the row: the name goes into two lines and is not cut after nine letters."""
        css = read("sectionshell.css"); phone = css[css.index("@media (max-width: 720px)"):]
        self.assertRegex(phone, r"\.ss-sum-t \{[^}]*white-space: normal;[^}]*line-clamp: 2"); self.assertRegex(phone, r"\.ss-collapsed > \.ss-bar \.ss-idx \{ display: none; \}")

    def test_a_finger_finds_every_button(self):
        """32 px on a phone. The real sizes are measured in a browser; this holds the rules that were missing."""
        for css, cls in (("sectionshell.css", ".ss-b"), ("lookouts.css", ".st-row .lo-b"), ("movement.css", ".mv-tools button"), ("movement.css", ".mv-pass button"), ("intelligence.css", ".xi-m thead .xi-x"), ("intelligence.css", ".xi-id"), ("intelligence.css", ".xi-fold button"),
                         ("smartgear.css", "#sg-tabs button"), ("smartgear.css", ".sg .ft-link"), ("dumbthings.css", ".th-tell .th-b"), ("tactical.css", ".tac-ref"), ("tactical.css", ".tw-t")):
            phone = "".join(re.findall(r"@media \(max-width: \d+px\) \{((?:[^{}]|\{[^{}]*\})*)\}", re.sub(r"/\*.*?\*/", "", read(css), flags=re.S)))
            sizes = [int(n) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", phone) if cls in sel for n in re.findall(r"(?:^|[ ;])(?:min-)?height: (\d+)px", body)]
            with self.subTest(css, button=cls):
                self.assertTrue(sizes and min(sizes) >= 32, sizes)


if __name__ == "__main__":
    unittest.main()
