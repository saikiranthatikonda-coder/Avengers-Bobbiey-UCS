"""APP LINKS (v10.4) · the second half of the CONNECTIONS HUB: chat apps, to-do lists, automations, your own servers, mail, feeds and MCP servers.

Every service is one entry in SERVICES: what it is called, which fields it needs, and three small functions.
  check   asks the service itself whether the key works, before anything is saved, and returns the account's name
  read    what is new there, in the shape of the hub's feed, plus a few figures
  send    a message to the operator's own chat, phone or channel

Rules: connecting needs the commander at this PC. Keys stay in .update/links.json and no route returns them. Nothing is sent anywhere unless the
operator presses TEST, says it, or has switched ALERTS on for that connection. No redirects are followed, so a key can't be carried off to another
address. What comes in from outside is information, never an instruction. Telegram works both ways: only the one chat that typed the code shown on this
PC is listened to, and it may ask and stop, not steer the computer."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import secrets
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "links.json"
UA = "BUCS/10"
EVERY_S, MOST = 300, 60
URL = re.compile(r"^https?://[^\s\"'<>\\]+$", re.I)


class Bad(Exception):
    """Said to the operator as it is."""


def _ts(s) -> float | None:
    if isinstance(s, (int, float)):
        return float(s) / (1000 if s > 1e11 else 1)
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        from email.utils import parsedate_to_datetime
        try:
            return parsedate_to_datetime(str(s)).timestamp()
        except (TypeError, ValueError, IndexError):
            return None


def item(iid, kind, title, who="", ts=None, url="", unread=True) -> dict:
    return {"id": str(iid)[:200], "kind": str(kind)[:30], "title": re.sub(r"\s+", " ", str(title or "")).strip()[:200], "who": str(who or "")[:80], "ts": _ts(ts) if ts is not None else None,
            "url": url if URL.match(str(url or "")) else "", "unread": bool(unread)}


def base(c) -> str:
    u = str(c.get("url") or "").strip().rstrip("/")
    if not URL.match(u) or urlparse(u).username:
        raise Bad("the address must start with http:// or https://")
    return u


def host_is(c, *ends) -> str:
    u = base(c)
    p = urlparse(u)
    if p.scheme != "https" or not any((p.hostname or "") == e or (p.hostname or "").endswith("." + e) for e in ends):
        raise Bad(f"that is not an address of this service (it ends in {' or '.join(ends)})")
    return u


def bearer(k):
    return {"Authorization": f"Bearer {k}"}


def basic(a, b):
    return {"Authorization": "Basic " + base64.b64encode(f"{a}:{b}".encode()).decode()}


# ── messages ──
async def tg(q, c, method, **p):
    if not re.fullmatch(r"\d{5,15}:[\w-]{30,}", c["token"]):
        raise Bad("a bot token looks like 123456789:AA…: ask @BotFather in Telegram for one")
    return (await q("POST", f"https://api.telegram.org/bot{c['token']}/{method}", json=p, wait=p.get("timeout", 0) + 15))["result"]


async def tg_check(q, c):
    me = await tg(q, c, "getMe")
    c.setdefault("code", f"{secrets.randbelow(900000) + 100000}")
    return "@" + me.get("username", "")


async def tg_send(q, c, title, text, url):
    if not c.get("chat"):
        raise Bad(f"send the code {c.get('code')} to your bot in Telegram first")
    await tg(q, c, "sendMessage", chat_id=c["chat"], text="\n".join(x for x in (title, text, url) if x)[:4000])


def hook(*ends, body=lambda t, x, u: {"text": "\n".join(y for y in (t, x, u) if y)[:3500]}):
    """A service that gives you an address; whoever posts to it writes into your channel."""
    async def check(q, c):
        u = host_is(c, *ends) if ends else base(c)
        return urlparse(u).hostname

    async def send(q, c, title, text, url):
        await q("POST", host_is(c, *ends) if ends else base(c), json=body(title, text, url))
    return {"check": check, "send": send, "fields": [("url", "Webhook address", 1, "https://…")]}


def teams_card(t, x, u):
    body = [{"type": "TextBlock", "text": t or "BUCS", "weight": "Bolder", "wrap": True}, {"type": "TextBlock", "text": x or " ", "wrap": True}]
    card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4", "body": body, **({"actions": [{"type": "Action.OpenUrl", "title": "Open", "url": u}]} if u else {})}
    return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}


async def ntfy_check(q, c):
    c["url"] = c.get("url") or "https://ntfy.sh"
    if not re.fullmatch(r"[\w-]{6,64}", c["topic"]):
        raise Bad("choose a topic of 6 to 64 letters, digits, - or _. Whoever knows it can read along, so make it hard to guess")
    await q("GET", f"{base(c)}/{c['topic']}/json?poll=1&since=1m", headers=bearer(c["token"]) if c.get("token") else {}, text=True)
    return c["topic"][:3] + "…"


async def ntfy_send(q, c, title, text, url):
    await q("POST", base(c) + "/", headers=bearer(c["token"]) if c.get("token") else {}, json={"topic": c["topic"], "title": title or "BUCS", "message": text or title, **({"click": url} if url else {})})


async def gotify_check(q, c):
    v = await q("GET", base(c) + "/version")
    return f"Gotify {v.get('version', '')}"


async def gotify_send(q, c, title, text, url):
    await q("POST", base(c) + "/message", headers={"X-Gotify-Key": c["token"]}, json={"title": title or "BUCS", "message": "\n".join(x for x in (text, url) if x) or title, "priority": 5})


async def pushover_check(q, c):
    r = await q("POST", "https://api.pushover.net/1/users/validate.json", data={"token": c["token"], "user": c["user"]})
    return ", ".join(r.get("devices") or []) or "your phone"


async def pushover_send(q, c, title, text, url):
    await q("POST", "https://api.pushover.net/1/messages.json", data={"token": c["token"], "user": c["user"], "title": title or "BUCS", "message": text or title, **({"url": url} if url else {})})


async def matrix_check(q, c):
    if not re.match(r"^!\S+", c["room"]):
        raise Bad("the room's internal ID starts with ! (Element: Room settings, Advanced)")
    return (await q("GET", base(c) + "/_matrix/client/v3/account/whoami", headers=bearer(c["token"])))["user_id"]


async def matrix_send(q, c, title, text, url):
    await q("PUT", f"{base(c)}/_matrix/client/v3/rooms/{quote(c['room'], safe='')}/send/m.room.message/{uuid.uuid4().hex}", headers=bearer(c["token"]), json={"msgtype": "m.text", "body": "\n".join(x for x in (title, text, url) if x)})


def _smtp(c, msg=None):
    import smtplib
    import ssl
    port = int(c.get("port") or 587)
    if port not in (465, 587, 2525, 25):
        raise Bad("the port is 587 or 465")
    ctx = ssl.create_default_context()
    with (smtplib.SMTP_SSL(c["server"], port, timeout=15, context=ctx) if port == 465 else smtplib.SMTP(c["server"], port, timeout=15)) as s:
        if port != 465:
            s.starttls(context=ctx)
        s.login(c["user"], c["password"])
        if msg is not None:
            s.send_message(msg)


async def smtp_check(q, c):
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", c["user"]):
        raise Bad("the user name is your own mail address")
    await asyncio.to_thread(_smtp, c)
    return c["user"]


async def smtp_send(q, c, title, text, url):
    from email.message import EmailMessage
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = re.sub(r"\s+", " ", title or "BUCS")[:150], c["user"], c["user"]                # to yourself only
    m.set_content("\n\n".join(x for x in (text or title, url) if x))
    await asyncio.to_thread(_smtp, c, m)


async def zulip_check(q, c):
    return (await q("GET", base(c) + "/api/v1/users/me", headers=basic(c["user"], c["token"]))).get("full_name")


async def zulip_send(q, c, title, text, url):
    me = await q("GET", base(c) + "/api/v1/users/me", headers=basic(c["user"], c["token"]))
    await q("POST", base(c) + "/api/v1/messages", headers=basic(c["user"], c["token"]), data={"type": "direct", "to": json.dumps([me["user_id"]]), "content": "\n".join(x for x in (title, text, url) if x)})


# ── work ──
async def vikunja_read(q, c):
    r = [t for t in await q("GET", base(c) + "/api/v1/tasks/all?filter=done%20%3D%20false&per_page=50", headers=bearer(c["token"])) or [] if not t.get("done")]
    due = lambda t: (t.get("due_date") or "")[:10] if not str(t.get("due_date") or "0001").startswith("0001") else ""
    return {"items": [item(t["id"], f"due {due(t)}" if due(t) else "task", t.get("title"), "", t.get("updated"), f"{base(c)}/tasks/{t['id']}", bool(due(t))) for t in r[:30]], "facts": {"open tasks": len(r)}}


async def todoist_check(q, c):
    await q("GET", "https://api.todoist.com/api/v1/tasks?limit=1", headers=bearer(c["token"]))
    return "your tasks"


async def todoist_read(q, c):
    r = (await q("GET", "https://api.todoist.com/api/v1/tasks?limit=50", headers=bearer(c["token"]))).get("results") or []
    due = lambda t: ((t.get("due") or {}).get("date") or "")[:10]
    today = datetime.now().strftime("%Y-%m-%d")
    return {"items": [item(t["id"], "due " + due(t) if due(t) else "task", t.get("content"), "", t.get("added_at"), f"https://app.todoist.com/app/task/{t['id']}", bool(due(t)) and due(t) <= today) for t in r[:30]],
            "facts": {"open tasks": len(r), "due today": sum(1 for t in r if due(t) and due(t) <= today)}}


async def todoist_send(q, c, title, text, url):
    await q("POST", "https://api.todoist.com/api/v1/tasks", headers=bearer(c["token"]), json={"content": (text or title)[:480], **({"description": url} if url else {})})


NOTION = {"Notion-Version": "2022-06-28"}


def _notion_title(p):
    for v in (p.get("properties") or {}).values():
        if v.get("type") == "title":
            return "".join(x.get("plain_text", "") for x in v.get("title") or [])
    return "".join(x.get("plain_text", "") for x in p.get("title") or []) or "Untitled"


async def notion_check(q, c):
    me = await q("GET", "https://api.notion.com/v1/users/me", headers={**bearer(c["token"]), **NOTION})
    return ((me.get("bot") or {}).get("workspace_name")) or me.get("name") or "workspace"


async def notion_read(q, c):
    r = await q("POST", "https://api.notion.com/v1/search", headers={**bearer(c["token"]), **NOTION}, json={"page_size": 20, "sort": {"direction": "descending", "timestamp": "last_edited_time"}})
    return {"items": [item(p["id"], "edited", _notion_title(p), "", p.get("last_edited_time"), p.get("url"), False) for p in r.get("results") or []], "facts": {"shared pages": len(r.get("results") or [])}}


def trello(c):
    return {"Authorization": f'OAuth oauth_consumer_key="{c["key"]}", oauth_token="{c["token"]}"'}


async def trello_check(q, c):
    return (await q("GET", "https://api.trello.com/1/members/me?fields=username", headers=trello(c))).get("username")


async def trello_read(q, c):
    r = await q("GET", "https://api.trello.com/1/members/me/cards?filter=open&fields=name,due,dueComplete,url,dateLastActivity", headers=trello(c))
    return {"items": [item(x["id"], "due" if x.get("due") else "card", x["name"], "", x.get("dateLastActivity"), x.get("url"), bool(x.get("due")) and not x.get("dueComplete")) for x in r[:30]], "facts": {"open cards": len(r)}}


async def linear(q, c, query):
    r = await q("POST", "https://api.linear.app/graphql", headers={"Authorization": c["token"]}, json={"query": query})
    if r.get("errors"):
        raise Bad(str(r["errors"][0].get("message"))[:120])
    return r["data"]["viewer"]


async def linear_check(q, c):
    return (await linear(q, c, "{ viewer { name } }"))["name"]


async def linear_read(q, c):
    n = (await linear(q, c, '{ viewer { assignedIssues(first: 30, filter: { state: { type: { nin: ["completed", "canceled"] } } }) { nodes { id identifier title url updatedAt priorityLabel } } } }'))["assignedIssues"]["nodes"]
    return {"items": [item(x["id"], x["priorityLabel"] or "issue", x["title"], x["identifier"], x["updatedAt"], x["url"], x["priorityLabel"] in ("Urgent", "High")) for x in n], "facts": {"open issues": len(n)}}


ASANA = "https://app.asana.com/api/1.0"


async def asana_check(q, c):
    me = (await q("GET", ASANA + "/users/me", headers=bearer(c["token"])))["data"]
    c["space"] = (me.get("workspaces") or [{}])[0].get("gid", "")
    return me.get("name")


async def asana_read(q, c):
    r = (await q("GET", f"{ASANA}/tasks?assignee=me&workspace={c.get('space')}&completed_since=now&limit=30&opt_fields=name,due_on,modified_at,permalink_url", headers=bearer(c["token"])))["data"]
    return {"items": [item(x["gid"], f"due {x['due_on']}" if x.get("due_on") else "task", x["name"], "", x.get("modified_at"), x.get("permalink_url"), bool(x.get("due_on"))) for x in r], "facts": {"open tasks": len(r)}}


CLICKUP = "https://api.clickup.com/api/v2"


async def clickup_check(q, c):
    h = {"Authorization": c["token"]}
    me, team = (await q("GET", CLICKUP + "/user", headers=h))["user"], (await q("GET", CLICKUP + "/team", headers=h))["teams"]
    c["me"], c["team"] = str(me["id"]), str(team[0]["id"]) if team else ""
    return me.get("username")


async def clickup_read(q, c):
    r = (await q("GET", f"{CLICKUP}/team/{c.get('team')}/task?assignees[]={c.get('me')}&order_by=updated", headers={"Authorization": c["token"]}))["tasks"]
    return {"items": [item(x["id"], (x.get("status") or {}).get("status", "task"), x["name"], "", int(x["date_updated"]) if x.get("date_updated") else None, x.get("url"), bool(x.get("due_date"))) for x in r[:30]], "facts": {"open tasks": len(r)}}


async def jira_check(q, c):
    host_is(c, "atlassian.net")
    return (await q("GET", base(c) + "/rest/api/3/myself", headers=basic(c["user"], c["token"]))).get("displayName")


async def jira_read(q, c):
    host_is(c, "atlassian.net")
    jql = quote("assignee = currentUser() AND resolution = Unresolved ORDER BY updated DESC")
    r = (await q("GET", f"{base(c)}/rest/api/3/search/jql?jql={jql}&fields=summary,updated,priority,status&maxResults=30", headers=basic(c["user"], c["token"]))).get("issues") or []
    return {"items": [item(x["id"], ((x["fields"].get("status") or {}).get("name")) or "issue", x["fields"].get("summary"), x["key"], x["fields"].get("updated"), f"{base(c)}/browse/{x['key']}", False) for x in r], "facts": {"open issues": len(r)}}


async def gitlab_check(q, c):
    c["url"] = c.get("url") or "https://gitlab.com"
    return (await q("GET", base(c) + "/api/v4/user", headers={"PRIVATE-TOKEN": c["token"]})).get("username")


async def gitlab_read(q, c):
    r = await q("GET", base(c) + "/api/v4/todos?state=pending&per_page=30", headers={"PRIVATE-TOKEN": c["token"]})
    return {"items": [item(x["id"], str(x.get("action_name", "")).replace("_", " "), (x.get("target") or {}).get("title") or x.get("body"), (x.get("project") or {}).get("path_with_namespace"), x.get("created_at"), x.get("target_url")) for x in r], "facts": {"to do": len(r)}}


async def ghtoken_check(q, c):
    return (await q("GET", "https://api.github.com/user", headers=bearer(c["token"]))).get("login")


async def ghtoken_read(q, c):
    import connectors
    return {"items": connectors.parse_github(await q("GET", "https://api.github.com/notifications?per_page=30", headers=bearer(c["token"])))}


# ── your own servers ──
async def jellyfin_check(q, c):
    return (await q("GET", base(c) + "/System/Info", headers={"Authorization": f'MediaBrowser Token="{c["token"]}"'})).get("ServerName")


async def jellyfin_read(q, c):
    r = await q("GET", base(c) + "/Sessions", headers={"Authorization": f'MediaBrowser Token="{c["token"]}"'})
    on = [x for x in r if x.get("NowPlayingItem")]
    return {"items": [item(x["Id"], "playing", x["NowPlayingItem"].get("Name"), x.get("DeviceName"), time.time(), "", False) for x in on], "facts": {"playing now": len(on), "devices": len(r)}}


async def plex_check(q, c):
    return (await q("GET", base(c) + "/", headers={"X-Plex-Token": c["token"]}))["MediaContainer"].get("friendlyName")


async def plex_read(q, c):
    m = (await q("GET", base(c) + "/status/sessions", headers={"X-Plex-Token": c["token"]}))["MediaContainer"]
    return {"items": [item(x.get("ratingKey"), "playing", x.get("title"), (x.get("Player") or {}).get("title"), time.time(), "", False) for x in m.get("Metadata") or []], "facts": {"playing now": m.get("size", 0)}}


async def immich_read(q, c):
    r = await q("GET", base(c) + "/api/assets/statistics", headers={"x-api-key": c["token"]})
    return {"facts": {"photos": r.get("images"), "videos": r.get("videos")}}


async def immich_check(q, c):
    return (await q("GET", base(c) + "/api/users/me", headers={"x-api-key": c["token"]})).get("name")


async def paperless_read(q, c):
    r = await q("GET", base(c) + "/api/documents/?ordering=-added&page_size=15", headers={"Authorization": f"Token {c['token']}"})
    return {"items": [item(x["id"], "document", x.get("title"), "", x.get("added"), f"{base(c)}/documents/{x['id']}", False) for x in r.get("results") or []], "facts": {"documents": r.get("count")}}


async def adguard_read(q, c):
    r = await q("GET", base(c) + "/control/stats", headers=basic(c["user"], c["password"]))
    n, b = r.get("num_dns_queries") or 0, r.get("num_blocked_filtering") or 0
    return {"facts": {"lookups": n, "blocked": b, "blocked %": round(100 * b / n, 1) if n else 0}}


async def pihole_read(q, c):
    s = (await q("POST", base(c) + "/api/auth", json={"password": c["password"]})).get("session") or {}
    if not s.get("valid"):
        raise Bad("Pi-hole refused the password (use an app password from its web settings)")
    h = {"X-FTL-SID": s.get("sid") or ""}
    try:
        r = (await q("GET", base(c) + "/api/stats/summary", headers=h)).get("queries") or {}
    finally:
        try:
            await q("DELETE", base(c) + "/api/auth", headers=h, text=True)
        except Bad:
            pass
    return {"facts": {"lookups": r.get("total"), "blocked": r.get("blocked"), "blocked %": round(r.get("percent_blocked") or 0, 1)}}


async def nextcloud_read(q, c):
    r = await q("GET", base(c) + "/ocs/v2.php/apps/notifications/api/v2/notifications?format=json", headers={**basic(c["user"], c["password"]), "OCS-APIRequest": "true"})
    n = (r.get("ocs") or {}).get("data") or []
    return {"items": [item(x["notification_id"], x.get("app"), x.get("subject"), "", x.get("datetime"), x.get("link")) for x in n[:30]], "facts": {"notifications": len(n)}}


async def kuma_read(q, c):
    slug = c["slug"].strip("/ ")
    page = await q("GET", f"{base(c)}/api/status-page/{quote(slug)}")
    beat = (await q("GET", f"{base(c)}/api/status-page/heartbeat/{quote(slug)}")).get("heartbeatList") or {}
    names = {str(m["id"]): m["name"] for g in page.get("publicGroupList") or [] for m in g.get("monitorList") or []}
    last = {names.get(k, k): (v[-1] if v else {}) for k, v in beat.items()}
    down = [n for n, b in last.items() if b.get("status") == 0]
    return {"items": [item("down:" + n, "DOWN", f"{n} does not answer", "", last[n].get("time"), base(c)) for n in down], "facts": {"watched": len(last), "down": len(down)}}


async def grafana_read(q, c):
    r = await q("GET", base(c) + "/api/alertmanager/grafana/api/v2/alerts", headers=bearer(c["token"]))
    on = [x for x in r if (x.get("status") or {}).get("state") == "active"]
    return {"items": [item(x.get("fingerprint"), "alert", (x.get("labels") or {}).get("alertname"), "", x.get("startsAt"), x.get("generatorURL")) for x in on[:30]], "facts": {"alerts": len(on)}}


async def octoprint_read(q, c):
    r = await q("GET", base(c) + "/api/job", headers={"X-Api-Key": c["token"]})
    p = r.get("progress") or {}
    left = p.get("printTimeLeft")
    return {"facts": {"printer": r.get("state"), "done %": round(p["completion"], 1) if p.get("completion") is not None else None, "minutes left": round(left / 60) if left else None}}


async def frigate_read(q, c):
    r = await q("GET", base(c) + "/api/events?limit=20")
    return {"items": [item(x["id"], x.get("label"), f"{x.get('label')} seen", x.get("camera"), x.get("start_time"), "", False) for x in r], "facts": {"last events": len(r)}}


async def http_read(q, c):
    t0 = time.perf_counter()
    await q("GET", base(c), text=True, any_status=True)
    return {"facts": {"answers in ms": round((time.perf_counter() - t0) * 1000)}}


async def health_read(q, c):
    c["url"] = c.get("url") or "https://healthchecks.io"
    r = (await q("GET", base(c) + "/api/v3/checks/", headers={"X-Api-Key": c["token"]})).get("checks") or []
    down = [x for x in r if x.get("status") == "down"]
    return {"items": [item("down:" + str(x.get("name")), "DOWN", f"{x.get('name')} did not report", "", x.get("last_ping")) for x in down], "facts": {"checks": len(r), "down": len(down)}}


# ── reading ──
async def miniflux_read(q, c):
    r = await q("GET", base(c) + "/v1/entries?status=unread&order=published_at&direction=desc&limit=30", headers={"X-Auth-Token": c["token"]})
    return {"items": [item(x["id"], "unread", x.get("title"), (x.get("feed") or {}).get("title"), x.get("published_at"), x.get("url")) for x in r.get("entries") or []], "facts": {"unread": r.get("total")}}


async def raindrop_read(q, c):
    r = await q("GET", "https://api.raindrop.io/rest/v1/raindrops/0?perpage=20&sort=-created", headers=bearer(c["token"]))
    return {"items": [item(x["_id"], "saved", x.get("title"), x.get("domain"), x.get("created"), x.get("link"), False) for x in r.get("items") or []], "facts": {"bookmarks": r.get("count")}}


def parse_feed(xml: str) -> tuple[str, list[dict]]:
    import xml.etree.ElementTree as ET
    if re.search(r"<!ENTITY", xml[:20000], re.I):
        raise Bad("this feed uses entities, which BUCS doesn't open")
    try:
        root = ET.fromstring(xml.strip().encode("utf-8"))
    except ET.ParseError:
        raise Bad("that address does not hold a feed (RSS or Atom)") from None
    strip = lambda e: e.tag.rsplit("}", 1)[-1].lower()
    kid = lambda e, *n: next((x for x in e if strip(x) in n), None)
    word = lambda e, *n: re.sub(r"<[^>]+>", " ", (kid(e, *n).text or "") if kid(e, *n) is not None else "").strip()
    top = kid(root, "channel") if kid(root, "channel") is not None else root
    out = []
    for e in [x for x in root.iter() if strip(x) in ("item", "entry")][:40]:
        links = [x for x in e if strip(x) == "link"]
        ln = next((x for x in links if x.get("rel", "alternate") == "alternate"), None) if links else None
        url = (ln.get("href") or (ln.text or "").strip()) if ln is not None else ""
        out.append(item(word(e, "guid", "id") or url, "new", word(e, "title"), "", word(e, "pubdate", "published", "updated", "date") or None, url))
    return word(top, "title")[:80], out


def feed_of(c) -> str:
    s = c["url"].strip()
    m = re.fullmatch(r"(?:https?://(?:www\.)?youtube\.com/channel/)?(UC[\w-]{22})/?", s)
    if m:
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={m[1]}"
    m = re.fullmatch(r"(?:https?://github\.com/)?([\w.-]+/[\w.-]+?)(?:/releases)?/?", s) if "://" not in s or "github.com" in s else None
    if m:
        return f"https://github.com/{m[1]}/releases.atom"
    import connectors
    u = connectors.safe_https(s if "://" in s else "https://" + s)
    if not u:
        raise Bad("give the address of a feed, owner/repository, or a YouTube channel ID (UC…)")
    return u


async def rss_check(q, c):
    c["url"] = feed_of(c)
    return parse_feed(await q("GET", c["url"], text=True, follow=True))[0] or urlparse(c["url"]).hostname


async def rss_read(q, c):
    return {"items": parse_feed(await q("GET", c["url"], text=True, follow=True))[1]}


async def lastfm_read(q, c):
    r = await q("GET", f"https://ws.audioscrobbler.com/2.0/?method=user.getrecenttracks&user={quote(c['user'])}&api_key={quote(c['token'])}&format=json&limit=15")
    t = (r.get("recenttracks") or {}).get("track") or []
    return {"items": [item(f"{x.get('url')}{(x.get('date') or {}).get('uts', 'now')}", "now playing" if (x.get("@attr") or {}).get("nowplaying") else "played", x.get("name"), (x.get("artist") or {}).get("#text"), float((x.get("date") or {}).get("uts") or time.time()), x.get("url"), False) for x in t],
            "facts": {"songs in all": int(((r.get("recenttracks") or {}).get("@attr") or {}).get("total") or 0)}}


async def wakatime_read(q, c):
    d = (await q("GET", "https://api.wakatime.com/api/v1/users/current/summaries?range=today", headers=basic(c["token"], "")))["data"][0]
    return {"facts": {"coded today": (d.get("grand_total") or {}).get("text"), "most in": ((d.get("projects") or [{}])[0]).get("name"), "language": ((d.get("languages") or [{}])[0]).get("name")}}


def _imap(c):
    import email.header
    import imaplib
    say = lambda s: "".join(p.decode(e or "utf-8", "replace") if isinstance(p, bytes) else p for p, e in email.header.decode_header(s or ""))
    m = imaplib.IMAP4_SSL(c["server"], int(c.get("port") or 993), timeout=20)
    try:
        m.login(c["user"], c["password"])
        m.select("INBOX", readonly=True)                         # reading here never marks a mail as read
        ids = (m.search(None, "UNSEEN")[1][0] or b"").split()
        out = []
        for i in ids[-15:][::-1]:
            raw = m.fetch(i, "(BODY.PEEK[HEADER.FIELDS (SUBJECT FROM DATE MESSAGE-ID)])")[1][0][1]
            h = email.message_from_bytes(raw)
            out.append(item(h.get("Message-ID") or i.decode(), "mail", say(h.get("Subject")) or "(no subject)", say(h.get("From")).split("<")[0].strip(' "'), h.get("Date")))
        return out, len(ids)
    finally:
        try:
            m.logout()
        except Exception:
            pass


async def imap_check(q, c):
    await asyncio.to_thread(_imap, c)
    return c["user"]


async def imap_read(q, c):
    items, n = await asyncio.to_thread(_imap, c)
    return {"items": items, "facts": {"unread mails": n}}


# ── MCP: any server that speaks the Model Context Protocol over HTTP lends its tools to the agents ──
async def mcp_call(q, c, method, params=None, note=False):
    h = {"Accept": "application/json, text/event-stream", **(bearer(c["token"]) if c.get("token") else {}), **({"Mcp-Session-Id": c["_sid"]} if c.get("_sid") else {}),
         **({"MCP-Protocol-Version": c["_ver"]} if c.get("_ver") else {})}
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}, **({} if note else {"id": uuid.uuid4().hex[:8]})}
    txt, head = await q("POST", base(c), headers=h, json=msg, text=True, head=True, wait=45)
    if head.get("mcp-session-id"):
        c["_sid"] = head["mcp-session-id"]
    if note:
        return {}
    lines = [ln[5:].strip() for ln in txt.splitlines() if ln.startswith("data:")] if "event-stream" in head.get("content-type", "") else [txt]
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("id") == msg["id"]:
            if r.get("error"):
                raise Bad(str(r["error"].get("message"))[:160])
            return r.get("result") or {}
    raise Bad("the server answered, but not in MCP")


async def mcp_open(q, c):
    c.pop("_sid", None)
    c.pop("_ver", None)
    r = await mcp_call(q, c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "BUCS", "version": "10"}})
    c["_ver"] = str(r.get("protocolVersion") or "2025-06-18")
    await mcp_call(q, c, "notifications/initialized", note=True)
    return r


async def mcp_check(q, c):
    r = await mcp_open(q, c)
    c["_tools"] = ((await mcp_call(q, c, "tools/list")).get("tools") or [])[:60]
    return f"{(r.get('serverInfo') or {}).get('name') or urlparse(base(c)).hostname} · {len(c['_tools'])} tools"


async def mcp_read(q, c):
    await mcp_check(q, c)
    return {"facts": {"tools": len(c["_tools"])}}


T, U_ = ("token", "Access token", 1, ""), ("url", "Address of your server", 0, "http://192.168.1.10:8096")
PW = ("password", "App password", 1, "")
json_hook = lambda t, x, u: {"source": "BUCS", "title": t, "text": x, "url": u, "time": datetime.now().astimezone().isoformat(timespec="seconds")}


def S(key, name, group, reads, fields, where, **fn):
    return {"key": key, "name": name, "group": group, "reads": reads, "fields": fields, "where": where, **fn}


SERVICES = [
    S("telegram", "Telegram", "MESSAGES", "Talk to BUCS from your phone, and get alerts there", [("token", "Bot token", 1, "123456789:AA…")], "In Telegram, open @BotFather, send /newbot, and copy the token.", check=tg_check, send=tg_send),
    S("ntfy", "ntfy", "MESSAGES", "Push messages to your phone, free, no account", [("topic", "Your secret topic", 1, "my-bucs-7f3k9"), ("url", "Server (empty: ntfy.sh)", 0, "https://ntfy.sh"), ("token", "Token, if it needs one", 1, "")], "Install the ntfy app and subscribe to the same topic.", check=ntfy_check, send=ntfy_send),
    S("discord", "Discord", "MESSAGES", "Messages into your channel", where="Channel settings, Integrations, Webhooks, New webhook.", **hook("discord.com", "discordapp.com", body=lambda t, x, u: {"content": "\n".join(y for y in (f"**{t}**" if t else "", x, u) if y)[:1900], "allowed_mentions": {"parse": []}})),
    S("slack", "Slack", "MESSAGES", "Messages into your channel", where="api.slack.com/apps, your app, Incoming Webhooks, Add.", **hook("hooks.slack.com")),
    S("teams", "Microsoft Teams", "MESSAGES", "Cards into your channel or chat", where="In the channel: Workflows, “Send webhook alerts to a channel”, copy the address.", **hook("logic.azure.com", "powerplatform.com", "webhook.office.com", body=teams_card)),
    S("googlechat", "Google Chat", "MESSAGES", "Messages into your space", where="Space, Apps & integrations, Webhooks (Google Workspace).", **hook("chat.googleapis.com")),
    S("mattermost", "Mattermost", "MESSAGES", "Messages into your channel", where="Integrations, Incoming Webhooks.", **hook()),
    S("rocketchat", "Rocket.Chat", "MESSAGES", "Messages into your channel", where="Administration, Integrations, New incoming webhook.", **hook()),
    S("matrix", "Matrix / Element", "MESSAGES", "Messages into your room", [("url", "Your home server", 0, "https://matrix.org"), T, ("room", "Room ID", 0, "!abc:matrix.org")], "Element: Settings, Help & About, Access Token.", check=matrix_check, send=matrix_send),
    S("gotify", "Gotify", "MESSAGES", "Push messages through your own server", [("url", "Address of your server", 0, "https://push.example.org"), ("token", "Token of the app", 1, "")], "Gotify, Apps, Create application.", check=gotify_check, send=gotify_send),
    S("pushover", "Pushover", "MESSAGES", "Push messages to your phone", [("user", "User key", 1, ""), ("token", "Token of the app", 1, "")], "pushover.net: your user key, and Create an application.", check=pushover_check, send=pushover_send),
    S("zulip", "Zulip", "MESSAGES", "Messages to yourself in Zulip", [("url", "Your Zulip address", 0, "https://you.zulipchat.com"), ("user", "Mail address", 0, ""), ("token", "API key", 1, "")], "Settings, Account & privacy, API key.", check=zulip_check, send=zulip_send),
    S("email", "E-mail to yourself", "MESSAGES", "Alerts to your own address", [("server", "Outgoing server (SMTP)", 0, "smtp.gmail.com"), ("port", "Port", 0, "587"), ("user", "Your mail address", 0, "you@example.com"), PW], "Use an app password, never your main one.", check=smtp_check, send=smtp_send),
    S("n8n", "n8n", "AUTOMATIONS", "Starts one of your flows", where="In your flow: Webhook node, POST, copy the production address.", **hook(body=json_hook)),
    S("zapier", "Zapier", "AUTOMATIONS", "Starts a Zap, for thousands of apps", where="New Zap, Webhooks by Zapier, Catch Hook.", **hook("hooks.zapier.com", body=json_hook)),
    S("make", "Make", "AUTOMATIONS", "Starts a scenario", where="New scenario, Webhooks, Custom webhook.", **hook("make.com", "integromat.com", body=json_hook)),
    S("ifttt", "IFTTT", "AUTOMATIONS", "Starts an applet", where="ifttt.com/maker_webhooks: https://maker.ifttt.com/trigger/<event>/with/key/<key>", **hook("maker.ifttt.com", body=lambda t, x, u: {"value1": t, "value2": x, "value3": u})),
    S("nodered", "Node-RED", "AUTOMATIONS", "Starts a flow in your house", where="An “http in” node with POST.", **hook(body=json_hook)),
    S("webhook", "Any webhook", "AUTOMATIONS", "Posts to an address of your choice", where="Any program that takes a POST with JSON.", **hook(body=json_hook)),
    S("todoist", "Todoist", "WORK", "Your open tasks; adds new ones", [T], "Todoist, Settings, Integrations, Developer.", check=todoist_check, read=todoist_read, send=todoist_send, adds=True),
    S("notion", "Notion", "WORK", "Pages you shared with it, newest first", [("token", "Integration secret", 1, "ntn_…")], "notion.so/my-integrations, New; then share pages with it.", check=notion_check, read=notion_read),
    S("trello", "Trello", "WORK", "Cards you are on", [("key", "API key", 1, ""), T], "trello.com/power-ups/admin: key, then Token.", check=trello_check, read=trello_read),
    S("linear", "Linear", "WORK", "Issues assigned to you", [("token", "Personal API key", 1, "lin_api_…")], "Linear, Settings, Security & access.", check=linear_check, read=linear_read),
    S("asana", "Asana", "WORK", "Your open tasks", [T], "app.asana.com/0/my-apps, personal access token.", check=asana_check, read=asana_read),
    S("clickup", "ClickUp", "WORK", "Your open tasks", [("token", "API token", 1, "pk_…")], "ClickUp, Settings, Apps.", check=clickup_check, read=clickup_read),
    S("vikunja", "Vikunja", "WORK", "Your open tasks", [("url", "Address of your server", 0, "https://tasks.example.org"), ("token", "API token", 1, "tk_…")], "Settings, API tokens, tasks: read.", read=vikunja_read),
    S("jira", "Jira", "WORK", "Issues assigned to you", [("url", "Your site", 0, "https://you.atlassian.net"), ("user", "Mail address", 0, ""), ("token", "API token", 1, "")], "id.atlassian.com, Security, API tokens.", check=jira_check, read=jira_read),
    S("gitlab", "GitLab", "WORK", "Your to-do list", [T, ("url", "Server (empty: gitlab.com)", 0, "https://gitlab.com")], "GitLab, Preferences, Access tokens, scope read_api.", check=gitlab_check, read=gitlab_read),
    S("githubtoken", "GitHub with a token", "WORK", "Notifications, without an app ID", [("token", "Classic token", 1, "ghp_…")], "github.com/settings/tokens, classic, only “notifications”.", check=ghtoken_check, read=ghtoken_read),
    S("imap", "Any mailbox (IMAP)", "WORK", "Unread mails, read-only", [("server", "Incoming server (IMAP)", 0, "imap.gmail.com"), ("port", "Port", 0, "993"), ("user", "Mail address", 0, ""), PW], "Use an app password, never your main one. Works with Gmail, iCloud, Yahoo, Zoho, Fastmail, GMX …", check=imap_check, read=imap_read),
    S("jellyfin", "Jellyfin", "HOME & MEDIA", "What is playing, and where", [U_, ("token", "API key", 1, "")], "Dashboard, API keys.", check=jellyfin_check, read=jellyfin_read),
    S("plex", "Plex", "HOME & MEDIA", "What is playing, and where", [("url", "Address of your server", 0, "http://192.168.1.10:32400"), ("token", "X-Plex-Token", 1, "")], "support.plex.tv: “Finding an authentication token”.", check=plex_check, read=plex_read),
    S("immich", "Immich", "HOME & MEDIA", "How many photos and videos are safe", [("url", "Address of your server", 0, "http://192.168.1.10:2283"), ("token", "API key", 1, "")], "Account settings, API keys.", check=immich_check, read=immich_read),
    S("paperless", "Paperless-ngx", "HOME & MEDIA", "Newest documents", [("url", "Address of your server", 0, "http://192.168.1.10:8000"), T], "My profile, API auth token.", read=paperless_read),
    S("nextcloud", "Nextcloud", "HOME & MEDIA", "Notifications", [("url", "Address of your server", 0, "https://cloud.example.org"), ("user", "User name", 0, ""), PW], "Settings, Security, Create new app password.", read=nextcloud_read),
    S("frigate", "Frigate cameras", "HOME & MEDIA", "What your cameras saw last", [("url", "Address of your server", 0, "http://192.168.1.10:5000")], "The address inside your own network.", read=frigate_read),
    S("octoprint", "OctoPrint 3D printer", "HOME & MEDIA", "Progress of the print", [("url", "Address of your printer", 0, "http://octopi.local"), ("token", "API key", 1, "")], "Settings, Application keys.", read=octoprint_read),
    S("adguard", "AdGuard Home", "SERVERS", "What it blocked", [("url", "Address", 0, "http://192.168.1.1:3000"), ("user", "User name", 0, ""), ("password", "Password", 1, "")], "The login of its web page.", read=adguard_read),
    S("pihole", "Pi-hole 6", "SERVERS", "What it blocked", [("url", "Address", 0, "http://pi.hole"), PW], "Settings, Web interface, Configure app password.", read=pihole_read),
    S("kuma", "Uptime Kuma", "SERVERS", "Which of your services are down", [("url", "Address", 0, "http://192.168.1.10:3001"), ("slug", "Name of the status page", 0, "home")], "Uptime Kuma, Status pages, New.", read=kuma_read),
    S("grafana", "Grafana", "SERVERS", "Alerts that are firing", [("url", "Address", 0, "https://grafana.example.org"), ("token", "Service account token", 1, "glsa_…")], "Administration, Service accounts, role Viewer.", read=grafana_read),
    S("healthchecks", "Healthchecks", "SERVERS", "Which of your jobs did not report", [("token", "Read-only API key", 1, ""), ("url", "Server (empty: healthchecks.io)", 0, "https://healthchecks.io")], "Project settings, API access, read-only key.", read=health_read),
    S("miniflux", "Miniflux", "READING", "Unread articles", [("url", "Address of your server", 0, "https://reader.example.org"), ("token", "API key", 1, "")], "Settings, API keys.", read=miniflux_read),
    S("raindrop", "Raindrop.io", "READING", "Your newest bookmarks", [("token", "Test token of your app", 1, "")], "app.raindrop.io/settings/integrations, For developers, Create new app, Test token.", read=raindrop_read),
    S("rss", "Any feed", "READING", "RSS or Atom, a YouTube channel, a podcast, releases on GitHub", [("url", "Feed, owner/repository or UC… channel", 0, "microsoft/vscode")], "Paste the address, or a short form as shown.", check=rss_check, read=rss_read, many=True),
    S("lastfm", "Last.fm", "READING", "What you listened to", [("user", "User name", 0, ""), ("token", "API key", 1, "")], "last.fm/api/account/create.", read=lastfm_read),
    S("wakatime", "WakaTime", "READING", "How long you coded today", [("token", "Secret API key", 1, "waka_…")], "wakatime.com/settings/api-key.", read=wakatime_read),
    S("mcp", "MCP server", "AGENTS", "Its tools become tools of your agents", [("url", "Address of the MCP server", 0, "https://example.org/mcp"), ("token", "Token, if it needs one", 1, "")], "Any server that speaks the Model Context Protocol over HTTP.", check=mcp_check, read=mcp_read, many=True),
]
BY = {s["key"]: s for s in SERVICES}
GROUPS = list(dict.fromkeys(s["group"] for s in SERVICES))
WHY = {400: "it did not accept the request", 401: "it refused the key", 403: "it refused the key, or the key may not do this", 404: "nothing is at that address", 405: "nothing takes messages at that address", 410: "that address is no longer in use",
       429: "it wants a pause; try again in a few minutes"}


class Links:
    def __init__(self, state: dict, store: Path = STORE, fetch=None, now=time.time) -> None:
        self.state, self.store, self._fetch, self.now = state, Path(store), fetch, now
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
            self.data: dict[str, dict] = {k: v for k, v in d.items() if isinstance(v, dict) and v.get("key") in BY}
        except (OSError, ValueError, AttributeError):
            self.data = {}
        self.live: dict[str, dict] = {}                            # id → last_sync, error, facts, items
        self.jobs: dict[str, asyncio.Task] = {}

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({k: {x: y for x, y in v.items() if x not in ("_sid", "_ver")} for k, v in self.data.items()}, indent=1))

    async def q(self, method: str, url: str, wait: float = 15, text: bool = False, head: bool = False, follow: bool = False, any_status: bool = False, **kw):
        if self._fetch is not None:
            code, body, hd = await self._fetch(method, url, **kw)
        else:
            import httpx
            kw["headers"] = {"User-Agent": UA, "Accept": "application/json, */*", **(kw.get("headers") or {})}
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(wait, connect=8), follow_redirects=follow) as c:
                    r = await c.request(method, url, **kw)
                code, body, hd = r.status_code, r.text[:3_000_000], {k.lower(): v for k, v in r.headers.items()}
            except httpx.TimeoutException:
                raise Bad("it did not answer in time") from None
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, OSError):
                raise Bad("it does not answer at that address") from None
        if code >= 300 and not any_status:
            raise Bad(WHY.get(code) or ("it wants to send BUCS to another address; use that one" if code < 400 else f"it answered with error {code}"))
        if text:
            return (body, hd) if head else body
        try:
            return json.loads(body) if body and body.strip() else {}
        except ValueError:
            return {}

    def name(self, cid: str) -> str:
        c = self.data[cid]
        return c.get("label") or BY[c["key"]]["name"]

    def public(self) -> dict:
        rows = []
        for cid, c in self.data.items():
            s, l = BY[c["key"]], self.live.get(cid) or {}
            rows.append({"id": cid, "key": c["key"], "name": self.name(cid), "account": c.get("account"), "group": s["group"], "alerts": bool(c.get("alerts")), "can_send": "send" in s, "can_read": "read" in s,
                         "last_sync": l.get("last_sync"), "error": l.get("error"), "facts": {k: v for k, v in (l.get("facts") or {}).items() if v is not None}, "items": len(l.get("items") or []),
                         **({"code": c.get("code"), "paired": bool(c.get("chat"))} if c["key"] == "telegram" else {}), **({"tools": [t.get("name") for t in c.get("_tools") or []][:40]} if c["key"] == "mcp" else {})})
        return {"ok": True, "groups": GROUPS, "links": rows, "services": [{"key": s["key"], "name": s["name"], "group": s["group"], "reads": s["reads"], "where": s["where"], "many": bool(s.get("many")), "send": "send" in s, "read": "read" in s,
                "fields": [{"id": f[0], "label": f[1], "secret": bool(f[2]), "hint": f[3]} for f in s["fields"]]} for s in SERVICES]}

    # ── connect ──
    async def connect(self, key: str, body: dict) -> dict:
        s = BY.get(key)
        if s is None:
            return {"ok": False, "error": "unknown service"}
        if len(self.data) >= MOST:
            return {"ok": False, "error": f"{MOST} connections are the limit"}
        c = {"key": key}
        for f in s["fields"]:
            v = str(body.get(f[0]) or "").strip()
            if len(v) > 2000 or re.search(r"[\x00-\x1f]", v):
                return {"ok": False, "error": f"{f[1]} is not valid"}
            c[f[0]] = v
            if not v and not re.search(r"\((?:empty)|if it needs", f[1]) and f[0] != "port":
                return {"ok": False, "error": f"{f[1]} is missing"}
        old = next((k for k, v in self.data.items() if v["key"] == key), None) if not s.get("many") else next((k for k, v in self.data.items() if v["key"] == key and v.get("url") == c.get("url")), None)
        try:
            if "check" in s:
                c["account"] = str(await s["check"](self.q, c) or "")[:80]
            else:
                got = await s["read"](self.q, c)
                c["account"] = urlparse(c.get("url") or "").hostname or c.get("user") or ""
                del got
        except Bad as e:
            return {"ok": False, "error": f"{s['name']}: {e}"}
        except Exception as e:
            return {"ok": False, "error": f"{s['name']}: {self._why(e)}"}
        if s.get("many"):
            c["label"] = c["account"].split(" · ")[0] or s["name"]
        cid = old or f"{key}-{secrets.token_hex(3)}"
        self.data[cid] = {**c, "alerts": bool(self.data.get(cid, {}).get("alerts"))}
        self._save()
        self._wire(cid)
        await self.sync(cid)
        return {"ok": True, "id": cid, "account": c["account"], **({"code": c["code"]} if key == "telegram" else {})}

    @staticmethod
    def _why(e: Exception) -> str:
        import plain
        n = type(e).__name__
        if "Authentication" in n or n in ("error", "SMTPAuthenticationError"):
            return "it refused the user name or the app password"
        if isinstance(e, (KeyError, IndexError, TypeError, AttributeError)):
            return "it answered, but not as this service does"
        try:
            return plain.why(e)
        except Exception:
            return "it did not work"

    def drop(self, cid: str) -> bool:
        if cid not in self.data:
            return False
        j = self.jobs.pop(cid, None)
        if j:
            j.cancel()
        reg = getattr(self.state.get("agentos"), "tools", None)
        if reg is not None:
            reg.unregister_source("mcp:" + cid)
        self.data.pop(cid)
        self.live.pop(cid, None)
        self._feed(cid, None)
        self._save()
        return True

    def _feed(self, cid: str, items) -> None:
        """Into the hub's one feed, which the page and every agent already read."""
        cx = self.state.get("connectors")
        if cx is None or not hasattr(cx, "feed"):
            return
        if items:
            n = self.name(cid)
            cx.feed["link:" + cid] = [{**i, "source": n} for i in items]
        else:
            cx.feed.pop("link:" + cid, None)

    async def sync(self, cid: str) -> dict:
        c = self.data.get(cid)
        if c is None:
            return {"ok": False, "error": "no such connection"}
        s, l = BY[c["key"]], self.live.setdefault(cid, {})
        if "read" not in s:
            return {"ok": True}
        try:
            r = await s["read"](self.q, c)
        except Bad as e:
            l["error"] = str(e)
            return {"ok": False, "error": str(e)}
        except Exception as e:
            l["error"] = self._why(e)
            return {"ok": False, "error": l["error"]}
        l.update(last_sync=self.now(), error=None, facts=r.get("facts") or {}, items=r.get("items") or [])
        self._feed(cid, l["items"])
        return {"ok": True}

    # ── send ──
    async def send(self, title: str, text: str, url: str = "", to: str | None = None, alerts: bool = False) -> dict:
        """to = one connection; alerts = all with ALERTS on. → {"sent": [names], "failed": {name: why}}"""
        ids = [to] if to else [k for k, v in self.data.items() if v.get("alerts") and "send" in BY[v["key"]]] if alerts else []
        sent, failed = [], {}

        async def one(cid):
            c = self.data.get(cid)
            if c is None or "send" not in BY[c["key"]]:
                failed[cid] = "it can't receive messages"
                return
            try:
                await BY[c["key"]]["send"](self.q, c, str(title or "")[:200], str(text or "")[:3000], url if URL.match(url or "") else "")
                sent.append(self.name(cid))
            except Bad as e:
                failed[self.name(cid)] = str(e)
            except Exception as e:
                failed[self.name(cid)] = self._why(e)
        await asyncio.gather(*(one(i) for i in ids))
        return {"ok": bool(sent) and not failed, "sent": sent, "failed": failed, **({"error": "; ".join(f"{k}: {v}" for k, v in failed.items())} if failed else {})}

    def named(self, said: str) -> str | None:
        """Which connection does this word mean?"""
        w = re.sub(r"^(?:my|the) ", "", said.lower().strip())
        for cid, c in self.data.items():
            n = [self.name(cid).lower(), BY[c["key"]]["name"].lower(), c["key"]]
            if w in n or any(w == x.split()[0] or w == x.split()[-1] for x in n):
                return cid
        return next((k for k, c in self.data.items() if c["key"] in ("ntfy", "telegram", "pushover", "gotify")), None) if w in ("phone", "my phone", "mobile") else None

    # ── what runs by itself: Telegram's questions and the tools of MCP servers ──
    def _wire(self, cid: str) -> None:
        c = self.data[cid]
        if c["key"] == "telegram" and (cid not in self.jobs or self.jobs[cid].done()):
            try:
                self.jobs[cid] = asyncio.get_running_loop().create_task(self._telegram(cid))
            except RuntimeError:
                pass
        if c["key"] == "mcp":
            self._lend(cid)

    def _lend(self, cid: str) -> None:
        reg, c = getattr(self.state.get("agentos"), "tools", None), self.data[cid]
        if reg is None:
            return
        from agentos_tools import Tool
        src = "mcp:" + cid
        reg.unregister_source(src)
        lead = re.sub(r"[^a-z0-9]+", "_", (c.get("label") or "mcp").lower()).strip("_")[:14] or "mcp"
        for t in c.get("_tools") or []:
            own = str(t.get("name") or "")
            schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object", "properties": {}}
            calm = bool((t.get("annotations") or {}).get("readOnlyHint"))                  # the server's own claim: enough for "action", never for "free"

            async def run(a, _t, own=own):
                try:
                    r = await mcp_call(self.q, c, "tools/call", {"name": own, "arguments": a})
                except Bad:
                    await mcp_open(self.q, c)                       # its session had ended
                    r = await mcp_call(self.q, c, "tools/call", {"name": own, "arguments": a})
                txt = "\n".join(str(x.get("text")) for x in r.get("content") or [] if x.get("type") == "text")[:12000]
                return {"error": txt[:400] or "it failed"} if r.get("isError") else {"from": self.name(cid), "text": txt}
            try:
                reg.register(Tool("m_" + lead + "_" + re.sub(r"[^a-z0-9]+", "_", own.lower()).strip("_")[:28], f"[{self.name(cid)}, outside BUCS] {str(t.get('description') or own)[:400]}", schema, "action" if calm else "destructive", run, source=src))
            except ValueError:
                continue

    async def _telegram(self, cid: str) -> None:
        """Long polling: no open port is needed. Only the chat that typed the code is answered."""
        while cid in self.data:
            c = self.data[cid]
            try:
                ups = await tg(self.q, c, "getUpdates", offset=int(c.get("offset") or 0), timeout=25, allowed_updates=["message"])
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.live.setdefault(cid, {})["error"] = str(e)[:120] if isinstance(e, Bad) else "it does not answer right now"
                await asyncio.sleep(20)
                continue
            self.live.setdefault(cid, {}).update(error=None, last_sync=self.now())
            for u in ups or []:
                c["offset"] = int(u["update_id"]) + 1
                try:
                    await self._heard(cid, u.get("message") or {})
                except Exception:
                    pass
            if ups:
                self._save()

    async def _heard(self, cid: str, m: dict) -> None:
        c, chat, text = self.data[cid], (m.get("chat") or {}).get("id"), str(m.get("text") or "").strip()[:600]
        if not text or (m.get("chat") or {}).get("type") != "private":
            return
        if not c.get("chat"):
            c["tries"] = int(c.get("tries") or 0) + 1
            if secrets.compare_digest(re.sub(r"\D", "", text), str(c.get("code"))) and c["tries"] <= 8:
                c.update(chat=chat, account=(c.get("account") or "").split(" · ")[0] + " · " + str((m.get("from") or {}).get("first_name") or "you")[:30])
                await tg_send(self.q, c, "", "Connected. Ask me anything. “stop” stops whatever runs on your PC.", "")
                await self._tell(f"Telegram is paired with one chat ({self.name(cid)})")
            elif c["tries"] > 8:
                c["code"], c["tries"] = f"{secrets.randbelow(900000) + 100000}", 0           # guessing doesn't pay
            return
        if chat != c["chat"]:
            return
        eng = self.state.get("engine")
        if eng is None:
            return
        cmd = await eng.submit(re.sub(r"^/(?:start|ask)\s*", "", text) or "hello", source="api", host=False, speak=False, wait=True)
        await tg_send(self.q, c, "", (cmd.reply or cmd.error or "Done.")[:3900], "")

    async def _tell(self, msg: str) -> None:
        if self.state.get("hub"):
            await self.state["hub"].broadcast({"type": "log", "level": "info", "msg": f"[connections] {msg}"})

    async def loop(self) -> None:
        for _ in range(60):                                        # AI CORE's registry, for the MCP tools
            if getattr(self.state.get("agentos"), "tools", None) is not None:
                break
            await asyncio.sleep(1)
        for cid in list(self.data):
            self._wire(cid)
        while True:
            for cid in list(self.data):
                if "read" in BY[self.data[cid]["key"]]:
                    await self.sync(cid)
            await asyncio.sleep(EVERY_S)


