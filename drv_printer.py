"""PRINTERS over IPP, the standard every network printer of the last years speaks (RFC 8010, RFC 8011, PWG 5100.13, PWG 5100.14).

What it does: reads the state, the reasons ("out of paper", "a cover is open"), toner, paper trays, formats and jobs; prints a test page, typed text and files
(PDF, pictures, plain text); copies, colour, both sides, paper and quality as far as THIS printer offers them; stops BUCS's own jobs; makes the printer blink or beep.
After a print it asks the printer what became of the job and says that, not what it hopes.

What it can't: Office files (save them as PDF first), printers that speak only port 9100, SMB or a maker's own protocol, and printers that take none of PDF, JPEG and
PWG-Raster (a few take only Apple's URF). Port 9100 is only looked at, never written to: whatever is sent there comes out on paper.
A printer's own certificate is not checked (nobody signs those), so a password is sent only to the address in the own network that the owner typed.

Beyond the shared interface: question(d, key, value) says before a print how many pages and copies it will be, without talking to the printer (it may read the file: call it in a thread)."""

from __future__ import annotations

import asyncio
import base64
import binascii
import bisect
import datetime as dt
import io
import itertools
import re
import struct
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from devdrive import Trouble, control

IPP, IPPS, WEB, RAW = 631, 443, 80, 9100     # tests patch these. 631 is IPP's own port, with and without TLS: https://www.rfc-editor.org/rfc/rfc8010 section 4 and RFC 7472
# /ipp/print is the IPP Everywhere path (PWG 5100.14); Konica Minolta names /ipp (https://manuals.konicaminolta.eu/bizhub-750i-UD/EN/contents/id08-_104679250.html); the others are older habits
PATHS = ("/ipp/print", "/ipp", "/ipp/printer", "/ipp/port1", "/")
KNOCK, ASK, SEND, ALL, LOOK, STEP, LAST = 2.5, 4.0, 25.0, 38.0, 5.0, 0.4, 5.0     # seconds: is a port open, one question, one document, all documents of one order, how long BUCS watches a new job, how often, and how far that look may go past ALL
MAX_FILE, MAX_TEXT, MAX_PAGES, MAX_SINGLE, MAX_COPIES, MAX_DOTS = 60_000_000, 200_000, 100, 10, 20, 1_000_000_000     # MAX_DOTS: pages drawn as pictures, one byte a dot in the memory of this PC

NO_IPP = "This looks like a printer, but it does not offer IPP: switch on IPP in its network settings"
KINDS = {"printer": {"label": "Printer", "control": True, "icon": "printer", "pair": None,
                     "note": "Any network printer that speaks IPP (AirPrint and Mopria printers do). Only the address is needed. Add a user and password if the printer asks for a sign-in.",
                     "fields": [{"key": "host", "label": "IP / hostname", "type": "text", "required": True}, {"key": "port", "label": "Port (631)", "type": "number"},
                                {"key": "path", "label": "Path (/ipp/print, only if BUCS does not find it)", "type": "text"}, {"key": "user", "label": "User (optional)", "type": "text"},
                                {"key": "password", "label": "Password (optional)", "type": "password", "secret": True}]}}

# ── the IPP language: https://www.rfc-editor.org/rfc/rfc8010 section 3 ──
OPERATION, JOB, END, PRINTER, UNSUPPORTED = 1, 2, 3, 4, 5                                   # RFC 8010 3.5.1
INT, BOOL, ENUM, OCTETS, RANGE, TEXT, NAME, KEYWORD, URI, CHARSET, LANG, MIME = 0x21, 0x22, 0x23, 0x30, 0x33, 0x41, 0x42, 0x44, 0x45, 0x47, 0x48, 0x49     # RFC 8010 3.5.2
PRINT, CANCEL, JOB_ATTRS, JOBS, PRINTER_ATTRS, IDENTIFY = 0x02, 0x08, 0x09, 0x0A, 0x0B, 0x3C     # RFC 8011 5.4.15; Identify-Printer: PWG 5100.13 section 5.1
WAITS, HELD, WORKING, STUCK, CANCELED, ABORTED, DONE = 3, 4, 5, 6, 7, 8, 9                    # job-state, RFC 8011 table 15
_ids = itertools.count(1)


def encode(op: int, groups: list, version=(2, 0), rid: int = 1, doc: bytes = b"") -> bytes:
    """groups: [(group tag, [(value tag, name, value or list of values), …]), …]"""
    out = bytearray(struct.pack(">BBHI", *version, op, rid))
    for tag, attrs in groups:
        out.append(tag)
        for vt, name, val in attrs:
            for i, v in enumerate(val if isinstance(val, list) else [val]):
                b = (struct.pack(">i", v) if vt in (INT, ENUM) else bytes([1 if v else 0]) if vt == BOOL else struct.pack(">ii", *v) if vt == RANGE else v if isinstance(v, bytes) else str(v).encode())
                n = name.encode() if i == 0 else b""                                          # further values of the same attribute have no name: RFC 8010 3.1.5
                out += struct.pack(">BH", vt, len(n)) + n + struct.pack(">H", len(b)) + b
    return bytes(out) + bytes([END]) + doc


def _value(vt: int, b: bytes):
    if vt < 0x20:
        return None                                                                           # unsupported, unknown, no-value: RFC 8010 3.5.2
    if vt in (INT, ENUM):
        return struct.unpack(">i", b)[0]
    if vt == BOOL:
        if len(b) != 1:
            raise ValueError("boolean")
        return b != b"\0"
    if vt == RANGE:
        return struct.unpack(">ii", b)
    if vt == 0x32:
        return struct.unpack(">iib", b)                                                       # resolution: across, along, unit (3 = per inch, 4 = per cm), RFC 8011 5.1.16
    if vt in (0x35, 0x36):                                                                    # text or name with its language in front, RFC 8010 3.9
        n = struct.unpack(">H", b[:2])[0]
        m = struct.unpack(">H", b[2 + n:4 + n])[0]
        b = b[4 + n:4 + n + m]
    return b.decode("utf-8", "replace") if vt != 0x31 else b


def decode(raw: bytes) -> dict:
    """{"status", "rid", "version", "groups": [(tag, {name: [values]}), …]}. Anything that is not proper IPP raises ValueError."""
    try:
        major, minor, status, rid = struct.unpack(">BBHI", raw[:8])
        p, groups, last, stack = 8, [], None, []       # stack: open collections as [the list the finished one goes to, dict, name of the current member]
        while True:
            tag = raw[p]
            p += 1
            if tag == END:
                if stack:
                    raise ValueError("open collection")
                return {"status": status, "rid": rid, "version": (major, minor), "groups": groups}
            if tag < 0x10:
                if stack:
                    raise ValueError("group inside a collection")
                groups.append((tag, {}))
                last = None
                continue
            n = struct.unpack(">H", raw[p:p + 2])[0]
            name, p = raw[p + 2:p + 2 + n].decode("ascii"), p + 2 + n
            m = struct.unpack(">H", raw[p:p + 2])[0]
            b, p = raw[p + 2:p + 2 + m], p + 2 + m
            if p > len(raw) or not groups:
                raise ValueError("cut short")
            if tag == 0x37:                                                                   # endCollection, RFC 8010 3.1.6
                into, done, _ = stack.pop()
                into.append(done)
                continue
            if tag == 0x4A:                                                                   # memberAttrName, RFC 8010 3.1.7
                stack[-1][2] = b.decode("ascii")
                stack[-1][1][stack[-1][2]] = []
                continue
            if stack:
                into = stack[-1][1][stack[-1][2]]
            else:
                if name:
                    last = groups[-1][1][name] = []
                if last is None:
                    raise ValueError("value without a name")
                into = last
            if tag == 0x34:
                if len(stack) > 8:
                    raise ValueError("too deep")
                stack.append([into, {}, None])
            else:
                into.append(_value(tag, b))
    except (IndexError, KeyError, struct.error, UnicodeDecodeError, TypeError) as e:
        raise ValueError("not IPP") from e


def _group(r: dict, tag: int) -> dict:
    return next((a for t, a in r["groups"] if t == tag), {})


def _all(a: dict, name: str) -> list:
    return [v for v in a.get(name) or [] if v is not None]


def _one(a: dict, name: str, default=None):
    return next(iter(_all(a, name)), default)


# ── finding the way in ────────────────────────────────────────────
_known: dict[str, dict] = {}      # what BUCS remembers of a printer while it runs: the way in, the last answer, the choices for the next print, its own jobs


class _SignIn(Trouble):
    pass


class _Unsure(Trouble):
    pass


class _Closed(Trouble):
    pass


def _mem(d: dict) -> dict:
    k = f"{d.get('host')}|{d.get('port') or ''}|{d.get('path') or ''}".lower()
    return _known.setdefault(k, {"loc": None, "a": {}, "set": {}, "jobs": {}, "open": set()})


