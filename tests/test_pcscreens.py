"""THIS PC'S OWN SCREENS AND SOUND. Nothing on the real PC is changed: Windows' libraries (dxva2, user32, ole32) and every outside program are replaced by an emulated PC
that follows the published rules (MCCS 2.2a, the Win32 pages) and writes down every breach: a code set that was never read, a value the monitor does not list, a handle used after closing or left open,
flags that Windows would refuse. Only the last class looks at the real PC, and only reads; every setter is taken away for it."""

import contextlib
import ctypes
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from ctypes import wintypes as wt
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import devdrive  # noqa: E402
import pcscreens as p  # noqa: E402

CALL = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
CAPS = "(prot(monitor)type(LCD)model(U2720Q)cmds(01 02 03 07 0C)vcp(02 04 10 12 14(05 08) 60(0F 11 1B) 62 8D(01 02) D6(01 04 05))mccs_ver(2.1))"
PANEL = r"DISPLAY\CMN162B\4&80088B2&0&UID8388688_0"


class Forbidden:
    def __getattr__(self, name):
        raise AssertionError(f"a test tried to change this PC: {name}")


class Monitor:
    """A monitor behind the DDC/CI wire."""

    def __init__(self, name="DELL U2720Q", caps=CAPS, **codes):
        self.name, self.caps, self.f = name, caps, {0x10: [40, 100], 0x12: [75, 100], 0x60: [0x0F, 0], 0x62: [30, 100], 0x8D: [2, 0], 0xD6: [1, 0]}
        self.f.update({int(k[1:], 16): v for k, v in codes.items()})
        self.read, self.wrote, self.pending = set(), [], {}
        self.lag, self.signal, self.stuck, self.deaf, self.flaky, self.unplugged, self.deaf_away, self.refuse = 0, {0x0F, 0x11, 0x1B}, set(), False, 0, False, False, False

    def get(self, code):
        if self.deaf or code not in self.f or (self.deaf_away and self.f[0x60][0] != 0x0F):
            return None
        if self.flaky:
            self.flaky -= 1
            return None
        self.read.add(code)
        if code in self.pending:
            self.pending[code][1] -= 1
            if self.pending[code][1] < 0:
                self.f[code][0] = self.pending.pop(code)[0]
        return tuple(self.f[code])

    def set(self, code, value, breach):
        if self.refuse:
            return False
        self.wrote.append((code, value))
        if code not in self.read:
            breach.append(f"code {code:02X} was set without an answered read")
        listed = p.codes_in(self.caps).get(code) or []
        if listed and value not in listed or not listed and code in (0x10, 0x12, 0x62) and value > self.f[code][1]:
            breach.append(f"value {value} is not allowed for {code:02X}")
            return True
        if code in self.stuck or code == 0x60 and value not in self.signal:
            return True                                      # the wire said yes, the monitor did nothing: that is how it is in life
        self.pending[code] = [value, self.lag]
        if not self.lag:
            self.f[code][0] = self.pending.pop(code)[0]
        return True


class Dxva2:
    def __init__(self, pc):
        self.pc, self.open, self.n = pc, {}, 100

    def GetNumberOfPhysicalMonitorsFromHMONITOR(self, h, n):
        n._obj.value = len(self.pc.at(h))
        return 1

    def GetPhysicalMonitorsFromHMONITOR(self, h, n, a):
        if n != len(self.pc.at(h)):
            return 0
        for x, m in zip(a, self.pc.at(h)):
            self.n += 1
            x.handle, self.open[self.n] = self.n, m
        return 1

    def _m(self, h):
        if h not in self.open:
            self.pc.breach.append("a closed handle was used")
            return None
        return self.open[h]

    def DestroyPhysicalMonitor(self, h):
        if self._m(h) is not None:
            self.open.pop(h)
        return 1

    def GetVCPFeatureAndVCPFeatureReply(self, h, code, kind, cur, top):
        m = self._m(h)
        r = m.get(code) if m and not m.unplugged else None
        if r is None:
            return 0
        cur._obj.value, top._obj.value = r
        return 1

    def SetVCPFeature(self, h, code, value):
        m = self._m(h)
        return int(bool(m and not m.unplugged and m.set(code, value, self.pc.breach)))

    def GetCapabilitiesStringLength(self, h, n):
        m = self._m(h)
        n._obj.value = len(m.caps) + 1 if m and m.caps and not m.deaf else 0
        return int(bool(n._obj.value))

    def CapabilitiesRequestAndCapabilitiesReply(self, h, buf, n):
        m = self._m(h)
        if n < len(m.caps) + 1:
            return 0
        buf.value = m.caps.encode()
        return 1