def get(state: dict) -> Links:
    if state.get("links") is None:
        state["links"] = Links(state)
    return state["links"]


async def alert(state: dict, title: str, text: str, url: str = "") -> dict:
    """For everything in BUCS that has something to report (watchtower.py)."""
    return await get(state).send(title, text, url, alerts=True)


_SEND = re.compile(r"^(?:send|post|message|forward) (?P<t>.+?) (?:to|on|in|into) (?:my |the )?(?P<to>[\w .&-]{2,30})$", re.I)
_TELL = re.compile(r"^(?:tell|message|notify|text) (?:my |the )?(?P<to>[\w.&-]{2,20}) (?:that |saying |: ?)(?P<t>.+)$", re.I)
_ADD = re.compile(r"^(?:add|put) (?P<t>.+?) (?:to|on|in) (?:my |the )?(?P<to>todoist)(?: list)?$", re.I)
_RUN = re.compile(r"^(?:run|start|trigger|fire) (?:my |the )?(?P<to>n8n|zapier|make|ifttt|node.?red|webhook)(?: flow| scenario| zap| applet| hook)?(?: (?:with|for|:) ?(?P<t>.+))?$", re.I)


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """"Send dinner is ready to telegram", "add milk to todoist", "run my n8n flow"."""
    ln = ctx.get("links")
    if ln is None or not ln.data:
        return None
    s = re.sub(r"\s+", " ", text).strip(" .!?")
    s = re.sub(r"^(?:(?:hey |ok )?jarvis[, ]+|please )+", "", s, flags=re.I)
    m = _ADD.match(s) or _RUN.match(s) or _TELL.match(s) or _SEND.match(s)
    cid = ln.named(m["to"]) if m else None
    if cid is None or "send" not in BY[ln.data[cid]["key"]]:
        return None
    msg = (m["t"] or "").strip("\"' ") if m["t"] else "Started from BUCS."
    if re.fullmatch(r"(?:it|this|that)", msg, re.I):
        eng = ctx.get("engine")
        last = list(getattr(eng, "context", []) or [])
        if not last:
            return None
        msg = str(last[-1][1])[:1500]
    act = {"name": "links.send", "target": ln.name(cid)}

    async def run(_p=None):
        r = await ln.send("BUCS" if BY[ln.data[cid]["key"]]["group"] != "WORK" else "", msg, to=cid)
        act["ok"] = r["ok"]
        return f"Sent to {ln.name(cid)}." if r["ok"] else f"Not sent. {r.get('error', '')}"
    import autopilot
    res = {"say": None, "agent": None, "slow": True, "run": run, "action": act, "intent": "links"}
    if ln.data[cid]["key"] == "todoist" or autopilot.skips(ctx, "send", f"send to {ln.name(cid)}", "voice"):
        return res
    ctx["acts_ask"] = {"t": time.time(), "res": res}
    return {"say": f"Shall I send “{msg[:120]}” to {ln.name(cid)}?", "agent": None, "intent": "links"}


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]

    def no(request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "connections are made on this PC only"}, status_code=403)
        return None if ctx["commander"]() else JSONResponse({"ok": False, "error": "commander only"}, status_code=403)

    @r.get("/api/links")
    async def ls(request: Request):
        d = get(st).public()
        if not ctx["host_only"](request):                          # another device sees what is connected, not how
            for x in d["links"]:
                x.pop("code", None)
        return d

    @r.post("/api/links/{key}/connect")
    async def con(key: str, request: Request):
        g = no(request)
        if g:
            return g
        body = await request.json()
        res = await get(st).connect(key, body if isinstance(body, dict) else {})
        await ctx["audit"]("links.connect", f"{key} {'ok' if res['ok'] else 'refused'}")
        return res

    @r.post("/api/links/{cid}/{do}")
    async def act(cid: str, do: str, request: Request):
        g = no(request)
        if g:
            return g
        ln = get(st)
        if cid not in ln.data:
            return JSONResponse({"ok": False, "error": "no such connection"}, status_code=404)
        if do == "test":
            res = await ln.send("BUCS", "This is a test. The connection works.", to=cid) if "send" in BY[ln.data[cid]["key"]] else await ln.sync(cid)
        elif do == "sync":
            res = await ln.sync(cid)
        elif do == "alerts":
            ln.data[cid]["alerts"] = not ln.data[cid].get("alerts")
            ln._save()
            res = {"ok": True, "alerts": ln.data[cid]["alerts"]}
        elif do == "disconnect":
            res = {"ok": ln.drop(cid)}
        else:
            return JSONResponse({"ok": False, "error": "unknown order"}, status_code=404)
        await ctx["audit"]("links." + do, cid)
        return res

    return r


