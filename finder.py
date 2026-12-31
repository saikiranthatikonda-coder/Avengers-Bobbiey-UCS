"""FIND ANYTHING (v11) · every passage in the folders you pick, with its file, its page and its line.

Two ways at once: by words (BM25, SQLite's own full-text index) and, when a local embedding model is there (Ollama: qwen3-embedding or nomic-embed-text),
by meaning. Both lists are merged by rank (reciprocal rank fusion, Cormack et al. 2009, k = 60).

Only folders the commander picks. The index (.update/finder.db) and the embedding stay on this computer; one click deletes the index. Never read:
  · files that hold secrets by their name (.env, keys, password lists, wallets, identity cards) and lines that look like one
  · everything of BUCS itself, hidden and system folders, links to elsewhere, and cloud files that are not on this PC (reading them would download them)
Reading happens in a process of its own (`python finder.py --read`), at low priority: a broken file ends that process, not BUCS.

What it can't do: read a scan or a photo (they are counted, not guessed at), or a PDF without the add-on "Open PDF files". An Excel date shows as its number."""

from __future__ import annotations

import array
import asyncio
import hashlib
import html
import importlib.util
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

from atomicio import drop_database, put_aside

HERE = Path(__file__).resolve().parent
DB = HERE / ".update" / "finder.db"
MOST_FILES, MOST_BYTES, MOST_CHARS, CHUNK, MOST_FOLDERS = 40000, 25_000_000, 400_000, 900, 12
STALE = 1800                                                      # a search looks for changed files when the last look is older
TEXT = set("txt md markdown rst csv tsv json jsonl log ini cfg conf toml yaml yml xml tex srt vtt ics py js ts jsx tsx css sql java c h cpp cs go rs rb php swift kt sh ps1 bat r ipynb org".split())
KINDS = TEXT | set("html htm docx pptx xlsx odt ods odp pdf eml rtf".split())
PICTURES = set("jpg jpeg png tif tiff bmp heic webp".split())
LIMIT = "It finds passages in files with text. Scans and photos are counted but not read, and a hit by meaning can be off the point."

_B, _E = r"(?<![a-z])", r"(?![a-z])"
SECRET = re.compile(rf"^\.(?:env|netrc|pgpass|npmrc|pypirc|git-credentials|htpasswd)|^id_(?:rsa|dsa|ecdsa|ed25519)|\.(?:key|pem|pfx|p12|kdbx?|ppk|jks|keystore|asc|gpg|ovpn|crt|der|wallet|mobileprovision|p8)$|"
                    rf"passwords?|{_B}log[-_ ]?in(?=\.(?:txt|md|csv|rtf|docx?|xlsx?|odt|ods|pdf)$)|{_B}(?:my|our|all)?(?:pass ?words?|kennw(?:ort|örter)|pwds?|pws?(?!\d)|pins?|pin[-_ ]?codes?|logins|log[-_ ]?in[-_ ]?(?:data|details?|info|list)|net[-_ ]?banking|(?:ssh|auth|access)[-_ ]?(?:keys?|codes?)|user[-_ ]?ids?|(?:internet|online)[-_ ]?banking|[mt]pins?|"
                    rf"passwo?rt(?:er|e)?|passwd|passcodes?|passphrases?|credentials?|secrets?|tokens?|api[-_ ]?keys?|private[-_ ]?keys?|recovery[-_ ]?(?:codes?|keys?|phrase)|backup[-_ ]?codes?|"
                    rf"seed[-_ ]?phrase|wallet|otp|2fa|keepass|1password|bitwarden|lastpass|aadha?ar|passport|pan[-_ ]?card|cvv|creds?|"
                    rf"keys?{_E}(?![-_ ]*(?:points?|findings?|facts?|figures?|takeaways?|results?|dates?|messages?|people|contacts?|accounts?|metrics|indicators?|performance|words?|features?|ideas?|terms|questions?|issues?|lime|west))){_E}", re.I)      # "wifi key.txt", not "key findings.docx"
BUCS_FILES = {"credentials.json", "token.json", "auth.json", "fleet_token.txt", "pair_code.txt", "node_id.txt", "node_token.txt", "operators.json", "commander_memory.md", "operator_memory.json", "providers.json", "license.json",
              "license_signing.key", "android_signing.key", "licences_issued.json", "audit.log", "saas_plan.md", "links.json", "notes.json", "team_memory.json", "dashboard_store.json", "model_pref.json", "billing.json"}
