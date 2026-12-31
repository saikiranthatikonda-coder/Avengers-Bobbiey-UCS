"""SECTIONS FOR THE APP (v10.5): every section of the dashboard as simple building blocks, which the phone app (android/) draws with its own means.

GET /api/mobile/sections          the groups, the sections, who leads each one, and what can be typed there
GET /api/mobile/section/<key>     one section now: {"title", "as_of", "ok", "blocks": [...], "actions": [[label, sentence]], "go": <place on the dashboard>}

Blocks: figures {k, v, pct?} · bars {k, v, of} · rows {title, sub, tag, tone, url} · map {lat, lon, title, tone} · text · ask {hint, say}
A block says what the dashboard's own reader found (dashboard_context.py). Nothing is made up here: a silent source stays an empty state with its reason.
Whoever asks gets what this phone may see anyway: other routes are read in the name of the same visitor, with the same rights."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import dashboard_context as dc

ARMY = {"jarvis": "Primary interface", "captain": "Schedules & briefings", "stark": "System automation", "hawkeye": "Vitals monitor", "widow": "Threat intelligence", "hulk": "Heavy computing",
        "thor": "Announcements", "vision": "Synthesizer", "doom": "Cyber defence", "bob": "Supreme orchestrator"}
# key: title, the agent that leads it, the reader, the place on the dashboard
GROUPS: list[tuple[str, dict[str, tuple[str, str, str | None, str]]]] = [
    ("COMMAND", {"core": ("Homosapien × Super Intelligence", "jarvis", "core", "core"), "roster": ("Agent Army", "jarvis", "missions", "roster"), "swarm": ("Mission Swarm", "bob", "swarm", "swarm"),
                 "hyperdrive": ("Hyperdrive", "stark", "hyperdrive", "hyperdrive"), "computeruse": ("Computer Use", "stark", "computeruse", "computeruse"), "missions": ("Mission Board", "bob", "missions", "missions"),
                 "shared": ("Shared Tasks", "bob", "shared", "shared"), "decisions": ("Decisions", "bob", "decisions", "decisions"), "skills": ("Skill Deck", "vision", "skills", "skills"), "forge": ("Routine Forge", "bob", "forge", "forge"),
                 "tripwires": ("Tripwires", "captain", "tripwires", "tripwires")}),
    ("MY DAY", {"agenda": ("Agenda", "captain", "agenda", "agenda"), "weather": ("Weather", "thor", "weather", "weather"), "brief": ("Daily Brief", "captain", None, "brief"), "dayfilm": ("Day Film", "vision", "dayfilm", "dayfilm"), "news": ("World Feed", "widow", "news", "news"),
                "horizon": ("Horizon", "captain", "horizon", "horizon"), "futures": ("82 Futures", "thor", "futures", "futures"), "travel": ("Trips & Flights", "captain", "trips", "travel"), "productivity": ("Productivity & Notes", "captain", "productivity", "productivity"),
                "phone": ("Phone Agent", "thor", "phone", "phone"), "connections": ("Connections Hub", "captain", "connections", "connections")}),
    ("THE WORLD", {"globalmap": ("Global Activity Map", "hawkeye", "globalmap", "globalmap"), "disaster": ("Disaster Alerts", "thor", "disaster", "disaster"), "radar": ("Surroundings Radar", "hawkeye", None, "radar"), "movement": ("Movement Patterns", "hawkeye", "movement", "movement"), "skywindow": ("Sky Window", "hawkeye", "skywindow", "skywindow"),
                   "osint": ("OSINT Theatre", "widow", "osint", "osint"), "openintel": ("Open Intelligence", "vision", "openintel", "openintel"), "india": ("India", "hawkeye", "regions", "india"), "telangana": ("Telangana", "hawkeye", "regions", "telangana"),
                   "tactical": ("Tactical Analysis", "widow", "tactical", "tactical"), "incidents": ("Watch Zones", "hawkeye", "incidents", "incidents"), "timemachine": ("Time Machine", "vision", "timeline", "timemachine")}),
    ("SECURITY", {"threats": ("Threats", "widow", "threats", "threats"), "sentinel": ("DOOM Sentinel", "doom", "sentinel", "sentinel"), "secagent": ("Cyber Analyst", "doom", "secagent", "secagent"), "privacy": ("Privacy Shield", "doom", "privacy", "privacy"),
                  "network": ("Network", "hawkeye", "network", "network"), "truth": ("Truth Engine", "vision", "truth", "truth")}),
    ("ARTIFICIAL INTELLIGENCE", {"intelligence": ("Extraordinary Intelligence", "vision", "intelligence", "intelligence"), "watch": ("Watchtower", "hawkeye", "watch", "watch"), "scout": ("Signal Scout", "widow", "scout", "scout"), "models": ("Model Library", "vision", "models", "models"), "brain": ("Active Brain", "jarvis", "brain", "brain"),
                                 "arena": ("Model Arena", "vision", "arena", "arena"), "frontier": ("AI Frontier", "vision", "frontier", "frontier"), "agentos": ("AI Core", "vision", "aicore", "agentos"), "mind": ("Agent Mind", "vision", "aicore", "mind"),
                                 "insights": ("Insights", "vision", "insights", "insights"), "evolution": ("Evolution", "stark", "evolution", "evolution")}),
    ("COMPUTERS & DEVICES", {"together": ("All Devices", "stark", "together", "together"), "system": ("System", "hulk", "system", "system"), "hardware": ("Hardware", "hulk", "hardware", "hardware"), "devices": ("Devices", "stark", "devices", "devices"), "things": ("Everyday Things", "stark", "things", "things"), "mesh": ("Device Mesh", "stark", "mesh", "mesh"), "smartgear": ("Smart Devices", "stark", "smartgear", "smartgear"),
                             "fleet": ("Fleet", "hulk", "fleet", "fleet"), "screens": ("Screen Link", "stark", None, "screens"), "audio": ("Audio Link", "thor", None, "audio"), "camera": ("Operator View", "hawkeye", None, "camera"),
                             "mobile": ("Mobile Command", "stark", "mobile", "mobile"), "selfheal": ("Self-Heal", "hulk", "selfheal", "selfheal"), "enterprise": ("Operators", "bob", "enterprise", "enterprise"), "licence": ("Licence", "bob", "licence", "licence")}),
]
BY = {k: v for _, d in GROUPS for k, v in d.items()}
# what can be typed there, and the sentence it becomes
ASK = {"futures": ("What do you want to do? Like: a run", "best time for {x}"), "intelligence": ("A condition, like: it stays dry tomorrow in Pune", "what are the odds {x}"), "things": ("Is the washing machine finished?", "{x}"), "smartgear": ("A device, like Oura ring", "can I connect my {x}?"), "tripwires": ("A plan with its time", "set a tripwire for {x}"), "skywindow": ("A planet, a star, or the ISS", "where is {x}?"), "together": ("Which device is low on battery?", "{x}"), "watch": ("A site or page, like example.com", "tell me when {x} changes"), "scout": ("Any topic", "scout {x} for the last month"), "news": ("News about …", "news about {x}"), "weather": ("Weather in …", "weather in {x}"),
       "swarm": ("One goal for all ten", "swarm: {x}"), "productivity": ("A new note", "take a note: {x}"), "globalmap": ("A place", "what is happening in {x}?"), "frontier": ("Ask about AI news", "what's new about {x} in AI?"),
       "core": ("Ask anything", "{x}"), "agenda": ("A question about your day", "{x}"), "threats": ("A question about security", "{x}")}
UNIT = [(r"_(?:pct|percent)$", "%"), (r"_c$", " °C"), (r"_kmh$", " km/h"), (r"_kbps$", " KB/s"), (r"_mbps$", " Mbit/s"), (r"_gb$", " GB"), (r"_mb$", " MB"), (r"_ms$", " ms"), (r"_km$", " km"), (r"_min(?:utes)?$", " min"), (r"_s(?:ec)?$", " s"), (r"_h(?:ours)?$", " h")]
WORDS = {"cpu": "CPU", "mem": "memory", "ai": "AI", "uv": "UV", "soc": "SOC", "ssid": "network", "pc": "PC", "id": "ID", "ip": "IP", "api": "API", "osint": "OSINT", "defcon": "DEFCON", "llm": "LLM", "gpu": "GPU", "url": "address", "bucs": "BUCS"}
SKIP = {"section", "title", "source", "as_of", "ok", "unavailable", "note", "hint", "id", "key", "lat", "lon", "local", "kind", "is_local", "vectors", "commander_linked"}
HEAD = ("title", "name", "insight", "label", "text", "headline", "city", "place", "goal", "topic", "task", "host", "region", "what", "agent", "day", "stage")
# what the readers' own names are called for a person
PLAIN = {"temp_c": "now", "feels_c": "feels like", "label": "place", "sky": "sky", "wind_kmh": "wind", "high_c": "highest", "low_c": "lowest", "location_source": "place found by", "live_agent": "speaks now", "floating_window_open": "small window open", "busy": "busy", "running_now": "running now",
         "items_total": "places shown", "kp": "Kp index", "kp_label": "magnetic field", "net_up_kbps": "sending", "net_down_kbps": "receiving", "delegations_total": "tasks given", "preemptions_total": "tasks moved up", "collabs_total": "done together", "proposals_total": "proposed", "executed_total": "carried out",
         "auto_executed_total": "carried out by itself", "history_count": "tasks so far", "speed_tier": "speed", "awaiting_approval": "waits for you", "waiting_for_confirmation": "waits for you", "military_airborne": "military aircraft now", "military_fetched": "read", "points_measured": "places measured", "weather_fetched": "weather read",
         "ollama_running": "Ollama runs", "answers_now": "answers now", "to_choose_from": "to choose from", "brain_mode": "mode", "cloud_locked": "cloud locked", "discovered_on_lan": "found in the network", "social_unread": "unread messages", "priority_unread": "important and unread", "checks_total": "checks", "restarts_24h": "restarts in 24 h",
         "perimeter_refusals_24h": "refused in 24 h", "refusals_last_hour": "refused last hour", "intrusion_bursts_24h": "attacks in 24 h", "injections_neutralised_24h": "injections stopped", "defcon_name": "means", "rx_mbps": "receiving", "tx_mbps": "sending", "booted": "running", "entries_total": "entries", "t": "temperature", "aqi": "air index", "soc": "security desk"}
BARE = {"detail", "recommendation", "source", "for", "date", "where", "description", "purpose", "when", "at", "label", "city", "sev_label", "type", "day", "stage", "category", "layer", "agent", "sub", "text", "role"}      # says itself what it is
BAD, WARN, GOOD = r"critical|down|failed|refused|error|emergency|offline|red|expired", r"(?:not|no longer|isn't)(?: yet| currently)? (?:connected|running|ready|online|active|installed|secure|normal|ok)|high|warn|medium|stopped|cancelled|elevated|moderate|degraded|stale|pending|watch|unknown", r"ok|online|good|secure|normal|active|fresh|running|ready|connected|resolved|low|info|installed"


def human(k: str) -> str:
    if k in PLAIN:
        return PLAIN[k]
    for p, _ in UNIT:
        k = re.sub(p, "", k)
    return " ".join(WORDS.get(w.lower(), w) for w in str(k).replace("_", " ").split())


def whence(s: str) -> str:
    """Where it comes from, without the names of routes and files: those are for developers."""
    s = re.sub(r"/api/[\w/.-]+|\b\w+\.py\b", "", s)
    s = re.sub(r"\((?:\s*[·,]\s*)+", "(", re.sub(r"(?:\s*[·,]\s*)+\)", ")", s))
    return re.sub(r"(?:\s·)+(?=\s·\s)", "", re.sub(r"\s*\(\s*\)", "", s)).strip(" ·,")[:120]


def when(v) -> str | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 1.4e9 < v < 4e9:
        return time.strftime("%H:%M" if abs(time.time() - v) < 72000 else "%d %b %H:%M", time.localtime(v))
    return None


def val(k: str, v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if when(v):
        return when(v)
    if isinstance(v, float):
        v = round(v, 1) if abs(v) < 1000 else round(v)
        v = int(v) if v == int(v) else v
    if isinstance(v, int) and abs(v) >= 10000:
        v = f"{v:,}"
    u = next((u for p, u in UNIT if re.search(p, k)), "")
    return f"{v}{u if u and not str(v).endswith(u.strip()) else ''}"


def pct(k: str, v) -> float | None:
    return round(float(v), 1) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100 and re.search(r"pct|percent|score|readiness|humidity|confidence|risk", k) else None


def tone(d: dict) -> str:
    s = " ".join(str(d.get(k) or "") for k in ("severity", "level", "status", "state", "grade", "sev_label")).lower()
    return next((t for t, p in (("bad", BAD), ("warn", WARN), ("good", GOOD)) if re.search(rf"\b(?:{p})\b", s)), "")


def row(d) -> dict | None:
    if not isinstance(d, dict):
        return {"title": str(d)[:240], "sub": "", "tag": "", "tone": "", "url": ""} if d not in (None, "") else None
    head = next((k for k in HEAD if d.get(k) not in (None, "", [], {})), None) or next((k for k, v in d.items() if isinstance(v, str) and v), None)
    if head is None:
        return None
    if d.get("sev_label") and isinstance(d.get("severity"), (int, float)):      # the word, not its number
        d = {**{k: v for k, v in d.items() if k != "sev_label"}, "severity": str(d["sev_label"]).lower()}
    tag = next((k for k in ("severity", "status", "state", "category", "layer", "at") if d.get(k) not in (None, "") and k != head), None)
    if d.get("day") and re.fullmatch(r"\d{4}-\d\d-\d\d", str(d.get("date") or "")):      # Monday is enough
        d = {k: v for k, v in d.items() if k != "date"}
    sub = [str(v).lower() if k == "sev_label" else str(v) if isinstance(v, str) and k in BARE else f"{human(k)} {val(k, v)}"
           for k, v in d.items() if k not in SKIP | {head, tag, "link", "source_url", "color", "icon"} | ({"title"} if head != "title" else set()) and isinstance(v, (str, int, float)) and v not in ("", None) and not str(v).startswith("http")]
    sub += [f"{human(k)}: {', '.join(v[:4])}" for k, v in d.items() if k not in SKIP and isinstance(v, list) and v and all(isinstance(x, str) for x in v)]
    url = next((str(d[k]) for k in ("url", "link", "source_url") if str(d.get(k) or "").startswith("https://")), "")
    return {"title": str(d[head])[:240], "sub": " · ".join(sub)[:320], "tag": val(tag, d[tag])[:24] if tag else "", "tone": tone(d), "url": url}


def _named(a: str, b: dict) -> dict:
    """{"hottest": {"name": "Khammam"}} says two things: which place, and what about it."""
    n = str(b.get("name") or "")
    return {**b, "name": f"{human(a)}: {n}"} if n and n.lower() != str(a).lower() else {**b, "name": human(a)}


def blocks(data: dict, title: str = "", depth: int = 0) -> list[dict]:
    """Any reader's answer → building blocks. Figures first, then bars, then lists, then sentences."""
    figs, out, words = [], [], []
    for k, v in data.items():
        if k in SKIP and not (k == "note" and isinstance(v, str)) or v is None or v == "":
            continue
        name = human(k)
        if isinstance(v, str) and len(v) > 44:
            words.append({"t": "text", "title": "" if k in ("summary", "note", "doing") else name, "text": v[:900]})
        elif isinstance(v, (str, int, float, bool)):
            figs.append({"k": name, "v": val(k, v), **({"pct": pct(k, v)} if pct(k, v) is not None else {})})
        elif isinstance(v, list):
            rows = [r for r in map(row, v[:40]) if r]
            out.append({"t": "rows", "title": name, "items": rows, "n": len(v)})
        elif isinstance(v, dict) and v:
            nums = [x for x in v.values() if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if len(v) >= 3 and len(nums) == len(v) and not any(when(x) for x in nums):
                top = max(max(map(abs, nums)), 1e-9)
                out.append({"t": "bars", "title": name, "items": [{"k": human(a), "v": val(a, b), "of": round(abs(b) / top, 3)} for a, b in sorted(v.items(), key=lambda x: -abs(x[1]))[:16]]})
            elif depth < 3:
                if v and all(isinstance(x, dict) for x in v.values()) and len(v) > 2:
                    out.append({"t": "rows", "title": name, "items": [r for r in (row(_named(a, b)) for a, b in list(v.items())[:40]) if r], "n": len(v)})
                else:
                    out += [{**b, "title": " · ".join(x for x in (name, b.get("title")) if x)} for b in blocks(v, name, depth + 1)]
    full = [b for b in out if b["t"] != "rows" or b["items"]]
    empty = [b["title"] for b in out if b["t"] == "rows" and not b["items"]]
    return ([{"t": "figures", "title": "", "items": figs}] if figs else []) + words + full + ([{"t": "text", "title": "", "text": "Nothing right now: " + ", ".join(empty[:8]) + "."}] if empty and depth == 0 else [])


def points(items, most=400) -> dict:
    p = [{"lat": round(float(i["lat"]), 3), "lon": round(float(i["lon"]), 3), "title": str(i.get("title") or i.get("label") or i.get("city") or "")[:120], "sub": str(i.get("detail") or i.get("source") or "")[:200],
          "tone": {5: "bad", 4: "bad", 3: "warn"}.get(i.get("severity"), "") or tone(i), "layer": str(i.get("layer") or i.get("type") or i.get("kind") or "")[:20]} for i in items if isinstance(i, dict) and isinstance(i.get("lat"), (int, float)) and isinstance(i.get("lon"), (int, float))]
    return {"t": "map", "title": "", "items": p[:most]}


_MORE: dict[str, list] = {}


def more() -> dict[str, list]:
    """The buttons of every section. One source for page and app: the table in static/sectiontools.js."""
    if not _MORE:
        js = (Path(__file__).resolve().parent / "static" / "sectiontools.js").read_text(encoding="utf-8")
        for k, v in re.findall(r"(\w+): (\[\[.*?\]\])(?=, \w+: \[|,?\s*\n|\s*\})", js[js.index("const MORE"):js.index("const at =")]):
            _MORE[k] = json.loads(v)
    return _MORE


async def _same(request, path: str):
    """Another route of BUCS, asked in the name of the same visitor: no more rights than they have."""
    import httpx
    who = (request.client.host, request.client.port) if request.client else ("0.0.0.0", 0)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app, client=who), base_url=f"{request.url.scheme}://{request.headers.get('host', '127.0.0.1')}", timeout=12) as c:
        r = await c.get(path, headers={k: v for k, v in request.headers.items() if k in ("cookie", "authorization")})
    try:
        d = r.json()
    except ValueError:
        d = {}
    if r.status_code != 200 or not isinstance(d, dict):
        raise RuntimeError(str((d.get("error") if isinstance(d, dict) else "") or f"HTTP {r.status_code}"))      # section() says why; silence is never "nothing there"
    return d


