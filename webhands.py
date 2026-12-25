"""WEB HANDS · BUCS works in web pages for you (v10). Windows, macOS and Linux.

The add-on "Browser hands" is Microsoft's Playwright MCP (Apache-2.0). It drives the Chrome or Edge that is already installed,
in a window and a profile of its own, and describes a page as a list of real controls. This module gives it to the engine
behind COMPUTER USE as a second pair of hands, so one planner, one approval gate, one PAUSE and one STOP serve both. Your own
mouse and keyboard stay free: you can go on working while it works, or do a step in its window yourself.

What Playwright MCP says about itself is taken seriously: it is not a security boundary. So these locks are here:
* What is typed into password, card-number and one-time-code fields never leaves this module. (The page description contains
  it in plain text; found while testing.) BUCS never fills such a field: the operator does that in the window.
* BUCS's own pages are never opened or read, so the agent cannot reach its own YES button. Addresses inside the home or office
  network are opened only when the operator's task names them.
* Of its tools only the ones for reading, clicking, typing and tabs are used. No script written by an AI ever runs.
* The program gets a clean environment without BUCS's keys. STOP leaves the window open, as it is, for the operator.
"""

from __future__ import annotations

import asyncio
import difflib
import ipaddress
import json
import os
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import addons
import computeruse_core as core

ROOT = Path(__file__).parent
HOME = ROOT / ".update" / "webhands"
ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
       "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "USERNAME", "USER", "LANG", "LC_ALL", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
       "DBUS_SESSION_BUS_ADDRESS"}
ROLES = {"button": "button", "link": "link", "textbox": "field", "searchbox": "field", "combobox": "list", "checkbox": "checkbox", "switch": "checkbox", "radio": "option",
         "tab": "tab", "menuitem": "menu", "menuitemcheckbox": "menu", "menuitemradio": "menu", "option": "item", "treeitem": "item", "slider": "slider", "spinbutton": "number"}
KEYS = {"ctrl": "Control", "alt": "Alt", "shift": "Shift", "win": "Meta", "command": "Meta", "option": "Alt", "enter": "Enter", "esc": "Escape", "tab": "Tab", "space": "Space",
        "backspace": "Backspace", "delete": "Delete", "home": "Home", "end": "End", "pageup": "PageUp", "pagedown": "PageDown", "up": "ArrowUp", "down": "ArrowDown",
        "left": "ArrowLeft", "right": "ArrowRight", "insert": "Insert"}
# BUCS's own fixed question to the page, in every frame: what stands in secret fields. The answer is only used to blank it out.
SECRETS = """async (page) => { const out = []; for (const f of page.frames()) { try { out.push(...await f.$$eval(
 'input[type=password], input[autocomplete^="cc-"], input[autocomplete="one-time-code"], input[autocomplete$="password"]', a => a.map(e => e.value).filter(Boolean))) } catch (e) {} } return out }"""
KIND = "(e) => [e.type || '', e.getAttribute('autocomplete') || '']"
# The element with the cursor, through the inner pages of components; an inner frame stays "unknown"
CURSOR = """() => { let e = document.activeElement; while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
if (!e || e === document.body || e === document.documentElement) return {kind: "page", name: ""};
const t = e.tagName.toLowerCase(), y = (e.type || "").toLowerCase(), r = e.getAttribute("role") || "", l = e.labels && e.labels[0] ? e.labels[0].innerText : "";
const kind = t === "iframe" ? "unknown" : t === "select" ? "list" : ["button", "submit", "reset", "image"].includes(y) || t === "button" || r === "button" ? "button" : ["checkbox", "radio"].includes(y) ? "checkbox" :
  t === "a" || r === "link" ? "link" : t === "input" || t === "textarea" || e.isContentEditable || ["textbox", "searchbox", "combobox"].includes(r) ? (y === "password" ? "password" : "field") : "item";
const name = e.getAttribute("aria-label") || l || e.placeholder || (kind === "field" ? e.name || e.id || "" : (kind === "button" && t === "input" ? e.value : e.innerText) || "");
return {kind, name: ((y === "search" || r === "searchbox" ? "search " : "") + name).replace(/\\s+/g, " ").trim().slice(0, 120)}; }"""
SECRET_NAME = re.compile(r"\b(?:password|passcode|passphrase|pin|cvv|cvc|otp|one[- ]time|verification code|security code|card number|secret|api key|token)\b", re.I)
_KEY = re.compile(r'^(?P<role>[\w/-]+)(?: "(?P<name>(?:[^"\\]|\\.)*)")?(?P<attrs>(?: \[[^\]]*\])*)$')
_TAB = re.compile(r"^- (\d+): (\(current\) )?\[(.*)\]\((.*)\)\s*$", re.M)
_MODAL = re.compile(r'\["(\w+)" dialog with message "(.*?)"\]: can be handled', re.S)


