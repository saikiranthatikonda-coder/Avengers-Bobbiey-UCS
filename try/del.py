"""How does a real Delete reach a selected file in the Explorer of GitHub's Windows? Every way with a file of its own."""
import asyncio, subprocess, sys, tempfile, time, winreg
from pathlib import Path
sys.path[:0] = ["tools", "."]
import real_checks as rc
import frontwin as fw
import reflex

me = rc.Person()


def where() -> str:
    async def ask():
        h = reflex.Hands(); r = await h.ask("cursor"); h.close(); await asyncio.sleep(0.1); return r
    c = asyncio.run(ask())
    return f"{c.get('app')} · {c.get('title')} · {c.get('kind')} {c.get('name')} {c.get('near') or ''}"[:260]


def send(*keys, hold=0.0, scan=False):
    down, up = [], []
    for vk, sc in keys:
        a, b = me.Input(type=1), me.Input(type=1)
        a.u.ki.vk = b.u.ki.vk = 0 if scan else vk
        a.u.ki.scan = b.u.ki.scan = sc
        ext = 1 if vk in (0x2E, 0x24, 0x28) else 0
        a.u.ki.flags, b.u.ki.flags = ext | (8 if scan else 0), ext | 2 | (8 if scan else 0)
        down.append(a); up.insert(0, b)
    for x in down: me._send(x)
    time.sleep(hold)
    for x in up: me._send(x)


DEL, SHIFT, CTRL, D, HOME, DOWN, F2, ENTER = (0x2E, 0x53), (0x10, 0x2A), (0x11, 0x1D), (0x44, 0x20), (0x24, 0x47), (0x28, 0x50), (0x71, 0x3C), (0x0D, 0x1C)


def gui():
    import pyautogui
    pyautogui.press("delete")


def rename():
    send(F2, hold=0.05); time.sleep(1); me.write("zz"); time.sleep(0.3); send(ENTER, hold=0.05)


ways = {"down and up at once": lambda: send(DEL), "held for 80 ms": lambda: send(DEL, hold=0.08), "by scan code": lambda: send(DEL, hold=0.08, scan=True), "pyautogui": gui,
        "after Home": lambda: (send(HOME, hold=0.05), time.sleep(0.5), send(DEL, hold=0.08)), "Ctrl+D": lambda: send(CTRL, D, hold=0.08), "Shift+Delete": lambda: send(SHIFT, DEL, hold=0.08), "F2 and a new name": rename}
for name, act in ways.items():
    folder = Path(tempfile.mkdtemp(prefix="del-")); keep = folder / "keep me.txt"; keep.write_text("a file", encoding="utf-8")
    subprocess.Popen(f'explorer.exe /select,"{keep}"')
    win = rc.until(lambda: next((w["hwnd"] for w in fw.windows() if folder.name in w["title"]), None), 25, 0.1) or 0
    time.sleep(2); there = fw.bring(win); time.sleep(0.7)
    a, before = where(), {w["hwnd"] for w in fw.windows()}
    act()
    time.sleep(3)
    new = [f"{w['app']}: {w['title']}" for w in fw.windows() if w["hwnd"] not in before]
    b, files = where(), [p.name for p in folder.iterdir()]
    rest = ""
    if files == ["keep me.txt"] and (new or fw.front() != win):
        send(ENTER, hold=0.05); time.sleep(3)
        rest = f"; after Enter: {[p.name for p in folder.iterdir()]}"
    rc.note(f"Way: {name}", files != ["keep me.txt"] or bool(rest and "keep me.txt" not in rest), f"window in front: {there}; before: “{a}”; new windows: {new}; after: “{b}”; files: {files}{rest}")
    me.closes(win)
for root, n in ((winreg.HKEY_CURRENT_USER, "user"), (winreg.HKEY_LOCAL_MACHINE, "computer")):
    vals = {}
    for key in (r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer", r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket"):
        try:
            with winreg.OpenKey(root, key) as k:
                for i in range(winreg.QueryInfoKey(k)[1]):
                    v = winreg.EnumValue(k, i); vals[v[0]] = v[1] if isinstance(v[1], (int, str)) else "…"
        except OSError as e:
            vals[key[-20:]] = str(e)[:40]
    rc.note(f"Settings of the {n}", True, str(vals)[:900])