AWAY = {"node_modules", "__pycache__", "venv", "site-packages", "appdata", "$recycle.bin", "system volume information", "windows", "program files", "program files (x86)", "programdata", "library", "dist-info"}
_PW = r"(?:pass ?word|passwd|passwort|kennwort|passcode|passphrase|\bpwd|\bpw)s?\b"
_PIN = rf"{_B}(?:(?:atm|sim|upi|[mt])[-_ ]?)?pins?"                  # MPIN, atm_pin, PIN2, but not "spin" or "shipping"
_LINE = re.compile(rf"(?:(?:pass ?word|passwd|passwort|kennwort|passcode|passphrase|cvv|{_B}otp|secret(?!ar)|token|api[-_ ]?key|recovery code|seed phrase)\w*|{_B}pwd?s?\d?{_E}|{_PIN}(?:[-_ ]?(?:codes?|no\b\.?)|\d)?{_E})(?: code| number)?\s*(?:is\s*)?[:=]\s*\S+"
                   rf"|{_PW}(?:\s+(?:is|are)|\s*[-\u2013])?\s+(?=\S*\d)\S{{4,}}|{_PIN}(?:[- _]code| number| no\.?)?(?: is|\s*[-\u2013])?\s+\d{{4}}\b(?! ?\d)|{_B}otps?(?: code| number)?(?: is)?\s+\d{{4,8}}\b"
                   rf"|(?:pass ?code|{_PIN}|{_B}otp)s?\s+(?:for|to|of)\s+(?:\w+\s+){{1,4}}?(?:is\s+)?\d{{4,8}}\b", re.I)      # "password hunter2" too, but only where the next word has a digit in it


# ── reading one file (in its own process) ─────────────────────────────────────
def private(name: str) -> bool:
    return name.lower() in BUCS_FILES or bool(SECRET.search(name) or SECRET.search(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)))      # "MyPasswords.txt" says it too


def ours(folder: Path) -> bool:
    """BUCS itself, any copy of it, or a part of it."""
    try:
        r = folder.resolve()
        return r == HERE or HERE in r.parents or (r / "licensing.py").is_file() and (r / "main.py").is_file()
    except OSError:
        return True


def hide(text: str) -> str:
    """Sentences that carry a password, a key or a card number lose their words."""
    from computeruse_core import secret_in_text
    out = []
    for line in text.split("\n"):
        if re.search(r"\d{4}|[=:]|-----|[A-Z]{3}\d|_", line) or _LINE.search(line):
            line = "".join(" "[p[:1] != " ":] + "[hidden]" if _LINE.search(p) or " " in p.strip() and secret_in_text(p) or len(p.strip()) > 24 and secret_in_text(p) else p for p in re.split(r"(?i)(?<=[.;!?])(?<!\bno\.)(?= )", line))
        out.append(line)
    return "\n".join(out)


def _decode(b: bytes) -> str:
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    if b"\x00" in b[:4000]:
        return ""
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1252", "replace")


def _part(z: zipfile.ZipFile, name: str) -> str:
    i = z.getinfo(name)
    if i.file_size > 60_000_000 or i.file_size > 2_000_000 and i.file_size > 200 * max(1, i.compress_size):
        raise ValueError("too big when unpacked")
    return z.read(i).decode("utf-8", "replace")


def _plain(x: str) -> str:
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()


def _nr(name: str) -> int:
    return int(re.search(r"(\d+)\.xml$", name)[1])