async def _brief(q):
    b = (await q("/api/brief")).get("latest")
    if not b:
        return [{"t": "text", "title": "", "text": "No brief yet today. Press READ IT, and BUCS makes one."}]
    made = b.get("ts")
    out = [{"t": "text", "title": "", "text": f"{str(b.get('kind') or 'brief').capitalize()} of {time.strftime('%A, %H:%M', time.localtime(made))}."}] if when(made) else []
    out += [{"t": "text", "title": s.get("title", ""), "text": "\n".join(str(x.get("text", x) if isinstance(x, dict) else x) for x in (s.get("lines") or s.get("items") or [s.get("text", "")]))[:900]} for s in b.get("sections") or []]
    return out or blocks(b)


async def _radar(q):
    d = await q("/api/radar")
    if not d:
        return []
    if d.get("status") not in (None, "ok"):                    # no place, no radar: nobody knows how many there are
        return [{"t": "text", "title": "", "text": str(d.get("note") or "The radar has no data now.")}]
    c, air, near = d.get("centre") or {}, d.get("aircraft") or {}, d.get("events") or []
    a, silent = air.get("rows") or [], [] if air.get("status") in (None, "ok") else ["The aircraft feed does not answer now."]            # a silent source is never 0
    if d.get("hazards_known") is False and not near:
        silent.append("The feeds of storms, quakes and fires do not answer now.")
    def how(x):
        kt, ft = x.get("gs_kt"), x.get("alt_ft")
        return " · ".join([f"{x.get('km')} km {x.get('dir')}"] + (["on the ground"] if x.get("ground") else [f"{ft:,} ft"] if isinstance(ft, (int, float)) else []) + ([f"{round(kt * 1.852)} km/h"] if isinstance(kt, (int, float)) else []))
    return [points([{**c, "title": "You", "severity": 0, "type": "me"}] + [{**x, "type": "aircraft"} for x in a]), {"t": "figures", "title": "", "items": [{"k": "around", "v": c.get("label") or "–"}, {"k": "range", "v": f"{d.get('range_km', '–')} km"}, {"k": "aircraft", "v": str(len(a)) if a or air.get("status") in (None, "ok") else "–"}, {"k": "events", "v": "–" if d.get("hazards_known") is False and not near else str(len(near))}]},
            *([{"t": "text", "title": "", "text": " ".join(silent)}] if silent else []),
            {"t": "rows", "title": "aircraft", "n": len(a), "items": [{"title": f"{x.get('label')} · {x.get('type') or ''}".strip(" ·"), "sub": how(x), "tag": "military" if x.get("military") else "", "tone": "bad" if x.get("emergency") else "warn" if x.get("military") else "", "url": ""} for x in a[:40]]},
            {"t": "rows", "title": "events near you", "n": len(near), "items": [r for r in map(row, near[:20]) if r]}]