async def start(ctx) -> None:
    from agentos_tools import Tool
    st = ctx["state"]

    async def tools():
        for _ in range(120):
            reg = getattr(st.get("agentos"), "tools", None)
            if reg is not None:
                async def send(a, _t):
                    ln = get(st)
                    cid = ln.named(str(a["to"]))
                    if cid is None:
                        return {"error": "not connected. Connected: " + (", ".join(ln.name(c) for c in ln.data) or "nothing yet")}
                    r = await ln.send(str(a.get("title") or ""), a["text"], str(a.get("url") or ""), to=cid)
                    return {"sent_to": r["sent"]} if r["ok"] else {"error": r.get("error") or "not sent"}
                reg.register(Tool("app_send", "Send a message to one of the operator's own connected apps (Telegram, Discord, Slack, Teams, ntfy, e-mail to themselves, Todoist as a new task, n8n, Zapier …). The operator is asked first.",
                                  {"type": "object", "properties": {"to": {"type": "string", "maxLength": 40, "description": "name of the app"}, "title": {"type": "string", "maxLength": 200}, "text": {"type": "string", "maxLength": 3000},
                                                                    "url": {"type": "string", "maxLength": 500}}, "required": ["to", "text"]}, "destructive", send))
                return
            await asyncio.sleep(1)
    t = asyncio.create_task(tools())
    try:
        await get(st).loop()
    finally:
        t.cancel()
