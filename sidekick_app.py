"""SIDEKICK window (see sidekick.py). Run by BUCS: pythonw sidekick_app.py <port>.

v9.20: a small glowing orb with eyes that stays over every app. A card slides out of it with what you
said, the live voice wave and what BUCS is doing now; it folds back to the orb when nothing happens.
It draws 60 frames a second while anything moves (24 when nothing does): the eyes follow the pointer over the
whole screen, react to a click anywhere and read along as you type; drag the orb, or throw it and it glides.
v10.3: it has moods and small sounds (sidekick_mood.py): stroke it, tickle it, throw it, leave it alone. The middle button of
the row opens a menu. A tile says an ordinary sentence to BUCS, so it can do no more than your own words can, and everything that asks
first still asks first, unless you switch on AUTOPILOT yourself (page AUTO, autopilot.py).
v10.4: seven pages (GO brings a section of the dashboard to you), and FOLLOW ME stands still as soon as you reach for it: see `Follow`.
`Painter` draws every frame (no window needed, so tests and the website use it too); `App` shows it.
"""

import json
import math
import os
import queue
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from sidekick_mood import Chirps, Mood

BG, PANEL, LINE, CYAN, ORANGE, GREEN, RED, TXT, DIM = "#02060d", "#071422", "#0b2540", "#00d9ff", "#ff6b00", "#2bd46f", "#ff4d5e", "#c8e6ff", "#6b94b4"
W, H = 396, 378                      # the drawing area; only what is painted is visible or clickable
ORB, CW, CH, TRAY = 38, 274, 92, 38  # orb half-size, card width and height, icon row height
ROOM = 54                            # half the square the orb draws in: space for its ripple and sparks
STATE = {"idle": ("READY", CYAN), "listening": ("LISTENING", GREEN), "waiting": ("GO ON…", GREEN), "processing": ("UNDERSTANDING", CYAN)}
AGENTS = {"jarvis": CYAN, "captain": "#3b82f6", "stark": ORANGE, "widow": "#c74545", "hawkeye": "#a78bfa", "hulk": "#22c55e", "thor": "#facc15",
          "vision": "#e879f9", "doom": GREEN, "bob": "#f2c14e"}       # the same colours as static/orb.js
BUSY = ("starting", "thinking", "acting", "awaiting_approval", "awaiting_input", "paused", "taken_over")
ICONS = [("stop", "Stop everything"), ("live", "Live control: may use this PC"), ("mic", "Microphone"), ("type", "Type instead"),
         ("menu", "More: ask, do, go, army, now, auto, play"), ("agenda", "What's on my agenda today?"), ("weather", "What's the weather like?"), ("news", "What are the top headlines?"),
         ("close", "Close SIDEKICK")]
ASKS = {k: t for k, t in ICONS if k in ("agenda", "weather", "news")}
# the menu: (icon, name, the sentence it says to BUCS). ARMY, NOW and PLAY are filled by the window itself.
PAGES = {
    "ASK": [("brief", "BRIEF", "brief me"), ("scan", "SCAN", "scan everything"), ("agenda", "MEETING", "when is my next meeting?"), ("rain", "RAIN", "do I need an umbrella today?"),
            ("quake", "QUAKES", "any earthquakes near me?"), ("pc", "THIS PC", "how is my computer doing?"), ("screen", "SCREEN", "what's on my screen?"), ("senses", "SENSES", "what can you do right now?"),
            ("weather", "WEATHER", "what's the weather like?"), ("news", "NEWS", "what are the top headlines?"), ("sun", "SUN", "when is sunset?"), ("air", "AIR", "how is the air quality?")],
    "DO": [("quieter", "QUIETER", "volume down"), ("play", "PLAY", "play music"), ("next", "NEXT", "next song"), ("louder", "LOUDER", "volume up"),
           ("mute", "MUTE", "mute"), ("folder", "DOWNLOADS", "open my downloads"), ("calc", "CALCULATOR", "open calculator"), ("snip", "SNIP", "open snipping tool"),
           ("folder", "DOCUMENTS", "open my documents"), ("type", "NOTEPAD", "open notepad"), ("pc", "DESKTOP", "show the desktop"), ("lock", "LOCK", "lock the computer")],
    "GO": [("globe", "MAP", "open the global map"), ("agenda", "AGENDA", "open the agenda"), ("shield", "THREATS", "open the threats section"), ("dizzy", "RADAR", "open the radar"),
           ("army", "SWARM", "open mission swarm"), ("link", "CONNECT", "open the connections hub"), ("screen", "WATCH", "open the watchtower"), ("brief", "SKILLS", "open the skill deck"),
           ("scan", "SCOUT", "open the signal scout"), ("mem", "MODELS", "open the model library"), ("snip", "CONTROL", "open computer use"), ("menu", "HOME", "open sidekick core")],
    "ARMY": [],
    "NOW": [("cpu", "CPU", "how is my cpu?"), ("mem", "MEMORY", "memory usage"), ("bat", "BATTERY", "is my battery charging?"),
            ("disk", "DISK", "how much disk space is left?"), ("net_down", "DOWN", "how is my network?"), ("net_up", "UP", "how is my network?")],
    # the page AUTO: how much BUCS asks, and what the running task does. These are your own switches: no agent can press this window
    "AUTO": [("task", "ONE TASK", ""), ("time", "30 MIN", ""), ("ask", "ASK ME", ""), ("pay", "PAY + OPEN", ""), ("live", "CONTROL", ""), ("pause", "PAUSE", ""), ("resume", "GO ON", ""), ("stop", "STOP ALL", "")],
    "PLAY": [("follow", "FOLLOW ME", ""), ("dance", "DANCE", ""), ("hug", "HUG", ""), ("dizzy", "SPIN", ""),
             ("sounds", "SOUNDS", ""), ("size", "SIZE", ""), ("corner", "MOVE", ""), ("nap", "NAP", ""),
             ("fetch", "FETCH", ""), ("cheer", "CHEER", ""), ("wink", "WINK", ""), ("faces", "FACES", "")],
}
SIZES = (1.0, 1.25, 0.85)
FONTS = {"ui": ("segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"), "bold": ("seguisb.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"),
         "it": ("segoeuii.ttf", "DejaVuSans-Oblique.ttf", "Arial Italic.ttf"), "indic": ("Nirmala.ttc", "Nirmala.ttf", "segoeui.ttf", "DejaVuSans.ttf")}


def rgb(h, a=255):
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), int(a))


def mix(a, b, t):
    x, y = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(round(x[i] + (y[i] - x[i]) * t) for i in range(3))


def busy(v):
    return (v.get("computer") or {}).get("status") in BUSY


def status(v):
    """(label, colour) of the one thing that matters most right now. The agent that is live lends the orb its colour."""
    c, voice, who = v.get("computer") or {}, v.get("voice") or "idle", str(v.get("agent") or "").lower()
    mine = AGENTS.get(who, CYAN)
    if v.get("why"):
        return "BUCS SAYS NO", ORANGE
    if v.get("lost"):
        return "BUCS IS NOT ANSWERING", RED
    if v.get("pending"):
        return "NEEDS YOU", ORANGE
    if c.get("status") in ("paused", "taken_over"):
        return "YOU HAVE CONTROL", GREEN
    if voice == "speaking":
        return f"{who or 'jarvis'} · speaking".upper(), mine
    if voice == "idle" and busy(v):
        return f"WORKING · STEP {c.get('step', 0)}", ORANGE
    if voice in ("idle", "processing") and v.get("doing"):
        return " · ".join(x for x in (who, str(v["doing"])[:22]) if x).upper(), mine
    if voice == "idle" and who:
        return who.upper(), mine                                     # its answer is still on the card
    if voice == "idle" and (v.get("auto") or {}).get("mode", "off") != "off":
        return "AUTOPILOT · I DON'T ASK", ORANGE
    if voice == "idle" and v.get("asleep"):
        return "MIC PAUSED", DIM
    if voice == "idle" and v.get("mic") == "off":
        return "TYPE OR PRESS · MIC IS OFF", CYAN
    return STATE.get(voice, STATE["idle"])


def two(d, s, gx, y, draw):
    """Draws something for each eye: draw(x, y, side)."""
    for side in (-1, 1):
        draw(s + max(-0.86, min(0.86, gx * 0.46 + side * 0.34)) * s, s + y * s, side)


def smile(d, s, gx, y, wide=0.2, up=True):
    x, yy, a = s + gx * 0.4 * s, s + (y + (0.42 if up else 0.66)) * s, wide * s
    d.arc((x - a, yy - a * 0.8, x + a, yy + a * 0.8), *((25, 155) if up else (205, 335)), fill=255, width=int(0.075 * s))


def heart(x, y, a):
    """A heart as a polygon, a = half its width."""
    out = []
    for i in range(28):
        t = i / 28 * 2 * math.pi
        out.append((x + a * math.sin(t) ** 3, y - a * (0.8125 * math.cos(t) - 0.3125 * math.cos(2 * t) - 0.125 * math.cos(3 * t) - 0.0625 * math.cos(4 * t))))
    return out


def star(x, y, a, n=5, turn=0.0):
    return [(x + math.sin(turn + i * math.pi / n) * a * (1 if i % 2 == 0 else 0.46), y - math.cos(turn + i * math.pi / n) * a * (1 if i % 2 == 0 else 0.46)) for i in range(2 * n)]


def glyph(d, kind, x, y, a, fill):
    if kind == "heart":
        d.polygon(heart(x, y, a), fill=fill)
    elif kind == "star":
        d.polygon(star(x, y, a), fill=fill)
    elif kind == "z":
        d.line([(x - a, y - a), (x + a, y - a), (x - a, y + a), (x + a, y + a)], fill=fill, width=max(2, int(a * 0.42)), joint="curve")
    elif kind == "note":
        d.ellipse((x - a, y + a * 0.25, x + a * 0.15, y + a * 1.15), fill=fill)
        d.line([(x + a * 0.05, y + a * 0.7), (x + a * 0.05, y - a), (x + a * 0.8, y - a * 0.5)], fill=fill, width=max(2, int(a * 0.3)))


# Every face draws white on black in a square of 2 s; (x, y) of an eye comes from where it looks.
def f_love(d, s, gx, y, h, mt, t):
    a = s * (0.21 + 0.03 * math.sin(mt * 9))
    two(d, s, gx, y, lambda x, yy, _q: d.polygon(heart(x, yy, a), fill=255))
    smile(d, s, gx, y, 0.15)


def f_proud(d, s, gx, y, h, mt, t):
    two(d, s, gx, y, lambda x, yy, q: d.polygon(star(x, yy, s * (0.25 + 0.03 * math.sin(mt * 8)), 5, 0.22 * math.sin(mt * 5) * q), fill=255))
    smile(d, s, gx, y, 0.22)


def f_happy(d, s, gx, y, h, mt, t):
    a = 0.19 * s
    two(d, s, gx, y, lambda x, yy, _q: d.arc((x - a, yy - a * 0.7, x + a, yy + a * 1.3), 200, 340, fill=255, width=int(0.11 * s)))
    smile(d, s, gx, y, 0.16)


def f_giggle(d, s, gx, y, h, mt, t):
    a = 0.15 * s                                                     # > <
    two(d, s, gx, y, lambda x, yy, q: d.line([(x + q * a, yy - a), (x - q * a, yy), (x + q * a, yy + a)], fill=255, width=int(0.095 * s), joint="curve"))
    x, yy, k = s + gx * 0.4 * s, s + (y + 0.5) * s, 0.09 + 0.04 * abs(math.sin(mt * 22))
    d.chord((x - 0.17 * s, yy - k * s, x + 0.17 * s, yy + k * 1.5 * s), 0, 180, fill=255)


