"""Draws the README's two moving pictures: docs/assets/readme/banner.svg and flow.svg. The lettering is drawn here as strokes, so the
pictures need no font and look the same on every computer.   python tools/readme_art.py [folder]"""
import math
import re
import sys
from pathlib import Path

CY, INK, DIM = "#00d9ff", "#e8f7ff", "#8fc3da"
ARMY = {"JARVIS": "#00d9ff", "CAPTAIN": "#3b82f6", "STARK": "#ff6b00", "BLACK WIDOW": "#c74545", "HAWKEYE": "#a78bfa",
        "HULK": "#22c55e", "THOR": "#facc15", "VISION": "#e879f9", "DOOM": "#2bd46f", "BOB": "#f2c14e"}
# every letter: its width and its strokes, 100 high
GLYPH = {
    "H": (80, "M0 0V100M80 0V100M0 50H80"), "O": (80, "M16 0H64Q80 0 80 16V84Q80 100 64 100H16Q0 100 0 84V16Q0 0 16 0Z"),
    "M": (100, "M0 100V0L50 56L100 0V100"), "S": (80, "M80 0H16Q0 0 0 16V34Q0 50 16 50H64Q80 50 80 66V84Q80 100 64 100H0"),
    "A": (80, "M0 100V28Q0 0 28 0H52Q80 0 80 28V100M0 64H80"), "P": (80, "M0 100V0H64Q80 0 80 16V46Q80 62 64 62H0"),
    "I": (0, "M0 0V100"), "E": (74, "M74 0H16Q0 0 0 16V84Q0 100 16 100H74M0 50H64"), "N": (80, "M0 100V0L80 100V0"),
    "U": (80, "M0 0V84Q0 100 16 100H64Q80 100 80 84V0"), "R": (80, "M0 100V0H64Q80 0 80 16V46Q80 62 64 62H0M46 62L80 100"),
    "T": (80, "M0 0H80M40 0V100"), "L": (70, "M0 0V84Q0 100 16 100H70"), "C": (76, "M76 0H16Q0 0 0 16V84Q0 100 16 100H76"),
    "G": (80, "M78 0H16Q0 0 0 16V84Q0 100 16 100H64Q80 100 80 84V52H46"), "B": (80, "M0 0H58Q74 0 74 16V34Q74 50 58 50H0M58 50H64Q80 50 80 66V84Q80 100 64 100H0V0"),
    "×": (56, "M0 22L56 78M56 22L0 78"), " ": (34, ""),
}


def word(text, cx, y, h, color, weight=17, gap=36, extra=""):
    """The words centred on cx, their tops at y; one line, so that a colour can run through all of it."""
    k, wide, x, out = h / 100, sum(GLYPH[c][0] for c in text) + gap * (len(text) - 1), 0, []
    for c in text:
        for cmd, nums in re.findall(r"([MLHVQZ])([^MLHVQZ]*)", GLYPH[c][1]):
            v = [float(n) for n in nums.split()]
            v = v if cmd == "V" else [n + x if i % 2 == 0 else n for i, n in enumerate(v)]
            out.append(cmd + " ".join(f"{n:g}" for n in v))
        x += GLYPH[c][0] + gap
    return (f'<g {extra}><path transform="translate({cx - wide * k / 2:.1f} {y}) scale({k:.3f})" d="{"".join(out)}" fill="none" stroke="{color}" '
            f'stroke-width="{weight}" stroke-linejoin="round" stroke-linecap="round"/></g>')


def face(x, y, r):
    """SIDEKICK: a dark ball, a ring of light, two eyes that look around and blink."""
    e = "".join(f'<rect x="{x + s * r * .27 - r * .105:.1f}" y="{y - r * .27:.1f}" width="{r * .21:.1f}" height="{r * .5:.1f}" rx="{r * .105:.1f}"/>' for s in (-1, 1))
    return (f'<circle class="glow" cx="{x}" cy="{y}" r="{r * 1.9:.0f}" fill="url(#halo)"/><circle cx="{x}" cy="{y}" r="{r}" fill="url(#ball)"/>'
            f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="#0b4a63" stroke-width="{r * .07:.1f}"/>'
            f'<circle class="turn" style="transform-origin:{x}px {y}px" cx="{x}" cy="{y}" r="{r}" fill="none" stroke="{CY}" stroke-width="{r * .085:.1f}" stroke-linecap="round" stroke-dasharray="{r * 3.7:.0f} {r * 9:.0f}"/>'
            f'<ellipse cx="{x - r * .06:.1f}" cy="{y - r * .62:.1f}" rx="{r * .42:.1f}" ry="{r * .2:.1f}" fill="#fff" opacity=".13"/>'
            f'<g class="look" style="--d:{r * .14:.1f}px"><g class="blink" style="transform-origin:{x}px {y}px" fill="#f2fdff" filter="url(#soft)">{e}</g></g>')