def _host(ip: str) -> str:
    return f"[{ip}]" if ":" in ip else ip


def _user(d: dict) -> str:
    return _cut(str(d.get("user") or "BUCS"))


def _cut(s: str, n: int = 255) -> str:          # name(MAX) is 255 octets, RFC 8011 5.1.3
    return re.sub(r"[\x00-\x1f\x7f]", " ", s).encode()[:n].decode("utf-8", "ignore")


async def _open(net, ip: str, port: int) -> bool:
    try:
        _, w = await net.tcp(ip, port, timeout=KNOCK)
    except (OSError, asyncio.TimeoutError):
        return False
    w.close()                                    # nothing is written: on port 9100 every byte would be printed
    return True


async def _post(d: dict, loc: dict, net, body: bytes, timeout) -> httpx.Response:
    """One question, with the sign-in the printer asks for (Basic or Digest). A 401 means that nothing was taken, so asking again is safe."""
    kw = {"content": body, "headers": {"Content-Type": "application/ipp", "Accept": "application/ipp"}, "timeout": timeout, "verify": net.tls_own_cert() if loc["scheme"] == "https" else False}      # plain http has no certificate; False only saves loading the list of them each time
    url, pw = f"{loc['scheme']}://{loc['at']}{loc['path']}", d.get("password")
    way = loc.get("auth") if pw else None
    auth = {"basic": httpx.BasicAuth, "digest": httpx.DigestAuth}[way](str(d.get("user") or ""), pw) if way else None
    r = await net.http("POST", url, **kw, **({"auth": auth} if auth else {}))
    if r.status_code == 401 and pw and not way:
        offered = [x.strip().lower() for x in r.headers.get_list("www-authenticate")]
        way = "digest" if any(x.startswith("digest ") for x in offered) else "basic" if any("basic" in x for x in offered) else None      # httpx finds Digest only at the start of a line
        if way:
            r = await _post(d, {**loc, "auth": way}, net, body, timeout)
            if r.status_code != 401:
                loc["auth"] = way
    elif r.status_code == 401:
        loc.pop("auth", None)                                                                 # the printer may ask in another way next time
    return r


def _refused(d: dict) -> _SignIn:
    return _SignIn("The printer did not accept this user name or password. Correct it under EDIT." if d.get("password") else
                   "The printer wants a sign-in. Add a user name and password under EDIT.")


async def _ipp(d: dict, loc: dict, net, op: int, attrs: list = (), job: list = (), doc: bytes = b"", timeout=None) -> dict:
    """One IPP question to a known way in. Returns the decoded answer, whatever its status is, except for a missing sign-in."""
    head = [(CHARSET, "attributes-charset", "utf-8"), (LANG, "attributes-natural-language", "en"), (URI, "printer-uri", loc["uri"])]      # these three first, in this order: RFC 8011 4.1.4 and 4.1.5
    ids = [a for a in attrs if a[1] == "job-id"]                                                                                         # the job number belongs to the address: RFC 8011 4.1.5
    rest = [a for a in attrs if a[1] != "job-id"]
    groups = [(OPERATION, [*head, *ids, (NAME, "requesting-user-name", _user(d)), *rest])] + ([(JOB, list(job))] if job else [])
    for version in dict.fromkeys((loc.get("version", (2, 0)), (1, 1))):
        rid = next(_ids) & 0x7FFFFFFF or 1
        r = await _post(d, loc, net, encode(op, groups, version, rid, doc), timeout or ASK)
        if r.status_code == 401:
            raise _refused(d)
        if r.status_code == 403:
            raise _Closed("The printer does not allow this PC. Allow its address in the printer's network settings.")
        if r.status_code != 200 or not r.headers.get("content-type", "").lower().startswith("application/ipp"):
            raise ValueError(f"http {r.status_code}")
        a = decode(r.content)
        if a["rid"] != rid:
            raise ValueError("answer to another question")
        if version != (1, 1) and (a["status"] == 0x0503 or a["status"] == 0x0400 and "version" not in loc):      # version-not-supported: ask again with 1.1, RFC 8011 4.1.8. Some say bad-request instead: https://github.com/OpenPrinting/cups/blob/master/backend/ipp.c
            continue
        loc["version"] = version
        if a["status"] == 0x0402:                                                             # client-error-not-authenticated, RFC 8011 B.1.4.3
            raise _refused(d)
        return a
    return a


WANTED = ["printer-name", "printer-info", "printer-location", "printer-make-and-model", "printer-state", "printer-state-reasons", "printer-is-accepting-jobs", "printer-uri-supported",
          "printer-more-info", "operations-supported", "document-format-supported", "color-supported", "copies-supported", "sides-supported", "sides-default", "print-color-mode-supported",
          "print-color-mode-default", "print-quality-supported", "print-quality-default", "print-scaling-supported", "media-supported", "media-ready", "media-default", "job-creation-attributes-supported",
          "marker-names", "marker-levels", "marker-types", "marker-low-levels", "printer-supply", "printer-supply-description", "printer-input-tray", "printer-impressions-completed",
          "printer-pages-completed", "printer-media-sheets-completed", "queued-job-count", "identify-actions-supported", "pwg-raster-document-resolution-supported", "pwg-raster-document-type-supported",
          "pwg-raster-document-sheet-back", "jpeg-features-supported", "job-k-octets-supported", "pdf-k-octets-supported", "jpeg-k-octets-supported"]


async def _attrs(d: dict, loc: dict, net, names: list | None = None) -> dict:
    r = await _ipp(d, loc, net, PRINTER_ATTRS, [(KEYWORD, "requested-attributes", names or WANTED)])
    a = _group(r, PRINTER)
    if r["status"] > 0xFF or "printer-state" not in a:
        raise ValueError("no printer here")
    return a


def _loc(scheme: str, ip: str, port: int, path: str) -> dict:
    at = f"{_host(ip)}:{port}"
    return {"scheme": scheme, "at": at, "port": port, "path": path, "uri": f"{'ipps' if scheme == 'https' else 'ipp'}://{at}{path}"}     # RFC 8010 4 and RFC 7472


async def _printer(d: dict, net) -> tuple[dict, dict, dict]:
    """(memory, way in, fresh attributes). Raises _SignIn, Trouble with the reason, or the network fault."""
    m, ip = _mem(d), await net.ip(d)
    if m["loc"] and m["loc"]["at"].rsplit(":", 1)[0] == _host(ip):
        try:
            m["a"] = await _attrs(d, m["loc"], net)
            return m, m["loc"], m["a"]
        except (ValueError, OSError, httpx.HTTPError):
            pass
    m["loc"] = None
    own, path = int(d.get("port") or 0), str(d.get("path") or "")
    ports = [own] if own else [IPP, WEB, IPPS]
    up = await asyncio.gather(*(_open(net, ip, p) for p in dict.fromkeys([*ports, WEB, IPPS, RAW])))
    m["open"] = {p for p, ok in zip(dict.fromkeys([*ports, WEB, IPPS, RAW]), up) if ok}
    paths, closed = ("/" + path.lstrip("/"),) if path else PATHS, None
    for port in [p for p in ports if p in m["open"]]:
        silent = False
        schemes = ("http", "https") if port not in (WEB, IPPS) or port == own else (("http",) if port == WEB else ("https",))
        for scheme in (reversed(schemes) if d.get("password") else schemes):                  # with a password the closed letter first
            if silent:
                break
            for way in paths if port in (own, IPP) else paths[:2]:
                loc = _loc(scheme, ip, port, way)
                try:
                    a = await _attrs(d, loc, net)
                except _SignIn:
                    m["tried"], m["loc"] = loc, loc if d.get("password") else None            # once there is a password, BUCS looks for the closed letter first
                    raise
                except _Closed as e:                                                          # this path is closed; another one, or TLS, may be open
                    closed = e
                    continue
                except ValueError as e:
                    if str(e).startswith(("http 3", "http 426")):                             # the printer sends every visitor to TLS
                        break
                    continue
                except httpx.TimeoutException:
                    silent = scheme == "http"
                    break
                except (OSError, httpx.HTTPError):                                            # wrong kind of connection for this port
                    break
                paths_there = [u[3] or "/" for u in map(re.compile(r"(ipps?|https?)://([^/?#]*)([^?#]*)").match, map(str, _all(a, "printer-uri-supported"))) if u and u[1] in (("ipps", "https") if scheme == "https" else ("ipp", "http"))]
                if not path and paths_there and loc["path"] not in paths_there and re.fullmatch(r"/[!-~]{0,200}", paths_there[0]):      # some answer this question everywhere, but print only at their own path
                    loc = {**_loc(scheme, ip, port, paths_there[0]), **{k: loc[k] for k in ("version", "auth") if k in loc}}
                m["loc"], m["tried"], m["a"] = loc, loc, a
                return m, loc, a
            else:
                if closed:
                    continue
                break                                                                         # this port speaks plain web and has no printer: TLS on it would change nothing
    raise closed or ValueError("no IPP")


