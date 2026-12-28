"""Windows-native actions for the real-time engine — an explicit allow-list.

Nothing here runs arbitrary commands: every action is a named, reviewed
operation (launch a known app, open a known folder, a media/volume key, lock
the workstation). The LLM never reaches this module; only the deterministic
intent router does, and every call is audited by the engine.

Each action returns {"ok": bool, "say": str, ...}. On macOS a native
equivalent is used where one exists (`open -a` for mapped apps, `open` for the
standard home folders, AppleScript for volume/mute); everything else, and every
action on other hosts, returns ok=False with an honest reason. No Windows API
(ctypes.windll, os.startfile, CREATE_NO_WINDOW) is touched off Windows.

v10.2: every program of the Start menu (or the Mac's Applications folders) can be opened by its name (programs.py): that list, which
the computer itself gives, is the allow-list. And what is opened comes to the front (frontwin.py); the answer says "is open" only
when its window is there.
"""

import ctypes
import os
import platform
import re
import subprocess
import threading
import time
from pathlib import Path

import frontwin

IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"

# spoken/typed name → (label, launch target)
APPS: dict[str, tuple[str, list[str]]] = {
    "notepad":        ("Notepad",         ["notepad.exe"]),
    "calculator":     ("Calculator",      ["calc.exe"]),
    "calc":           ("Calculator",      ["calc.exe"]),
    "paint":          ("Paint",           ["mspaint.exe"]),
    "file explorer":  ("File Explorer",   ["explorer.exe"]),
    "explorer":       ("File Explorer",   ["explorer.exe"]),
    "task manager":   ("Task Manager",    ["taskmgr.exe"]),
    "settings":       ("Settings",        ["explorer.exe", "ms-settings:"]),
    "control panel":  ("Control Panel",   ["control.exe"]),
    "snipping tool":  ("Snipping Tool",   ["explorer.exe", "ms-screenclip:"]),
    "camera":         ("Camera",          ["explorer.exe", "microsoft.windows.camera:"]),
    "terminal":       ("Windows Terminal", ["wt.exe"]),
}

# macOS equivalents of the allow-listed names above (`open -a <App>`). A name
# with no honest macOS counterpart (Paint, Control Panel, Camera) is left out
# and returns an "unsupported" answer instead of launching something else.
MAC_APPS: dict[str, tuple[str, str]] = {
    "notepad":        ("TextEdit",         "TextEdit"),
    "calculator":     ("Calculator",       "Calculator"),
    "calc":           ("Calculator",       "Calculator"),
    "file explorer":  ("Finder",           "Finder"),
    "explorer":       ("Finder",           "Finder"),
    "task manager":   ("Activity Monitor", "Activity Monitor"),
    "settings":       ("System Settings",  "System Settings"),
    "snipping tool":  ("Screenshot",       "Screenshot"),
    "terminal":       ("Terminal",         "Terminal"),
}

FOLDERS: dict[str, str] = {
    "downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
    "pictures": "Pictures", "music": "Music", "videos": "Videos",
}

# virtual-key codes for media/volume keys (sent with keybd_event)
VK = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD,
      "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}


def _unsupported(what: str) -> dict:
    where = "on Windows" if not IS_MAC else "on Windows, not on macOS"
    return {"ok": False, "say": f"{what} is only available {where}, sir.", "supported": False}


def _flags() -> int:
    # creationflags must be 0 on POSIX (any other value raises ValueError)
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0