def parts(path: Path) -> list[tuple]:
    """[(where, text)] or [(where, text, numbers of its lines)]: the pages, slides, sheets or the whole of one file."""
    ext = path.suffix.lower().lstrip(".")
    if ext == "pdf":                                                    # only in the reading process: PDFium must not be used by two threads at once
        import pypdfium2 as pdfium
        doc, out = pdfium.PdfDocument(str(path)), []
        try:
            for i in range(min(len(doc), 1500)):
                page = doc[i]
                t = page.get_textpage()
                out.append((f"page {i + 1}", t.get_text_range()))
                t.close()
                page.close()
                if sum(len(x[1]) for x in out) > MOST_CHARS:
                    break
        finally:
            doc.close()
        return out
    if ext in ("docx", "pptx", "xlsx", "odt", "ods", "odp"):
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if ext == "docx":
                x = "".join(_part(z, n) for n in ("word/document.xml", "word/footnotes.xml") if n in names)
                return [("", "\n".join(t for p in x.split("</w:p>") if (t := _plain(re.sub(r"<w:(?:tab|br)\b[^>]*>", " ", re.sub(r"<w:(?:instrText|delText)\b.*?</w:(?:instrText|delText)>", "", p, flags=re.S))))))]
            if ext == "pptx":
                return [(f"slide {_nr(n)}", "\n".join(t for p in _part(z, n).split("</a:p>") if (t := _plain(" ".join(re.findall(r"<a:t>([^<]*)</a:t>", p)))))) for n in sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=_nr)]
            if ext == "xlsx":
                shared = [_plain("".join(re.findall(r"<t\b[^>]*>([^<]*)</t>", s))) for s in re.findall(r"<si>(.*?)</si>", _part(z, "xl/sharedStrings.xml"), re.S)] if "xl/sharedStrings.xml" in names else []
                rel = dict((m[1], m[0]) if m[0].startswith("w") else (m[0], m[1]) for m in re.findall(r'<Relationship\b[^>]*?(?:Id|Target)="([^"]+)"[^>]*?(?:Id|Target)="([^"]+)"', _part(z, "xl/_rels/workbook.xml.rels"))) if "xl/_rels/workbook.xml.rels" in names else {}
                out = []
                for tag in re.findall(r"<sheet\b[^>]*>", _part(z, "xl/workbook.xml")):
                    title, rid = re.search(r'name="([^"]*)"', tag), re.search(r'r:id="([^"]*)"', tag)
                    f = rel.get(rid[1] if rid else "", "")
                    f = f.lstrip("/") if f.startswith("/") else "xl/" + f
                    if f not in names or not title:
                        continue
                    rows, nums = [], []
                    for head, r in re.findall(r"<row\b([^>]*)>(.*?)</row>", _part(z, f), re.S):
                        cells = []
                        for a, v in re.findall(r"<c\b([^>]*?)>(.*?)</c>", r, re.S):
                            n = re.search(r"<v>([^<]*)</v>", v)
                            cells.append(shared[int(n[1])] if n and 't="s"' in a and n[1].isdigit() and int(n[1]) < len(shared) else html.unescape(n[1]) if n else _plain("".join(re.findall(r"<t\b[^>]*>([^<]*)</t>", v))))
                        if any(cells):
                            nr = re.search(r'\br="(\d+)"', head)
                            nums.append(int(nr[1]) if nr else (nums[-1] + 1 if nums else 1))
                            rows.append(re.sub(r"\s+", " ", " | ".join(c for c in cells if c)))
                    out.append((f"sheet {html.unescape(title[1])}", "\n".join(rows), nums))
                return out
            return [("", "\n".join(t for p in re.split(r"</text:p>|</text:h>|</table:table-row>", _part(z, "content.xml")) if (t := _plain(p))))]
    data = path.read_bytes()
    if ext == "eml":
        from email import message_from_bytes, policy
        m = message_from_bytes(data, policy=policy.default)
        b = m.get_body(("plain", "html"))
        t = b.get_content() if b else ""
        return [("", f"{m.get('subject', '')}\nFrom {m.get('from', '')}, {m.get('date', '')}\n" + (_web(t) if b and b.get_content_subtype() == "html" else t))]
    t = _decode(data)
    if ext == "rtf":
        t = re.sub(r"\{\\\*?\\?(?:fonttbl|colortbl|stylesheet|pict|info)\b.*?\}\}?", "", t, flags=re.S)
        t = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes.fromhex(m[1]).decode("cp1252", "replace"), t)
        t = re.sub(r"\\par[d]?\b ?|\\line\b ?", "\n", t)
        t = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", t)
    return [("", _web(t) if ext in ("html", "htm") else t)]


def _web(t: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript|svg|template|head)\b.*?</\1>|<!--.*?-->", " ", t)
    return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)</(?:p|div|li|h\d|tr|td|section|article)>|<br\b[^>]*>", "\n", t)))