def stars(w, h, n, clear):
    """Always the same stars, none behind the words. clear: (left, top, right, bottom) areas without stars."""
    at = [(i, (i * 379.7) % w, (i * i * 53.3 + i * 91) % h) for i in range(1, n)]
    return "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{.5 + (i * 7 % 5) * .22:.2f}" opacity="{.25 + (i * 11 % 6) * .1:.2f}"/>'
                   for i, x, y in at if not any(l < x < r and t < y < b for l, t, r, b in clear))


STYLE = """.t{font-family:"Segoe UI",system-ui,-apple-system,Helvetica,Arial,sans-serif}
.turn{animation:turn 7s linear infinite}.glow{animation:glow 4s ease-in-out infinite}
.look{animation:look 9s ease-in-out infinite}.blink{animation:blink 4.6s linear infinite}.run{stroke-dasharray:5 11;animation:run 1.1s linear infinite}
@keyframes turn{to{transform:rotate(360deg)}}@keyframes glow{50%{opacity:.6}}
@keyframes look{0%,12%,100%{transform:none}18%,34%{transform:translate(calc(var(--d)*-1),-2px)}42%,58%{transform:translate(var(--d),-2px)}66%,80%{transform:translate(0,4px)}}
@keyframes blink{0%,93%,100%{transform:none}96%{transform:scaleY(.08)}}@keyframes run{to{stroke-dashoffset:-32}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}"""


