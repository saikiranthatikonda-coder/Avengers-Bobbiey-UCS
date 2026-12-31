"""v11 · FIND ANYTHING: small made-up files of every kind in a temp folder, what is never read, both ways of finding, and a clean goodbye."""
import asyncio
import os
import pathlib
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import finder  # noqa: E402

TOP = {"solar": 0, "sun": 0, "photovoltaic": 0, "boat": 1, "ship": 1}


async def fake_embed(texts, ask):
    """Two topics as two directions: enough to test the merging, no model involved."""
    out = []
    for t in texts:
        v = [.01] * 64
        for w, i in TOP.items():
            if w in t.lower():
                v[i] = 1.0
        out.append(v)
    return "fake", out


class Files(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.t.cleanup)
        T = pathlib.Path(self.t.name).resolve()
        self.d, self.db = T / "Papers", T / "f.db"
        self.d.mkdir()
        p = mock.patch.object(finder, "fits", lambda f: "" if pathlib.Path(f).is_dir() else "this folder does not exist")      # the temp folder lies in a system folder
        p.start()
        self.addCleanup(p.stop)

    def w(self, name, text):
        p = self.d / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def zip(self, name, parts):
        with zipfile.ZipFile(self.d / name, "w") as z:
            for k, v in parts.items():
                z.writestr(k, v)

    def office(self):
        self.zip("offer.docx", {"word/document.xml": '<w:document><w:p><w:r><w:t>Offer for </w:t></w:r><w:r><w:t>twelve panels</w:t></w:r></w:p><w:p><w:r><w:t>Warranty 25 years</w:t></w:r></w:p></w:document>'})
        self.zip("talk.pptx", {"ppt/slides/slide1.xml": "<a:p><a:r><a:t>Welcome</a:t></a:r></a:p>", "ppt/slides/slide2.xml": "<a:p><a:r><a:t>Batteries last ten years</a:t></a:r></a:p>"})
        self.zip("costs.xlsx", {"xl/workbook.xml": '<workbook><sheets><sheet name="Roof &amp; costs" sheetId="1" r:id="rId1"/></sheets></workbook>', "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>',
                               "xl/sharedStrings.xml": "<sst><si><t>Panel</t></si><si><r><t>Inver</t></r><r><t>ter</t></r></si></sst>",
                               "xl/worksheets/sheet1.xml": '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><v>4200</v></c></row><row r="9"><c r="A9" t="s"><v>1</v></c></row></sheetData></worksheet>'})

    async def ready(self, **kw):
        f = finder.Finder({}, self.db, **kw)
        self.assertTrue(f.pick(str(self.d))["ok"])
        await f.go()
        await f.task
        self.addCleanup(f.forget)
        return f

    def names(self, r):
        return [h["name"] for h in r["hits"]]

    def test_every_kind_with_its_place(self):
        self.office()
        self.w("notes.txt", "Meeting with Asha\n\nThe invoices for the roof are due on 14 January.\n")
        self.w("page.html", "<head><title>t</title></head><script>secretscript()</script><p>Wind &amp; weather</p>")
        self.w("hindi.md", "चालान संख्या 42")

        async def go():
            f = await self.ready()
            got = {}
            for q in ("invoice", "warranty", "batteries", "inverter", "wind", "secretscript", "चालान"):
                r = await f.search(q)
                got[q] = [(h["name"], h["where"]) for h in r["hits"]]
            return got
        g = asyncio.run(go())
        self.assertEqual(g["invoice"], [("notes.txt", "line 3")])
        self.assertEqual(g["warranty"], [("offer.docx", "")])
        self.assertEqual(g["batteries"], [("talk.pptx", "slide 2")])
        self.assertEqual(g["inverter"], [("costs.xlsx", "sheet Roof & costs, row 9")])
        self.assertEqual(g["wind"], [("page.html", "")])
        self.assertEqual(g["secretscript"], [])
        self.assertEqual(g["चालान"], [("hindi.md", "line 1")])

    def test_secrets_are_never_read(self):
        self.w("notes.txt", "The gate\npassword: tulip-9921\nCard 4111 1111 1111 1111 was used.\nThe garden is green.")
        for n in ("passwords.txt", ".env", "id_rsa", "wallet.dat", "my aadhaar.txt", "server.pem"):
            self.w(n, "tulip-9921 garden")
        self.w(".git/a.txt", "garden")
        self.w("tool/licensing.py", "garden")
        self.w("tool/main.py", "garden")
        self.w("tool/plan.txt", "garden")

        async def go():
            f = await self.ready()
            r = [self.names(await f.search(q)) for q in ("garden", "tulip-9921", "4111")]
            text = " ".join(x[0] for x in f.conn.execute("SELECT text FROM passage"))
            names = " ".join(str(x[0]) + str(x[1]) for x in f.conn.execute("SELECT path, name FROM file"))
            return r, text, names, f.public()["left"]
        r, text, names, left = asyncio.run(go())
        self.assertEqual(r, [["notes.txt"], [], []])
        self.assertNotIn("tulip", text)
        self.assertNotIn("4111", text)
        self.assertNotIn("passwords", names)                                       # not even the name is kept
        self.assertGreaterEqual(left["private"], 4)

    def test_a_password_in_plain_words_is_hidden_and_a_parcel_is_not(self):
        for t in ("pwd: hunter2x", "pw = hunter2x", "my wifi password is hunter2x", "Password hunter2x", "password - hunter2x", "PIN 4821", "PIN code: 4821", "Kennwort: hunter2x", "The gate opens with the PIN 4821 at night", "passwords are hunter2x and tulip9",
                  "MPIN: 4821", "mpin = 482150", "TPIN: 482113", "SIMPIN: 4821", "pincode: 4821", "PINCODE: 4821", "atm_pin: 4821", "ATM_PIN=4821", "card_pin: 482150", "my_otp: 482150", "PIN1: 4821", "PIN2 = 4821", "UPI PIN - 4821", "db_pwd: hunter2x", "pwd1: hunter2x", "Pin No: 4821", "PIN no. 4821",
                  "OTP 482150 for login", "Your OTP is 482150", "Passcode for the door 4821", "The PIN for the side gate is 4821", "passcode 4821"):
            h = finder.hide(t)
            self.assertNotRegex(h, "hunter2x|4821", t)
        for t in ("Shipping: 4200 rupees", "Opinion: 2026 was good", "The password policy was changed", "Forgot your password", "Token ring networks in 1994", "The password is required", "PWM = 40 percent", "The page says <img src=x onerror=window.PWN=1> here", "Office in Pune, PIN 411 001", "The secretary: Asha 2026",
                  "The top spin: 4200 turns", "Pinned: 4 notes", "The hotpot: 4 guests in 2026", "Pine wood: 4 metres", "Adopted: 2026 rules", "The invoice is due on 12 January. Amount 48,200 rupees; paid: no. Thank you!"):
            self.assertEqual(finder.hide(t), t)
        self.assertEqual(finder.hide("Dear 2026 guest. The PIN: 4821. Come in."), "Dear 2026 guest. [hidden] Come in.")

    def test_password_lists_by_every_name(self):
        for n in ("passwordlist.txt", "PasswordList.xlsx", "mypasswords.txt", "gmailpassword.txt", "accountpasswords.csv", "logins.txt", "MyPins.docx", "key.txt", "keys.txt", "wifi key.txt", "my keys.docx", "MyKeys.docx", "license keys.txt", "licence_key.txt", "BitLocker key.txt", "creds.txt"):
            self.assertTrue(finder.private(n), n)
        for n in ("compass.txt", "opinions.md", "shipping.csv", "passenger list.xlsx", "tokenisation-essay.pdf", "monkey.txt", "keynote.pptx", "keyboard shortcuts.md", "turkey 2026.docx", "Key findings 2026.docx", "KeyPoints.docx", "sacred songs.txt"):
            self.assertFalse(finder.private(n), n)

    def test_links_and_cloud_files_are_left_alone(self):
        self.w("a.txt", "garden")
        self.w("cloud.txt", "garden")
        real = finder._in_cloud
        states = lambda: {pathlib.Path(p).name: s for p, _, _, s in finder.walk(str(self.d))}      # noqa: E731
        size = (self.d / "cloud.txt").stat().st_size
        self.w("a.txt", "garden and more")
        with mock.patch.object(finder, "_in_cloud", lambda st: st.st_size == size):
            self.assertEqual(states(), {"a.txt": "", "cloud.txt": "cloud"})                   # reading it would download it
        with mock.patch.object(finder, "_elsewhere", lambda st: st.st_size == size):
            self.assertEqual(states(), {"a.txt": ""})
        self.assertTrue(real(mock.Mock(st_file_attributes=0x400000)))
        self.assertTrue(finder._elsewhere(mock.Mock(st_reparse_tag=0xA0000003)))

    def test_a_folder_in_a_folder_is_searched_once(self):
        self.w("in/a.txt", "garden")
        f = finder.Finder({}, self.db)
        self.addCleanup(f.forget)
        self.assertTrue(f.pick(str(self.d / "in"))["ok"])
        self.assertTrue(f.pick(str(self.d))["ok"])                                             # the bigger one takes its place
        self.assertEqual([x["path"] for x in f.folders()], [str(self.d)])
        self.assertFalse(f.pick(str(self.d / "in"))["ok"])

    def test_changed_and_removed_files(self):
        a, _ = self.w("a.txt", "red tulips"), self.w("b.txt", "blue tulips")

        async def go():
            f = await self.ready()
            os.remove(a)
            self.w("b.txt", "yellow roses are here now")
            await f.go()
            await f.task
            return self.names(await f.search("tulips")), self.names(await f.search("roses"))
        self.assertEqual(asyncio.run(go()), ([], ["b.txt"]))

    def test_a_broken_file_is_counted_and_harmless(self):
        self.w("broken.docx", "no zip")
        self.w("fine.txt", "roses")

        async def go():
            f = await self.ready()
            return self.names(await f.search("roses")), f.public()["left"]
        self.assertEqual(asyncio.run(go()), (["fine.txt"], {"bad": 1}))

    def test_words_and_meaning_are_merged(self):
        self.w("a.txt", "Solar roof")
        self.w("b.txt", "Photovoltaic plant")
        self.w("c.txt", "The ship is late")

        async def go():
            f = await self.ready(embed=fake_embed)
            return await f.search("solar")
        r = asyncio.run(go())
        self.assertEqual([(h["name"], h["by"]) for h in r["hits"]], [("a.txt", "both"), ("b.txt", "meaning")])

    def test_without_a_model_it_says_words_only(self):
        self.w("a.txt", "Solar roof")

        async def none(texts, ask):
            return None

        async def go():
            f = await self.ready(embed=none)
            r = await f.search("solar")
            return self.names(r), r["model"], f.public()["meaning"]
        self.assertEqual(asyncio.run(go()), (["a.txt"], "", 0))

    def test_strange_questions_do_not_break_the_search(self):
        self.w("a.txt", "Solar roof")

        async def go():
            f = await self.ready()
            return [(await f.search(q))["ok"] for q in ("AND OR (", '"solar', "solar*", "NEAR(", "-- ;", "a" * 900)]
        self.assertTrue(all(asyncio.run(go())))

    def test_the_folder_and_the_index_go(self):
        self.w("a.txt", "Solar roof")

        async def go():
            f = await self.ready()
            await asyncio.to_thread(f.leave, str(self.d))
            left = f.conn.execute("SELECT COUNT(*) FROM passage").fetchone()[0] if f.conn else 0
            await asyncio.to_thread(f.forget)
            return left
        self.assertEqual(asyncio.run(go()), 0)
        self.assertEqual(list(self.db.parent.glob("f.db*")), [])

    def test_nothing_of_a_folder_that_was_taken_away_stays_on_the_disk(self):
        other = self.d.parent / "Kept"
        other.mkdir()
        (other / "k.txt").write_text("The meadow stays", encoding="utf-8")
        for i in range(60):
            self.w(f"a{i}.txt", f"The zanzibarquokka agreement number {i} " + "about the roof " * 40)

        async def go():
            f = await self.ready()
            f.pick(str(other))
            await f.go()
            await f.task
            here = any(b"zanzibarquokka" in p.read_bytes() for p in self.db.parent.glob("f.db*") if not p.name.endswith("-shm"))
            self.assertTrue((await asyncio.to_thread(f.leave, str(self.d)))["ok"])
            left = [p.name for p in self.db.parent.glob("f.db*") if not p.name.endswith("-shm") and b"anzibarquokk" in p.read_bytes()]
            return here, left, self.names(await f.search("meadow"))
        self.assertEqual(asyncio.run(go()), (True, [], ["k.txt"]))

    def test_only_a_hit_can_be_shown(self):
        self.w("a.txt", "Solar roof")
        seen = []

        async def go():
            f = await self.ready(show=lambda p: seen.append(str(p)) or True)
            h = (await f.search("solar"))["hits"][0]
            return f.reveal(h["id"])["ok"], f.reveal(99999)["ok"]
        self.assertEqual(asyncio.run(go()), (True, False))
        self.assertTrue(seen[0].endswith("a.txt"))


class Folders(unittest.TestCase):
    def test_folders_that_are_refused(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(finder.fits(str(pathlib.Path(t) / "none")))
        self.assertTrue(finder.fits(""))
        self.assertTrue(finder.fits("relative"))
        self.assertTrue(finder.fits(str(ROOT)))
        self.assertTrue(finder.fits(str(pathlib.Path.home())))
        self.assertTrue(finder.fits(str(pathlib.Path.home().parent)))              # it holds the home folder, and those of the others
        self.assertTrue(finder.fits(pathlib.Path(ROOT).anchor))

    def test_how_a_model_wants_to_be_spoken_to(self):
        self.assertEqual(finder.spoken("nomic-embed-text:latest", "x", True), "search_query: x")
        self.assertEqual(finder.spoken("nomic-embed-text", "x", False), "search_document: x")
        self.assertTrue(finder.spoken("qwen3-embedding:0.6b", "x", True).startswith("Instruct: "))
        self.assertEqual(finder.spoken("qwen3-embedding:0.6b", "x", False), "x")


if __name__ == "__main__":
    unittest.main()