def chunks(where: str, text: str, nums: list[int] | None = None) -> list[tuple[str, str, list[int]]]:
    """Passages of about CHUNK letters, cut between lines: (where, text, the number of each of its lines)."""
    long, out, buf, size = [], [], [], 0
    for i, ln in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
        ln, nr = re.sub(r"\s+", " ", ln).strip(), nums[i] if nums and i < len(nums) else i + 1
        while len(ln) > CHUNK * 1.4:                                   # one endless line: cut at a space
            k = ln.rfind(" ", CHUNK // 2, CHUNK)
            k = k if k > 0 else CHUNK
            long.append((nr, ln[:k]))
            ln = ln[k:].strip()
        if ln:
            long.append((nr, ln))
    for x in long:
        if buf and size + len(x[1]) > CHUNK:
            out.append(buf)
            buf = [buf[-1]] if len(buf[-1][1]) < 160 else []            # one line of overlap, so a thought cut in two is still found
            size = sum(len(b[1]) for b in buf)
        buf.append(x)
        size += len(x[1]) + 1
    return [(where, "\n".join(t for _, t in b), [n for n, _ in b]) for b in out + ([buf] if buf else [])]


def extract(path: Path) -> dict:
    """{"state": ok | empty | scan | bad | pdf (needs the add-on), "passages": [[where, text, line numbers], …]}"""
    try:
        ps = parts(path)
    except ImportError:
        return {"state": "pdf", "passages": []}
    except Exception:
        return {"state": "bad", "passages": []}
    out, n = [], 0
    for where, t, *nums in ps:
        t = t[:MOST_CHARS - n]
        n += len(t)
        out += chunks(where, hide(t), nums[0] if nums else None)
        if n >= MOST_CHARS:
            break
    if not out:
        return {"state": "scan" if path.suffix.lower() == ".pdf" else "empty", "passages": []}
    return {"state": "ok", "passages": [list(x) for x in out]}


def _worker() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        print(json.dumps(extract(Path(json.loads(line))), ensure_ascii=False), flush=True)


class Reader:
    """The reading process. A file that hangs or breaks it costs that file only."""

    def __init__(self, patience: float = 40) -> None:
        self.p, self.patience = None, patience

    def read(self, path: str) -> dict:
        if self.p is None or self.p.poll() is not None:
            exe = Path(sys.executable)
            exe = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists() else exe
            from evolution_sandbox import background
            self.p = background([str(exe), "-s", str(HERE / "finder.py"), "--read"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else \
                background([str(exe), "-s", str(HERE / "finder.py"), "--read"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        p = self.p
        alarm = threading.Timer(self.patience, p.kill)
        alarm.start()
        try:
            p.stdin.write((json.dumps(path) + "\n").encode())
            p.stdin.flush()
            d = json.loads(p.stdout.readline() or b"null")
            return d if isinstance(d, dict) else {"state": "bad", "passages": []}
        except (OSError, ValueError):
            return {"state": "bad", "passages": []}
        finally:
            alarm.cancel()

    def close(self) -> None:
        if self.p is not None:
            try:
                self.p.stdin.close()
                self.p.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                self.p.kill()
            self.p = None


# ── which files ───────────────────────────────────────────────────────────────
def _elsewhere(st) -> bool:
    """A link or a mounted folder: it leads out of the folder that was picked."""
    return getattr(st, "st_reparse_tag", 0) in (0xA0000003, 0xA000000C)                             # IO_REPARSE_TAG_MOUNT_POINT, _SYMLINK (winnt.h)


def _in_cloud(st) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000))               # OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS (winnt.h)


def walk(folder: str, stop=lambda: False):
    """Every file under a folder: (path, size, time, state). state "" = read it; private, cloud, big and picture are only counted."""
    todo = [folder]
    while todo and not stop():
        d = todo.pop()
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
        except OSError:
            continue
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
                if e.is_symlink() or _elsewhere(st):
                    continue
                if e.is_dir(follow_symlinks=False):
                    low = e.name.lower()
                    if not (low.startswith(".") or low in AWAY or getattr(st, "st_file_attributes", 0) & 4 or ours(Path(e.path))):
                        todo.append(e.path)
                    continue
                if not e.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            ext = e.name.rsplit(".", 1)[-1].lower() if "." in e.name else ""
            if private(e.name):
                yield e.path, st.st_size, st.st_mtime, "private"
            elif e.name.startswith((".", "~$")) or ext not in KINDS | PICTURES:
                continue
            else:
                yield e.path, st.st_size, st.st_mtime, "picture" if ext in PICTURES else "cloud" if _in_cloud(st) else "big" if st.st_size > MOST_BYTES else ""


def usual() -> list[dict]:
    """Documents, Desktop and Downloads, where the system says they are (with OneDrive's backup they are not under the home folder)."""
    out = []
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                for name, v in (("Documents", "Personal"), ("Desktop", "Desktop"), ("Downloads", "{374DE290-123F-4565-9164-39C4925E467B}")):
                    try:
                        out.append({"name": name, "path": os.path.expandvars(winreg.QueryValueEx(k, v)[0])})
                    except OSError:
                        pass
        except OSError:
            pass
    return [x for x in out or [{"name": n, "path": str(Path.home() / n)} for n in ("Documents", "Desktop", "Downloads")] if os.path.isdir(x["path"])]


def fits(folder: str) -> str:
    """Why this folder can't be picked, or ""."""
    p = Path(folder)
    if not folder or not p.is_absolute() or not p.is_dir():
        return "this folder does not exist"
    r = p.resolve()
    if r == Path(r.anchor):
        return "a whole drive is too much. Pick a folder in it"
    low = [x.lower() for x in r.parts[1:]]
    if any(x in AWAY or x.startswith(".") for x in low) or r in (Path("/etc"), Path("/usr"), Path("/var"), Path("/System"), Path("/bin")):
        return "this folder belongs to the system"
    if ours(r):
        return "BUCS never reads its own folder"
    home = Path.home().resolve()
    if r == home or r in home.parents:
        return "your whole home folder is too much. Pick a folder in it"
    return ""


def dirs(path: str = "") -> dict:
    """The folders in a folder, to click one's way: names only."""
    if not path:
        return {"ok": True, "path": "", "up": "", "dirs": usual()}
    p = Path(path)
    if not p.is_absolute() or not p.is_dir():
        return {"ok": False, "error": "this folder does not exist"}
    out = []
    try:
        for e in sorted(os.scandir(p), key=lambda e: e.name.lower()):
            try:
                if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "$")) and e.name.lower() not in AWAY and not _elsewhere(e.stat(follow_symlinks=False)):
                    out.append({"name": e.name, "path": e.path})
            except OSError:
                continue
    except OSError:
        return {"ok": False, "error": "this folder can't be opened"}
    return {"ok": True, "path": str(p), "up": str(p.parent) if p.parent != p else "", "dirs": out[:300], "can": not fits(str(p)), "why": fits(str(p))}


# ── meaning ───────────────────────────────────────────────────────────────────
def spoken(model: str, text: str, ask: bool) -> str:
    """The form each model was trained on (their cards: huggingface.co/nomic-ai/nomic-embed-text-v1.5, huggingface.co/Qwen/Qwen3-Embedding-0.6B)."""
    m = model.lower()
    if "nomic" in m:
        return ("search_query: " if ask else "search_document: ") + text
    if "qwen3-embed" in m and ask:
        return "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: " + text
    return text


def _nearest(q: list[float], rows: list[tuple[int, bytes]], most: int) -> list[tuple[int, float]]:
    n = len(q) * 4
    rows = [r for r in rows if len(r[1]) == n]
    if not rows:
        return []
    if importlib.util.find_spec("numpy"):
        import numpy as np
        m = np.frombuffer(b"".join(r[1] for r in rows), dtype=np.float32).reshape(len(rows), len(q))
        v = np.asarray(q, dtype=np.float32)
        s = m @ v / (np.linalg.norm(m, axis=1) * (np.linalg.norm(v) or 1) + 1e-9)
        return [(rows[i][0], float(s[i])) for i in np.argsort(-s)[:most]]
    nq, out = math.sqrt(sum(x * x for x in q)) or 1, []
    for i, b in rows:
        a = array.array("f", b)
        out.append((i, sum(map(float.__mul__, map(float, a), q)) / (nq * (math.sqrt(sum(x * x for x in a)) or 1))))
    return sorted(out, key=lambda x: -x[1])[:most]


_WORD = re.compile(r"[^\W_][\w\u0300-\u036f\u0900-\u0dff]*")
_SMALL = set("a an the of to in on for with by is are was were and or my me i you it that this what where when who which how did do does find show file files document about from".split())


def query(q: str, every: bool = True) -> str:
    """What a person types → SQLite's query language, with nothing of theirs read as an operator."""
    exact = re.findall(r'"([^"]{2,80})"', q)
    ws = [w for w in _WORD.findall(re.sub(r'"[^"]*"', " ", q.lower()))][:16]
    ws = [w for w in ws if w not in _SMALL] or ws
    bits = ['"' + " ".join(_WORD.findall(x)) + '"' for x in exact if _WORD.findall(x)] + [f'"{w}"' + ("*" if len(w) > 3 else "") for w in dict.fromkeys(ws)]
    return (" AND " if every else " OR ").join(bits)


def _cut(text: str, place: str, lines: list[int], name: str) -> tuple[str, str]:
    """(the lines around the first word that was found, where they stand)."""
    ls = text.split("\n")
    at = next((i for i, x in enumerate(ls) if "\2" in x), 0)
    a = at - 1 if at and len(ls[at]) < 200 else at
    part = "\n".join(ls[a:a + 4])
    k = part.find("\2")
    if len(part) > 420:
        b = max(0, k - 140)
        part = ("…" if b else "") + part[b:b + 420] + "…"
    if place.startswith(("page", "slide")) or at >= len(lines) or name.lower().endswith((".docx", ".odt", ".html", ".htm", ".eml", ".rtf")):      # a line number helps only where a program shows one
        return part, place
    return part, ", ".join(x for x in (place, f"{'row' if place.startswith('sheet') else 'line'} {lines[at]}") if x)


class Finder:
    def __init__(self, state: dict | None = None, db: Path = DB, now=time.time, embed=None, reader=None, show=None) -> None:
        self.state, self.path, self.now, self._embed, self._reader, self._show = state if state is not None else {}, Path(db), now, embed, reader, show
        self.lock, self.conn = threading.Lock(), None
        self.run = {"busy": False, "done": 0, "all": 0, "step": "", "file": ""}
        self.halt, self.task, self.round, self.using = threading.Event(), None, threading.Lock(), None
        self.why = ""
        if self.path.exists():
            try:
                self._open()
            except sqlite3.DatabaseError as e:
                if type(e) is not sqlite3.DatabaseError:                    # only locked: not broken
                    raise
                self.aside()                                                # and the powers beside it go on

    def aside(self) -> None:
        """The damaged index is put aside, and a new one can start."""
        self.stop()
        with self.round, self.lock:
            if self.conn is not None:
                self.conn.close()
                self.conn = None
            put_aside(self.path)
            self.why = "the index was damaged and was put aside. Pick your folders again"

    def _open(self) -> sqlite3.Connection:
        if self.conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(str(self.path), check_same_thread=False)
            try:
                c.executescript("""PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS folder (path TEXT PRIMARY KEY, name TEXT);
                CREATE TABLE IF NOT EXISTS file (id INTEGER PRIMARY KEY, path TEXT UNIQUE, folder TEXT, name TEXT, size INTEGER, mtime REAL, state TEXT);
                CREATE TABLE IF NOT EXISTS passage (id INTEGER PRIMARY KEY, file INTEGER, place TEXT, text TEXT, lines TEXT);
                CREATE INDEX IF NOT EXISTS p_file ON passage(file);
                CREATE TABLE IF NOT EXISTS vec (id INTEGER PRIMARY KEY, model TEXT, v BLOB);
                CREATE TABLE IF NOT EXISTS conf (k TEXT PRIMARY KEY, x TEXT);""")
                # porter: "invoices" finds "invoice". Mn and Mc keep the vowel signs of Indian scripts inside their words (https://www.sqlite.org/fts5.html#unicode61_tokenizer)
                c.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(text, name, tokenize="porter unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'")""")
                c.commit()
            except sqlite3.Error:
                c.close()                                                   # lets go of the file
                raise
            self.conn = c
        return self.conn

    def folders(self) -> list[dict]:
        if self.conn is None:
            return []
        with self.lock:
            return [{"path": p, "name": n} for p, n in self.conn.execute("SELECT path, name FROM folder ORDER BY name")]

    def pick(self, folder: str) -> dict:
        folder = str(folder or "").strip().strip('"')
        no = fits(folder)
        if no:
            return {"ok": False, "error": no}
        p = str(Path(folder).resolve())
        have = [f["path"] for f in self.folders()]
        if len(have) >= MOST_FOLDERS:
            return {"ok": False, "error": f"{MOST_FOLDERS} folders are the limit"}
        if any(p == h or Path(h) in Path(p).parents for h in have):
            return {"ok": False, "error": "this folder is searched already"}
        with self.lock:
            c = self._open()
            for h in have:
                if Path(p) in Path(h).parents:
                    c.execute("DELETE FROM folder WHERE path=?", (h,))                   # the bigger folder contains it
            c.execute("INSERT OR REPLACE INTO folder VALUES (?,?)", (p, Path(p).name))
            c.commit()
        return {"ok": True, "folder": {"path": p, "name": Path(p).name}}

    def _drop(self, c, ids: list[int]) -> None:
        for i in range(0, len(ids), 400):
            some = ids[i:i + 400]
            q = ",".join("?" * len(some))
            for t in ("words", "vec"):
                c.execute(f"DELETE FROM {t} WHERE {'rowid' if t == 'words' else 'id'} IN (SELECT id FROM passage WHERE file IN ({q}))", some)
            c.execute(f"DELETE FROM passage WHERE file IN ({q})", some)
            c.execute(f"DELETE FROM file WHERE id IN ({q})", some)

    def leave(self, folder: str) -> dict:
        """A folder is taken away, and everything read from it with it. Runs in a thread: it waits for the end of a round."""
        self.stop()
        with self.round, self.lock:
            if self.conn is None or not self.conn.execute("DELETE FROM folder WHERE path=?", (folder,)).rowcount:
                return {"ok": False, "error": "this folder is not in the list"}
            left = [p for p, in self.conn.execute("SELECT path FROM folder")]
            self._drop(self.conn, [i for i, p in self.conn.execute("SELECT id, path FROM file") if not any(Path(f) in Path(p).parents for f in left)])
            self.conn.execute("INSERT INTO words(words) VALUES ('optimize')")          # deleted words stay in the index until it is merged (https://www.sqlite.org/fts5.html#the_optimize_command)
            self.conn.commit()
            self.conn.execute("VACUUM")                                                # and deleted lines in free pages and in f.db-wal until those are written anew
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        return {"ok": True}

    def forget(self) -> dict:
        self.stop()
        with self.round, self.lock:
            if self.conn is not None:
                self.conn.close()
                self.conn = None
            drop_database(self.path)
            self.why = ""
        return {"ok": True}

    # ── reading everything ──
    def index(self) -> dict:
        """One round over all folders: new and changed files are read, gone ones forgotten. Runs in a thread."""
        with self.round:
            return self._index()

    def _index(self) -> dict:
        self.halt.clear()
        self.run = {"busy": True, "done": 0, "all": 0, "step": "looking for files", "file": ""}
        reader, own, seen, todo = self._reader or Reader(), self._reader is None, set(), []
        self.using, self.why = reader, ""
        try:
            with self.lock:
                have = {p: (i, s, m, st) for i, p, s, m, st in self._open().execute("SELECT id, path, size, mtime, state FROM file")}
            pdf = importlib.util.find_spec("pypdfium2") is not None
            for f in self.folders():
                for path, size, mtime, st in walk(f["path"], self.halt.is_set):
                    if len(seen) >= MOST_FILES:
                        self.why = f"{MOST_FILES:,} files are the limit. The rest was left out"
                        break
                    if st == "private":                                      # counted, but its name is not written down
                        path = "private:" + hashlib.sha1(path.encode("utf-8", "replace")).hexdigest()
                    if path in seen:
                        continue
                    seen.add(path)
                    old = have.get(path)
                    if not old or old[1] != size or abs(old[2] - mtime) > 1 or st != old[3] and (st or old[3] in ("private", "cloud", "big", "picture")) or old[3] == "pdf" and pdf:
                        todo.append((path, f["path"], size, mtime, st, old[0] if old else None))
            if self.halt.is_set():
                return {"ok": False, "error": "stopped"}
            self.run.update(all=len(todo), step="reading")
            with self.lock:
                self._drop(self.conn, [v[0] for p, v in have.items() if p not in seen])
                self.conn.commit()
            for path, folder, size, mtime, st, old in todo:
                if self.halt.is_set():
                    return {"ok": False, "error": "stopped"}
                self.run["file"] = "" if st else Path(path).name
                d = {"state": st, "passages": []} if st else reader.read(path)
                if self.halt.is_set():
                    return {"ok": False, "error": "stopped"}
                with self.lock:
                    c = self.conn
                    if old:
                        self._drop(c, [old])
                    fid = c.execute("INSERT OR REPLACE INTO file (path, folder, name, size, mtime, state) VALUES (?,?,?,?,?,?)", (path, folder, "" if st == "private" else Path(path).name, size, mtime, d["state"])).lastrowid
                    for where, text, lines in d["passages"]:
                        pid = c.execute("INSERT INTO passage (file, place, text, lines) VALUES (?,?,?,?)", (fid, where, text, json.dumps(lines))).lastrowid
                        c.execute("INSERT INTO words (rowid, text, name) VALUES (?,?,?)", (pid, text, re.sub(r"[_\-.]+", " ", Path(path).stem)))
                    c.commit()
                self.run["done"] += 1
            with self.lock:
                self.conn.execute("INSERT OR REPLACE INTO conf VALUES ('looked', ?)", (str(self.now()),))
                self.conn.commit()
            return {"ok": True, "read": self.run["done"]}
        finally:
            self.using = None
            if own:
                reader.close()
            self.run.update(busy=False, step="", file="")

    async def go(self) -> dict:
        """Read what is new, then give the passages their meaning, when a local model is there."""
        if self.task is not None and not self.task.done():
            return {"ok": False, "error": "it is reading already"}
        if not self.folders():
            return {"ok": False, "error": "pick a folder first"}
        self.run = {"busy": True, "done": 0, "all": 0, "step": "looking for files", "file": ""}

        async def work():
            try:
                if (await asyncio.to_thread(self.index)).get("ok"):
                    await self.meanings()
            except Exception as e:
                self.why = "the index could not be written"
                print(f"[finder] {type(e).__name__}")
            finally:
                self.run["busy"] = False
                if self.state.get("hub"):
                    await self.state["hub"].broadcast({"type": "intelligence", "what": "find"})
        self.task = asyncio.create_task(work())
        return {"ok": True}

    def stop(self) -> bool:
        """EMERGENCY STOP reaches it too (talk.stop_everything)."""
        was = self.run["busy"]
        self.halt.set()
        p = getattr(self.using, "p", None)
        if p is not None:
            try:
                p.kill()                                                       # do not wait for a file that takes long
            except OSError:
                pass
        return was

    async def _vectors(self, texts: list[str], ask: bool):
        """(model, vectors) from an embedding model on this very computer, or None. A cloud model or another machine is never asked."""
        try:
            if self._embed is not None:
                return await self._embed(texts, ask)
            hub = getattr(self.state.get("agentos"), "hub", None)
            got = hub.embedder(False) if hub is not None else None
            if not got or not re.match(r"https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::|/|$)", str(getattr(got[0], "root", "") or getattr(got[0], "base_url", ""))):
                return None
            v = await got[0].embed(got[1].model, [spoken(got[1].model, t[:3000], ask) for t in texts], timeout=60)
            return (got[1].model, v) if v and len(v) == len(texts) else None
        except Exception:
            return None

    async def meanings(self) -> int:
        n = 0
        first = await self._vectors(["test"], True)
        if not first:
            return 0
        self.run.update(busy=True, step="learning what the passages mean", done=0)
        while not self.halt.is_set() and self.conn is not None:
            def next_ones():
                with self.lock:
                    if self.conn is None:
                        return [], 0
                    left = self.conn.execute("SELECT COUNT(*) FROM passage p LEFT JOIN vec v ON v.id=p.id AND v.model=? WHERE v.id IS NULL", (first[0],)).fetchone()[0]
                    return self.conn.execute("SELECT p.id, f.name, p.text FROM passage p JOIN file f ON f.id=p.file LEFT JOIN vec v ON v.id=p.id AND v.model=? WHERE v.id IS NULL LIMIT 16", (first[0],)).fetchall(), left
            rows, left = await asyncio.to_thread(next_ones)
            if not rows:
                break
            self.run["all"] = n + left
            got = await self._vectors([f"{name}\n{text}" for _, name, text in rows], False)
            if not got:
                break

            def keep():
                with self.lock:
                    if self.conn is not None:
                        self.conn.executemany("INSERT OR REPLACE INTO vec VALUES (?,?,?)", [(r[0], got[0], array.array("f", v).tobytes()) for r, v in zip(rows, got[1])])
                        self.conn.commit()
            await asyncio.to_thread(keep)
            n += len(rows)
            self.run["done"] = n
        return n

    # ── finding ──
    def _by_words(self, q: str, most: int) -> list[tuple]:
        out, seen = [], set()
        with self.lock:
            for every in (True, False):
                fq = query(q, every)
                if not fq or len(out) >= 4:
                    break
                for r in self.conn.execute("SELECT rowid, highlight(words, 0, char(2), char(3)) FROM words WHERE words MATCH ? ORDER BY bm25(words, 1.0, 2.5) LIMIT ?", (fq, most)):
                    if r[0] not in seen:
                        seen.add(r[0])
                        out.append((r[0], r[1], every))
        return out

    async def search(self, q: str, most: int = 12) -> dict:
        q, t0 = re.sub(r"\s+", " ", str(q or "")).strip()[:200], time.perf_counter()
        if len(q) < 2:
            return {"ok": False, "error": "type a word", "hits": []}
        if self.conn is None or not self.folders():
            return {"ok": False, "error": "pick a folder first", "hits": []}
        words = await asyncio.to_thread(self._by_words, q, 40)
        near, model = [], ""
        with self.lock:
            some = self.conn.execute("SELECT 1 FROM vec LIMIT 1").fetchone()
        if some:
            got = await self._vectors([q], True)
            if got:
                model = got[0]

                def closest():
                    with self.lock:
                        rows = self.conn.execute("SELECT id, v FROM vec WHERE model=?" + ("" if importlib.util.find_spec("numpy") else f" AND id IN ({','.join(str(int(w[0])) for w in words)})"), (model,)).fetchall()
                    return _nearest([float(x) for x in got[1][0]], rows, 24)
                near = await asyncio.to_thread(closest)
                near = [x for x in near if x[1] >= .5 and x[1] >= near[0][1] - .1]
        rank: dict[int, float] = {}
        for lst in ([w[0] for w in words], [n[0] for n in near]):
            for i, pid in enumerate(lst):
                rank[pid] = rank.get(pid, 0) + 1 / (60 + i)
        snip, meant = {w[0]: w[1] for w in words}, {n[0] for n in near}
        ids = sorted(rank, key=lambda i: -rank[i])[:120]

        def rows():
            with self.lock:
                got = {r[0]: r for r in self.conn.execute(f"SELECT p.id, p.place, p.text, f.id, f.name, f.path, f.folder, f.mtime, p.lines FROM passage p JOIN file f ON f.id=p.file WHERE p.id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
                return got, self.conn.execute("SELECT COUNT(*) FROM file WHERE state='ok'").fetchone()[0]
        got, files = await asyncio.to_thread(rows)
        hits, per = [], {}
        for i in ids:
            r = got.get(i)
            if r is None or per.get(r[3], 0) >= 2:
                continue
            per[r[3]] = per.get(r[3], 0) + 1
            rel = os.path.dirname(os.path.relpath(r[5], os.path.dirname(r[6]))) if r[5].startswith(r[6]) else ""
            mark, where = _cut(snip.get(i, r[2]), r[1], json.loads(r[8] or "[]"), r[4])
            hits.append({"id": i, "name": r[4], "folder": " / ".join(re.split(r"[\\/]", rel)), "where": where, "mark": mark, "text": r[2], "changed": r[7], "by": "both" if i in snip and i in meant else "words" if i in snip else "meaning"})
            if len(hits) >= max(1, min(most, 40)):
                break
        if self.now() - self.looked() > STALE and not self.run["busy"]:
            await self.go()                                                                       # files change; this answer does not wait for them
        return {"ok": True, "q": q, "hits": hits, "files": files, "ms": round((time.perf_counter() - t0) * 1000), "model": model, "limit": LIMIT}

    def looked(self) -> float:
        if self.conn is None:
            return 0
        with self.lock:
            r = self.conn.execute("SELECT x FROM conf WHERE k='looked'").fetchone()
        return float(r[0]) if r else 0

    def public(self) -> dict:
        out = {"ok": True, "folders": self.folders(), "run": dict(self.run), "looked": self.looked() or None, "why": self.why, "limit": LIMIT, "files": 0, "passages": 0, "left": {}, "meaning": 0}
        if self.conn is not None:
            with self.lock:
                by = dict(self.conn.execute("SELECT state, COUNT(*) FROM file GROUP BY state"))
                out["passages"], out["meaning"] = self.conn.execute("SELECT COUNT(*) FROM passage").fetchone()[0], self.conn.execute("SELECT COUNT(*) FROM vec").fetchone()[0]
                per = dict(self.conn.execute("SELECT folder, COUNT(*) FROM file WHERE state='ok' GROUP BY folder"))
            out["files"] = by.pop("ok", 0)
            out["left"] = by
            for f in out["folders"]:
                f["files"] = per.get(f["path"], 0)
        return out

    def reveal(self, pid: int) -> dict:
        """Show the file in its folder. BUCS opens the folder, never the file."""
        with self.lock:
            r = self.conn.execute("SELECT f.path FROM passage p JOIN file f ON f.id=p.file WHERE p.id=?", (int(pid),)).fetchone() if self.conn is not None else None
        if not r or not os.path.isfile(r[0]):
            return {"ok": False, "error": "this file is not there any more"}
        if self._show is not None:
            self._show(r[0])
        elif os.name == "nt":
            subprocess.Popen(f'explorer /select,"{r[0]}"')                                         # noqa: S603 (a path from the index; Windows allows no quote in it)
        else:
            subprocess.Popen(["open", "-R", r[0]] if sys.platform == "darwin" else ["xdg-open", os.path.dirname(r[0])])
        return {"ok": True}


def get(state: dict) -> Finder:
    if state.get("finder") is None:
        state["finder"] = Finder(state)
    return state["finder"]


if __name__ == "__main__" and "--read" in sys.argv:
    _worker()
