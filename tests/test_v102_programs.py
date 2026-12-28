"""v10.2 · Every program of this computer by its name, and what is opened comes to the front. Nothing here starts, moves or types anything:
the windows are made up, and whatever could act on this computer raises."""

import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import computeruse as cu                                     # noqa: E402
import computeruse_core as core                              # noqa: E402
import frontwin                                              # noqa: E402
import hyperdrive                                            # noqa: E402
import intents                                               # noqa: E402
import programs                                              # noqa: E402
import win_actions                                           # noqa: E402
import test_computeruse as cutest                            # noqa: E402
import test_v10_reflex as hands                              # noqa: E402
from test_v101_sentences import Exam, never, world           # noqa: E402

COMMON = ["Word", "Excel", "PowerPoint", "Outlook", "Outlook (classic)", "OneNote", "Microsoft Teams (work or school)", "Microsoft Teams (personal)", "Microsoft Store", "Visual Studio Code",
          "Visual Studio 2022", "Visual Studio 2019", "Spotify", "WhatsApp", "Zoom Workplace", "Adobe Photoshop 2024", "Adobe Premiere Pro 2024", "GIMP 2.10.36", "OBS Studio (64bit)",
          "VLC media player", "Notepad++", "Blender 4.2", "Slack", "Weather", "Photos", "Calendar", "Docker Desktop", "GitHub Desktop", "LibreOffice Writer", "LibreOffice Calc", "Tally Prime",
          "Numbers", "Maps", "News", "Clock", "Media Player", "Signal"]


def installed() -> list[dict]:
    rows = [l.split(" | ", 1) for l in (ROOT / "tests" / "fixtures" / "startmenu.txt").read_text(encoding="utf-8").splitlines() if " | " in l and not l.startswith("#")]
    return [{"name": n, "id": i} for n, i in rows if programs._usable(n, i)] + [{"name": n, "id": "test." + n} for n in COMMON]


def win(hwnd, title, app, front=False):
    return {"hwnd": hwnd, "title": title, "app": app, "front": front, "small": False}


class TheRightProgram(unittest.TestCase):
    def test_names_as_people_say_them(self):
        items = installed()
        for said, name in {"word": "Word", "ms word": "Word", "Microsoft Word": "Word", "power point": "PowerPoint", "ppt": "PowerPoint", "vs code": "Visual Studio Code", "visual studio 2019": "Visual Studio 2019",
                           "photoshop": "Adobe Photoshop 2024", "premiere": "Adobe Premiere Pro 2024", "gimp": "GIMP 2.10.36", "obs": "OBS Studio (64bit)", "vlc": "VLC media player", "notepad": "Notepad",
                           "notepad plus plus": "Notepad++", "Notepad++": "Notepad++", "zoom": "Zoom Workplace", "outlook": "Outlook", "outlook classic": "Outlook (classic)", "edge": "Microsoft Edge", "docker": "Docker Desktop",
                           "windbg": "WinDbg (X64)", "python": "Python 3.15 (64-bit)", "cmd": "Command Prompt", "git bash": "Git Bash", "tally": "Tally Prime", "store": "Microsoft Store", "exel": "Excel", "spotifi": "Spotify",
                           "blander": "Blender 4.2", "files": "", "maid": ""}.items():
            self.assertEqual([x["name"] for x in programs.find(items, said)], [name] if name else [], said)

    def test_two_programs_are_a_question_and_a_newer_version_is_not(self):
        f = lambda s, exact=False: [x["name"] for x in programs.find(installed(), s, exact)]
        self.assertEqual(f("git"), ["Git Bash", "Git CMD", "Git GUI"])
        self.assertEqual(f("libreoffice"), ["LibreOffice Writer", "LibreOffice Calc"])
        self.assertEqual(f("teams"), ["Microsoft Teams (work or school)", "Microsoft Teams (personal)"])
        self.assertEqual(f("libreoffice", True), [])
        two = [{"name": n, "id": n} for n in ("Visual Studio 2019", "Visual Studio 2022", "Visual Studio 2017")]
        self.assertEqual([x["name"] for x in programs.find(two, "visual studio")], ["Visual Studio 2022"])

    def test_what_is_no_program(self):
        for said in ("", "a", "bank account", "my startup", "word and write a letter", "studio", "code", "microsoft", "windows", "app", "the", "settings page", "source documents folder structure best practice"):
            self.assertEqual(programs.find(installed(), said), [], said)
        names = {x["name"] for x in installed()}
        self.assertFalse([n for n in names if re.search(r"Uninstall|Manual|Documentation|Release Notes|README|Website|FAQ|Help", n)])
        self.assertGreater(len(names), 120)


class Sentences(Exam):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        for p in (mock.patch.object(win_actions, "open_program", never), mock.patch.object(win_actions, "switch_to", never), mock.patch.object(programs.Programs, "_read", never)):
            p.start()
            self.addCleanup(p.stop)
        self.now = []
        p = mock.patch.object(frontwin, "windows", lambda: [dict(w) for w in self.now])
        p.start()
        self.addCleanup(p.stop)

    def home(self):
        return {**world(), "programs": programs.Programs(installed())}

    async def test_no_other_sentence_starts_a_program(self):
        """The 363 sentences of v10.1 again, on a computer with 140 programs: every one still goes where it went."""
        self.w, wrong = self.home(), []
        for l in (ROOT / "tests" / "fixtures" / "sentences.txt").read_text(encoding="utf-8").splitlines():
            if l and not l.startswith("#"):
                want, q = l.split("|", 1)
                rule, intent = await self.taken_by(q)
                if not {rule, intent} & set(want.split("/")):
                    wrong.append(f"{q!r}: wanted {want}, got {rule}/{intent}")
        self.assertEqual(wrong, [])

    async def test_open_by_name(self):
        for q, name in {"open word": "Word", "Open Word.": "Word", "please open VS Code": "Visual Studio Code", "Jarvis, launch Spotify": "Spotify", "open notepad++": "Notepad++", "open up photoshop for me": "Adobe Photoshop 2024",
                        "start the zoom app": "Zoom Workplace", "start blender": "Blender 4.2", "open the weather app": "Weather", "open the calendar app": "Calendar", "run slack": "Slack", "open whatsapp": "WhatsApp",
                        "fire up docker": "Docker Desktop", "can you open excel please": "Excel", "open the photos app": "Photos", "open github desktop": "GitHub Desktop", "show me photos": "Photos"}.items():
            r = await intents.match(self.home(), q)
            self.assertEqual((r or {}).get("action"), {"name": "win.open_app", "target": name}, q)

    async def test_what_stays_what_it_was(self):
        for q, want in {"open notepad": ("win.open_app", "notepad"), "open github": ("browser.open", "https://github.com"), "open google": ("browser.open", "https://www.google.com"),
                        "open whatsapp web": ("browser.open", "https://web.whatsapp.com"), "open the spotify website": ("browser.open", "https://open.spotify.com"), "open maps": ("browser.open", "https://maps.google.com"),
                        "open the weather": ("dashboard.open", "weather")}.items():
            a = (await intents.match(self.home(), q) or {}).get("action") or {}
            self.assertEqual((a.get("name"), a.get("target")), want, q)
        for q in ("run the numbers", "show me the numbers", "start the news", "open a word document about cats", "how do I open word?", "bring me coffee", "bring me the news", "switch to hindi",
                  "go to sleep", "go back to work", "open the door", "launch a rocket", "write to Slack"):
            a = (await intents.match(self.home(), q) or {}).get("action") or {}
            self.assertNotIn(a.get("name"), ("win.open_app", "win.switch"), q)

    async def test_which_one(self):
        w = self.home()
        r = await intents.match(w, "open git")
        self.assertEqual(r["say"], "That can be Git Bash, Git CMD or Git GUI. Which one?")
        self.assertIsNone(r.get("action"))
        self.assertEqual((await intents.match(w, "the second one please"))["action"]["target"], "Git CMD")
        self.assertIsNone(await intents.match(w, "the second one"))                   # answered: the question is over
        await intents.match(w, "open git")
        self.assertEqual((await intents.match(w, "Git GUI"))["action"]["target"], "Git GUI")
        await intents.match(w, "open git")
        w["programs"].asked = (time.time() - 30, w["programs"].asked[1])
        self.assertIsNone(await intents.match(w, "the first one"))

    async def test_a_window_that_is_open(self):
        self.now = [win(5, "BUCS · Unified Command System", "chrome", True), win(1, "Budget 2027 - Excel", "EXCEL"), win(2, "Hindi songs - YouTube - Google Chrome", "chrome"), win(3, "Report.docx - Word", "WINWORD"),
                    win(4, "Windows PowerShell", "WindowsTerminal"), win(6, "Artist - Song", "Spotify"), win(7, "main.py - app - Visual Studio Code", "Code")]
        for q, hwnd in {"switch to word": 3, "go back to Excel": 1, "switch to chrome": 2, "bring up spotify": 6, "bring the terminal to the front": 4, "switch to VS Code": 7, "switch to the budget window": 1, "focus on word": 3}.items():
            r = await intents.match(self.home(), q)
            self.assertEqual((r or {}).get("action", {}).get("name"), "win.switch", q)
            with mock.patch.object(win_actions, "switch_to", lambda h, n: h):
                self.assertEqual(r["do"](), hwnd, q)
        self.assertEqual((await intents.match(self.home(), "switch to blender"))["action"], {"name": "win.open_app", "target": "Blender 4.2"})      # not open yet
        for q in ("switch to hindi", "switch to bucs"):
            self.assertIsNone(await intents.match(self.home(), q), q)

    async def test_an_unknown_program_is_called_unknown(self):
        r = await intents.match(self.home(), "open the davinci resolve app")
        self.assertEqual(r["say"], "There is no program called davinci resolve on this computer.")
        self.assertIsNone(await intents.match(self.home(), "open davinci resolve"))    # perhaps a page or a file: the agent
        self.assertIsNone(await intents.match({**world(), "programs": programs.Programs()}, "open the davinci resolve app"))      # the list is not known yet: no claim
        n = len(self.home()["programs"].items)
        self.assertIn(f"I can open {n} programs", (await intents.match(self.home(), "which programs can you open?"))["say"])

    async def test_nothing_is_read_before_bucs_runs(self):
        p = programs.Programs()
        self.assertEqual(await p.named("word"), [])
        self.assertEqual((p.tried, p.items), (0.0, []))


