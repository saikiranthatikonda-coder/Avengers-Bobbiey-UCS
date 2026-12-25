"""Does a field keep the keyboard after BUCS has put it there, and does the text land in it? The released helper (v10.1.1) against the new one.
Before every round the cursor is put into ANOTHER field and another window comes to the front, so whatever a window remembers is the wrong place.
Only on GitHub's Windows machine. usage: python try/cursor_rounds.py <folder with the old version>"""
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
if not os.environ.get("CI"):
    sys.exit("only on GitHub")
import real_checks                                           # noqa: E402
import reflex                                                # noqa: E402


class Helper(reflex.Hands):
    def __init__(self, folder):
        super().__init__()
        self.folder = folder

    async def _start(self):
        self.proc = await asyncio.create_subprocess_exec(sys.executable, "-s", str(Path(self.folder) / "reflex_win.py"), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.DEVNULL, limit=1 << 24, creationflags=0x08000000, cwd=self.folder)
        assert await asyncio.wait_for(self.proc.stdout.readline(), 30)


async def fields(h, hwnd, kinds=("field",)):
    v = await h.ask("read", hwnd=hwnd)
    return {i["name"]: i for i in v.get("items") or [] if i["kind"] in kinds and not i.get("readonly")}


async def rounds(who, helper, eye, title, hwnd, other, n):
    ids, eyes = await fields(helper, hwnd), await fields(eye, hwnd)
    names = [x for x in ids if x in eyes]
    away = await fields(eye, hwnd, ("field", "button", "checkbox", "list")) if len(names) < 2 else eyes      # a dialog with one text field: from its buttons
    from_ = list(away)
    if not names or len(from_) < 2:
        return real_checks.note(f"{who}: {title}", False, f"only {names} and {from_} to use")
    stay = moved = never = right = elsewhere = nowhere = refused = apart = 0
    slow, seen_at = 0.0, []
    for i in range(n):
        name = names[i % len(names)]
        before = [x for x in from_ if x != name][i % (len(from_) - 1)]
        put = await eye.ask("act", n=away[before]["id"], do="focus")
        c = await eye.ask("cursor")
        apart += bool(put.get("ok") and c.get("name") != name)
        await asyncio.sleep(0.05)
        await eye.ask("bring", hwnd=other)
        await asyncio.sleep(0.05)
        t0 = time.perf_counter()
        r = await helper.ask("act", n=ids[name]["id"], do="focus")
        slow = max(slow, (time.perf_counter() - t0) * 1000)
        if i % 2:                                             # every second round: look where the cursor is, for 200 ms
            was = []
            while time.perf_counter() - t0 < 0.2 + slow / 1000:
                c = await eye.ask("cursor")
                was.append(c.get("hwnd") == hwnd and c.get("name") == name)
                await asyncio.sleep(0.008)
            stay, moved, never = stay + all(was), moved + (any(was) and not was[-1]), never + (not any(was))
            if not all(was):
                seen_at.append(f"{name}: right in {sum(was)} of {len(was)} looks, at the end {'right' if was[-1] else 'in ' + str(c.get('name'))}")
        else:                                                 # every other round: type at once, and see which field has the letters
            word = f"q{i}z"
            r = await helper.ask("type", text=word, hwnd=hwnd)
            await asyncio.sleep(0.12)
            now = await fields(eye, hwnd)
            has = [k for k, v in now.items() if word in str(v.get("value", ""))]
            right, elsewhere, nowhere = right + (has == [name]), elsewhere + (bool(has) and has != [name]), nowhere + (not has)
            refused += not r.get("ok")
            if has != [name]:
                seen_at.append(f"text for {name} is in {has or 'no field'} {r.get('error') or ''}")
            eyes = now
            away = await fields(eye, hwnd, ("field", "button", "checkbox", "list")) if len(names) < 2 else eyes
            for k in has:
                await eye.ask("act", n=eyes[k]["id"], do="set", text="")
    half = n // 2
    good = stay == half and right == n - half
    real_checks.note(f"{who}: {title}", good or who.startswith("v10.1.1"),
                     f"cursor stays {stay} of {half} (moved away {moved}, never there {never}); text in the right field {right} of {n - half} (elsewhere {elsewhere}, nowhere {nowhere}, refused {refused}); "
                     f"at most {slow:.0f} ms; {apart} of {n} rounds began in another place\n" + "\n".join(seen_at[:6]))


async def go(old):
    eye, new, was = reflex.Hands(), Helper(ROOT), Helper(old)
    subprocess.Popen(["charmap.exe"])
    hw = {}
    for _ in range(80):
        hw = {w["title"]: w["hwnd"] for w in (await eye.ask("windows")).get("windows") or []}
        if {"BUCS test window", "BUCS other window", "Character Map"} <= set(hw):
            break
        await asyncio.sleep(0.4)
    print("windows:", list(hw))
    other = hw["BUCS other window"]
    v = await eye.ask("read", hwnd=hw["Character Map"])
    more = next((i for i in v.get("items") or [] if i["name"].lower() == "advanced view"), None)
    if more:
        print("advanced view:", await eye.ask("act", n=more["id"], do="on"))
        await asyncio.sleep(0.6)
    for title in ("BUCS test window", "Character Map"):
        print(title, [(k, i["kind"]) for k, i in (await fields(eye, hw[title])).items()], flush=True)
        for who, h in (("v10.1.1", was), ("v10.2", new)):
            await rounds(who, h, eye, title, hw[title], other, 24)
    for h in (eye, new, was):
        h.close()
    await asyncio.sleep(0.3)


ps = [real_checks.own_window(), real_checks.own_window("-Title", "BUCS other window", "-X", "480", "-Y", "160", "-Letter")]
try:
    asyncio.run(go(sys.argv[1]))
finally:
    for p in ps:
        p.kill()