def channel() -> str | None:
    """The installed browser Playwright can drive."""
    pf = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for name, win, mac, linux in (("chrome", r"Google\Chrome\Application\chrome.exe", "/Applications/Google Chrome.app", ("google-chrome", "google-chrome-stable")),
                                  ("msedge", r"Microsoft\Edge\Application\msedge.exe", "/Applications/Microsoft Edge.app", ("microsoft-edge", "microsoft-edge-stable"))):
        if any(p and (Path(p) / win).is_file() for p in pf) or Path(mac).is_dir() or any(shutil.which(x) for x in linux):
            return name
    return None


def ready() -> tuple[bool, str]:
    if not addons.installed("browser"):
        return False, "add “Browser hands” in the add-ons first"
    if addons.node()[0] is None:
        return False, "Node.js 20 or newer is needed (nodejs.org)"
    if channel() is None:
        return False, "Google Chrome or Microsoft Edge is needed"
    return True, ""


def inside(host: str) -> bool:
    """An address of this computer or of the network around it."""
    h = (host or "").strip("[]").lower()
    try:
        return not ipaddress.ip_address(h).is_global
    except ValueError:
        return "." not in h or h.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".home.arpa", ".intranet", ".corp"))


# ═══ READING A PAGE ══════════════════════════════════════════════════════════

def _unquote(v: str) -> str:
    v = v.strip()
    if v[:1] == '"':
        try:
            return str(json.loads(v))
        except ValueError:
            return v.strip('"')
    return v[1:-1].replace("''", "'") if len(v) > 1 and v[0] == v[-1] == "'" else v