def _facts(m: dict) -> str:
    out = [f"battery {m['battery']}%{', charging' if m['charging'] else ''}" if m.get("battery") is not None else ""] + [f"{n} {m[k]}%" for k, n in (("cpu", "processor"), ("mem", "memory"), ("disk", "disk"), ("gpu", "graphics")) if m.get(k) is not None]
    s = m.get("seen_s")
    old = f"heard {round(s / 60)} min ago" if s is not None and 90 <= s < 5400 else f"heard {round(s / 3600)} h ago" if s is not None and s >= 5400 else ""
    return " · ".join(x for x in (*out, old if m["state"] != "on" else "", *m["look"]) if x)


async def _together(q):
    """All devices with the buttons that work for them, and what was sent to this phone. The app knows only a few fixed words for buttons (Main.act)."""
    d, t = await q("/api/together/devices"), await q("/api/tray")
    n, rows = d.get("totals") or {}, []
    for m in d.get("devices") or []:
        do = [[c["label"], "say", c["say"]] if "say" in c else [c["label"], c["do"], c["id"]] for c in m["can"] if "say" in c or c["do"] in ("ring", "hush", "send")]
        rows.append({"title": m["name"], "sub": _facts(m), "tag": {"on": "ON", "away": "AWAY", "off": "OFF"}.get(m["state"], ""), "tone": "warn" if m["look"] else "good" if m["state"] == "on" else "", "url": "", "do": do})
    got = [{"title": x.get("title") or x.get("name") or "A text", "sub": " · ".join(y for y in ("from " + x["from"], x.get("host"), (x.get("text") or "")[:600]) if y), "tag": "", "tone": "good", "url": "",
            "do": ([["SAVE IT", "take", x["id"]]] if x["kind"] == "file" else [["OPEN IT", "open", x["url"]]] if x["kind"] == "page" else [["OPEN IT", "go", x["go"]]] if x["kind"] == "section" else [["COPY", "copy", x["text"]]]) + [["DONE", "drop", x["id"]]]}
           for x in t.get("items") or []]
    return [{"t": "rows", "title": "arrived for this phone", "n": len(got), "items": got}, {"t": "figures", "title": "", "items": [{"k": "on", "v": str(n.get("on", 0))}, {"k": "devices", "v": str(n.get("all", 0))}, {"k": "need a look", "v": str(n.get("look", 0))}]},
            {"t": "rows", "title": "every device", "n": len(rows), "items": rows}]