def _mac_run(args: list[str], timeout: float = 5) -> tuple[bool, str]:
    """Run a fixed macOS command (never a shell). (ok, error text)."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:200]
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


def _shown(label: str, start, patience: float) -> dict:
    """Start something and see to it that its window is in front. Waits `patience` seconds for the answer; a program that needs longer is
    still brought to the front when its window appears. With more than two seconds of patience somebody waits to work in it: then it does not
    wait for a rest of the operator's hands, and the answer is certain. {"ok", "say", "front": True / False / None = not known yet}"""
    before, t0, box, known = frontwin.known(), time.perf_counter(), {}, threading.Event()
    work = patience > 2

    def run():
        try:
            start()
        except Exception as e:
            box["error"] = str(e)
            known.set()
            return
        box.update(frontwin.arrive(before, label, patience if work else 10.0, start=t0, polite=0 if work else 1.5))
        known.set()
        if box.get("seen") is False:
            frontwin.later(before, label, start=t0)            # it takes its time: the answer is given, the window still comes to the front
    threading.Thread(target=run, daemon=True, name="open " + label[:24]).start()
    known.wait(patience + 2 if work else patience)
    if "error" in box:
        return {"ok": False, "say": f"Couldn't open {label}: {box['error']}"}
    if box.get("seen") and not box["front"]:
        return {"ok": True, "front": False, "say": f"{label} is open, but behind the window in front: Windows did not let it come forward."}
    if box.get("seen") is False:                              # it was waited for, and there is nothing to see
        return {"ok": True, "front": False, "say": f"{label} was started, but no window of it has appeared yet."}
    return {"ok": True, "front": True, "ms": box["ms"], "say": f"{label} is open."} if box.get("front") else {"ok": True, "front": None, "say": f"Opening {label}."}


def open_program(name: str, ident: str, patience: float = 0.9) -> dict:
    """A program from the list the computer itself gives (programs.py): never a path or a command from a sentence."""
    if IS_MAC:
        ok, err = _mac_run(["open", ident], 15)
        if not ok:
            return {"ok": False, "say": f"Couldn't open {name}: {err or 'open failed'}"}
        return {"ok": True, "front": True, "say": f"Opening {name}.", "action": "open_app", "target": name}      # macOS brings it to the front itself
    if not IS_WIN:
        return _unsupported("Launching apps")
    r = _shown(name, lambda: os.startfile(ident if ident.lower().endswith(".lnk") else "shell:AppsFolder\\" + ident), patience)      # type: ignore[attr-defined]
    return {**r, "action": "open_app", "target": name}


def switch_to(hwnd: int, name: str) -> dict:
    """Bring a window that is open already to the front."""
    if frontwin.bring(hwnd):
        return {"ok": True, "say": f"{name} is in front.", "action": "switch", "target": name}
    return {"ok": False, "say": f"Windows did not let {name} come to the front."}


def close_window(hwnd: int, name: str, wait: float = 1.2) -> dict:
    """v10.3: like the X in its corner. The program closes itself and may ask about unsaved work; nothing is ever killed."""
    if not IS_WIN:
        return _unsupported("Closing windows")
    from ctypes import wintypes as wt
    user32 = ctypes.WinDLL("user32")
    user32.PostMessageW.argtypes, user32.IsWindow.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], [wt.HWND]
    user32.IsWindowVisible.argtypes = [wt.HWND]
    if not user32.PostMessageW(hwnd, 0x0112, 0xF060, 0):       # WM_SYSCOMMAND, SC_CLOSE
        return {"ok": False, "say": f"Windows did not let me close {name}."}
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
            return {"ok": True, "say": f"{name} is closed.", "action": "close", "target": name}
        time.sleep(0.03)
    return {"ok": True, "closed": False, "say": f"I asked {name} to close, and it is still open. It may want to know about unsaved work.", "action": "close", "target": name}


def minimise_window(hwnd: int, name: str) -> dict:
    if not IS_WIN:
        return _unsupported("Minimising windows")
    from ctypes import wintypes as wt
    user32 = ctypes.WinDLL("user32")
    user32.ShowWindowAsync.argtypes = [wt.HWND, ctypes.c_int]
    user32.ShowWindowAsync(hwnd, 6)
    return {"ok": True, "say": f"{name} is out of the way.", "action": "minimise", "target": name}


def quit_program(name: str, hide: bool = False) -> dict:
    """The same on a Mac. The name is an argument of the script, never a part of it."""
    if not IS_MAC:
        return _unsupported("Closing programs")
    ok, err = _mac_run(["osascript", "-e", "on run a", "-e", "tell application (item 1 of a) to " + ("set miniaturized of every window to true" if hide else "quit"), "-e", "end run", name], 10)
    return {"ok": ok, "say": f"{name} is {'out of the way' if hide else 'closed'}." if ok else f"I could not close {name}: {err or 'macOS said no'}"}


