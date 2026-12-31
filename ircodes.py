"""INFRARED CODES (v11): what a remote control really sends, as numbers.

One form for every box: {"hz": carrier, "us": [mark, space, mark, …]} in microseconds, starting with light on. A code is kept as short as it can be:
  {"p": "nec", "a": address, "c": command}     a button of a known protocol, made fresh each time (clean edges, right toggle bit)
  {"hz", "us"}                                 learned from the owner's own remote, kept as it came
Air conditioners send the whole state each time (mode, temperature, fan), so BUCS builds the whole state: FAMILIES. A maker that is not in the list is not
guessed: its remote is learned, one press for each state.

Where the numbers come from: the button tables, the timings and the layouts of the air conditioner states are taken from infrared-protocols
(https://github.com/home-assistant-libs/infrared-protocols, MIT, NOTICE below) and written anew for BUCS; the Pronto form from https://www.remotecentral.com/features/irdisp2.htm.
No code of an LGPL or GPL project is used."""

from __future__ import annotations

import base64
import re

NOTICE = """infrared-protocols (https://github.com/home-assistant-libs/infrared-protocols)
MIT License. Copyright (c) 2026 Home Assistant Team

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the
Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A
PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""

LONGEST = 2400              # numbers in one code; the longest air conditioner state here has 592
QUIET = 100_000             # the pause behind a code, so that the next one is not taken for a part of it


# ── building ──
def _pairs(bits, mark: int, zero: int, one: int) -> list[int]:
    return [x for b in bits for x in (mark, one if b else zero)]


def _lsb(data) -> list[int]:
    return [b >> i & 1 for b in data for i in range(8)]


def _msb(value: int, width: int) -> list[int]:
    return [value >> i & 1 for i in range(width - 1, -1, -1)]


def _half(bits: list[tuple[int, int]], unit: int, one_first: bool) -> list[int]:
    """Manchester: each bit is light then dark or dark then light; equal neighbours melt together. bits = (value, width in half bits)."""
    out: list[int] = []
    for v, w in bits:
        for on in ((v, 1 - v) if one_first else (1 - v, v)):
            if not out and not on:
                continue                                     # the dark before the first light
            if len(out) % 2 == (1 if on else 0):
                out[-1] += unit * w
            else:
                out.append(unit * w)
    return out[:-1] if len(out) % 2 == 0 else out


def _again(frame: list[int], period: int, times: int) -> list[int]:
    out = list(frame)
    for _ in range(times - 1):
        out += [max(5000, period - sum(frame)), *frame]
    return out


def nec(a: int, c: int, head: int = 9000, both: bool = False) -> list[int]:
    lo, hi = a & 255, a >> 8 if a > 255 else (a if both else ~a & 255)
    return [head, 4500, *_pairs(_lsb([lo, hi, c, ~c & 255]), 562, 562, 1687), 562]


def button(p: str, a: int, c: int, toggle: int = 0) -> tuple[int, list[int]]:
    """A button of a known protocol → (carrier, times)."""
    if p == "nec":
        return 38000, nec(a, c)
    if p == "samsung":
        return 38000, _again(nec(a, c, 4500, True), 108000, 2)
    if p.startswith("sony"):                                 # SIRC: the bit is in the light, not in the pause; a set reacts from the second frame on
        n = int(p[4:]) - 7
        bits = [c >> i & 1 for i in range(7)] + [a >> i & 1 for i in range(n)]
        return 40000, _again([2400] + [x for b in bits for x in (600, 1200 if b else 600)], 45000, 3)
    if p == "rc5":
        return 36000, _half([(b, 1) for b in [1, 0 if c & 64 else 1, toggle, *_msb(a, 5), *_msb(c & 63, 6)]], 889, False)
    if p == "rc6":
        f = _half([(1, 1), (0, 1), (0, 1), (0, 1), (toggle, 2), *((b, 1) for b in _msb(a, 8) + _msb(c, 8))], 444, True)
        return 36000, [2664, 888, *f]
    raise ValueError(f"unknown protocol {p}")


PROTOCOLS = {"nec": (0xFFFF, 0xFF), "samsung": (0xFFFF, 0xFF), "sony12": (31, 127), "sony15": (255, 127), "sony20": (8191, 127), "rc5": (31, 127), "rc6": (255, 255)}


def times(code: dict, toggle: int = 0) -> tuple[int, list[int]]:
    """Any stored code → (carrier, times)."""
    if code.get("p"):
        return button(code["p"], int(code["a"]), int(code["c"]), toggle)
    return int(code.get("hz") or 38000), [int(x) for x in code["us"]]


# ── reading ──
def _near(x: float, want: float, part: float = 0.28, least: float = 230) -> bool:
    return abs(x - want) <= max(want * part, least)


def _bits_from(us: list[int], at: int, n: int, mark: int, zero: int, one: int) -> list[int] | None:
    out = []
    for i in range(at, at + 2 * n, 2):
        if i >= len(us) or not _near(us[i], mark, 0.6):
            return None
        gap = us[i + 1] if i + 1 < len(us) else zero
        if _near(gap, one):
            out.append(1)
        elif _near(gap, zero):
            out.append(0)
        else:
            return None
    return out


def _bytes(bits: list[int]) -> bytes:
    return bytes(sum(bits[i + j] << j for j in range(8)) for i in range(0, len(bits) - 7, 8))


def _levels(us: list[int], unit: int) -> list[int] | None:
    out: list[int] = []
    for i, x in enumerate(us):
        n = round(x / unit)
        if i and i % 2 and x > 5 * unit:
            break
        if not 1 <= n <= 4 or abs(x - n * unit) > 0.45 * unit:
            return None
        out += [1 - i % 2] * n
    return out


def read(us: list[int]) -> dict | None:
    """Which button of which protocol is this? None when it is none of the known ones: then the learned times themselves are kept."""
    if len(us) < 11:
        return None
    for p, head in (("nec", 9000), ("samsung", 4500)):
        if _near(us[0], head, 0.2) and _near(us[1], 4500, 0.2) and len(us) >= 67:
            b = _bits_from(us, 2, 32, 562, 562, 1687)
            if b:
                lo, hi, c, inv = _bytes(b)
                if c ^ inv == 255 and (len(us) == 67 or us[67] > 5000):
                    return {"p": p, "a": lo if hi == (lo if p == "samsung" else lo ^ 255) else lo | hi << 8, "c": c}
    if _near(us[0], 2400, 0.2) and _near(us[1], 600):
        end = next((i for i in range(1, len(us), 2) if us[i] > 5000), len(us))
        n = (end - 1) // 2
        if n in (12, 15, 20) and all(_near(us[i], 600) for i in range(1, end, 2)) and all(_near(us[i], 600, 0.35) or _near(us[i], 1200, 0.25) for i in range(2, end, 2)):
            v = sum((us[2 + 2 * i] > 900) << i for i in range(n))
            return {"p": f"sony{n}", "a": v >> 7, "c": v & 127}
    if _near(us[0], 2664, 0.15) and _near(us[1], 888, 0.25):
        lv = _levels(us[2:], 444)
        if lv and len(lv) in (43, 44):
            lv = (lv + [0])[:44]
            if lv[8:12] in ([0, 0, 1, 1], [1, 1, 0, 0]):
                cells = [lv[i:i + 2] for i in (*range(0, 8, 2), *range(12, 44, 2))]
                if all(sum(c) == 1 for c in cells):
                    b = [c[0] for c in cells]
                    if b[:4] == [1, 0, 0, 0]:
                        v = sum(x << (15 - i) for i, x in enumerate(b[4:]))
                        return {"p": "rc6", "a": v >> 8, "c": v & 255}
    if us[0] < 2200:
        lv = _levels(us, 889)
        if lv:
            lv = [0] + lv                                    # the first half of the first bit is dark
            lv += [0] * (28 - len(lv))
            cells = [lv[i:i + 2] for i in range(0, 28, 2)]
            if len(lv) == 28 and all(sum(c) == 1 for c in cells):
                b = [c[1] for c in cells]
                v = sum(x << (10 - i) for i, x in enumerate(b[3:]))
                return {"p": "rc5", "a": v >> 6, "c": v & 63 | (0 if b[1] else 64)}
    return None


def learned(us: list[int], hz: int = 38000) -> dict:
    """What came from a remote → the code to keep. A known button is kept as its number, everything else as its times. Refuses what is no code."""
    us = [int(x) for x in us if int(x) > 0][:LONGEST]
    if len(us) % 2 == 0:
        us = us[:-1]
    while len(us) > 2 and us[-2] > QUIET * 0.9:              # a stray flicker after the pause
        us = us[:-2]
    if len(us) < 11 or max(us[::2]) > 40000 or min(us) < 20:
        raise ValueError("That was only a flicker, not a whole code. Hold the remote close to the box and press the button once, for half a second.")
    code = read(us)
    if code:
        return {**code, "learned": True}
    first = next((i for i in range(1, len(us), 2) if us[i] > 60000), len(us))      # the button was held: the first press is enough
    return {"hz": hz, "us": us[:first] if first >= 11 else us, "learned": True}


def words(code: dict) -> str:
    """The code in a few words, for the page."""
    if code.get("p"):
        n = {"nec": "NEC", "samsung": "Samsung", "rc5": "RC-5", "rc6": "RC-6"}.get(code["p"], "Sony")
        return f"{n} {code['a']:X}·{code['c']:02X}"
    if code.get("us"):
        return f"own signal, {len(code['us'])} parts"
    return "kept in the box"


# ── the forms other programs use ──
TICK = 32.84                # one step of a Broadlink packet, https://github.com/mjg59/python-broadlink/blob/master/broadlink/remote.py (MIT)


def to_broadlink(us: list[int], repeat: int = 0) -> bytes:
    out = bytearray()
    for x in [*us, *([QUIET] if len(us) % 2 else [])]:
        big, small = divmod(max(1, round(x / TICK)), 256)
        out += bytes([0, big, small]) if big else bytes([small])
    return bytes([0x26, repeat & 255]) + len(out).to_bytes(2, "little") + bytes(out)


def from_broadlink(data: bytes) -> list[int]:
    if len(data) < 6 or data[0] != 0x26:
        raise ValueError("That is a radio code, not infrared." if data[:1] in (b"\xb2", b"\xd7") else "BUCS can't read this code.")
    i, end, out = 4, min(len(data), 4 + int.from_bytes(data[2:4], "little")), []
    while i < end:
        n = data[i]
        i += 1
        if n == 0:
            if i + 2 > end:
                break
            n, i = data[i] << 8 | data[i + 1], i + 2
        out.append(round(n * TICK))
    return out


def to_tasmota(us: list[int], hz: int) -> str:
    """The short form of IRsend: a time that came before is written as its letter, https://tasmota.github.io/docs/IRSend-RAW-Encoding/"""
    seen: dict[int, str] = {}
    out = [f"{hz},"]
    for i, x in enumerate(us):
        x = max(5, round(x / 5) * 5)
        if x in seen:
            out.append(seen[x].lower() if i % 2 else seen[x])
        else:
            if len(seen) < 26:
                seen[x] = chr(65 + len(seen))
            out.append(("-" if i % 2 else "+") + str(x))
    return "".join(out)


