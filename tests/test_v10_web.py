"""v10 WEB HANDS: BUCS in its own browser window. The page descriptions here were captured from the real Playwright MCP 0.0.88;
the program itself runs in .github/workflows/integrations.yml."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import computeruse  # noqa: E402
import reflex  # noqa: E402
import webhands  # noqa: E402

SNAP = r'''- generic [ref=e1]:
  - heading "New order" [level=1] [ref=e2]
  - paragraph [ref=e3]: Orders before 5 pm ship today.
  - generic [ref=e4]:
    - text: Customer name
    - textbox "Customer name" [ref=e6]: Asha
    - text: Password
    - textbox "Password" [ref=e8]: hunter2-dummy
    - combobox "City" [ref=e10]:
      - option "Pune"
      - option "Chennai" [selected]
      - option "Delhi"
    - checkbox "Gift wrap" [checked] [ref=e12]
    - textbox "Notes" [active] [ref=e14]: "line one line: two \"quoted\""
    - button "Save order" [ref=e15]
    - button "Old" [disabled] [ref=e16]
  - status [ref=e17]: nothing saved
  - link "Second page" [ref=e18] [cursor=pointer]:
    - /url: two
  - generic [ref=e27] [cursor=pointer]: "Div button: click"
  - 'button "Say: it''s fine" [ref=e28]'
  - paragraph [ref=e29]: Do you want to delete all 14 files for good?
  - button "Yes" [ref=e30]
  - combobox "Search" [ref=e31]'''


def reply(body, url="https://shop.example/", title="Order desk"):
    return f"### Page\n- Page URL: {url}\n- Page Title: {title}\n### Snapshot r1\n```yaml\n{body}\n```"


class Reading(unittest.TestCase):
    def test_controls_and_words(self):
        items, words = webhands.page(SNAP, ["hunter2-dummy"])
        by = {i["ref"]: i for i in items}
        self.assertEqual((by["e6"]["kind"], by["e6"]["value"]), ("field", "Asha"))
        self.assertEqual((by["e10"]["value"], by["e10"]["options"]), ("Chennai", ["Pune", "Chennai", "Delhi"]))
        self.assertTrue(by["e12"]["on"])
        self.assertTrue(by["e14"]["focus"])
        self.assertEqual(by["e14"]["value"], 'line one line: two "quoted"')
        self.assertNotIn("e16", by)                            # switched off
        self.assertEqual((by["e27"]["kind"], by["e27"]["name"]), ("item", "Div button: click"))
        self.assertEqual(by["e28"]["name"], "Say: it's fine")
        self.assertIn("delete all 14 files", by["e30"]["near"])
        self.assertEqual(by["e31"]["kind"], "field")           # a search box, not a list
        self.assertIn("nothing saved", words)

    def test_a_typed_password_never_leaves(self):
        for hidden in (["hunter2-dummy"], []):                 # found by the page check, or only by the name of the field
            items, words = webhands.page(SNAP, hidden)
            self.assertNotIn("hunter2", repr(items) + repr(words))
        other = SNAP.replace('textbox "Password"', 'textbox "Field 7"')
        self.assertNotIn("hunter2", repr(webhands.page(other, ["hunter2-dummy"])))
        self.assertNotIn("hunt", repr(webhands.page(other.replace("hunter2-dummy", "hunt"), ["hunter2-dummy"])))        # caught half-way through typing

    def test_addresses_in_a_task(self):
        for t, u in (("On 127.0.0.1:80 do it", None), ("go to example.com and read", "https://example.com"), ("open https://a.example/x?y=1.", "https://a.example/x?y=1"),
                     ("compare amazon.in with flipkart.com", None), ("mail asha@example.com", None), ("find a hotel", None)):
            self.assertEqual(reflex.address(t), u, t)

    def test_long_pages_can_be_searched(self):
        v = {"hwnd": 1, "title": "T", "app": "x", "words": ["Basket total 4,200", "other"], "items": [{"id": i, "kind": "link", "name": f"Product number {i} with a long name"} for i in range(900)]}
        s = reflex.show(v, [])
        self.assertIn("more controls are not listed", s)
        self.assertLess(len(s), 9000)
        f = reflex.search(v, "number 877")
        self.assertIn("877 link", f)
        self.assertIn("Basket total", reflex.search(v, "basket"))


class Tool:
    """Stands in for the program: canned answers, everything recorded."""

    def __init__(self, h, **answers):
        self.h, self.answers, self.calls = h, answers, []
        h.tool = self

    async def __call__(self, name, wait=0, **a):
        self.calls.append((name, a))
        r = self.answers.get(name, (True, ""))
        if callable(r):
            r = r(a)
        d = webhands._MODAL.search(r[1])
        self.h.modal = {"kind": d[1], "text": d[2]} if d else None
        return r

    def names(self):
        return [c[0] for c in self.calls]


class Base(unittest.IsolatedAsyncioTestCase):
    def make(self, snap=SNAP, url="https://shop.example/", secrets='["hunter2-dummy"]', kind='["text",""]', **more):
        h = webhands.WebHands(8765)
        h.public["shop.example"] = True
        t = Tool(h, browser_tabs=(True, "### Result\n- 0: (current) [Order desk](https://shop.example/)"), browser_snapshot=(True, reply(snap, url)),
                 browser_run_code_unsafe=(True, f"### Result\n{secrets}\n"), browser_evaluate=(True, f"### Result\n{kind}"), **more)
        return h, t

    async def view(self, h):
        await h.ask("windows")
        return await h.ask("read", hwnd=1)


class Hands(Base):
    async def test_steps_reach_the_right_control(self):
        h, t = self.make()
        v = await self.view(h)
        n = {i["name"]: i["id"] for i in v["items"]}
        self.assertTrue((await h.ask("act", n=n["Customer name"], do="set", text="Ravi"))["ok"])
        self.assertEqual((await h.ask("act", n=n["City"], do="choose", text="delhi"))["chosen"], "Delhi")
        await h.ask("act", n=n["Gift wrap"], do="on")          # it is on already
        await h.ask("act", n=n["Save order"], do="press")
        await h.ask("keys", keys=["ctrl", "a"])
        self.assertEqual([(c, a.get("target") or a.get("key")) for c, a in t.calls if c in ("browser_type", "browser_select_option", "browser_click", "browser_press_key")],
                         [("browser_type", "e6"), ("browser_select_option", "e10"), ("browser_click", "e15"), ("browser_press_key", "Control+a")])
        self.assertIn("It has: Pune", (await h.ask("act", n=n["City"], do="choose", text="Paris"))["error"])
        self.assertEqual((await self.view(h))["items"][0]["id"], v["items"][0]["id"])      # numbers stay

    async def test_password_and_card_fields_are_refused(self):
        for kind in ('["password",""]', '["text","cc-number"]', '["text","one-time-code"]'):
            h, t = self.make(kind=kind)
            v = await self.view(h)
            r = await h.ask("act", n=v["items"][0]["id"], do="set", text="x")
            self.assertIn("only the operator", r["error"])
            self.assertNotIn("browser_type", t.names())

    async def test_unchecked_pages_are_not_read(self):
        h, t = self.make()
        t.answers["browser_run_code_unsafe"] = (False, "### Error\nboom")
        v = await self.view(h)
        self.assertIn("error", v)
        self.assertNotIn("browser_snapshot", t.names())

    async def test_own_pages_and_the_local_network(self):
        h, t = self.make()
        with mock.patch("talk._public", new=mock.AsyncMock(return_value=None)):
            for u in ("http://localhost:8765/", "http://127.0.0.1:8765/x", "http://192.168.1.1/", "http://router.local/", "http://rebind.example/", "file:///C:/x", "http://[::1]:8765/", "javascript:alert(1)", "data:text/html,x", "chrome://settings"):
                self.assertFalse((await h.ask("url", url=u))["ok"], u)
            self.assertNotIn("browser_navigate", t.names())
            h.task = "read the status page at http://192.168.1.1/ and http://localhost:8765/"
            self.assertTrue((await h.ask("url", url="http://192.168.1.1/"))["ok"])
            self.assertFalse((await h.ask("url", url="http://localhost:8765/"))["ok"])       # not even when asked

    async def test_a_page_that_leads_inside_is_closed_again(self):
        h, t = self.make(url="http://192.168.1.1/admin")
        v = await self.view(h)
        self.assertTrue(v["final"])
        self.assertEqual(t.calls[-1], ("browser_navigate", {"url": "about:blank"}))

    async def test_pop_up_questions(self):
        h, t = self.make()
        v = await self.view(h)
        t.answers["browser_click"] = (True, '### Modal state\n- ["confirm" dialog with message "Delete 14 files for good?"]: can be handled by browser_handle_dialog')
        await h.ask("act", n=v["items"][0]["id"], do="press")
        d = await h.ask("read", hwnd=1)
        self.assertEqual([i["name"] for i in d["items"]], ["OK", "Cancel"])
        self.assertIn("Delete 14 files", d["items"][0]["near"])        # so the gate asks before OK
        await h.ask("act", n=d["items"][1]["id"], do="press")
        self.assertEqual(t.calls[-1], ("browser_handle_dialog", {"accept": False}))

    async def test_a_new_tab_is_followed(self):
        h, t = self.make()
        await self.view(h)
        t.answers["browser_tabs"] = lambda a: (True, "- 0: (current) [Order desk](https://shop.example/)\n- 1: [Two](https://shop.example/two)")
        w = (await h.ask("windows"))["windows"]
        self.assertEqual([x["front"] for x in w], [False, True])
        self.assertIn(("browser_tabs", {"action": "select", "index": 1}), t.calls)

    async def test_the_program_gets_no_keys(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "x", "PATH": "p"}):
            env = {k for k in __import__("os").environ if k.upper() in webhands.ENV}
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertIn("PATH", {k.upper() for k in env})


class Engine(Base):
    async def test_a_task_leaves_the_mouse_alone_and_asks_before_yes(self):
        from test_v10_reflex import Brain, Session
        h, t = self.make()
        with tempfile.TemporaryDirectory() as d:
            async def audit(a, x=""):
                pass
            ai = Session(['{"do":"set","n":1,"text":"Ravi"}\n{"do":"press","n":10}\n', '{"do":"done","say":"I left it."}'])
            eng = computeruse.Engine({"state": {"web_hands": h, "brain": Brain(ai)}, "audit": audit, "commander": lambda: True, "host_only": lambda r: True}, Path(d))
            eng.perm = {"ok": False, "problems": ["no screen here"], "ts": 9e12}                     # a browser task needs no screen permission
            r = await eng.start_task("sort out the order", hands="web")
            self.assertTrue(r["ok"], r)
            asked = None
            for _ in range(400):
                await asyncio.sleep(0.005)
                if eng.ctl.pending:
                    asked = dict(eng.ctl.pending)
                    eng.decide("deny")
                if eng.runner.done():
                    break
        self.assertEqual(eng.task["status"], "done", eng.task["error"])
        self.assertIsNone(eng.inp)
        self.assertIsNone(eng.watchdog)
        self.assertEqual(asked["category"], "delete")
        self.assertIn("own browser window", ai.asked[0])
        self.assertNotIn("hunter2", ai.asked[0])
        self.assertNotIn("browser_click", t.names())


if __name__ == "__main__":
    unittest.main()