async def _shared(q):
    d = await q("/api/together/tasks")
    by = lambda x: "from " + x["from"]["name"].replace("THIS PC", "the PC") if x["from"]["name"] else ""      # noqa: E731
    run = [{"title": x["title"], "sub": " · ".join(y for y in (by(x), x["line"] or x["state"]) if y), "tag": x["kind"].lower(), "tone": "good", "url": "", "do": [["STOP", "stop", x["id"]]] if "stop" in x["can"] else []} for x in d.get("running") or []]
    wait = [{"title": x["text"], "sub": "", "tag": "", "tone": "warn", "url": "", "do": [["ANSWER", "answer", x["id"]]] if x["kind"] == "question" else [["YES", "yes", x["id"]], ["NO", "no", x["id"]]]} for x in d.get("waiting") or []]
    done = [{"title": x["title"], "sub": " · ".join(y for y in (by(x), x["line"]) if y), "tag": "" if x["ok"] else "not done", "tone": "good" if x["ok"] else "bad", "url": ""} for x in d.get("done") or []]
    out = [{"t": "rows", "title": "waits for you", "n": len(wait), "items": wait}, {"t": "rows", "title": "runs now", "n": len(run), "items": run}, {"t": "rows", "title": "done since bucs started", "n": len(done), "items": done}]
    more = [f"{d['others']} more {'runs' if d['others'] == 1 else 'run'} for other devices." if d.get("others") else "", f"{d['waits']} question{' waits' if d['waits'] == 1 else 's wait'} at the PC." if d.get("waits") else ""]
    return out + ([{"t": "text", "title": "", "text": " ".join(x for x in more if x)}] if any(more) else []) or [{"t": "text", "title": "", "text": "Nothing runs and nothing waits."}]