def nodes(text: str) -> list[dict]:
    """The lines of a Playwright page description: depth, role, name, attributes, text."""
    out = []
    for raw in text.splitlines():
        m = re.match(r"^(\s*)- (.*)$", raw)
        if not m:
            continue
        body, val = m[2], ""
        if body[:1] == "'":                                   # YAML quotes a line that has a colon in its name
            q = re.match(r"^'((?:[^']|'')*)'(?::\s*(.*))?$", body)
            if not q:
                continue
            body, val = q[1].replace("''", "'"), q[2] or ""
        else:
            k = re.match(r'^([\w/-]+(?: "(?:[^"\\]|\\.)*")?(?: \[[^\]]*\])*)(?::(?:\s+(.*))?)?$', body)
            if not k:
                continue
            body, val = k[1], k[2] or ""
        k = _KEY.match(body)
        if not k:
            continue
        attrs = dict((a.partition("=")[0], a.partition("=")[2] or True) for a in re.findall(r"\[([^\]]*)\]", k["attrs"] or ""))
        out.append({"depth": len(m[1]) // 2, "role": k["role"], "name": _unquote(f'"{k["name"]}"') if k["name"] else "", "attrs": attrs, "text": _unquote(val)})
    return out


def page(text: str, secrets: list[str] | None = None) -> tuple[list[dict], list[str]]:
    """(controls with their Playwright refs, the words on the page)."""
    from computeruse_core import PLAIN
    from reflex import norm
    ns, items, words, order = nodes(text), [], [], []
    hide = [s for s in secrets or [] if s]

    def clean(v: str) -> str:
        if any(v == s or s.startswith(v) for s in hide if v):
            return "(hidden)"
        for s in hide:
            if len(s) > 3:
                v = v.replace(s, "(hidden)")
        return v
    for i, n in enumerate(ns):
        role, a = n["role"], n["attrs"]
        kids = []
        for k in ns[i + 1:]:
            if k["depth"] <= n["depth"]:
                break
            kids.append(k)
        kind = ROLES.get(role)
        if role == "option" and any(p["role"] == "combobox" for p in _parents(ns, i)):
            continue
        if not kind and a.get("cursor") == "pointer" and "ref" in a and not any(k["role"] in ROLES for k in kids) and not any(p["role"] in ROLES for p in _parents(ns, i)):
            kind = "item"                                     # a clickable box that is no real button
            n["name"] = n["name"] or n["text"] or " ".join(k["name"] or k["text"] for k in kids if k["role"] != "/url")[:120]
        if kind and "ref" in a and not a.get("disabled"):
            it = {"ref": a["ref"], "kind": kind, "name": clean(re.sub(r"\s+", " ", n["name"] or (n["text"] if kind not in ("field", "number", "slider") else "")).strip())[:160]}
            if role == "combobox":
                opts = [k["name"] for k in kids if k["role"] == "option"]
                if opts:
                    it["options"], it["value"] = opts[:200], next((k["name"] for k in kids if k["role"] == "option" and k["attrs"].get("selected")), "")
                else:
                    it["kind"], it["value"] = "field", clean(n["text"])
            elif kind in ("field", "number", "slider"):
                it["value"] = clean(n["text"])
            if it.get("value") and SECRET_NAME.search(it["name"]):
                it["value"] = "(hidden)"
            if kind == "checkbox" or role == "radio":
                it["on"] = bool(a.get("checked"))
            elif role in ("tab", "option", "treeitem"):
                it["on"] = bool(a.get("selected"))
            elif a.get("pressed"):
                it["on"] = True
            if a.get("active"):
                it["focus"] = True
            if PLAIN.match(norm(it["name"])):
                it["near"] = " ".join(w for w in order[-14:] if len(w.split()) > 2 or w[-1:] in "?!")[:500]
            if it["name"] or it["kind"] in ("field", "list"):
                items.append(it)
            if kind == "link" and not n["name"] and n["text"]:
                order.append(clean(n["text"]))
        elif role != "/url":
            w = clean(re.sub(r"\s+", " ", " ".join(x for x in (n["name"], n["text"]) if x)).strip())
            if w and w not in words:
                words.append(w[:600])
                order.append(w[:300])
    return items, words


def _parents(ns: list[dict], i: int):
    d = ns[i]["depth"]
    for k in range(i - 1, -1, -1):
        if ns[k]["depth"] < d:
            d = ns[k]["depth"]
            yield ns[k]


# ═══ THE HANDS ═══════════════════════════════════════════════════════════════

class WebHands:
    """Speaks the same small language as reflex.Hands (windows, read, act, type, keys, url), so the engine treats a page like a window."""
    web = True

    def __init__(self, port: int = 0, *args: str) -> None:
        self.port, self.args = port, args
        self.proc, self.n = None, 0
        self.lock = asyncio.Lock()
        self.used = 0.0
        self.task = ""                                        # the operator's words: hosts named there may be local ones
        self.refs: dict[int, dict] = {}
        self.numbers: dict[str, int] = {}
        self.tabs: list[dict] = []
        self.modal: dict | None = None
        self.files: list[str] = []
        self.public: dict[str, bool] = {}

    # ── the program ──
    async def _start(self) -> None:
        ok, why = ready()
        if not ok:
            raise ConnectionError(why)
        out = HOME / "out"
        out.mkdir(parents=True, exist_ok=True)
        own = ";".join(f"http://{h}:{self.port}" for h in ("127.0.0.1", "localhost")) if self.port else ""
        args = [addons.node()[0], str(addons.folder("browser") / "node_modules" / "@playwright" / "mcp" / "cli.js"), "--browser", channel(), "--snapshot-mode", "none",
                "--codegen", "none", "--timeout-settle", "0", "--timeout-navigation", "30000", "--image-responses", "omit", "--no-webmcp", "--output-dir", str(out),
                *(["--blocked-origins", own] if own else []), *(self.args or ("--user-data-dir", str(HOME / "profile")))]
        self.proc = await asyncio.create_subprocess_exec(*args, cwd=str(out), env={k: v for k, v in os.environ.items() if k.upper() in ENV}, stdin=asyncio.subprocess.PIPE,
                                                         stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=1 << 25,
                                                         creationflags=0x08000000 if os.name == "nt" else 0)
        self.numbers.clear()
        self.tabs, self.modal = [], None
        await self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bucs", "version": "10"}}, 30)
        self.proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')

    async def _rpc(self, method: str, params: dict, wait: float) -> dict:
        self.n += 1
        i = self.n
        self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n").encode())
        await self.proc.stdin.drain()
        while True:
            raw = await asyncio.wait_for(self.proc.stdout.readline(), wait)
            if not raw:
                raise ConnectionError("the browser program stopped")
            m = json.loads(raw)
            if m.get("id") == i:                              # answers to a stopped step are passed over
                return m

    async def tool(self, name: str, wait: float = 40, **a) -> tuple[bool, str]:
        async with self.lock:
            self.used = time.time()
            if self.proc is None or self.proc.returncode is not None:
                await self._start()
            m = await self._rpc("tools/call", {"name": name, "arguments": a}, wait)
        r = m.get("result") or {}
        text = "\n".join(c.get("text", "") for c in r.get("content") or [] if c.get("type") == "text") or str((m.get("error") or {}).get("message", ""))
        d = _MODAL.search(text)
        self.modal = {"kind": d[1], "text": d[2]} if d else {"kind": "file", "text": ""} if "[File chooser]" in text else None
        for f in re.findall(r"[Dd]ownloaded file ([^\n]+)", text):
            self.files.append(f.strip()[:300])
        return not (r.get("isError") or "error" in m), text

    async def ask(self, op: str, wait: float = 40, **kw) -> dict:
        try:
            return await getattr(self, "_" + op)(**kw)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "the page does not answer"}
        except (ConnectionError, OSError) as e:
            self.close()
            return {"ok": False, "error": str(e)[:200] or "the browser program stopped"}

    async def apps(self) -> list[dict]:
        return []

    def close(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
        self.proc = None

    # ── tabs ──
    async def _windows(self) -> dict:
        if self.modal is None:
            _, text = await self.tool("browser_tabs", action="list")
            old = len(self.tabs)
            self.tabs = [{"hwnd": int(i) + 1, "title": t or u, "url": u, "app": urlsplit(u).hostname or "browser", "front": bool(cur), "small": False} for i, cur, t, u in _TAB.findall(text)]
            if old and len(self.tabs) > old:                  # the page opened a new tab: go there, as a person would
                await self.tool("browser_tabs", action="select", index=len(self.tabs) - 1)
                for t in self.tabs:
                    t["front"] = t is self.tabs[-1]
        return {"windows": self.tabs or [{"hwnd": 1, "title": "New tab", "url": "about:blank", "app": "browser", "front": True, "small": False}]}

    async def _bring(self, hwnd: int = 1, **_) -> dict:
        cur = next((t["hwnd"] for t in self.tabs if t["front"]), None)
        if self.tabs and cur != hwnd and self.modal is None:
            ok, text = await self.tool("browser_tabs", action="select", index=hwnd - 1)
            if not ok:
                return {"ok": False, "error": plain(text)}
            for t in self.tabs:
                t["front"] = t["hwnd"] == hwnd
        return {"ok": True}

    async def _front(self, **_) -> dict:
        return {"ok": True}

    async def _cursor(self, hwnd: int = 0, **_) -> dict:
        tab = next((t for t in self.tabs if t["front"]), None) or {"hwnd": 1, "title": "", "app": "browser"}
        here = {"hwnd": tab["hwnd"], "title": tab["title"], "app": tab["app"]}
        if self.modal:
            return {**here, "kind": "button", "name": "OK", "near": self.modal["text"]}
        ok, text = await self.tool("browser_evaluate", function=CURSOR)
        try:
            m = json.loads(re.search(r"\{.*?\}", text, re.S)[0]) if ok else {}
        except (TypeError, ValueError):
            m = {}
        return {**here, "kind": str(m.get("kind") or "unknown"), "name": str(m.get("name") or "")[:120]}

    def _moved(self, n: int) -> None:
        """After a step the cursor is in this control: typing goes there, not to where it was when the page was read."""
        for k, i in self.refs.items():
            i.pop("focus", None)
            if k == n:
                i["focus"] = True

    # ── reading ──
    async def _hidden(self) -> list[str]:
        ok, text = await self.tool("browser_run_code_unsafe", code=SECRETS)
        m = re.search(r"### Result\s*\n(\[.*?\])\s*(?:\n###|$)", text, re.S)
        if ok and m:
            return [str(x) for x in json.loads(m[1])]
        if self.modal is None:
            raise ConnectionError("the page could not be checked for passwords, so it was not read")
        return []

    async def off_limits(self, url: str) -> str | None:
        """Why this address is not for the agent, or None."""
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        if url in ("", "about:blank") or url.startswith("chrome-error:"):
            return None
        if u.scheme not in ("http", "https") or not host:
            return "only web pages are opened"
        if self.port and u.port == self.port and inside(host):
            return "that is BUCS itself; the agent never uses its own controls"
        if re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-])", self.task, re.I):
            return None
        if host not in self.public:
            import talk
            self.public[host] = not inside(host) and bool(await talk._public(host))
        return None if self.public[host] else "that address is inside the local network and the task does not name it"

    async def _read(self, hwnd: int = 0, **_) -> dict:
        t0 = time.perf_counter()
        tab = next((t for t in self.tabs if t["hwnd"] == hwnd), None) or next((t for t in self.tabs if t["front"]), None)
        if tab and not tab["front"]:
            await self._bring(tab["hwnd"])
        if self.modal:
            return self._dialog(tab)
        try:
            before = await self._hidden()
            ok, text = await self.tool("browser_snapshot")
            after = await self._hidden() if ok else []
        except ConnectionError as e:
            if self.modal:
                return self._dialog(tab)
            return {"error": str(e)}
        if self.modal:
            return self._dialog(tab)
        if not ok:
            return {"error": plain(text), "title": "", "app": "browser"}
        url = (re.search(r"^- Page URL: (\S+)", text, re.M) or [0, ""])[1]
        title = (re.search(r"^- Page Title: (.*)$", text, re.M) or [0, ""])[1].strip()
        why = await self.off_limits(url)
        if why:
            await self.tool("browser_navigate", url="about:blank")
            return {"error": why, "title": "", "app": "browser", "final": True}
        body = (re.search(r"```yaml\n(.*?)\n?```", text, re.S) or [0, ""])[1]
        items, words = page(body, before + after)
        self.refs = {}
        for it in items:
            it["id"] = self.numbers.setdefault(it["ref"], len(self.numbers) + 1)
            it["rect"] = [0, 0, 1, 1]
            self.refs[it["id"]] = it
        return {"hwnd": tab["hwnd"] if tab else 1, "title": title or url, "app": urlsplit(url).hostname or "browser", "url": url, "items": items, "words": words,
                "popup": False, "ms": round((time.perf_counter() - t0) * 1000)}

    def _dialog(self, tab: dict | None) -> dict:
        m = self.modal
        if m["kind"] == "file":
            items = [{"kind": "button", "name": "Cancel", "ref": "no"}]
            words = ["The page wants a file. BUCS does not choose files in the browser: ask the operator."]
        else:
            items = [{"kind": "button", "name": "OK", "ref": "yes", "near": m["text"]}] + ([{"kind": "button", "name": "Cancel", "ref": "no"}] if m["kind"] != "alert" else [])
            words = [m["text"]]
        self.refs = {}
        for it in items:
            it["id"], it["rect"] = self.numbers.setdefault("dialog-" + it["ref"], len(self.numbers) + 1), [0, 0, 1, 1]
            self.refs[it["id"]] = it
        return {"hwnd": tab["hwnd"] if tab else 1, "title": "Question from the page", "app": tab["app"] if tab else "browser", "url": "", "items": items, "words": words, "popup": True, "ms": 0}

    # ── acting ──
    async def _act(self, n: int, do: str, text: str = "", **_) -> dict:
        it = self.refs.get(n)
        if it is None:
            return {"ok": False, "error": "gone"}
        if it["ref"] in ("yes", "no"):                        # the page's own pop-up question
            kind = (self.modal or {}).get("kind")
            ok, res = await (self.tool("browser_file_upload") if kind == "file" else self.tool("browser_handle_dialog", accept=it["ref"] == "yes"))
            return self._done(ok, res)
        ref = {"target": it["ref"], "element": it["name"][:100] or it["kind"]}
        if do in ("set", "focus") and it["kind"] in ("field", "number"):
            ok, res = await self.tool("browser_evaluate", function=KIND, **ref)
            if not ok:
                return self._done(ok, res)
            if re.search(r'"password"|"cc-|one-time-code|-password"', res):
                return {"ok": False, "error": "this is a password, card or code field; only the operator fills it in"}
        if do in ("on", "off"):
            return {"ok": True} if it.get("on") == (do == "on") else self._done(*await self.tool("browser_click", **ref))
        if do == "set":
            r = self._done(*await self.tool("browser_type", text=text, **ref))
            if r["ok"]:
                self._moved(n)
            return r
        if do == "choose":
            opts = it.get("options") or []
            low = text.strip().lower()
            hit = next((o for o in opts if o.strip().lower() == low), None) or next((o for o in opts if low and low in o.lower()), None) or next(iter(difflib.get_close_matches(text, opts, 1, 0.8)), None)
            if opts and hit is None:
                return {"ok": False, "error": f"“{text}” is not in that list. It has: " + ", ".join(opts[:12])}
            if not opts:
                return {"ok": False, "error": "that list opens like a menu: press it, read again, then press the entry"}
            r = self._done(*await self.tool("browser_select_option", values=[hit], **ref))
            return {**r, "chosen": hit}
        r = self._done(*await self.tool("browser_click", **ref))
        if r["ok"] and it["kind"] in ("field", "number"):
            self._moved(n)
        return r

    def _done(self, ok: bool, text: str) -> dict:
        if ok:
            return {"ok": True}
        if "not found in the current page snapshot" in text or "Try capturing new snapshot" in text:
            return {"ok": False, "error": "gone"}
        return {"ok": False, "error": plain(text)}

    async def _type(self, text: str, **_) -> dict:
        it = next((i for i in self.refs.values() if i.get("focus") and i["kind"] in ("field", "number")), None)
        if it is None:
            return {"ok": False, "error": "no field has the cursor; use set with the number of the field"}
        ok, res = await self.tool("browser_evaluate", function=KIND, target=it["ref"], element="field")
        if not ok or re.search(r'"password"|"cc-|one-time-code|-password"', res):
            return self._done(ok, res) if not ok else {"ok": False, "error": "this is a password, card or code field; only the operator fills it in"}
        return self._done(*await self.tool("browser_type", target=it["ref"], element=it["name"][:100] or "field", text=text, slowly=True))

    async def _keys(self, keys: list[str], repeat: int = 1, **_) -> dict:
        if keys == ["alt", "left"]:
            return self._done(*await self.tool("browser_navigate_back"))
        if keys in (["f5"], ["ctrl", "r"]):
            url = next((t["url"] for t in self.tabs if t["front"]), "")
            return self._done(*await self.tool("browser_navigate", url=url)) if url else {"ok": True}
        name = "+".join(KEYS.get(k, k.upper() if re.fullmatch(r"f\d+", k) else k) for k in keys)
        for _ in range(max(1, min(20, repeat))):
            ok, res = await self.tool("browser_press_key", key=name)
            if not ok:
                return self._done(ok, res)
        return {"ok": True}

    async def _url(self, url: str, **_) -> dict:
        why = await self.off_limits(url)
        if why:
            return {"ok": False, "error": why}
        return self._done(*await self.tool("browser_navigate", url=url))