def from_tasmota(raw) -> list[int]:
    if isinstance(raw, list):
        return [abs(int(x)) for x in raw]
    seen, out = [], []
    for sign, num, letter in re.findall(r"([+-])(\d+)|([A-Za-z])", str(raw)):
        if num:
            out.append(int(num))
            if len(seen) < 26 and int(num) not in seen:
                seen.append(int(num))
        else:
            k = ord(letter.upper()) - 65
            if k >= len(seen):
                raise ValueError("BUCS can't read this code.")
            out.append(seen[k])
    return out


def pasted(text: str) -> dict:
    """A code somebody has as text: Pronto hex, a Broadlink packet in base64 (with or without b64:), or a list of microseconds."""
    s = " ".join(str(text or "").split())[:12000]
    if re.fullmatch(r"(?:[0-9A-Fa-f]{4} ){5,}[0-9A-Fa-f]{4}", s):
        w = [int(x, 16) for x in s.split()]
        if w[0] != 0 or not w[1]:
            raise ValueError("BUCS reads only learned Pronto codes, the ones that start with 0000.")
        step, n = w[1] * 0.241246, 2 * (w[2] or w[3])
        us = [round(x * step) for x in w[4:4 + n]]
        if len(us) < n:
            raise ValueError("The end of this Pronto code is missing.")
        return {**learned(us, round(1e6 / step))}
    if re.fullmatch(r"(?:b64:)?[A-Za-z0-9+/]{12,}={0,2}", s) and not s.isdigit():
        try:
            raw = base64.b64decode(s.removeprefix("b64:"), validate=True)
        except ValueError:
            raise ValueError("BUCS can't read this code.") from None
        return learned(from_broadlink(raw))
    nums = re.findall(r"\d+", s)
    if len(nums) >= 11 and re.fullmatch(r"[\d\s,;+\-\[\]]+", s):
        return learned([int(x[:7]) for x in nums])
    raise ValueError("BUCS can't read this code. It takes Pronto hex, a Broadlink code (b64) or a list of microseconds.")


