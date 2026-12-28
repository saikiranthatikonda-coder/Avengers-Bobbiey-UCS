"""Draws SIDEKICK's moods for the website with the popup's own Painter: docs/assets/moods/<mood>.webp (small, transparent, moving).
   python tools/mood_pictures.py"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import sidekick_app as sk                                    # noqa: E402

SHOW = {"love": ("jarvis", 1), "giggle": ("vision", 1), "dizzy": ("stark", 0), "curious": ("thor", 0), "proud": ("doom", .6), "surprised": ("captain", 0), "asleep": ("hawkeye", 0), "dance": ("bob", .5)}
FRAMES, MS = 19, 100                                         # 1.9 s: the time in which hearts and stars go round once

out = ROOT / "docs" / "assets" / "moods"
out.mkdir(parents=True, exist_ok=True)
p, total = sk.Painter(1.6), 0
for mood, (agent, blush) in SHOW.items():
    pics = []
    for i in range(FRAMES):
        q = i / FRAMES
        a, mt = 2 * math.pi * q, 1.9 * (2 + q)
        shift = {"giggle": (p.p(2.4) * math.sin(a * 5), 0), "dance": (p.p(6) * math.sin(a * 2), -p.p(5) * abs(math.sin(a * 2))), "dizzy": (p.p(4) * math.sin(a), p.p(2) * math.cos(a)),
                 "love": (0, p.p(1.6) * math.sin(a))}.get(mood, (0, 0))
        look = (0.55 * math.sin(a), 0.12 * math.cos(a)) if mood in ("curious", "surprised") else (0.12 * math.sin(a), 0)
        pics.append(p.orb({"voice": "idle", "agent": agent}, {"t": 1 + 0.0 * i, "level": 0, "gaze": look, "mood": mood, "mt": mt, "blush": blush, "shift": shift, "turn": 40}))
    f = out / f"{mood}.webp"
    pics[0].save(f, save_all=True, append_images=pics[1:], duration=MS, loop=0, quality=45, alpha_quality=40, method=6, minimize_size=True)
    total += f.stat().st_size
    print(f"{mood:10} {pics[0].size} {f.stat().st_size / 1024:.0f} KB")
print(f"all: {total / 1024:.0f} KB")