def plain(text: str) -> str:
    """The first useful line of a Playwright error."""
    t = re.sub(r"\x1b?\[\d+m|### \w+( \w+)?|Error: |browserBackend\.callTool: ", "", text)
    line = next((x.strip() for x in t.splitlines() if x.strip() and not x.strip().startswith(("- ", "Call log"))), "the page did not allow it")
    return line[:220]


# ── feature module ───────────────────────────────────────────────────────────
def hands(state: dict) -> WebHands:
    h = state.get("web_hands")
    if h is None:
        h = state["web_hands"] = WebHands(int(state.get("talk_port") or os.getenv("JARVIS_PORT", "8765")))
    return h


class Go(BaseModel):
    task: str


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]

    def deny(request: Request) -> JSONResponse | None:
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander role required"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "this works only on the computer BUCS runs on"}, status_code=403)
        return None

    @r.get("/api/webhands")
    async def wh_state():
        ok, why = ready()
        h = st.get("web_hands")
        return {"ok": True, "ready": ok, "why": why, "browser": {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}.get(channel() or ""),
                "running": bool(h and h.proc and h.proc.returncode is None), "tabs": len(h.tabs) if h else 0}

    @r.post("/api/webhands/open")
    async def wh_open(request: Request):
        """Show BUCS's browser window, for example so that the operator can sign in to a site there."""
        bad = deny(request)
        if bad:
            return bad
        ok, why = ready()
        if not ok:
            return JSONResponse({"ok": False, "error": why}, status_code=409)
        res = await hands(st).ask("url", url="about:blank") if not hands(st).tabs else await hands(st).ask("windows")
        await ctx["audit"]("webhands.open", "browser window")
        return {"ok": not res.get("error"), "error": res.get("error", "")}

    @r.post("/api/webhands/task")
    async def wh_task(g: Go, request: Request):
        bad = deny(request)
        if bad:
            return bad
        eng = st.get("computeruse")
        if eng is None:
            return JSONResponse({"ok": False, "error": "COMPUTER USE is not loaded"}, status_code=503)
        return await eng.submit_task(g.task, source="browser", hands="web")

    @r.post("/api/webhands/close")
    async def wh_close(request: Request):
        bad = deny(request)
        if bad:
            return bad
        h = st.get("web_hands")
        if h is not None and h.proc is not None:
            try:
                await asyncio.wait_for(h.tool("browser_close"), 6)
            except (asyncio.TimeoutError, ConnectionError, OSError):
                pass
            h.close()
        return {"ok": True}

    return r


