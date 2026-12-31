"""What the iPhone app takes from the rest of BUCS, before Xcode builds it:  python3 ios/prepare.py
  BUCS/made/        the list of sections as the PC defines it, the land shapes, the letters (Open Font License, licence texts with them), the notices
  BUCSTests/made/   the sentences the Android app is tested with: both apps read the same orders; a saved forecast and what the PC makes of it
  made.xcconfig     the version
Nothing of this is kept in git. Python 3.10 or newer, no packages."""
import ast
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FONTS = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
LETTERS = {                                                            # file → where it comes from, its SHA-256
    "Orbitron.ttf": ("orbitron/Orbitron%5Bwght%5D.ttf", "f42db2dd16e642258e35782916eceb1dcdbea06fb958d77ad71dc5963587e8fd"),
    "Rajdhani-Medium.ttf": ("rajdhani/Rajdhani-Medium.ttf", "12ff7dcfe4c206e3875ac53b1762eab57de6a2fa7f5a86c26b97b88d6591eac2"),
    "Rajdhani-Bold.ttf": ("rajdhani/Rajdhani-Bold.ttf", "691470dd3286a14e9677940d0bf75796179841ba5215cbda1a2c8910a3226afd"),
    "Orbitron-OFL.txt": ("orbitron/OFL.txt", ""), "Rajdhani-OFL.txt": ("rajdhani/OFL.txt", ""),
}


def sections(src: str) -> dict:
    """GROUPS of mobilesections.py, read without running it: the same answer as /api/mobile/sections."""
    for n in ast.parse(src).body:
        if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "GROUPS" or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "GROUPS":
            return {"ok": True, "v": 1, "groups": [{"name": g, "items": [{"key": k, "title": v[0], "agent": v[1], "go": v[3]} for k, v in d.items()]} for g, d in ast.literal_eval(n.value)]}
    raise SystemExit("mobilesections.py has no GROUPS")


LIT = r'"(?:[^"\\]|\\.)*"'


def text(lit: str) -> str:
    """A Java text → its letters."""
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", lambda m: chr(int(m[1][1:], 16)) if m[1][0] == "u" else {"n": "\n", "t": "\t", "r": "\r"}.get(m[1], m[1]), lit[1:-1])


def words(src: str) -> list:
    """WordsTest.java → [a PC is connected, the sentence, what it means ("-" = no order)]"""
    out = []
    body = src[src.index("void main"):]
    for m in re.finditer(rf"\b(phone|both|pcs)\(((?:\s*{LIT}\s*,?)+)\)", body):
        a = [text(x) for x in re.findall(LIT, m[2])]
        want, said = ("-", a) if m[1] == "pcs" else (a[0], a[1:])
        out += [[pc, s, want] for s in said for pc in {"phone": (False,), "both": (False, True), "pcs": (True,)}[m[1]]]
    out += [[m[1] == "true", text(m[2]), text(m[3])] for m in re.finditer(rf"\bt\((true|false), ({LIT}), ({LIT})\)", body)]
    return out


CHAT = {"an order: ": ("only talks", True), "changes daily: ": ("guessing", True), "a question: ": ("cant", False), "claims: ": ("claims", True), "does not claim: ": ("claims", False), "not for the phone's AI: ": ("mine", False),
        "for the PC: ": ("forPc", True), "not only for the PC: ": ("forPc", False), "the app does it: ": ("job", True), "no job for the app: ": ("job", False), "health: ": ("care", True), "no health: ": ("care", False),
        "a person is needed: ": ("crisis", True), "no crisis: ": ("crisis", False)}


def chat(src: str) -> list:
    """ChatTest.java → [the function, the sentence, what it says]. A kind of sentence nobody has named here stops the build: it would go untested."""
    out = []
    for m in re.finditer(rf"new String\[\]\{{((?:\s*{LIT}\s*,?)+)\}}\)\s*want\(({LIT}) \+ s, Chat\.", src):
        f, want = CHAT[text(m[2])]
        out += [[f, text(x), want] for x in re.findall(LIT, m[1])]
    one = {"mine": "mine", "writes": "writes", "tidy": "neat", "tongue": "tongue"}
    for m in re.finditer(rf"want\({LIT}, Chat\.(mine|writes|tidy|tongue)\(({LIT})\), ({LIT}|true|false|null)\)", src):
        out.append([one[m[1]], text(m[2]), text(m[3]) if m[3][0] == '"' else {"true": True, "false": False, "null": None}[m[3]]])
    return out


def main() -> None:
    made, tests = HERE / "BUCS" / "made", HERE / "BUCSTests" / "made"
    for d in (made, tests):
        d.mkdir(parents=True, exist_ok=True)
    put = lambda p, o: p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    read = lambda p: (ROOT / p).read_text(encoding="utf-8")
    put(made / "sections.json", sections(read("mobilesections.py")))
    (made / "land.json").write_bytes((ROOT / "static/vendor/land-110m.json").read_bytes())
    (made / "notices.txt").write_bytes((HERE / "notices.txt").read_bytes())
    put(tests / "words.json", words(read("android/test/WordsTest.java")))
    put(tests / "chat.json", chat(read("android/test/ChatTest.java")))
    put(tests / "sky.json", {"csv": read("tests/fixtures/sky/gfs_phone.csv"), "want": read("tests/fixtures/sky/phone_expected.txt").split(), "air": read("tests/fixtures/sky/air_pune.txt"), "second": [read("tests/fixtures/sky/dwd_london.json"), read("tests/fixtures/sky/dwd_bengaluru.json")], "want2": read("tests/fixtures/sky/phone_second.txt").split("\n")})
    v = read("VERSION").strip()
    if not re.fullmatch(r"\d+(\.\d+){1,2}", v):
        raise SystemExit("VERSION is no version")
    n = (v.split(".") + ["0"])[:3]
    (HERE / "made.xcconfig").write_text(f"MARKETING_VERSION = {v}\nCURRENT_PROJECT_VERSION = {int(n[0]) * 10000 + int(n[1]) * 100 + int(n[2])}\n", encoding="utf-8")
    for name, (at, sha) in LETTERS.items():
        p = made / name
        if p.exists() and (not sha or hashlib.sha256(p.read_bytes()).hexdigest() == sha):
            continue
        with urllib.request.urlopen(urllib.request.Request(FONTS + at, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
            b = r.read(3_000_000)
        if sha and hashlib.sha256(b).hexdigest() != sha or not sha and b"SIL OPEN FONT LICENSE" not in b.upper():
            raise SystemExit(f"{name}: what came is not the file this app was checked with. Look at {FONTS + at} and name its new SHA-256 in ios/prepare.py")
        p.write_bytes(b)
    print("ready: open ios/BUCS.xcodeproj")


if __name__ == "__main__":
    sys.exit(main())