def f_wink(d, s, gx, y, h, mt, t):
    a = 0.19 * s

    def one(x, yy, q):
        if q < 0:
            d.rounded_rectangle((x - 0.155 * s, yy - 0.3 * s, x + 0.155 * s, yy + 0.3 * s), 0.155 * s, fill=255)
        else:
            d.arc((x - a, yy - a * 0.5, x + a, yy + a * 1.3), 200, 340, fill=255, width=int(0.11 * s))
    two(d, s, gx, y, one)
    smile(d, s, gx + 0.12, y, 0.15)


def f_dizzy(d, s, gx, y, h, mt, t):
    def one(x, yy, q):
        pts = [(x + math.cos(q * (i * 0.42 + mt * 9)) * s * 0.0105 * i, yy + math.sin(q * (i * 0.42 + mt * 9)) * s * 0.0105 * i) for i in range(24)]
        d.line(pts, fill=255, width=int(0.055 * s), joint="curve")
    two(d, s, gx * 0.3, y, one)
    x, yy = s, s + (y + 0.52) * s
    d.line([(x + (i - 4) * 0.05 * s, yy + math.sin(i * 1.6 + mt * 8) * 0.035 * s) for i in range(9)], fill=255, width=int(0.06 * s), joint="curve")


def f_surprised(d, s, gx, y, h, mt, t):
    a = s * (0.2 + 0.06 * math.exp(-mt * 5))
    two(d, s, gx, y - 0.06, lambda x, yy, _q: d.ellipse((x - a, yy - a * 1.15, x + a, yy + a * 1.15), fill=255))
    x, yy = s + gx * 0.4 * s, s + (y + 0.46) * s
    d.ellipse((x - 0.075 * s, yy - 0.09 * s, x + 0.075 * s, yy + 0.09 * s), outline=255, width=int(0.05 * s))


def f_sad(d, s, gx, y, h, mt, t):
    def one(x, yy, q):
        d.rounded_rectangle((x - 0.15 * s, yy - 0.2 * s, x + 0.15 * s, yy + 0.24 * s), 0.13 * s, fill=255)
        d.polygon([(x - q * 0.17 * s, yy - 0.22 * s), (x + q * 0.17 * s, yy - 0.22 * s), (x + q * 0.17 * s, yy + 0.02 * s)], fill=0)       # the outer corners hang
    two(d, s, gx, y + 0.08, one)
    smile(d, s, gx, y, 0.14, up=False)


def f_curious(d, s, gx, y, h, mt, t):
    q0 = 1 if gx >= 0 else -1                                        # the eye towards you is the bigger one

    def one(x, yy, q):
        k = 1.2 if q == q0 else 0.8
        yy += -q * q0 * 0.05 * s
        d.rounded_rectangle((x - 0.15 * k * s, yy - 0.28 * k * s, x + 0.15 * k * s, yy + 0.28 * k * s), 0.15 * k * s, fill=255)
    two(d, s, gx, y, one)


def f_sleepy(d, s, gx, y, h, mt, t):
    k = 0.1 + 0.05 * math.sin(t * 1.1)
    two(d, s, gx * 0.4, 0.12, lambda x, yy, _q: d.rounded_rectangle((x - 0.17 * s, yy - k * s, x + 0.17 * s, yy + k * s), k * s, fill=255))


def f_yawn(d, s, gx, y, h, mt, t):
    a, o = 0.17 * s, math.sin(min(1, mt / 1.3) * math.pi)
    two(d, s, 0, -0.08, lambda x, yy, _q: d.arc((x - a, yy - a * 0.9, x + a, yy + a * 0.7), 25, 155, fill=255, width=int(0.09 * s)))
    d.ellipse((s - 0.13 * s, s * 1.36 - 0.2 * o * s - 0.02 * s, s + 0.13 * s, s * 1.36 + 0.2 * o * s + 0.02 * s), fill=255)


def f_asleep(d, s, gx, y, h, mt, t):
    a = 0.18 * s
    two(d, s, 0, 0.1 + 0.02 * math.sin(t * 1.6), lambda x, yy, _q: d.arc((x - a, yy - a, x + a, yy + a * 0.5), 25, 155, fill=255, width=int(0.085 * s)))


FACES = {"love": f_love, "proud": f_proud, "happy": f_happy, "dance": f_happy, "giggle": f_giggle, "wink": f_wink, "dizzy": f_dizzy, "surprised": f_surprised, "sad": f_sad,
         "curious": f_curious, "sleepy": f_sleepy, "yawn": f_yawn, "asleep": f_asleep, "nap": f_asleep}
BITS = {"love": ("heart", RED, 3), "proud": ("star", "#facc15", 3), "dance": ("note", None, 3), "dizzy": ("star", "#facc15", 4), "asleep": ("z", CYAN, 3), "nap": ("z", CYAN, 3)}
TIPS = {"follow": "I follow your pointer", "dance": "Dance with me", "hug": "Give me a hug", "dizzy": "Spin me round", "sounds": "My little sounds", "size": "Smaller or bigger",
        "corner": "Go to the next corner", "nap": "Take a nap", "fetch": "Come to my pointer", "cheer": "Cheer me up", "wink": "Wink at me", "faces": "Show me your next face",
        "task": "The next task: no approvals", "time": "30 minutes: no approvals", "ask": "Ask me before risky steps", "pay": "Payments and doors too", "live": "May use mouse and keyboard",
        "pause": "Pause the running task", "resume": "Let the task go on", "stop": "Stop everything"}
# (kind, unit coordinates): l line · p polygon · o ring · f disc · r frame · b bar · a arc (box, from, to)
STROKES = {
    "menu": [("b", .16, .16, .43, .43), ("b", .57, .16, .84, .43), ("b", .16, .57, .43, .84), ("b", .57, .57, .84, .84)],
    "scan": [("o", .14, .14, .68, .68), ("l", .62, .62, .88, .88)],
    "rain": [("a", .1, .12, .9, .92, 180, 360), ("l", .1, .52, .9, .52), ("l", .5, .52, .5, .8), ("a", .5, .7, .72, .92, 0, 180)],
    "quake": [("l", .06, .52, .24, .52, .34, .2, .48, .84, .62, .3, .72, .52, .94, .52)],
    "pc": [("r", .1, .16, .9, .68), ("l", .5, .68, .5, .84), ("l", .3, .85, .7, .85)],
    "screen": [("a", .06, .26, .94, 1.02, 205, 335), ("a", .06, -.02, .94, .74, 25, 155), ("f", .39, .39, .61, .61)],
    "senses": [("f", .41, .41, .59, .59), ("a", .26, .26, .74, .74, -60, 60), ("a", .26, .26, .74, .74, 120, 240), ("a", .08, .08, .92, .92, -50, 50), ("a", .08, .08, .92, .92, 130, 230)],
    "quieter": [("b", .1, .38, .3, .62), ("l", .3, .4, .5, .22, .5, .78, .3, .6), ("l", .64, .5, .9, .5)],
    "louder": [("b", .1, .38, .3, .62), ("l", .3, .4, .5, .22, .5, .78, .3, .6), ("l", .64, .5, .9, .5), ("l", .77, .37, .77, .63)],
    "mute": [("b", .1, .38, .3, .62), ("l", .3, .4, .5, .22, .5, .78, .3, .6), ("l", .66, .4, .88, .62), ("l", .88, .4, .66, .62)],
    "sounds": [("b", .1, .38, .3, .62), ("l", .3, .4, .5, .22, .5, .78, .3, .6), ("a", .44, .32, .76, .68, -60, 60), ("a", .4, .18, .92, .82, -55, 55)],
    "play": [("l", .22, .2, .22, .8, .56, .5, .22, .2), ("l", .7, .22, .7, .78), ("l", .86, .22, .86, .78)],
    "next": [("l", .18, .2, .18, .8, .62, .5, .18, .2), ("l", .78, .2, .78, .8)],
    "folder": [("l", .1, .26, .38, .26, .46, .36, .9, .36, .9, .8, .1, .8, .1, .26), ("l", .5, .46, .5, .68), ("l", .4, .6, .5, .7, .6, .6)],
    "calc": [("r", .2, .1, .8, .9), ("l", .32, .28, .68, .28), ("f", .3, .46, .4, .56), ("f", .6, .46, .7, .56), ("f", .3, .68, .4, .78), ("f", .6, .68, .7, .78)],
    "snip": [("l", .12, .34, .12, .12, .34, .12), ("l", .66, .12, .88, .12, .88, .34), ("l", .88, .66, .88, .88, .66, .88), ("l", .34, .88, .12, .88, .12, .66), ("f", .42, .42, .58, .58)],
    "follow": [("l", .26, .12, .26, .74, .42, .6, .54, .88, .64, .83, .52, .56, .74, .54, .26, .12)],
    "dance": [("f", .12, .62, .36, .84), ("f", .58, .54, .82, .76), ("l", .34, .72, .34, .24, .8, .14, .8, .64)],
    "hug": [("a", .12, .18, .52, .58, 150, 350), ("a", .48, .18, .88, .58, 190, 390), ("l", .15, .48, .5, .86, .85, .48)],
    "dizzy": [("a", .4, .4, .6, .6, 0, 270), ("a", .28, .28, .72, .72, 180, 450), ("a", .14, .14, .86, .86, 40, 330)],
    "size": [("l", .16, .42, .16, .16, .42, .16), ("l", .16, .16, .44, .44), ("l", .84, .58, .84, .84, .58, .84), ("l", .84, .84, .56, .56)],
    "corner": [("r", .1, .16, .9, .84), ("b", .56, .52, .8, .74)],
    "nap": [("a", .14, .14, .82, .82, 20, 270), ("a", .36, .04, .92, .6, 95, 200)],
    "sun": [("o", .32, .32, .68, .68), ("l", .5, .06, .5, .2), ("l", .5, .8, .5, .94), ("l", .06, .5, .2, .5), ("l", .8, .5, .94, .5), ("l", .19, .19, .28, .28), ("l", .72, .72, .81, .81), ("l", .81, .19, .72, .28), ("l", .28, .72, .19, .81)],
    "air": [("a", .42, .14, .74, .46, 180, 430), ("l", .1, .46, .6, .46), ("a", .56, .3, .9, .64, 250, 450), ("l", .1, .64, .74, .64), ("l", .1, .82, .5, .82)],
    "lock": [("b", .2, .46, .8, .88), ("a", .3, .12, .7, .7, 180, 360)],
    "globe": [("o", .1, .1, .9, .9), ("a", .32, .1, .68, .9, 0, 360), ("l", .1, .5, .9, .5)],
    "shield": [("l", .5, .08, .86, .22, .82, .58, .5, .92, .18, .58, .14, .22, .5, .08), ("l", .34, .48, .46, .6, .66, .36)],
    "army": [("f", .4, .1, .6, .3), ("f", .1, .6, .3, .8), ("f", .7, .6, .9, .8), ("l", .5, .3, .2, .62), ("l", .5, .3, .8, .62), ("l", .3, .7, .7, .7)],
    "link": [("a", .06, .3, .5, .7, 60, 300), ("a", .5, .3, .94, .7, 240, 480), ("l", .32, .5, .68, .5)],
    "mem": [("r", .22, .22, .78, .78), ("b", .38, .38, .62, .62), ("l", .36, .06, .36, .22), ("l", .64, .06, .64, .22), ("l", .36, .78, .36, .94), ("l", .64, .78, .64, .94), ("l", .06, .36, .22, .36), ("l", .06, .64, .22, .64), ("l", .78, .36, .94, .36), ("l", .78, .64, .94, .64)],
    "task": [("a", .1, .1, .9, .9, -60, 240), ("l", .32, .5, .46, .64, .72, .34)],
    "time": [("o", .1, .1, .9, .9), ("l", .5, .26, .5, .5, .68, .62)],
    "ask": [("a", .28, .12, .72, .54, 180, 450), ("l", .5, .54, .5, .68), ("f", .44, .78, .56, .9)],
    "pay": [("r", .08, .2, .92, .8), ("b", .08, .34, .92, .46), ("l", .2, .64, .44, .64)],
    "pause": [("b", .24, .18, .42, .82), ("b", .58, .18, .76, .82)],
    "fetch": [("l", .12, .5, .62, .5), ("l", .44, .3, .64, .5, .44, .7), ("o", .68, .38, .92, .62)],
    "cheer": [("l", .5, .08, .62, .38, .94, .4, .68, .6, .78, .92, .5, .72, .22, .92, .32, .6, .06, .4, .38, .38, .5, .08)],
    "wink": [("f", .2, .34, .38, .6), ("a", .56, .36, .86, .62, 200, 340), ("a", .28, .46, .72, .86, 25, 155)],
    "faces": [("o", .1, .1, .9, .9), ("f", .3, .34, .42, .5), ("f", .58, .34, .7, .5), ("a", .3, .36, .7, .74, 25, 155)],
}