# ── what the printer says, in words ───────────────────────────────
REASONS = {     # https://www.rfc-editor.org/rfc/rfc8011 section 5.4.12 and https://www.iana.org/assignments/ipp-registrations
    "media-empty": "out of paper", "media-needed": "it needs paper", "media-low": "paper is low", "media-jam": "a paper jam", "cover-open": "a cover is open", "door-open": "a door is open",
    "interlock-open": "a cover is not closed properly", "input-tray-missing": "a paper tray is missing", "output-tray-missing": "the output tray is missing", "output-area-full": "the output tray is full",
    "output-area-almost-full": "the output tray is almost full", "marker-supply-empty": "toner or ink is empty", "marker-supply-low": "toner or ink is low", "toner-empty": "toner is empty", "toner-low": "toner is low",
    "marker-waste-full": "the waste toner box is full", "marker-waste-almost-full": "the waste toner box is almost full", "developer-empty": "the developer is used up", "developer-low": "the developer is low",
    "opc-life-over": "the drum is worn out", "opc-near-eol": "the drum is nearly worn out", "fuser-over-temp": "the fuser is too hot", "fuser-under-temp": "the fuser is not warm yet", "paused": "somebody paused it",
    "moving-to-paused": "it is being paused", "stopping": "it is stopping", "stopped-partly": "a part of it is stopped", "shutdown": "it is shut down", "spool-area-full": "its memory for jobs is full",
    "connecting-to-device": "it is connecting to the machine", "timed-out": "the machine behind it does not answer", "interpreter-resource-unavailable": "something it needs for this document is missing", "other": "a fault it does not name",
    "hold-new-jobs": "it holds new jobs back", "deactivated": "it was switched off by its manager"}
JOB_WHY = {     # RFC 8011 section 5.3.8 and the IANA registry
    "account-info-needed": "it wants an account code or a sign-in", "account-authorization-failed": "this account is not allowed to print", "account-closed": "this account is closed", "account-limit-reached": "the limit of this account is reached",
    "job-hold-until-specified": "it is held until a set time", "job-held-for-release": "somebody must release it at the printer", "job-release-wait": "somebody must release it at the printer", "job-held-for-button-press": "a button must be pressed at the printer",
    "job-held-for-authorization": "it must be allowed first", "job-held-for-review": "somebody must look at it first", "job-suspended-for-approval": "somebody must allow it first", "job-password-wait": "it waits for a password at the printer",
    "waiting-for-user-action": "somebody must do something at the printer", "resources-are-not-ready": "the right paper is not loaded", "unsupported-document-format": "it does not take this kind of file", "document-format-error": "it could not read the file",
    "document-password-error": "the file is protected by a password", "document-permission-error": "the file does not allow printing", "document-security-error": "it refuses this file for safety", "document-unprintable-error": "it can't print this file",
    "aborted-by-system": "the printer stopped it", "job-canceled-at-device": "somebody stopped it at the printer", "job-canceled-by-operator": "the printer's manager stopped it", "job-canceled-by-user": "it was stopped",
    "submission-interrupted": "it did not arrive complete", "service-off-line": "the printer is offline"}
ANSWERS = {     # RFC 8011 appendix B.1.4 and B.1.5, the IANA registry, PWG 5100.13 section 10
    0x0400: "The printer did not understand the order.", 0x0401: "The printer does not allow this.", 0x0403: "The printer does not allow this user to do that.", 0x0404: "The printer can't do this now.", 0x0405: "The printer waited too long for the document. Try again.",
    0x0406: "The printer does not know this job any more.", 0x0407: "The printer does not know this job any more.", 0x0408: "The file is too large for this printer.", 0x040A: "The printer does not take this kind of file.",
    0x040B: "The printer can't do one of the chosen settings. Change copies, colour, sides or paper.", 0x040E: "The chosen settings don't fit together. Change colour, sides or paper.", 0x0411: "The printer could not read the file.",
    0x0418: "The file is protected by a password.", 0x0419: "The file does not allow printing.", 0x041A: "The printer refuses this file for safety.", 0x041B: "The printer can't print this file.", 0x041C: "The printer wants an account code or a sign-in. Add a user name and password under EDIT.",
    0x041D: "This account is closed at the printer.", 0x041E: "The print limit of this account is reached.", 0x041F: "The printer does not accept this account.", 0x0501: "The printer can't do this.", 0x0502: "The printer is not available now. Try again in a minute.",
    0x0504: "The printer has a fault. Look at its display.", 0x0505: "The printer can't do it at the moment. Try again in a minute.", 0x0506: "The printer takes no jobs at the moment. Look at its display.", 0x0507: "The printer is busy. Try again in a minute.",
    0x0508: "Somebody stopped the job at the printer.", 0x050A: "The printer was switched off by its manager.", 0x050B: "The printer has too many jobs. Try again later."}


def _answer(status: int) -> str:
    return ANSWERS.get(status, "The printer did not do it. Look at its display.")


def _words(keys: list, table: dict, skip=("none",)) -> list[str]:
    out = []
    for k in keys:
        base = k if k in table else re.sub(r"-(report|warning|error)$", "", str(k))           # how bad it is hangs at the end: RFC 8011 5.4.12
        if base in skip or not re.fullmatch(r"[a-z0-9._-]{1,80}", base):
            continue
        out.append(table.get(base) or base.replace("-", " "))
    return list(dict.fromkeys(out))


def _reasons(a: dict, all_: bool = True) -> list[str]:
    """all_=False: without the ones that change nothing for the next print."""
    keys = [str(k) for k in _all(a, "printer-state-reasons")]
    return _words(keys if all_ else [k for k in keys if not k.endswith("-report") or _one(a, "printer-state") == 5], REASONS)


def _pairs(s: str) -> dict:                      # "key=value;key=value;", PWG 5100.13 figures 7 and 11 (the examples there also show "unit:percent")
    return {k.strip().lower(): v.strip() for k, _, v in (re.sub(r"^(\w+):", r"\1=", x.strip()).partition("=") for x in str(s).split(";")) if k}


def _int(s, default: int = -2) -> int:
    try:
        return int(s)
    except (TypeError, ValueError):
        return default


def supplies(a: dict) -> list[dict]:
    """[{"name", "level": 0..100 or None, "low", "waste"}]. Levels: https://www.cups.org/doc/spec-ipp.html (marker-levels) and PWG 5100.13 section 6.6.11"""
    out, names, levels, types, lows = [], _all(a, "marker-names"), a.get("marker-levels") or [], a.get("marker-types") or [], a.get("marker-low-levels") or []
    if names and len(names) == len(levels):
        for i, n in enumerate(names):
            lv, waste = levels[i], "waste" in str(types[i] if i < len(types) else "").lower()
            lv = lv if isinstance(lv, int) and 0 <= lv <= 100 else None                       # -1, -2, -3: the printer does not know
            low = lows[i] if i < len(lows) and isinstance(lows[i], int) else 10
            out.append({"name": str(n)[:60], "level": lv, "low": lv is not None and not waste and lv <= low, "waste": waste})
        return out
    texts = _all(a, "printer-supply-description")
    raw = _all(a, "printer-supply")
    for i, s in enumerate(raw[:20]):
        p = _pairs(s)
        cap, lv, waste = _int(p.get("maxcapacity")), _int(p.get("level")), "waste" in p.get("type", "").lower()
        pct = round(100 * lv / cap) if cap > 0 and 0 <= lv <= cap else lv if cap <= 0 and 0 <= lv <= 100 and p.get("unit") == "percent" else None
        kind = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", p.get("type", "supply")).lower().replace(" cartridge", "")
        colour = p.get("colorantname", "").replace("-", " ")
        name = str(texts[i]) if len(texts) == len(raw) else f"{colour} {kind}".strip() if colour not in ("no color", "multi color", "unknown", "") else kind
        out.append({"name": name[:60], "level": pct, "low": pct is not None and not waste and pct <= 10, "waste": waste})
    return out


def _size(media) -> tuple[float, float] | None:
    """Paper size in points from a PWG 5101.1 name such as iso_a4_210x297mm. https://ftp.pwg.org/pub/pwg/standards/std-pwgmsn20-20130328-5101.1.pdf section 5"""
    g = re.fullmatch(r"[a-z0-9.-]+_[A-Za-z0-9.-]+_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(mm|in)", str(media or ""))
    if not g:
        return None
    k = 72 / 25.4 if g[3] == "mm" else 72
    w, h = float(g[1]) * k, float(g[2]) * k
    return (w, h) if 100 <= w <= 5000 and 100 <= h <= 5000 else None


def _paper(media: str) -> str:
    p = str(media).split("_")
    if len(p) < 3:
        return str(media).replace("-", " ")[:40]
    n = p[1].upper() if len(p[1]) <= 3 else p[1].replace("-", " ").capitalize()
    return f"JIS {n}" if p[0] == "jis" else n