# ── televisions ──  label: command; one table per maker, all by infrared-protocols (MIT)
_N = {f"NUM {i}": i for i in range(10)}
BRANDS: dict[str, dict] = {
    "samsung": {"name": "Samsung", "p": "samsung", "a": 0x07, "keys": {
        "POWER": 0x02, "ON": 0x99, "OFF": 0x98, "SOURCE": 0x01, "VOLUME UP": 0x07, "VOLUME DOWN": 0x0B, "MUTE": 0x0F, "CHANNEL UP": 0x12, "CHANNEL DOWN": 0x10, "UP": 0x60, "DOWN": 0x61, "LEFT": 0x65,
        "RIGHT": 0x62, "OK": 0x68, "BACK": 0x58, "HOME": 0x79, "MENU": 0x1A, "PLAY": 0x47, "PAUSE": 0x4A, "HDMI 1": 0xE9, "HDMI 2": 0xBE,
        **dict(zip(_N, (0x11, 0x04, 0x05, 0x06, 0x08, 0x09, 0x0A, 0x0C, 0x0D, 0x0E)))}},
    "lg": {"name": "LG", "p": "nec", "a": 0xFB04, "keys": {
        "POWER": 0x08, "ON": 0xC4, "OFF": 0xC5, "SOURCE": 0x0B, "VOLUME UP": 0x02, "VOLUME DOWN": 0x03, "MUTE": 0x09, "CHANNEL UP": 0x00, "CHANNEL DOWN": 0x01, "UP": 0x40, "DOWN": 0x41, "LEFT": 0x07,
        "RIGHT": 0x06, "OK": 0x44, "BACK": 0x28, "HOME": 0x7C, "MENU": 0x43, "PLAY": 0xB0, "PAUSE": 0xBA, "HDMI 1": 0xCE, "HDMI 2": 0xCC, **{k: 0x10 + v for k, v in _N.items()}}},
    "sony": {"name": "Sony", "p": "sony12", "a": 0x01, "keys": {
        "POWER": 0x15, "SOURCE": 0x25, "VOLUME UP": 0x12, "VOLUME DOWN": 0x13, "MUTE": 0x14, "CHANNEL UP": 0x10, "CHANNEL DOWN": 0x11, "UP": 0x74, "DOWN": 0x75, "LEFT": 0x34, "RIGHT": 0x33, "OK": 0x65,
        "HOME": 0x60, "BACK": 0x16, **{k: (v + 9) % 10 for k, v in _N.items()}}},
    "philips": {"name": "Philips", "p": "rc6", "a": 0x00, "keys": {
        "POWER": 0x0C, "SOURCE": 0x38, "VOLUME UP": 0x10, "VOLUME DOWN": 0x11, "MUTE": 0x0D, "CHANNEL UP": 0x20, "CHANNEL DOWN": 0x21, "UP": 0x58, "DOWN": 0x59, "LEFT": 0x5A, "RIGHT": 0x5B, "OK": 0x5C,
        "BACK": 0x0A, "HOME": 0x54, "MENU": 0xBF, "PLAY": 0x2C, "PAUSE": 0x30, **_N}},
    "croma": {"name": "Croma", "p": "nec", "a": 0xBF40, "keys": {
        "POWER": 0x12, "SOURCE": 0x14, "VOLUME UP": 0x1A, "VOLUME DOWN": 0x1E, "MUTE": 0x10, "CHANNEL UP": 0x1B, "CHANNEL DOWN": 0x1F, "UP": 0x19, "DOWN": 0x1D, "LEFT": 0x46, "RIGHT": 0x47, "OK": 0x0A,
        "BACK": 0x40, "HOME": 0x51, "MENU": 0x5B, "PLAY": 0x57, "PAUSE": 0x48}},
}