async def _screens(q):
    d = await q("/api/screens")
    if d.get("ok") is False:
        return [{"t": "text", "title": "", "text": "Linked screens are managed and shown on the PC itself."}]
    return [{"t": "rows", "title": "screens", "n": len(d.get("displays") or []), "items": [r for r in map(row, d.get("displays") or []) if r]}, {"t": "rows", "title": "what a screen can show", "n": len(d.get("views") or {}), "items": [{"title": v.split(" · ")[0], "sub": v.partition(" · ")[2], "tag": "", "tone": "", "url": ""} for v in (d.get("views") or {}).values()]}]


async def _audio(q):
    d = await q("/api/audio")
    return blocks({k: v for k, v in d.items() if k != "ambient_dropped"})


async def _camera(q):
    d = await q("/api/connection")
    s = (d.get("senses") or {}).get("see") or {}
    return [{"t": "text", "title": "see", "text": str(s.get("line") or "The PC's camera is closed.")}, {"t": "text", "title": "", "text": "The picture itself stays on the PC and is never sent to a phone."}]


async def _map(q):
    d = await q("/api/globalmap")
    return [points(sorted(d.get("items") or [], key=lambda i: -(i.get("severity") or 0)), 600)]


async def _disaster(q):
    return [points(sorted((await q("/api/disaster")).get("items") or [], key=lambda i: -(i.get("severity") or 0)))]