def trays(a: dict) -> list[dict]:
    """[{"name", "paper", "left"}]: left in sheets, 0 = empty, None = the printer does not know (PWG 5100.13 section 6.6.9, RFC 3805 prtInputCurrentLevel)"""
    out = []
    for s in _all(a, "printer-input-tray")[:12]:
        p = _pairs(s)
        lv = _int(p.get("level"))
        paper = p.get("medianame", "")
        out.append({"name": re.sub(r"(?<=[A-Za-z])(?=\d)", " ", p.get("name") or p.get("type") or "tray")[:40], "paper": _paper(paper) if "_" in paper else paper.replace("-", " ")[:40], "left": lv if lv >= 0 else None})
    return out


# ── what this printer can do ──────────────────────────────────────
PDF, JPEG, PWG = "application/pdf", "image/jpeg", "image/pwg-raster"
SIDES = {"one-sided": "One side", "two-sided-long-edge": "Both sides", "two-sided-short-edge": "Both sides, flipped at the short edge"}      # RFC 8011 5.2.8
COLOURS = {"auto": "The printer decides", "color": "Colour", "monochrome": "Black and white"}                                             # PWG 5100.13 table 6
QUALITY = {3: "Draft", 4: "Normal", 5: "High"}                                                                                          # RFC 8011 5.2.13


def _formats(a: dict) -> list[str]:
    return [str(f).split(";")[0].strip().lower() for f in _all(a, "document-format-supported")]


def _raster(a: dict) -> tuple[int, int] | None:
    """(dots per inch, colours 1 or 3) that BUCS can make for this printer, or None. PWG 5102.4 section 5"""
    if PWG not in _formats(a):
        return None
    dots = [r[0] for r in _all(a, "pwg-raster-document-resolution-supported") if isinstance(r, tuple) and len(r) == 3 and r[0] == r[1] and r[2] == 3 and 72 <= r[0] <= 1200]
    kinds = _all(a, "pwg-raster-document-type-supported")
    return (min(dots), 3 if "srgb_8" in kinds else 1) if dots and ("srgb_8" in kinds or "sgray_8" in kinds) else None


def _makes(a: dict) -> bool:
    return PDF in _formats(a) or JPEG in _formats(a) or bool(_raster(a))


def _can(a: dict, op: int) -> bool:
    return op in _all(a, "operations-supported")


def _takes(a: dict, name: str) -> bool:
    lst = _all(a, "job-creation-attributes-supported")
    return not lst or name in lst


def _choices(a: dict) -> dict[str, tuple[str, int, str, list]]:
    """{control key: (IPP attribute, value tag, label, [[value, label], …])}: only what this printer listed itself."""
    out = {}
    def add(key, attr, vt, label, opts):
        if len(opts) > 1 and _takes(a, attr):
            out[key] = (attr, vt, label, opts)
    add("color", "print-color-mode", KEYWORD, "Colour", [[k, t] for k, t in COLOURS.items() if k in _all(a, "print-color-mode-supported")])
    add("sides", "sides", KEYWORD, "Sides", [[k, t] for k, t in SIDES.items() if k in _all(a, "sides-supported")])
    add("paper", "media", KEYWORD, "Paper", [[m, _paper(m)] for m in dict.fromkeys(_all(a, "media-ready")) if _size(m)][:12])
    add("quality", "print-quality", ENUM, "Quality", [[k, t] for k, t in QUALITY.items() if k in _all(a, "print-quality-supported")])
    return out


def _default(a: dict, key: str, opts: list):
    v = _media(a) if key == "paper" else _one(a, {"color": "print-color-mode", "sides": "sides", "quality": "print-quality"}[key] + "-default")
    return v if v in [o[0] for o in opts] else None


def _most(a: dict) -> int:
    r = _one(a, "copies-supported")
    return min(MAX_COPIES, r[1] if isinstance(r, tuple) else r if isinstance(r, int) else 1) if _takes(a, "copies") else 1


def _media(a: dict) -> str:
    """The paper a page of BUCS is made for: the printer's default if it is loaded, else what is loaded, else A4."""
    ready, dflt = [m for m in _all(a, "media-ready") if _size(m)], _one(a, "media-default")
    return dflt if _size(dflt) and (not ready or dflt in ready) else ready[0] if ready else "iso_a4_210x297mm"


def _chosen(m: dict, a: dict, value=None) -> dict:
    """The settings for one print: this order's own first, then the ones chosen before. Only what the printer offers."""
    v, ch, out = value if isinstance(value, dict) else {}, _choices(a), {}
    n = v.get("copies", m["set"].get("copies", 1))
    n = int(n) if isinstance(n, float) and n.is_integer() else n
    if isinstance(n, bool) or not re.fullmatch(r"\d{1,3}", str(n), re.A) or not 1 <= int(n) <= MAX_COPIES:
        raise Trouble(f"Choose 1 to {MAX_COPIES} copies.")
    if int(n) > max(1, _most(a)):
        raise Trouble("This printer prints only one copy at a time." if _most(a) <= 1 else f"This printer prints at most {_most(a)} copies at a time.")
    out["copies"] = int(n)
    for key in ("color", "sides", "paper", "quality"):
        x = v.get(key)
        if x in (None, ""):
            x = m["set"].get(key)
            if x is None or key not in ch or x not in [o[0] for o in ch[key][3]]:
                continue
        out[key] = _pick(ch, key, x)
    return out


def _pick(ch: dict, key: str, x):
    what = {"color": "colour setting", "sides": "way to print both sides", "paper": "paper", "quality": "quality"}[key]
    hit = next((o[0] for o in ch.get(key, ("", 0, "", []))[3] if str(o[0]) == str(x)), None)
    if hit is None:
        raise Trouble(f"This printer does not offer this {what}.")
    return hit


def _uses(n: int | None, copies: int) -> str:
    """The question before a print."""
    c = f"{copies} copies" if copies > 1 else "1 copy"
    return f"This prints {'1 page' if n == 1 else f'{n} pages'}, {c}, and uses paper." if n else f"This prints {c} and uses paper."


def question(d: dict, key: str, value=None) -> str | None:
    """What BUCS should ask before this order, with pages and copies as far as they are known. It asks the printer nothing."""
    m = _mem(d)
    if key not in ("print_test", "print_text", "print_file"):
        return None
    try:
        s = _chosen(m, m["a"], value) if m["a"] else {"copies": value.get("copies", 1) if isinstance(value, dict) and isinstance(value.get("copies", 1), int) else 1}
        n = 1 if key == "print_test" else None
        if key == "print_text" and _typed(value).strip():
            n = len(_layout(_typed(value)[:MAX_TEXT], *_size(s.get("paper") or _media(m["a"])), _wide))
        if key == "print_file":
            data, name, _ = _file(value)
            n = _count(data, name, m["a"], s)
        return _uses(n, s["copies"])
    except Trouble:
        return _uses(None, 1)


# ── paper made by BUCS: a small PDF writer, pictures, PWG-Raster ──
# Helvetica widths for the signs 32 to 126, thousandths of the size: Adobe's metrics, https://raw.githubusercontent.com/foliojs/pdfkit/master/lib/font/data/Helvetica.afm
_W = [int(x) for x in ("278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 "
                       "667 611 722 667 944 667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584").split()]
SIZE, LINE, MARGIN = 11, 15, 56.7      # points; the margin is 2 cm
FONTS = ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "NotoSans-Regular.ttf")


def _wide(s: str) -> float:
    return sum(_W[ord(c) - 32] if " " <= c <= "~" else 1000 if c in "\u2014\u2026\u2122\u2030\u00c6\u0152\u0153" else 800 for c in s) * SIZE / 1000


def _clean(text: str) -> str:
    t = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").replace("\u20b9", "Rs ").replace("\u00a0", " ").replace("\ufeff", "")
    return re.sub(r"[\x00-\x09\x0b\x0e-\x1f\x7f\u00ad\u200b-\u200f\u2060\ufe0f]", "", t)


def _typed(value) -> str:
    return _clean(str(value.get("text") or "") if isinstance(value, dict) else str(value or ""))