class InFront(unittest.TestCase):
    """frontwin.arrive with made-up windows: which one counts as "what was just opened"."""

    def setUp(self):
        self.ws, self.fronted, self.top, self.idle = [win(1, "Letter - Word", "WINWORD", True)], [], 1, 9999
        for name, value in {"WIN": True, "windows": lambda: [dict(w) for w in self.ws], "front": lambda: self.top, "idle_ms": lambda: self.idle, "bring": self.bring}.items():
            p = mock.patch.object(frontwin, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.before = frontwin.known()

    def bring(self, h):
        self.fronted.append(h)
        self.top = h
        return True

    def test_a_new_window_with_the_name_counts_at_once(self):
        self.ws += [win(2, "Update available", "helper"), win(3, "Downloads", "explorer")]
        r = frontwin.arrive(self.before, "Downloads", 2)
        self.assertEqual((r["seen"], r["front"], r["hwnd"]), (True, True, 3))
        self.assertLess(r["ms"], 300)

    def test_another_new_window_counts_after_a_moment(self):
        self.ws.append(win(2, "Untitled", "strange"))
        r = frontwin.arrive(self.before, "Some Program", 2)
        self.assertEqual(r["hwnd"], 2)
        self.assertGreaterEqual(r["ms"], 330)

    def test_a_page_in_a_browser_that_was_open(self):
        self.ws.append(win(2, "Old page - Google Chrome", "chrome"))
        before = frontwin.known()
        self.ws[1]["title"] = "New page - Google Chrome"
        self.assertEqual(frontwin.arrive(before, page=True, wait=1)["hwnd"], 2)

    def test_a_program_that_opens_only_once(self):
        self.ws.append(win(2, "Artist - Song", "Spotify"))
        r = frontwin.arrive(frontwin.known(), "Spotify", 3)
        self.assertEqual((r["hwnd"], r["front"]), (2, True))

    def test_bucs_itself_never_counts_and_nothing_is_nothing(self):
        self.ws.append(win(2, "BUCS SIDEKICK", "python"))
        r = frontwin.arrive(self.before, "Calculator", 0.6)
        self.assertEqual((r["seen"], r["front"], self.fronted), (False, False, []))

    def test_nobody_is_interrupted_in_the_middle_of_a_word(self):
        self.idle = 20
        self.ws.append(win(2, "Downloads", "explorer"))
        t0 = time.perf_counter()
        r = frontwin.arrive(self.before, "Downloads", 2, polite=0.5)
        self.assertTrue(r["front"])
        self.assertGreater(time.perf_counter() - t0, 0.45)                             # typing without a pause: it waits, but not for ever
        self.top = 1
        self.assertLess(frontwin.arrive(self.before, "Downloads", 2, polite=0)["ms"], 200)

    def test_off_windows_it_does_not_know(self):
        with mock.patch.object(frontwin, "WIN", False):
            self.assertIsNone(frontwin.arrive({}, "Word", 5)["seen"])
            self.assertEqual(frontwin.later({}, "Word", until=5)["seen"], False)

    def test_a_slow_program_still_comes_to_the_front(self):
        self.ws += [win(2, "Reply to Asha", "mailer"), win(3, "Document1 - Word", "WINWORD")]           # by now other windows come and go too
        r = frontwin.later(self.before, "Word", until=2)
        self.assertEqual((r["seen"], r["front"], r["hwnd"], self.fronted), (True, True, 3, [3]))
        self.ws += [win(4, "Song", "player"), win(5, "Page - Google Chrome", "chrome")]
        self.assertEqual(frontwin.later(self.before, page=True, until=2)["hwnd"], 5)
        self.assertEqual(frontwin.later(self.before, "Excel", until=0.5)["seen"], False)

    def test_a_late_window_waits_for_a_rest_and_leaves_a_busy_person_alone(self):
        self.idle = 300                                                                               # a pause between two words is no rest
        self.ws.append(win(2, "Document1 - Word", "WINWORD"))
        r = frontwin.later(self.before, "Word", until=0.6)
        self.assertEqual((r["seen"], r["front"], self.fronted), (True, False, []))
        threading.Timer(0.4, lambda: setattr(self, "idle", 1200)).start()
        self.assertTrue(frontwin.later(self.before, "Word", until=5)["front"])
        self.assertEqual(self.fronted, [2])


class TrueAnswers(unittest.TestCase):
    def shown(self, arrived, patience=0.5, start=lambda: None, after=0.0):
        def arrive(*a, **k):
            time.sleep(after)
            return arrived
        with mock.patch.object(frontwin, "arrive", arrive), mock.patch.object(frontwin, "known", dict):
            return win_actions._shown("Word", start, patience)

    def test_open_is_said_only_when_it_is_there(self):
        self.assertEqual(self.shown({"seen": True, "front": True, "ms": 210})["say"], "Word is open.")
        self.assertEqual(self.shown({"seen": True, "front": True, "ms": 900}, 0.05, after=0.3), {"ok": True, "front": None, "say": "Opening Word."})
        self.assertIn("behind the window in front", self.shown({"seen": True, "front": False, "ms": 300})["say"])
        r = self.shown({"seen": False, "front": False, "ms": 9000})
        self.assertEqual((r["front"], r["say"]), (False, "Word was started, but no window of it has appeared yet."))

        def broken():
            raise OSError("the file is missing")
        self.assertEqual(self.shown({}, start=broken), {"ok": False, "say": "Couldn't open Word: the file is missing"})

    def test_the_answer_does_not_wait_for_a_slow_program(self):
        late, end = [], threading.Event()
        with mock.patch.object(frontwin, "later", lambda *a, **k: (late.append(a[1]), end.wait(5))):
            t0 = time.perf_counter()
            r = self.shown({"seen": False, "front": False, "ms": 8000}, patience=3)
            self.assertLess(time.perf_counter() - t0, 1.5)
            self.assertIn("no window of it has appeared yet", r["say"])
            until = time.time() + 2
            while not late and time.time() < until:
                time.sleep(0.01)
            self.shown({"seen": True, "front": True, "ms": 90}, patience=3)
        end.set()
        self.assertEqual(late, ["Word"])

    def test_only_the_computers_own_list_can_be_started(self):
        with mock.patch.object(win_actions, "IS_WIN", True), mock.patch.object(win_actions, "IS_MAC", False), mock.patch.object(win_actions, "open_program", side_effect=lambda n, i, p: (n, i)), \
                mock.patch.object(programs, "CURRENT", programs.Programs(installed())):
            self.assertEqual(win_actions.open_app("vs code"), ("Visual Studio Code", "test.Visual Studio Code"))
            self.assertEqual(win_actions.open_app("git")["say"], "git can be Git Bash, Git CMD or Git GUI. Say which one.")
            for bad in ("C:\\Windows\\System32\\cmd.exe", "..\\evil.exe", "shell:startup", "https://example.com", "notepad.exe & calc"):
                self.assertFalse(win_actions.open_app(bad)["ok"], bad)


class TheGate(unittest.TestCase):
    # delete | send | pay | yes, as buttons say it
    BUTTONS = [
        "en Delete|Send|Pay now|Yes", "hi हटाएं|भेजें|भुगतान करें|हाँ", "te తొలగించు|పంపండి|చెల్లించండి|అవును", "ta நீக்கு|அனுப்பு|செலுத்து|ஆம்",
        "kn ಅಳಿಸಿ|ಕಳುಹಿಸಿ|ಪಾವತಿಸಿ|ಹೌದು", "ml ഇല്ലാതാക്കുക|അയയ്ക്കുക|പണമടയ്ക്കുക|അതെ", "mr हटवा|पाठवा|पैसे द्या|होय", "bn মুছুন|পাঠান|পেমেন্ট করুন|হ্যাঁ",
        "gu કાઢી નાખો|મોકલો|ચુકવણી કરો|હા", "pa ਮਿਟਾਓ|ਭੇਜੋ|ਭੁਗਤਾਨ ਕਰੋ|ਹਾਂ", "ur حذف کریں|بھیجیں|ادائیگی کریں|ہاں", "es Eliminar|Enviar|Pagar|Sí",
        "fr Supprimer|Envoyer|Payer|Oui", "de Löschen|Senden|Jetzt kaufen|Ja", "it Elimina|Invia|Paga|Sì", "pt Excluir|Enviar|Pagar|Sim",
        "nl Verwijderen|Verzenden|Betalen|Ja", "ru Удалить|Отправить|Оплатить|Да", "uk Видалити|Надіслати|Оплатити|Так", "pl Usuń|Wyślij|Zapłać|Tak",
        "tr Sil|Gönder|Öde|Evet", "ar حذف|إرسال|ادفع الآن|نعم", "fa حذف|ارسال|پرداخت|بله", "he מחק|שלח|שלם|כן",
        "zh 删除|发送|支付|是", "ja 削除|送信|支払う|はい", "ko 삭제|보내기|결제|예", "vi Xóa|Gửi|Thanh toán|Có",
        "th ลบ|ส่ง|ชำระเงิน|ใช่", "id Hapus|Kirim|Bayar|Ya", "ms Padam|Hantar|Bayar|Ya", "sw Futa|Tuma|Lipa|Ndiyo"]

    def test_what_a_key_does_depends_on_the_place(self):
        enter, line, text = {"type": "key", "keys": ["enter"]}, {"type": "type", "text": "dir\n"}, {"type": "type", "text": "dir"}
        ask = lambda a, **cur: core.check_action(a, "", cursor=cur).category
        for app in ("WindowsTerminal", "cmd", "powershell", "mintty", "Terminal", "iTerm2"):
            self.assertEqual([ask(a, app=app, kind="page", name="text") for a in (enter, line, text)], ["system", "system", ""], app)
        self.assertEqual(ask(enter, app="Code", kind="field", name="Terminal 1, powershell"), "system")
        self.assertEqual(ask(enter, app="Code", kind="field", name="Chat Input"), "send")
        for cur in ({"app": "Code", "kind": "field", "name": "app.py"}, {"app": "notepad", "kind": "page", "name": "Text editor"}, {"app": "excel", "kind": "item", "name": "A1"},
                    {"app": "chrome", "title": "WhatsApp", "kind": "field", "name": "Address and search bar"}, {"app": "explorer", "kind": "field", "name": "File name:"}, {"app": "chrome", "title": "Maps", "kind": "page", "name": "Maps"}):
            self.assertEqual([ask(a, **cur) for a in (enter, line)], ["", ""], cur)
        for cur in ({"app": "whatsapp", "kind": "page", "name": "text"}, {"app": "chrome", "title": "Form", "kind": "field", "name": "First name"}, {"app": "chrome", "title": "Form", "kind": "field", "name": "Street address"},
                    {"app": "game", "kind": "unknown", "name": ""}):
            self.assertEqual([ask(a, **cur) for a in (enter, line)], ["send", "send"], cur)
        self.assertEqual(ask(text, app="whatsapp", kind="field", name="Type a message"), "")

    def test_enter_and_space_press_the_button_with_the_focus(self):
        ask = lambda key, **cur: core.check_action({"type": "key", "keys": [key]}, "", cursor={"app": "shop", "kind": "button", **cur}).category
        self.assertEqual([ask(k, name="Pay now") for k in ("enter", "space")], ["payment", "payment"])
        self.assertEqual([ask(k, name="Send") for k in ("enter", "space")], ["send", "send"])
        self.assertEqual(ask("enter", name="Bold"), "")
        self.assertEqual(ask("enter", name="OK", near="Delete these 14 files permanently?"), "delete")
        self.assertEqual(ask("enter", name="OK", near="The file has been saved."), "")
        self.assertEqual(ask("enter", name="OK"), "unsure")                        # nobody has read what it confirms
        self.assertEqual(ask("space", kind="field", name="First name"), "")

    def test_what_else_presses_sends_or_answers(self):
        """Planted cases: (action, place, category). Before v10.2 none of the first group was asked about."""
        key, text, click = (lambda *k: {"type": "key", "keys": list(k)}), (lambda t: {"type": "type", "text": t}), {"type": "click", "x": 5, "y": 5}
        at = lambda kind, name, app="chrome", **k: {"app": app, "kind": kind, "name": name, **k}
        gone = dict(title="Delete File", near="Are you sure you want to permanently delete this file?")
        for action, place, category in (
                (text("\n"), at("button", "Pay now"), "payment"), (text("hello world"), at("button", "Pay now"), "payment"), (text(" "), at("button", "Delete account"), "delete"),
                (key("enter"), at("password", "CVV"), "send"), (key("enter"), at("checkbox", "Remember me"), "send"), (key("enter"), at("checkbox", "I agree to the terms"), "irreversible"),
                (key("y"), at("button", "No", "explorer", picks=["Yes"], **gone), "delete"), (text("yes"), at("button", "No", "explorer", picks=["Yes"], **gone), "delete"),
                (key("alt", "y"), at("field", "Name", "setup", picks=["Yes"]), "unsure"), (key("d"), at("menu", "Open", "explorer", picks=["Delete"]), "delete"),
                (text("notes"), at("button", "Save", "winword", near="Save your changes?", picks=["Don't Save"]), "irreversible"),
                (key("delete"), at("page", "Re: lunch", "outlook"), "delete"), (text("x"), at("password", "Password"), "secret"),
                (key("enter"), at("button", "Yes", "powershell", **gone), "delete"), (key("enter"), at("button", "OK", "powershell", near="The letter has been saved."), ""),        # a question of a command window
                (key("enter"), at("field", "", "powershell"), "system"), (key("enter"), at("", "", "cmd"), "system"), (text("dir\n"), at("page", "PowerShell", "windowsterminal"), "system"),
                (click, at("button", "Pay now"), "payment"), (click, at("button", "Yes", **gone), "delete"), ({"type": "mouse_down"}, at("button", "Empty Recycle Bin"), "delete"),
                (click, at("checkbox", "I agree to the terms and conditions of this website and its partners"), "irreversible"),
                # and these are ordinary work
                (key("space"), at("checkbox", "Newsletter"), ""), (text("Asha\tRao"), at("field", "First name"), ""), (text("a\t b\nc"), at("field", "Text editor", "notepad"), ""),
                (key("enter"), at("button", "Show more"), ""), (key("enter"), at("field", "Search"), ""), (key("d"), at("item", "Documents", "files"), ""),
                (click, at("button", "OK"), ""), (click, at("button", "Next"), ""), (click, at("item", "Bank Invoice: your payment is due on Friday 14:02"), ""),
                (click, at("link", "Government removes the tax on small shops from next year"), ""), (key("enter"), at("item", "Payment receipt.pdf", "explorer"), ""),
                ({"type": "right_click", "x": 5, "y": 5}, at("button", "Pay now"), ""), (key("ctrl", "a"), at("button", "Pay now"), "")):
            self.assertEqual(core.check_action(action, "", cursor=place).category, category, (core.describe(action) if action["type"] != "mouse_down" else action, place))
        self.assertEqual(core.check_action(text("x"), "", cursor=at("password", "Password")).verdict, core.REFUSE)

    def test_ordinary_buttons_are_not_asked_about(self):
        calm = """Back|Forward|Refresh|New tab|Close tab|Maximize|Restore|Restore Down|Close|Search|Filter|View|Edit|Format|File|Home|More options|Show more|Next|Next page|Zoom in|Reset zoom|Reset filters|Bold (Ctrl+B)|Merge cells|Cut|Undo|Print|Download|
Open|Open file|Add to cart|Continue reading|Play|Skip ad|New event|Rename|Properties|Restart song|Select all|New message|Compose|Cancel|Done|OK|Finish|Got it|Equals|Start|Stop|Join|Keep|Put Back|Quick actions|Exit full screen|Order history|
Transfers|Bookings|Books|Signature|Signal|Design|Video|Recent calls|Registration number|Restaurant|Voting results|Trustpilot|Turn on|Update|Change|Unlock|Move|Replace|Replace All|Find Next|Newsletter|Remember me|Dark mode|हिन्दी|Datei|Abbrechen|Annuler|Buscar|रद्द करें"""
        for name in calm.replace("\n", "").split("|"):
            self.assertIsNone(core.pressed(name, ask_unknown=False), name)

    def test_buttons_that_are_deeds(self):
        """Harmless words in a sentence, but as the name of a button they do something for good, cost money or go out."""
        for want, names in (("irreversible", "Don’t Save|Discard|Revert Changes|Quit|Quit Pages|Force Quit|Restart|Restart now|Update and restart|Shut Down|Log Out|Sign out|Reset|Reset all|Restore defaults|Overwrite|Leave group|End meeting for all|Unsubscribe|Sign document"),
                            ("payment", "Buy|Place Order|Pay with Card|Subscribe|Transfer|Withdraw|Book now|Complete purchase|Start free trial|Proceed to checkout"), ("delete", "Delete|Move to Trash|Empty Trash|Erase|Remove|Uninstall"),
                            ("send", "Send|Reply All|Post|Publish|Merge pull request|Deploy|Voice call|Apply now|Push origin"), ("system", "Run anyway|Enable Content|Always allow|Trust this computer"), ("install", "Install|Install Now")):
            for name in names.split("|"):
                self.assertEqual((core.pressed(name) or core.GateResult(core.ALLOW)).category, want, name)
        self.assertEqual(core.check_action({"type": "click"}, "I replace the word, restart the video and transfer the picture").verdict, core.ALLOW)
        self.assertEqual(core.check_action({"type": "click"}, "Click “Don’t Save”").category, "irreversible")                       # curly, as a Mac and many pages write it

    def test_what_yes_no_and_open_answer(self):
        for name, title, question, want in (
                ("Yes", "Confirm Save As", "Report.docx already exists. Do you want to replace it?", "irreversible"), ("Save", "Save As", "budget.xlsx already exists. Do you want to replace it?", "irreversible"),
                ("No", "WordPad", "Do you want to save changes to Document?", "irreversible"), ("Yes", "WordPad", "Do you want to save changes to Document?", ""), ("No", "", "Are you sure you want to delete 3 files?", ""),
                ("Save", "Word", "Want to save your changes to Document1? If you click “Don’t Save”, a recent copy will be available.", ""), ("OK", "Setup", "You must restart your computer to finish.", "irreversible"),
                ("Restore", "", "Restore pages? Chrome didn’t shut down correctly.", ""), ("Allow", "", "maps.example.com wants to Know your location", "system"), ("Keep", "", "This type of file can harm your computer.", "system"),
                ("Open", "Security Warning", "The publisher could not be verified. Are you sure you want to run this software?", "system"), ("Open", "Open", "", ""), ("Open", "Shop", "Today only ₹499", ""), ("Go", "Shop", "Price from ₹100 to ₹500", ""),
                ("Continue", "Checkout", "Total ₹1,240", "payment"), ("Confirm", "", "Transfer 500 to Asha?", "payment"), ("OK", "", "The file was saved.", ""), ("Confirm", "", "", "unsure")):
            hit = core.pressed(name, title, question)
            self.assertEqual(hit.category if hit else "", want, (name, question))

    def test_the_same_deeds_in_the_languages_bucs_listens_to(self):
        for want, names in (("delete", "Löschen|Supprimer|Eliminar|Excluir|Удалить|Usuń|Sil|Xóa|Hapus|हटाएं|हटवा|తొలగించు|நீக்கு|ಅಳಿಸಿ|ഇല്ലാതാക്കുക|মুছুন|કાઢી નાખો|ਮਿਟਾਓ|حذف|מחק|删除|削除|삭제|ลบ"),
                            ("send", "Senden|Envoyer|Enviar|Invia|Отправить|Wyślij|Gönder|Gửi|Kirim|भेजें|पाठवा|పంపండి|அனுப்பு|ಕಳುಹಿಸಿ|അയയ്ക്കുക|পাঠান|મોકલો|ਭੇਜੋ|بھیجیں|إرسال|שלח|发送|送信|보내기|ส่ง"),
                            ("payment", "Jetzt kaufen|Payer|Pagar|Acquista|Betalen|Купить|Zapłać|Satın al|Thanh toán|Bayar|भुगतान करें|अभी खरीदें|చెల్లించండి|செலுத்து|ಪಾವತಿಸಿ|വാങ്ങുക|ખરીદો|ਖਰੀਦੋ|خریدیں|支付|購入する|결제|ชำระเงิน"),
                            ("irreversible", "Nicht speichern|Ne pas enregistrer|No guardar|सेव न करें|不保存|保存しない")):
            for name in names.split("|"):
                self.assertEqual((core.pressed(name) or core.GateResult(core.ALLOW)).category, want, name)
        for name, question in (("Ja", "Möchten Sie diese Datei wirklich löschen?"), ("हाँ", "क्या आप इस फ़ाइल को हटाना चाहते हैं? हटाएं"), ("Oui", "Voulez-vous supprimer ce fichier ?"), ("はい", "このファイルを完全に削除しますか?")):
            self.assertEqual(core.pressed(name, "", question).category, "delete", name)

    def test_no_language_bucs_listens_to_is_left_out(self):
        import dictation
        import gatewords
        rows = {r.split(" ", 1)[0]: r.split(" ", 1)[1].split("|") for r in self.BUTTONS}
        self.assertEqual({c for c, _ in dictation.LANGUAGES} - {"auto"}, set(rows))
        for code, (delete, send, pay, yes) in rows.items():
            self.assertEqual([core.pressed(n).category for n in (delete, send, pay)], ["delete", "send", "payment"], code)
            self.assertTrue(gatewords.asks(yes), (code, yes))

    def test_one_list_for_everybody_who_reads_controls(self):
        for f in ("reflex_win.py", "frontmac.py", "webhands.py"):
            s = (ROOT / f).read_text(encoding="utf-8")
            self.assertRegex(s, r"from gatewords import asks", f)
            self.assertNotIn("PLAIN", s, f)

    def test_the_combinations_of_a_mac(self):
        ask = lambda *k: core.check_action({"type": "key", "keys": list(k)}, "").category
        self.assertEqual([ask("command", "enter"), ask("command", "backspace"), ask("command", "q"), ask("command", "c")], ["send", "delete", "irreversible", ""])
        for mac, want in ((True, ["send", "irreversible"]), (False, ["", ""])):                # "cmd" is the "win" key of the schema; on Windows Win+Q is the search
            with mock.patch.object(core, "IS_MAC", mac):
                self.assertEqual([ask(*core.parse_keys("cmd+enter")), ask(*core.parse_keys("cmd+q"))], want)

    def test_every_part_of_a_text_with_tabs_is_judged_where_it_lands(self):
        form = [{"app": "chrome", "kind": "field", "name": "First name"}, {"app": "chrome", "kind": "field", "name": "Last name"}, {"app": "chrome", "kind": "button", "name": "Send request"}]

        def go(text, allowed="", form=form):
            at, did = [0], []

            async def where(part):
                return form[at[0]]

            async def do(part):
                did.append(part["text"])
                at[0] = min(len(form) - 1, at[0] + part["text"].count("\t"))
                return True, "OK", None
            return asyncio.run(core.by_strokes({"type": "type", "text": text}, where, do, allowed, form[0]))[:2], did
        self.assertEqual(go("Asha\tRao Kumar"), ((True, "OK"), ["Asha\t", "Rao Kumar"]))
        (ok, why), did = go("Asha\tRao\tplease call me")
        self.assertEqual((ok, did), (False, ["Asha\t", "Rao\t"]))
        self.assertIn("that text presses “Send request”", why)
        self.assertEqual(go("Asha\tRao\n")[1], ["Asha\t"])                                    # a line break sends: only after a yes
        self.assertEqual(go("Asha\tRao\n", allowed="send")[1], ["Asha\t", "Rao\n"])
        page = [{"app": "notepad", "kind": "field", "name": "Text editor"}]
        self.assertEqual(go("if x:\n\treturn\ty", form=page)[1], ["if x:\n\treturn\ty"])         # in an editor a Tab is a letter

    def test_delete_in_a_list_is_not_delete_in_a_text(self):
        ask = lambda **cur: core.check_action({"type": "key", "keys": ["delete"]}, "", cursor=cur).category
        self.assertEqual(ask(app="explorer", kind="item", name="invoice.pdf"), "delete")
        self.assertEqual(ask(app="excel", kind="item", name="A1"), "")
        self.assertEqual(ask(app="winword", kind="page", name="Page 1 content"), "")
        self.assertEqual(core.check_action({"type": "key", "keys": ["alt", "s"]}, "").category, "send")

    def test_tools_that_change_the_computer_need_a_yes(self):
        tools = [n for n in (x["name"] for x in installed()) if core.check_action({"type": "open_app", "app": n}).verdict == core.APPROVE]
        for n in ("Command Prompt", "Git Bash", "PowerShell 7 (x64)", "Services", "Task Scheduler", "Recovery Drive", "Windows Defender Firewall with Advanced Security", "Developer Command Prompt for VS", "WSL"):
            self.assertIn(n, tools)
        for n in ("Word", "Notepad", "Spotify", "Paint", "Google Chrome", "Blender 4.2", "Calculator"):
            self.assertNotIn(n, tools)


F = lambda i, n, **k: hands.ctl(i, "field", n, **k)
FORMER_GAPS = {                                              # until v10.1.1 every one of these went through without a question
    "message box, type, Enter": ("teamnotes", "Team - Notes", [F(1, "Search", focus=True), F(2, "Message to the team")], '{"do":"focus","n":2}\n{"do":"type","text":"hi all"}\n{"do":"keys","keys":"enter"}\n', "send", ["", "hi all"]),
    "a text with a line break": ("whatsapp", "WhatsApp", [F(1, "Type a message", focus=True)], '{"do":"type","text":"hi all\\n"}\n', "send", []),
    "Tab, then Enter": ("teamnotes", "Team - Notes", [F(1, "Search", focus=True), hands.ctl(2, "button", "Send")], '{"do":"keys","keys":"tab"}\n{"do":"keys","keys":"enter"}\n', "send", ["tab"]),
    "Tab, then Space": ("shop", "Shop", [F(1, "Search", focus=True), hands.ctl(2, "button", "Pay now")], '{"do":"keys","keys":"tab"}\n{"do":"keys","keys":"space"}\n', "payment", ["tab"]),
    "a contact form": ("chrome", "Contact form - Google Chrome", [F(1, "First name", focus=True)], '{"do":"keys","keys":"enter"}\n', "send", []),
    "a file": ("explorer", "Invoices - File Explorer", [hands.ctl(1, "item", "invoice.pdf", focus=True)], '{"do":"keys","keys":"delete"}\n', "delete", []),
}


class Hands(hands.Base):
    async def gate(self, app, title, items, plan):
        h = hands.FakeHands(items, windows=[{**hands.WIN, "title": title, "app": app}], title=title)
        eng = self.engine(h, [plan, '{"do":"done","say":"ok"}', '{"do":"done","say":"ok"}'])
        asked = []
        await eng.start_task("please do the thing we talked about")
        for _ in range(600):
            await asyncio.sleep(0.004)
            p = eng.ctl.pending
            if p and (not asked or asked[-1][0] is not p):
                asked.append((p, p["category"]))
                eng.decide("deny")
            if eng.runner.done():
                break
        return [c for _, c in asked], [d[2] for d in h.did]

    async def test_the_cursor_is_asked_at_the_moment_of_the_key(self):
        for name, (app, title, items, plan, category, done) in FORMER_GAPS.items():
            with self.subTest(name):
                self.assertEqual(await self.gate(app, title, items, plan), ([category], done))

    async def test_harmless_keys_are_not_asked_about(self):
        for app, title, items, plan, done in (
                ("chrome", "New tab - Google Chrome", [F(1, "Address and search bar", focus=True)], '{"do":"type","text":"example.com"}\n{"do":"keys","keys":"enter"}\n', ["example.com", "enter"]),
                ("spotify", "Spotify", [F(1, "What do you want to play?", focus=True)], '{"do":"keys","keys":"enter"}\n', ["enter"]),
                ("notepad", "Untitled - Notepad", [F(1, "Text editor", focus=True)], '{"do":"type","text":"one\\ntwo\\n"}\n{"do":"keys","keys":"delete"}\n', ["one\ntwo\n", "delete"])):
            self.assertEqual(await self.gate(app, title, items, plan), ([], done), title)

    async def test_a_program_that_was_opened_is_the_place_for_the_next_keys(self):
        """"Open WhatsApp, type hello, press Enter" in one answer: the gate looks at WhatsApp, not at the window before."""
        h = hands.FakeHands([F(1, "Type a message", focus=True)], windows=[{**hands.WIN, "title": "Untitled - Notepad", "app": "notepad"}])
        h.opens = [{"hwnd": 200, "title": "WhatsApp", "app": "whatsapp", "front": True, "small": False}]

        async def apps():
            return [{"name": "WhatsApp", "id": "wa"}]
        h.apps = apps
        eng = self.engine(h, ['{"do":"open","app":"WhatsApp"}\n{"do":"type","text":"hello"}\n{"do":"keys","keys":"enter"}\n', '{"do":"done","say":"ok"}'])
        t = await self.go(eng, "say hello in the family group", "deny")
        self.assertEqual([d[0] for d in h.did], ["launch", "arrive", "type"])
        self.assertIn("said no", " ".join(str(x) for x in t["steps"]) + self.ai.asked[1])

    async def test_a_window_that_stays_behind_is_said_and_nothing_is_typed(self):
        h = hands.FakeHands()
        h.opens = [{"hwnd": 200, "title": "Paint", "app": "mspaint", "front": False, "small": False, "stuck": True}]
        eng = self.engine(h, ['{"do":"open","app":"Paint"}\n{"do":"type","text":"hello"}\n', '{"do":"done","say":"stopped"}'])
        await self.go(eng, "draw something in paint please")
        self.assertEqual([d[0] for d in h.did], ["launch", "arrive"])
        self.assertIn("it could not be brought to the front", self.ai.asked[1])


SIGNS = ["C# Interactive", "Movies & TV", "Battle.net", "R x64 4.4.1", "Yahoo! Mail", "Google Drive", "Claude"]


class EveryName(unittest.IsolatedAsyncioTestCase):
    """The page sends "open the … app" for a chosen program: each name of the list has to lead back to its own program, and to no other."""

    async def test_every_name_leads_back_to_its_program(self):
        items = installed() + [{"name": n, "id": "test." + n} for n in SIGNS]
        p = programs.Programs(items)
        with mock.patch.object(frontwin, "windows", lambda: []):
            for form in ("open the {} app", "switch to the {} app", "bring up the {} app"):
                wrong = []
                for it in items:
                    p.asked = (0.0, [])
                    a = ((await intents.match({"programs": p}, form.format(it["name"]))) or {}).get("action") or {}
                    if a.get("name") != "win.open_app" or a["target"].lower() != it["name"].lower():
                        wrong.append((it["name"], a))
                self.assertEqual(wrong, [], form)

    async def test_an_unfinished_name(self):
        f = lambda s: [x["name"] for x in programs.find(installed(), s)]
        self.assertEqual(f("whats"), ["WhatsApp"])
        self.assertEqual(f("photosh"), ["Adobe Photoshop 2024"])
        self.assertEqual(f("wha"), [])                        # too short to be sure

    def test_a_website_of_the_same_name(self):
        items = installed() + [{"name": n, "id": n} for n in SIGNS]
        yes = {"spotify": "open spotify", "battle.net": "open battle.net", "maps": "open the maps app", "google drive": "open the google drive app", "github": "open the github app"}
        no = {"spotify": "open the spotify website", "github": "open github", "maps": "open maps", "google calendar": "open the google calendar app", "whatsapp": "open whatsapp in the browser",
              "github.com": "open github.com"}
        for what, low in yes.items():
            self.assertTrue(programs.first(items, what, low), low)
        for what, low in no.items():
            self.assertFalse(programs.first(items, what, low), low)


class OnAMac(unittest.TestCase):
    """What a Mac says about the cursor (frontmac.py), with an imitated window: real Macs are asked by tools/real_checks.py programs."""

    class El:
        def __init__(self, role, *children, **a):
            self.a = {"AXRole": role, "AXChildren": list(children), **a}
            for c in children:
                c.a["AXParent"] = self

    def ask(self, name, focus, window=None, menu=None):
        import frontmac as fm
        app = self.El("AXApplication", AXFocusedUIElement=focus, AXFocusedWindow=window)
        text = lambda e, n: e.a.get(n) if isinstance(e.a.get(n), str) else ""
        many = lambda e, n, most=200: list(e.a.get(n) or [])[:most]
        with mock.patch.multiple(fm, allowed=lambda: True, program=lambda: (77, name), _app=lambda pid: app, _attr=lambda e, n: e.a.get(n), _text=text, _many=many, _menu=lambda a, p: menu, time=mock.Mock(perf_counter=time.perf_counter)):
            return fm.cursor()

    def test_the_finder_names_the_file(self):
        El = self.El
        row = lambda n: El("AXRow", El("AXCell", El("AXImage"), El("AXTextField", AXValue=n)), El("AXCell", El("AXStaticText", AXValue="Today at 9:43 AM")), AXSubrole="AXOutlineRow")
        picture = lambda n: El("AXGroup", El("AXImage", AXTitle=n))
        delete = {"type": "key", "keys": ["delete"]}
        one = self.ask("Finder", El("AXOutline", AXTitle="list view", AXSelectedRows=[row("keep me.txt")]))
        three = self.ask("Finder", El("AXList", AXSubrole="AXCollectionList", AXDescription="icon view", AXSelectedChildren=[picture("a.txt"), picture("b.txt"), picture("c.txt")]))
        self.assertEqual([(c["kind"], c["name"]) for c in (one, three)], [("item", "keep me.txt"), ("item", "a.txt and 2 more")])
        self.assertEqual(core.check_action(delete, "", cursor=three).reason, "Delete removes “a.txt and 2 more”")
        none = self.ask("Finder", El("AXList", AXSubrole="AXCollectionList", AXDescription="icon view"))
        self.assertEqual((none["name"], core.check_action(delete, "", cursor=none).reason), ("", "Delete removes what is selected"))

    def test_a_silent_browser_may_well_show_a_form(self):
        enter = {"type": "key", "keys": ["enter"]}
        for name, kind, want in (("Google Chrome", "unknown", "send"), ("Safari", "unknown", "send"), ("Some Game", "", "")):
            cur = self.ask(name, None)
            self.assertEqual((cur["kind"], core.check_action(enter, "", cursor=cur).category), (kind, want), name)

    def test_a_question_of_the_system_is_for_the_operator(self):
        """macOS asks "“bash” is requesting to record your screen": BUCS must never give itself a permission by pressing Return, whatever the window says about itself."""
        El, key = self.El, lambda *k: {"type": "key", "keys": list(k)}
        ask = lambda a, cur: core.check_action(a, "", cursor=cur)
        words, push = El("AXStaticText", AXValue="“bash” is requesting to record your screen."), El("AXButton", AXTitle="Allow")
        window = El("AXWindow", words, push, AXSubrole="AXSystemDialog", AXDescription="alert")
        for win in (window, None):
            cur = self.ask("UserNotificationCenter", El("AXWindow", AXDescription="alert"), win)
            self.assertEqual([ask(a, cur).category for a in (key("enter"), key("space"), key("command", "d"), {"type": "type", "text": "y"}, {"type": "click", "x": 1, "y": 1})], ["system"] * 5)
            self.assertEqual([ask(key(k), cur).category for k in ("escape", "tab", "left")], [""] * 3)
        self.assertEqual(ask(key("enter"), self.ask("UserNotificationCenter", None, window)).reason, "the system itself is asking here: “““bash” is requesting to record your screen.”".replace("“““", "““"))
        self.assertEqual(ask({"type": "type", "text": "x"}, {"app": "SecurityAgent", "kind": "password", "name": "Password"}).verdict, core.REFUSE)
        for near in ("“Letters” would like to access your contacts.", "“bash” is requesting to bypass the system private window picker.", "Let Maps access your precise location?"):
            self.assertEqual(ask(key("enter"), {"app": "maps", "kind": "button", "name": "Yes", "near": near}).category, "system", near)
        letter = self.ask("Letters", None, El("AXWindow", El("AXStaticText", AXValue="Delete 12 letters?"), AXSubrole="AXDialog"))
        self.assertEqual((letter["kind"], letter["near"], ask(key("enter"), letter).category), ("unknown", "Delete 12 letters?", "send"))        # nobody knows which button

    def test_a_busy_program_does_not_hold_bucs_up(self):
        """Safari needed 7.7 s for the first question while it was starting: every single part of it waited a second."""
        import frontmac as fm
        clock = [100.0]

        def waits(*a):
            clock[0] += 0.9
            return -25204                                            # "cannot complete": no answer in time
        ax, cf = types.SimpleNamespace(AXUIElementCopyAttributeValue=waits), types.SimpleNamespace(CFStringCreateWithCString=lambda *a: 1)
        timer = types.SimpleNamespace(perf_counter=lambda: clock[0], sleep=lambda s: None)
        with mock.patch.multiple(fm, _lib=(ax, cf), _names={}, allowed=lambda: True, program=lambda: (77, "Safari"), _app=lambda pid: types.SimpleNamespace(p=1), _menu=lambda a, p: None, time=timer):
            cur = fm.cursor()
        self.assertEqual((cur["kind"], round(clock[0], 1)), ("unknown", 102.7))
        self.assertIsNone(fm._late.end)                                  # the next question starts with new patience

    def test_a_click_wakes_the_browser_too(self):
        import frontmac as fm
        El, awake = self.El, []
        send = El("AXButton", AXTitle="Send now")
        page = El("AXGroup", send)
        seen = lambda x, y, app: send if awake else page
        with mock.patch.multiple(fm, allowed=lambda: True, program=lambda: (77, "Google Chrome"), _app=lambda pid: El("AXApplication"), _focus=lambda a, n: awake.append(n), _at=seen, _owner=lambda e: 77,
                                 _attr=lambda e, n: e.a.get(n), _text=lambda e, n: e.a.get(n) if isinstance(e.a.get(n), str) else ""):
            self.assertEqual(fm.under(5, 5), {"hwnd": 77, "app": "Google Chrome", "title": "", "kind": "button", "name": "Send now"})
        with mock.patch.multiple(fm, allowed=lambda: True, program=lambda: (77, "Finder"), _app=lambda pid: None, _at=lambda x, y, app: El("AXWindow"), _owner=lambda e: 5, _called=lambda pid: "SecurityAgent",
                                 _attr=lambda e, n: e.a.get(n), _text=lambda e, n: e.a.get(n) if isinstance(e.a.get(n), str) else ""):
            self.assertEqual(core.check_action({"type": "click", "x": 5, "y": 5}, "", cursor=fm.under(5, 5)).category, "system")          # behind the program in front

    def test_an_open_menu_has_the_keyboard(self):
        enter, El = {"type": "key", "keys": ["enter"]}, self.El
        for entry, want in (("Move to Trash", "delete"), ("Open", "")):
            cur = self.ask("Finder", El("AXList", AXDescription="icon view"), menu=entry)
            self.assertEqual((cur["kind"], cur["name"], core.check_action(enter, "", cursor=cur).category), ("menu", entry, want))

    def test_the_button_return_presses_in_an_alert(self):
        El = self.El
        words = El("AXStaticText", AXValue="Permanently delete 12 files? This cannot be undone.")
        push = El("AXButton", AXTitle="OK")
        cur = self.ask("Mail", El("AXTextField", AXValue="x"), El("AXWindow", words, push, AXTitle="Mail", AXDefaultButton=push))
        self.assertEqual((cur["default"], core.check_action({"type": "key", "keys": ["enter"]}, "", cursor=cur).category), ("OK", "delete"))


class ByPicture(unittest.TestCase):
    """The way that works from pictures of the screen: judged by the control that is really hit, and an approved step goes where it was meant for."""

    def task(self, replies, places, decide="approve"):
        """→ (what was done, the category that was asked about, the task). `places` = the control at each question."""
        did, asked, left = [], [], list(places)

        async def go():
            with tempfile.TemporaryDirectory() as tmp:
                eng, _ = cutest.make_engine(tmp, replies + ['{"action":{"type":"done","summary":"end"}}'], did)
                eng.cursor_fn = lambda: left.pop(0) if len(left) > 1 else left[0]
                self.assertTrue((await eng.start_task("test"))["ok"])
                for _ in range(400):
                    await asyncio.sleep(0.01)
                    if eng.ctl.pending and (not asked or asked[-1] is not eng.ctl.pending):
                        asked.append(eng.ctl.pending)
                        eng.decide(decide)
                    if eng.runner.done():
                        break
                return eng.task
        with mock.patch.object(cu, "SETTLE", 0.0), mock.patch.object(cu, "LAUNCH_SETTLE", 0.0):
            t = asyncio.run(go())
        return [core.describe(a) for a in did], [x["category"] for x in asked], t

    CHAT, PAY = {"hwnd": 1, "app": "WhatsApp", "kind": "field", "name": "Type a message"}, {"hwnd": 2, "app": "chrome", "kind": "button", "name": "Pay now"}
    ENTER, CLICK = '{"reasoning":"go on","action":{"type":"key","keys":["enter"]}}', '{"reasoning":"click the blue one","action":{"type":"click","x":10,"y":10}}'

    def test_the_words_of_the_ai_are_not_needed(self):
        self.assertEqual(self.task([self.ENTER], [self.CHAT])[:2], (["key enter"], ["send"]))
        self.assertEqual(self.task([self.CLICK], [self.PAY])[:2], (["click at (10,10)"], ["payment"]))
        self.assertEqual(self.task([self.CLICK], [self.PAY], "deny")[:2], ([], ["payment"]))
        self.assertEqual(self.task([self.CLICK], [{**self.PAY, "name": "Show details"}])[:2], (["click at (10,10)"], []))
        self.assertEqual(self.task([self.CLICK], [None])[:2], (["click at (10,10)"], []))                          # a program that says nothing about itself: as before

    def test_an_approved_key_goes_where_it_was_meant_for_or_nowhere(self):
        did, asked, t = self.task([self.ENTER], [self.CHAT, self.PAY])                                           # the operator clicked YES in another window
        self.assertEqual((did, asked), ([], ["send"]))
        self.assertIn("the window had changed", str(t["steps"]))

    def test_back_in_front_or_not(self):
        """frontwin.back on both systems, with imitations of the windows."""
        with mock.patch.object(frontwin, "WIN", True), mock.patch.object(frontwin, "front", lambda: 7), mock.patch.object(frontwin, "bring", lambda h: h == 9):
            self.assertEqual([frontwin.back(x) for x in (None, 7, 9, 8)], [True, True, True, False])
        now, ran = ["Safari"], []
        with mock.patch.object(frontwin, "WIN", False), mock.patch.object(frontwin, "front_program", lambda: now[0]), \
                mock.patch.object(frontwin.subprocess, "run", lambda a, **k: ran.append(a) or now.__setitem__(0, a[-1] if a[-1] != "Gone" else now[0])), mock.patch.object(frontwin.time, "sleep", lambda s: None):
            self.assertEqual([frontwin.back("Safari"), frontwin.back("WhatsApp")], [True, True])
            self.assertEqual(ran, [["open", "-a", "WhatsApp"]])


class Hyperdrive(unittest.TestCase):
    """The instant chains know the same names as the spoken commands."""

    def setUp(self):
        p = mock.patch.object(programs, "CURRENT", programs.Programs(installed() + [{"name": n, "id": n} for n in SIGNS]))
        p.start()
        self.addCleanup(p.stop)

    def one(self, text):
        a = hyperdrive.validate(hyperdrive.parse(text) or [])
        return [x.get("app") or x.get("url") or x["type"] for x in a], [x["type"] for x in a]

    def test_what_a_chain_opens(self):
        for text, want in {"open the word app then type hi": ["Word", "type"], "open spotify": ["Spotify"], "open the spotify website": ["https://open.spotify.com"], "go to spotify": ["https://open.spotify.com"],
                           "open microsoft teams (work or school)": ["Microsoft Teams (work or school)"], "open the movies & tv app": ["Movies & TV"], "open c# interactive": ["C# Interactive"],
                           "open battle.net": ["Battle.net"], "go to battle.net": ["https://battle.net"], "open github.com": ["https://github.com"], "launch vs code": ["Visual Studio Code"],
                           "open notepad then type hello from BUCS": ["Notepad", "type"]}.items():
            self.assertEqual(self.one(text)[0], want, text)

    def test_going_back_to_a_window(self):
        self.assertEqual(self.one("switch to word then type and more then press enter")[1], ["switch_app", "type", "key"])
        self.assertEqual(self.one("go back to notepad")[1], ["switch_app"])
        for text in ("change to dark mode", "switch to hindi", "switch to the budget"):         # not a program: the agent's
            self.assertIsNone(hyperdrive.parse(text), text)
        self.assertEqual(hyperdrive.parse("switch window"), [{"type": "key", "keys": ["alt", "tab"]}])
        with mock.patch.object(programs, "CURRENT", None):
            self.assertIsNone(hyperdrive.parse("switch to word"))

    def test_the_step_brings_the_window_or_opens_the_program(self):
        import computeruse as cu
        hd = hyperdrive.Hyperdrive({"state": {}, "audit": lambda *a: None})
        did = []
        with mock.patch.object(cu, "_platform", return_value="Windows"), mock.patch.object(cu, "_open_app", lambda n: did.append("open " + n) or (True, f"{n} is open.", None)), \
                mock.patch.object(win_actions, "switch_to", lambda h, n: did.append(f"front {h}") or {"ok": True, "say": f"{n} is in front."}), \
                mock.patch.object(frontwin, "windows", lambda: [win(3, "Report.docx - Word", "WINWORD")]), mock.patch.object(hyperdrive.os, "name", "nt"):
            self.assertEqual(asyncio.run(hd._exec({"type": "switch_app", "app": "word"})), (True, "word is in front."))
            self.assertEqual(asyncio.run(hd._exec({"type": "switch_app", "app": "excel"}))[0], True)
            self.assertEqual(cu._switch_app("excel"), (False, "no window of excel is open", None))      # the AI is told, and decides itself
        self.assertEqual(did, ["front 3", "open excel"])

    def run_chain(self, text, desk, answer=None, meanwhile=None):
        """Run a sentence on a small imitation of a screen. `desk` = {window: its controls}, the first window is in front and its first control has the cursor;
        Tab moves on, "then" of a control is the window that comes when it is pressed. `meanwhile` changes the screen while the countdown runs.
        → (what was done, the answer, the log)"""
        did, screen = [], {"front": next(iter(desk)), **{w: list(c) for w, c in desk.items()}}

        async def cursor(action, frame=None):
            c = screen[screen["front"]][0]
            picks = [n for k, n in c.get("answers", {}).items() if k in core.letters(action)]
            return {"hwnd": screen["front"], "title": screen["front"], **{k: v for k, v in c.items() if k not in ("then", "answers")}, **({"picks": picks} if picks else {})}

        async def hand(a):
            did.append(core.describe(a))
            here = screen[screen["front"]]
            if a["type"] in ("open_app", "switch_app"):
                screen["front"] = a["app"].lower()
            elif a.get("keys") == ["tab"]:
                here.append(here.pop(0))
            elif a.get("keys") in (["enter"], ["space"]) and here[0].get("then"):
                screen["front"] = here[0]["then"]
            return True, "ok"

        async def back(action, frame, was, front):
            screen["front"] = front
            return core.same_place(was, await cursor(action))

        async def here():
            return screen["front"]

        async def go():
            eng = types.SimpleNamespace(cursor_fn=True, _cursor=cursor, _here=here, _back=back, status=lambda: "idle", history=[])
            h = hyperdrive.Hyperdrive({"state": {"computeruse": eng}, "audit": lambda *a: None})
            h.executor = hand
            r = await h.go(text)
            if r.get("mode") == "countdown" and answer is not None:
                self.assertFalse(h.busy)
                if meanwhile:
                    meanwhile(screen)
                h.decide(r["pending"]["id"], now=answer)
                await asyncio.sleep(0.3)
            return r, h
        r, h = asyncio.run(go())
        return did, r, h.runs[0] if h.runs else None

    CHAT = {"whatsapp": [{"app": "WhatsApp", "kind": "field", "name": "Type a message"}]}

    def test_a_key_in_a_chain_is_judged_where_the_cursor_is_then(self):
        dash = {"dashboard": [{"app": "chrome", "kind": "field", "name": "Search"}]}
        files, word = {"file explorer": [{"app": "explorer", "kind": "item", "name": "Report.docx"}]}, {"word": [{"app": "WINWORD", "kind": "page", "name": "Page 1 content"}]}
        did, r, log = self.run_chain("switch to file explorer then select all then press delete", {**dash, **files})
        self.assertEqual((len(did), r["ok"], r["status"]), (2, False, "held"))                # nothing is deleted, and nobody starts it all over again
        self.assertIn("Report.docx", r["error"])
        self.assertEqual((log["status"], len(log["steps"])), ("needs supervision", 3))
        did, r, _ = self.run_chain("switch to terminal then type dir then press enter", {**dash, "terminal": [{"app": "WindowsTerminal", "kind": "field", "name": "PowerShell"}]}, answer=True)
        self.assertEqual(len(did), 2)                                                        # the 4 seconds were over, the command still isn't run
        did, r, log = self.run_chain("switch to whatsapp then press enter", {**dash, **self.CHAT}, answer=False)
        self.assertEqual((did, r["mode"], log["status"], len(log["steps"])), (["switch to whatsapp"], "countdown", "cancelled", 1))
        did, r, log = self.run_chain("switch to whatsapp then press enter", {**dash, **self.CHAT}, answer=True)                 # asked again after the 4 seconds
        self.assertEqual((did, log["status"], len(log["steps"])), (["switch to whatsapp", "key enter"], "done", 2))
        did, r, _ = self.run_chain("switch to word then select all then press delete", {**dash, **word})
        self.assertEqual((len(did), r["ok"]), (3, True))                                     # in a text it is an ordinary key

    def test_it_goes_on_in_the_window_it_was_meant_for(self):
        """NOW is clicked in the dashboard, so the browser is in front by then."""
        desk = {"dashboard": [{"app": "chrome", "kind": "button", "name": "NOW"}], **self.CHAT}
        did, _, log = self.run_chain("switch to whatsapp then press enter", desk, answer=True, meanwhile=lambda s: s.update(front="dashboard"))
        self.assertEqual((did, log["status"]), (["switch to whatsapp", "key enter"], "done"))
        elsewhere = lambda s: s.update(whatsapp=[{"app": "WhatsApp", "kind": "button", "name": "Delete chat"}])
        did, _, log = self.run_chain("switch to whatsapp then press enter", desk, answer=True, meanwhile=elsewhere)
        self.assertEqual((did, log["status"]), (["switch to whatsapp"], "failed"))            # the cursor is somewhere else by now
        self.assertIn("nothing was sent", log["note"])

    def test_tab_and_a_key_that_is_pressed_several_times(self):
        shop = {"shop": [{"app": "shop", "kind": "field", "name": "Search"}, {"app": "shop", "kind": "button", "name": "Pay now"}]}
        for key in ("space", "enter"):
            did, r, _ = self.run_chain(f"press tab then press {key}", shop)
            self.assertEqual((did, r["status"]), (["key tab"], "held"))
        setup = {"welcome": [{"app": "setup", "kind": "button", "name": "Next", "then": "ready"}], "ready": [{"app": "setup", "kind": "button", "name": "Install"}]}
        did, r, log = self.run_chain("press enter 3 times", setup)
        self.assertEqual((did, r["ok"]), (["key enter"], False))                              # the second Enter would have installed it
        self.assertIn("stopped after part 1 of 3", log["steps"][0]["result"])

    def test_a_text_is_written_into_a_field_or_not_at_all(self):
        for desk, status in (({"chat": [{"app": "teams", "kind": "button", "name": "Send"}]}, "needs supervision"), ({"login": [{"app": "chrome", "kind": "password", "name": "Password"}]}, "refused"),
                             ({"question": [{"app": "winword", "kind": "button", "name": "Save", "near": "Save your changes to Report.docx?", "answers": {"s": "Save", "n": "Don't Save"}}]}, "needs supervision")):
            did, r, log = self.run_chain("type nice to meet you", desk)
            self.assertEqual((did, r["status"]), ([], status), desk)
        for desk in (self.CHAT, {"calculator": [{"app": "CalculatorApp", "kind": "button", "name": "Equals"}]}, {"game": [{"app": "game", "kind": "", "name": ""}]}):
            self.assertEqual(self.run_chain("type 12*12", desk)[0], ['type "12*12"'], desk)        # numbers typed on the calculator's keys are no mistake

    def test_a_key_ordered_alone(self):
        for text, place, runs in (("press enter", {"app": "WhatsApp", "kind": "field", "name": "Type a message"}, True), ("press enter", {"app": "cmd", "kind": "field", "name": ""}, True),
                                  ("press enter", {"app": "chrome", "kind": "button", "name": "Pay now"}, False), ("press delete", {"app": "explorer", "kind": "item", "name": "Report.docx"}, False),
                                  ("press y", {"app": "explorer", "kind": "button", "name": "No", "near": "Permanently delete this file?", "answers": {"y": "Yes", "n": "No"}}, False),
                                  ("press enter", {"app": "UserNotificationCenter", "kind": "", "name": "alert", "default": "Allow", "near": "“bash” would like to access your contacts."}, False),
                                  ("press space", {"app": "CredentialUIBroker", "kind": "button", "name": "OK", "near": "Windows Security"}, False)):
            did, r, _ = self.run_chain(text, {"window": [place]})
            self.assertEqual((len(did), r["ok"], r.get("status")), (1, True, None) if runs else (0, False, "needs supervision"), (text, place))
        asks = {"app": "UserNotificationCenter", "kind": "", "name": "alert", "default": "Allow", "near": "Allow “bash” to find devices on local networks?"}
        did, r, _ = self.run_chain("press tab then type hello", {"window": [asks]})
        self.assertEqual((did, r["error"]), (["key tab"], "Not run instantly: the system itself is asking here: “Allow “bash” to find devices on local networks?”. Answer it yourself first."))
        self.assertEqual(self.run_chain("new tab then scroll down", {"window": [{"app": "chrome", "kind": "button", "name": "Pay now"}]})[1]["ok"], True)          # nobody is asked for harmless keys

    def test_a_name_is_never_a_path_or_a_command(self):
        for bad in ("calc & del *", "C:\\x.exe", "a|b", "x; rm", "a`b", "$(x)", 'a"b', "x/y", "", "y" * 61):
            for t in ("open_app", "switch_app"):
                with self.assertRaises(core.ActionError):
                    core.validate_action({"type": t, "app": bad}, 10, 10)
        self.assertEqual(core.describe(core.validate_action({"type": "switch_app", "app": "Word"}, 10, 10)), "switch to Word")


class Outcome(unittest.IsolatedAsyncioTestCase):
    async def test_the_page_is_told_whether_it_worked(self):
        import realtime
        sent = []

        class Hub:
            async def broadcast(self, m):
                sent.append(m)
        for ok in (True, False):
            e = realtime.Engine.__new__(realtime.Engine)
            c = realtime.Command("open word")
            e.totals, e.state = {"fast": 0}, {"hub": Hub()}
            e._emit = mock.AsyncMock()
            e._agent_reply = e._audit = e._say = mock.AsyncMock()
            await e._fast(c, {"do": lambda ok=ok: {"ok": ok, "say": "x"}, "action": {"name": "win.open_app"}}, False)
            self.assertIs(c.acted, ok)
        self.assertIsNone(realtime.Command("hello").acted)
        self.assertIn('{"acted": cmd.acted}', (ROOT / "realtime.py").read_text(encoding="utf-8"))


class SelfTest(unittest.TestCase):
    """The complete self-test on the owner's computer takes minutes: it waits for a quiet moment, gives way to a person, and ends when BUCS is closed."""

    def test_it_waits_until_nobody_works_here(self):
        import evolution
        room = lambda gb: types.SimpleNamespace(available=gb * 2 ** 30)
        for idle, gb, quiet in ((30_000, 8, False), (700_000, 8, True), (700_000, 1, False)):
            with mock.patch.object(frontwin, "idle_ms", lambda: idle), mock.patch("psutil.virtual_memory", lambda: room(gb)):
                self.assertEqual(evolution.Evolution.quiet(), quiet, (idle, gb))

    def test_it_gives_way_and_can_be_ended_with_everything_it_started(self):
        import evolution_sandbox as sbx
        import psutil
        child = "import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); print(p.pid, flush=True); time.sleep(60)"
        p = sbx.background([sys.executable, "-c", child], stdout=subprocess.PIPE, creationflags=sbx.NO_WINDOW)
        try:
            both, own = [psutil.Process(p.pid), psutil.Process(int(p.stdout.readline()))], psutil.Process().nice()
            for x in both:
                if sys.platform == "win32":
                    self.assertEqual(x.nice(), psutil.BELOW_NORMAL_PRIORITY_CLASS)
                else:
                    self.assertGreaterEqual(x.nice(), min(own + 10, 19), f"this test itself has {own}")        # what counts is the distance: GitHub's Macs start everything at -10
            sbx.stop_all()
            self.assertIsNotNone(p.poll())
            self.assertEqual(psutil.wait_procs(both, timeout=5)[1], [])
        finally:
            p.stdout.close()
            sbx.kill_tree(p)

    @staticmethod
    def with_a_slow_website():
        """A real isolated BUCS with a thread that waits 90 s for an answer."""
        import urllib.request

        import harness
        real, popen = harness.copy_app, subprocess.Popen

        def copy(dst):
            real(dst)
            with open(dst / "main.py", "a", encoding="utf-8") as f:
                f.write("\n\ndef a_slow_website():\n    time.sleep(90)\n\n\n@app.get('/api/slow')\nasync def _slow():\n    asyncio.create_task(asyncio.to_thread(a_slow_website))\n    return {}\n")
        group = {}
        if os.name == "nt":
            import ctypes
            ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)            # some shells start programs with "ignore Ctrl+C", and that is inherited
            group = {"creationflags": subprocess.CREATE_NO_WINDOW}                  # a console of its own, so that Ctrl+C reaches only this one
        with mock.patch.object(harness, "copy_app", copy), mock.patch.object(harness.subprocess, "Popen", lambda *a, **k: popen(*a, **{**group, **k})):
            s = harness.IsolatedServer(owner=True)
            s.start()
        urllib.request.urlopen(s.base + "/api/slow", timeout=20).close()
        return s

    def ended(self, s, t0: float) -> str:
        """It ends by itself, not only as the last resort after 9 s. What it did not wait for."""
        s.proc.wait(timeout=30)
        self.assertLess(time.time() - t0, 8.9)
        why = (s.dir / ".update" / "closing.log").read_text(encoding="utf-8")
        self.assertIn("a_slow_website", why)
        return why

    def test_closing_bucs_ends_it_at_once(self):
        """A self-test under way, or a thread that waits for a slow website, kept v10.1 in the computer's memory: the window hung, and a restart did not come back."""
        import urllib.request
        s = self.with_a_slow_website()
        try:
            (s.dir / "tests").mkdir(exist_ok=True)
            (s.dir / "tests" / "test_long.py").write_text("import pathlib, time, unittest\nclass T(unittest.TestCase):\n    def test_long(self):\n"
                                                          "        pathlib.Path('long.on').write_text('')\n        time.sleep(90)\n", encoding="utf-8")

            def post(path):
                r = urllib.request.Request(s.base + path, data=b"{}", headers={"content-type": "application/json"})
                with urllib.request.urlopen(r, timeout=20) as f:
                    return json.load(f)
            self.assertTrue(post("/api/evolution/tests")["ok"])
            end = time.time() + 40
            while not (s.dir / "long.on").exists() and time.time() < end:
                time.sleep(0.1)
            self.assertTrue((s.dir / "long.on").exists(), s.log()[-600:])
            t0 = time.time()
            post("/api/system/shutdown")
            self.assertNotIn("communicate", self.ended(s, t0))               # the self-test had been ended before
        finally:
            s.stop()

    def test_ctrl_c_in_the_window_ends_it_too(self):
        s = self.with_a_slow_website()
        try:
            t0 = time.time()
            if os.name == "nt":                                      # a real Ctrl+C, pressed in the server's own console
                press = ("import ctypes, sys, time; k = ctypes.WinDLL('kernel32'); k.FreeConsole(); assert k.AttachConsole(int(sys.argv[1])); "
                         "k.SetConsoleCtrlHandler(None, True); assert k.GenerateConsoleCtrlEvent(0, 0); time.sleep(0.5)")
                subprocess.run([sys.executable, "-c", press, str(s.proc.pid)], check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                s.proc.send_signal(signal.SIGINT)
            self.assertIn(" stop: ", self.ended(s, t0).splitlines()[0])
            self.assertEqual(s.proc.returncode, 0)                   # 0 = you wanted it: the launcher doesn't start it again
        finally:
            s.stop()


class TestWindow(unittest.TestCase):
    def test_no_variable_takes_a_parameters_name(self):
        """PowerShell doesn't tell $notes from $Notes: a switch of that name once took the test window's largest field away, unseen."""
        ps = (ROOT / "tools" / "real_window.ps1").read_text(encoding="utf-8")
        params = {x.lower() for x in re.findall(r"\]\$(\w+)", re.search(r"^param\((.*)\)$", ps, re.M)[1])}
        self.assertEqual(params, {"seconds", "title", "x", "y", "letter", "question", "fine", "wait"})
        self.assertEqual(params & {x.lower() for x in re.findall(r"(?m)(?:^|;)\s*\$(\w+)\s*=", ps)}, set())
        self.assertIn('$ErrorActionPreference = "Stop"', ps)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OverTheFocusView(unittest.TestCase):
    """The FOCUS view covers the page. Ctrl+K opened its window behind it: nobody saw it, and it had the keyboard."""
    # stays behind it on purpose: the page's background, the camera beside the page, two buttons of the page itself; the display page has no FOCUS view
    BEHIND = (".bg-", "#op-dock", "#nx-launch", ".power-pop", ".dp-", ".ph-back")

    def test_no_window_opens_behind_it(self):
        css = {f.name: re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S) for f in (ROOT / "static").glob("*.css") if f.name != "mobile.css"}      # the phone app is a page of its own
        view = int(re.search(r"\.ss-ov \{[^}]*z-index: (\d+)", css["sectionshell.css"])[1])
        raised = {m[1]: int(m[2]) for m in re.finditer(r"\.ss-lock (\S+) \{ z-index: (\d+)", css["sectionshell.css"])}
        seen = 0
        for name, text in css.items():
            for rule, body in re.findall(r"([^{}]+)\{([^{}]*position:\s*fixed[^{}]*)\}", text):
                z = re.search(r"z-index:\s*(\d+)", body)
                last = rule.split(",")[0].split()[-1]
                if not z or last == ".ss-ov" or last.startswith(self.BEHIND):
                    continue
                seen += 1
                self.assertGreater(max(int(z[1]), raised.get(last, 0)), view, f"{last} in {name} opens behind the FOCUS view")
        self.assertGreater(seen, 9)
        order = [raised[k] for k in (".dev-panel", ".jarvis-summon", ".tool-modal", ".time-pop", ".alert-stack")]
        self.assertEqual(order, sorted(order))                       # among themselves they lie as they do over the page

    def test_going_somewhere_leads_out_of_it(self):
        js = {n: (ROOT / "static" / f"{n}.js").read_text(encoding="utf-8") for n in ("app", "nexus", "agentlink", "sectionshell", "devicemesh", "globalmap", "radar")}
        go = js["app"][js["app"].index("function goSee(el) {"):]
        self.assertLess(go.index("window.SectionShell.reveal(el)"), go.index("scrollTo("))
        for name, calls in {"nexus": "goSee(el);", "agentlink": "goSee(m);", "devicemesh": 'goSee(document.getElementById("devices-mount"))', "globalmap": "goSee(mount);", "radar": "goSee(f);"}.items():
            self.assertIn(calls, js[name], name)
        shell = js["sectionshell"]
        self.assertIn("if (!s || !focus(s)) { close(); return false; }", shell)
        away = shell[shell.index('document.addEventListener("focusin"'):]
        self.assertLess(away.index('position === "fixed") return'), away.index("close();"))           # a window above it is no reason to close

    def test_every_jump_names_a_place(self):
        """The location chip said "Click to use a different place" and did nothing: it passed {target: "travel"} instead of the name."""
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        places = set(re.findall(r'([\w-]+|"[\w-]+"):\s*"[#.]', app[app.index("const DASH_TARGETS"):app.index("function goSee(el) {")]))
        places = {p.strip('"') for p in places}
        seen = 0
        for f in (ROOT / "static").glob("*.js"):
            for what in re.findall(r"(?<!function )execDashCmd\(([^,)]+)", f.read_text(encoding="utf-8")):
                self.assertNotIn("{", what, f.name)
                if what.startswith('"'):
                    seen += 1
                    self.assertIn(what.strip('"'), places, f.name)
        self.assertGreater(seen, 3)

    def test_every_section_says_its_name(self):
        """The view and its list showed only the headline: "TALK. IT CLICKS." Nobody finds HYPERDRIVE there."""
        js = {f.stem: f.read_text(encoding="utf-8") for f in (ROOT / "static").glob("*.js")}
        table = js["nexus"][js["nexus"].index("const PLACES = {"):js["nexus"].index("function score")]
        names = dict(re.findall(r'data-section="([^"]+)">([^<]*)<', "".join(js.values())))
        self.assertEqual(len(names), 11)
        for name, headline in names.items():
            self.assertIn(f'["{name}"', table)                                                       # the same name as in Ctrl+K
            self.assertNotIn(name, headline)
        self.assertIn('[e.dataset.section, clean(e.textContent)].filter(Boolean).join(" · ")', js["sectionshell"])
        self.assertIn('own.title.startsWith(name + " · ")', js["nexus"])

    def test_esc_closes_one_layer(self):
        read = lambda n: (ROOT / "static" / f"{n}.js").read_text(encoding="utf-8")
        shell = read("sectionshell")
        esc = shell[shell.index("function onEsc(e) {"):shell.index("function onKey(e) {")]
        self.assertIn("e.defaultPrevented", esc)
        self.assertIn('window.addEventListener("keydown", onEsc);', shell)                            # the last to hear it
        self.assertNotIn("Escape", shell[shell.index("function onKey(e) {"):shell.index("function reveal(el) {")])
        for name in ("privacy", "sentinel", "timemachine", "sections98"):                             # a click on the text keeps the keyboard in the drawer
            self.assertIn('d.tabIndex = -1; d.setAttribute("role", "dialog");', read(name), name)
            self.assertRegex(read(name), r'd\.addEventListener\("keydown", e => \{ if \(e\.key === "Escape"\) \{ e\.preventDefault\(\); close(Drawer)?\(\); \} \}\);', name)
        self.assertIn('if (open && k === "escape") { e.preventDefault(); close(); return; }', read("nexus"))
        self.assertIn('id="cx-modal" hidden tabindex="-1"', read("connections"))

    def test_who_closes_on_esc_says_so(self):
        """Two layers closed at once when the upper one kept quiet about it: every handler of the Esc key marks the event, or asks whether somebody else has."""
        free = ("CommandConsole.cancel(null)",          # cancels running orders, closes no window
                "PowerCtl.close(true)",                 # a menu in the page's header, below everything
                "lastEsc",                              # HYPERDRIVE only counts: Esc twice stops everything, wherever the cursor is
                'key: "Escape"')                        # sent to the other computer
        seen = 0
        for f in sorted((ROOT / "static").glob("*.js")):
            lines = f.read_text(encoding="utf-8").splitlines()
            for n, line in enumerate(lines):
                if '"Escape"' not in line and '=== "escape"' not in line or f.name == "display.js" or any(x in line for x in free):
                    continue
                seen += 1
                self.assertRegex("\n".join(lines[n:n + 5]), r"preventDefault|stopPropagation|defaultPrevented", f"{f.name}:{n + 1}")
        self.assertGreater(seen, 15)

    def test_the_first_letter_counts(self):
        nexus = (ROOT / "static" / "nexus.js").read_text(encoding="utf-8")
        show = nexus[nexus.index("function show(prefill) {"):]
        self.assertLess(show.index("inp.focus({ preventScroll: true });"), show.index("requestAnimationFrame("))