def page(w, h, label, body, clear):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">
<!-- drawn by tools/readme_art.py -->
<defs><radialGradient id="bg" cx="50%" cy="28%" r="80%"><stop offset="0" stop-color="#0c2c45"/><stop offset=".45" stop-color="#061524"/><stop offset="1" stop-color="#02060d"/></radialGradient>
<radialGradient id="halo"><stop offset=".45" stop-color="{CY}" stop-opacity=".5"/><stop offset="1" stop-color="{CY}" stop-opacity="0"/></radialGradient>
<radialGradient id="ball" cx="42%" cy="30%" r="80%"><stop offset="0" stop-color="#17384c"/><stop offset=".5" stop-color="#06121d"/><stop offset="1" stop-color="#010409"/></radialGradient>
<linearGradient id="big" gradientUnits="userSpaceOnUse" x1="0" x2="1900" y1="0" y2="0"><stop offset="0" stop-color="#c084fc"/><stop offset=".3" stop-color="#818cf8"/><stop offset=".65" stop-color="#00d9ff"/><stop offset="1" stop-color="#4dffff"/></linearGradient>
<filter id="soft" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<style>{STYLE}</style></defs>
<rect width="{w}" height="{h}" rx="22" fill="url(#bg)"/><g fill="#cfeeff">{stars(w, h, 110, clear)}</g>
{body}
</svg>
'''


def banner():
    cx, cy, left, right = 640, 172, ["CAPTAIN", "STARK", "JARVIS", "HULK", "THOR"], ["BLACK WIDOW", "HAWKEYE", "VISION", "DOOM", "BOB"]
    beams, nodes = [], []
    for side, names in ((-1, left), (1, right)):
        for i, n in enumerate(names):
            a = math.radians((i - 2) * 27)
            x, y, c = cx + side * 420 * math.cos(a), cy + 122 * math.sin(a), ARMY[n]
            to = cx + side * 76, cy + (i - 2) * 13
            d = f"M{x - side * 12:.0f} {y:.0f}Q{cx + side * 215} {y:.0f} {to[0]:.0f} {to[1]:.0f}"
            beams.append(f'<path d="{d}" stroke="{c}" opacity=".35"/><path class="run" d="{d}" stroke="{c}"/>')
            nodes.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="11" fill="#04101b" stroke="{c}" stroke-width="2.6"/><circle cx="{x:.0f}" cy="{y:.0f}" r="4.2" fill="{c}"/>'
                         f'<text class="t" x="{x + side * 23:.0f}" y="{y + 6:.0f}" text-anchor="{"end" if side < 0 else "start"}" font-size="17" font-weight="700" letter-spacing="1.6" fill="{c}">{n}</text>')
    t = lambda y, size, fill, s, more="": f'<text class="t" x="640" y="{y}" text-anchor="middle" font-size="{size}" fill="{fill}" {more}>{s}</text>'
    return page(1280, 600, "BUCS, Unified Command System. Homosapien × Super Intelligence. Immense power. One human in command.",
                f'<g fill="none" stroke-width="1.8" stroke-linecap="round">{"".join(beams)}</g>{"".join(nodes)}{face(cx, cy, 64)}'
                + word("HOMOSAPIEN ×", 640, 332, 54, "#fff") + word("SUPER INTELLIGENCE", 640, 416, 54, "url(#big)", extra='filter="url(#soft)"')
                + t(522, 29, INK, "Immense power. One human in command.", 'font-weight="600"')
                + t(561, 17, DIM, "BUCS · UNIFIED COMMAND SYSTEM · STARK INDUSTRIES × BOBBIEY", 'font-weight="600" letter-spacing="3.2"'), [(130, 50, 1160, 300), (140, 310, 1140, 580)])


def flow():
    steps = [("YOU", "say it, type it", "or tap it", "#fff"), ("SIDEKICK", "listens, sees", "and understands", CY), ("TEN AGENTS", "read live data", "and plan", "#a78bfa"),
             ("YOUR YES", "asked before", "anything risky", "#ff8a3c"), ("DONE", "and it says", "what it did", "#2bd46f")]
    out = []
    for i, (n, a, b, c) in enumerate(steps):
        x = 136 + i * 252
        if i < 4:
            d = f"M{x + 50} 82H{x + 202}"
            out.append(f'<path d="{d}" stroke="{c}" opacity=".3" stroke-width="2"/><path class="run" d="{d}" stroke="{c}" stroke-width="2.4" stroke-linecap="round"/>')
        icon = {"YOU": f'<circle cx="{x}" cy="72" r="9"/><path d="M{x - 17} 103Q{x - 17} 87 {x} 87T{x + 17} 103"/>', "TEN AGENTS": "",
                "YOUR YES": f'<path d="M{x} 60L{x + 19} 67V82Q{x + 19} 98 {x} 106Q{x - 19} 98 {x - 19} 82V67Z"/><path d="M{x - 8} 82L{x - 2} 89L{x + 9} 76"/>', "DONE": f'<path d="M{x - 17} 83L{x - 5} 96L{x + 18} 69"/>'}.get(n, "")
        if n == "SIDEKICK":
            out.append(face(x, 82, 36))
        else:
            out.append(f'<circle cx="{x}" cy="82" r="38" fill="#04101b" stroke="{c}" stroke-width="2.4"/><g fill="none" stroke="{c}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">{icon}</g>')
        if n == "TEN AGENTS":
            out += [f'<circle cx="{x + 21 * math.cos(k * math.pi / 5):.1f}" cy="{82 + 21 * math.sin(k * math.pi / 5):.1f}" r="4.6" fill="{v}"/>' for k, v in enumerate(ARMY.values())]
        out.append(f'<text class="t" x="{x}" y="156" text-anchor="middle" font-size="21" font-weight="700" letter-spacing="1.5" fill="{c}">{n}</text>'
                   f'<text class="t" x="{x}" y="184" text-anchor="middle" font-size="18" fill="{DIM}"><tspan x="{x}">{a}</tspan><tspan x="{x}" dy="23">{b}</tspan></text>')
    return page(1280, 236, "You say it, SIDEKICK understands it, ten agents plan it, you say yes to anything risky, and it is done.", "".join(out), [(30, 30, 1250, 215)])


if __name__ == "__main__":
    to = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "docs" / "assets" / "readme"
    for name, svg in (("banner", banner()), ("flow", flow())):
        (to / f"{name}.svg").write_text(svg, encoding="utf-8", newline="\n")
        print(name, round(len(svg) / 1024, 1), "KB")