def tools(state: dict) -> list:
    from agentos_tools import Tool

    async def go(a, t):
        eng = state.get("computeruse")
        if eng is None:
            return {"error": "COMPUTER USE is not loaded"}
        r = await eng.submit_task(str(a["goal"])[:1000], source="browser", hands="web")
        return {"started": True, "note": "BUCS works in its own browser window now and tells the operator when it finishes, asks or needs approval. Do not claim it is finished."} \
            if r.get("ok") else {"error": r.get("error", "refused")}
    return [Tool("browser_task", "Do something on a website in BUCS's own browser window: open pages, search, fill in forms, compare, collect information. Say the whole goal in one "
                 "sentence, with the site if the operator named one. The operator's mouse stays free.",
                 {"type": "object", "properties": {"goal": {"type": "string", "maxLength": 1000}}, "required": ["goal"]}, "action", go, available=ready)]


async def start(ctx) -> None:
    st = ctx["state"]

    async def let_go():
        h = st.pop("web_hands", None)
        if h is not None:
            h.close()
    addons.on_release(st, "browser", let_go)
    reg = getattr(st.get("agentos"), "tools", None)
    if reg is not None:
        for t in tools(st):
            reg.register(t)
    try:
        while True:
            await asyncio.sleep(60)
            h = st.get("web_hands")
            if h is not None and h.proc is not None and time.time() - h.used > 1800 and len(h.tabs) == 0:
                h.close()
    finally:
        await let_go()