def close_tab(site: str) -> dict:
    """The tab BUCS opened, only while it is the one that is shown: the title of the browser's window has to name it."""
    want = re.sub(r"[^a-z0-9]", "", site.lower())
    w = next((w for w in frontwin.windows() if w["app"].lower() in frontwin.BROWSERS and want and want in re.sub(r"[^a-z0-9]", "", w["title"].lower())), None)
    if w is None or not frontwin.bring(w["hwnd"]):
        return {"ok": False, "say": f"{site.capitalize()} is not the tab that is shown now, so I left your browser alone."}
    import computeruse_screen as scr
    try:
        scr.Input().key(["ctrl", "w"], place=scr.Place({"hwnd": w["hwnd"]}))
    except Exception:
        return {"ok": False, "say": "Another window came to the front, so I pressed nothing."}
    return {"ok": True, "say": f"{site.capitalize()} is closed.", "action": "close_tab", "target": site}


def open_app(name: str, patience: float = 0.9) -> dict:
    """One of the names below, or any program of this computer whose name fits and is unmistakable."""
    import programs
    key = name.lower().strip()
    if (IS_WIN or IS_MAC) and key not in APPS:
        hits = programs.find(programs.CURRENT.items, name) if programs.CURRENT else []
        if len(hits) == 1:
            return open_program(hits[0]["name"], hits[0]["id"], patience)
        if hits:
            return {"ok": False, "say": f"{name} can be {programs.listing([h['name'] for h in hits])}. Say which one."}
    if IS_MAC:
        if key not in APPS:
            return {"ok": False, "say": f"{name} isn't on my approved app list, sir."}
        if key not in MAC_APPS:
            return {"ok": False, "supported": False,
                    "say": f"{APPS[key][0]} is a Windows app with no macOS equivalent on my list, sir."}
        label, app = MAC_APPS[key]
        ok, err = _mac_run(["open", "-a", app])
        if ok:
            return {"ok": True, "say": f"Opening {label}.", "action": "open_app", "target": label}
        return {"ok": False, "say": f"Couldn't open {label}: {err or 'open failed'}"}
    if not IS_WIN:
        return _unsupported("Launching apps")
    if key not in APPS:
        return {"ok": False, "say": f"{name} isn't on my approved app list, sir."}
    label, cmd = APPS[key]
    r = _shown(label, lambda: subprocess.Popen(cmd, close_fds=True, creationflags=_flags()), patience)
    return {**r, "action": "open_app", "target": label}


# Where Windows itself says these folders are: with OneDrive's backup, <home>\Documents is not the folder with the documents
SHELL_FOLDERS = {"Downloads": "Downloads", "Documents": "Personal", "Desktop": "Desktop", "Pictures": "My Pictures", "Music": "My Music", "Videos": "My Video"}


def open_folder(name: str, patience: float = 0.9) -> dict:
    if not (IS_WIN or IS_MAC):
        return _unsupported("Opening folders")
    sub = FOLDERS.get(name.lower().strip())
    if not sub:
        return {"ok": False, "say": f"I don't have a folder called {name}, sir."}
    if IS_MAC:
        path = Path.home() / sub
        if not path.exists():
            return {"ok": False, "say": f"Your {sub} folder doesn't exist on this machine."}
        ok, err = _mac_run(["open", str(path)])
        if ok:
            return {"ok": True, "say": f"Opening {sub}.", "action": "open_folder", "target": str(path)}
        return {"ok": False, "say": f"Couldn't open {sub}: {err or 'open failed'}"}
    r = _shown(sub, lambda: os.startfile("shell:" + SHELL_FOLDERS[sub]), patience)      # type: ignore[attr-defined]
    return {**r, "action": "open_folder", "target": sub}


# macOS: volume/mute through AppleScript (no key injection, no extra permission).
# Play/pause/next/previous have no app-neutral equivalent, so they stay unsupported.
_MAC_VOLUME = {
    "volume_up":   "set volume output volume ((output volume of (get volume settings)) + {n})",
    "volume_down": "set volume output volume ((output volume of (get volume settings)) - {n})",
    "mute":        "set volume output muted (not (output muted of (get volume settings)))",
}