async def _movement(q):
    d = await q("/api/movement")
    p, st = d.get("patterns") or [], d.get("storms") or {}
    if not d:
        return []
    return [points([{"lat": x["lat"], "lon": x["lon"], "title": x["title"], "severity": 2, "type": "aircraft"} for x in p if x.get("lat") is not None]),
            {"t": "figures", "title": "", "items": [{"k": "patterns now", "v": str(len(p))}, {"k": "storms followed", "v": str(st.get("active", 0)) if st.get("known") else "\u2013"}, {"k": "adsb.lol requests left", "v": str((d.get("gate") or {}).get("left", "\u2013"))}]},
            {"t": "rows", "title": "patterns", "n": len(p), "items": [{"title": x["title"], "sub": x["text"], "tag": x["sure"], "tone": "warn", "url": ""} for x in p[:20]]}]


EXTRA = {"movement": _movement, "together": _together, "shared": _shared, "brief": _brief, "radar": _radar, "screens": _screens, "audio": _audio, "camera": _camera, "globalmap": _map, "disaster": _disaster}


async def section(state: dict, key: str, commander: bool, q) -> dict:
    title, agent, reader, go = BY[key]
    out = {"ok": True, "key": key, "title": title, "agent": agent, "go": go, "as_of": time.strftime("%H:%M:%S"), "source": "", "blocks": [], "actions": more().get(key) or more().get(reader or "") or []}
    first = asyncio.create_task(EXTRA[key](q)) if key in EXTRA else None
    if reader:
        d = await dc.read_section(state, reader, dc.PAGE if reader == "things" else "", commander, budget=6)
        if d.get("as_of"):                                    # the reader knows how old its data is
            out["as_of"] = str(d["as_of"]).removeprefix(time.strftime("%Y-%m-%d ")).replace("T", " ")[:24]
        out["source"] = "" if d.get("source") in (None, d.get("title")) else whence(str(d["source"]))
        if not d.get("ok"):
            out.update(ok=False, why=str(d.get("unavailable") or "the source is silent"))
        elif key == "roster":
            a = d.get("agents") or {}
            out["blocks"] = [{"t": "agents", "title": "", "items": [{"key": k, "name": "BLACK WIDOW" if k == "widow" else k.upper(), "role": r, "status": (a.get(k) or {}).get("status") or "unknown", "task": (a.get(k) or {}).get("task", "")} for k, r in ARMY.items()]}]
        elif key in ("india", "telangana"):
            out["blocks"] = blocks(d.get(key) or {})
        else:
            if key == "weather" and "label" in d:
                d = {("sky" if k == "label" else k): v for k, v in d.items()}
            elif key == "models" and isinstance(d.get("measured_speeds"), dict):      # t = when it was measured, per_s = tokens
                d = {**d, "measured_speeds": {m: {"tokens_per_second": v.get("per_s"), "first_ms": v.get("first_ms"), "measured": v.get("t")} if isinstance(v, dict) else v for m, v in d["measured_speeds"].items()}}
            out["blocks"] = blocks(d)
    if first is not None:
        try:
            own = [b for b in await first if b.get("items") or b.get("text")]
            # these two are said better by their own blocks than by the reader's list for the agents
            out["blocks"] = own + out["blocks"] if key not in ("together", "shared") else own or [{"t": "text", "title": "", "text": "Nothing here now."}]
        except Exception as e:
            import plain
            out["why"] = plain.why(e)
    import dashhands
    out["pc"] = go not in dashhands.PC_ONLY                    # its buttons can be pressed on the PC from the phone (/api/together/press)
    if key in ASK:
        out["ask"] = {"hint": ASK[key][0], "say": ASK[key][1]}
    return out


def listing() -> dict:
    """What the app shows before it ever met a PC, too: android/build.sh puts it into the app."""
    return {"ok": True, "v": 1, "groups": [{"name": n, "items": [{"key": k, "title": v[0], "agent": v[1], "go": v[3]} for k, v in d.items()]} for n, d in GROUPS]}


def build_router(ctx):
    r = APIRouter()

    @r.get("/api/mobile/sections")
    async def ls():
        return listing()

    @r.get("/api/mobile/section/{key}")
    async def one(key: str, request: Request):
        if key not in BY:
            return JSONResponse({"ok": False, "error": "no such section"}, status_code=404)
        return await section(ctx["state"], key, ctx["commander"](), lambda p: _same(request, p))
    return r
