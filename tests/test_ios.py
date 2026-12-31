"""The iPhone app's source (ios/), as far as it can be judged without a Mac: its rules, what it shares with the Android app, and that nobody is told it could be installed as it is.
The build, its own tests and the run on simulated iPhones: .github/workflows/ios.yml, tools/real_iphone.py."""
import ast
import json
import plistlib
import re
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "ios"), str(ROOT / "tools"), str(ROOT)]
import prepare  # noqa: E402
import real_iphone  # noqa: E402

APP = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "ios" / "BUCS").glob("*.swift"))}
ALL = "\n".join(APP.values())
JAVA = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "android" / "src" / "app" / "bucs").glob("*.java")}
STRING = re.compile(r'#"(.*?)"#|"((?:[^"\\\n]|\\.)*)"', re.S)


def bare(s: str) -> str:
    """Without comments and texts: the code itself."""
    s = STRING.sub('""', s)
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", s, flags=re.S)


class Rules(unittest.TestCase):
    def test_only_apples_own_frameworks(self):
        own = {"SwiftUI", "UIKit", "Foundation", "AVFoundation", "Speech", "Security", "Network", "CoreLocation", "Contacts", "EventKit", "CryptoKit", "CoreText", "UserNotifications", "AlarmKit", "ActivityKit", "FoundationModels",
               "MessageUI", "WebKit", "PhotosUI", "AppIntents"}
        self.assertLessEqual(set(re.findall(r"^import (\w+)", ALL, re.M)), own)
        p = (ROOT / "ios/BUCS.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
        self.assertNotIn("SwiftPackage", p)
        self.assertNotIn("PBXShellScriptBuildPhase", p)
        self.assertFalse(list((ROOT / "ios").rglob("*.framework")) + list((ROOT / "ios").rglob("*.a")) + list((ROOT / "ios").rglob("Podfile")))

    def test_nothing_is_made_up(self):
        """Chance is used for the key of ONE SCAN only, and there it is the system's secure one."""
        self.assertEqual([(n, x) for n, s in APP.items() for x in re.findall(r"\w*[rR]andom\w*", bare(s))], [("Pair.swift", "SystemRandomNumberGenerator"), ("Pair.swift", "random")])

    def test_the_pass_lives_in_the_keychain(self):
        k = APP["Keep.swift"]
        self.assertIn("kSecAttrAccessibleWhenUnlockedThisDeviceOnly", k)
        self.assertRegex(k, r"kSecAttrSynchronizable as String\] = false")
        for n, s in APP.items():
            for m in re.finditer(r"(?:Keep\.)?\bd\.set\(([^;\n]*)", s):
                self.assertNotRegex(m[1], "pass|cookie|bucs_phone|bucs_session", n)
        self.assertNotRegex(bare(ALL), r"\b(?:print|NSLog|os_log|Logger|dump)\(")       # and in no log

    def test_the_pass_goes_to_the_pc_only(self):
        n = APP["Net.swift"]
        opens = n[n.index("static func open(_ url"):n.index("the live line ──")]
        self.assertNotIn("cookies()", opens)
        self.assertNotIn("request(", opens.replace("URLRequest(", ""))
        self.assertIn("httpShouldSetCookies = false", n)
        self.assertRegex(n, r"done\(https && n\.url\?\.scheme == \"https\" \? n : nil\)")                       # a detour is never followed to the PC
        self.assertEqual([k for k, s in APP.items() if "URLSession(" in s], ["Net.swift"])                    # one door for everything
        self.assertEqual(set(re.findall(r'"https://([a-z0-9.-]+)', re.sub(r"///[^\n]*", "", ALL))), {"news.google.com", "pae-paha.pacioos.hawaii.edu", "api.brightsky.dev", "opendap.nccs.nasa.gov", "earthquake.usgs.gov", "maps.apple.com", "www.google.com", "apps.apple.com"})

    def test_what_ios_is_told(self):
        i = plistlib.loads((ROOT / "ios/Info.plist").read_bytes())
        self.assertEqual(i["NSAppTransportSecurity"], {"NSAllowsLocalNetworking": True})                       # http only at home
        self.assertTrue(i["NSLocationDefaultAccuracyReduced"])
        self.assertNotIn("UIBackgroundModes", i)
        asks = {k for k in i if k.endswith("UsageDescription")}
        self.assertEqual(asks, {"NSAlarmKitUsageDescription", "NSCalendarsFullAccessUsageDescription", "NSCameraUsageDescription", "NSContactsUsageDescription", "NSLocalNetworkUsageDescription", "NSLocationWhenInUseUsageDescription",
                                "NSMicrophoneUsageDescription", "NSSpeechRecognitionUsageDescription"})
        for k in asks:
            self.assertGreater(len(i[k]), 30, k)
        self.assertNotRegex(ALL, "requestAlwaysAuthorization|ASIdentifierManager|identifierForVendor|ATTracking")

    def test_a_call_and_a_message_are_prepared(self):
        o = APP["Orders.swift"]
        for m in re.finditer(r'"(?:tel|sms):', o):
            self.assertNotRegex(o[max(0, m.start() - 60):m.start()], r"\.open\(")
        call = o[o.index("private static func call("):o.index("private static func text(")]
        self.assertIn('button: ("CALL ', call)
        self.assertNotIn("await open(", call)
        self.assertIn("MFMessageComposeViewController", APP["Scan.swift"])

    def test_the_small_buttons_are_a_fixed_table(self):
        b = APP["Bucs.swift"]
        act = b[b.index("func act(_ w: String"):b.index("// ── the link ──")]
        words = set(re.findall(r'"([a-z]+)"', " ".join(re.findall(r"case ([^:\n]*):", act))))
        self.assertEqual(words, {"ring", "hush", "send", "say", "stop", "yes", "no", "answer", "take", "open", "copy", "go", "drop", "unset"})
        self.assertIn("default: break", act)
        pc = {m for s in ("mobilesections.py",) for m in re.findall(r'\["[A-Z][A-Z ]+", "([a-z]+)", ', (ROOT / s).read_text(encoding="utf-8"))}
        self.assertTrue(pc and pc <= words, pc - words)                                                       # a new word on the PC needs a meaning here, too

    def test_yes_waits(self):
        b = APP["Bucs.swift"]
        self.assertIn("< 0.6", b)
        self.assertRegex(b, r"guard let n = need, !\(yes && Self\.early\(n\.since\)\)")
        self.assertRegex(b, r'case "yes" where Self\.early\(')

    def test_text_from_outside_is_no_order(self):
        b = APP["Bucs.swift"]
        came = b[b.index("func came(_ u: URL)"):b.index("func join() async")]
        self.assertNotRegex(came, r"order\(|Net\.(?!known)|connect\(|join\(|Orders\.")
        self.assertNotRegex(APP["Mind.swift"], r"order\(|Orders\.|Net\.")                                     # what the model writes is shown, never done
        text = APP["Pages.swift"]
        text = text[text.index("struct TextPage"):text.index("struct BrainPage")]
        self.assertIn("/api/quote", text)
        self.assertNotRegex(text, r"order\(|/api/command")
        self.assertNotRegex(APP["Intents.swift"], r"order\(|@Parameter")

    def test_only_encrypted_pages_go_to_the_browser(self):
        where = [(n, x) for n, s in APP.items() for x in re.findall(r"UIApplication\.shared\.open\(([^\n]{0,60})", s)]
        fixed = ("u)", "u }", "URL(string: \"tel:14416\")", "URL(string: UIApplication.openSettingsURLString)", "URL(string: \"tailscale://\")")
        for n, x in where:
            self.assertTrue(x.startswith(fixed), f"{n}: {x}")
        self.assertIn('s.hasPrefix("https://")', APP["Pair.swift"])

    def test_no_right_is_named_before_the_pc_has_told_it(self):
        s = APP["LinkPage.swift"]
        self.assertLess(s.index('if !b.phone["hands"].has { Text("NOT KNOWN YET")'), s.index('"SEE AND ASK, FOR 12 HOURS"'))

    def test_the_full_section_stays_at_home(self):
        f = APP["Full.swift"]
        self.assertIn(".nonPersistent()", f)
        self.assertRegex(f, r"\? \.grant : \.deny")
        self.assertRegex(f, r"decisionHandler\(\.cancel\)")
        self.assertIn("userActivation.isActive", f)                              # no question about the place without a tap
        self.assertIn("; wv)", f)                                                 # static/phonelink.js then leaves out its own way back
        self.assertIn("; wv", (ROOT / "static/phonelink.js").read_text(encoding="utf-8"))

    def test_nothing_is_asked_while_nobody_looks(self):
        self.assertNotRegex(bare(ALL), r"Timer\.scheduledTimer|Timer\.publish|DispatchSourceTimer")
        self.assertRegex(APP["App.swift"], r"\.background \{ Bucs\.me\.slept\(\) \}")
        self.assertIn('["p_news", "p_weather", "p_quakes"].contains(key)', APP["Pages.swift"])

    def test_words_for_people(self):
        for n, s in APP.items():
            for m in STRING.finditer(s):
                t = m[1] if m[1] is not None else m[2]
                if m[1] is None and re.search(r"[a-z]{3} [a-z]", t) and " " in t:
                    self.assertNotIn("\u2014", t, n)
                    self.assertNotIn("(s)", t, n)
                    self.assertNotRegex(t, r"[a-z]!(?:\s|$)", f"{n}: {t}")

    def test_nobody_is_told_it_can_be_installed(self):
        said = " ".join(p.read_text(encoding="utf-8") for p in (ROOT / "ios").glob("*.*") if p.suffix in (".txt", ".py")) + (ROOT / ".github/workflows/ios.yml").read_text(encoding="utf-8") + ALL
        self.assertNotRegex(said, r"(?i)get it on the app store|download the iphone app|TestFlight|install (?:it|the app) on your iphone")
        self.assertIn("needs an Apple account", (ROOT / ".github/workflows/ios.yml").read_text(encoding="utf-8"))

    def test_the_icon(self):
        b = (ROOT / "ios/BUCS/Assets.xcassets/AppIcon.appiconset/icon.png").read_bytes()
        self.assertEqual(struct.unpack(">IIBB", b[16:26]), (1024, 1024, 8, 2))                                # Apple takes no transparency


    def test_a_figure_that_was_left_out_is_not_zero(self):
        """J.int is 0 for what is missing: with it a silent source said "clear", "0%" and "0 km deep"."""
        src = APP["Here.swift"].split("private static func weather()")[1].split("// ── calendar")[0]
        self.assertNotRegex(src, r'sky\([^()]*\.int\)|\["relative_humidity_2m"\]\.int|g\[2\]\.num \?\? 0')
        for m in re.finditer(r'\\\((\w+)\.int\)%', src):
            self.assertIn(m[1] + ".has", src[max(0, m.start() - 40):m.start()])


class Shared(unittest.TestCase):
    """Both phones read an order the same way."""

    def patterns(self, s: str, java: bool) -> set:
        if java:
            return {prepare.text(x) for x in re.findall(prepare.LIT, s)}
        return {m[1] if m[1] is not None else prepare.text('"' + m[2] + '"') for m in STRING.finditer(s)}

    def test_what_the_talk_knows_is_the_same(self):
        for name in ("WORK", "DO", "NOW", "CARE", "CRISIS", "PC", "WRITE", "DID", "PHONE"):
            j = re.search(rf"\b{name} = Pattern\.compile\((?:SO \+ )?((?:\s*{prepare.LIT}\s*\+?)+)", JAVA["Chat.java"])
            w = re.search(rf"\blet {name} = (.*)", APP["Chat.swift"])
            a, b = "".join(prepare.text(x) for x in re.findall(prepare.LIT, j[1])), "".join(m[1] or "" for m in STRING.finditer(w[1]))
            self.assertGreater(len(a), 40, name)
            self.assertEqual(a, b, name)
        for t in ("This is too important for a small AI", "Don't rely on this for your health"):
            line = next(x for x in self.patterns(JAVA["Main.java"], True) if t in x)
            self.assertIn(line, self.patterns(APP["Chat.swift"], False))

    def test_the_sections_come_from_the_pc(self):
        import mobilesections
        src = (ROOT / "mobilesections.py").read_text(encoding="utf-8")
        want = [{"name": n, "items": [{"key": k, "title": v[0], "agent": v[1], "go": v[3]} for k, v in d.items()]} for n, d in mobilesections.GROUPS]
        self.assertEqual(prepare.sections(src)["groups"], want)
        self.assertIn("/api/mobile/sections", APP["Bucs.swift"])

    def test_every_kind_of_block_is_drawn(self):
        kinds = set(re.findall(r'\{"t": "([a-z]+)", ', (ROOT / "mobilesections.py").read_text(encoding="utf-8")))
        known = set(re.findall(r'"([a-z]+)"', re.search(r"if \[(.*?)\]\.contains\(t\)", APP["Blocks.swift"])[1]))
        self.assertTrue(kinds and kinds <= known, kinds - known)

    def test_the_sentences(self):
        w, c = prepare.words((ROOT / "android/test/WordsTest.java").read_text(encoding="utf-8")), prepare.chat((ROOT / "android/test/ChatTest.java").read_text(encoding="utf-8"))
        self.assertGreater(len(w), 260)
        self.assertGreater(len(c), 210)
        self.assertIn([False, "set a timer for 5 minutes", "timer|300"], w)
        self.assertIn([True, "volume up", "-"], w)
        self.assertIn(["crisis", "I want to die", True], c)
        self.assertIn(["guessing", "price of gold", True], c)
        with self.assertRaises(KeyError):
            prepare.chat('new String[]{"a"}) want("a new kind: " + s, Chat.x(s), true);')
        self.assertEqual(prepare.text(r'"a\n\u0041\"\\d"'), 'a\nA"\\d')

    def test_the_colours_and_agents(self):
        u = APP["Ui.swift"]
        names = re.findall(r'"(\w+)"', re.search(r"static let names = \[(.*?)\]", u)[1])
        j = JAVA["Ui.java"]
        for n in names:
            self.assertIn(f'"{n}"', j)
        self.assertEqual(len(names), 10)
        body = re.search(r"static let army = \[(.*?)\]\n", u)[1]
        self.assertEqual(len(re.findall(r"hex\(0x[0-9A-F]{6}\)", body)) + body.startswith("cyan"), 10)


class Run(unittest.TestCase):
    def test_python_310_reads_it(self):
        for p in ("ios/prepare.py", "tools/real_iphone.py", "tests/test_ios.py"):
            ast.parse((ROOT / p).read_text(encoding="utf-8"), feature_version=(3, 10))

    def test_nothing_private(self):
        for p in [*(ROOT / "ios").rglob("*"), ROOT / "tools/real_iphone.py", ROOT / ".github/workflows/ios.yml"]:
            if p.is_file() and p.suffix not in (".png", ".pyc") and "made" not in p.parts:
                self.assertNotRegex(p.read_text(encoding="utf-8"), r"(?i)C:[/\\]Users|\b[a-z][a-z.]+@(?!evil\.com|users\.noreply)[a-z0-9-]+\.(?:co|com|in)\b", str(p))

    def test_the_mac_part_only_runs_there(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools/real_iphone.py"), "a", "b", tempfile.gettempdir(), "pc"], capture_output=True, text=True, timeout=60, env={k: v for k, v in __import__("os").environ.items() if k not in ("GITHUB_ACTIONS", "BUCS_MAC_IS_MINE")})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("GitHub's Macs only", r.stderr)

    def test_the_https_door_says_who_asks(self):
        """A visitor can't write itself the address of another device."""
        h = real_iphone.head(b"POST /api/pair HTTP/1.1\r\nHost: pc\r\nx-forwarded-for: 100.1.1.1\r\nForwarded: for=1.1.1.1\r\nTailscale-User-Login: a\r\nConnection: keep-alive", "100.101.102.103")
        self.assertEqual(h.lower().count(b"x-forwarded-for"), 1)
        self.assertIn(b"X-Forwarded-For: 100.101.102.103\r\nX-Forwarded-Proto: https\r\nConnection: close\r\n\r\n", h)
        self.assertNotIn(b"orwarded: for", h)
        self.assertNotIn(b"Tailscale", h)
        self.assertIn(b"Connection: Upgrade", real_iphone.head(b"GET /ws HTTP/1.1\r\nUpgrade: websocket\r\nConnection: Upgrade", "1.2.3.4"))

    def test_notes_on_the_page(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l"
            p.write_text("ok\n@__swiftmacro_x.swift:1:1: error: follows\nios/BUCS/A.swift:3:4: error: 100% wrong\nios/BUCS/A.swift:3:4: error: 100% wrong\n", encoding="utf-8")
            o = io.StringIO()
            with contextlib.redirect_stdout(o):
                real_iphone.errors(str(p))
        self.assertEqual(o.getvalue(), "::error title=2 wrong, 1 of 1::ios/BUCS/A.swift:3:4: error: 100%25 wrong%0A@__swiftmacro_x.swift:1:1: error: follows%0A\n")

    def test_when_it_runs(self):
        y = (ROOT / ".github/workflows/ios.yml").read_text(encoding="utf-8")
        self.assertIn('"ios/**"', y)
        self.assertIn('"!ios/shots"', y)                                       # its own pictures must not start it again
        self.assertNotRegex(y, r"--force|\s-f\s+origin|git push[^\n]*--delete")
        self.assertNotRegex(y, r"secrets\.")                                   # no certificate, no account
        for part in ("alone", "pc", "wifi"):
            self.assertRegex((ROOT / "ios/BUCSUITests/UseTests.swift").read_text(encoding="utf-8"), rf"(?i)func test{part}\(\)")


if __name__ == "__main__":
    unittest.main()