def _layout(text: str, w: float, h: float, wide) -> list[list[str]]:
    """The text as pages of lines that fit."""
    room, rows, pages, most = w - 2 * MARGIN, max(1, int((h - 2 * MARGIN) // LINE)), [], 3000          # no line has more signs than that, so longer words need not be measured to their end
    for part in text.split("\f"):
        lines = []
        for para in part.split("\n"):
            line = ""
            for word in re.findall(r"\s*\S+|\s+$", para):
                if len(line + word) <= most and wide(line + word) <= room:
                    line += word
                    continue
                if line:
                    lines.append(line)
                    word = word.lstrip()
                while len(word) > most or wide(word) > room:                                                      # one word wider than the page
                    n = max(1, bisect.bisect_right(range(1, min(len(word), most) + 1), room, key=lambda i: wide(word[:i])))
                    lines.append(word[:n])
                    word = word[n:]
                line = word
            lines.append(line)
            if len(lines) > rows * MAX_PAGES:
                raise Trouble(f"This is more than {MAX_PAGES} pages. Print it in parts.")
        pages += [lines[i:i + rows] for i in range(0, len(lines), rows)]
    while len(pages) > 1 and not any(x.strip() for x in pages[-1]):
        pages.pop()
    if len(pages) > MAX_PAGES:
        raise Trouble(f"This is more than {MAX_PAGES} pages. Print it in parts.")
    return pages


def _pdf(pages: list[tuple[bytes, dict]], w: float, h: float) -> bytes:
    """A whole PDF 1.4: one (page content, {"Im": JPEG picture}) per page. https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/PDF32000_2008.pdf sections 7.5, 8.9.5 and 9.6.2"""
    objs, kids = [b"<</Type/Catalog/Pages 2 0 R>>", b"", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"], []
    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)
    def stream(head: bytes, b: bytes) -> bytes:
        return b"<<%s/Length %d>>stream\n%s\nendstream" % (head, len(b), b)
    for content, pic in pages:
        x = b""
        if pic:
            im = add(stream(b"/Type/XObject/Subtype/Image/Width %d/Height %d/BitsPerComponent 8/Filter/DCTDecode/ColorSpace/%s" % (pic["w"], pic["h"], b"DeviceGray" if pic["gray"] else b"DeviceRGB"), pic["jpeg"]))
            x = b"/XObject<</Im %d 0 R>>" % im
        c = add(stream(b"", content))
        kids.append(add(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %.2f %.2f]/Resources<</Font<</F1 3 0 R>>%s>>/Contents %d 0 R>>" % (w, h, x, c)))
    objs[1] = b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    out, at = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in at)
    return bytes(out + b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, start))


def _pdf_text(pages: list[list[str]], w: float, h: float, bars: list) -> bytes:
    out = []
    for i, lines in enumerate(pages):
        c = b"BT /F1 %d Tf %d TL %.2f %.2f Td\n" % (SIZE, LINE, MARGIN, h - MARGIN - SIZE)
        for ln in lines:
            c += b"(" + re.sub(rb"([\\()])", rb"\\\1", ln.encode("cp1252")) + b") Tj T*\n"
        c += b"ET\n"
        for k, (r, g, b) in enumerate(bars if i == 0 else []):
            c += b"%.3f %.3f %.3f rg %.2f %.2f 40 40 re f\n" % (r / 255, g / 255, b / 255, MARGIN + 44 * k, MARGIN)
        out.append((c, {}))
    return _pdf(out, w, h)


def _font(px: int, text: str):
    """A font that really has these letters, or Trouble. Indian and Arabic letters need a layout engine that BUCS does not have, so it does not print them wrongly."""
    from PIL import ImageFont
    signs = {c for c in text if not c.isspace()}
    if not any(unicodedata.category(c)[0] == "M" or unicodedata.bidirectional(c) in ("R", "AL") for c in signs):
        for name in (*FONTS, None):
            try:
                f = ImageFont.truetype(name, px) if name else ImageFont.load_default(px)
            except (OSError, ImportError):
                continue
            blank = bytes(f.getmask("\ufff0"))
            if all(c == "\ufff0" or bytes(f.getmask(c)) != blank for c in signs):
                return f
    raise Trouble("BUCS can't print some of these letters or signs itself. Save the text as a PDF and print that file.")


def _draw(text: str, w: float, h: float, dpi: int, bars: list) -> list:
    """The text as pictures of whole pages."""
    from PIL import Image, ImageDraw
    f, k = _font(max(6, round(SIZE * dpi / 72)), text), dpi / 72
    out, pages, most = [], _layout(text, w, h, lambda s: f.getlength(s) / k), max(1, int(MAX_DOTS // (w * k * h * k)))
    if len(pages) > most:
        raise Trouble(f"This printer needs very large pictures. Print at most {most} pages at once.")
    for i, lines in enumerate(pages):
        im = Image.new("RGB" if bars and i == 0 else "L", (round(w * k), round(h * k)), "white")
        dr = ImageDraw.Draw(im)
        for n, ln in enumerate(lines):
            dr.text((MARGIN * k, (MARGIN + n * LINE) * k), ln, fill="black" if im.mode == "RGB" else 0, font=f)
        for n, c in enumerate(bars if i == 0 else []):
            x, y = (MARGIN + 44 * n) * k, (h - MARGIN - 40) * k
            dr.rectangle((x, y, x + 40 * k, y + 40 * k), fill=c)
        out.append(im)
    return out


def _jpeg(im, dpi: int = 200) -> bytes:
    b = io.BytesIO()
    (im if im.mode in ("L", "RGB") else im.convert("RGB")).save(b, "JPEG", quality=90, dpi=(dpi, dpi))
    return b.getvalue()


def _row(row: bytes, n: int) -> bytes:
    """One line of dots, packed: 1 to 128 equal dots or 2 to 128 different ones. PWG 5102.4 section 4.4"""
    out, lit = bytearray(), bytearray()
    def flush():
        k = len(lit) // n
        if k:
            out.append(0 if k == 1 else 257 - k)
            out.extend(lit)
            lit.clear()
    for g in re.finditer(rb"(?s)(.{%d})\1{0,127}" % n, row):
        run = len(g[0]) // n
        if run == 1:
            lit += g[0]
            if len(lit) == 128 * n:
                flush()
        else:
            flush()
            out.append(run - 1)
            out += g[1]
    flush()
    return bytes(out)


# how the back of a sheet lies in the printer, (across, along): PWG 5102.4 table 9
_BACK = {("two-sided-long-edge", "flipped"): (1, -1), ("two-sided-long-edge", "rotated"): (-1, -1), ("two-sided-short-edge", "flipped"): (-1, 1), ("two-sided-short-edge", "manual-tumble"): (-1, -1)}


def _pwg(pages: list, w: float, h: float, dpi: int, colours: int, sides: str = "one-sided", back: str = "normal", media: str = "") -> bytes:
    """PWG-Raster: "RaS2", then for every page a head of 1796 bytes and packed lines. https://ftp.pwg.org/pub/pwg/candidates/cs-ippraster10-20120420-5102.4.pdf section 4.3"""
    from PIL import Image
    out = bytearray(b"RaS2")
    for i, im in enumerate(pages):
        im = im.convert("RGB" if colours == 3 else "L")
        x, y = _BACK.get((sides, back), (1, 1)) if i % 2 else (1, 1)
        if x < 0:
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if y < 0:
            im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        head, (iw, ih) = bytearray(1796), im.size
        head[0:9] = b"PwgRaster"
        for at, v in ((272, sides != "one-sided"), (276, dpi), (280, dpi), (352, round(w)), (356, round(h)), (368, sides == "two-sided-short-edge"), (372, iw), (376, ih), (384, 8), (388, 8 * colours), (392, iw * colours),
                      (400, 19 if colours == 3 else 18), (420, colours), (452, len(pages))):      # 19 = sRGB, 18 = grey: table 3
            struct.pack_into(">I", head, at, int(v))
        struct.pack_into(">ii", head, 456, x, y)
        head[1732:1732 + len(media[:63])] = media[:63].encode("ascii", "replace")
        out += head
        raw, n = im.tobytes(), iw * colours
        rows = (raw[j:j + n] for j in range(0, len(raw), n))
        for r, same in itertools.groupby(rows):
            k, packed = sum(1 for _ in same), _row(r, colours)
            while k > 0:                                                                      # up to 256 equal lines at once
                out.append(min(k, 256) - 1)
                out += packed
                k -= 256
    return bytes(out)


def _on_page(im, w: float, h: float, dpi: int):
    """A picture on a white page, as large as it fits with a margin of 1 cm, turned if that is larger."""
    from PIL import Image
    W, H, g = round(w * dpi / 72), round(h * dpi / 72), round(dpi / 2.54)
    if (im.width > im.height) != (W > H):
        im = im.rotate(90, expand=True)
    k = min((W - 2 * g) / im.width, (H - 2 * g) / im.height)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))))
    page = Image.new("RGB", (W, H), "white")
    page.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
    return page


def _as_docs(a: dict, s: dict, pages: list, w: float, h: float, dpi: int, media: str) -> list[tuple[str, bytes]]:
    """Whole-page pictures as the best kind of document this printer takes. JPEG has one page for each file, so there it becomes one job for each page."""
    ras = _raster(a)
    if PDF in _formats(a):
        return [(PDF, _pdf([(b"q %.2f 0 0 %.2f 0 0 cm /Im Do Q" % (w, h), {"jpeg": _jpeg(p, dpi), "w": p.width, "h": p.height, "gray": p.mode == "L"}) for p in pages], w, h))]
    if ras and (len(pages) > 1 or JPEG not in _formats(a)):
        return [(PWG, _pwg(pages, w, h, dpi, 1 if s.get("color") == "monochrome" and "sgray_8" in _all(a, "pwg-raster-document-type-supported") else ras[1], s.get("sides", "one-sided"), str(_one(a, "pwg-raster-document-sheet-back", "normal")), media))]
    if len(pages) > MAX_SINGLE:
        raise Trouble(f"This printer takes only pictures, one page at a time. Print at most {MAX_SINGLE} pages at once.")
    return [(JPEG, _jpeg(p, dpi)) for p in pages]


