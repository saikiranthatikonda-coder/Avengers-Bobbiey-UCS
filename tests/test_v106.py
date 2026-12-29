"""v10.6: the AI on the phone itself. The conversation and the download are tried in Java (android/test/ChatTest.java, PullTest.java), with the real models and on an
emulator (tools/real_android.py brain); here are the rules they are built by."""
import re
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
read = lambda *p: ROOT.joinpath(*p).read_text(encoding="utf-8")


class PhoneAI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "android" / "src").rglob("*.java")}
        cls.man, cls.cpp, cls.sh = read("android", "AndroidManifest.xml"), read("android", "native", "brain.cpp"), read("android", "native.sh")

    def test_every_model_is_pinned_and_free_to_use(self):
        m = re.findall(r'new M\("(\w+)", .*?"([\w.-]+/[\w.-]+)", "([0-9a-f]{40})", "([\w.-]+\.gguf)", (\d+)L, "([0-9a-f]{64})", (\d+),', self.src["Models.java"])
        self.assertEqual([x[0] for x in m], ["light", "standard", "best"])
        self.assertEqual(self.src["Models.java"].count("new M("), 3)
        self.assertTrue(all(3e8 < int(x[4]) < 3e9 for x in m))
        self.assertIn("Apache License 2.0", read("android", "notices.txt"))
        self.assertIn("The ggml authors", read("android", "notices.txt"))
        self.assertIn("notices.txt", read("android", "build.sh"))

    def test_the_engine_is_one_exact_version(self):
        self.assertRegex(self.sh, r"SHA=[0-9a-f]{40}")
        self.assertIn('rev-parse \'HEAD^{commit}\')" = "$SHA"', self.sh)
        self.assertIn("16 KB pages", self.sh)

    def test_it_only_talks(self):
        """What the model writes is shown and spoken. It never reaches an order, the PC, the internet or a file."""
        s = self.src["Main.java"]
        think = s[s.index("private void think("):s.index("private void aiHeard()")]
        self.assertNotRegex(think, r"Orders\.run|Net\.(?:post|ask|get)\(")
        self.assertEqual(set(re.findall(r"\b(?:order|toPc|think)\((\w+|\"[^\"]*\"),", think)), {"q", "on"})      # only what the person wrote themselves is asked or ordered
        for n in ("Mind.java", "Chat.java", "Engine.java"):
            self.assertNotRegex(self.src[n], r"\bNet\.|\bHere\.|\bOrders\.|URLConnection|Socket|SharedPreferences", n)
        self.assertRegex(think, r"claims = !Chat\.writes\(q\) && Chat\.claims\(all\)")
        self.assertIn("Nothing was done", think)

    def test_older_phones_can_still_install_the_app(self):
        """With code for 64-bit phones only, Android would refuse the whole app on the others."""
        self.assertIn("armeabi-v7a/libnone.so", self.sh)
        self.assertIn("armeabi-v7a/libnone.so", read("android", "build.sh"))
        self.assertIn("32 bit", self.src["Brain.java"])

    def test_the_engine_gets_strong_cores_and_finds_its_threads(self):
        """On a busy processor four threads were three times slower than two (measured in the emulator)."""
        self.assertIn("Context.BIND_AUTO_CREATE | Context.BIND_IMPORTANT", self.src["Brain.java"])
        self.assertIn("pace.took(", self.src["Mind.java"])
        self.assertIn("Brain.busy() ? 50", self.src["Orb.java"])

    def test_the_full_section_may_use_the_camera(self):
        """A web view refuses camera and microphone unless the app answers, and the app needs Android's permission for it."""
        full = self.src["Full.java"]
        self.assertIn("onPermissionRequest(PermissionRequest r)", full)
        self.assertIn("if (!own || isDestroyed()) { r.deny(); return; }", full)          # only the PC's own pages
        for p in ("CAMERA", "RECORD_AUDIO", "MODIFY_AUDIO_SETTINGS"):
            self.assertIn(f'"android.permission.{p}"', self.man)

    def test_health_and_crisis_are_not_left_to_a_small_model(self):
        main = self.src["Main.java"]
        self.assertIn("Chat.crisis(q)", main)
        self.assertEqual(main.count("grave("), 4)                                        # before the phone's orders, "ask my phone", and when the PC is off
        self.assertIn('if (!help) g.addView(Ui.button(this, "ASK ANYWAY"', main)
        self.assertIn("14416", main)
        self.assertIn("Chat.care(q)", main)
        self.assertIn("ACTION_DIAL", main)                                               # prepared, never called by itself
        self.assertNotIn("ACTION_CALL", main)

    def test_mobile_data_only_when_allowed(self):
        f = self.src["Fetch.java"]
        self.assertIn("mobile() ? JobInfo.NETWORK_TYPE_ANY : JobInfo.NETWORK_TYPE_UNMETERED", f)
        self.assertIn("if (!c && !mobile()", f)
        self.assertIn("Fetch.forget(m)", self.src["Brain.java"])                        # a deleted model does not come back by itself

    def test_what_is_said_is_not_kept(self):
        self.assertNotRegex(self.src["Brain.java"], r'edit\(\)\.putString\("(?!ai_model")')
        self.assertIn("in memory only", self.src["Brain.java"])
        self.assertNotRegex(self.cpp, r"fopen|ofstream|socket\(|connect\(")

    def test_a_question_cannot_pretend_to_be_a_mark(self):
        c = self.src["Chat.java"]
        self.assertIn("private int[] text(String s) { return Engine.tokens(s.getBytes(StandardCharsets.UTF_8), false, false); }", c)
        self.assertIn("join(mark(", c)

    def test_it_lives_in_its_own_process(self):
        self.assertRegex(self.man, r'android:name="\.Mind" android:exported="false" android:process=":mind"')
        self.assertIn('android:extractNativeLibs="true"', self.man)
        self.assertRegex(self.man, r'Fetch\$Job" android:exported="false" android:permission="android.permission.BIND_JOB_SERVICE"')
        self.assertRegex(self.man, r'Fetch\$Keep" android:exported="false" android:foregroundServiceType="dataSync"')

    def test_only_a_checked_file_gets_its_name(self):
        p = self.src["Pull.java"]
        self.assertLess(p.index("is.equals(sha)"), p.index("renameTo(to)"))
        self.assertEqual(p.count("renameTo("), 1)
        self.assertIn('equals("https")', p)

    def test_the_build_ends_on_a_mistake(self):
        b = read("android", "build.sh")
        for t in ("ChatTest", "PullTest"):
            self.assertRegex(b, rf"(?m)^java -cp .*{t}$")

    def test_the_published_app_carries_the_engine(self):
        apk = ROOT / "docs" / "releases" / "bucs-android.apk"
        if not apk.exists():
            self.skipTest("this copy has no app in it")
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import android_sign
        if tuple(map(int, android_sign.version(apk.read_bytes()).split("."))) < (10, 6, 0):
            self.skipTest("the published app is older")
        names = zipfile.ZipFile(apk).namelist()
        for abi in ("arm64-v8a", "x86_64"):
            for lib in ("brain", "llama", "ggml", "ggml-base", "c++_shared"):
                self.assertIn(f"lib/{abi}/lib{lib}.so", names)
        self.assertIn("lib/arm64-v8a/libggml-cpu-android_armv8.0_1.so", names)
        self.assertIn("assets/notices.txt", names)


if __name__ == "__main__":
    unittest.main()