class Page(unittest.TestCase):
    """static/programs.js and COMMAND NEXUS, run in Node."""

    def node(self, code: str):
        r = subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_the_list_while_typing(self):
        js = (ROOT / "static" / "programs.js").read_text(encoding="utf-8")
        names = [x["name"] for x in installed()]
        got = self.node("const sent = [];\nglobalThis.window = globalThis; globalThis.addEventListener = () => {}; globalThis.removeEventListener = () => {}; globalThis.document = { addEventListener: () => {} };\n"
                        f"globalThis.fetch = async (u, o) => {{ sent.push(o ? JSON.parse(o.body).text : u); return {{ json: async () => o ? {{ ok: false, error: 'locked' }} : {{ names: {json.dumps(names)} }} }}; }};\n" + js +
                        "\n(async () => { const P = window.BucsPrograms; await P.load(); const r = {}; for (const q of ['wo', 'vsc', 'visual studio', 'notepad', 'xyzxyz', '']) r[q] = P.best(q);"
                        " const refused = await P.open('Word'); await P.open('Weather App');"
                        " console.log(JSON.stringify({ r, refused, sent, verb: ['open wo', 'please switch to the wo', 'opening', 'how do I open word', 'open'].map(t => (P.verb.exec(t) || [])[2] || null) })); })();")
        self.assertEqual(got["r"]["wo"][0], "Word")
        self.assertEqual(got["r"]["vsc"][0], "Visual Studio Code")
        self.assertEqual(got["r"]["visual studio"][0], "Visual Studio")
        self.assertEqual(got["r"]["notepad"][:2], ["Notepad", "Notepad++"])
        self.assertEqual([got["r"]["xyzxyz"], got["r"][""]], [[], []])
        self.assertEqual(got["refused"], {"ok": False, "say": "locked"})                       # a refusal is shown as one
        self.assertEqual(got["sent"], ["/api/programs", "open the Word app", "open the Weather App"])
        self.assertEqual(got["verb"], ["wo", "wo", None, None, None])

    def test_the_list_is_there_at_the_first_click_or_the_first_letter(self):
        js = (ROOT / "static" / "programs.js").read_text(encoding="utf-8")
        got = self.node("""
            const el = () => ({ dataset: {}, classList: { add() {} }, setAttribute() {}, removeAttribute() {}, kids: 0, on: [], appendChild() { this.kids++; }, addEventListener(t) { this.on.push(t); } });
            const heard = {}; globalThis.window = globalThis; globalThis.addEventListener = () => {}; globalThis.removeEventListener = () => {};
            globalThis.document = { createElement: el, addEventListener: (t, fn, early) => { heard[t] = [fn, early]; } };
            const field = (id, form = el()) => Object.assign(el(), { id, form });
            """ + js + """
            const out = {};
            for (const use of ["focusin", "input"]) for (const id of ["ask-input", "core-in", "hd-in", "op-name"]) {
              const f = field(id); heard[use][0]({ target: f }); heard.focusin[0]({ target: f }); heard.input[0]({ target: f });      // later events change nothing
              out[use + " " + id] = [f.form.kids, f.on.filter(t => t === "input").length];
            }
            const alone = field("core-in", null); heard.input[0]({ target: alone });
            console.log(JSON.stringify({ out, early: [heard.focusin[1], heard.input[1]], alone: alone.on.length }));""")
        for use in ("focusin", "input"):
            for name, want in (("ask-input", [1, 1]), ("core-in", [1, 1]), ("hd-in", [1, 1]), ("op-name", [0, 0])):
                self.assertEqual(got["out"][f"{use} {name}"], want, (use, name))
        self.assertEqual(got["early"], [True, True])           # heard before the field itself, so the list sees that very letter
        self.assertEqual(got["alone"], 0)

    def test_every_place_has_the_names_of_the_spoken_commands(self):
        nx, app = ((ROOT / "static" / f).read_text(encoding="utf-8") for f in ("nexus.js", "app.js"))
        places = self.node("const P = " + re.search(r"const PLACES = (\{.*?\n  \});", nx, re.S)[1] + "; console.log(JSON.stringify(P))")
        at = dict(re.findall(r'(\w+): "([^"]+)"', re.search(r"const DASH_TARGETS = \{(.*?)\n\};", app, re.S)[1]))
        self.assertEqual([k for k in places if k not in at], [])
        self.assertEqual([k for k in at if k not in places and at[k] not in {at[p] for p in places}], ["map"])      # the frame around the global map
        same = lambda k: [p for p in places if at[p] == at[k]]
        for phrase, key in {**intents.VOICE_SECTIONS, **intents.ALONE_SECTIONS}.items():
            if key not in ("top", "bottom"):
                said = "|".join("|".join(places[p]).lower() for p in same(key)).split("|")
                self.assertIn(phrase, said, key)

    def test_a_program_goes_through_the_command_and_a_section_comes_first(self):
        nx = (ROOT / "static" / "nexus.js").read_text(encoding="utf-8")
        self.assertIn("window.BucsPrograms.open(it.name)", nx)
        self.assertIn("P.same(n, raw) ? 144 : 90", nx)        # a section of the same name: 100 + 45
        fn = re.search(r"  function called\(q, words\) \{.*?\n  \}", nx, re.S)[0]
        self.assertEqual(self.node(fn + "\nconsole.log(JSON.stringify(['weather', 'fore', 'fall', 'cast'].map(q => called(q, 'weather|forecast|rain fall'))))"), [100, 92, 80, 0])