def _dpi(a: dict) -> int:
    f, ras = _formats(a), _raster(a)
    return ras[0] if ras and PDF not in f else 200


def _text_docs(a: dict, s: dict, text: str, bars: list = ()) -> tuple[list, int]:
    if not _makes(a):
        raise Trouble("This printer takes none of the formats that BUCS can make: PDF, JPEG and PWG-Raster.")
    if len(text) > MAX_TEXT:
        raise Trouble("This text is too long. Print it in parts.")
    media = s.get("paper") or _media(a)
    w, h = _size(media)
    if PDF in _formats(a):
        try:
            text.encode("cp1252")
        except UnicodeEncodeError:
            pass
        else:
            pages = _layout(text, w, h, _wide)
            return [(PDF, _pdf_text(pages, w, h, list(bars)))], len(pages)
    if JPEG in _formats(a) and PDF not in _formats(a) and len(pages := _draw(text, w, h, 200, list(bars))) == 1:
        return [(JPEG, _jpeg(pages[0]))], 1
    pages = _draw(text, w, h, _dpi(a), list(bars))
    return _as_docs(a, s, pages, w, h, _dpi(a), media), len(pages)


def _test_page(a: dict, s: dict) -> tuple[list, int]:
    name = _cut(str(_one(a, "printer-make-and-model") or _one(a, "printer-info") or "this printer"), 100)
    name = name.encode("ascii", "replace").decode()
    lines = ["BUCS test page", "", f"Printer: {name}", f"Printed: {dt.datetime.now():%d %B %Y, %H:%M}", f"Paper: {_paper(s.get('paper') or _media(a))}", "",
             "If you can read this, BUCS and this printer understand each other.", "", "abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "0123456789  . , ; : ! ? ( ) + - = / %", "",
             "The squares below show black, greys and, on a colour printer, cyan, magenta and yellow."]
    bars = [(0, 0, 0), (96, 96, 96), (176, 176, 176)] + ([(0, 174, 239), (236, 0, 140), (255, 230, 0)] if _one(a, "color-supported") and s.get("color") != "monochrome" else [])
    return _text_docs(a, s, "\n".join(lines), bars)


# ── a file from the owner ─────────────────────────────────────────
MAGIC = ((b"%PDF-", PDF), (b"\xff\xd8\xff", JPEG), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"), (b"BM", "image/bmp"), (b"II*\0", "image/tiff"), (b"MM\0*", "image/tiff"),
         (b"RaS2", PWG), (b"UNIRAST\0", "image/urf"), (b"%!PS", "application/postscript"))
PLAIN = (".txt", ".text", ".md", ".csv", ".log")
KIND = {PDF: "PDF files", PWG: "PWG-Raster files", "image/urf": "URF files", "application/postscript": "PostScript files"}


def _file(value) -> tuple[bytes, str, str]:
    """(content, name, kind by its content) of {"path", "name"} or {"data" as bytes or base64, "mime", "name"}."""
    v = value if isinstance(value, dict) else {"path": value} if isinstance(value, Path) else {}      # a text is never a file of this PC
    name = _cut(Path(str(v.get("name") or v.get("path") or "file")).name or "file", 200)
    big = Trouble(f"This file is too large. BUCS prints files up to {MAX_FILE // 1_000_000} MB.")
    if v.get("data") not in (None, "", b""):
        data = v["data"]
        if isinstance(data, str):
            if len(data) > MAX_FILE * 4 // 3 + 200:
                raise big
            try:
                data = base64.b64decode(re.sub(r"^data:[^,]{0,200},", "", data), validate=True)
            except (binascii.Error, ValueError):
                raise Trouble("The file did not arrive complete. Choose it again.") from None
        data = bytes(data)
    elif v.get("path"):
        p = Path(str(v["path"]))
        try:
            if not p.is_file():
                raise Trouble("BUCS does not find this file. Choose it again.")
            if p.stat().st_size > MAX_FILE:
                raise big
            data = p.read_bytes()
        except OSError:
            raise Trouble("BUCS can't open this file. Choose it again.") from None
    else:
        raise Trouble("Choose a file first.")
    if len(data) > MAX_FILE:
        raise big
    if not data:
        raise Trouble("This file is empty.")
    kind = next((k for m, k in MAGIC if data.startswith(m)), "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else "")
    if not kind and b"\0" not in data[:4096] and (name.lower().endswith(PLAIN) or str(v.get("mime") or "").startswith("text/plain")):
        kind = "text/plain"
    if not kind:
        raise Trouble("BUCS can print PDF files, pictures and plain text. Save this file as a PDF and print that.")
    return data, name, kind


def _plain_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1252"):
        try:
            return _clean(data.decode(enc))
        except UnicodeDecodeError:
            pass
    return _clean(data.decode("latin-1"))


def _count(data: bytes, name: str, a: dict, s: dict) -> int | None:
    """Pages in a file, if that can be known without a PDF reader."""
    if data.startswith(b"%PDF-"):
        n = len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", data))
        return n if n and str(n).encode() in re.findall(rb"/Count\s+(\d+)", data) else None   # a file changed later can hold old pages: then BUCS says no number
    if name.lower().endswith(PLAIN):
        return len(_layout(_plain_text(data)[:MAX_TEXT], *_size(s.get("paper") or _media(a)), _wide))
    return 1 if data.startswith(tuple(m for m, k in MAGIC if k in (JPEG, "image/png", "image/gif", "image/bmp"))) else None


def _file_docs(a: dict, s: dict, value) -> tuple[list, int | None, str]:
    from PIL import Image, ImageOps
    data, name, kind = _file(value)
    f, n = _formats(a), _count(data, name, a, s)
    if kind == "text/plain":
        if not _plain_text(data).strip():
            raise Trouble("There is no text in this file.")
        docs, n = _text_docs(a, s, _plain_text(data))
        return docs, n, name
    if not kind.startswith("image/") or kind in KIND:
        if kind not in f:
            also = " It takes pictures, so a page saved as a JPEG works." if JPEG in f or _raster(a) else ""
            raise Trouble(f"This printer does not take {KIND[kind]}.{also}")
        return [(kind, data)], n, name
    media = s.get("paper") or _media(a)
    w, h = _size(media)
    try:
        with Image.open(io.BytesIO(data)) as im:
            sheets = getattr(im, "n_frames", 1) if kind == "image/tiff" else 1
            special = kind == JPEG and ((im.info.get("progressive") and "progressive" not in _all(a, "jpeg-features-supported")) or im.mode not in ("L", "RGB") or im.getexif().get(0x0112, 1) != 1)
            if kind in f and not special:                                                     # printers need to take only simple JPEG: PWG 5100.13 section 6.5.11
                return [(kind, data)], sheets, name
            if not _makes(a):
                raise Trouble("This printer does not take this kind of picture.")
            if sheets > MAX_PAGES:
                raise Trouble(f"This is more than {MAX_PAGES} pages. Print it in parts.")
            pics = []
            for i in range(sheets):
                if sheets > 1:
                    im.seek(i)
                one = ImageOps.exif_transpose(im)
                if one.mode in ("RGBA", "LA", "P", "PA"):
                    one = one.convert("RGBA")
                    one = Image.alpha_composite(Image.new("RGBA", one.size, "white"), one)
                pics.append(one.convert("RGB") if JPEG in f and sheets == 1 else _on_page(one.convert("RGB"), w, h, _dpi(a)))
    except Trouble:
        raise
    except Exception:       # noqa: BLE001 - Pillow has many ways to say that a picture is broken
        raise Trouble("BUCS can't read this picture. Open it and save it again as JPEG.") from None
    if JPEG in f and sheets == 1:
        return [(JPEG, _jpeg(pics[0]))], 1, name
    return _as_docs(a, s, pics, w, h, _dpi(a), media), sheets, name


# ── jobs ──────────────────────────────────────────────────────────
MARK = "BUCS: "
JOB_WANTED = ["job-id", "job-name", "job-state", "job-state-reasons", "job-originating-user-name"]


def _mine(d: dict, m: dict, j: dict) -> bool:
    """Is this job from BUCS? By its number and name; after a restart by the name BUCS gives and the user it prints as."""
    name = _one(j, "job-name")
    known = m["jobs"].get(_one(j, "job-id"))
    if known is not None:
        return name in (None, "", known)                                                      # some printers hide names; a number used again for another job has another name
    return bool(name) and str(name).startswith(MARK) and _one(j, "job-originating-user-name") == _user(d)


async def _jobs(d: dict, m: dict, loc: dict, net) -> list[dict] | None:
    try:
        r = await _ipp(d, loc, net, JOBS, [(INT, "limit", 50), (KEYWORD, "which-jobs", "not-completed"), (KEYWORD, "requested-attributes", JOB_WANTED)])
    except (ValueError, OSError, httpx.HTTPError, Trouble):
        return None
    if r["status"] > 0xFF:
        return None
    return [{"id": _one(j, "job-id"), "state": _one(j, "job-state"), "mine": (mine := _mine(d, m, j)), "name": str(_one(j, "job-name") or "")[:80].removeprefix(MARK) if mine else ""}
            for t, j in r["groups"] if t == JOB and isinstance(_one(j, "job-id"), int)]


async def _job(d: dict, loc: dict, net, jid: int) -> dict | None:
    """The state of one job, or None when the printer does not know it any more."""
    r = await _ipp(d, loc, net, JOB_ATTRS, [(INT, "job-id", jid), (KEYWORD, "requested-attributes", ["job-id", "job-state", "job-state-reasons"])])
    if r["status"] in (0x0406, 0x0407):
        return None
    if r["status"] > 0xFF or _one(_group(r, JOB), "job-state") is None:
        raise ValueError("no job state")
    return _group(r, JOB)


async def _send(d: dict, m: dict, loc: dict, net, fmt: str, doc: bytes, title: str, job: list, seconds: float) -> tuple[dict, list[str]]:
    """Print-Job, exactly once. Returns (job attributes, settings that the printer did not take)."""
    try:
        r = await asyncio.wait_for(_ipp(d, loc, net, PRINT, [(NAME, "job-name", title), (MIME, "document-format", fmt)], job, doc, httpx.Timeout(seconds, connect=min(ASK, seconds))), seconds)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise
    except (OSError, asyncio.TimeoutError, httpx.HTTPError, ValueError):
        raise _Unsure("BUCS sent the job, but the printer did not say whether it took it. Look at the printer before you print again, or it may come out twice.") from None
    if r["status"] > 0xFF:
        raise Trouble(_answer(r["status"]))
    j = _group(r, JOB)
    if isinstance(_one(j, "job-id"), int):
        m["jobs"][_one(j, "job-id")] = title
        while len(m["jobs"]) > 200:
            m["jobs"].pop(next(iter(m["jobs"])))
    words = {"copies": "the copies", "print-color-mode": "the colour setting", "sides": "both sides", "media": "the paper", "print-quality": "the quality"}
    return j, [words[k] for k in _group(r, UNSUPPORTED) if k in words]


async def _outcome(d: dict, loc: dict, net, j: dict) -> dict:
    """Watches a new job for a moment and says what the printer says."""
    jid, until, a = _one(j, "job-id"), asyncio.get_running_loop().time() + LOOK, {}
    quiet = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}
    if not isinstance(jid, int):
        return quiet
    while True:
        try:
            now = await _job(d, loc, net, jid)
            if now is None:
                return {"ok": True, "sure": False, "say": "The printer took the job and no longer lists it, so it is most likely finished. Look at the printer."}
            j = now
            st, why = _one(j, "job-state"), [str(x) for x in _all(j, "job-state-reasons")]
            if st not in (CANCELED, ABORTED, DONE):
                a = await _attrs(d, loc, net, ["printer-state", "printer-state-reasons"])
        except (ValueError, OSError, httpx.HTTPError, Trouble):                                # the job is out: a fault now is no "no"
            return quiet
        if st == DONE:
            if "queued-in-device" in why:                                                     # a print server that hears nothing more from the machine, RFC 8011 5.3.8
                return quiet
            bad = [w for w in why if w == "job-completed-with-errors"]
            return {"ok": True, "say": "Printed, but the printer reported a fault. Look at the pages." if bad else "Printed."}
        if st in (CANCELED, ABORTED):
            text = _words([w for w in why if w != "aborted-by-system" or len(why) == 1], JOB_WHY, ("none", "job-restartable"))
            return {"ok": False, "error": "The printer did not print it" + (f": {', '.join(text)}." if text else ". Look at its display.")}
        stuck = _one(a, "printer-state") == 5
        if st in (STUCK, HELD) or stuck:
            text = _words([w for w in why if w in JOB_WHY], JOB_WHY) or (_reasons(a) if stuck or st == STUCK else [])
            if st == HELD and not text and asyncio.get_running_loop().time() < until:
                await asyncio.sleep(STEP)
                continue
            return {"ok": True, "waiting": True, "say": f"The printer has the job, but it is waiting: {', '.join(text)}." if text else "The printer has the job, but it is waiting. Look at its display."}
        if asyncio.get_running_loop().time() >= until:
            return {"ok": True, "say": "Printing." if st == WORKING else "The printer has the job. It waits for its turn."}
        await asyncio.sleep(STEP)


