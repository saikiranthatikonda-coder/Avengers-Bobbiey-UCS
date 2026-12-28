"""APP LINKS, second shelf (v10.5): more services for the CONNECTIONS HUB. The rules are those of links.py; this file is only a table.

rest() turns a few facts about a service into the check and read that links.py expects:
  root   its address, or None when the operator gives one (your own server)
  auth   the header that carries the key
  me     the path that says whose key it is, and how to read the name from the answer
  path   the path of the list to show; rows = one entry → item; facts = the answer → figures
Every service here is read-only, except where `send` or `adds` says otherwise."""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse

from links_core import Bad, S, _ts, base, basic, bearer, hook, host_is, item, json_hook

URL_ = lambda hint: ("url", "Address of your server", 0, hint)
KEY = lambda hint="", label="API key": ("token", label, 1, hint)
T = ("token", "Access token", 1, "")
USER = ("user", "User name", 0, "")
PW = ("password", "Password", 1, "")
now = lambda: datetime.now(timezone.utc)
day = lambda d=0: (datetime.now() + timedelta(days=d)).strftime("%Y-%m-%d")                  # the operator's own day, not Greenwich's
iso = lambda d=0: (now() + timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")
hdr = lambda name, lead="": lambda c: {name: lead + c["token"]}
tok = lambda c: bearer(c["token"])
joined = lambda title, text, url: "\n".join(x for x in (title, text, url) if x)


def dig(d, path, default=None):
    """dig(answer, "data.0.name"): the value there, or the default. "" is the answer itself."""
    for p in [x for x in path.split(".") if x]:
        try:
            d = d[int(p)] if isinstance(d, list) else d[p]
        except (KeyError, IndexError, TypeError, ValueError):
            return default
    return default if d is None else d


def rest(root, auth, me=None, path=None, lst="", rows=None, facts=None, most=30, body=None):
    at = (lambda c: root) if root else base
    fill = lambda p, c: p(c) if callable(p) else p

    async def get(q, c, p):
        return await q("POST" if body else "GET", at(c) + fill(p, c), headers=auth(c), **({"json": body(c, p)} if body else {}))

    async def check(q, c):
        r = await get(q, c, me[0])
        who = me[1](r, c) if callable(me[1]) else dig(r, me[1])
        if who is None or who is False:
            raise Bad("it answered, but not as this service does")
        return who

    async def read(q, c):
        r = await get(q, c, path)
        if r == {}:
            raise Bad("it answered, but not as this service does")
        found = dig(r, lst, []) if lst is not None else []
        if not isinstance(found, list):
            raise Bad("it answered, but not as this service does")
        return {"items": [x for x in (rows(e, c) for e in found[:most]) if x] if rows else [], "facts": facts(r, found, c) if facts else {}}
    return {**({"check": check} if me else {}), **({"read": read} if path else {})}


def post(url, auth, body, form=False):
    async def send(q, c, title, text, link):
        await q("POST", url(c), headers=auth(c), **{"data" if form else "json": body(c, title, text, link)})
    return send


# ── a few that need more than one step ──
async def whatsapp_check(q, c):
    if not re.fullmatch(r"\d{8,20}", c["phone"]) or not re.fullmatch(r"\d{8,15}", re.sub(r"\D", "", c["to"])):
        raise Bad("the phone number ID and your own number consist of digits, the number with its country code")
    return (await q("GET", f"https://graph.facebook.com/v23.0/{c['phone']}?fields=display_phone_number", headers=tok(c))).get("display_phone_number")


async def signal_check(q, c):
    if not re.fullmatch(r"\+\d{7,15}", c["user"]):
        raise Bad("your number starts with + and the country code")
    r = await q("GET", base(c) + "/v1/accounts")
    if c["user"] not in (r or []):
        raise Bad("that number is not linked in signal-cli-rest-api yet")
    return c["user"][:5] + "…"


async def actions_check(q, c):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", c["repo"]) or not re.fullmatch(r"[\w.-]+\.ya?ml", c["flow"]):
        raise Bad("give owner/repository, and the file of the workflow, like deploy.yml")
    return (await q("GET", f"https://api.github.com/repos/{c['repo']}/actions/workflows/{c['flow']}", headers=tok(c))).get("name")


async def actions_send(q, c, title, text, url):
    r = await q("GET", f"https://api.github.com/repos/{c['repo']}", headers=tok(c))
    await q("POST", f"https://api.github.com/repos/{c['repo']}/actions/workflows/{c['flow']}/dispatches", headers=tok(c), json={"ref": r.get("default_branch") or "main"}, text=True)


async def jenkins_read(q, c):
    lv = "name,fullName,color,url"
    r = await q("GET", base(c) + f"/api/json?tree=jobs[{lv},jobs[{lv},jobs[{lv},jobs[{lv}]]]]", headers=basic(c["user"], c["token"]))
    if "jobs" not in r:
        raise Bad("it answered, but not as this service does")

    def leaves(j):                                                                 # folders and multibranch pipelines hold their jobs deeper
        for x in j or []:
            if x.get("jobs") is not None:
                yield from leaves(x["jobs"])
            elif x.get("color"):
                yield x
    j = list(leaves(r["jobs"]))
    bad = [x for x in j if str(x["color"]).startswith("red")]
    n = lambda x: x.get("fullName") or x.get("name")
    return {"items": [item("red:" + n(x), "FAILED", n(x), "", time.time(), x.get("url")) for x in bad[:30]], "facts": {"jobs": len(j), "failed": len(bad)}}


async def airtable_check(q, c):
    who = (await q("GET", "https://api.airtable.com/v0/meta/whoami", headers=tok(c))).get("id")
    if not who:
        raise Bad("it refused the key")
    await airtable_read(q, c)                                                      # the table must exist, too
    return c["table"]


async def airtable_read(q, c):
    f = quote("IS_AFTER(CREATED_TIME(),DATEADD(NOW(),-30,'days'))", safe="")
    r = await q("GET", f"https://api.airtable.com/v0/{quote(c['base'], safe='')}/{quote(c['table'], safe='')}?pageSize=100&filterByFormula={f}", headers=tok(c))
    if not isinstance(r.get("records"), list):
        raise Bad("it answered, but not as this service does")
    new = sorted(r["records"], key=lambda x: str(x.get("createdTime")), reverse=True)
    first = lambda x: next((str(v) for v in (x.get("fields") or {}).values() if isinstance(v, (str, int, float)) and not isinstance(v, bool)), "row")
    return {"items": [item(x["id"], "row", first(x), "", x.get("createdTime"), "", False) for x in new[:30]], "facts": {"new in 30 days": "100+" if r.get("offset") else len(new)}}


async def monday(q, c, query):
    r = await q("POST", "https://api.monday.com/v2", headers={"Authorization": c["token"]}, json={"query": query})
    if r.get("errors") or "data" not in r:
        raise Bad("it refused the key")
    return r["data"]


async def monday_check(q, c):
    return (await monday(q, c, "{ me { name } }"))["me"]["name"]


async def monday_read(q, c):
    b = (await monday(q, c, "{ boards(limit: 25, order_by: used_at) { id name url updated_at } }"))["boards"]
    return {"items": [item(x["id"], "board", x["name"], "", x.get("updated_at"), x.get("url"), False) for x in b], "facts": {"boards": len(b)}}


async def calendly_check(q, c):
    me = (await q("GET", "https://api.calendly.com/users/me", headers=tok(c)))["resource"]
    c["me"] = me["uri"]
    return me.get("name")


async def calendly_read(q, c):
    r = await q("GET", f"https://api.calendly.com/scheduled_events?user={quote(c.get('me') or '', safe='')}&status=active&sort=start_time:asc&min_start_time={iso()}&count=30", headers=tok(c))
    e = r.get("collection") or []
    return {"items": [item(x["uri"], "booked", x.get("name"), "", x.get("start_time"), "", False) for x in e], "facts": {"coming up": len(e)}}


async def clockify_check(q, c):
    me = await q("GET", "https://api.clockify.me/api/v1/user", headers={"X-Api-Key": c["token"]})
    c["me"], c["space"] = me["id"], me.get("activeWorkspace") or me.get("defaultWorkspace")
    return me.get("name")


async def clockify_read(q, c):
    r = await q("GET", f"https://api.clockify.me/api/v1/workspaces/{c.get('space')}/user/{c.get('me')}/time-entries?page-size=20", headers={"X-Api-Key": c["token"]})
    run = [x for x in r if not (x.get("timeInterval") or {}).get("end")]
    return {"items": [item(x["id"], "running" if x in run else "time", x.get("description") or "(no text)", "", (x.get("timeInterval") or {}).get("start"), "", False) for x in r], "facts": {"running now": run[0].get("description") or "yes" if run else "nothing"}}


async def stripe_check(q, c):
    if not c["token"].startswith("rk_"):
        raise Bad("BUCS only takes a restricted key (rk_…) with read access, never your full secret key")
    await q("GET", "https://api.stripe.com/v1/balance", headers=tok(c))
    return "read-only"


async def stripe_read(q, c):
    b = await q("GET", "https://api.stripe.com/v1/balance", headers=tok(c))
    zero = {"jpy", "krw", "vnd", "clp", "xaf", "xof", "pyg", "rwf", "bif", "djf", "gnf", "kmf", "mga", "vuv", "xpf"}
    three = {"bhd", "jod", "kwd", "omr", "tnd"}

    def amount(x):
        k = 0 if x["currency"] in zero else 3 if x["currency"] in three else 2
        return f"{x['amount'] / 10 ** k:,.{k}f} {x['currency'].upper()}"
    return {"facts": {"available": ", ".join(amount(x) for x in b.get("available") or []), "pending": ", ".join(amount(x) for x in b.get("pending") or [])}}


async def zotero_check(q, c):
    r = await q("GET", "https://api.zotero.org/keys/current", headers={"Zotero-API-Key": c["token"], "Zotero-API-Version": "3"})
    c["me"] = str(r["userID"])
    return r.get("username")


async def zotero_read(q, c):
    r = await q("GET", f"https://api.zotero.org/users/{c.get('me')}/items/top?limit=20&sort=dateAdded&direction=desc&format=json", headers={"Zotero-API-Key": c["token"], "Zotero-API-Version": "3"})
    return {"items": [item(x["key"], (x.get("data") or {}).get("itemType", "item"), (x.get("data") or {}).get("title"), (x.get("meta") or {}).get("creatorSummary"), (x.get("data") or {}).get("dateAdded"), dig(x, "links.alternate.href", ""), False) for x in r]}


async def readwise_check(q, c):
    await q("GET", "https://readwise.io/api/v2/auth/", headers={"Authorization": "Token " + c["token"]})
    return "your library"


async def readwise_read(q, c):
    r = await q("GET", "https://readwise.io/api/v3/list/?location=new", headers={"Authorization": "Token " + c["token"]})
    return {"items": [item(x["id"], "to read", x.get("title"), x.get("author"), x.get("saved_at"), x.get("source_url")) for x in (r.get("results") or [])[:30]], "facts": {"to read": r.get("count")}}


LOCAL = re.compile(r"^(?:127\.0\.0\.1|localhost|\[?::1\]?)$")


def local_only(c, hint):
    c["url"] = c.get("url") or hint
    if not LOCAL.match(urlparse(base(c)).hostname or ""):
        raise Bad("this program listens on this PC only: use " + hint)
    return base(c)


async def obsidian_check(q, c):
    r = await q("GET", local_only(c, "http://127.0.0.1:27123") + "/", headers=tok(c))
    if not r.get("authenticated"):
        raise Bad("it refused the key")
    return "your vault"


async def obsidian_send(q, c, title, text, url):
    await q("POST", local_only(c, "http://127.0.0.1:27123") + "/periodic/daily/", headers={**tok(c), "Content-Type": "text/markdown"}, content=f"\n- {joined(title, text, url)}\n".encode(), text=True)


async def joplin_check(q, c):
    u = local_only(c, "http://127.0.0.1:41184")
    await q("GET", f"{u}/notes?limit=1&token={quote(c['token'])}")
    return "your notes"


async def joplin_read(q, c):
    r = await q("GET", f"{local_only(c, 'http://127.0.0.1:41184')}/notes?limit=20&order_by=updated_time&order_dir=DESC&fields=id,title,updated_time&token={quote(c['token'])}")
    return {"items": [item(x["id"], "note", x.get("title"), "", x.get("updated_time"), "", False) for x in r.get("items") or []]}


async def joplin_send(q, c, title, text, url):
    await q("POST", f"{local_only(c, 'http://127.0.0.1:41184')}/notes?token={quote(c['token'])}", json={"title": (title or text)[:120], "body": joined("", text, url)})


async def kodi(q, c, method, **p):
    r = await q("POST", base(c) + "/jsonrpc", headers=basic(c["user"], c["password"]) if c.get("user") else {}, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": p})
    if "result" not in r:
        raise Bad("it answered, but not as Kodi does")
    return r["result"]


async def kodi_check(q, c):
    return (await kodi(q, c, "Application.GetProperties", properties=["name", "version"])).get("name")


async def kodi_read(q, c):
    on = await kodi(q, c, "Player.GetActivePlayers")
    out = []
    for p in on[:3]:
        x = (await kodi(q, c, "Player.GetItem", playerid=p["playerid"], properties=["title", "showtitle", "artist"])).get("item") or {}
        out.append(item(f"kodi{p['playerid']}{x.get('label')}", "playing", x.get("title") or x.get("label"), x.get("showtitle") or ", ".join(x.get("artist") or []), time.time(), "", False))
    return {"items": out, "facts": {"playing now": len(on)}}


async def kodi_send(q, c, title, text, url):
    await kodi(q, c, "GUI.ShowNotification", title=(title or "BUCS")[:60], message=(text or title)[:200], displaytime=8000)


async def subsonic(q, c, what):
    salt = secrets.token_hex(6)
    a = f"u={quote(c['user'])}&t={hashlib.md5((c['password'] + salt).encode()).hexdigest()}&s={salt}&v=1.16.1&c=bucs&f=json"           # noqa: S324 (the protocol asks for md5)
    r = dig(await q("GET", f"{base(c)}/rest/{what}.view?{a}"), "subsonic-response", {})
    if r.get("status") != "ok":
        raise Bad("it refused the user name or the password")
    return r


async def subsonic_check(q, c):
    return (await subsonic(q, c, "ping")).get("type") or "your music"


async def subsonic_read(q, c):
    n = dig(await subsonic(q, c, "getNowPlaying"), "nowPlaying.entry", [])
    return {"items": [item(x["id"], "playing", x.get("title"), x.get("artist"), time.time(), "", False) for x in n], "facts": {"playing now": len(n)}}


async def moonraker_read(q, c):
    s = dig(await q("GET", base(c) + "/printer/objects/query?print_stats&display_status&extruder&heater_bed", headers={"X-Api-Key": c["token"]} if c.get("token") else {}), "result.status")
    if not isinstance(s, dict):
        raise Bad("it answered, but not as Moonraker does")
    return {"facts": {"printer": dig(s, "print_stats.state"), "done %": round(100 * (dig(s, "display_status.progress") or 0), 1), "nozzle °C": dig(s, "extruder.temperature"), "bed °C": dig(s, "heater_bed.temperature")}}


async def tibber(q, c, query):
    r = await q("POST", "https://api.tibber.com/v1-beta/gql", headers=tok(c), json={"query": query})
    if r.get("errors") or "data" not in r:
        raise Bad("it refused the key")
    return r["data"]["viewer"]


async def tibber_check(q, c):
    return (await tibber(q, c, "{ viewer { name } }"))["name"]


async def tibber_read(q, c):
    p = dig(await tibber(q, c, "{ viewer { homes { currentSubscription { priceInfo { current { total currency level } } } } } }"), "homes.0.currentSubscription.priceInfo.current", {})
    return {"facts": {"power price now": f"{p['total']:.3f} {p['currency']}/kWh" if p.get("total") is not None else None, "level": str(p.get("level") or "").replace("_", " ").lower() or None}}


async def trakt_read(q, c):
    if not re.fullmatch(r"[\w.-]{2,60}", c["user"]):
        raise Bad("that is not a Trakt user name")
    r = await q("GET", f"https://api.trakt.tv/users/{c['user']}/history?limit=20", headers={"trakt-api-key": c["token"], "trakt-api-version": "2"})
    t = lambda x: f"{dig(x, 'show.title')} S{dig(x, 'episode.season')}E{dig(x, 'episode.number')}" if x.get("show") else dig(x, "movie.title")
    return {"items": [item(x["id"], "watched", t(x), "", x.get("watched_at"), "", False) for x in r]}


async def zabbix(q, c, method, params, key=True):
    ask = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    r = await q("POST", base(c) + "/api_jsonrpc.php", headers=tok(c) if key else {}, json=ask)
    if key and r.get("error"):                                                     # 6.0 and 6.2 want the token in the question; since 7.2 only the header works
        r = await q("POST", base(c) + "/api_jsonrpc.php", json={**ask, "auth": c["token"]})
    if r.get("error") or "result" not in r:
        raise Bad("it refused the key" if key else "it answered, but not as this service does")
    return r["result"]


async def zabbix_check(q, c):
    v = await zabbix(q, c, "apiinfo.version", [], key=False)
    await zabbix(q, c, "problem.get", {"limit": 1})
    return f"Zabbix {v}"


async def zabbix_read(q, c):
    r = await zabbix(q, c, "problem.get", {"sortfield": ["eventid"], "sortorder": "DESC", "limit": 40, "output": ["eventid", "name", "severity", "clock"]})
    return {"items": [item(x["eventid"], "problem", x["name"], "", float(x["clock"]), "", int(x.get("severity") or 0) >= 3) for x in r[:30]], "facts": {"problems": len(r)}}


async def uptimerobot_read(q, c):
    async def ask(**kw):
        r = await q("POST", "https://api.uptimerobot.com/v2/getMonitors", data={"api_key": c["token"], "format": "json", **kw})
        if r.get("stat") != "ok":
            raise Bad("it refused the key")
        return r
    n = dig(await ask(limit=1), "pagination.total")
    down = [x for x in (await ask(statuses="8-9")).get("monitors") or [] if x.get("status") in (8, 9)]          # asked for by state: one page holds only 50
    return {"items": [item(f"down:{x['id']}", "DOWN", f"{x.get('friendly_name')} does not answer", "", time.time(), x.get("url")) for x in down[:30]], "facts": {"watched": n, "down": len(down)}}


async def grocy_read(q, c):
    r = await q("GET", base(c) + "/api/stock/volatile?due_soon_days=5", headers={"GROCY-API-KEY": c["token"]})
    if "due_products" not in r:
        raise Bad("it answered, but not as this service does")
    past, soon = r.get("overdue_products") or [], r["due_products"] or []
    it = lambda x, k: item(f"{k}:{x.get('product_id')}", k, dig(x, "product.name"), f"until {x.get('best_before_date')}", None)
    return {"items": [it(x, "past its date") for x in past[:15]] + [it(x, "use soon") for x in soon[:15]], "facts": {"past its date": len(past), "use soon": len(soon), "to buy": len(r.get("missing_products") or [])}}


async def memos_check(q, c):
    """Lists of memos are open to everybody, so they prove nothing. Who am I? Its path changed between versions."""
    said = []
    for m, p in (("GET", "/api/v1/auth/me"), ("GET", "/api/v1/auth/sessions/current"), ("POST", "/api/v1/auth/status"), ("GET", "/api/v1/user/me")):
        try:
            r = await q(m, base(c) + p, headers=tok(c))
        except Bad as e:
            if str(e).startswith("it does not answer") or "in time" in str(e):
                raise
            said.append(e)
            continue
        who = next((x for x in (dig(r, "user.username"), dig(r, "user.name"), dig(r, "username"), dig(r, "name")) if x), None)
        if who:
            return who
    if len(said) == 4 and all(str(e).startswith("nothing ") for e in said):      # no such path in any version: the address is wrong, not the key
        raise said[0]
    raise Bad("it refused the key")


async def chess_read(q, c):
    if not re.fullmatch(r"[\w-]{2,40}", c["user"]):
        raise Bad("that is not a user name there")
    r = await q("GET", f"https://api.chess.com/pub/player/{c['user'].lower()}/stats")
    return {"facts": {k: dig(r, f"chess_{k}.last.rating") for k in ("rapid", "blitz", "bullet", "daily")}}


async def steam(q, c, what):
    if not re.fullmatch(r"\d{17}", c["user"]):
        raise Bad("your SteamID has 17 digits")
    return dig(await q("GET", f"https://api.steampowered.com/{what}&key={quote(c['token'])}"), "response", {})


async def steam_check(q, c):
    p = dig(await steam(q, c, f"ISteamUser/GetPlayerSummaries/v2/?steamids={c['user']}"), "players.0")
    if not p:
        raise Bad("nobody has that SteamID")
    return p.get("personaname")


async def steam_read(q, c):
    r = await steam(q, c, f"IPlayerService/GetRecentlyPlayedGames/v1/?steamid={c['user']}&count=10")
    g = r.get("games") or []
    return {"items": [item(x["appid"], "played", x.get("name"), f"{x.get('playtime_2weeks', 0) / 60:.1f} h in two weeks", None, f"https://store.steampowered.com/app/{x['appid']}", False) for x in g], "facts": {"hours in two weeks": round(sum(x.get("playtime_2weeks", 0) for x in g) / 60, 1)}}


async def dockerhub_read(q, c):
    if not re.fullmatch(r"[a-z0-9_-]+/[a-z0-9._-]+", c["repo"]):
        raise Bad("give it as owner/image, or library/nginx for an official one")
    r = await q("GET", f"https://hub.docker.com/v2/repositories/{c['repo']}/")
    return {"facts": {"pulls": r.get("pull_count"), "stars": r.get("star_count"), "updated": str(r.get("last_updated") or "")[:10]}}


async def npm_read(q, c):
    if not re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]+", c["repo"]):
        raise Bad("that is not the name of a package")
    r = await q("GET", f"https://api.npmjs.org/downloads/point/last-week/{c['repo']}")
    v = await q("GET", f"https://registry.npmjs.org/{quote(c['repo'], safe='@')}/latest")
    return {"facts": {"downloads in a week": r.get("downloads"), "version": v.get("version")}}


async def pypi_read(q, c):
    if not re.fullmatch(r"[\w.-]+", c["repo"]):
        raise Bad("that is not the name of a package")
    r = dig(await q("GET", f"https://pypi.org/pypi/{c['repo']}/json"), "info", {})
    return {"facts": {"version": r.get("version"), "about": str(r.get("summary") or "")[:80]}}


async def repo_read(q, c):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", c["repo"]):
        raise Bad("give it as owner/repository")
    r = await q("GET", f"https://api.github.com/repos/{c['repo']}")
    return {"facts": {"stars": r.get("stargazers_count"), "forks": r.get("forks_count"), "open issues and pull requests": r.get("open_issues_count")}}


async def azure_check(q, c):
    try:
        r = await q("GET", f"https://dev.azure.com/{quote(c['site'])}/_apis/projects?api-version=7.1", headers=basic("", c["token"]))
    except Bad as e:
        raise Bad("it refused the key") if "another address" in str(e) or "not as this service" in str(e) else e from None      # it answers a wrong key with its sign-in page
    if not isinstance(r.get("value"), list):
        raise Bad("it refused the key")
    return c["site"]


async def pipedream_check(q, c):
    host_is(c, "m.pipedream.net")
    return "your workflow"                                                         # its host name is the secret itself


def sub(ends):
    """yourname → https://yourname.<ends>, so nobody has to type the address."""
    return lambda c: "https://" + re.sub(r"[^a-z0-9-]", "", c["site"].lower().removeprefix("https://").split(".")[0]) + "." + ends


def at_site(ends, auth, me, path, lst, rows, facts):
    root = sub(ends)

    async def check(q, c):
        r = await q("GET", root(c) + me[0], headers=auth(c))
        return me[1](r, c)

    async def read(q, c):
        r = await q("GET", root(c) + (path(c) if callable(path) else path), headers=auth(c))
        f = dig(r, lst, [])
        return {"items": [rows(x, c) for x in f[:30]], "facts": facts(r, f, c)}
    return {"check": check, "read": read}


def zendesk_me(r, c):
    c["me"] = str(dig(r, "user.id") or "")
    if not c["me"] or not dig(r, "user.email"):
        raise Bad("it refused the key")
    return dig(r, "user.name")


ZEN = lambda c: basic(c["user"] + "/token", c["token"])
SITE = lambda hint: ("site", "Your address there", 0, hint)
REPO = lambda label, hint: ("repo", label, 0, hint)
n_ = lambda key, cap=0: (lambda r, f, c: {key: f"{len(f)}+" if cap and len(f) >= cap else len(f)})            # cap: a full page means "at least"
total = lambda key, path: (lambda r, f, c: {key: dig(r, path)})

MORE = [
    # ── messages ──
    S("whatsapp", "WhatsApp Business", "MESSAGES", "Messages to your own number", [("phone", "Phone number ID", 0, "from Meta's developer page"), T, ("to", "Your own number", 0, "91 98…")], "developers.facebook.com, your app, WhatsApp, API setup. Meta delivers free text only within 24 hours after you wrote to that number.", check=whatsapp_check,
      send=post(lambda c: f"https://graph.facebook.com/v23.0/{c['phone']}/messages", tok, lambda c, t, x, u: {"messaging_product": "whatsapp", "to": re.sub(r"\D", "", c["to"]), "type": "text", "text": {"body": joined(t, x, u)[:4000]}})),
    S("signal", "Signal", "MESSAGES", "Messages to yourself, through your own signal-cli", [URL_("http://192.168.1.10:8080"), ("user", "Your number", 0, "+91…")], "Run signal-cli-rest-api at home and link it to your account.", check=signal_check,
      send=post(lambda c: base(c) + "/v2/send", lambda c: {}, lambda c, t, x, u: {"message": joined(t, x, u), "number": c["user"], "recipients": [c["user"]]})),
    S("webex", "Webex", "MESSAGES", "Messages into your space", [KEY("", "Bot token"), ("room", "Space ID", 0, "")], "developer.webex.com, My Webex Apps, Create a Bot; add it to your space.", **rest("https://webexapis.com/v1", tok, ("/people/me", "displayName")),
      send=post(lambda c: "https://webexapis.com/v1/messages", tok, lambda c, t, x, u: {"roomId": c["room"], "text": joined(t, x, u)[:7000]})),
    S("line", "LINE", "MESSAGES", "Messages to yourself", [KEY("", "Channel access token"), ("to", "Your user ID", 0, "U…")], "developers.line.biz, Messaging API channel.", **rest("https://api.line.me", tok, ("/v2/bot/info", "displayName")),
      send=post(lambda c: "https://api.line.me/v2/bot/message/push", tok, lambda c, t, x, u: {"to": c["to"], "messages": [{"type": "text", "text": joined(t, x, u)[:4900]}]})),
    S("pushbullet", "Pushbullet", "MESSAGES", "Push messages to your devices", [T], "pushbullet.com, Settings, Create access token.", **rest("https://api.pushbullet.com/v2", hdr("Access-Token"), ("/users/me", "name")),
      send=post(lambda c: "https://api.pushbullet.com/v2/pushes", hdr("Access-Token"), lambda c, t, x, u: {"type": "link" if u else "note", "title": t or "BUCS", "body": x, **({"url": u} if u else {})})),
    S("bark", "Bark", "MESSAGES", "Push messages to your iPhone", [KEY("", "Device key"), ("url", "Server (empty: api.day.app)", 0, "https://api.day.app")], "Install Bark on the iPhone; it shows the key.", check=None,
      send=post(lambda c: base(c) + "/push", lambda c: {}, lambda c, t, x, u: {"device_key": c["token"], "title": t or "BUCS", "body": x or t, **({"url": u} if u else {})})),
    S("apprise", "Apprise", "MESSAGES", "One address for 100 more messengers", [URL_("http://192.168.1.10:8000"), KEY("", "Configuration key")], "Your own Apprise API server.", check=None,
      send=post(lambda c: f"{base(c)}/notify/{quote(c['token'])}", lambda c: {}, lambda c, t, x, u: {"title": t or "BUCS", "body": joined("", x or t, u)})),
    S("feishu", "Lark / Feishu", "MESSAGES", "Messages into your group", where="Group settings, Bots, Custom bot.", **hook("open.feishu.cn", "open.larksuite.com", code=True, body=lambda t, x, u: {"msg_type": "text", "content": {"text": joined(t, x, u)}})),
    S("dingtalk", "DingTalk", "MESSAGES", "Messages into your group", where="Group settings, Bots, Custom; use the keyword BUCS.", **hook("oapi.dingtalk.com", code=True, body=lambda t, x, u: {"msgtype": "text", "text": {"content": joined("BUCS · " + t, x, u)}})),
    S("wecom", "WeCom", "MESSAGES", "Messages into your group", where="Group, Add group robot.", **hook("qyapi.weixin.qq.com", code=True, body=lambda t, x, u: {"msgtype": "text", "text": {"content": joined(t, x, u)[:2000]}})),
    S("cliq", "Zoho Cliq", "MESSAGES", "Messages into your channel", where="Cliq, Bots & tools, Webhook tokens; the channel's address with ?zapikey=…", **hook("cliq.zoho.com", "cliq.zoho.in", "cliq.zoho.eu")),

    # ── automations ──
    S("powerautomate", "Power Automate", "AUTOMATIONS", "Starts a flow", where="New flow, “When an HTTP request is received”.", **hook("logic.azure.com", "powerplatform.com", body=json_hook)),
    S("pipedream", "Pipedream", "AUTOMATIONS", "Starts a workflow", where="New workflow, trigger HTTP / Webhook.", **{**hook("m.pipedream.net", body=json_hook), "check": pipedream_check}),
    S("activepieces", "Activepieces", "AUTOMATIONS", "Starts a flow", where="Trigger “Catch webhook”; the live address.", **hook(body=json_hook)),
    S("windmill", "Windmill", "AUTOMATIONS", "Starts a script or flow", where="Your script or flow, Webhooks, address with token.", **hook(body=json_hook)),
    S("huginn", "Huginn", "AUTOMATIONS", "Wakes one of your agents", where="A Webhook Agent; copy its address.", **hook(body=json_hook)),
    S("ghactions", "GitHub Actions", "AUTOMATIONS", "Starts one of your workflows", [REPO("Owner/repository", "you/project"), ("flow", "Workflow file", 0, "deploy.yml"), KEY("github_pat_…", "Fine-grained token")], "Only this repository, permission “Actions: read and write”. The workflow needs “workflow_dispatch”.", check=actions_check, send=actions_send),
    S("jenkins", "Jenkins", "AUTOMATIONS", "Which of your jobs failed", [URL_("http://192.168.1.10:8080"), USER, KEY("", "API token")], "Your name, Security, API token.", read=jenkins_read),

    # ── work ──
    S("airtable", "Airtable", "WORK", "Rows added in the last 30 days", [KEY("pat…", "Personal access token"), ("base", "Base ID", 0, "app…"), ("table", "Table", 0, "Tasks")], "airtable.com/create/tokens, scope data.records:read. Asked four times a day: the free plan counts questions.",
      check=airtable_check, read=airtable_read, every=21600),
    S("monday", "monday.com", "WORK", "Your boards, last used first", [KEY("", "API token")], "Your picture, Developers, API token.", check=monday_check, read=monday_read, every=3600),
    S("gitea", "Gitea / Forgejo", "WORK", "Notifications", [URL_("https://git.example.org"), T], "Settings, Applications, Generate token, read:notification and read:user.",
      **rest(None, hdr("Authorization", "token "), ("/api/v1/user", "login"), "/api/v1/notifications?limit=30", "", lambda x, c: item(x["id"], dig(x, "subject.type", "note"), dig(x, "subject.title"), dig(x, "repository.full_name"), x.get("updated_at"), dig(x, "subject.html_url", "")), n_("unread", 30))),
    S("sentry", "Sentry", "WORK", "Errors that are not solved", [SITE("your-organization"), KEY("sntryu_…", "Auth token")], "Settings, Auth tokens, scopes event:read and org:read.",
      **rest("https://sentry.io/api/0", tok, (lambda c: f"/organizations/{quote(c['site'])}/", "name"), lambda c: f"/organizations/{quote(c['site'])}/issues/?query=is:unresolved&limit=25", "", lambda x, c: item(x["id"], x.get("level", "error"), x.get("title"), dig(x, "project.name"), x.get("lastSeen"), x.get("permalink"), x.get("level") in ("fatal", "error")), n_("open errors", 25))),
    S("pagerduty", "PagerDuty", "WORK", "Open incidents", [KEY("", "API key (read-only)")], "Integrations, API access keys, read-only.",
      **rest("https://api.pagerduty.com", lambda c: {"Authorization": "Token token=" + c["token"], "Accept": "application/vnd.pagerduty+json;version=2"}, ("/incidents?limit=1", lambda r, c: "read-only" if "incidents" in r else None), "/incidents?statuses[]=triggered&statuses[]=acknowledged&limit=30", "incidents", lambda x, c: item(x["id"], x.get("status"), x.get("title"), dig(x, "service.summary"), x.get("created_at"), x.get("html_url"), x.get("status") == "triggered"), n_("open incidents", 30))),
    S("calcom", "Cal.com", "WORK", "Your next bookings", [KEY("cal_…")], "Cal.com, Settings, API keys.",
      **rest("https://api.cal.com/v2", lambda c: {**tok(c), "cal-api-version": "2024-08-13"}, ("/me", "data.username"), "/bookings?status=upcoming&take=30", "data", lambda x, c: item(x.get("uid"), "booked", x.get("title"), dig(x, "attendees.0.name", ""), x.get("start"), "", False), n_("coming up"))),
    S("calendly", "Calendly", "WORK", "Your next bookings", [KEY("", "Personal access token")], "Calendly, Integrations, API & webhooks.", check=calendly_check, read=calendly_read),
    S("hubspot", "HubSpot", "WORK", "Your newest deals", [KEY("pat-…", "Private app token")], "Settings, Integrations, Private apps, scope crm.objects.deals.read.",
      **rest("https://api.hubapi.com", tok, ("/crm/v3/objects/deals/search", lambda r, c: "deals" if "results" in r else None), "/crm/v3/objects/deals/search", "results", lambda x, c: item(x["id"], dig(x, "properties.dealstage", "deal"), dig(x, "properties.dealname"), dig(x, "properties.amount", ""), x.get("createdAt") or x.get("updatedAt"), "", False), total("deals", "total"),
             body=lambda c, p: {"sorts": [{"propertyName": "createdate", "direction": "DESCENDING"}], "properties": ["dealname", "amount", "dealstage"], "limit": 30})),
    S("toggl", "Toggl Track", "WORK", "What your time went into", [KEY("", "API token")], "track.toggl.com/profile, at the bottom.",
      **rest("https://api.track.toggl.com/api/v9", lambda c: basic(c["token"], "api_token"), ("/me", "fullname"), "/me/time_entries", "", lambda x, c: item(x["id"], "running" if (x.get("duration") or 0) < 0 else f"{(x.get('duration') or 0) // 60} min", x.get("description") or "(no text)", "", x.get("start"), "", False), lambda r, f, c: {"running now": next((x.get("description") or "yes" for x in f if (x.get("duration") or 0) < 0), "nothing"), "hours today": round(sum(max(0, x.get("duration") or 0) for x in f if x.get("start") and datetime.fromtimestamp(_ts(x["start"]) or 0).strftime("%Y-%m-%d") == day()) / 3600, 1)})),
    S("clockify", "Clockify", "WORK", "What your time went into", [KEY()], "Preferences, Advanced, API key.", check=clockify_check, read=clockify_read),
    S("zendesk", "Zendesk", "WORK", "Tickets assigned to you", [SITE("yourcompany"), ("user", "Mail address", 0, ""), KEY("", "API token")], "Admin centre, Apps and integrations, API.",
      **at_site("zendesk.com", ZEN, ("/api/v2/users/me.json", zendesk_me), lambda c: f"/api/v2/users/{c.get('me')}/tickets/assigned.json?sort_by=updated_at&sort_order=desc", "tickets", lambda x, c: item(x["id"], x.get("status"), x.get("subject"), "", x.get("updated_at"), f"{sub('zendesk.com')(c)}/agent/tickets/{x['id']}", x.get("status") in ("new", "open")), lambda r, f, c: {"open tickets": sum(x.get("status") in ("new", "open") for x in f)})),
    S("freshdesk", "Freshdesk", "WORK", "New tickets and yours", [SITE("yourcompany"), KEY()], "Profile settings, your API key.",
      **at_site("freshdesk.com", lambda c: basic(c["token"], "X"), ("/api/v2/agents/me", lambda r, c: dig(r, "contact.name")), "/api/v2/tickets?filter=new_and_my_open", "", lambda x, c: item(x["id"], "ticket", x.get("subject"), "", x.get("updated_at"), f"{sub('freshdesk.com')(c)}/a/tickets/{x['id']}"), n_("open tickets", 30))),
    S("woocommerce", "WooCommerce", "WORK", "Your newest orders", [("url", "Address of your shop", 0, "https://shop.example.org"), ("user", "Consumer key", 1, "ck_…"), ("password", "Consumer secret", 1, "cs_…")], "WooCommerce, Settings, Advanced, REST API, read.",
      **rest(None, lambda c: basic(c["user"], c["password"]), None, "/wp-json/wc/v3/orders?per_page=20", "", lambda x, c: item(x["id"], x.get("status"), f"Order {x.get('number')}", f"{x.get('total')} {x.get('currency')}", x.get("date_created_gmt") and x["date_created_gmt"] + "Z", "", x.get("status") == "processing"), lambda r, f, c: {"to send": sum(x.get("status") == "processing" for x in f)})),
    S("stripe", "Stripe", "WORK", "Your balance, read-only", [KEY("rk_…", "Restricted key")], "Developers, API keys, Create restricted key, Balance: read. BUCS refuses full keys.", check=stripe_check, read=stripe_read),
    S("wordpress", "WordPress", "WORK", "Comments that wait for you", [("url", "Address of your site", 0, "https://example.org"), USER, ("password", "Application password", 1, "")], "Users, Profile, Application passwords.",
      **rest(None, lambda c: basic(c["user"], c["password"]), ("/wp-json/wp/v2/users/me", "name"), "/wp-json/wp/v2/comments?status=hold&per_page=30", "", lambda x, c: item(x["id"], "comment", re.sub(r"<[^>]+>", " ", dig(x, "content.rendered", "")), x.get("author_name"), x.get("date_gmt") and x["date_gmt"] + "Z", x.get("link")), n_("waiting comments", 30))),
    S("openproject", "OpenProject", "WORK", "Work packages assigned to you", [URL_("https://projects.example.org"), KEY()], "My account, Access tokens, API.",
      **rest(None, lambda c: basic("apikey", c["token"]), ("/api/v3/users/me", "name"), "/api/v3/work_packages?filters=" + quote('[{"assignee":{"operator":"=","values":["me"]}},{"status":{"operator":"o","values":[]}}]') + "&pageSize=30", "_embedded.elements", lambda x, c: item(x["id"], dig(x, "_links.status.title", "task"), x.get("subject"), dig(x, "_links.project.title"), x.get("updatedAt"), f"{base(c)}/work_packages/{x['id']}", bool(x.get("dueDate"))), total("open tasks", "total"))),
    S("redmine", "Redmine", "WORK", "Issues assigned to you", [URL_("https://redmine.example.org"), KEY()], "My account, API access key.",
      **rest(None, hdr("X-Redmine-API-Key"), ("/users/current.json", "user.login"), "/issues.json?assigned_to_id=me&limit=30&sort=updated_on:desc", "issues", lambda x, c: item(x["id"], dig(x, "status.name", "issue"), x.get("subject"), dig(x, "project.name"), x.get("updated_on"), f"{base(c)}/issues/{x['id']}", False), total("open issues", "total_count"))),
    S("youtrack", "YouTrack", "WORK", "Issues for you", [("url", "Address", 0, "https://you.youtrack.cloud"), KEY("perm-…", "Permanent token")], "Profile, Account security, New token.",
      **rest(None, tok, ("/api/users/me?fields=login,fullName", "fullName"), "/api/issues?query=" + quote("for: me #Unresolved sort by: updated") + "&fields=id,idReadable,summary,updated&$top=30", "", lambda x, c: item(x["id"], "issue", x.get("summary"), x.get("idReadable"), x.get("updated"), f"{base(c)}/issue/{x.get('idReadable')}", False), n_("open issues", 30))),
    S("azuredevops", "Azure DevOps", "WORK", "Your projects", [SITE("your-organization"), KEY("", "Personal access token")], "User settings, Personal access tokens, Project: read.",
      check=azure_check, **rest("https://dev.azure.com", lambda c: basic("", c["token"]), None, lambda c: f"/{quote(c['site'])}/_apis/projects?api-version=7.1", "value", lambda x, c: item(x["id"], "project", x.get("name"), "", x.get("lastUpdateTime"), "", False), n_("projects"))),

    # ── notes and reading ──
    S("obsidian", "Obsidian", "READING", "Adds a line to today's note", [KEY(), ("url", "Address (empty: http://127.0.0.1:27123)", 0, "http://127.0.0.1:27123")], "Community plugin “Local REST API”; switch on its non-encrypted server on this PC.", check=obsidian_check, send=obsidian_send, adds=True),
    S("joplin", "Joplin", "READING", "Your newest notes; adds new ones", [KEY("", "Web clipper token"), ("url", "Address (empty: http://127.0.0.1:41184)", 0, "http://127.0.0.1:41184")], "Tools, Options, Web clipper, Enable.", check=joplin_check, read=joplin_read, send=joplin_send, adds=True),
    S("memos", "Memos", "READING", "Your newest memos; adds new ones", [URL_("http://192.168.1.10:5230"), T], "Settings, Access tokens.",
      check=memos_check, **rest(None, tok, None, "/api/v1/memos?pageSize=20", "memos", lambda x, c: item(x.get("name"), "memo", x.get("content") or x.get("snippet"), "", x.get("createTime"), "", False)), send=post(lambda c: base(c) + "/api/v1/memos", tok, lambda c, t, x, u: {"content": joined(t, x, u), "visibility": "PRIVATE"}), adds=True),
    S("readwise", "Readwise Reader", "READING", "What waits to be read", [T], "readwise.io/access_token.", check=readwise_check, read=readwise_read),
    S("zotero", "Zotero", "READING", "Your newest sources", [KEY()], "zotero.org/settings/keys, read-only.", check=zotero_check, read=zotero_read),
    S("bookstack", "BookStack", "READING", "Pages that changed", [URL_("https://wiki.example.org"), ("user", "Token ID", 0, ""), KEY("", "Token secret")], "My account, Access & security, API tokens.",
      **rest(None, lambda c: {"Authorization": f"Token {c['user']}:{c['token']}"}, None, "/api/pages?sort=-updated_at&count=20", "data", lambda x, c: item(x["id"], "page", x.get("name"), "", x.get("updated_at"), "", False), total("pages", "total"))),
    S("outline", "Outline", "READING", "Documents that changed", [("url", "Address", 0, "https://app.getoutline.com"), KEY("ol_api_…")], "Settings, API & apps.",
      **rest(None, tok, ("/api/auth.info", "data.user.name"), "/api/documents.list", "data", lambda x, c: item(x["id"], "document", x.get("title"), dig(x, "updatedBy.name", ""), x.get("updatedAt"), base(c) + str(x.get("url") or ""), False), body=lambda c, p: {"limit": 20, "sort": "updatedAt", "direction": "DESC"} if "list" in p else {})),
    S("linkding", "linkding", "READING", "Your newest bookmarks", [URL_("http://192.168.1.10:9090"), T], "Settings, Integrations, REST API.",
      **rest(None, hdr("Authorization", "Token "), None, "/api/bookmarks/?limit=20", "results", lambda x, c: item(x["id"], "saved", x.get("title") or x.get("website_title") or x.get("url"), "", x.get("date_added"), x.get("url"), False), total("bookmarks", "count"))),
    S("karakeep", "Karakeep (Hoarder)", "READING", "Your newest bookmarks", [URL_("http://192.168.1.10:3000"), KEY()], "User settings, API keys.",
      **rest(None, tok, ("/api/v1/users/me", "name"), "/api/v1/bookmarks?limit=20", "bookmarks", lambda x, c: item(x["id"], "saved", x.get("title") or dig(x, "content.title") or dig(x, "content.url"), "", x.get("createdAt"), dig(x, "content.url", ""), False))),

    # ── home and media ──
    S("emby", "Emby", "HOME & MEDIA", "What is playing, and where", [URL_("http://192.168.1.10:8096"), KEY()], "Settings, Advanced, API keys.",
      **rest(None, hdr("X-Emby-Token"), ("/System/Info", "ServerName"), "/Sessions", "", lambda x, c: item(x["Id"], "playing", dig(x, "NowPlayingItem.Name"), x.get("DeviceName"), time.time(), "", False) if x.get("NowPlayingItem") else None, lambda r, f, c: {"playing now": sum(bool(x.get("NowPlayingItem")) for x in f), "devices": len(f)})),
    S("kodi", "Kodi", "HOME & MEDIA", "What is playing; shows your messages on the TV", [("url", "Address of Kodi", 0, "http://192.168.1.20:8080"), ("user", "User name, if it needs one", 0, "kodi"), ("password", "Password, if it needs one", 1, "")], "Settings, Services, Control: allow remote control via HTTP.", check=kodi_check, read=kodi_read, send=kodi_send),
    S("navidrome", "Navidrome / Subsonic", "HOME & MEDIA", "Which music is playing", [URL_("http://192.168.1.10:4533"), USER, PW], "The login of its web page.", check=subsonic_check, read=subsonic_read),
    S("audiobookshelf", "Audiobookshelf", "HOME & MEDIA", "What you are listening to", [URL_("http://192.168.1.10:13378"), KEY()], "Settings, API keys.",
      **rest(None, tok, ("/api/me", "username"), "/api/me/items-in-progress?limit=15", "libraryItems", lambda x, c: item(x["id"], "started", dig(x, "media.metadata.title"), dig(x, "media.metadata.authorName", ""), x.get("progressLastUpdate"), "", False), n_("started"))),
    S("tautulli", "Tautulli", "HOME & MEDIA", "Who watches what on Plex", [URL_("http://192.168.1.10:8181"), KEY()], "Settings, Web interface, API key.",
      **rest(None, lambda c: {}, None, lambda c: f"/api/v2?cmd=get_activity&apikey={quote(c['token'])}", "response.data.sessions", lambda x, c: item(x.get("session_key"), x.get("state", "playing"), x.get("full_title"), x.get("friendly_name"), time.time(), "", False), n_("watching now"))),
    S("trakt", "Trakt", "HOME & MEDIA", "What you watched", [USER, KEY("", "Client ID of your app")], "trakt.tv/oauth/applications; your profile must be public.", read=trakt_read),
    S("grocy", "Grocy", "HOME & MEDIA", "Food past its date or to use soon", [URL_("http://192.168.1.10:9283"), KEY()], "Settings, Manage API keys.",
      **{**rest(None, hdr("GROCY-API-KEY"), ("/api/system/info", "grocy_version.Version")), "read": grocy_read}),
    S("mealie", "Mealie", "HOME & MEDIA", "What is planned to eat today", [URL_("http://192.168.1.10:9925"), KEY("", "API token")], "Your profile, API tokens.",
      **rest(None, tok, ("/api/users/self", "fullName"), "/api/households/mealplans/today", "", lambda x, c: item(x["id"], x.get("entryType", "meal"), dig(x, "recipe.name") or x.get("title"), "", None, "", False), n_("meals today"))),
    S("moonraker", "Klipper / Moonraker", "HOME & MEDIA", "Progress of the print", [("url", "Address of your printer", 0, "http://mainsail.local:7125"), ("token", "API key, if it needs one", 1, "")], "Works with Mainsail and Fluidd.", read=moonraker_read),
    S("traccar", "Traccar", "HOME & MEDIA", "Which of your trackers are online", [URL_("http://192.168.1.10:8082"), T], "Settings, Account, Token.",
      **rest(None, tok, None, "/api/devices", "", lambda x, c: item(x["id"], x.get("status", "tracker"), x.get("name"), "", x.get("lastUpdate"), "", False), lambda r, f, c: {"trackers": len(f), "online": sum(x.get("status") == "online" for x in f)})),
    S("tibber", "Tibber", "HOME & MEDIA", "The price of power right now", [T], "developer.tibber.com, Access token.", check=tibber_check, read=tibber_read),

    # ── servers and cloud ──
    S("portainer", "Portainer", "SERVERS", "Your containers", [("url", "Address", 0, "https://portainer.example.org"), KEY("ptr_…")], "My account, Access tokens.",
      **rest(None, hdr("X-API-Key"), ("/api/users/me", "Username"), "/api/endpoints", "", lambda x, c: item(x["Id"], "host", x.get("Name"), "", None, "", x.get("Status") == 2), lambda r, f, c: {"hosts": len(f), "running": sum(dig(x, "Snapshots.0.RunningContainerCount", 0) for x in f), "stopped": sum(dig(x, "Snapshots.0.StoppedContainerCount", 0) for x in f)})),
    S("proxmox", "Proxmox VE", "SERVERS", "Your virtual machines", [("url", "Address", 0, "https://pve.example.org:8006"), ("user", "Token ID", 0, "you@pam!bucs"), KEY("", "Token secret")], "Datacenter, Permissions, API tokens, role PVEAuditor. It needs a real certificate.",
      **rest(None, lambda c: {"Authorization": f"PVEAPIToken={c['user']}={c['token']}"}, ("/api2/json/version", "data.version"), "/api2/json/cluster/resources", "data", lambda x, c: item(x["id"], x.get("status", ""), x.get("name"), x.get("node"), None, "", False) if x.get("type") in ("qemu", "lxc") else None, lambda r, f, c: {"machines": sum(x.get("type") in ("qemu", "lxc") for x in f), "running": sum(x.get("type") in ("qemu", "lxc") and x.get("status") == "running" for x in f)}, most=60)),
    S("netdata", "Netdata", "SERVERS", "Alarms of a server", [("url", "Address", 0, "http://192.168.1.10:19999")], "The address of its dashboard.",
      **rest(None, lambda c: {}, None, "/api/v1/alarms", None, None, lambda r, f, c: {"server": r.get("hostname"), "alarms": len(r.get("alarms") or {}), "critical": sum(x.get("status") == "CRITICAL" for x in (r.get("alarms") or {}).values())})),
    S("prometheus", "Prometheus", "SERVERS", "Alerts that are firing", [("url", "Address", 0, "http://192.168.1.10:9090"), ("token", "Token, if it needs one", 1, "")], "The address of its web page.",
      **rest(None, lambda c: tok(c) if c.get("token") else {}, None, "/api/v1/alerts", "data.alerts", lambda x, c: item(str(x.get("labels")), "alert", dig(x, "labels.alertname"), dig(x, "labels.instance", ""), x.get("activeAt")) if x.get("state") == "firing" else None, lambda r, f, c: {"firing": sum(x.get("state") == "firing" for x in f)})),
    S("zabbix", "Zabbix", "SERVERS", "Problems that are open", [("url", "Address", 0, "https://zabbix.example.org"), KEY("", "API token")], "Users, API tokens.", check=zabbix_check, read=zabbix_read),
    S("gatus", "Gatus", "SERVERS", "Which of your services are down", [("url", "Address", 0, "https://status.example.org")], "The address of its page.",
      **rest(None, lambda c: {}, None, "/api/v1/endpoints/statuses", "", lambda x, c: item("down:" + str(x.get("key")), "DOWN", f"{x.get('name')} does not answer", x.get("group"), dig(x, "results.-1.timestamp")) if not dig(x, "results.-1.success", True) else None, lambda r, f, c: {"watched": len(f), "down": sum(not dig(x, "results.-1.success", True) for x in f)}, most=200)),
    S("uptimerobot", "UptimeRobot", "SERVERS", "Which of your sites are down", [KEY("ur…", "Read-only API key")], "Integrations & API, read-only key.", read=uptimerobot_read),
    S("betterstack", "Better Stack", "SERVERS", "Which of your sites are down", [KEY("", "Uptime API token")], "Better Stack, API tokens, Uptime.",
      **rest("https://uptime.betterstack.com/api/v2", tok, ("/monitors", lambda r, c: "your monitors" if "data" in r else None), "/monitors?per_page=250", "data", lambda x, c: item("down:" + str(x["id"]), "DOWN", f"{dig(x, 'attributes.pronounceable_name')} does not answer", "", time.time(), dig(x, "attributes.url", "")) if dig(x, "attributes.status") == "down" else None, lambda r, f, c: {"watched": dig(r, "pagination.total", len(f)), "down": sum(dig(x, "attributes.status") == "down" for x in f)}, most=250)),
    S("syncthing", "Syncthing", "SERVERS", "Whether your folders are in step", [("url", "Address", 0, "http://127.0.0.1:8384"), KEY()], "Actions, Settings, API key.",
      **rest(None, hdr("X-API-Key"), None, "/rest/db/completion", None, None, lambda r, f, c: {"in step %": round(r.get("completion") or 0, 1), "files missing": r.get("needItems")})),
    S("speedtest", "Speedtest Tracker", "SERVERS", "How fast your line was", [("url", "Address", 0, "http://192.168.1.10:8088"), KEY("", "API token")], "Your profile, API tokens, results:read.",
      **rest(None, tok, None, "/api/v1/results/latest", None, None, lambda r, f, c: {"down Mbit/s": round((dig(r, "data.download_bits") or 0) / 1e6, 1), "up Mbit/s": round((dig(r, "data.upload_bits") or 0) / 1e6, 1), "ping ms": dig(r, "data.ping")})),
    S("traefik", "Traefik", "SERVERS", "Routes with errors", [("url", "Address", 0, "http://192.168.1.10:8080")], "Its dashboard's address.",
      **rest(None, lambda c: {}, None, "/api/overview", None, None, lambda r, f, c: {"routes": dig(r, "http.routers.total"), "warnings": dig(r, "http.routers.warnings"), "errors": dig(r, "http.routers.errors")})),
    S("tailnet", "Tailscale", "SERVERS", "Which of your devices are in the network", [KEY("tskey-api-…", "API access token")], "login.tailscale.com/admin/settings/keys.",
      **rest("https://api.tailscale.com/api/v2", tok, None, "/tailnet/-/devices", "devices", lambda x, c: item(x.get("id"), "device", x.get("hostname"), x.get("os"), x.get("lastSeen"), "", False), lambda r, f, c: {"devices": len(f), "can be updated": sum(bool(x.get("updateAvailable")) for x in f)})),
    S("vercel", "Vercel", "SERVERS", "Your last deployments", [T], "vercel.com/account/tokens.",
      **rest("https://api.vercel.com", tok, ("/v2/user", "user.username"), "/v6/deployments?limit=20", "deployments", lambda x, c: item(x["uid"], str(x.get("state") or x.get("readyState") or "").lower(), x.get("name"), "", x.get("created"), "https://" + str(x.get("url")), x.get("state") == "ERROR"), lambda r, f, c: {"failed": sum(x.get("state") == "ERROR" for x in f)})),
    S("cloudflare", "Cloudflare", "SERVERS", "Your domains", [KEY("", "API token")], "Profile, API tokens, Zone: read.",
      **rest("https://api.cloudflare.com/client/v4", tok, ("/user/tokens/verify", "result.status"), "/zones?per_page=30", "result", lambda x, c: item(x["id"], x.get("status"), x.get("name"), dig(x, "plan.name", ""), x.get("modified_on"), "", x.get("status") != "active"), total("domains", "result_info.total_count"))),
    S("digitalocean", "DigitalOcean", "SERVERS", "Your droplets", [T], "API, Generate new token, read.",
      **rest("https://api.digitalocean.com/v2", tok, ("/account", "account.email"), "/droplets?per_page=50", "droplets", lambda x, c: item(x["id"], x.get("status"), x.get("name"), dig(x, "region.slug"), x.get("created_at"), "", False), lambda r, f, c: {"servers": len(f), "running": sum(x.get("status") == "active" for x in f)})),
    S("hetzner", "Hetzner Cloud", "SERVERS", "Your servers", [KEY("", "API token")], "Your project, Security, API tokens, read.",
      **rest("https://api.hetzner.cloud/v1", tok, ("/servers?per_page=1", lambda r, c: "your project" if "servers" in r else None), "/servers?per_page=50", "servers", lambda x, c: item(x["id"], x.get("status"), x.get("name"), dig(x, "server_type.name"), x.get("created"), "", False), lambda r, f, c: {"servers": len(f), "running": sum(x.get("status") == "running" for x in f)})),

    # ── projects, open to everyone, no key ──
    S("ghrepo", "A GitHub project", "PROJECTS", "Stars, forks, open issues with pull requests, no key", [REPO("Owner/repository", "ollama/ollama")], "Any public repository.", read=repo_read, many=True),
    S("npm", "An npm package", "PROJECTS", "Downloads in a week, no key", [REPO("Package", "react")], "The name on npmjs.com.", read=npm_read, many=True),
    S("pypi", "A PyPI package", "PROJECTS", "Newest version, no key", [REPO("Package", "fastapi")], "The name on pypi.org.", read=pypi_read, many=True),
    S("dockerhub", "A Docker image", "PROJECTS", "Pulls and stars, no key", [REPO("Owner/image", "library/nginx")], "The name on hub.docker.com.", read=dockerhub_read, many=True),
    S("huggingface", "Hugging Face", "PROJECTS", "Models and spaces of an account, no key", [("user", "User or organisation", 0, "google")], "The name on huggingface.co.",
      **rest("https://huggingface.co/api", lambda c: {}, None, lambda c: f"/models?author={quote(c['user'])}&sort=lastModified&direction=-1&limit=20", "", lambda x, c: item(x["id"], x.get("pipeline_tag") or "model", x["id"], f"{x.get('downloads', 0):,} downloads", x.get("lastModified"), "https://huggingface.co/" + x["id"], False), n_("newest models"))),

    # ── games, sport, money ──
    S("lichess", "Lichess", "GAMES & HEALTH", "Your ratings, no key", [USER], "Your name on lichess.org.",
      **rest("https://lichess.org/api", lambda c: {}, (lambda c: f"/user/{quote(c['user'])}", "username"), lambda c: f"/user/{quote(c['user'])}", None, None, lambda r, f, c: {k: dig(r, f"perfs.{k}.rating") for k in ("rapid", "blitz", "bullet", "puzzle")})),
    S("chesscom", "Chess.com", "GAMES & HEALTH", "Your ratings, no key", [USER], "Your name on chess.com.", read=chess_read),
    S("steam", "Steam", "GAMES & HEALTH", "What you played", [("user", "SteamID (17 digits)", 0, "7656…"), KEY()], "steamcommunity.com/dev/apikey; your game details must be public.", check=steam_check, read=steam_read),
    S("codeforces", "Codeforces", "GAMES & HEALTH", "Your rating, no key", [USER], "Your handle.",
      **rest("https://codeforces.com/api", lambda c: {}, None, lambda c: f"/user.info?handles={quote(c['user'])}", None, None, lambda r, f, c: {"rating": dig(r, "result.0.rating"), "rank": dig(r, "result.0.rank"), "best": dig(r, "result.0.maxRating")})),
    S("intervals", "Intervals.icu", "GAMES & HEALTH", "Your training", [KEY()], "intervals.icu, Settings, Developer.",
      **rest("https://intervals.icu/api/v1", lambda c: basic("API_KEY", c["token"]), ("/athlete/0", "name"), lambda c: f"/athlete/0/activities?oldest={day(-30)}&newest={day()}", "", lambda x, c: item(x["id"], x.get("type", "activity"), x.get("name"), f"{(x.get('moving_time') or 0) // 60} min", None, "", False), lambda r, f, c: {"trainings in 30 days": len(f), "hours": round(sum(x.get("moving_time") or 0 for x in f) / 3600, 1)})),
    S("hevy", "Hevy", "GAMES & HEALTH", "Your workouts", [KEY()], "hevy.com/settings, Developer (Hevy Pro).",
      **rest("https://api.hevyapp.com/v1", hdr("api-key"), ("/workouts/count", lambda r, c: f"{r['workout_count']} workouts" if "workout_count" in r else None), "/workouts?page=1&pageSize=10", "workouts", lambda x, c: item(x["id"], "workout", x.get("title"), "", x.get("start_time"), "", False))),
    S("habitica", "Habitica", "GAMES & HEALTH", "Your to-dos and level; adds new ones", [("user", "User ID", 0, ""), KEY("", "API token")], "Settings, Site data.",
      **rest("https://habitica.com/api/v3", lambda c: {"x-api-user": c["user"], "x-api-key": c["token"], "x-client": "bucs-connections"}, ("/user?userFields=profile.name", "data.profile.name"), "/tasks/user?type=todos", "data", lambda x, c: item(x["id"], "to-do", x.get("text"), "", x.get("createdAt"), "", False), n_("to-dos")),
      send=post(lambda c: "https://habitica.com/api/v3/tasks/user", lambda c: {"x-api-user": c["user"], "x-api-key": c["token"], "x-client": "bucs-connections"}, lambda c, t, x, u: {"text": (x or t)[:200], "type": "todo"}), adds=True),
    S("firefly", "Firefly III", "MONEY", "Your last bookings, on your own server", [URL_("https://money.example.org"), T], "Options, Profile, OAuth, Personal access token.",
      **rest(None, lambda c: {**tok(c), "Accept": "application/json"}, ("/api/v1/about/user", "data.attributes.email"), lambda c: f"/api/v1/transactions?limit=20&start={day(-30)}&end={day()}", "data", lambda x, c: item(x["id"], dig(x, "attributes.transactions.0.type", "booking"), dig(x, "attributes.transactions.0.description"), f"{float(dig(x, 'attributes.transactions.0.amount') or 0):.2f} {dig(x, 'attributes.transactions.0.currency_code', '')}", dig(x, "attributes.transactions.0.date"), "", False))),
    S("ynab", "YNAB", "MONEY", "Your accounts, read-only", [KEY("", "Personal access token")], "app.ynab.com/settings/developer.",
      **rest("https://api.ynab.com/v1", tok, ("/user", lambda r, c: "your budget" if dig(r, "data.user.id") else None), "/budgets/last-used/accounts", "data.accounts", lambda x, c: item(x["id"], x.get("type"), x.get("name"), f"{(x.get('balance') or 0) / 1000:,.2f}", None, "", False) if not x.get("closed") else None, lambda r, f, c: {"accounts": sum(not x.get("closed") for x in f)})),
    S("splitwise", "Splitwise", "MONEY", "Who owes whom", [KEY()], "secure.splitwise.com/apps, Register, API key.",
      **rest("https://secure.splitwise.com/api/v3.0", tok, ("/get_current_user", "user.first_name"), "/get_friends", "friends", lambda x, c: item(x["id"], "balance", x.get("first_name"), ", ".join(f"{b['amount']} {b['currency_code']}" for b in x.get("balance") or []), x.get("updated_at"), "", False) if x.get("balance") else None, lambda r, f, c: {"open with": sum(bool(x.get("balance")) for x in f)})),
]


async def _bark_check(q, c):
    c["url"] = c.get("url") or "https://api.day.app"
    if not re.fullmatch(r"\w{8,64}", c["token"]):
        raise Bad("the device key is the long word in the address that Bark shows")
    try:
        await q("GET", f"{base(c)}/register/{c['token']}")                          # /ping would say yes to any key
    except Bad as e:
        raise Bad("it does not know that device key") if "at that address" not in str(e) and "in time" not in str(e) else e from None
    return "your iPhone"


async def _apprise_check(q, c):
    if not re.fullmatch(r"[\w-]{1,128}", c["token"]):
        raise Bad("the configuration key consists of letters, digits, - and _")
    r = await q("GET", f"{base(c)}/json/urls/{quote(c['token'])}")
    if not r.get("urls"):
        raise Bad("nothing is saved under that key on your Apprise server")
    return f"{len(r['urls'])} receivers"


for _s in MORE:                                                                 # two that need their own question
    if _s["key"] in ("bark", "apprise"):
        _s["check"] = {"bark": _bark_check, "apprise": _apprise_check}[_s["key"]]