def table(brand: str) -> list[dict]:
    """The buttons of a television of this maker: [{"label", "code"}]."""
    b = BRANDS[brand]
    return [{"label": k, "code": {"p": b["p"], "a": b["a"], "c": c}} for k, c in b["keys"].items()]


# ── air conditioners: the whole state each time ──
COOLEST, WARMEST = 17, 30   # every family below takes these; a few remotes go lower
FANS = ("auto", "low", "medium", "high")
MODES = {"cool": "Cool", "dry": "Dry", "fan": "Fan only", "auto": "Automatic", "heat": "Heat"}


def state(on: bool = True, mode: str = "cool", temp: int = 24, fan: str = "auto", swing: bool = False) -> dict:
    return {"on": bool(on), "mode": mode if mode in MODES else "cool", "temp": max(COOLEST, min(WARMEST, int(temp))), "fan": fan if fan in FANS else "auto", "swing": bool(swing)}


def _lg(s: dict, long_head: bool = False) -> list[int]:
    if not s["on"]:
        v = 0x88C0051
    else:
        t = {"dry": 9, "fan": 0}.get(s["mode"], s["temp"] - 15)
        v = 0x88 << 20 | {"cool": 0, "dry": 1, "fan": 2, "heat": 4}[s["mode"]] << 12 | t << 8 | {"auto": 5, "low": 0, "medium": 2, "high": 4}[s["fan"]] << 4
        v |= sum(v >> 4 * i & 15 for i in range(1, 7)) & 15
    return [*((8500, 4250) if long_head else (3200, 9900)), *_pairs(_msb(v, 28), 550, 550, 1600), 550]