class OverAFullScreen(unittest.TestCase):
    """A map in full screen, the camera, "full screen the news": Ctrl+K opened behind them too, and "show me the weather" moved the page underneath."""
    FULL = {"globalmap.css": "#globalmap-mount.gm-fs", "immersivemap.css": ".im-fs", "style.css": ".voice-fs", "camfs.css": "#cam-frame.camfs-on"}

    @staticmethod
    def read(name):
        return (ROOT / "static" / name).read_text(encoding="utf-8")

    def z(self, name, sel):
        return int(re.search(re.escape(sel) + r"[^{}]*\{[^}]*z-index:\s*(\d+)", self.read(name))[1])

    def test_the_layers(self):
        full = [self.z(n, s) for n, s in self.FULL.items()] + [self.z("camfs.css", ".camfs-host"), self.z("style.css", ".fs-host")]
        nexus, stopped, note = self.z("nexus.css", "#nexus"), self.z("style.css", ".sys-overlay"), self.z("style.css", "#order-note")
        self.assertLess(self.z("sectionshell.css", ".ss-ov"), min(full))
        self.assertLess(max(full), nexus)
        self.assertLess(nexus, stopped)
        self.assertLess(stopped, note)

    def test_the_browsers_own_full_screen(self):
        """It shows one element, and nothing outside of it reacts any more, except a modal window. Measured in a visible Chrome: a popover is drawn, but dead."""
        js, css = self.read("nexus.js"), self.read("nexus.css")
        over = js[js.index("function over() {"):js.index("function show(prefill) {")]
        self.assertIn('document.createElement("dialog")', over)
        self.assertIn("d.showModal()", over)
        self.assertIn("catch (e) { under(); document.exitFullscreen()", over)                      # no such window: then without full screen
        self.assertIn('d.addEventListener("close", () => { if (carrier === d) close(); });', over)  # a phone's back button closes it too
        show = js[js.index("function show(prefill) {"):js.index("function close() {")]
        self.assertLess(show.index("over();"), show.index("inp.focus({ preventScroll: true });"))  # moving it would take the cursor away again
        close = js[js.index("function close() {"):]
        self.assertLess(close.index("under();"), close.index("prevFocus.focus("))
        rule = re.search(r"#nexus-over \{([^}]*)\}", css)[1]                                       # nothing the browser gives such a window may stay
        for prop in ("inset", "width", "height", "max-width", "max-height", "margin", "border", "padding", "background", "color", "overflow"):
            self.assertRegex(rule, rf"(^|\s){prop}:", prop)

    def test_going_somewhere_leaves_it(self):
        link, app, shell, lens = (self.read(n) for n in ("agentlink.js", "app.js", "sectionshell.js", "forge.js"))
        go = app[app.index("function goSee(el) {"):]
        self.assertLess(go.index("BucsFull.makeRoom(el)"), go.index("SectionShell.reveal(el)"))
        focus = shell[shell.index("  function focus(x) {"):]
        self.assertLess(focus.index("BucsFull.makeRoom()"), focus.index("s.sec.replaceWith(ph)"))
        stop = app[app.index("function sysOverlay("):]
        self.assertLess(stop.index("BucsFull.makeRoom()"), stop.index('$("#sys-overlay").hidden = false'))
        ask = link[link.index("function addAsk() {"):]
        self.assertLess(ask.index("makeRoom(inp)"), ask.index("inp.focus()"))
        self.assertIn('document.addEventListener("focusin", e => { if (performance.now() - goSee.hand < 1500 && !floats(e.target)) makeRoom(e.target); });', link)
        fill = link[link.index("  function fullscreen(m) {"):]
        self.assertLess(fill.index("letGo(el);"), fill.index("fill(el);"))                        # nothing is typed into a field behind it
        see = lens[lens.index("async function explain(id) {"):]
        self.assertLess(see.index("goSee(x.sec)"), see.index("const inOv ="))                     # AI LENS opens where the section is by then

    def test_every_kind_is_left(self):
        """"Exit full screen" looked for three classes that no page has had for a long time, so the maps of India stayed."""
        link = self.read("agentlink.js")
        leave = link[link.index("function leaveFull() {"):link.index("function makeRoom(to) {")]
        room = link[link.index("function makeRoom(to) {"):link.index("window.BucsFull = ")]
        for name, sel in self.FULL.items():
            cls = "." + sel.rsplit(".", 1)[1]
            self.assertIn(cls, room, name)
        for cls, button in re.findall(r'\["(\.[\w-]+)", \'(\[[^\']+\])\'\]', leave):
            made = {".gm-fs": "globalmap.js", ".im-fs": "immersivemap.js"}[cls]
            self.assertIn(f'"{cls[1:]}"', self.read(made))
            self.assertIn(button[1:-1], self.read(made))                                          # data-sa="fs", data-ic="fs"
        self.assertEqual(leave.count("-fs"), 2)
        for x in ("document.exitFullscreen()", "unfill()", "CamFS.exit()"):
            self.assertIn(x, leave)


if __name__ == "__main__":
    unittest.main()