def media_key(name: str, presses: int = 1) -> dict:
    if IS_MAC:
        if name not in VK:
            return {"ok": False, "say": "Unknown media control."}
        script = _MAC_VOLUME.get(name)
        if not script:
            return {"ok": False, "supported": False,
                    "say": "Track controls aren't available on macOS yet, sir."}
        step = 2 * max(1, min(int(presses or 1), 25))          # one Windows key press ~ 2%
        ok, err = _mac_run(["osascript", "-e", script.format(n=step)])
        words = {"volume_up": "Volume up", "volume_down": "Volume down", "mute": "Toggled mute"}
        if ok:
            return {"ok": True, "say": f"{words[name]}.", "action": "media", "target": name}
        return {"ok": False, "say": f"Media control failed: {err or 'osascript failed'}"}
    if not IS_WIN:
        return _unsupported("Media keys")
    code = VK.get(name)
    if code is None:
        return {"ok": False, "say": "Unknown media control."}
    try:
        user32 = ctypes.windll.user32                 # type: ignore[attr-defined]
        for _ in range(max(1, min(presses, 25))):
            user32.keybd_event(code, 0, 0, 0)
            user32.keybd_event(code, 0, 2, 0)         # KEYEVENTF_KEYUP
        words = {"volume_up": "Volume up", "volume_down": "Volume down", "mute": "Toggled mute",
                 "play_pause": "Play / pause", "next": "Next track", "previous": "Previous track"}
        return {"ok": True, "say": f"{words[name]}.", "action": "media", "target": name}
    except Exception as e:
        return {"ok": False, "say": f"Media key failed: {e}"}


KEYS = {"desktop": (0x5B, 0x44), "snapshot": (0x5B, 0x2C)}             # Win+D, Win+PrintScreen (Windows saves the picture itself)


def shortcut(name: str) -> dict:
    """"Show the desktop" and "take a screenshot": the system's own shortcuts, nothing else."""
    says = {"desktop": "Here's the desktop.", "snapshot": "Saved in Pictures, Screenshots."}
    if name not in KEYS:
        return {"ok": False, "say": "Unknown shortcut."}
    if IS_MAC:
        if name == "desktop":
            ok, err = _mac_run(["open", "-a", "Mission Control", "--args", "1"])
        else:
            import time
            from pathlib import Path
            to = Path.home() / "Desktop" / time.strftime("BUCS %Y-%m-%d %H.%M.%S.png")
            ok, err = _mac_run(["screencapture", "-x", str(to)], 10)
            ok = ok and to.exists()
        return {"ok": ok, "say": (says[name] if name == "desktop" else "Saved on your desktop.") if ok else f"macOS refused: {err or 'no picture was made'}"}
    if not IS_WIN:
        return _unsupported("That shortcut")
    try:
        for code in KEYS[name]:
            ctypes.windll.user32.keybd_event(code, 0, 0, 0)          # type: ignore[attr-defined]
        for code in reversed(KEYS[name]):
            ctypes.windll.user32.keybd_event(code, 0, 2, 0)          # type: ignore[attr-defined]
        return {"ok": True, "say": says[name]}
    except Exception as e:
        return {"ok": False, "say": f"That didn't work: {e}"}


def lock_screen() -> dict:
    if not IS_WIN:
        return _unsupported("Locking the screen")
    try:
        ok = bool(ctypes.windll.user32.LockWorkStation())   # type: ignore[attr-defined]
        return {"ok": ok, "say": "Locking the workstation." if ok else "Windows refused the lock request.",
                "action": "lock"}
    except Exception as e:
        return {"ok": False, "say": f"Lock failed: {e}"}


def catalog() -> dict:
    """What the action layer can do — shown in the dashboard / used by tests."""
    if IS_MAC:
        return {"platform": platform.system(), "apps": sorted({v[0] for v in MAC_APPS.values()}),
                "folders": sorted(FOLDERS.values()), "media": sorted(_MAC_VOLUME), "lock": False}
    if not IS_WIN:
        return {"platform": platform.system(), "apps": [], "folders": [], "media": [], "lock": False,
                "note": "Desktop actions are only available on Windows and macOS."}
    return {"platform": platform.system(), "apps": sorted({v[0] for v in APPS.values()}),
            "folders": sorted(FOLDERS.values()), "media": sorted(VK), "lock": IS_WIN}