_COOLIX_T = (0, 1, 3, 2, 6, 7, 5, 4, 12, 13, 9, 8, 10, 11)        # 17 to 30 °C


def _coolix(s: dict) -> list[int]:
    if not s["on"]:
        v = 0xB27BE0
    else:
        still = s["mode"] in ("auto", "dry")
        fan = {"auto": 0 if still else 5, "low": 4, "medium": 2, "high": 1}["auto" if still else s["fan"]]
        t = 14 if s["mode"] == "fan" else _COOLIX_T[s["temp"] - 17]
        v = 0xB20000 | fan << 13 | 31 << 8 | t << 4 | {"cool": 0, "dry": 4, "fan": 4, "auto": 8, "heat": 12}[s["mode"]]
    one = [4480, 4480, *_pairs([b for x in v.to_bytes(3, "big") for b in _msb(x, 8) + _msb(x ^ 255, 8)], 560, 560, 1680), 560]
    return [*one, 5600, *one]


def _samsung_sum(x: list[int]) -> list[int]:
    n = 255 ^ sum(bin(b).count("1") for b in (x[0], x[1] & 15, x[2] >> 4, *x[3:7]))
    return [x[0], x[1] & 15 | (n & 15) << 4, x[2] & 0xF0 | n >> 4, *x[3:]]


