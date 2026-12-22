"""SIDEKICK window (see sidekick.py). Run by BUCS: pythonw sidekick_app.py <port>."""

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.request

BG, PANEL, LINE, CYAN, ORANGE, GREEN, RED, TXT, DIM = "#02060d", "#071422", "#0b2540", "#00d9ff", "#ff6b00", "#2bd46f", "#ff4d5e", "#c8e6ff", "#6b94b4"
W, H = 380, 336
STATE = {"idle": ("READY", DIM), "listening": ("LISTENING", GREEN), "waiting": ("GO ON…", GREEN), "processing": ("UNDERSTANDING", CYAN),
         "speaking": ("SPEAKING", ORANGE)}


class App:
    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}/api/sidekick"
        self.inbox: queue.Queue = queue.Queue()
        self.rect, self.focused, self.last_ok = None, False, time.time()
        self.dodged, self.corner, self.prev, self.view, self.quit = 0, 0, None, {}, False
        if os.name == "nt":                              # real pixels, the same ones the agent's pointer uses
            import ctypes
            try:
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                pass
            ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
            before = ctypes.windll.user32.GetForegroundWindow()
        self.root = r = tk.Tk()
        self.k = max(1.0, r.winfo_fpixels("1i") / 96)
        r.title("BUCS SIDEKICK")
        r.configure(bg=CYAN)
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        self.build()
        self.place(0)
        r.update_idletasks()
        self.native()
        if os.name == "nt" and before:                   # opening must not take the keyboard from the app in use
            r.update()
            self.u.SetForegroundWindow(ctypes.c_void_p(before))
        threading.Thread(target=self.poll, daemon=True).start()
        r.after(80, self.tick)

    # ── layout ──
    def px(self, n):
        return int(n * self.k)

    def build(self):
        r, f = self.root, tk.Frame(self.root, bg=BG)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        head = tk.Frame(f, bg=PANEL)
        head.pack(fill="x")
        self.dot = tk.Label(head, text="●", bg=PANEL, fg=DIM, font=("Segoe UI", 12))
        self.dot.pack(side="left", padx=(10, 4), pady=5)
        self.title = tk.Label(head, text="SIDEKICK", bg=PANEL, fg=CYAN, font=("Consolas", 11, "bold"))
        self.title.pack(side="left")
        self.stat = tk.Label(head, text="CONNECTING", bg=PANEL, fg=DIM, font=("Consolas", 9))
        self.stat.pack(side="left", padx=8)
        self.btn(head, "✕", self.shut, DIM).pack(side="right", padx=6)
        for w in (head, self.title, self.dot, self.stat):
            w.bind("<Button-1>", self.grab)
            w.bind("<B1-Motion>", self.drag)
        self.meter = tk.Canvas(f, height=self.px(3), bg=LINE, highlightthickness=0)
        self.meter.pack(fill="x")
        self.bar = self.meter.create_rectangle(0, 0, 0, self.px(3), fill=GREEN, width=0)
        foot = tk.Frame(f, bg=BG)
        foot.pack(side="bottom", fill="x", padx=10, pady=(4, 10))
        self.stop = self.btn(foot, "■ STOP", lambda: self.post("stop"), RED)
        self.stop.pack(side="left")
        self.live = self.btn(foot, "LIVE CONTROL", self.toggle_live, DIM)
        self.live.pack(side="left", padx=6)
        self.mic = self.btn(foot, "MIC", self.toggle_mic, DIM)
        self.mic.pack(side="left")
        self.back = self.btn(foot, "▶ HAND BACK", lambda: self.post("resume"), GREEN)
        row = tk.Frame(f, bg=BG)
        row.pack(side="bottom", fill="x", padx=10, pady=4)
        self.entry = tk.Entry(row, bg=PANEL, fg=TXT, insertbackground=CYAN, relief="flat", font=("Segoe UI", 10), highlightthickness=1,
                              highlightbackground=LINE, highlightcolor=CYAN)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.entry.bind("<Button-1>", self.focus_entry)
        self.entry.bind("<Return>", self.send)
        self.entry.bind("<Escape>", lambda _e: self.unfocus())
        self.ask = tk.Frame(f, bg=PANEL, highlightthickness=1, highlightbackground=ORANGE)
        self.ask_text = tk.Label(self.ask, bg=PANEL, fg=TXT, font=("Segoe UI", 10), wraplength=self.px(330), justify="left", anchor="w")
        self.ask_text.pack(fill="x", padx=8, pady=(6, 2))
        yn = tk.Frame(self.ask, bg=PANEL)
        yn.pack(anchor="w", padx=8, pady=(0, 6))
        self.yes = self.btn(yn, "YES", lambda: self.decide(True), GREEN)
        self.yes.pack(side="left")
        self.no = self.btn(yn, "NO", lambda: self.decide(False), RED)
        self.no.pack(side="left", padx=6)
        self.heard = tk.Label(f, bg=BG, fg=DIM, font=("Segoe UI", 10, "italic"), wraplength=self.px(352), justify="left", anchor="w", text="")
        self.heard.pack(fill="x", padx=10, pady=(8, 2))
        self.reply = tk.Label(f, bg=BG, fg=TXT, font=("Segoe UI", 11), wraplength=self.px(352), justify="left", anchor="nw",
                              text="Just talk. Say what you want done on this PC.")
        self.reply.pack(fill="both", expand=True, padx=10)
        self.work = tk.Label(f, bg=BG, fg=CYAN, font=("Consolas", 9), anchor="w", wraplength=self.px(352), justify="left")
        self.work.pack(fill="x", padx=10)

    def btn(self, parent, text, cmd, color):
        return tk.Button(parent, text=text, command=cmd, bg=PANEL, fg=color, activebackground=LINE, activeforeground=color, relief="flat", bd=0,
                         font=("Consolas", 9, "bold"), padx=8, pady=4, takefocus=0, cursor="hand2")

    def place(self, corner):
        """Corners of the work area, clear of the taskbar and of the fail-safe corner pixels."""
        self.corner = corner % 4
        l, t, rr, b = 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            a = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(a), 0):
                l, t, rr, b = a.left, a.top, a.right, a.bottom
        w, h, m = self.px(W), self.px(H), self.px(18)
        x, y = [(rr - w - m, b - h - m), (rr - w - m, t + m), (l + m, b - h - m), (l + m, t + m)][self.corner]
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ── Windows: never steal focus, never appear in BUCS's screenshots ──
    def native(self):
        self.hidden = False
        if os.name != "nt":
            return
        import ctypes
        u = ctypes.windll.user32
        u.GetAncestor.restype = u.GetForegroundWindow.restype = ctypes.c_void_p
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.hwnd = u.GetAncestor(self.root.winfo_id(), 2)
        get, put = u.GetWindowLongPtrW, u.SetWindowLongPtrW
        get.restype, get.argtypes = ctypes.c_ssize_t, [ctypes.c_void_p, ctypes.c_int]
        put.restype, put.argtypes = ctypes.c_ssize_t, [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        put(self.hwnd, -20, get(self.hwnd, -20) | 0x08000000 | 0x80 | 0x8)     # NOACTIVATE | TOOLWINDOW | TOPMOST
        u.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.hidden = bool(u.SetWindowDisplayAffinity(self.hwnd, 0x11)) if "--demo" not in sys.argv else False   # EXCLUDEFROMCAPTURE
        self.u = u

    def focus_entry(self, _e):
        if os.name == "nt" and not self.focused:
            self.prev = self.u.GetForegroundWindow()
        self.focused = True
        self.root.focus_force()
        self.entry.focus_set()

    def unfocus(self):
        self.focused = False
        self.root.focus_set()
        if os.name == "nt" and self.prev:
            import ctypes
            self.u.SetForegroundWindow(ctypes.c_void_p(self.prev))

    # ── actions ──
    def post(self, path, body=None):
        threading.Thread(target=self._post, args=(path, body), daemon=True).start()

    def _post(self, path, body=None):
        req = urllib.request.Request(f"{self.base}/{path}", json.dumps(body or {}).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.loads(r.read())

    def send(self, _e=None):
        text = self.entry.get().strip()
        if text:
            p = self.view.get("pending") or {}
            if p.get("kind") == "question":
                self.post("decide", {"id": p["id"], "yes": True, "text": text})
            else:
                self.post("say", {"text": text})
            self.entry.delete(0, "end")
        self.unfocus()

    def decide(self, yes):
        p = self.view.get("pending")
        if p:
            self.post("decide", {"id": p["id"], "yes": yes})

    def toggle_live(self):
        self.post("live", {"on": not self.view.get("live")})

    def toggle_mic(self):
        self.post("listen", {"on": bool(self.view.get("asleep"))})

    def shut(self):
        self.quit = True
        try:
            self._post("close")
        except Exception:
            pass
        self.root.destroy()

    def grab(self, e):
        self.off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag(self, e):
        self.root.geometry(f"+{e.x_root - self.off[0]}+{e.y_root - self.off[1]}")

    # ── state ──
    def poll(self):
        while not self.quit:
            try:
                self.inbox.put(self._post("beat", {"rect": self.rect, "focused": self.focused}))
                self.last_ok = time.time()
            except Exception:
                self.inbox.put(None)
            time.sleep(0.2)

    def tick(self):
        if self.quit:
            return
        r = self.root
        self.rect = [r.winfo_rootx(), r.winfo_rooty(), r.winfo_width(), r.winfo_height()]
        v = None
        while not self.inbox.empty():
            v = self.inbox.get()
            if v:
                self.view = v
        if time.time() - self.last_ok > 20 or self.view.get("close"):
            self.quit = True
            r.destroy()                                  # BUCS stopped, or closed it
            return
        if time.time() - self.last_ok > 2:
            self.stat.config(text="BUCS IS NOT ANSWERING", fg=RED)
        elif v:
            self.paint(self.view)
        r.after(80, self.tick)

    def paint(self, v):
        c = v.get("computer") or {}
        busy = c.get("status") in ("starting", "thinking", "acting", "awaiting_approval", "awaiting_input", "paused", "taken_over")
        name, col = STATE.get(v["voice"], STATE["idle"])
        if v["voice"] == "idle" and v.get("doing"):
            name, col = v["doing"].upper()[:26], CYAN
        if v.get("asleep"):
            name, col = "MIC PAUSED", DIM
        self.stat.config(text=name, fg=col)
        self.dot.config(fg=ORANGE if busy else col)
        self.meter.coords(self.bar, 0, 0, int(self.meter.winfo_width() * min(100, v.get("level", 0)) / 100), self.px(3))
        self.heard.config(text=f"“{v['heard'][:150]}”" if v.get("heard") else "")
        if v.get("reply"):
            self.reply.config(text=v["reply"][-330:])
        held = c.get("status") in ("paused", "taken_over")
        last = (c.get("last") or [""])[-1]
        self.work.config(text=(f"PC · {'YOU HAVE CONTROL' if held else 'STEP ' + str(c.get('step', 0))} · {last}"[:110]) if busy else "")
        self.live.config(text="● LIVE CONTROL" if v.get("live") else "○ LIVE CONTROL", fg=GREEN if v.get("live") else DIM)
        self.mic.config(text="MIC OFF" if v.get("asleep") else "MIC ON", fg=DIM if v.get("asleep") else GREEN)
        self.back.pack(side="left", padx=6) if held else self.back.pack_forget()
        p = v.get("pending")
        if p:
            self.ask_text.config(text=(f"In {p.get('left', 0):.0f}s: " if p["kind"] == "countdown" else "") + p["text"][:230])
            if p["kind"] == "question":
                self.yes.pack_forget()
                self.no.pack_forget()
            elif not self.yes.winfo_ismapped():
                self.yes.pack(side="left")
                self.no.pack(side="left", padx=6)
            self.ask.pack(side="bottom", fill="x", padx=10, pady=4)
        else:
            self.ask.pack_forget()
        if v.get("dodge", 0) > self.dodged:
            self.dodged = v["dodge"]
            self.place(self.corner + 1)


if __name__ == "__main__":
    App(int(sys.argv[1])).root.mainloop()