class User32:
    """Two sockets at most: a built-in panel (target 1) and external monitors (targets 2, 3 …)."""

    def __init__(self, pc):
        self.pc, self.dpi = pc, 0

    def SetThreadDpiAwarenessContext(self, c):
        old, self.dpi = self.dpi, getattr(c, "value", c)
        return old or 77

    def EnumDisplayMonitors(self, dc, clip, cb, data):
        for h in self.pc.views():
            cb(h, None, None, 0)
        return 1

    def GetMonitorInfoW(self, h, ref):
        i = ref._obj
        if i.size != ctypes.sizeof(p._Info) or h not in self.pc.views():
            return 0
        x = (h - 1) * 1920
        i.all, i.work, i.flags, i.device = wt.RECT(x, 0, x + 1920, 1080), wt.RECT(x, 0, x + 1920, 1040), int(h == 1), f"\\\\.\\DISPLAY{h}"
        return 1

    def GetDisplayConfigBufferSizes(self, flags, n, m):
        if self.pc.remote:
            return 5
        n._obj.value, m._obj.value = len(self.pc.paths(flags)), 4
        return 0

    def QueryDisplayConfig(self, flags, n, a, m, b, topology):
        if flags not in (1, 2) or topology is not None:
            return 87
        ps = self.pc.paths(flags)
        if self.pc.grows:                                    # a monitor was plugged in between the two questions
            self.pc.grows -= 1
            return 122
        if n._obj.value < len(ps):
            return 122
        for x, (src, t, active) in zip(a, ps):
            x.s_lo, x.s_id, x.t_lo, x.t_id, x.available, x.flags = 9, src, 9, t, 1, int(active)
            x.tech = 0x80000000 if t == 1 else 5
        n._obj.value = len(ps)
        return 0

    def DisplayConfigGetDeviceInfo(self, ref):
        o = ref._obj
        if o.type == 1 and isinstance(o, p._Source) and o.size == ctypes.sizeof(p._Source):
            o.gdi = f"\\\\.\\DISPLAY{o.id}"
            return 0
        if o.type == 2 and isinstance(o, p._Target) and o.size == ctypes.sizeof(p._Target):
            o.tech = 0x80000000 if o.id == 1 else 5
            o.name = "" if o.id == 1 else self.pc.monitors[o.id].name
            o.path = r"\\?\DISPLAY#CMN162B#4&80088b2&0&UID8388688#{e6f07b5f}" if o.id == 1 else rf"\\?\DISPLAY#DEL40F4#5&1b2c&0&UID{o.id}#{{e6f07b5f}}"
            return 0
        return 87

    def SetDisplayConfig(self, n, a, m, b, flags):
        topo, do = flags & 0x1F, flags & 0xC0
        if (n, a, m, b) != (0, None, 0, None) or topo not in (1, 2, 4, 8) or do not in (0x40, 0x80) or flags & ~0xDF:
            self.pc.breach.append(f"SetDisplayConfig({flags:#x}) is not a valid combination")
            return 87
        if self.pc.remote:
            return 5
        if topo in self.pc.impossible:
            return 1610
        if do == 0x80:
            self.pc.applied.append(topo)
            if not self.pc.frozen:
                self.pc.topo = topo
        return 0

    # one window
    def GetForegroundWindow(self): return self.pc.window.get("h", 0)
    def GetAncestor(self, h, kind): return h
    def IsWindow(self, h): return int(h == self.pc.window.get("h"))
    def IsZoomed(self, h): return int(self.pc.window["max"])

    def GetWindowRect(self, h, r):
        w = self.pc.window
        x = (w["rect"][0] // 1920) * 1920
        r._obj.left, r._obj.top, r._obj.right, r._obj.bottom = (x - 8, -8, x + 1928, 1048) if w["max"] else w["rect"]
        return 1

    def GetClassNameW(self, h, buf, n):
        buf.value = self.pc.window["class"]
        return 1

    def MonitorFromWindow(self, h, how):
        r = self.pc.window["rect"]
        return max(1, min(len(self.pc.views()), (r[0] + r[2]) // 2 // 1920 + 1))

    def ShowWindowAsync(self, h, how):
        self.pc.window["max"] = how == 3
        return 1

    def SetWindowPos(self, h, after, x, y, w, hh, flags):
        if self.pc.window["max"]:
            self.pc.breach.append("a maximised window was moved")
        if flags & 0x3:
            self.pc.breach.append("the window would not move or not fit")
        if self.pc.window.get("admin"):
            return 0
        self.pc.window["rect"] = (x, y, x + w, y + hh)
        return 1


class Ole32:
    """IMMDeviceEnumerator → IMMDevice → IAudioEndpointVolume as real tables of functions. Every place that BUCS has no business in answers E_NOTIMPL and is written down."""

    def __init__(self, pc):
        self.pc, self.keep, self.inits = pc, [], 0
        P, D = ctypes.c_void_p, wt.DWORD

        def table(size, name, **slots):
            def nothing(i):
                def f(this):
                    pc.breach.append(f"{name}: call {i} is not one of ours")
                    return ctypes.c_long(0x80004001).value
                return CALL(ctypes.c_long, P)(f)
            fns = [slots[f"s{i}"] if f"s{i}" in slots else nothing(i) for i in range(size)]
            vt = (P * size)(*(ctypes.cast(f, P).value for f in fns))
            ob = (P * 1)(ctypes.addressof(vt))
            self.keep += [fns, vt, ob]
            return ctypes.addressof(ob)

        def release(this):
            pc.refs -= 1
            return 0

        def give(out, what):
            ctypes.cast(out, ctypes.POINTER(P))[0] = what
            pc.refs += 1
            return 0

        def default(this, flow, role, out):
            return ctypes.c_long(0x80070490).value if pc.no_speaker else give(out, self.device) if flow == 0 else 1

        def activate(this, iid, ctx, params, out):
            ok = ctypes.string_at(iid, 16) == p.uuid.UUID(p.IID_VOLUME).bytes_le and not params
            return give(out, self.level) if ok else ctypes.c_long(0x80004002).value

        def setlevel(this, v, ctx):
            if not 0.0 <= v <= 1.0:
                return ctypes.c_long(0x80070057).value
            pc.sound_orders += 1
            if not pc.sound_stuck:
                pc.sound = round(v * pc.steps) / pc.steps if pc.steps else v
            return 0

        def getlevel(this, out):
            ctypes.cast(out, ctypes.POINTER(ctypes.c_float))[0] = pc.sound
            return 0

        def setmute(this, on, ctx):
            same, pc.muted = pc.muted == bool(on), bool(on)
            return int(same)

        def getmute(this, out):
            ctypes.cast(out, ctypes.POINTER(wt.BOOL))[0] = int(pc.muted)
            return 0
        L, rel = ctypes.c_long, CALL(ctypes.c_long, P)(release)
        self.enum = table(8, "enumerator", s2=rel, s4=CALL(L, P, D, D, P)(default))
        self.device = table(7, "device", s2=rel, s3=CALL(L, P, P, D, P, P)(activate))
        self.level = table(21, "volume", s2=rel, s7=CALL(L, P, ctypes.c_float, P)(setlevel), s9=CALL(L, P, P)(getlevel), s14=CALL(L, P, wt.BOOL, P)(setmute), s15=CALL(L, P, P)(getmute))

    def CoInitializeEx(self, r, how):
        self.inits += 1
        return ctypes.c_long(self.pc.com).value

    def CoUninitialize(self):
        self.inits -= 1

    def CoCreateInstance(self, cls, outer, ctx, iid, out):
        if bytes(cls._obj) != p.uuid.UUID(p.CLSID_ENUM).bytes_le or bytes(iid._obj) != p.uuid.UUID(p.IID_ENUM).bytes_le:
            return ctypes.c_long(0x80040154).value
        out._obj.value = self.enum
        self.pc.refs += 1
        return 0


class PC:
    """An emulated Windows PC."""

    def __init__(self, *monitors, panel=True, topo=4):
        self.monitors, self.has_panel, self.topo = {i: m for i, m in enumerate(monitors, 2)}, panel, topo
        self.breach, self.applied, self.impossible = [], [], set()
        self.remote = self.frozen = self.no_speaker = self.sound_stuck = self.muted = False
        self.grows = self.com = self.refs = self.sound_orders = self.steps = 0
        self.sound, self.panel_at, self.panel_levels, self.panel_wmi, self.panel_stuck, self.ran = 0.14, 80, list(range(101)), True, False, []
        self.wall = Monitor("the built-in panel, which has no DDC/CI")
        self.wall.deaf = True
        self.window = {"h": 501, "rect": (100, 100, 900, 700), "max": False, "class": "Notepad"}
        self.dx, self.user, self.ole = Dxva2(self), User32(self), Ole32(self)

    def targets(self):
        return ([1] if self.has_panel else []) + [i for i, m in self.monitors.items() if not m.unplugged]

    def paths(self, flags):
        t = self.targets()
        if self.topo == 1:
            on = [(1, t[0])]
        elif self.topo == 8:
            on = [(1, t[-1])]
        elif self.topo == 2:
            on = [(1, x) for x in t]
        else:
            on = [(i, x) for i, x in enumerate(t, 1)]
        return [(s, x, True) for s, x in on] + ([(9, x, False) for x in t] if flags == 1 else [])

    def views(self):
        return sorted({s for s, _, on in self.paths(2) if on})

    def at(self, h):
        return [self.monitors.get(t) or self.wall for s, t, on in self.paths(2) if s == h and (t in self.monitors or self.topo == 2)] if h in self.views() else []

    def run(self, args, env=None, seconds=0):
        """The one program Windows needs: PowerShell, with one of the two known texts and nothing else."""
        self.ran.append(args)
        assert args[0].lower().endswith("powershell.exe") and args[1:4] == ["-NoProfile", "-NonInteractive", "-Command"], args
        if not self.panel_wmi:
            return 1, ""
        if args[4] == p.PS_READ:
            one = {"InstanceName": PANEL.replace("80088B2", "80088b2"), "CurrentBrightness": self.panel_at, "Level": self.panel_levels}
            return 0, json.dumps(one)                        # PowerShell gives one thing as an object, not as a list
        n = re.search(r"\[byte\](\d+)\}", args[4])
        assert n and args[4] == p.PS_SET.format(int(n[1])) and int(n[1]) <= 100, args
        if (env or {}).get("BUCS_PANEL", "").upper() != PANEL.upper():
            return 3, ""
        if not self.panel_stuck:
            self.panel_at = min(self.panel_levels, key=lambda x: abs(x - int(n[1])))
        return 0, f"{self.panel_at}\r\n"


class Base(unittest.TestCase):
    def boot(self, *monitors, **kw) -> PC:
        pc = PC(*monitors, **kw)
        for name, v in {"_dlls": {"dxva2": pc.dx, "user32": pc.user, "ole32": pc.ole}, "_run": pc.run, "EYES": p.WinEyes(), "HANDS": p.WinHands(), "_sleep": lambda s: None,
                        "KNOWN": {}, "TRIALS": {}, "NOTES": {}, "KEEP_S": 30.0}.items():
            m = mock.patch.object(p, name, v)
            m.start()
            self.addCleanup(m.stop)
        m = mock.patch.object(ctypes, "WINFUNCTYPE", CALL, create=True)
        m.start()
        self.addCleanup(m.stop)
        self.pc = pc
        self.addCleanup(self.check, pc)
        self.addCleanup(p.close)
        return pc

    def check(self, pc):
        self.assertEqual(pc.breach, [])
        self.assertEqual(pc.dx.open, {}, "a monitor handle was left open")
        self.assertEqual((pc.refs, pc.ole.inits if pc.com != p.CHANGED_MODE - (1 << 32) else 0), (0, 0), "COM was not tidied up")
        self.assertFalse([t for t in threading.enumerate() if isinstance(t, threading.Timer) and not t.finished.is_set()])

    def screen(self, name="DELL U2720Q"):
        return next(s for s in p.screens() if s["name"] == name)

    def ctl(self, s, key):
        return next((c for c in s["controls"] if c["key"] == key), None)

    def plain(self, r):
        t = r.get("error") or r.get("say") or ""
        self.assertNotRegex(t, r"Error|Exception|Traceback|None|0x|\u2014|\(s\)|errno")
        return t


class Listing(Base):
    def test_two_screens_with_what_each_can_do(self):
        self.boot(Monitor())
        a, b = p.screens()
        self.assertEqual((a["name"], a["builtin"], a["primary"], a["left"], a["width"]), ("Built-in screen", True, True, 0, 1920))
        self.assertEqual([(c["key"], c["value"]) for c in a["controls"]], [("brightness", 80)])
        self.assertEqual((b["name"], b["builtin"], b["primary"], b["left"], b["height"]), ("DELL U2720Q", False, False, 1920, 1080))
        self.assertEqual({c["key"]: c["value"] for c in b["controls"]}, {"brightness": 40, "contrast": 75, "speaker": 30, "speaker_mute": False, "input": 15, "power": True})
        self.assertEqual(self.ctl(b, "input")["options"], [[15, "DisplayPort 1"], [17, "HDMI 1"], [27, "USB-C"]])
        self.assertEqual([k["key"] for k in b["controls"] if k.get("ask")], ["input", "power"])
        for c in a["controls"] + b["controls"]:
            self.assertIn(c["type"], devdrive.TYPES)
        self.assertEqual(self.pc.monitors[2].wrote, [])      # looking changes nothing

    def test_id_stays_and_tells_nothing(self):
        self.boot(Monitor(), Monitor())
        a = [s["id"] for s in p.screens()]
        self.assertEqual(a, [s["id"] for s in p.screens()])
        self.assertEqual(len(set(a)), 3)
        self.assertTrue(all(re.fullmatch(r"scr-[0-9a-f]{12}", x) for x in a))
        self.assertEqual([s["name"] for s in p.screens()], ["Built-in screen", "DELL U2720Q", "DELL U2720Q (2)"])

    def test_only_what_answered_gets_a_button(self):
        m = Monitor(caps="", x60=[17, 0])
        for c in (0x12, 0x62, 0x8D, 0xD6):
            m.f.pop(c)
        self.boot(m)
        self.assertEqual([c["key"] for c in self.screen()["controls"]], ["brightness"])          # the input answers, but nobody said which inputs there are
        self.assertFalse(p.order(self.screen()["id"], "input", 18)["ok"])
        self.assertFalse(p.order(self.screen()["id"], "power", False)["ok"])
        self.assertEqual(m.wrote, [])

    def test_a_speaker_the_monitor_does_not_list_is_not_offered(self):
        self.boot(Monitor(caps="(vcp(02 10 12 60(0F 11) D6(01 05)))"))
        s = self.screen()
        self.assertEqual([c["key"] for c in s["controls"]], ["brightness", "contrast", "input", "power"])
        self.assertIn("own button", self.ctl(s, "power")["ask"])
        self.assertFalse(p.order(s["id"], "speaker", 10)["ok"])
        self.assertTrue(p.order(s["id"], "power", False)["ok"])
        self.assertEqual(self.pc.monitors[2].wrote, [(0xD6, 5)])

    def test_silent_monitor_says_why(self):
        self.boot(Monitor(), topo=4).monitors[2].deaf = True
        s = self.screen()
        self.assertEqual(s["controls"], [])
        self.assertIn("DDC/CI", s["note"])
        self.assertIn("DDC/CI", p.order(s["id"], "brightness", 10)["error"] + s["note"])

    def test_noise_on_the_cable_is_no_answer(self):
        self.boot(Monitor(x10=[60000, 100], x12=[5, 0], xD6=[0xFF00, 0], x8D=[0, 0], x60=[0, 0], x62=[1, 0]))
        self.assertEqual(self.screen()["controls"], [])

    def test_one_lost_answer_does_not_cost_a_button(self):
        self.boot(Monitor()).monitors[2].flaky = 2
        self.assertEqual(len(self.screen()["controls"]), 6)

    def test_same_picture_twice(self):
        pc = self.boot(Monitor(), topo=2)
        a, b = p.screens()
        self.assertEqual(a["left"], b["left"])
        self.assertTrue(self.ctl(b, "brightness"))           # next to a built-in panel the one that answers is the monitor
        self.assertTrue(p.order(b["id"], "brightness", 55)["ok"])
        self.assertEqual(pc.monitors[2].f[0x10][0], 55)
        pc = self.boot(Monitor(), Monitor("LG"), topo=2)
        for s in p.screens()[1:]:
            self.assertEqual(s["controls"], [])
            self.assertIn("can't tell them apart", s["note"])
            self.assertFalse(p.order(s["id"], "brightness", 55)["ok"])
        self.assertEqual(pc.monitors[2].wrote + pc.monitors[3].wrote, [])

    def test_remote_session_and_a_changing_desktop(self):
        self.boot(Monitor()).remote = True
        self.assertEqual(len(p.screens()), 2)
        self.boot(Monitor()).grows = 1
        self.assertEqual(len(p.screens()), 2)

    def test_capabilities_text(self):
        self.assertEqual(p.codes_in("(vcp(10 12 60(0F1112)D6(01 04)))"), {0x10: [], 0x12: [], 0x60: [15, 17, 18], 0xD6: [1, 4]})
        self.assertEqual(p.codes_in("(prot(monitor)VCP (02 04 10 14(05(01 02) 08)) mccs_ver(2.1))"), {2: [], 4: [], 0x10: [], 0x14: [5, 8]})
        for junk in ("", None, "vcp(", "\x00\xff(((", "(vcp(10))", "vcp(zz yy" * 50):
            self.assertEqual(p.codes_in(junk), {})


class Orders(Base):
    def test_sliders_use_the_monitors_own_scale(self):
        self.boot(Monitor(x10=[10, 50], x62=[100, 255]))
        s = self.screen()
        self.assertEqual((self.ctl(s, "brightness")["value"], self.ctl(s, "speaker")["value"]), (20, 39))
        self.assertEqual(p.order(s["id"], "brightness", "70"), {"ok": True})
        self.assertTrue(p.order(s["id"], "speaker", 0)["ok"])
        self.assertTrue(p.order(s["id"], "speaker", 100)["ok"])
        self.assertTrue(p.order(s["id"], "speaker_mute", True)["ok"])
        self.assertEqual(self.pc.monitors[2].wrote, [(0x10, 35), (0x62, 1), (0x62, 254), (0x8D, 1)])          # never 0 (fixed level) and never 255

    def test_wrong_values_reach_no_monitor(self):
        self.boot(Monitor())
        s = self.screen()
        for k, v in (("brightness", 101), ("brightness", -1), ("brightness", None), ("brightness", "a lot"), ("brightness", True), ("brightness", float("nan")), ("brightness", float("inf")), ("input", 99), ("input", "x"),
                     ("power", "maybe"), ("speaker_mute", 7), ("colour", 1), ("keep", None), ("back", None)):
            r = p.order(s["id"], k, v)
            self.assertFalse(r["ok"], (k, v))
            self.assertTrue(self.plain(r))
        self.assertFalse(p.order("scr-000000000000", "brightness", 5)["ok"])
        self.assertEqual(self.pc.monitors[2].wrote, [])

    def test_slow_stuck_refusing_and_dying(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        m.lag = 2
        self.assertEqual(p.order(s["id"], "brightness", 60), {"ok": True})
        m.lag, m.stuck = 0, {0x10}
        r = p.order(s["id"], "brightness", 10)
        self.assertFalse(r["ok"])
        self.assertIn("60%", self.plain(r))
        m.refuse = True
        self.assertIn("did not take", self.plain(p.order(s["id"], "contrast", 10)))
        m.refuse, m.deaf = False, True
        self.assertIn("does not answer", self.plain(p.order(s["id"], "contrast", 10)))
        self.assertNotIn((0x12, 10), m.wrote)
        self.assertIsNone(self.ctl(self.screen(), "contrast")["value"])      # no invented value
        m.unplugged = True
        self.assertIn("not connected", self.plain(p.order(s["id"], "contrast", 10)))

    def test_no_confirmation_is_said(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        real = m.set
        m.set = lambda *a: (real(*a), setattr(m, "deaf", True))[0]
        r = p.order(s["id"], "brightness", 50)
        self.assertEqual((r["ok"], r["sure"]), (True, False))

    def test_power(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        self.assertEqual(p.order(s["id"], "power", False), {"ok": True})
        self.assertEqual(m.f[0xD6][0], 4)
        c = self.ctl(self.screen(), "power")
        self.assertEqual((c["value"], c.get("ask")), (False, None))          # switching on needs no question
        self.assertIn("already", p.order(s["id"], "power", "off")["say"])
        self.assertEqual(p.order(s["id"], "power", True), {"ok": True})
        p.order(s["id"], "power", False)
        m.deaf = True                                        # dark and deaf: the order to come back is sent, and BUCS does not claim that it worked
        r = p.order(s["id"], "power", True)
        self.assertEqual((r["ok"], r["sure"], m.wrote[-1]), (True, False, (0xD6, 1)))

    def test_built_in_panel(self):
        pc = self.boot(Monitor())
        a = p.screens()[0]
        self.assertEqual(p.order(a["id"], "brightness", 42), {"ok": True})
        self.assertEqual(pc.panel_at, 42)
        pc.panel_levels = [0, 25, 50, 75, 100]
        self.assertIn("50%", p.order(a["id"], "brightness", 42)["say"])
        self.assertFalse(p.order(a["id"], "power", False)["ok"])
        pc.panel_stuck = True
        self.assertIn("stayed", self.plain(p.order(a["id"], "brightness", 100)))
        pc.panel_wmi = False
        self.assertEqual(p.screens()[0]["controls"], [])
        self.assertIn("built-in", self.plain(p.order(a["id"], "brightness", 10)))

    def test_a_crash_inside_stays_inside(self):
        self.boot(Monitor())
        s = self.screen()
        with mock.patch.object(p.EYES, "scan", side_effect=OSError("[WinError 5] secret path")):
            self.assertNotIn("WinError", self.plain(p.order(s["id"], "brightness", 5)))


class Inputs(Base):
    def test_kept(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        r = p.order(s["id"], "input", 17)
        self.assertEqual((r["ok"], r["keep_s"], m.f[0x60][0]), (True, 30.0, 17))
        n = self.screen()
        self.assertEqual([c["key"] for c in n["controls"]][:2], ["keep", "back"])
        self.assertIn("KEEP", n["note"])
        self.assertTrue(p.order(s["id"], "keep")["ok"])
        self.assertEqual((p.TRIALS, m.f[0x60][0]), ({}, 17))
        self.assertIsNone(self.ctl(self.screen(), "keep"))
        self.assertFalse(p.order(s["id"], "keep")["ok"])

    def test_goes_back_by_itself(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        p.KEEP_S = 0.05
        self.assertTrue(p.order(s["id"], "input", "17")["ok"])
        end = time.monotonic() + 5
        while p.TRIALS and time.monotonic() < end:
            time.sleep(0.01)
        with p.LOCK:
            self.assertEqual((p.TRIALS, m.f[0x60][0], [v for c, v in m.wrote]), ({}, 15, [17, 15]))
        self.assertIn("Nobody pressed KEEP", self.screen()["note"])

    def test_back_at_once_and_a_second_choice_returns_to_the_first(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        p.order(s["id"], "input", 17)
        p.order(s["id"], "input", "USB-C")
        self.assertEqual(m.f[0x60][0], 27)
        self.assertEqual(len(p.TRIALS), 1)
        self.assertTrue(p.order(s["id"], "back")["ok"])
        self.assertEqual((m.f[0x60][0], p.TRIALS), (15, {}))
        p.order(s["id"], "input", 17)
        self.assertTrue(p.order(s["id"], "input", 15)["ok"])          # choosing the old one is the same as BACK
        self.assertEqual((m.f[0x60][0], p.TRIALS), (15, {}))

    def test_nothing_connected_there(self):
        m = self.boot(Monitor()).monitors[2]
        m.signal = {15, 27}
        r = p.order(self.screen()["id"], "input", 17)
        self.assertFalse(r["ok"])
        self.assertIn("HDMI 1", self.plain(r))
        self.assertEqual((p.TRIALS, m.wrote[-1]), ({}, (0x60, 15)))

    def test_deaf_on_the_other_input(self):
        m = self.boot(Monitor()).monitors[2]
        m.deaf_away = True
        s = self.screen()
        r = p.order(s["id"], "input", 17)
        self.assertEqual((r["ok"], r["sure"]), (True, False))
        self.assertEqual(self.ctl(self.screen(), "keep")["type"], "button")          # KEEP is still there
        r = p.order(s["id"], "back")
        self.assertTrue(r["ok"])
        self.assertEqual(m.f[0x60][0], 15)

    def test_gone_from_this_pc_while_it_shows_another(self):
        m = self.boot(Monitor()).monitors[2]
        s = self.screen()
        p.order(s["id"], "input", 17)
        m.unplugged = True                                   # a DisplayPort monitor lets go of the cable
        n = self.screen()
        self.assertEqual([c["key"] for c in n["controls"]], ["keep", "back"])
        r = p.order(s["id"], "back")
        self.assertFalse(r["ok"])
        self.assertIn("button on the screen", self.plain(r))
        self.assertEqual(p.TRIALS, {})

    def test_bucs_ends_before_the_answer(self):
        m = self.boot(Monitor()).monitors[2]
        p.order(self.screen()["id"], "input", 17)
        p.close()
        self.assertEqual((m.f[0x60][0], p.TRIALS), (15, {}))


class Sound(Base):
    def test_exact_volume(self):
        pc = self.boot()
        self.assertEqual(p.volume(), {"ok": True, "level": 14, "muted": False})
        for n in (0, 1, 37, 50, 99, 100):
            self.assertEqual(p.set_volume(n)["level"], n)
            self.assertAlmostEqual(pc.sound, n / 100, places=5)
        for bad in (-1, 101, "loud", None, True):
            self.assertFalse(p.set_volume(bad)["ok"])
        self.assertEqual(pc.sound_orders, 6)

    def test_mute(self):
        pc = self.boot()
        self.assertEqual(p.mute(True), {"ok": True, "level": 14, "muted": True})
        self.assertTrue(p.mute(True)["ok"])
        self.assertIn("switched off", p.set_volume(20)["say"])
        self.assertTrue(pc.muted)                            # a new volume does not make it loud by itself
        self.assertFalse(p.mute("off")["muted"])

    def test_steps_and_a_stuck_speaker(self):
        pc = self.boot()
        pc.steps = 16
        r = p.set_volume(40)
        self.assertEqual((r["ok"], r["level"]), (True, 38))
        self.assertIn("38%", r["say"])
        pc.sound_stuck = True
        r = p.set_volume(90)
        self.assertFalse(r["ok"])
        self.assertIn("38%", self.plain(r))

    def test_no_speaker_and_a_busy_thread(self):
        pc = self.boot()
        pc.no_speaker = True
        for r in (p.volume(), p.set_volume(5), p.mute(True)):
            self.assertFalse(r["ok"])
            self.assertIn("speaker", self.plain(r))
        pc.no_speaker, pc.com = False, p.CHANGED_MODE - (1 << 32)      # another part of BUCS uses this thread in the other COM mode
        self.assertTrue(p.volume()["ok"])
        self.assertGreater(pc.ole.inits, 0)                  # then the thread is not ours to close


class Desktop(Base):
    def test_layouts_are_checked(self):
        pc = self.boot(Monitor())
        self.assertEqual(p.layout(), {"ok": True, "mode": "extend", "connected": 2})
        for word, mode, n in (("duplicate", "clone", 2), ("this", "internal", 1), ("second", "external", 8), ("extend", "extend", 4)):
            r = p.layout(word)
            self.assertEqual((r["ok"], r["mode"], pc.applied[-1]), (True, mode, n))
        self.assertIn("already", p.layout("extend")["say"])
        self.assertEqual(len(pc.applied), 4)

    def test_layouts_that_do_not_work(self):
        pc = self.boot(Monitor())
        pc.impossible = {2}
        self.assertIn("picture size", self.plain(p.layout("clone")))
        pc.frozen = True
        r = p.layout("external")
        self.assertEqual((r["ok"], r["mode"]), (False, "extend"))
        self.assertIn("did not change", self.plain(r))
        self.assertFalse(p.layout("sideways")["ok"])
        n = len(pc.applied)
        pc.remote = True
        self.assertFalse(p.layout("clone")["ok"])
        self.assertEqual(len(pc.applied), n)
        self.boot()
        self.assertIn("Only one screen", self.plain(p.layout("extend")))

    def test_a_pc_without_a_built_in_screen(self):
        self.boot(Monitor(), Monitor("LG"), panel=False)
        r = p.layout("external")
        self.assertEqual((r["ok"], r["mode"]), (True, "one"))

    def test_window_to_the_other_screen_and_back(self):
        pc = self.boot(Monitor())
        a, b = p.screens()
        self.assertIn("DELL", p.windows_move(b["id"])["say"])
        x = pc.window["rect"]
        self.assertEqual((x[2] - x[0], x[3] - x[1], x[0] >= 1920), (800, 600, True))
        self.assertIn("already", p.windows_move(b["id"])["say"])
        self.assertTrue(p.windows_move("next")["ok"])
        self.assertEqual(pc.window["rect"], (100, 100, 900, 700))
        pc.window["max"] = True
        self.assertTrue(p.windows_move(b["id"])["ok"])
        self.assertTrue(pc.window["max"])
        pc.window.update(max=False, rect=(0, 0, 1920, 1080))          # a film over the whole screen
        self.assertTrue(p.windows_move(b["id"])["ok"])
        self.assertEqual(pc.window["rect"], (1920, 0, 3840, 1080))
        self.assertNotEqual(getattr(pc.user, "dpi"), -4 & 0xFFFFFFFFFFFFFFFF)          # the thread got its old setting back

    def test_windows_that_stay(self):
        pc = self.boot(Monitor())
        pc.window["admin"] = True
        self.assertIn("administrator", self.plain(p.windows_move()))
        pc.window["class"] = "Progman"
        self.assertIn("no window", self.plain(p.windows_move()))
        self.assertFalse(p.windows_move("scr-nothing")["ok"])
        pc.window = {}
        self.assertFalse(p.windows_move()["ok"])
        self.boot()
        self.assertIn("only one", self.plain(p.windows_move()))

    def test_fit(self):
        self.assertEqual(p._fit((0, 0, 1920, 1040), (0, 0, 1920, 1040), (1920, 0, 3200, 700)), (1920, 0, 3200, 700))
        self.assertEqual(p._fit((-500, 0, 300, 100), (0, 0, 1000, 1000), (1000, 0, 2000, 1000)), (1000, 0, 1800, 100))

    def test_devices_for_the_list(self):
        pc = self.boot(Monitor())
        d = p.devices()
        self.assertEqual([x["name"] for x in d], ["This PC", "Built-in screen", "DELL U2720Q"])
        self.assertEqual([c["key"] for c in d[0]["controls"]], ["volume", "mute", "layout", "window"])
        self.assertEqual([c["key"] for c in d[0]["controls"] if c.get("ask")], ["layout"])
        self.assertTrue(all({"id", "name", "detail", "controls"} <= set(x) and x["detail"] for x in d))
        json.dumps(d)
        self.assertEqual(p.order("pc-desk", "volume", 33)["level"], 33)
        self.assertTrue(p.order("pc-desk", "mute", True)["muted"])
        self.assertEqual(p.order("pc-desk", "layout", "clone")["mode"], "clone")
        p.order("pc-desk", "layout", "extend")
        self.assertTrue(p.order("pc-desk", "window", d[2]["id"])["ok"])
        self.assertFalse(p.order("pc-desk", "eject", 1)["ok"])
        pc.no_speaker = True
        self.assertNotIn("volume", [c["key"] for c in p.devices()[0]["controls"]])


# ── the tools on Linux and Mac ────────────────────────────────────
class Tools(unittest.TestCase):
    """Emulated programs. Each one refuses what the real one refuses."""

    def use(self, eyes, hands, run, have):
        for name, v in {"EYES": eyes, "HANDS": hands, "_run": run, "_tool": lambda n: f"/usr/bin/{n}" if n in have else None, "_sleep": lambda s: None, "KNOWN": {}, "TRIALS": {}, "NOTES": {}}.items():
            m = mock.patch.object(p, name, v)
            m.start()
            self.addCleanup(m.stop)

    def linux(self, have):
        m, breach, st = Monitor(), [], {"back": 50, "vol": 0.4, "mute": False}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        edid = bytearray(128)
        edid[:12], edid[54:72] = b"\x00\xff\xff\xff\xff\xff\xff\x00\x10\xac\xf4\x40", b"\x00\x00\x00\xfc\x00DELL U2720Q\n "
        edid[72:90] = b"\x00\x00\x00\xff\x00SERIAL12345\n "
        for n, status, modes, e in (("card1-eDP-1", "connected", "1920x1200\n", b""), ("card1-HDMI-A-2", "connected", "3840x2160\n1920x1080\n", bytes(edid)), ("card1-DP-1", "disconnected", "", b"")):
            d = Path(tmp.name) / n
            d.mkdir()
            for f, t in (("status", status), ("enabled", "enabled"), ("modes", modes)):
                (d / f).write_text(t + "\n", encoding="ascii")
            (d / "edid").write_bytes(e)
        (Path(tmp.name) / "version").write_text("drm")

        def run(args, env=None, seconds=0):
            t, a = args[0].rsplit("/", 1)[-1], args[1:]
            self.assertIn(t, have)
            if t == "xrandr":
                return 0, "Screen 0: minimum 320 x 200\neDP-1 connected primary 1920x1200+0+0 (normal) 344mm\nHDMI-2 connected 3840x2160+1920+0 (normal)\nDP-1 disconnected\n"
            if t == "ddcutil":
                if a[:1] == ["detect"]:
                    return 0, "Display 1\n   I2C bus:          /dev/i2c-2\n   DRM connector:    card1-HDMI-A-2\n   Monitor:          DEL:DELL U2720Q:SERIAL12345\n\nInvalid display\n   I2C bus:          /dev/i2c-7\n   DRM connector:    card1-eDP-1\n"
                if a[:2] != ["--bus", "2"]:
                    return 1, "Display not found\n"
                a = [x for x in a[2:] if x not in ("--terse", "--noverify")]
                if a[0] == "capabilities":
                    return 0, f"Unparsed capabilities string: {m.caps}\n"
                if a[0] == "getvcp":
                    out = []
                    for c in a[1:]:
                        r = m.get(int(c, 16))
                        out.append(f"VCP {c.upper()} " + ("ERR" if not r else f"C {r[0]} {r[1]}" if int(c, 16) in (0x10, 0x12, 0x62) else f"SNC x{r[0]:02x}" if c != "8d" else f"CNC x00 x02 x00 x{r[0]:02x}"))
                    return 0, "\n".join(out) + "\n"
                return (0, "") if a[0] == "setvcp" and len(a) == 3 and m.set(int(a[1], 16), int(a[2]), breach) else (1, "")
            if t == "brightnessctl":
                self.assertEqual(a[:2], ["-c", "backlight"])
                if a[2] == "set":
                    st["back"] = int(re.fullmatch(r"(\d+)%", a[3])[1])
                    return 0, ""
                return 0, f"intel_backlight,backlight,{st['back'] * 10},{st['back']}%,1000\n"
            if t == "wpctl":
                self.assertEqual(a[1], "@DEFAULT_AUDIO_SINK@")
                if a[0] == "set-volume":
                    st["vol"] = float(a[2])
                elif a[0] == "set-mute":
                    st["mute"] = {"1": True, "0": False}[a[2]]
                return 0, f"Volume: {st['vol']:.2f}{' [MUTED]' if st['mute'] else ''}\n" if a[0] == "get-volume" else ""
            self.assertEqual((t, a[1]), ("pactl", "@DEFAULT_SINK@"))
            if a[0] == "set-sink-volume":
                st["vol"] = int(a[2].rstrip("%")) / 100
            elif a[0] == "set-sink-mute":
                st["mute"] = a[2] == "1"
            return 0, {"get-sink-volume": f"Volume: front-left: 26214 /  {st['vol'] * 100:.0f}% / -23.88 dB,   front-right: 26214 /  {st['vol'] * 100:.0f}% / -23.88 dB\n", "get-sink-mute": f"Mute: {'yes' if st['mute'] else 'no'}\n"}.get(a[0], "")
        self.use(p.LinEyes(), p.LinHands(), run, have)
        for x in (mock.patch.object(p, "DRM", Path(tmp.name)), mock.patch.dict(p.os.environ, {"DISPLAY": ":0"})):
            x.start()
            self.addCleanup(x.stop)
        self.addCleanup(lambda: self.assertEqual(breach, []))
        self.addCleanup(p.close)
        return m, st

    def test_linux(self):
        m, st = self.linux({"xrandr", "ddcutil", "brightnessctl", "wpctl"})
        a, b = p.screens()
        self.assertEqual((a["name"], a["primary"], a["controls"][0]["value"]), ("Built-in screen", True, 50))
        self.assertEqual((b["name"], b["left"], b["width"]), ("DELL U2720Q", 1920, 3840))
        self.assertEqual({c["key"]: c["value"] for c in b["controls"]}, {"brightness": 40, "contrast": 75, "speaker": 30, "speaker_mute": False, "input": 15, "power": True})
        self.assertNotIn("SERIAL", json.dumps(p.screens()))
        self.assertTrue(p.order(a["id"], "brightness", 70)["ok"])
        self.assertTrue(p.order(b["id"], "brightness", 33)["ok"])
        self.assertTrue(p.order(b["id"], "speaker_mute", True)["ok"])
        self.assertEqual((st["back"], m.wrote), (70, [(0x10, 33), (0x8D, 1)]))
        self.assertTrue(p.order(b["id"], "input", 17)["ok"])
        self.assertTrue(p.order(b["id"], "back")["ok"])
        self.assertEqual((p.set_volume(65)["level"], p.mute(True)["muted"]), (65, True))
        self.assertIn("only on Windows", p.layout("extend")["error"])
        self.assertIn("only on Windows", p.windows_move()["error"])

    def test_linux_pactl_and_nothing(self):
        _, st = self.linux({"pactl"})
        self.assertEqual(p.set_volume(25), {"ok": True, "level": 25, "muted": False})
        self.assertTrue(p.mute(True)["muted"])
        a, b = p.screens()
        self.assertEqual((a["controls"], b["controls"], b["left"], b["width"]), ([], [], None, 3840))
        self.assertIn("brightnessctl", a["note"])
        self.assertIn("ddcutil", b["note"])
        self.linux(set())
        self.assertIn("wpctl", p.volume()["error"])
        self.assertEqual(p.devices()[0]["controls"], [])

    def mac(self, have):
        m, breach, st = Monitor(caps=""), [], {"back": 0.5, "vol": 40, "mute": False, "fixed": False}
        codes = {v: k for k, v in p.M1.items()}

        def run(args, env=None, seconds=0):
            t, a = args[0].rsplit("/", 1)[-1], args[1:]
            if t == "system_profiler":
                return 0, json.dumps({"SPDisplaysDataType": [{"spdisplays_ndrvs": [{"_name": "Color LCD", "_spdisplays_displayID": "1"}, {"_name": "DELL U2720Q", "_spdisplays_displayID": "a"}]}]})
            if t == "osascript":
                s = " ".join(a)
                if x := re.search(r"output volume (\d+)$", s):
                    st["vol"] = int(x[1])
                elif x := re.search(r"output muted (true|false)$", s):
                    st["mute"] = x[1] == "true"
                return 0, f"{'missing value' if st['fixed'] else st['vol']},{str(st['mute']).lower()}\n" if "get volume" in s else ""
            self.assertIn(t, have)
            if t == "brightness":
                if a == ["-l"]:
                    return 0, f"display 0: main, active, awake, online, built-in, ID 0x1\ndisplay 0: brightness {st['back']:f}\ndisplay 1: active, awake, online, external, ID 0xa\n"
                n = int(a[1], 0)                             # brightness.c sets every display whose number in the list OR whose ID is this one
                self.assertEqual((a[0], [i for i, d in enumerate((1, 10)) if n in (i, d)]), ("-d", [0]), "another screen would change too")
                st["back"] = float(a[2])
                return 0, ""
            if a[:2] != ["display", "id=10"] or a[3] not in codes:
                return 1, "The specified display does not exist.\n"
            c = codes[a[3]]
            if a[2] == "set":
                return (0, f"Writing {a[4]}\n") if m.set(c, int(a[4]), breach) else (1, "DDC communication failure\n")
            r = m.get(c)
            return (0, f"{r[0] if a[2] == 'get' else r[1]}\n") if r else (1, "DDC communication failure: no valid reply\n")

        class CG:
            def CGGetOnlineDisplayList(self, n, ids, count):
                ids[0], ids[1], count._obj.value = 1, 10, 2
                return 0
            def CGDisplayBounds(self, i): return p._CGRect(0, 0, 1440, 900) if i == 1 else p._CGRect(1440, 0, 2560, 1440)
            def CGDisplayIsBuiltin(self, i): return i == 1
            def CGDisplayIsMain(self, i): return i == 1
            def CGDisplayVendorNumber(self, i): return 1552 if i == 1 else 4268
            def CGDisplayModelNumber(self, i): return i
            def CGDisplayMirrorsDisplay(self, i): return 0
        eyes = p.MacEyes()
        eyes._cg = lambda: CG()
        self.use(eyes, p.MacHands(), run, have)
        self.addCleanup(lambda: self.assertEqual(breach, []))
        return m, st

    def test_mac(self):
        m, st = self.mac({"m1ddc", "brightness"})
        a, b = p.screens()
        self.assertEqual((a["name"], a["controls"][0]["value"], b["name"], b["left"]), ("Built-in screen", 50, "DELL U2720Q", 1440))
        self.assertEqual([c["key"] for c in b["controls"]], ["brightness", "contrast", "speaker", "speaker_mute", "power"])          # m1ddc can't list the inputs, so there is no choice of inputs
        self.assertTrue(p.order(a["id"], "brightness", 80)["ok"])
        self.assertTrue(p.order(b["id"], "contrast", 60)["ok"])
        self.assertEqual((st["back"], m.wrote), (0.8, [(0x12, 60)]))
        self.assertEqual((p.set_volume(12)["level"], p.mute(True)["muted"]), (12, True))
        st["fixed"] = True
        self.assertIn("no volume", p.volume()["error"])

    def test_mac_without_tools(self):
        self.mac(set())
        a, b = p.screens()
        self.assertEqual((a["controls"], b["controls"]), ([], []))
        self.assertIn("brew install brightness", a["note"])
        self.assertIn("m1ddc", b["note"])


class Shapes(unittest.TestCase):
    def test_texts_for_the_page(self):
        k = p.KIND["pc"]
        self.assertTrue({"label", "control", "note", "fields", "icon", "pair"} <= set(k))
        text = json.dumps([p.KIND, p.LAYOUTS]) + Path(p.__file__).read_text(encoding="utf-8")
        self.assertNotIn("\u2014", text)

    @unittest.skipUnless(sys.platform == "win32", "sizes of Windows structures")
    def test_sizes_as_windows_wants_them(self):
        self.assertEqual([ctypes.sizeof(x) for x in (p._Info, p._Path, p._Mode, p._Source, p._Target)], [104, 72, 64, 84, 420])

    def test_the_fixed_texts_for_powershell(self):
        self.assertIn("[byte]42}", p.PS_SET.format(42))
        with self.assertRaises(ValueError):
            p.PS_SET.format("42; calc")


@unittest.skipUnless(sys.platform == "win32", "the real reading is tried on Windows")
class RealPcReadsOnly(unittest.TestCase):
    """The real libraries, reading only. Every setter is taken away first."""

    def test_reads(self):
        with contextlib.ExitStack() as x:
            for name, v in {"HANDS": Forbidden(), "KNOWN": {}, "TRIALS": {}, "NOTES": {}}.items():
                x.enter_context(mock.patch.object(p, name, v))
            raws = p.EYES.scan()
            if not raws:
                self.skipTest("this PC has no display")
            for r in raws:
                self.assertRegex(r["id"], r"^scr-[0-9a-f]{12}$")
                self.assertGreater(r["width"], 0)
            self.assertEqual([r["id"] for r in raws], [r["id"] for r in p.EYES.scan()])
            v = p.volume()
            self.assertTrue(v["ok"] and 0 <= v["level"] <= 100 or v["error"])
            l = p.layout()
            self.assertIn(l.get("mode"), {"internal", "external", "clone", "extend", "one", "mixed", None})


if __name__ == "__main__":
    unittest.main()