def _samsung(s: dict) -> list[int]:
    if not s["on"]:
        d = [0x02, 0xB2, 0x0F, 0, 0, 0, 0xC0, 0x01, 0xD2, 0x0F, 0, 0, 0, 0, 0x01, 0x02, 0xFF, 0x71, 0x80, 0x11, 0xC0]
    else:
        fan = 6 if s["mode"] == "auto" else {"auto": 0, "low": 2, "medium": 4, "high": 5}[s["fan"]]
        mode = {"auto": 0, "cool": 1, "dry": 2, "fan": 3, "heat": 4}[s["mode"]]
        d = _samsung_sum([2, 2, 0, 0, 0, 0, 0xF0]) + _samsung_sum([1, 2, 0, 0, 0, 0, 0]) \
            + _samsung_sum([1, 2, 0x80 | (2 if s["swing"] else 7) << 4, 0x71, (s["temp"] - 16) << 4, 1 | fan << 1 | mode << 4, 0xF0])
    out = [690, 17844]
    for i in range(0, 21, 7):
        out += [3086, 8864, *_pairs(_lsb(d[i:i + 7]), 586, 436, 1432), 586, 2886]
    return out[:-1]


def _aeha(d, unit: int, head: tuple[int, int], one: int) -> list[int]:
    return [*head, *_pairs(_lsb(d), unit, unit, one), unit]


def _summed(d: list[int]) -> list[int]:
    return [*d, sum(d) & 255]


def _daikin(s: dict) -> list[int]:
    sign = [0x11, 0xDA, 0x27, 0]
    temp = {"dry": 0xC0, "fan": 0x32}.get(s["mode"], s["temp"] * 2)
    main = [*sign, 0, {"auto": 0, "dry": 2, "cool": 3, "heat": 4, "fan": 6}[s["mode"]] << 4 | 8 | int(s["on"]), temp, 0, {"auto": 10, "low": 3, "medium": 5, "high": 7}[s["fan"]] << 4 | (15 if s["swing"] else 0),
            0, 0, 6, 0x60, 0, 0, 0xC1, 0x80, 0]
    out = [*_pairs([0] * 5, 425, 425, 1275), 425, 32300]
    for d in (_summed([*sign, 0xC5, 0x10, 0]), _summed([*sign, 0x42, 0, 0x10]), _summed(main)):
        out += [*_aeha(d, 425, (3400, 1700), 1275), 32300]
    return out[:-1]


def _panasonic(s: dict) -> list[int]:
    mode = {"auto": 0, "dry": 2, "cool": 3, "heat": 4, "fan": 6}[s["mode"]]
    two = _summed([2, 0x20, 0xE0, 4, 0, mode << 4 | int(s["on"]), (27 if s["mode"] == "fan" else s["temp"]) * 2, 0x80, {"auto": 10, "low": 3, "medium": 5, "high": 7}[s["fan"]] << 4 | (15 if s["swing"] else 3),
                   0x0D, 0, 0x0E, 0xE0, 0, 0, 0x81, 0, 2])
    a = (3368, 1684)
    return [*_aeha([2, 0x20, 0xE0, 4, 0, 0, 0, 6], 421, a, 1263), 10000, *_aeha(two, 421, a, 1263)]


def _fujitsu(s: dict) -> list[int]:
    sign = [0x14, 0x63, 0, 0x10, 0x10]
    if not s["on"]:
        d = [*sign, 2, 0xFD]
    else:
        d = [*sign, 0xFE, 9, 0x30, ((s["temp"] - 16) * 4) << 2 | 1, {"auto": 0, "cool": 1, "dry": 2, "fan": 3, "heat": 4}[s["mode"]],
             (1 if s["swing"] else 0) << 4 | {"auto": 0, "high": 1, "medium": 2, "low": 3}[s["fan"]], 0, 0, 0, 0x20]
        d.append(-sum(d[7:]) & 255)
    return _aeha(d, 420, (3300, 1600), 1200)