async def _print(d: dict, key: str, value, net) -> dict:
    end = asyncio.get_running_loop().time() + ALL
    m, loc, a = await _printer(d, net)
    if not _can(a, PRINT):
        raise Trouble("This printer does not take print jobs from the network.")
    if _one(a, "printer-is-accepting-jobs") is False:
        raise Trouble("The printer takes no jobs at the moment. Look at its display.")
    s = _chosen(m, a, value)
    if key == "print_test":
        (docs, n), name = await asyncio.to_thread(_test_page, a, s), "test page"
    elif key == "print_text":
        text = _typed(value)
        if not text.strip():
            raise Trouble("Type some text first.")
        (docs, n), name = await asyncio.to_thread(_text_docs, a, s, text), "text"
    else:
        docs, n, name = await asyncio.to_thread(_file_docs, a, s, value)
    limits = [r[1] for k in ("job-k-octets-supported", {PDF: "pdf-k-octets-supported", JPEG: "jpeg-k-octets-supported"}.get(docs[0][0], "")) for r in _all(a, k) if isinstance(r, tuple)]
    if any(x > 0 and len(b) > x * 1024 for x in limits for _, b in docs):
        raise Trouble("The file is too large for this printer.")
    ch = _choices(a)
    job = ([(INT, "copies", s["copies"])] if s["copies"] > 1 else []) + [(ch[k][1], ch[k][0], s[k]) for k in ("color", "sides", "paper", "quality") if k in s]
    if "paper" not in s and (key != "print_file") and _media(a) in _all(a, "media-supported") and _takes(a, "media"):
        job.append((KEYWORD, "media", _media(a)))
    if docs[0][0].startswith("image/") and docs[0][0] != PWG and "fit" in _all(a, "print-scaling-supported"):      # PWG 5100.13 table 8
        job.append((KEYWORD, "print-scaling", "fit"))
    title, ignored, clock = _cut(MARK + name), [], asyncio.get_running_loop().time
    for i, (fmt, doc) in enumerate(docs):
        try:
            left = end - clock()
            if left < 1:                                                                      # devdrive.py waits 45 seconds: BUCS must not lose sight of a job that is on its way
                raise Trouble("It takes too long. Print it in smaller parts.")
            j, no = await _send(d, m, loc, net, fmt, doc, title, job, min(SEND, left))
        except Trouble as e:
            if i:
                raise Trouble(f"{i} of {len(docs)} pages went to the printer, then it stopped. {e}") from None
            raise
        ignored += [x for x in no if x not in ignored]
    try:
        out = await asyncio.wait_for(_outcome(d, loc, net, j), max(0.1, end + LAST - clock()))
    except asyncio.TimeoutError:                                                              # the printer has the job, only its answers are slow
        out = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}
    if out["ok"]:
        m["set"].pop("copies", None)                                                          # the next print is one copy again
        out["pages"], out["copies"] = n, s["copies"]
        if ignored:
            out["say"] += f" It did not take this setting: {', '.join(ignored)}."
    return out


async def _cancel(d: dict, value, net) -> dict:
    m, loc, a = await _printer(d, net)
    if not _can(a, CANCEL):
        raise Trouble("This printer does not let BUCS stop jobs. Stop it at the printer.")
    jobs = await _jobs(d, m, loc, net)
    if jobs is None:
        raise Trouble("The printer does not show its jobs. Stop it at the printer.")
    mine = [j for j in jobs if j["mine"]]
    if str(value or "all") not in ("all", "True"):
        mine = [j for j in mine if str(j["id"]) == str(value)]
        if not mine and any(str(j["id"]) == str(value) for j in jobs):
            raise Trouble("This job is not from BUCS. BUCS stops only its own print jobs.")
    if not mine:
        raise Trouble("BUCS has no print job there any more. It is finished or was stopped already.")
    sure, bad, going = True, "", []
    for j in mine:                                                                            # first the order for every job, then one wait for all of them
        r = await _ipp(d, loc, net, CANCEL, [(INT, "job-id", j["id"])])
        if r["status"] > 0xFF:
            bad = "The job is already finished." if r["status"] == 0x0404 else _answer(r["status"])      # RFC 8011 4.3.3
        else:
            going.append(j["id"])
    until = asyncio.get_running_loop().time() + LOOK
    while going and sure:
        for jid in list(going):
            try:
                now = await _job(d, loc, net, jid)
            except (ValueError, OSError, httpx.HTTPError, Trouble):
                sure = False
                break
            st = _one(now or {}, "job-state")
            if st == DONE:
                bad = "The job was finished before it could be stopped."
            if now is None or st in (CANCELED, ABORTED, DONE):
                going.remove(jid)
        if going and asyncio.get_running_loop().time() >= until:
            sure = False
        elif going and sure:
            await asyncio.sleep(STEP)
    if bad:
        return {"ok": False, "error": bad}
    return {"ok": True, "say": "Stopped."} if sure else {"ok": True, "sure": False, "say": "The printer is stopping the job. A page that is on its way may still come out."}


