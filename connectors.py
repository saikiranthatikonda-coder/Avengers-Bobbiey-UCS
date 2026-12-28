"""CONNECTIONS HUB (v9.1) — sign in once per account; BUCS keeps the dashboard and every agent up to date.

Each connector is a ONE-TIME sign-in. After that a background loop re-syncs every 5 minutes, feeds
the AGENDA (events, mail, tasks) and the unified SOCIAL feed, and records every change (new /
moved / cancelled meeting, new mail) in the agenda change feed that all agents are told about.

  google     Google Calendar · Gmail · Tasks        existing sign-in (google_sync.py) — one browser consent
  microsoft  Outlook / Microsoft 365: calendar,     device-code sign-in: BUCS shows a short code, you
             mail, To Do                            approve it once at microsoft.com/devicelogin
  github     GitHub notifications                   device-code sign-in at github.com/login/device
  bluesky    Bluesky notifications                  handle + an APP PASSWORD (Settings → App passwords).
                                                    Only session tokens are kept, never the password.
  mastodon   Mastodon notifications (any server)    BUCS registers itself on your server and you approve
                                                    once in the browser (redirects back to this dashboard)
  ics        ANY calendar via its private ICS link  Apple iCloud, Outlook.com, Zoho, Proton, school/work
                                                    calendars… paste the link once

Microsoft and GitHub sign-in need a public app ID (a "client ID", not a secret) registered once by the
BUCS owner; it can ship in connectors_public.json or be pasted in the panel. Platforms without a
usable personal API are listed honestly as unavailable, with the reason.

Tokens live in .update/connectors.json (git-ignored, never returned by any endpoint). Read-only
scopes everywhere. Disconnecting deletes the tokens and removes that account's data at once.

  GET  /api/connectors                       status of every connector + social feed + agenda changes
  POST /api/connectors/{key}/connect         start the sign-in (commander)
  POST /api/connectors/{key}/disconnect      forget the account (commander)
  POST /api/connectors/{key}/sync            sync now (commander)
  POST /api/connectors/{key}/client          set the public app ID for microsoft / github (commander)
  GET  /connect/mastodon/callback            OAuth redirect target (state-checked)
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import secrets
import socket
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from atomicio import atomic_write_text
import plain

HERE = Path(__file__).resolve().parent
STORE = HERE / ".update" / "connectors.json"
PUBLIC = HERE / "connectors_public.json"
UA = "BUCS-Connections/1.0 (+https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/)"
SYNC_EVERY = 300
HTTP_TIMEOUT = 20.0
WINDOW_DAYS = 7

MS_SCOPES = "offline_access User.Read Calendars.Read Mail.Read Tasks.Read"
GH_SCOPES = "notifications read:user"
MASTO_SCOPES = "read:notifications read:accounts"

CATALOG = [
    # key, name, reads, sign-in kind
    ("google", "Google", "Calendar · Gmail · Tasks", "browser"),
    ("microsoft", "Microsoft 365 / Outlook", "Outlook calendar · mail · To Do", "device"),
    ("github", "GitHub", "notifications (PRs, issues, mentions, reviews)", "device"),
    ("bluesky", "Bluesky", "notifications (mentions, replies, follows, likes)", "app-password"),
    ("mastodon", "Mastodon", "notifications from your server", "browser"),
    ("ics", "Any calendar (ICS link)", "iCloud · Outlook.com · Zoho · Proton · school/work calendars", "link"),
]
UNAVAILABLE = [
    ("X (Twitter)", "Reading your timeline or mentions needs a paid X API plan."),
    ("Instagram · Facebook", "Meta only allows this for business or creator accounts after its app review."),
    ("WhatsApp", "There is no API for personal WhatsApp accounts (WhatsApp Business only)."),
    ("LinkedIn", "LinkedIn does not offer your feed or messages to third-party apps."),
    ("Apple Calendar", "Use “Any calendar (ICS link)”: share the calendar publicly in iCloud and paste its link."),
]


def _now() -> float:
    return time.time()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local(dt: datetime) -> datetime:
    """Aware → naive local time (the agenda works in local naive datetimes)."""
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def safe_https(url: str) -> str | None:
    """Only public http(s) URLs (no localhost / private networks): blocks SSRF from a pasted link."""
    url = (url or "").strip()
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    try:
        u = urlparse(url)
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        return None
    host = u.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        return None
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            return None
    except ValueError:
        pass
    return url


def _resolves_public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


# ───────────────────────── ICS (any calendar) ─────────────────────────

def _unfold(text: str) -> list[str]:
    out: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _ics_dt(val: str, params: str) -> tuple[datetime, bool] | None:
    """(local naive datetime, all_day). Handles UTC 'Z', floating, TZID (via zoneinfo) and DATE."""
    val = val.strip()
    try:
        if "VALUE=DATE" in params.upper() or re.fullmatch(r"\d{8}", val):
            return datetime.strptime(val[:8], "%Y%m%d"), True
        if val.endswith("Z"):
            return _local(datetime.strptime(val, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)), False
        dt = datetime.strptime(val[:15], "%Y%m%dT%H%M%S")
        m = re.search(r"TZID=([^;:]+)", params)
        if m:
            try:
                from zoneinfo import ZoneInfo
                return _local(dt.replace(tzinfo=ZoneInfo(m.group(1).strip('"')))), False
            except Exception:
                pass
        return dt, False
    except ValueError:
        return None


_DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _expand(start: datetime, rule: str, exdates: set, win_start: datetime, win_end: datetime, limit: int = 400) -> list[datetime]:
    """Occurrences of an RRULE inside the window. Supports FREQ=DAILY/WEEKLY/MONTHLY/YEARLY with
    INTERVAL, COUNT, UNTIL and (weekly) BYDAY — what calendar apps actually emit for meetings."""
    r = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq = r.get("FREQ", "").upper()
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        return [start] if win_start <= start < win_end else []
    interval = max(1, int(r.get("INTERVAL", "1") or 1))
    count = int(r["COUNT"]) if r.get("COUNT", "").isdigit() else None
    until = None
    if r.get("UNTIL"):
        u = _ics_dt(r["UNTIL"], "")
        until = u[0] if u else None
        if until and len(r["UNTIL"]) == 8:
            until = until + timedelta(days=1)
    byday = [_DAYS[d[-2:]] for d in r.get("BYDAY", "").split(",") if d[-2:] in _DAYS] if freq == "WEEKLY" else []
    out, n, i = [], 0, 0
    while i < 5000:
        if freq == "DAILY":
            cands = [start + timedelta(days=i * interval)]
        elif freq == "WEEKLY":
            wk = start + timedelta(weeks=i * interval)
            monday = wk - timedelta(days=wk.weekday())
            cands = sorted(monday + timedelta(days=d) for d in (byday or [start.weekday()]))
            cands = [c.replace(hour=start.hour, minute=start.minute, second=start.second) for c in cands if c >= start]
        elif freq == "MONTHLY":
            mth = start.month - 1 + i * interval
            y, mo = start.year + mth // 12, mth % 12 + 1
            try:
                cands = [start.replace(year=y, month=mo)]
            except ValueError:
                cands = []
        else:
            try:
                cands = [start.replace(year=start.year + i * interval)]
            except ValueError:
                cands = []
        i += 1
        stop = False
        for c in cands:
            if until and c >= until:
                stop = True
                break
            n += 1
            if count is not None and n > count:
                stop = True
                break
            if c >= win_end:
                stop = True
                break
            if c >= win_start and c not in exdates:
                out.append(c)
                if len(out) >= limit:
                    return out
        if stop:
            break
    return out


def parse_ics(text: str, now: datetime | None = None, days: int = WINDOW_DAYS) -> list[dict]:
    """VEVENTs (incl. recurring) starting within [now - 1 h, now + days] → agenda dicts."""
    now = now or datetime.now()
    win_start, win_end = now - timedelta(hours=1), now + timedelta(days=days)
    events, cur, overrides = [], None, {}
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"ex": set()}
        elif line == "END:VEVENT" and cur is not None:
            events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            name, val = line.split(":", 1)
            key, _, params = name.partition(";")
            key = key.upper()
            if key in ("DTSTART", "DTEND", "RECURRENCE-ID"):
                d = _ics_dt(val, params)
                if d:
                    cur[key] = d
            elif key == "EXDATE":
                for v in val.split(","):
                    d = _ics_dt(v, params)
                    if d:
                        cur["ex"].add(d[0])
            elif key in ("SUMMARY", "LOCATION", "RRULE", "UID", "STATUS", "URL", "DURATION"):
                cur[key] = val.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").strip()
    out = []
    for e in events:
        if "RECURRENCE-ID" in e and e.get("UID"):
            overrides.setdefault(e["UID"], set()).add(e["RECURRENCE-ID"][0])
    for e in events:
        if "DTSTART" not in e or e.get("STATUS", "").upper() == "CANCELLED":
            continue
        start, all_day = e["DTSTART"]
        if "DTEND" in e:
            dur = max(5, int((e["DTEND"][0] - start).total_seconds() // 60))
        else:
            m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?", e.get("DURATION", "") or "")
            dur = (int(m.group(1) or 0) * 1440 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)) if m and any(m.groups()) else (1440 if all_day else 30)
        ws = win_start - timedelta(minutes=dur)          # keep events that are still running (all-day today …)
        if e.get("RRULE") and "RECURRENCE-ID" not in e:
            ex = e["ex"] | overrides.get(e.get("UID"), set())
            starts = _expand(start, e["RRULE"], ex, ws, win_end)
        else:
            starts = [start] if ws <= start < win_end else []
        for s in starts:
            out.append({"title": e.get("SUMMARY") or "(untitled)", "start": s, "duration_min": dur,
                        "location": e.get("LOCATION") or "", "url": e.get("URL") or "", "all_day": all_day})
    out.sort(key=lambda x: x["start"])
    return out[:200]


# ───────────────────────── parsers for the APIs (pure, tested) ─────────────────────────

def _graph_dt(o: dict) -> datetime | None:
    try:
        return _local(datetime.fromisoformat((o or {}).get("dateTime", "")[:26].rstrip("Z")).replace(tzinfo=timezone.utc))
    except ValueError:
        return None


def parse_graph_events(payload: dict) -> list[dict]:
    out = []
    for it in (payload or {}).get("value") or []:
        if it.get("isCancelled"):
            continue
        s, e = _graph_dt(it.get("start")), _graph_dt(it.get("end"))
        if not s:
            continue
        join = ((it.get("onlineMeeting") or {}).get("joinUrl")) or ""
        out.append({"title": it.get("subject") or "(no title)", "start": s,
                    "duration_min": max(5, int(((e or s + timedelta(minutes=30)) - s).total_seconds() // 60)),
                    "location": ((it.get("location") or {}).get("displayName")) or "",
                    "organizer": (((it.get("organizer") or {}).get("emailAddress")) or {}).get("name") or "",
                    "attendee_count": len(it.get("attendees") or []), "meet_link": join,
                    "meet_provider": "Microsoft Teams" if "teams." in join else ("Video call" if join else ""),
                    "response": ((it.get("responseStatus") or {}).get("response")) or "",
                    "priority": "high" if it.get("importance") == "high" else "normal", "url": it.get("webLink") or ""})
    return out


def parse_graph_mail(payload: dict) -> list[dict]:
    out = []
    for m in (payload or {}).get("value") or []:
        fr = ((m.get("from") or {}).get("emailAddress")) or {}
        try:
            ts = datetime.fromisoformat((m.get("receivedDateTime") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
        out.append({"subject": m.get("subject") or "(no subject)", "sender": f"{fr.get('name') or ''} <{fr.get('address') or ''}>".strip(),
                    "received_ts": ts, "snippet": (m.get("bodyPreview") or "")[:200], "url": m.get("webLink") or "",
                    "priority": "priority" if m.get("importance") == "high" or m.get("flag", {}).get("flagStatus") == "flagged" else "normal"})
    return out


def parse_github(payload: list) -> list[dict]:
    out = []
    for n in payload or []:
        sub, repo = n.get("subject") or {}, n.get("repository") or {}
        url = sub.get("url") or ""
        html = re.sub(r"^https://api\.github\.com/repos/", "https://github.com/", url).replace("/pulls/", "/pull/") if url else (repo.get("html_url") or "")
        try:
            ts = datetime.fromisoformat((n.get("updated_at") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
        out.append({"id": "gh:" + str(n.get("id")), "kind": (n.get("reason") or "").replace("_", " "), "title": sub.get("title") or "",
                    "who": repo.get("full_name") or "", "ts": ts, "url": html, "unread": bool(n.get("unread")),
                    "detail": sub.get("type") or ""})
    return out


def parse_bluesky(payload: dict) -> list[dict]:
    out = []
    for n in (payload or {}).get("notifications") or []:
        a = n.get("author") or {}
        handle = a.get("handle") or ""
        reason = n.get("reason") or ""
        uri = n.get("uri") or ""
        rkey = uri.rsplit("/", 1)[-1] if "/app.bsky.feed.post/" in uri else ""
        url = f"https://bsky.app/profile/{handle}/post/{rkey}" if rkey and handle else (f"https://bsky.app/profile/{handle}" if handle else "")
        text = ((n.get("record") or {}).get("text") or "")[:200]
        try:
            ts = datetime.fromisoformat((n.get("indexedAt") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
        out.append({"id": "bsky:" + uri + ":" + reason, "kind": reason, "who": a.get("displayName") or handle, "title": text,
                    "ts": ts, "url": url, "unread": not n.get("isRead", True)})
    return out


def parse_mastodon(payload: list) -> list[dict]:
    out = []
    for n in payload or []:
        a = n.get("account") or {}
        st = n.get("status") or {}
        text = re.sub(r"<[^>]+>", " ", st.get("content") or "")
        text = re.sub(r"\s+", " ", text).strip()[:200]
        try:
            ts = datetime.fromisoformat((n.get("created_at") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
        out.append({"id": "masto:" + str(n.get("id")), "kind": n.get("type") or "", "who": a.get("display_name") or a.get("acct") or "",
                    "title": text, "ts": ts, "url": st.get("url") or a.get("url") or "", "unread": True})
    return out


# ───────────────────────── the hub ─────────────────────────

class Connectors:
    def __init__(self, state: dict | None = None, store: Path = STORE, public: Path = PUBLIC, fetch=None, now=_now, audit=None):
        self.state = state if state is not None else {}
        self.store, self.public, self._fetch, self.now, self._audit = store, public, fetch, now, audit
        self.data: dict = self._load()
        self.status: dict[str, dict] = {}
        self.feed: dict[str, list[dict]] = {}
        self.pending: dict[str, dict] = {}            # in-progress sign-ins (device codes, oauth state)
        self.locks: dict[str, asyncio.Lock] = {}

    # ── storage (tokens never leave this file) ──
    def _load(self) -> dict:
        try:
            return json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps(self.data, indent=1))

    def client_id(self, key: str) -> str:
        own = (self.data.get("_clients") or {}).get(key)
        if own:
            return own
        try:
            return (json.loads(self.public.read_text(encoding="utf-8")).get(key) or {}).get("client_id") or ""
        except (OSError, ValueError):
            return ""

    # ── http ──
    async def _req(self, method: str, url: str, **kw):
        if self._fetch:
            return await self._fetch(method, url, **kw)
        import httpx
        headers = {"User-Agent": UA, "Accept": "application/json", **(kw.pop("headers", None) or {})}
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=kw.pop("follow", False)) as c:
            r = await c.request(method, url, headers=headers, **kw)
            ctype = r.headers.get("content-type", "")
            body = r.json() if "json" in ctype else r.text
            return r.status_code, body

    def _st(self, key: str, **kw) -> None:
        self.status.setdefault(key, {}).update(kw)

    # ── public view ──
    def connected(self, key: str) -> bool:
        if key == "google":
            g = self.state.get("gcal")
            return bool(g and g.token_present())
        if key == "ics":
            return bool(self.data.get("ics"))
        return bool((self.data.get(key) or {}).get("token") or (self.data.get(key) or {}).get("refresh"))

    def snapshot(self) -> dict:
        items = []
        for key, name, reads, kind in CATALOG:
            st = dict(self.status.get(key) or {})
            d = self.data.get(key) or {}
            item = {"key": key, "name": name, "reads": reads, "signin": kind, "connected": self.connected(key),
                    "account": d.get("account") if isinstance(d, dict) else None, "last_sync": st.get("last_sync"),
                    "error": st.get("error"), "counts": st.get("counts") or {}, "pending": self.pending.get(key, {}).get("public")}
            if key in ("microsoft", "github"):
                item["needs_client_id"] = not self.client_id(key)
            if key == "google":
                g = self.state.get("gcal")
                gs = g.status() if g else {}
                item.update(account=gs.get("account"), last_sync=gs.get("last_sync"), error=gs.get("last_error"),
                            needs_setup=not gs.get("credentials_present"),
                            counts={"events": gs.get("event_count", 0), "tasks": gs.get("task_count", 0)})
            if key == "ics":
                item["calendars"] = [{"name": c["name"], "host": urlparse(c["url"]).hostname} for c in self.data.get("ics") or []]
            items.append(item)
        t = time.time()                                                           # newest first; what is still to come (bookings) after that, the next one first
        feed = sorted((n for v in self.feed.values() for n in v), key=lambda n: ((n.get("ts") or 0) > t, abs(t - (n.get("ts") or 0))))[:40]
        ag = self.state.get("agenda")
        return {"connectors": items, "unavailable": [{"name": n, "why": w} for n, w in UNAVAILABLE],
                "feed": feed, "feed_unread": sum(1 for n in feed if n.get("unread")),
                "changes": ag.recent_changes(limit=15)[::-1] if ag else [], "sync_every_s": SYNC_EVERY,
                "privacy": "Read-only access. Tokens stay in .update/connectors.json on this PC and are never shown or uploaded."}

    def summary(self) -> str:
        s = self.snapshot()
        on = [c["name"] for c in s["connectors"] if c["connected"]]
        ch = s["changes"][:3]
        return (f"Connected: {', '.join(on) if on else 'nothing yet'}. {plain.many(s['feed_unread'], 'unread social notification')}. "
                + ("Latest agenda changes: " + "; ".join(c["text"] for c in ch) + "." if ch else "No agenda changes since start-up."))

    # ── sign-in ──
    async def connect(self, key: str, body: dict, base_url: str = "") -> dict:
        if key == "google":
            g = self.state.get("gcal")
            if g is None:
                return {"ok": False, "error": "Google sync is not loaded"}
            if not g.credentials_present():
                cfg = self._public_google()
                if cfg:
                    g.save_client_config(cfg)
                else:
                    return {"ok": False, "needs_setup": True,
                            "error": "Google needs a one-time OAuth app file. Upload it below (UPLOAD GOOGLE APP FILE), or ship one in connectors_public.json."}
            r = await g.connect()
            if r.get("ok"):
                asyncio.ensure_future(self.sync("google"))
            return r
        if key in ("microsoft", "github"):
            return await self._device_start(key)
        if key == "bluesky":
            return await self._bsky_login(str(body.get("handle") or ""), str(body.get("app_password") or ""))
        if key == "mastodon":
            return await self._masto_start(str(body.get("instance") or ""), base_url)
        if key == "ics":
            return await self._ics_add(str(body.get("name") or ""), str(body.get("url") or ""))
        return {"ok": False, "error": "unknown connector"}

    def _public_google(self) -> str | None:
        try:
            g = json.loads(self.public.read_text(encoding="utf-8")).get("google") or {}
        except (OSError, ValueError):
            return None
        return json.dumps({"installed": g["installed"]}) if isinstance(g.get("installed"), dict) and g["installed"].get("client_id") else None

    async def disconnect(self, key: str, index: int | None = None) -> dict:
        ag = self.state.get("agenda")
        if key == "google":
            g = self.state.get("gcal")
            if g:
                try:
                    g.token_path.unlink(missing_ok=True)
                except OSError:
                    pass
                g.connected = False
            if ag:
                ag.clear_source("google")
                ag.tasks = []
        elif key == "ics" and index is not None:
            cals = self.data.get("ics") or []
            if 0 <= index < len(cals):
                gone = cals.pop(index)
                if ag:
                    ag.clear_source("ics:" + gone["id"])
        else:
            if key == "ics":
                for c in self.data.get("ics") or []:
                    if ag:
                        ag.clear_source("ics:" + c["id"])
            self.data.pop(key, None)
            if ag:
                ag.clear_source(key)
        self.feed.pop(key, None)
        self.status.pop(key, None)
        self.pending.pop(key, None)
        self._save()
        return {"ok": True}

    # device-code flows (Microsoft, GitHub): the user approves on the provider's own site
    async def _device_start(self, key: str) -> dict:
        cid = self.client_id(key)
        if not cid:
            return {"ok": False, "needs_client_id": True,
                    "error": f"{'Microsoft' if key == 'microsoft' else 'GitHub'} sign-in needs the BUCS app ID once (see the panel's setup note)."}
        if key == "microsoft":
            code, d = await self._req("POST", "https://login.microsoftonline.com/common/oauth2/v2.0/devicecode",
                                      data={"client_id": cid, "scope": MS_SCOPES})
        else:
            code, d = await self._req("POST", "https://github.com/login/device/code", data={"client_id": cid, "scope": GH_SCOPES})
        if code != 200 or not isinstance(d, dict) or not d.get("device_code"):
            return {"ok": False, "error": f"sign-in could not start (HTTP {code}{': ' + str(d.get('error_description') or d.get('error'))[:120] if isinstance(d, dict) else ''})"}
        pub = {"user_code": d["user_code"], "verification_uri": d.get("verification_uri") or d.get("verification_url"),
               "expires_at": self.now() + int(d.get("expires_in") or 900)}
        self.pending[key] = {"device_code": d["device_code"], "interval": int(d["interval"]) if d.get("interval") is not None else 5, "public": pub}
        asyncio.ensure_future(self._device_poll(key, cid))
        return {"ok": True, **pub, "message": f"Open {pub['verification_uri']} and enter the code {pub['user_code']}."}

    async def _device_poll(self, key: str, cid: str) -> None:
        p = self.pending.get(key)
        while p and self.now() < p["public"]["expires_at"]:
            await asyncio.sleep(p["interval"])
            if self.pending.get(key) is not p:
                return
            if key == "microsoft":
                code, d = await self._req("POST", "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                                          data={"grant_type": "urn:ietf:params:oauth:grant-type:device_code", "client_id": cid, "device_code": p["device_code"]})
            else:
                code, d = await self._req("POST", "https://github.com/login/oauth/access_token",
                                          data={"grant_type": "urn:ietf:params:oauth:grant-type:device_code", "client_id": cid, "device_code": p["device_code"]})
            d = d if isinstance(d, dict) else {}
            err = d.get("error")
            if err in ("authorization_pending",):
                continue
            if err == "slow_down":
                p["interval"] += 5
                continue
            if err or not d.get("access_token"):
                self.pending.pop(key, None)
                self._st(key, error=f"sign-in ended: {err or 'no token'}")
                return
            self.data[key] = {"token": d["access_token"], "refresh": d.get("refresh_token"),
                              "expires": self.now() + int(d.get("expires_in") or 3600) if key == "microsoft" else None}
            self.pending.pop(key, None)
            self._save()
            await self._audited(f"connectors.{key}.connected", "device-code sign-in approved")
            await self.sync(key)
            return
        self.pending.pop(key, None)

    async def _ms_token(self) -> str | None:
        d = self.data.get("microsoft") or {}
        if d.get("token") and (d.get("expires") or 0) - 120 > self.now():
            return d["token"]
        if not d.get("refresh"):
            return None
        code, r = await self._req("POST", "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                                  data={"grant_type": "refresh_token", "client_id": self.client_id("microsoft"),
                                        "refresh_token": d["refresh"], "scope": MS_SCOPES})
        if code != 200 or not isinstance(r, dict) or not r.get("access_token"):
            self._st("microsoft", error="Microsoft sign-in expired: connect again")
            return None
        d.update(token=r["access_token"], refresh=r.get("refresh_token") or d["refresh"], expires=self.now() + int(r.get("expires_in") or 3600))
        self.data["microsoft"] = d
        self._save()
        return d["token"]

    # Bluesky: handle + app password → session tokens (the password itself is never stored)
    async def _bsky_login(self, handle: str, app_pw: str) -> dict:
        handle, app_pw = handle.strip().lstrip("@"), app_pw.strip()
        if not handle or not app_pw:
            return {"ok": False, "error": "enter your Bluesky handle and an app password (Settings → Privacy and security → App passwords)"}
        if not re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}", app_pw):
            return {"ok": False, "error": "that is not an app password: create one under Settings → App passwords (never use your main password)"}
        code, d = await self._req("POST", "https://bsky.social/xrpc/com.atproto.server.createSession", json={"identifier": handle, "password": app_pw})
        if code != 200 or not isinstance(d, dict) or not d.get("accessJwt"):
            return {"ok": False, "error": "Bluesky refused the sign-in: check the handle and app password"}
        pds = "https://bsky.social"
        for svc in ((d.get("didDoc") or {}).get("service") or []):
            if svc.get("type") == "AtprotoPersonalDataServer" and safe_https(svc.get("serviceEndpoint") or ""):
                pds = svc["serviceEndpoint"].rstrip("/")
        self.data["bluesky"] = {"token": d["accessJwt"], "refresh": d.get("refreshJwt"), "account": d.get("handle"), "pds": pds}
        self._save()
        await self._audited("connectors.bluesky.connected", f"@{d.get('handle')}")
        await self.sync("bluesky")
        return {"ok": True, "account": d.get("handle")}

    async def _bsky_refresh(self) -> bool:
        d = self.data.get("bluesky") or {}
        if not d.get("refresh"):
            return False
        code, r = await self._req("POST", d.get("pds", "https://bsky.social") + "/xrpc/com.atproto.server.refreshSession",
                                  headers={"Authorization": "Bearer " + d["refresh"]})
        if code != 200 or not isinstance(r, dict) or not r.get("accessJwt"):
            return False
        d.update(token=r["accessJwt"], refresh=r.get("refreshJwt") or d["refresh"])
        self._save()
        return True

    # Mastodon: BUCS registers itself on the user's server, the browser redirects back to this dashboard
    async def _masto_start(self, instance: str, base_url: str) -> dict:
        inst = instance.strip().lower().removeprefix("https://").removeprefix("http://").strip("/").lstrip("@")
        if "@" in inst:
            inst = inst.rsplit("@", 1)[-1]
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", inst) or not safe_https("https://" + inst):
            return {"ok": False, "error": "enter your Mastodon server, e.g. mastodon.social"}
        redirect = (base_url.rstrip("/") or "http://127.0.0.1:8765") + "/connect/mastodon/callback"
        code, app = await self._req("POST", f"https://{inst}/api/v1/apps",
                                    data={"client_name": "BUCS Command Center", "redirect_uris": redirect, "scopes": MASTO_SCOPES,
                                          "website": "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/"})
        if code != 200 or not isinstance(app, dict) or not app.get("client_id"):
            return {"ok": False, "error": f"{inst} did not accept the app registration (HTTP {code})"}
        state = secrets.token_urlsafe(24)
        self.pending["mastodon"] = {"state": state, "instance": inst, "client_id": app["client_id"], "client_secret": app.get("client_secret"),
                                    "redirect": redirect, "public": {"instance": inst, "expires_at": self.now() + 600}}
        url = f"https://{inst}/oauth/authorize?" + urlencode({"client_id": app["client_id"], "scope": MASTO_SCOPES, "redirect_uri": redirect,
                                                                "response_type": "code", "state": state})
        return {"ok": True, "authorize_url": url}

    async def masto_callback(self, code: str, state: str) -> tuple[bool, str]:
        p = self.pending.get("mastodon")
        if not p or not secrets.compare_digest(state or "", p["state"]) or self.now() > p["public"]["expires_at"]:
            return False, "This sign-in link is not valid any more. Start again from the Connections Hub."
        sc, tok = await self._req("POST", f"https://{p['instance']}/oauth/token",
                                  data={"grant_type": "authorization_code", "code": code, "client_id": p["client_id"],
                                        "client_secret": p["client_secret"], "redirect_uri": p["redirect"], "scope": MASTO_SCOPES})
        self.pending.pop("mastodon", None)
        if sc != 200 or not isinstance(tok, dict) or not tok.get("access_token"):
            return False, "Mastodon did not issue a token."
        self.data["mastodon"] = {"token": tok["access_token"], "instance": p["instance"]}
        sc2, me = await self._req("GET", f"https://{p['instance']}/api/v1/accounts/verify_credentials", headers={"Authorization": "Bearer " + tok["access_token"]})
        if sc2 == 200 and isinstance(me, dict):
            self.data["mastodon"]["account"] = f"@{me.get('acct')}@{p['instance']}"
        self._save()
        await self._audited("connectors.mastodon.connected", p["instance"])
        await self.sync("mastodon")
        return True, f"Mastodon connected{(' as ' + self.data['mastodon'].get('account', '')) if self.data['mastodon'].get('account') else ''}."

    async def _ics_add(self, name: str, url: str) -> dict:
        u = safe_https(url)
        if not u:
            return {"ok": False, "error": "paste the calendar's https:// or webcal:// link (public addresses only)"}
        if not await asyncio.to_thread(_resolves_public, urlparse(u).hostname):
            return {"ok": False, "error": "that address does not resolve to a public server"}
        cals = self.data.setdefault("ics", [])
        if len(cals) >= 10:
            return {"ok": False, "error": "up to 10 calendar links"}
        cal = {"id": secrets.token_hex(4), "name": (name.strip() or urlparse(u).hostname)[:40], "url": u}
        cals.append(cal)
        self._save()
        res = await self._sync_ics(cal)
        if not res.get("ok"):
            cals.remove(cal)
            self._save()
            return res
        await self._audited("connectors.ics.added", f"{cal['name']} ({urlparse(u).hostname})")
        prev = (self.status.get("ics") or {}).get("counts") or {}
        self._st("ics", last_sync=self.now(), error=None,
                 counts={"calendars": len(cals), "events (next 7 days)": prev.get("events (next 7 days)", 0) + res["events"]})
        return {"ok": True, "events": res["events"], "name": cal["name"]}

    async def set_client(self, key: str, cid: str) -> dict:
        cid = cid.strip()
        ok = {"microsoft": r"[0-9a-fA-F-]{36}", "github": r"(Iv1\.|Ov2|Iv23)[A-Za-z0-9]{10,}|[0-9a-f]{20}"}.get(key)
        if not ok or not re.fullmatch(ok, cid):
            return {"ok": False, "error": "that does not look like a valid public app (client) ID"}
        self.data.setdefault("_clients", {})[key] = cid
        self._save()
        return {"ok": True}

    async def _audited(self, action: str, detail: str) -> None:
        if self._audit:
            try:
                await self._audit(action, detail)
            except Exception:
                pass

    # ── sync ──
    async def sync(self, key: str) -> dict:
        lock = self.locks.setdefault(key, asyncio.Lock())
        async with lock:
            try:
                res = await getattr(self, "_sync_" + key)() if key != "ics" else await self._sync_all_ics()
            except Exception as e:
                res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
            self._st(key, last_sync=self.now() if res.get("ok") else (self.status.get(key) or {}).get("last_sync"),
                     error=None if res.get("ok") else res.get("error"), counts=res.get("counts") or (self.status.get(key) or {}).get("counts"))
            return res

    async def _sync_google(self) -> dict:
        g, ag = self.state.get("gcal"), self.state.get("agenda")
        if not g or not g.token_present() or not ag:
            return {"ok": False, "error": "not connected"}
        ev = await g.sync()
        if ev is not None:
            ag.set_events(ev)
        mails = await g.fetch_emails()
        if mails is not None:
            ag.set_emails(mails)
        tasks = await g.fetch_tasks()
        if tasks is not None:
            ag.set_tasks(tasks)
        return {"ok": ev is not None, "error": g.last_error if ev is None else None,
                "counts": {"events": len(ev or []), "mail": len(mails or []), "tasks": len(tasks or [])}}

    async def _sync_microsoft(self) -> dict:
        tok = await self._ms_token()
        if not tok:
            return {"ok": False, "error": (self.status.get("microsoft") or {}).get("error") or "not connected"}
        h = {"Authorization": "Bearer " + tok, "Prefer": 'outlook.timezone="UTC"'}
        now = datetime.now(timezone.utc)
        g = "https://graph.microsoft.com/v1.0/me"
        sc, me = await self._req("GET", g + "?$select=displayName,mail,userPrincipalName", headers=h)
        if sc == 200 and isinstance(me, dict):
            self.data["microsoft"]["account"] = me.get("mail") or me.get("userPrincipalName")
        sc, ev = await self._req("GET", g + "/calendarView?" + urlencode({"startDateTime": _iso(now - timedelta(hours=1)), "endDateTime": _iso(now + timedelta(days=WINDOW_DAYS)),
                                                                        "$top": "60", "$orderby": "start/dateTime"}), headers=h)
        if sc != 200:
            return {"ok": False, "error": f"Outlook calendar HTTP {sc}"}
        events = parse_graph_events(ev)
        sc, mb = await self._req("GET", g + "/mailFolders/inbox/messages?" + urlencode({"$top": "10", "$orderby": "receivedDateTime desc",
                                                                                         "$select": "subject,from,receivedDateTime,bodyPreview,webLink,importance,flag"}), headers=h)
        mails = parse_graph_mail(mb) if sc == 200 else None
        tasks = []
        sc, lists = await self._req("GET", g + "/todo/lists", headers=h)
        if sc == 200 and isinstance(lists, dict):
            dl = next((l for l in lists.get("value") or [] if l.get("wellknownListName") == "defaultList"), None)
            if dl:
                sc, tl = await self._req("GET", g + f"/todo/lists/{quote(dl['id'])}/tasks?" + urlencode({"$filter": "status ne 'completed'", "$top": "20"}), headers=h)
                if sc == 200 and isinstance(tl, dict):
                    tasks = [{"title": t.get("title"), "due": ((t.get("dueDateTime") or {}).get("dateTime") or "")[:10] or None} for t in tl.get("value") or []]
        ag = self.state.get("agenda")
        label = "Outlook"
        if ag:
            ag.set_source_events("microsoft", label, events)
            if mails is not None:
                ag.set_source_emails("microsoft", "Outlook mail", mails)
            ag.set_source_tasks("microsoft", "Microsoft To Do", tasks)
        self._save()
        return {"ok": True, "counts": {"events": len(events), "mail": len(mails or []), "tasks": len(tasks)}}

    async def _sync_github(self) -> dict:
        d = self.data.get("github") or {}
        if not d.get("token"):
            return {"ok": False, "error": "not connected"}
        h = {"Authorization": "Bearer " + d["token"], "Accept": "application/vnd.github+json"}
        if not d.get("account"):
            sc, me = await self._req("GET", "https://api.github.com/user", headers=h)
            if sc == 200 and isinstance(me, dict):
                d["account"] = me.get("login")
                self._save()
        sc, n = await self._req("GET", "https://api.github.com/notifications?per_page=30", headers=h)
        if sc == 401:
            return {"ok": False, "error": "GitHub sign-in revoked: connect again"}
        if sc != 200:
            return {"ok": False, "error": f"GitHub HTTP {sc}"}
        self._feed("github", "GitHub", parse_github(n))
        return {"ok": True, "counts": {"notifications": len(self.feed["github"]), "unread": sum(1 for x in self.feed["github"] if x["unread"])}}

    async def _sync_bluesky(self) -> dict:
        d = self.data.get("bluesky") or {}
        if not d.get("token"):
            return {"ok": False, "error": "not connected"}
        url = d.get("pds", "https://bsky.social") + "/xrpc/app.bsky.notification.listNotifications?limit=30"
        sc, n = await self._req("GET", url, headers={"Authorization": "Bearer " + d["token"]})
        if sc in (400, 401) and await self._bsky_refresh():
            sc, n = await self._req("GET", url, headers={"Authorization": "Bearer " + self.data["bluesky"]["token"]})
        if sc != 200:
            return {"ok": False, "error": f"Bluesky HTTP {sc}" + (": connect again" if sc in (400, 401) else "")}
        self._feed("bluesky", "Bluesky", parse_bluesky(n))
        return {"ok": True, "counts": {"notifications": len(self.feed["bluesky"]), "unread": sum(1 for x in self.feed["bluesky"] if x["unread"])}}

    async def _sync_mastodon(self) -> dict:
        d = self.data.get("mastodon") or {}
        if not d.get("token"):
            return {"ok": False, "error": "not connected"}
        sc, n = await self._req("GET", f"https://{d['instance']}/api/v1/notifications?limit=30", headers={"Authorization": "Bearer " + d["token"]})
        if sc == 401:
            return {"ok": False, "error": "Mastodon sign-in revoked: connect again"}
        if sc != 200:
            return {"ok": False, "error": f"Mastodon HTTP {sc}"}
        items = parse_mastodon(n)
        prev, first = {x["id"] for x in self.feed.get("mastodon", [])}, "mastodon" not in self.feed
        for it in items:                       # Mastodon has no read flag: "unread" = new since the last sync
            it["unread"] = (not first) and it["id"] not in prev
        self._feed("mastodon", "Mastodon", items)
        return {"ok": True, "counts": {"notifications": len(items)}}

    async def _sync_ics(self, cal: dict) -> dict:
        u = safe_https(cal["url"])
        if not u or not await asyncio.to_thread(_resolves_public, urlparse(u).hostname):
            return {"ok": False, "error": f"{cal['name']}: link not allowed"}
        sc, body = await self._req("GET", u, headers={"Accept": "text/calendar, */*"}, follow=True)
        if sc != 200 or not isinstance(body, str) or "BEGIN:VCALENDAR" not in body[:2000]:
            return {"ok": False, "error": f"{cal['name']}: not a calendar link (HTTP {sc})"}
        events = parse_ics(body[:5_000_000])
        ag = self.state.get("agenda")
        if ag:
            ag.set_source_events("ics:" + cal["id"], cal["name"], events)
        return {"ok": True, "events": len(events)}

    async def _sync_all_ics(self) -> dict:
        cals = self.data.get("ics") or []
        if not cals:
            return {"ok": False, "error": "no calendar links"}
        total, errs = 0, []
        for c in cals:
            r = await self._sync_ics(c)
            total += r.get("events", 0)
            if not r.get("ok"):
                errs.append(r.get("error"))
        return {"ok": not errs or total > 0, "error": "; ".join(errs) or None, "counts": {"calendars": len(cals), "events (next 7 days)": total}}

    def _feed(self, key: str, label: str, items: list[dict]) -> None:
        old = {n["id"] for n in self.feed.get(key, [])}
        for it in items:
            it["source"] = label
        first = key not in self.feed
        self.feed[key] = items[:30]
        fresh = [n for n in items if n["id"] not in old and n.get("unread")]
        hub = self.state.get("hub")
        if not first and fresh and hub:
            msg = f"[{label}] {len(fresh)} new: " + "; ".join(f"{n['who']} {n['kind']}" for n in fresh[:3])
            try:
                asyncio.get_running_loop().create_task(hub.broadcast({"type": "log", "level": "info", "msg": msg[:240]}))
            except RuntimeError:
                pass

    async def loop(self) -> None:
        await asyncio.sleep(15)
        while True:
            for key, *_ in CATALOG:
                if key == "google":
                    continue                       # routines.google_sync_job owns Google's 5-min cadence
                if self.connected(key):
                    await self.sync(key)
                    await asyncio.sleep(2)
            await asyncio.sleep(SYNC_EVERY)


def _engine(ctx) -> Connectors:
    st = ctx["state"]
    if "connectors" not in st:
        st["connectors"] = Connectors(st, audit=ctx.get("audit"))
    return st["connectors"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BUCS · Connections</title><body style="background:#030b14;color:#dff;font:15px system-ui;display:grid;place-items:center;height:100vh;margin:0">
<div style="text-align:center;max-width:420px;padding:16px"><div style="font:600 12px monospace;letter-spacing:.2em;color:#6fd8ff">BUCS · CONNECTIONS HUB</div>
<h2 style="margin:.5em 0">{title}</h2><p>{msg}</p><p><a href="/" style="color:#00d9ff">Back to the dashboard</a> · you can close this tab.</p></div></body>"""


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def denied():
        return JSONResponse({"ok": False, "error": "OBSERVER role: switch to COMMANDER to change connected accounts."}, status_code=403)

    @r.get("/api/connectors")
    async def list_connectors():
        return _engine(ctx).snapshot()

    @r.post("/api/connectors/{key}/connect")
    async def connect(key: str, request: Request):
        if not ctx["commander"]():
            return denied()
        try:
            body = await request.json()
        except Exception:
            body = {}
        base = f"{request.url.scheme}://{request.url.netloc}"
        return await _engine(ctx).connect(key, body if isinstance(body, dict) else {}, base)

    @r.post("/api/connectors/{key}/disconnect")
    async def disconnect(key: str, request: Request):
        if not ctx["commander"]():
            return denied()
        try:
            body = await request.json()
        except Exception:
            body = {}
        idx = body.get("index") if isinstance(body, dict) and isinstance(body.get("index"), int) else None
        res = await _engine(ctx).disconnect(key, idx)
        try:
            await ctx["audit"](f"connectors.{key}.disconnected", "tokens deleted" if idx is None else f"calendar link #{idx} removed")
        except Exception:
            pass
        return res

    @r.post("/api/connectors/{key}/sync")
    async def sync_now(key: str):
        if not ctx["commander"]():
            return denied()
        return await _engine(ctx).sync(key)

    @r.post("/api/connectors/{key}/client")
    async def set_client(key: str, request: Request):
        if not ctx["commander"]():
            return denied()
        try:
            body = await request.json()
        except Exception:
            body = {}
        return await _engine(ctx).set_client(key, str((body or {}).get("client_id") or ""))

    @r.get("/connect/mastodon/callback")
    async def masto_cb(code: str = "", state: str = ""):
        ok, msg = await _engine(ctx).masto_callback(code, state)
        return HTMLResponse(_PAGE.format(title="Connected ✓" if ok else "Not connected", msg=msg.replace("<", "&lt;")), status_code=200 if ok else 400)

    return r