# key: (name for people, makers it is known for, builder, modes it has, does it take SWING)
FAMILIES: dict[str, tuple] = {
    "lg": ("LG", "LG", _lg, ("cool", "dry", "fan", "heat"), False),
    "lg-older": ("LG, older remotes", "LG", lambda s: _lg(s, True), ("cool", "dry", "fan", "heat"), False),
    "samsung": ("Samsung", "Samsung", _samsung, tuple(MODES), True),
    "daikin": ("Daikin", "Daikin", _daikin, tuple(MODES), True),
    "panasonic": ("Panasonic", "Panasonic", _panasonic, tuple(MODES), True),
    "coolix": ("Carrier and Midea", "Carrier, Midea", _coolix, tuple(MODES), False),
    "fujitsu": ("O General and Fujitsu", "O General, Fujitsu", _fujitsu, tuple(MODES), True),
}
LEARN_AC = "BUCS does not know the signal of this maker. An air conditioner remote sends the whole state each time, so teach BUCS the states you use: set the remote to one, for example Cool 24, and let BUCS learn that press."


def makers() -> list[str]:
    return sorted({m.strip() for f in FAMILIES.values() for m in f[1].split(",")})


def family_for(maker: str) -> list[str]:
    """The families to try for a maker's name. Empty: not known, so it has to be learned."""
    w = re.sub(r"[^a-z]", "", (maker or "").lower())
    return [k for k, f in FAMILIES.items() if len(w) > 1 and any(re.sub(r"[^a-z]", "", m.lower()) == w for m in f[1].split(","))]


def climate(family: str, s: dict) -> dict:
    """One whole state as a code."""
    name, _, make, modes, _ = FAMILIES[family]
    s = state(**{k: s[k] for k in ("on", "mode", "temp", "fan", "swing") if k in s})
    if s["mode"] not in modes:
        raise ValueError(f"{name} remotes have no {MODES[s['mode']].lower()} setting that BUCS knows.")
    return {"hz": 38000, "us": make(s)}


def family_of(us: list[int]) -> str | None:
    """Which air conditioner family does a learned press belong to? Only by its signature and its own checksum, never by likeness."""
    if len(us) >= 59:
        for k, head in (("lg", (3200, 9900)), ("lg-older", (8500, 4250))):
            if _near(us[0], head[0], 0.2) and _near(us[1], head[1], 0.2) and (len(us) == 59 or us[59] > 5000):
                b = _bits_from(us, 2, 28, 550, 550, 1600)
                if b:
                    v = sum(x << (27 - i) for i, x in enumerate(b))
                    if v >> 20 == 0x88 and sum(v >> 4 * i & 15 for i in range(1, 7)) & 15 == v & 15:
                        return k
    if len(us) >= 99 and _near(us[0], 4480, 0.2) and _near(us[1], 4480, 0.2):
        b = _bits_from(us, 2, 48, 560, 560, 1680)
        if b:
            d = [sum(b[i + j] << (7 - j) for j in range(8)) for i in range(0, 48, 8)]
            if all(d[i] ^ d[i + 1] == 255 for i in (0, 2, 4)) and d[0] in (0xB2, 0xB5):
                return "coolix"
    if len(us) > 340 and us[1] > 15000:
        b = _bits_from(us, 4, 56, 586, 436, 1432)
        if b and _bytes(b)[0] == 2 and list(_bytes(b)) == _samsung_sum(list(_bytes(b))):
            return "samsung"
    starts = [i for i in range(0, len(us) - 1, 2) if 2600 < us[i] < 4400 and 1300 < us[i + 1] < 2200]
    for i in starts:
        n = next((j for j in range(i + 3, len(us), 2) if us[j] > 4000), len(us))
        b = _bits_from(us, i + 2, (n - i - 3) // 2, 425, 425, 1250)
        d = _bytes(b) if b and len(b) % 8 == 0 else b""
        if len(d) == 19 and d[:5] == bytes([0x11, 0xDA, 0x27, 0, 0]) and sum(d[:-1]) & 255 == d[-1]:
            return "daikin"
        if len(d) == 19 and d[:4] == bytes([2, 0x20, 0xE0, 4]) and sum(d[:-1]) & 255 == d[-1]:
            return "panasonic"
        if len(d) == 16 and d[0] == 0x14 and d[1] == 0x63 and d[5] == 0xFE and d[7] == 0x30 and sum(d[7:]) & 255 == 0 or len(d) == 7 and d[:2] == b"\x14\x63" and d[5] ^ d[6] == 255:
            return "fujitsu"
    return None