async def _identify(d: dict, net) -> dict:
    _, loc, a = await _printer(d, net)
    if not _can(a, IDENTIFY):
        raise Trouble("This printer can't blink or beep on request.")
    acts = [x for x in ("flash", "sound", "display") if x in _all(a, "identify-actions-supported")]      # PWG 5100.13 table 2
    r = await _ipp(d, loc, net, IDENTIFY, ([(KEYWORD, "identify-actions", acts)] if acts else []) + ([(TEXT, "message", "BUCS is looking for this printer")] if "display" in acts else []))
    if r["status"] > 0xFF:
        raise Trouble(_answer(r["status"]))
    signs = [t for k, t in (("flash", "blinks"), ("sound", "beeps"), ("display", "shows a message")) if k in acts]
    return {"ok": True, "say": f"The printer took the order. Look for the one that {' and '.join(signs) or 'reacts'}."}


# ── the interface of devdrive.py ──────────────────────────────────
def _page(ip: str, m: dict) -> list[dict]:
    """The printer's own web page, only at the printer's own address and only if something answers there."""
    more = str(_one(m["a"], "printer-more-info") or "")
    u = urlsplit(more) if re.fullmatch(r"https?://[!-~]{1,300}", more) else None
    try:
        own = more if u and u.hostname == ip and not u.username and not re.search(r"[\"'<>\\]", more) else ""
    except ValueError:
        own = ""
    href = own or (f"http://{_host(ip)}/" if WEB in m["open"] else f"https://{_host(ip)}/" if IPPS in m["open"] else f"http://{_host(ip)}/" if u else "")
    return [control("page", "button", "Open the printer's own page", href=href, group="more")] if href else []


async def status(d: dict, net) -> dict:
    ip = await net.ip(d)
    m = _mem(d)
    try:
        m, loc, a = await _printer(d, net)
    except _SignIn as e:
        return {"online": True, "auth": False, "detail": str(e), "controls": _page(ip, m)}
    except Trouble as e:
        return {"online": True, "detail": str(e), "controls": _page(ip, m)}
    except (ValueError, OSError, httpx.HTTPError):
        m["a"] = {}
        if not m["open"]:
            return {"online": False, "detail": "The printer can't be reached. Is it switched on and in the same network?", "controls": []}
        if RAW in m["open"]:
            return {"online": True, "detail": NO_IPP + ".", "controls": _page(ip, m)}
        return {"online": True, "detail": "Something answers here, but it does not offer printing (IPP). If it is a printer, switch on IPP in its network settings.", "controls": _page(ip, m)}
    st, jobs = _one(a, "printer-state"), await _jobs(d, m, loc, net) if _can(a, JOBS) else None
    accepts, sup, now = _one(a, "printer-is-accepting-jobs") is not False, supplies(a), _reasons(a, False)
    word = {3: "Ready", 4: "Printing", 5: "Stopped"}.get(st, "Answers")                       # RFC 8011 5.4.11
    parts = [f"{word}: {', '.join(now)}" if now else word]
    if not accepts:
        parts.append("it takes no jobs at the moment")
    parts += [f"{s['name']} {s['level']} %" for s in sup if s["low"]][:4]
    n = len(jobs) if jobs is not None else _one(a, "queued-job-count", 0)
    if isinstance(n, int) and n > 0:
        parts.append("1 job" if n == 1 else f"{n} jobs")
    c, s = [], {}
    if _can(a, PRINT) and accepts:
        try:
            s = _chosen(m, a)
        except Trouble:
            m["set"].pop("copies", None)
            s = _chosen(m, a)
        if _makes(a):
            c += [control("print_test", "button", "Print a test page", group="print", ask=_uses(1, s["copies"])), control("print_text", "text", "Print this text", group="print", ask=_uses(None, s["copies"]))]
        kinds = [".pdf"] * (PDF in _formats(a)) + [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".txt", ".md", ".csv", ".log"] * _makes(a)
        if kinds:
            c.append(control("print_file", "media", "Print a file", group="print", url=False, ask=_uses(None, s["copies"]), accept=kinds))
            if _most(a) > 1:
                c.append(control("copies", "slider", "Copies for the next print", s["copies"], min=1, max=_most(a), group="print"))
            c += [control(k, "choice", f"{label} for the next print", s.get(k, _default(a, k, opts)), options=opts, group="print") for k, (_, _, label, opts) in _choices(a).items()]
    mine = [j for j in jobs or [] if j["mine"]]
    if mine and _can(a, CANCEL):
        if len(mine) == 1:
            c.append(control("cancel", "button", f"Stop BUCS's job: {mine[0]['name'] or mine[0]['id']}", mine[0]["id"], group="print"))
        else:
            c.append(control("cancel", "choice", "Stop a job of BUCS", options=[*[[j["id"], j["name"] or f"Job {j['id']}"] for j in mine], ["all", "All of them"]], group="print"))
    if _can(a, IDENTIFY):
        c.append(control("identify", "button", "Blink or beep to show which printer it is", group="more"))
    c += _page(ip, m)
    pages = next((x for k in ("printer-impressions-completed", "printer-pages-completed", "printer-media-sheets-completed") if isinstance(x := _one(a, k), int)), None)
    return {"online": True, "detail": " · ".join(parts), "controls": c,
            "state": {"name": _cut(str(_one(a, "printer-info") or _one(a, "printer-name") or ""), 80), "model": _cut(str(_one(a, "printer-make-and-model") or ""), 80), "place": _cut(str(_one(a, "printer-location") or ""), 80), "printer": word.lower(),
                      "reasons": _reasons(a), "supplies": sup, "trays": trays(a), "paper": [_paper(x) for x in dict.fromkeys(_all(a, "media-ready"))][:12], "formats": _formats(a)[:40], "color": bool(_one(a, "color-supported")),
                      "duplex": any(str(x).startswith("two-sided") for x in _all(a, "sides-supported")), "pages_printed": pages, "jobs": n if isinstance(n, int) else None, "own_jobs": mine, "secure": loc["scheme"] == "https"}}


async def order(d: dict, key: str, value, net) -> dict:
    if key in ("print_test", "print_text", "print_file"):
        return await _print(d, key, value, net)
    if key == "cancel":
        return await _cancel(d, value, net)
    if key == "identify":
        return await _identify(d, net)
    if key == "page":
        ip = await net.ip(d)
        href = next((c["href"] for c in _page(ip, _mem(d))), f"http://{_host(ip)}/")
        return {"ok": True, "href": href, "say": f"The printer's own page is {href}"}
    if key in ("copies", "color", "sides", "paper", "quality"):                               # a choice for the next print: BUCS keeps it, the printer hears it with the job
        m, _, a = await _printer(d, net)
        if value in (None, ""):
            raise Trouble("Choose one of the settings first.")
        s = _chosen(m, a, {key: value})
        m["set"][key] = s[key]
        text = f"{s['copies']} {'copy' if s['copies'] == 1 else 'copies'}" if key == "copies" else next(o[1] for o in _choices(a)[key][3] if o[0] == s[key])
        return {"ok": True, "say": f"For the next print: {text}."}
    raise Trouble("This printer has no such button.")


async def find(ip: str, net) -> dict | None:
    """IPP decides. A web page alone proves nothing, and an open port 9100 only looks like a printer."""
    d = {"host": ip}
    try:
        m, loc, a = await _printer(d, net)
    except _SignIn:
        loc = _mem(d)["tried"]
        return {"kind": "printer", "name": "Printer", "model": "", "port": loc["port"], "path": loc["path"], "sure": 2, "note": "The printer wants a sign-in. Add its user name and password."}
    except (ValueError, OSError, httpx.HTTPError, Trouble):
        return {"kind": "printer", "name": "Printer", "model": "", "sure": 0, "note": NO_IPP} if RAW in _mem(d)["open"] else None
    model = _cut(str(_one(a, "printer-make-and-model") or ""), 80)
    return {"kind": "printer", "name": _cut(str(_one(a, "printer-info") or model or _one(a, "printer-name") or "Printer"), 60), "model": model, "port": loc["port"], "path": loc["path"], "sure": 3}