class Painter:
    def __init__(self, k: float) -> None:
        self.k, self.cache, self.fonts = k, {}, {}
        self.kept, self.state = {}, None                 # finished cards, and what the kept picture shows

    def p(self, n):
        return int(round(n * self.k))

    def font(self, kind, size, text=""):
        if any(0x0900 <= ord(ch) <= 0x0DFF for ch in text):
            kind = "indic"
        key = (kind, size)
        if key not in self.fonts:
            f = None
            for name in FONTS[kind]:
                try:
                    f = ImageFont.truetype(name, self.p(size))
                    break
                except OSError:
                    continue
            self.fonts[key] = f or ImageFont.load_default(self.p(size))
        return self.fonts[key]

    def lines(self, text, font, width, n):
        """Wrap to at most n lines; the end of a long text is kept, since that is what is being said now."""
        if n == 1:
            ws = " ".join(str(text).split()).split(" ")
            full = len(ws)
            while len(ws) > 1 and font.getlength(" ".join(ws)) > width - (self.p(12) if len(ws) < full else 0):
                ws.pop(0)
            return [("…" if len(ws) < full else "") + " ".join(ws)]
        out, cur = [], ""
        for w in " ".join(str(text).split()).split(" "):
            t = f"{cur} {w}".strip()
            if font.getlength(t) <= width or not cur:
                cur = t
            else:
                out.append(cur)
                cur = w
        out.append(cur)
        if len(out) > n:
            out = out[-n:]
            out[0] = "…" + out[0]
        while out and font.getlength(out[-1]) > width and len(out[-1]) > 2:   # one very long word
            out[-1] = out[-1][:-2] + "…"
        return out

    # ── cached parts ──
    def glow(self, r, color, a):
        key = ("glow", r, color, a)
        if key not in self.cache:
            m = ImageChops.invert(Image.radial_gradient("L")).resize((2 * r, 2 * r)).point(lambda x: max(0, x - 74) / 181 * a)
            g = Image.new("RGBA", (2 * r, 2 * r), rgb(color, 0))
            g.putalpha(m)
            self.keep(key, g)
        return self.cache[key]

    def keep(self, key, img):
        if len(self.cache) > 60:
            self.cache.clear()
        self.cache[key] = img

    def ring(self, color):
        """A comet-tail ring, turned a little every frame."""
        key = ("ring", color)
        if key not in self.cache:
            s = self.p(66) * 2
            im = Image.new("RGBA", (s, s), rgb(color, 0))
            d = ImageDraw.Draw(im)
            for i in range(120):
                t = i / 120
                col = mix(color, CYAN, abs(2 * t - 1))
                d.arc((4, 4, s - 5, s - 5), i * 3, i * 3 + 4, fill=rgb(col, 30 + 225 * t * t), width=max(3, self.p(2.4) * 2))
            self.keep(key, im.resize((s // 2, s // 2), Image.LANCZOS))
        return self.cache[key]

    def panel(self, w, h, r, edge, fill=236):
        key = ("panel", w, h, r, edge, fill)
        if key not in self.cache:
            m, s = self.p(10), 2
            im = Image.new("RGBA", ((w + 2 * m) * s, (h + 2 * m) * s))
            box = (m * s, m * s, (m + w) * s - 1, (m + h) * s - 1)
            sh = Image.new("RGBA", im.size)
            ImageDraw.Draw(sh).rounded_rectangle(box, r * s, fill=(0, 0, 0, 150))
            im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(m * s * 0.45)))
            ImageDraw.Draw(im).rounded_rectangle(box, r * s, fill=rgb(BG, fill), outline=rgb(edge, 150), width=s)
            sheen = Image.new("RGBA", im.size)                       # light from above, like glass
            ImageDraw.Draw(sheen).rounded_rectangle(box, r * s, fill=rgb(CYAN, 26))
            fade = Image.linear_gradient("L").resize(im.size).point(lambda x: max(0, 150 - x * 2))
            sheen.putalpha(ImageChops.multiply(sheen.getchannel("A"), fade))
            im.alpha_composite(sheen)
            self.keep(key, im.resize((w + 2 * m, h + 2 * m), Image.LANCZOS))
        return self.cache[key], self.p(10)

    # ── the orb ──
    def ball(self, col):
        """Dark glass, lit from below in the live colour."""
        key = ("ball", col)
        if key not in self.cache:
            c, r = self.p(33) * 2, self.p(27.5) * 2
            im = Image.new("RGBA", (c * 2, c * 2), rgb(PANEL))
            tint = self.glow(int(r * 1.15), mix(LINE, col, 0.35), 230)
            layer = Image.new("RGBA", im.size)
            layer.paste(tint, (c - tint.width // 2, c + int(r * 0.35) - tint.height // 2))
            im.alpha_composite(layer)
            clip = Image.new("L", im.size)
            ImageDraw.Draw(clip).ellipse((c - r, c - r, c + r, c + r), fill=255)
            im.putalpha(clip)
            self.keep(key, im.resize((c, c), Image.LANCZOS))
        return self.cache[key]

    def shine(self):
        """The reflection on the glass; it slides against the turn of the head."""
        if "shine" not in self.cache:
            r = self.p(27.5) * 2
            im = Image.new("L", (int(r * 1.2), int(r * 0.7)))
            ImageDraw.Draw(im).ellipse((r * 0.1, r * 0.1, r * 1.1, r * 0.6), fill=74)
            fade = Image.linear_gradient("L").resize(im.size).point(lambda x: 255 - x)
            a = ImageChops.multiply(im.filter(ImageFilter.GaussianBlur(r * 0.04)), fade).resize((im.width // 2, im.height // 2), Image.LANCZOS)
            self.keep("shine", Image.merge("RGBA", (*[Image.new("L", a.size, 255)] * 3, a)))
        return self.cache["shine"]

    def disc(self, r):
        if ("disc", r) not in self.cache:
            m = Image.new("L", (r * 8, r * 8))
            ImageDraw.Draw(m).ellipse((8, 8, r * 8 - 9, r * 8 - 9), fill=255)
            self.keep(("disc", r), m.reduce(4))
        return self.cache[("disc", r)]

    def orb(self, v, u):
        """A dark glass ball with two eyes on a turning head: they follow the pointer, widen when it moves fast,
        answer a press and show the state. The same face as static/orb.js."""
        t, col, p, voice = u["t"], status(v)[1], self.p, v.get("voice")
        n, r, c = p(ROOM) * 2, p(27.5), p(33)
        gx, gy = u["gaze"]
        wide, near, poke, tap, jump = u.get("wide", 0), u.get("near", 0), u.get("poke", 9), u.get("tap", 9), u.get("jump", 9)
        lvl = u["level"] if voice in ("listening", "waiting") else 0.35 + 0.3 * math.sin(t * 9) * math.sin(t * 3.7) if voice == "speaking" else 0
        im = Image.new("RGBA", (n, n))
        g = self.glow(p(ORB), col, 90 + 10 * int(6 * max(0, lvl) + 2 * math.sin(t * 2) + 5 * near))
        im.alpha_composite(g, ((n - g.width) // 2,) * 2)
        if poke < 1:                                                 # pressed: two ripples and ten sparks, one per agent
            big = Image.new("RGBA", (n * 2, n * 2), rgb(col, 0))
            d, q = ImageDraw.Draw(big), 1 - (1 - min(1, poke / 0.75)) ** 3
            for i, k in enumerate(AGENTS.values()):
                a, at, e = i * 0.628 + 0.3, 2 * (c + (n // 2 - p(36)) * q), 2 * p(2.6) * (1.2 - q)
                x, y = n + math.cos(a) * at, n + math.sin(a) * at
                d.ellipse((x - e, y - e, x + e, y + e), fill=rgb(k, 255 * (1 - q)))
            for q in ((poke - j) / 0.6 for j in (0, 0.13)):
                if 0 < q < 1:
                    e = 2 * (c + (n // 2 - p(35)) * (1 - (1 - q) ** 3))
                    d.ellipse((n - e, n - e, n + e, n + e), outline=rgb(col, 235 * (1 - q)), width=max(2, int(p(5) * (1 - q))))
            im.alpha_composite(big.reduce(2))
        body = self.ring(col).rotate(-u.get("turn", t * 60) % 360, Image.BILINEAR)
        body.alpha_composite(self.ball(col))
        sh = self.shine()
        body.alpha_composite(sh, (c - sh.width // 2 - round(r * (0.1 + gx * 0.16)), c - sh.height // 2 - round(r * (0.6 + gy * 0.1))))
        # eyes, four times larger than shown so that they glide instead of stepping from pixel to pixel
        work = bool(busy(v) or v.get("doing") or voice == "processing")
        w, h = (0.19, 0.36) if v.get("pending") else (0.155, 0.34 + 0.08 * lvl if voice in ("listening", "waiting") else 0.21 if work else 0.3)
        w, h, y = w * (1 + 0.12 * wide + 0.08 * near), h * (1 + 0.26 * wide + 0.1 * near), gy * 0.36 - (0.1 if work else 0)
        if tap < 0.23:
            h *= 1 - 0.72 * math.sin(tap / 0.23 * math.pi)
        if t % 4.3 < 0.13 or (v.get("asleep") and voice == "idle"):
            h = 0.03
        s, m = r * 4, Image.new("L", (r * 8, r * 8))
        d = ImageDraw.Draw(m)
        mood, mt = u.get("mood", ""), u.get("mt", 0.0)
        drawn = mood in FACES and not 0.05 < poke < 0.95 and not v.get("pending")
        if drawn:
            FACES[mood](d, s, gx, y, h, mt, t)
        for side in () if drawn else (-1, 1):
            x = max(-0.86, min(0.86, gx * 0.46 + side * 0.34))
            turn = math.sqrt(1 - x * x) / 0.94                       # the far eye narrows as the head turns
            ex, ey, ew = s + x * s, s + y * s, w * s * turn
            if 0.05 < poke < 0.95:                                   # happy
                a = 0.2 * s
                d.arc((ex - a * turn, ey - a * 0.6, ex + a * turn, ey + a * 1.4), 205, 335, fill=255, width=int(0.12 * s))
            else:
                d.rounded_rectangle((ex - ew, ey - h * s, ex + ew, ey + h * s), min(ew, h * s), fill=255)
        eye, disc = m.reduce(4), self.disc(r)
        halo = ImageChops.multiply(eye.filter(ImageFilter.GaussianBlur(r * 0.13)).point(lambda x: min(255, int(x * 1.7))), disc)
        body.paste(rgb(CYAN if col == DIM else col), (c - r, c - r), halo)
        body.paste(rgb({"love": RED, "proud": "#facc15"}[mood]) if drawn and mood in ("love", "proud") else (255, 255, 255, 255), (c - r, c - r), ImageChops.multiply(eye, disc))
        blush = u.get("blush", 0.0)
        if blush > 0.03:                                             # warm cheeks
            m = Image.new("L", (r * 2, r * 2))
            d = ImageDraw.Draw(m)
            for side in (-1, 1):
                x, yy = r + (gx * 0.4 + side * 0.56) * r, r * (1.36 + gy * 0.3)
                d.ellipse((x - r * 0.19, yy - r * 0.1, x + r * 0.19, yy + r * 0.1), fill=int(190 * min(1, blush)))
            body.paste(rgb(RED), (c - r, c - r), ImageChops.multiply(m.filter(ImageFilter.GaussianBlur(r * 0.07)), disc))
        if voice == "speaking":                                      # a small talking mouth
            m = Image.new("L", (r * 8, r * 8))
            d = ImageDraw.Draw(m)
            for i in range(5):
                a, x = s * (0.03 + 0.1 * abs(math.sin(t * 11 + i * 1.3))), s + (gx * 0.4 + (i - 2) * 0.13) * s
                d.rounded_rectangle((x - s * 0.03, s * (1.54 + y) - a, x + s * 0.03, s * (1.54 + y) + a), s * 0.03, fill=255)
            body.paste(rgb(col), (c - r, c - r), ImageChops.multiply(m.reduce(4), disc))
        # it is soft: a press, a new voice and a pull all bend it
        soft = sum(math.exp(-x * 4.5) * math.cos(x * 21) * k for x, k in ((poke, 0.13), (jump, 0.07)) if x < 1.2)
        px, py = u.get("pull", (0, 0))
        sx, sy = 1 + soft + px - py, 1 - soft + py - px
        if abs(sx - 1) > 0.004 or abs(sy - 1) > 0.004:
            body = body.resize((round(body.width * sx), round(body.height * sy)), Image.BILINEAR)
        ox, oy = u.get("shift", (0, 0))                              # it leans, shakes and dances
        ox, oy = (max(-p(9), min(p(9), int(round(q)))) for q in (ox, oy))
        im.alpha_composite(body, ((n - body.width) // 2 + ox, (n - body.height) // 2 + oy))
        if drawn and mood in BITS:
            im.alpha_composite(self.bits(n, mood, mt, col))
        if v.get("live"):                                            # always visible: this PC may be driven
            dot = ORANGE if (v.get("auto") or {}).get("mode", "off") != "off" else GREEN       # orange: and it won't ask first
            if "dot" + dot not in self.cache:
                q = p(6)
                d = Image.new("RGBA", (q * 8, q * 8), rgb(BG, 0))
                ImageDraw.Draw(d).ellipse((0, 0, q * 8 - 1, q * 8 - 1), fill=rgb(BG))
                ImageDraw.Draw(d).ellipse((q, q, q * 7 - 1, q * 7 - 1), fill=rgb(dot))
                self.keep("dot" + dot, d.resize((q * 2, q * 2), Image.LANCZOS))
            im.alpha_composite(self.cache["dot" + dot], (n // 2 + p(22) - p(6),) * 2)
        return im

    def bits(self, n, mood, mt, col):
        """What flies around it: hearts, stars, notes, or the z of a sleeper."""
        big, (kind, colour, count) = Image.new("RGBA", (n * 2, n * 2)), BITS[mood]
        d = ImageDraw.Draw(big)
        for i in range(count):
            q = (mt / 1.9 + i / count) % 1.0
            if q > mt / 1.9 + 0.001:
                continue                                             # not born yet
            if mood == "dizzy":
                a = mt * 5 + i * 6.283 / count
                x, y, z, f = n + math.cos(a) * n * 0.66, n * (0.42 + 0.13 * math.sin(a)), n * 0.075, 1.0
            else:
                side = (-1, 1, 0.45)[i % 3]
                x, y, z, f = n + side * n * (0.5 + 0.12 * math.sin(q * 6 + i)), n * (0.95 - 0.8 * q), n * (0.07 + 0.045 * q), min(1, q * 6, (1 - q) * 2.4)
            glyph(d, kind, x, y, z, rgb(colour or col, 255 * f))
        return big.reduce(2)

    # ── small line icons ──
    def icon(self, name, size, color, off=False):
        key = ("icon", name, size, color, off)
        if key not in self.cache:
            s = size * 4
            im = Image.new("RGBA", (s, s), rgb(color, 0))
            d, c, w = ImageDraw.Draw(im), rgb(color), max(4, int(s * 0.075))
            q = lambda *a: tuple(int(x * s) for x in a)
            if name == "stop":
                d.rounded_rectangle(q(.24, .24, .76, .76), s * .1, fill=c)
            elif name == "live":
                d.polygon([q(.56, .08), q(.22, .56), q(.47, .56), q(.42, .92), q(.78, .42), q(.53, .42)], fill=c)
            elif name == "mic":
                d.rounded_rectangle(q(.37, .1, .63, .58), s * .13, fill=c)
                d.arc(q(.22, .26, .78, .74), 0, 180, fill=c, width=w)
                d.line(q(.5, .74, .5, .9), fill=c, width=w)
            elif name == "type":
                d.rounded_rectangle(q(.08, .24, .92, .76), s * .08, outline=c, width=w)
                for x in (.26, .42, .58, .74):
                    d.ellipse(q(x - .04, .38, x + .04, .46), fill=c)
                d.line(q(.3, .62, .7, .62), fill=c, width=w)
            elif name == "agenda":
                d.rounded_rectangle(q(.14, .2, .86, .88), s * .08, outline=c, width=w)
                d.line(q(.14, .42, .86, .42), fill=c, width=w)
                d.line(q(.33, .08, .33, .28), fill=c, width=w)
                d.line(q(.67, .08, .67, .28), fill=c, width=w)
                d.rectangle(q(.56, .58, .72, .74), fill=c)
            elif name == "weather":
                d.ellipse(q(.42, .1, .82, .5), fill=c)
                d.ellipse(q(.1, .44, .5, .84), fill=c, outline=rgb(BG), width=w // 2)
                d.ellipse(q(.3, .34, .74, .84), fill=c, outline=rgb(BG), width=w // 2)
                d.rounded_rectangle(q(.2, .6, .86, .84), s * .12, fill=c)
            elif name == "news":
                d.rounded_rectangle(q(.12, .16, .88, .84), s * .06, outline=c, width=w)
                d.rectangle(q(.24, .3, .48, .52), fill=c)
                for a in ((.58, .32, .77, .32), (.58, .47, .77, .47), (.24, .66, .77, .66)):
                    d.line(q(*a), fill=c, width=w)
            elif name == "brief":
                for cx, cy, r in ((.44, .52, .4), (.8, .2, .17)):
                    d.polygon([q(cx, cy - r), q(cx + r * .24, cy - r * .24), q(cx + r, cy), q(cx + r * .24, cy + r * .24), q(cx, cy + r),
                               q(cx - r * .24, cy + r * .24), q(cx - r, cy), q(cx - r * .24, cy - r * .24)], fill=c)
            elif name in STROKES:
                for part in STROKES[name]:
                    k, a = part[0], [x if isinstance(x, tuple) else x * s for x in part[1:]]
                    if k == "l":
                        d.line([x * s for x in part[1:]], fill=c, width=w, joint="curve")
                    elif k == "p":
                        d.polygon(a, fill=c)
                    elif k == "o":
                        d.ellipse(a, outline=c, width=w)
                    elif k == "f":
                        d.ellipse(a, fill=c)
                    elif k == "r":
                        d.rounded_rectangle(a, s * .07, outline=c, width=w)
                    elif k == "b":
                        d.rounded_rectangle(a, s * .06, fill=c)
                    elif k == "a":
                        d.arc(a[:4], part[5], part[6], fill=c, width=w)
            elif name == "resume":
                d.polygon([q(.28, .16), q(.82, .5), q(.28, .84)], fill=c)
            elif name == "close":
                d.line(q(.24, .24, .76, .76), fill=c, width=w)
                d.line(q(.76, .24, .24, .76), fill=c, width=w)
            if off:
                d.line(q(.12, .12, .88, .88), fill=rgb(BG), width=w * 3)
                d.line(q(.12, .12, .88, .88), fill=c, width=w)
            self.keep(key, im.resize((size, size), Image.LANCZOS))
        return self.cache[key]

    # ── one frame ──
    def frame(self, v, u):
        """u: t, level 0-1, wave [0-1], gaze (x, y), open 0-1, tray bool, hover name, right bool, up bool
        (and, for the moving parts: wide, near, poke, tap, jump, turn, pull, slide, fade, down).
        → (image, visible box, [(x0, y0, x1, y1, name)], orb centre)"""
        im, box, hits, c, _part = self.step(v, u)
        return im.copy(), box, hits, c

    def still(self, v, u, is_open, tray):
        """A finished card without the orb and the wave; drawn once, then kept until its words or buttons change."""
        key = json.dumps([v.get(x) for x in ("voice", "heard", "reply", "agent", "doing", "live", "asleep", "pending", "computer", "lost", "auto", "mic", "why", "getting")]
                         + [is_open, tray] + [u.get(x) for x in ("hover", "down", "right", "up", "page", "to", "flags")] + [u.get("note") if u.get("note_until", 0) > time.time() else "", u.get("note_bad")] + [v.get("now") if u.get("page") == "NOW" else None], sort_keys=True, default=str)
        if key not in self.kept:
            if len(self.kept) > 9:
                self.kept.pop(next(iter(self.kept)))
            self.kept[key] = self.card(v, {**u, "open": float(is_open), "tray": tray})
        return key, self.kept[key]

    def step(self, v, u):
        """Draws into one kept picture and says which part of it changed (None: everything), so a moving face costs little."""
        p, a, fade = self.p, u["open"], u.get("fade", float(u["tray"]))
        key, (base, box, hits, (cx, cy), wave) = self.still(v, u, a > 0.04, bool(u["tray"]) if a > 0.04 else False)
        box, moving = list(box), 0.04 < a < 0.97
        state = (key, round(a, 3) if moving else a > 0.5, round(fade, 2))
        whole = state != self.state
        if whole:
            self.state = state
            if a > 0.04 and fade not in (0.0, 1.0):                  # the icon row fades in and out
                base = Image.blend(self.still(v, u, True, False)[1][0], self.still(v, u, True, True)[1][0], fade)
            if moving:                                               # the card slides out of the orb with a soft edge
                reach, soft, s = p(20) + (p(CW) + p(30)) * a, p(30), -1 if u["right"] else 1
                row = bytes(max(0, min(255, int((reach - (x - cx) * s) * 255 / soft))) for x in range(base.width))
                base = base.copy()
                base.putalpha(ImageChops.multiply(base.getchannel("A"), Image.frombytes("L", (base.width, 1), row).resize(base.size)))
                base = ImageChops.offset(base, int(-s * (1 - a) * p(18)), 0)
            self.base, self.im = base, base.copy()
        if moving:
            wave, edge = None, int(p(20) + p(CW) * a)
            box = [max(box[0], cx - edge) if u["right"] else box[0], box[1], box[2] if u["right"] else min(box[2], cx + edge), box[3]]
        m, col = p(ROOM), status(v)[1]
        part, bars = [cx - m, cy - m, cx + m, cy + m], []
        if wave:                                                     # the operator's voice, live
            free, tx1, y = wave
            n = max(0, min(len(u["wave"]), free // p(4)))
            part = [min(part[0], tx1 - (n + 1) * p(4)), part[1], max(part[2], tx1), part[3]]
            bars = [(tx1 - (n - i + u.get("slide", 0)) * p(4), y, max(p(1), p(8) * x), (i + 1) / n) for i, x in enumerate(u["wave"][len(u["wave"]) - n:])]
        if not whole:
            self.im.paste(self.base.crop(part), part[:2])
        d = ImageDraw.Draw(self.im)
        for x, y, hh, f in bars:
            d.rounded_rectangle((x, y - hh, x + p(2), y + hh), p(1), fill=rgb(col, 90 + 165 * f))
        self.im.alpha_composite(self.orb(v, u), (cx - m, cy - m))
        return self.im, box, hits, (cx, cy), None if whole else part

    def tip(self, name):
        kind, _, x = str(name).partition(":")
        if kind == "army":
            return f"Speak to {x.upper()}"
        if kind == "tile":
            page, i = x.split(".")
            return TIPS.get(PAGES[page][int(i)][0]) or PAGES[page][int(i)][2].capitalize()
        return ""

    @staticmethod
    def rows(page):
        n, cols = (len(AGENTS), 5) if page == "ARMY" else (len(PAGES[page]), 3 if page == "NOW" else 4)
        return -(-n // cols)

    def menu(self, im, hits, x0, y0, w, h, v, u, col):
        """Pages of even tiles. Everything here says a sentence to BUCS, plays, or is one of your own switches (AUTO)."""
        p, page = self.p, u["page"]
        bg, m = self.panel(w, h, p(16), LINE)
        im.alpha_composite(bg, (x0 - m, y0 - m))
        d, tw = ImageDraw.Draw(im), (w - p(16)) / len(PAGES)
        for i, name in enumerate(PAGES):
            x, on = x0 + p(8) + i * tw, name == page
            if on or u["hover"] == f"page:{name}":
                d.rounded_rectangle((x + 1, y0 + p(7), x + tw - 1, y0 + p(25)), p(9), fill=rgb(mix(BG, CYAN, 0.3) if on else LINE))
            d.text((x + tw / 2, y0 + p(16)), name, font=self.font("bold", 8.5), fill=rgb(TXT if on else DIM), anchor="mm")
            hits.append((x, y0 + p(4), x + tw, y0 + p(28), f"page:{name}"))
        army = page == "ARMY"
        tiles = [(k, k.upper(), "") for k in AGENTS] if army else PAGES[page]
        cols = {"ARMY": 5, "NOW": 3}.get(page, 4)
        bw, bh, top, now, flags = (w - p(16)) / cols, p(50), y0 + p(30), v.get("now") or {}, u.get("flags") or ()
        for i, (ic, label, _say) in enumerate(tiles):
            x, y = x0 + p(8) + (i % cols) * bw, top + (i // cols) * bh
            name = f"army:{ic}" if army else f"tile:{page}.{i}"
            hot, held, on = u["hover"] == name, u.get("down") == name, ic in flags or (army and u.get("to") == ic)
            tint = AGENTS[ic] if army else CYAN
            d.rounded_rectangle((x + p(2), y + p(2), x + bw - p(2), y + bh - p(2)), p(9), fill=rgb(mix(BG, tint, 0.34 if held else 0.22 if on else 0.14 if hot else 0.05)),
                                outline=rgb(tint, 210 if on or hot else 60))
            mid = x + bw / 2
            if page == "NOW":
                n, unit = now.get(ic), "%" if ic in ("cpu", "mem", "bat", "disk") else " KB/s"
                big = "–" if n is None else f"{n:.0f}%" if unit == "%" else f"{n / 1024:.1f} MB/s" if n >= 1000 else f"{n:.0f} KB/s"
                d.text((mid, y + p(16)), big, font=self.font("bold", 13), fill=rgb(TXT if n is not None else DIM), anchor="mm")
                d.text((mid, y + p(30)), label, font=self.font("bold", 7.5), fill=rgb(DIM), anchor="mm")
                if unit == "%" and n is not None:
                    x1, x2, yb = x + p(12), x + bw - p(12), y + p(39)
                    bad = n < 20 if ic == "bat" else n > 90
                    d.rounded_rectangle((x1, yb, x2, yb + p(3)), p(1.5), fill=rgb(LINE))
                    d.rounded_rectangle((x1, yb, x1 + max(p(3), (x2 - x1) * min(100, n) / 100), yb + p(3)), p(1.5), fill=rgb(ORANGE if bad else GREEN if ic == "bat" else CYAN))
            else:
                if army:
                    e = p(7)
                    d.ellipse((mid - e, y + p(18) - e, mid + e, y + p(18) + e), fill=rgb(mix(BG, tint, 0.55 if on or hot else 0.3)), outline=rgb(tint), width=max(1, p(1.4)))
                else:
                    g = self.icon(ic, p(18), TXT if hot or on else RED if (page, ic) == ("AUTO", "stop") else CYAN, off=ic == "sounds" and "sounds" not in flags)
                    im.alpha_composite(g, (int(mid - g.width / 2), int(y + p(18) - g.height / 2)))
                d.text((mid, y + p(37)), label, font=self.font("bold", 7.5), fill=rgb(TXT if hot or on else DIM), anchor="mm")
            hits.append((x, y, x + bw, y + bh, name))

    def card(self, v, u):
        """Everything but the orb and the wave."""
        p, im, hits, wave = self.p, Image.new("RGBA", (self.p(W), self.p(H))), [], None
        R, UP, a = u["right"], u["up"], u["open"]
        cx, cy = (p(W - ROOM) if R else p(ROOM)), (p(H - CH / 2 - 10) if UP else p(CH / 2 + 10))
        o = p(ORB)
        box = [cx - o, cy - o, cx + o, cy + o]
        label, col = status(v)
        x0 = x1 = cx
        if a > 0.04:
            w, h = max(p(20), int(p(CW) * a)), p(CH)
            x0, x1 = (cx - p(20) - w, cx - p(20)) if R else (cx + p(20), cx + p(20) + w)
            y0 = cy - h // 2
            bg, m = self.panel(w, h, p(18), col)
            im.alpha_composite(bg, (x0 - m, y0 - m))
            box = [min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y0 + h)]
        if a > 0.97:
            tx0 = x0 + p(14) if R else x0 + p(30)
            tx1 = x1 - p(30) if R else x1 - p(14)
            d, tw = ImageDraw.Draw(im), tx1 - tx0
            tip = next((t for n, t in ICONS if n == u["hover"]), "") or self.tip(u["hover"])
            f = self.font("bold", 10)
            top = tip or label
            d.text((tx0, y0 + p(9)), top, font=f, fill=rgb(TXT if tip else col))
            wave = (tx1 - tx0 - int(f.getlength(top)) - p(12), tx1, y0 + p(16))
            heard, y = str(v.get("heard") or ""), y0 + p(27)
            if heard:
                f = self.font("it", 11.5, heard)
                d.text((tx0, y), self.lines(f"“{heard}”", f, tw, 1)[0], font=f, fill=rgb(DIM))
            else:
                f = self.font("it", 11.5)
                deaf = v.get("mic") == "off"
                d.text((tx0, y), f"{'Type it' if deaf else 'Type or say it'}, {u['to'].upper()} answers" if u.get("to") else "Type to me, or open the menu" if deaf else "Just talk to me", font=f, fill=rgb(DIM))
            c = v.get("computer") or {}
            now = (c.get("last") or [""])[-1] if busy(v) else ""
            note = u.get("note") if u.get("note_until", 0) > time.time() else ""
            say = str(note or now or v.get("why") or v.get("getting") or v.get("reply") or ("Listening for you." if heard else "Ask anything, or say what to do on this PC."))
            f = self.font("ui", 12.5, say)
            for i, ln in enumerate(self.lines(say, f, tw, 2)):
                d.text((tx0, y + p(17) + i * p(17)), ln, font=f, fill=rgb(ORANGE if note and u.get("note_bad") else CYAN if now or note else TXT))
        if a > 0.97 and u["tray"]:
            q = v.get("pending")
            th, gap = p(TRAY), p(6)
            ty = y0 - gap - th if UP else y0 + h + gap
            bg, m = self.panel(w, th, th // 2, LINE)
            im.alpha_composite(bg, (x0 - m, ty - m))
            d = ImageDraw.Draw(im)
            step = (w - p(12)) / len(ICONS)
            held = (v.get("computer") or {}).get("status") in ("paused", "taken_over")
            for i, (name, _t) in enumerate(ICONS):
                bx = x0 + p(6) + int(i * step)
                hot, held_down = u["hover"] == name, u.get("down") == name
                if hot or held_down:
                    d.rounded_rectangle((bx + 1, ty + p(5), bx + int(step) - 1, ty + th - p(5)), p(12), fill=rgb(mix(LINE, CYAN, 0.45) if held_down else LINE))
                ic, off = name, False
                colr = {"stop": RED, "live": GREEN if v.get("live") else DIM, "mic": DIM if v.get("asleep") or v.get("mic") == "off" else GREEN}.get(name, CYAN if hot else DIM)
                if name == "mic":
                    off = bool(v.get("asleep")) or v.get("mic") == "off"
                if name == "live":
                    off = not v.get("live")
                if name == "type" and held:
                    ic, colr = "resume", GREEN
                g = self.icon(ic, p(16), colr, off)
                im.alpha_composite(g, (bx + (int(step) - g.width) // 2, ty + (th - g.height) // 2))
                hits.append((bx, ty, bx + int(step), ty + th, "resume" if ic == "resume" else name))
            box = [box[0], min(box[1], ty), box[2], max(box[3], ty + th)]
            if u.get("page") and not q:                              # a question of BUCS always comes first
                mh = p(36 + 50 * self.rows(u["page"]))
                my = ty - gap - mh if UP else ty + th + gap
                self.menu(im, hits, x0, my, w, mh, v, u, col)
                box = [box[0], min(box[1], my), box[2], max(box[3], my + mh)]
            if q:
                text = (f"In {q.get('left', 0):.0f}s: " if q["kind"] == "countdown" else "") + str(q["text"])[:230]
                f = self.font("ui", 12.5, text)
                f_lines = self.lines(text, f, w - p(28), 3)
                ph = p(16) + len(f_lines) * p(17) + p(34)
                py = ty - gap - ph if UP else ty + th + gap
                bg, m = self.panel(w, ph, p(16), ORANGE, 246)
                im.alpha_composite(bg, (x0 - m, py - m))
                d = ImageDraw.Draw(im)
                for i, ln in enumerate(f_lines):
                    d.text((x0 + p(14), py + p(8) + i * p(17)), ln, font=f, fill=rgb(TXT))
                by, f = py + ph - p(33), self.font("bold", 11)
                if q["kind"] == "question":
                    d.text((x0 + p(14), by + p(6)), "Say the answer, or tap the keyboard", font=self.font("ui", 11), fill=rgb(ORANGE))
                else:
                    bw = (w - p(36)) // 2
                    for i, (name, lab, colr) in enumerate((("yes", "YES, GO", GREEN), ("no", "NO", RED))):
                        bx = x0 + p(14) + i * (bw + p(8))
                        d.rounded_rectangle((bx, by, bx + bw, by + p(25)), p(12), fill=rgb(mix(BG, colr, 0.42 if u["hover"] == name else 0.2)), outline=rgb(colr, 200))
                        d.text((bx + bw / 2, by + p(12)), lab, font=f, fill=rgb(TXT), anchor="mm")
                        hits.append((bx, by, bx + bw, by + p(25), name))
                box = [box[0], min(box[1], py), box[2], max(box[3], py + ph)]
        hits.append((cx - o, cy - o, cx + o, cy + o, "orb"))
        return im, box, hits, (cx, cy), wave


class MacClicks:
    """A window without a border on a Mac hears no right click until the left button has been used on it once (measured with Tk 8.6 on
    macOS 15). macOS counts the clicks itself, so SIDEKICK looks at that counter and misses none, however short."""
    def __init__(self, count=None) -> None:
        if count is None:
            import ctypes
            f = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices").CGEventSourceCounterForEventType
            f.restype, f.argtypes = ctypes.c_uint32, [ctypes.c_int32, ctypes.c_uint32]
            count = lambda: f(0, 3)                                  # this login's events, "right button down"
        self.count, self.last = count, count()

    def new(self) -> bool:
        n, before = self.count(), self.last
        self.last = n
        return n != before


class App:
    flipped = right = 0.0                                # when the other mouse button was used last, and a use of it (Mac) that has no place yet

    def __init__(self, port: int) -> None:
        import tkinter as tk
        self.tk = tk
        self.base = f"http://127.0.0.1:{port}/api/sidekick"
        self.prefs_file = Path(__file__).parent / ".update" / "sidekick_ui.json"
        self.prefs = {"sounds": True, "size": 0, **self.load_prefs()}
        self.mood, self.chirps, self.menu_t = Mood(time.time()), Chirps(bool(self.prefs["sounds"])), 0.0
        self.inbox: queue.Queue = queue.Queue()
        self.rect, self.focused, self.last_ok = None, False, time.time()
        self.dodged, self.prev, self.view, self.quit = 0, None, {"voice": "idle"}, False
        self.pin, self.awake_until, self.hover, self.press, self.seen = False, time.time() + 9, "", None, None
        self.ui = {"t": 0.0, "level": 0.0, "wave": [0.0] * 26, "gaze": (0.0, 0.0), "open": 0.0, "tray": False, "hover": "", "right": True, "up": True,
                   "wide": 0.0, "near": 0.0, "poke": 9.0, "tap": 9.0, "jump": 0.0, "turn": 0.0, "pull": (0.0, 0.0), "slide": 0.0, "fade": 0.0, "down": "",
                   "mood": "", "mt": 0.0, "blush": 0.0, "shift": (0.0, 0.0), "page": "", "to": "", "flags": ("sounds",) if self.prefs["sounds"] else ()}
        self.wave_t, self.last, self.lively, self.brisk = 0.0, time.time(), True, False
        self.ptr, self.ptr_t, self.typed, self.was, self.button = (0, 0), 0.0, 0.0, "", False
        self.vel, self.fly, self.trail = (0.0, 0.0), None, []        # how fast it is dragged; the glide after a throw
        self.pace, self.beat = 0.02, None                            # how long this computer takes from one picture to the next
        self.sure = 0.0                                              # until when a second press on the microphone means "yes, download it"
        self.nudge = threading.Event()                               # ask BUCS for news now instead of at the next beat
        if os.name == "nt":                              # real pixels, the same ones the agent's pointer uses
            import ctypes
            try:
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                pass
            ctypes.windll.winmm.timeBeginPeriod(1)       # Windows wakes a timer only every 15.6 ms otherwise: too coarse for 60 frames a second
            ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
            before = ctypes.windll.user32.GetForegroundWindow()
        self.hold, self.drift, self.face = 0.0, False, 0             # FOLLOW ME: until when it stands still; is it on its way
        self.root = r = tk.Tk()
        self.k = max(1.0, r.winfo_fpixels("1i") / 96)
        self.paint = Painter(self.k * SIZES[int(self.prefs["size"]) % len(SIZES)])
        r.title("BUCS SIDEKICK")
        r.configure(bg=BG)
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        self.label = None
        if os.name != "nt":
            self.label = tk.Label(r, bg=BG, bd=0)
            self.label.pack()
        self.corner(0)
        r.update_idletasks()
        self.hwnd = self.native(r)
        self.build_entry()
        if os.name == "nt" and before:                   # opening must not take the keyboard from the app in use
            self.draw()
            r.update()
            self.u.SetForegroundWindow(ctypes.c_void_p(before))
        for ev, fn in (("<Button-1>", self.down), ("<B1-Motion>", self.drag), ("<ButtonRelease-1>", self.up)):
            r.bind(ev, fn)
        # no binding for a double click: Tk then gives the second of two quick presses to that one only, and quick presses on a tile were lost (v11.2)
        self.clicks = None
        if sys.platform == "darwin":
            try:
                self.clicks = MacClicks()
            except (OSError, AttributeError):
                pass
        for ev in ("<Button-2>", "<Button-3>")[1 if self.clicks else 0:]:        # the other mouse button opens the menu
            r.bind(ev, lambda _e: self.flip())
        self.mood.sound("hello")
        threading.Thread(target=self.poll, daemon=True).start()
        r.after(30, self.tick)

    # ── what the operator likes: kept on this PC ──
    def load_prefs(self):
        try:
            d = json.loads(self.prefs_file.read_text(encoding="utf-8"))
            return {k: d[k] for k in ("sounds", "size") if isinstance(d.get(k), (bool, int))}
        except (OSError, ValueError, AttributeError, TypeError):
            return {}

    def save_prefs(self):
        try:
            self.prefs_file.parent.mkdir(exist_ok=True)
            self.prefs_file.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            pass

    def open_menu(self, page):
        s = self.ui
        if page and not s["page"]:
            self.mood.sound("pop")
        elif s["page"] and not page:
            self.mood.sound("fold")
        s["page"], self.menu_t = page, time.time()

    def flip(self):
        now = time.time()
        if now - self.flipped < 0.25:                    # a Mac may report one right click twice: once through Tk and once through its counter
            return
        self.flipped = now
        self.open_menu("" if self.ui["page"] else "ASK")

    def flag(self, name, on):
        self.ui["flags"] = tuple(x for x in self.ui["flags"] if x != name) + ((name,) if on else ())

    def resize(self, n):
        """Another size: everything is drawn anew, sharp."""
        self.prefs["size"] = n % len(SIZES)
        self.paint = Painter(self.k * SIZES[self.prefs["size"]])
        if getattr(self, "dc", None):
            import ctypes
            g = ctypes.windll.gdi32
            g.DeleteDC.argtypes = g.DeleteObject.argtypes = [ctypes.c_void_p]
            g.DeleteDC(self.dc)
            g.DeleteObject(self.bmp)
            self.dc = None
        self.settle()

    def fun(self, name):
        """The page PLAY: nothing here touches BUCS or the PC."""
        now, m = time.time(), self.mood
        if name == "follow":
            self.flag("follow", "follow" not in self.ui["flags"])
            m.make("happy", now, "chirp")
            if "follow" in self.ui["flags"]:                 # off it goes: folded, so that it covers nothing on its way
                self.open_menu("")
                self.pin, self.awake_until, self.hold = False, 0, 0.0
        elif name == "dance":
            m.make("dance", now, "tada")
        elif name == "hug":
            m.make("love", now, "purr")
        elif name == "dizzy":
            m.make("dizzy", now, "whoosh")
        elif name == "sounds":
            self.prefs["sounds"] = self.chirps.on = not self.chirps.on
            self.flag("sounds", self.chirps.on)
            m.make("happy", now, "chirp")
        elif name == "size":
            self.resize(self.prefs["size"] + 1)
            m.sound("pop")
        elif name == "corner":
            self.corner(self.n + 1)
            m.sound("whoosh")
        elif name == "fetch":
            px, py = self.root.winfo_pointerxy()
            x, y = px - self.at[0], py - self.at[1]
            far = math.hypot(x, y) or 1
            self.open_menu("")
            self.fly = (x / far * min(far, self.paint.p(1400)) * 3.4, y / far * min(far, self.paint.p(1400)) * 3.4)
            m.make("happy", now, "whoosh")
        elif name == "cheer":
            m.make("proud", now, "tada")
        elif name == "wink":
            m.make("wink", now, "chirp")
        elif name == "faces":
            show = [f for f in FACES if f not in ("asleep", "nap", "yawn", "sleepy")]
            m.make(show[self.face % len(show)], now, "pop", last=2.4)
            self.face += 1
        elif name == "nap":
            self.open_menu("")
            self.pin = False
            self.awake_until = 0
            m.nap(now)
        if name in ("sounds", "size"):
            self.save_prefs()

    # ── place ──
    def area(self):
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            a = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(a), 0):
                return a.left, a.top, a.right, a.bottom
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def corner(self, n):
        """Corners of the work area, clear of the taskbar and of the fail-safe corner pixels."""
        self.n = n % 4
        l, t, r, b = self.area()
        m = self.paint.p(ORB + 18)
        self.at = [(r - m, b - m), (r - m, t + m), (l + m, b - m), (l + m, t + m)][self.n]
        self.settle()

    def side(self, x, l, r):
        """True: the card opens to the left. Towards the middle of the screen; while it follows you, away from your pointer if there is room."""
        if "follow" in self.ui["flags"] and getattr(self, "ptr_t", 0):
            right = self.ptr[0] > x
            if (x - l if right else r - x) > self.paint.p(CW + 60):
                return right
        return x > (l + r) / 2

    def settle(self, rest=True):
        """The orb stays where it is; the card opens towards the middle of the screen. rest=False: still moving."""
        l, t, r, b = self.area()
        p = self.paint.p
        m = p(ORB + 4)
        x, y = min(max(self.at[0], l + m), r - m), min(max(self.at[1], t + p(CH / 2 + 6)), b - p(CH / 2 + 6))
        self.at = (x, y)
        self.ui["right"], self.ui["up"] = self.side(x, l, r), y > (t + b) / 2
        cx = p(W - ROOM) if self.ui["right"] else p(ROOM)
        cy = p(H - CH / 2 - 10) if self.ui["up"] else p(CH / 2 + 10)
        self.org = (int(x - cx), int(y - cy))
        if self.label is None and rest:
            self.root.geometry(f"{p(W)}x{p(H)}+{self.org[0]}+{self.org[1]}")

    # ── Windows: never steal focus, never appear in BUCS's screenshots ──
    def native(self, win):
        if os.name != "nt":
            return None
        import ctypes
        u = ctypes.windll.user32
        u.GetAncestor.restype = u.GetForegroundWindow.restype = u.GetDC.restype = ctypes.c_void_p
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.hwnd = hwnd = u.GetAncestor(win.winfo_id(), 2)
        get, put = u.GetWindowLongPtrW, u.SetWindowLongPtrW
        get.restype, get.argtypes = ctypes.c_ssize_t, [ctypes.c_void_p, ctypes.c_int]
        put.restype, put.argtypes = ctypes.c_ssize_t, [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        layered = 0x80000 if win is self.root else 0
        put(hwnd, -20, get(hwnd, -20) | 0x08000000 | 0x80 | 0x8 | layered)     # NOACTIVATE | TOOLWINDOW | TOPMOST | LAYERED
        u.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u.GetAsyncKeyState.restype = ctypes.c_short
        if "--demo" not in sys.argv and not u.SetWindowDisplayAffinity(self.hwnd, 0x11):   # EXCLUDEFROMCAPTURE
            u.SetWindowDisplayAffinity(self.hwnd, 0x1)                          # older Windows: a black box instead
        self.u = u
        return hwnd

    def shift(self):
        """Move the window without drawing it again, so that it sticks to the hand."""
        import ctypes
        from ctypes import wintypes as wt
        if getattr(self, "dc", None):
            self.u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(wt.POINT(*self.org)), None, None, None, 0, None, 0)

    def present(self, im, box, part=None):
        """Per-pixel transparent window on Windows; a plain small window elsewhere. part: the only area that changed."""
        if self.label is not None:
            from PIL import ImageTk
            part = Image.new("RGBA", im.size, rgb(BG))
            part.alpha_composite(im)
            self.photo = ImageTk.PhotoImage(part.crop(box))
            self.label.config(image=self.photo)
            self.root.geometry(f"{box[2] - box[0]}x{box[3] - box[1]}+{self.org[0] + box[0]}+{self.org[1] + box[1]}")
            return
        import ctypes
        from ctypes import wintypes as wt
        g, u, P = ctypes.windll.gdi32, self.u, ctypes.c_void_p
        w, h = im.size
        if not getattr(self, "dc", None):
            part = None
            g.CreateCompatibleDC.restype = g.CreateDIBSection.restype = g.SelectObject.restype = P
            g.CreateCompatibleDC.argtypes, g.SelectObject.argtypes = [P], [P, P]
            g.CreateDIBSection.argtypes = [P, P, ctypes.c_uint, P, P, ctypes.c_uint]
            u.UpdateLayeredWindow.argtypes = [P, P, P, P, P, P, ctypes.c_uint, P, ctypes.c_uint]
            head = (ctypes.c_uint32 * 10)(40, w, (-h) & 0xffffffff, 1 | 32 << 16)
            self.dc, self.bits = g.CreateCompatibleDC(None), P()
            self.bmp = g.CreateDIBSection(self.dc, head, 0, ctypes.byref(self.bits), None, 0)
            g.SelectObject(self.dc, self.bmp)
        x0, y0, x1, y1 = part or (0, 0, w, h)
        raw = (im.crop(part) if part else im).convert("RGBa").tobytes("raw", "BGRa")
        if part:
            n, to = (x1 - x0) * 4, self.bits.value + x0 * 4
            for i in range(y1 - y0):
                ctypes.memmove(to + (y0 + i) * w * 4, raw[i * n:(i + 1) * n], n)
        else:
            ctypes.memmove(self.bits, raw, len(raw))
        pos, size, src, blend = wt.POINT(*self.org), wt.SIZE(w, h), wt.POINT(0, 0), (ctypes.c_ubyte * 4)(0, 0, 255, 1)
        u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(pos), ctypes.byref(size), self.dc, ctypes.byref(src), 0, blend, 2)

    # ── typing: a small field that appears only when asked for ──
    def build_entry(self):
        tk = self.tk
        self.box = b = tk.Toplevel(self.root, bg=CYAN)
        b.withdraw()
        b.overrideredirect(True)
        b.attributes("-topmost", True)
        self.entry = tk.Entry(b, bg=PANEL, fg=TXT, insertbackground=CYAN, relief="flat", font=("Segoe UI", 11), highlightthickness=0)
        self.entry.pack(fill="both", expand=True, padx=1, pady=1, ipady=5)
        self.entry.bind("<Return>", self.send)
        self.entry.bind("<Escape>", lambda _e: self.unfocus())
        self.entry.bind("<Key>", lambda _e: setattr(self, "typed", time.time()), add="+")
        b.update_idletasks()
        main = self.hwnd
        if os.name == "nt":
            self.native(b)                               # hidden from screenshots too
            self.hwnd = main

    def focus_entry(self):
        if self.focused:
            return self.unfocus()
        if os.name == "nt":
            self.prev = self.u.GetForegroundWindow()
        self.focused, self.pin = True, True
        x0, y0, x1, y1 = self.card
        self.box.geometry(f"{x1 - x0 - self.paint.p(20)}x{self.paint.p(32)}+{x0 + self.paint.p(10)}+{y1 - self.paint.p(38)}")
        self.box.deiconify()
        self.box.lift()
        self.box.focus_force()
        self.entry.focus_set()

    def unfocus(self):
        self.focused = self.pin = False
        self.entry.delete(0, "end")
        self.box.withdraw()
        if os.name == "nt" and self.prev:
            import ctypes
            self.u.SetForegroundWindow(ctypes.c_void_p(self.prev))

    # ── actions ──
    def note(self, text, bad=False, sec=6.0):
        """A line of its own on the card: what a press did, or why it did nothing. No press stays without an answer."""
        s = self.ui
        s["note"], s["note_bad"], s["note_until"] = text, bad, time.time() + sec
        self.awake_until = max(self.awake_until, time.time() + sec)

    def post(self, path, body=None, done=""):
        """done: what to say when it worked and BUCS says nothing itself."""
        threading.Thread(target=self._quiet, args=(path, body, done), daemon=True).start()

    def _quiet(self, path, body=None, done=""):
        try:
            r = self._post(path, body)
            if r.get("ok") is False:
                mb = r.get("need_mb")                    # two lines on the card: short enough to be read whole
                self.note(f"To hear you I need {mb} MB from the internet, once. Press again to fetch it." if mb else self.plain(r.get("error")), True, 14 if mb else 7)
                self.sure = time.time() + 14 if r.get("need_mb") else 0
                self.mood.sound("ask" if r.get("need_mb") else "uhoh")
            elif done:
                self.note(done(r) if callable(done) else done)
        except Exception:
            self.note("BUCS did not answer. Press again, or start BUCS from its icon.", True)
        self.nudge.set()                                 # show the result now

    @staticmethod
    def plain(error):
        t = str(error or "That did not work").strip()
        return t[:1].upper() + t[1:] + ("" if t[-1:] in ".!?…" else ".")

    def _post(self, path, body=None):
        req = urllib.request.Request(f"{self.base}/{path}", json.dumps(body or {}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=8 if path != "beat" else 4) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:              # BUCS answered, and the answer is no
            try:
                d = json.loads(e.read())
            except ValueError:
                d = {}
            return {**d, "ok": False, "refused": e.code, "error": d.get("error") or d.get("detail") or "BUCS refused this"}

    def send(self, _e=None):
        text = self.entry.get().strip()
        if text:
            p = self.view.get("pending") or {}
            if self.ui["to"] and p.get("kind") != "question":
                text = f"{self.ui['to']}, {text}"                    # the agent you tapped answers
            self.ui["to"] = ""
            self.open_menu("")                                       # the answer is what counts now
            if p.get("kind") == "question":
                self.post("decide", {"id": p["id"], "yes": True, "text": text})
            else:
                self.post("say", {"text": text})
        self.unfocus()

    def act(self, name):
        p = self.view.get("pending")
        if name in ("yes", "no"):
            if p:
                self.post("decide", {"id": p["id"], "yes": name == "yes"})
        elif name == "stop":
            self.post("stop", done=lambda r: "Everything is stopped." if r.get("stopped") else "Nothing was running.")
        elif name == "live":
            on = not self.view.get("live")
            self.post("live", {"on": on}, "Now I may use your mouse and keyboard when you ask me to." if on else "Hands off: I only answer.")
        elif name == "mic":
            if self.view.get("getting"):
                self.note(self.view["getting"])
            else:
                on = self.view.get("mic") == "off" or bool(self.view.get("asleep"))
                self.post("listen", {"on": on, "fetch": time.time() < self.sure}, lambda r: r.get("line") or ("I am listening." if on else "I am not listening now."))
        elif name == "type":
            self.focus_entry()
        elif name == "resume":
            self.post("resume", done="Going on.")
        elif name in ASKS:
            self.post("say", {"text": ASKS[name]})
        elif name == "menu":
            self.open_menu("" if self.ui["page"] else "ASK")
        elif name.startswith("page:"):
            self.open_menu(name[5:])
            self.mood.sound("chirp")
        elif name.startswith("army:"):
            self.ui["to"] = "" if self.ui["to"] == name[5:] else name[5:]
            self.mood.sound("chirp")
            if bool(self.ui["to"]) != self.focused:
                self.focus_entry()
        elif name.startswith("tile:"):
            page, i = name[5:].split(".")
            ic, _label, say = PAGES[page][int(i)]
            self.menu_t = time.time()
            if page == "AUTO":
                return self.switch(ic)
            if say:
                self.mood.sound("chirp")
                self.post("say", {"text": say, "look": page == "GO"})
            else:
                self.fun(ic)
        elif name == "orb":
            self.mood.click(time.time())
            self.pin = not self.pin
            self.awake_until = time.time() + (0 if not self.pin else 9)
        elif name == "close":
            self.quit = True
            self.chirps.play("bye", self.view)
            self._quiet("close")
            self.end()

    def switch(self, name):
        """The page AUTO: your own switches. BUCS checks again that it was this window (sidekick.py)."""
        self.mood.sound("chirp")
        auto = self.view.get("auto") or {}
        if name in ("task", "time", "ask"):
            mode = "off" if name == "ask" or auto.get("mode") == name else name
            self.post("auto", {"mode": mode, "pay": bool(auto.get("pay")) and mode != "off"})
        elif name == "pay":
            self.post("auto", {"mode": auto.get("mode") if auto.get("mode", "off") != "off" else "task", "pay": not auto.get("pay")})
        elif name == "pause":
            self.post("pause", done="Paused. You have control.")
        else:
            self.act(name)

    def end(self):
        self.chirps.end()
        try:
            self.root.destroy()
        except self.tk.TclError:
            pass                                         # already closed

    def at_point(self, x, y):
        x, y = x - self.org[0], y - self.org[1]
        return next((h[4] for h in self.hits if h[0] <= x < h[2] and h[1] <= y < h[3]), "")

    def down(self, e):
        if sys.platform == "darwin" and e.state & 4:     # Control and a click: a right click on a Mac
            self.press = None
            self.flip()
            return
        name = self.at_point(e.x_root, e.y_root)
        self.press = (e.x_root, e.y_root, self.at, name, (self.view.get("pending") or {}).get("id"))
        self.moved, self.fly, self.trail = False, None, [(time.time(), e.x_root, e.y_root)]
        self.ui["down"] = name
        if name == "orb":
            self.ui["poke"] = 0.0                        # it feels the press before it knows what it means

    def drag(self, e):
        # on a key or a tile a hand (or a touchpad) may slip a little: that is still a press, not a drag
        slack = self.paint.p(5 if self.press and self.press[3] in ("", "orb") else 16)
        if self.press and (self.moved or abs(e.x_root - self.press[0]) + abs(e.y_root - self.press[1]) > slack):
            self.moved = True
            if self.focused:
                self.unfocus()
            side = self.ui["right"], self.ui["up"]
            self.at = (self.press[2][0] + e.x_root - self.press[0], self.press[2][1] + e.y_root - self.press[1])
            now = time.time()                            # always a point before this one: a slow computer hands over a quick throw in one piece
            self.trail = ([q for q in self.trail if now - q[0] < 0.07 + 1.5 * self.pace] or self.trail[-1:]) + [(now, e.x_root, e.y_root)]
            self.settle(rest=False)
            if self.label is None and side == (self.ui["right"], self.ui["up"]):
                self.shift()

    def up(self, e):
        pr, self.press, self.ui["down"] = self.press, None, ""
        if pr and self.moved:
            a, still = self.trail[0], time.time() - self.trail[-1][0]
            t = self.trail[-1][0] - a[0] + max(0.0, still - 1.5 * self.pace)          # a picture that was being drawn is not a hand at rest
            v = ((e.x_root - a[1]) / max(t, 0.02), (e.y_root - a[2]) / max(t, 0.02)) if still < 0.05 + 2 * self.pace and t < 0.4 else (0, 0)
            if math.hypot(*v) > self.paint.p(420):       # thrown: it glides on
                cap = min(1, self.paint.p(3600) / math.hypot(*v))
                self.fly = (v[0] * cap, v[1] * cap)
                self.mood.sound("whoosh")
            else:
                self.settle()
        elif pr and pr[3] and (self.at_point(e.x_root, e.y_root) == pr[3] or math.hypot(e.x_root - pr[0], e.y_root - pr[1]) <= self.paint.p(5)):     # the menu may still be moving under a hand that is not
            if pr[3] in ("yes", "no") and pr[4] != (self.view.get("pending") or {}).get("id"):
                return                                   # the question changed under the finger: not an answer to this one
            self.act(pr[3])

    def glide(self, dt):
        """After a throw: slow down, bounce off the edges of the work area."""
        (vx, vy), p, hit = self.fly, self.paint.p, self.ui["jump"]
        x, y = self.at[0] + vx * dt, self.at[1] + vy * dt
        l, t, r, b = self.area()
        if not l + p(ORB + 4) < x < r - p(ORB + 4):
            vx, self.ui["jump"] = -vx * 0.45, 0.0
        if not t + p(CH / 2 + 6) < y < b - p(CH / 2 + 6):
            vy, self.ui["jump"] = -vy * 0.45, 0.0
        if self.ui["jump"] == 0.0 and hit and getattr(self, "mood", None):
            self.mood.bounce(time.time())
        k = math.exp(-dt * 3.4)
        self.at, self.fly = (x, y), (vx * k, vy * k)
        rest = math.hypot(*self.fly) < p(45)
        if rest:
            self.fly = None
        self.settle(rest)

    # ── state ──
    def poll(self):
        while not self.quit:
            try:
                v = self._post("beat", {"rect": self.rect, "focused": self.focused})
                if v.get("refused") in (402, 403):       # it is there, and says why it will not work now (no licence, or the observer role)
                    v = {"voice": "idle", "why": self.plain(v["error"])}
                elif v.get("refused"):
                    raise ValueError("not BUCS")
                self.inbox.put(v)
                self.last_ok = time.time()
            except Exception:
                pass
            self.nudge.wait(0.05 if self.brisk else 0.12)
            self.nudge.clear()

    def tick(self):
        if self.quit:
            return
        began = time.perf_counter()
        if self.beat:
            self.pace += (min(0.15, began - self.beat) - self.pace) * 0.3
        self.beat = began
        while not self.inbox.empty():
            self.view = self.inbox.get()
        gone = time.time() - self.last_ok
        if gone > 20 or self.view.get("close"):
            self.quit = True
            self.end()                                   # BUCS stopped, or closed it
            return
        self.view["lost"] = gone > 2
        if self.view.get("dodge", 0) > self.dodged:
            self.dodged = self.view["dodge"]
            if self.focused:
                self.unfocus()
            self.corner(self.n + 1)
        if self.clicks and self.clicks.new():
            self.right = time.time()
        if self.right and self.at_point(*self.root.winfo_pointerxy()):
            self.right = 0.0
            self.flip()
        elif time.time() - self.right > 0.15:            # macOS counts the click a moment before it tells where the pointer is
            self.right = 0.0
        self.lively = self.draw()
        frame = (16 if self.label is None else 33) if self.lively else 42
        self.root.after(max(1, round(frame - (time.perf_counter() - began) * 1000)), self.tick)

    def look(self, now, dt):
        """Where the eyes go: to the letters while you type, else to the pointer, else slowly around the room."""
        s, p = self.ui, self.paint.p
        px, py = self.root.winfo_pointerxy()
        far = math.hypot(px - self.ptr[0], py - self.ptr[1])
        s["wide"] = max(s["wide"] * math.exp(-dt * 3.2), min(1.0, far / dt / p(2600)) if self.ptr_t else 0)
        if far:
            self.ptr, self.ptr_t = (px, py), now
        x, y = px, py
        if self.focused and now - self.typed < 2.5:
            at = self.entry.bbox("insert") or (0, 0, 0, 0)
            x, y = self.entry.winfo_rootx() + at[0], self.entry.winfo_rooty() + at[1]
        x, y = x - self.at[0], y - self.at[1]
        far = math.hypot(x, y) or 1
        if now - self.ptr_t > 5 and now - self.typed > 5:
            to = (0.62 * math.sin(s["t"] * 0.8) * math.sin(s["t"] * 0.33 + 1), 0.3 * math.sin(s["t"] * 0.51))
        else:
            to = (x / (far + p(46)), y / (far + p(46)))
        quick = 1 - math.exp(-dt * 32)                                # it is there within two frames
        s["gaze"] = tuple(a + (b - a) * quick for a, b in zip(s["gaze"], to))
        s["near"] += ((far < p(ORB + 12)) - s["near"]) * (1 - math.exp(-dt * 18))
        if os.name == "nt":                                          # a click anywhere gets a glance and a blink
            on = bool(self.u.GetAsyncKeyState(1) & 0x8000)
            if on and not self.button and far > p(ORB):
                s["tap"], self.ptr_t = 0.0, now
            self.button = on
        return px, py

    def feel(self, now, dt, px, py):
        """Its mood, how it moves with it, and its sounds."""
        s, p, v, m = self.ui, self.paint.p, self.view, self.mood
        x, y = px - self.at[0], py - self.at[1]
        name = m.feel(now, dt, x, y, p(ORB), bool(self.press), {**v, "typing": self.focused and now - self.typed < 3})
        s["mood"], s["mt"], s["blush"] = name, now - m.since, m.blush
        mt, far = s["mt"], math.hypot(x, y) or 1
        lean = max(0.0, 1 - far / p(170)) * p(5) if far > p(ORB) and not self.press else 0.0         # it leans towards a hand that is near
        to = (x / far * lean, y / far * lean)
        if name == "giggle":
            to = (p(2.6) * math.sin(mt * 46), 0)
        elif name == "dance":
            to = (p(6) * math.sin(mt * 6.6), -p(5) * abs(math.sin(mt * 6.6)))
            s["pull"] = (0.05 * max(0, math.sin(mt * 13.2)), 0.05 * max(0, -math.sin(mt * 13.2)))
        elif name == "dizzy":
            to = (p(4) * math.sin(mt * 5), p(2) * math.cos(mt * 5))
            s["turn"] += dt * 500
        elif name in ("love", "asleep", "nap"):
            to = (0, p(1.6) * math.sin(mt * (5 if name == "love" else 1.6)))
        quick = 1.0 if name == "giggle" else 1 - math.exp(-dt * 16)
        s["shift"] = tuple(a + (b - a) * quick for a, b in zip(s["shift"], to))
        for sound in m.heard:
            self.chirps.play(sound, v)
        m.heard.clear()
        # FOLLOW ME: it comes along, but stays out of your way, never goes under an acting agent, and waits as soon as you reach for it
        if "follow" in s["flags"] and now > self.hold and not (self.press or self.fly or self.focused or self.pin or busy(v) or v.get("pending") or s["page"]):
            gap = p(120)
            if far > gap and self.clear(px, py) > p(34):
                k = (1 - math.exp(-dt * 3.2)) * (far - gap) / far
                self.at = (self.at[0] + x * k, self.at[1] + y * k)
                self.settle(rest=False)
                self.drift = True
            elif self.drift:
                self.drift = False
                self.settle()
        elif self.drift:                                             # caught on its way: it stands where it is, and its window with it
            self.drift = False
            self.settle()

    def clear(self, px, py):
        """How far the pointer is from what is painted now (0: on it)."""
        if not self.rect:
            return 1e9
        x, y, w, h = self.rect
        return math.hypot(max(x - px, 0, px - x - w), max(y - py, 0, py - y - h))

    def draw(self):
        v, s, now, p = self.view, self.ui, time.time(), self.paint.p
        dt, self.last = min(0.2, max(0.001, now - self.last)), now
        s["t"] += dt
        for x in ("poke", "tap", "jump"):
            s[x] += dt
        voice, work = v.get("voice", "idle"), bool(busy(v) or v.get("doing") or v.get("voice") == "processing")
        s["turn"] += dt * (260 if work else 60)
        s["level"] += (min(1.0, v.get("level", 0) / 100) - s["level"]) * (1 - math.exp(-dt * 22))
        self.wave_t += dt
        if self.wave_t > 0.05:
            self.wave_t %= 0.05
            amp = s["level"] if voice in ("listening", "waiting") else (0.25 + 0.55 * abs(math.sin(s["t"] * 7) * math.sin(s["t"] * 2.3)) if voice == "speaking" else 0.02)
            s["wave"] = s["wave"][1:] + [amp]
        s["slide"] = self.wave_t / 0.05
        if voice != self.was:                                        # it perks up when it starts to listen or to speak
            if voice in ("listening", "speaking"):
                s["jump"] = 0.0
            self.was = voice
        old = self.at
        if self.fly:
            self.glide(dt)
        px, py = self.look(now, dt)
        if self.clear(px, py) < p(12) and not self.drift or self.near_hand(px, py):
            self.hold = now + 1.2                                    # the hand is here: every option stays where it is until it has left
        self.feel(now, dt, px, py)
        vel = ((self.at[0] - old[0]) / dt, (self.at[1] - old[1]) / dt) if self.fly else (0, 0)
        if self.press and self.moved and len(self.trail) > 1:
            (t0, x0, y0), (t1, x1, y1) = self.trail[0], self.trail[-1]
            vel = ((x1 - x0) / max(0.02, now - t0), (y1 - y0) / max(0.02, now - t0))
        s["pull"] = tuple(a + (min(0.15, abs(b) / p(9000)) - a) * (1 - math.exp(-dt * 20)) for a, b in zip(s["pull"], vel))
        inside = self.rect and self.rect[0] <= px < self.rect[0] + self.rect[2] and self.rect[1] <= py < self.rect[1] + self.rect[3]
        s["hover"] = self.at_point(px, py) if inside else ""
        key = (v.get("heard"), v.get("reply"), v.get("doing"), v.get("live"), v.get("asleep"))
        if key != self.seen:
            self.seen, self.awake_until = key, max(self.awake_until, now + 8)
        self.flags(v)
        active = bool(v.get("pending") or v.get("doing") or v.get("lost") or busy(v) or voice != "idle" or self.focused)
        self.brisk = active                              # while something happens it asks BUCS for news 20 times a second
        want = 1.0 if active or inside or self.pin or now < self.awake_until else 0.0
        if s["page"] and not inside and not self.focused and now - self.menu_t > 12:
            self.open_menu("")                                       # forgotten: it folds by itself
        if inside:
            self.menu_t = now
        want = 1.0 if s["page"] else want
        s["tray"] = bool(inside or self.pin or v.get("pending") or busy(v) or self.focused or s["page"])
        for x, to, speed in (("open", want, 17), ("fade", float(s["tray"]), 20)):
            s[x] += (to - s[x]) * (1 - math.exp(-dt * speed))
            if abs(to - s[x]) < 0.03:
                s[x] = to
        im, box, self.hits, c, part = self.paint.step(v, s)
        self.present(im, box, part)
        ox, oy = self.org
        self.card = (ox + box[0] + (0 if s["right"] else p(26)), oy + c[1] - p(CH / 2), ox + box[2] - (p(26) if s["right"] else 0), oy + c[1] + p(CH / 2))
        self.rect = [ox + box[0], oy + box[1], box[2] - box[0], box[3] - box[1]]
        return bool(active or want != s["open"] or s["fade"] not in (0.0, 1.0) or inside or self.press or self.fly
                    or s["mood"] not in ("", "sleepy", "asleep", "nap") or s["blush"] > 0.03 or self.drift
                    or now - self.ptr_t < 0.6 or min(s["poke"], s["tap"], s["jump"]) < 1.2)


    def near_hand(self, px, py):
        """The pointer is on the orb itself, also while that is still moving: you want something from it."""
        return math.hypot(px - self.at[0], py - self.at[1]) < self.paint.p(ORB + 6)

    def flags(self, v):
        """Which switches of the page AUTO are on: as BUCS says, not as they were pressed."""
        auto, mode = v.get("auto") or {}, (v.get("computer") or {}).get("status")
        now = {"task": auto.get("mode") == "task", "time": auto.get("mode") == "time", "ask": auto.get("mode", "off") == "off", "pay": bool(auto.get("pay")), "live": bool(v.get("live")),
               "pause": mode in ("paused", "taken_over")}
        for name, on in now.items():
            if on != (name in self.ui["flags"]):
                self.flag(name, on)


if __name__ == "__main__":
    App(int(sys.argv[1])).root.mainloop()
