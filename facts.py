"""FACTS · v10.1: the questions BUCS answers itself, at once, from its own live data.

The rules before this looked for one word ("email", "disk", "time") anywhere in a sentence. So "write an email to my manager" got a count of
the inbox and "how do I free up disk space?" got "disk at 38%", even with Claude connected. Now BUCS has to understand the WHOLE sentence:

  what    a topic, asked with words that belong to it
  when    now · today · tonight · tomorrow evening · Friday · the weekend · the next days
  where   here, or a place by its name ("weather in Goa", "time in Tokyo")

One word it does not know, and the question goes to the agent. A source that does not answer is called silent: an unknown is never reported
as zero, "clear" or "none".
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PARTS = {"morning": (6, 12), "afternoon": (12, 17), "evening": (17, 22), "night": (20, 30)}      # hours of the day; a night runs into the next one


@dataclass
class Ask:
    topic: str
    text: str                    # the question without "when" and "where"
    when: str | None = None      # now | today | tomorrow | after | weekend | week | a weekday
    part: str | None = None      # morning | afternoon | evening | night
    here: bool = False
    place: str | None = None


# ───────────────────────── understanding ─────────────────────────

_SHORT = [(r"[’`´]", "'"), (r"\b(what|how|when|where|there|that|who)'?s\b", r"\1 is"), (r"\bit's\b", "it is"), (r"\bi'?m\b", "i am"), (r"\bwe're\b", "we are"),
          (r"\b(today|tonight|tomorrow|morning|evening|weekend)'s\b", r"\1"), (r"\bcomputer's\b|\blaptop's\b|\bpc's\b", "computer"), (r"\bgonna\b", "going to"),
          (r"\be-mail", "email"), (r"\bwi-fi\b", "wifi"), (r"\bbreak-in", "breakin"), (r"\bsun (rise|set)\b(?!s)", r"sun\1"), (r"\btonight\b", "today night"),
          (r"\bthis (morning|afternoon|evening|night)\b", r"today \1"), (r"%", " percent"), (r"[?!.,;:\"]+(?=\s|$)", " ")]
_LEAD = re.compile(r"^(?:(?:can|could|would|will) you (?:please )?(?=tell|show|give|check|read)|(?:do|would) you know (?=what|how|when|if|whether|any)|let me know |i(?: would|'d)? (?:want|like) to know |"
                   r"tell me (?=what|how|when|if|whether|is|are)|(?:if|whether) (?=it|there|i|my|we)|(?:and|so|what|how) about |any idea (?=what|how|when|if))")
_TAIL = re.compile(r"\s+(?:please|sir|jarvis|bucs|for me|then|again|thanks|thank you|exactly|like)$")
_WHEN = [("now", r"(?:right now|just now|at the moment|at present|currently|now)"),
         ("after", r"(?:on |for )?(?:the )?day after tomorrow"),
         ("week", r"(?:for |over |in |during )?(?:the |this |my )*(?:next|coming|following) (?:few|couple of|two|three|four|five|six|seven|[2-7]) days|(?:for |over |during )?(?:the )?(?:this|coming|rest of the|my) week"),
         ("weekend", r"(?:on |over |for |at |during )?(?:the |this |next |coming )*weekend"),
         ("tomorrow", r"(?:for |on )?tomorrow"),
         ("today", r"(?:for |later )?today"),
         ("weekday", rf"(?:on |for )?(?:this |next |coming |the )*(?P<day>{'|'.join(DAYS)})")]
_WHEN = [(n, re.compile(rf"\b{rx}\b(?!')")) for n, rx in _WHEN]
_PART = re.compile(r"(?:\b(?:in|at|during) (?:the )?)?\b(morning|afternoon|evening|night)\b")
_HERE = re.compile(r"\b(?:right |around |in |out )?here\b|\boutside\b|\bout there\b|\bnear ?by\b|\blocally\b|\bnear me\b|\bclose to me\b|\baround (?:me|us)\b|\bover (?:me|us|my head)\b|"
                   r"\b(?:in|at|for) (?:my|our|this) (?:city|town|area|region|place|location|house|neighbou?rhood)\b|\bat home\b|\bwhere i am\b")
_PLACE = re.compile(r"\s(?:in|at|for|of|near|around)\s+((?!me\b|us\b|my\b|our\b)[a-zà-ÿ][a-zà-ÿ .,'\-]{1,48})$")
_FIRST = re.compile(r"((?!(?:the|my|our|a|any|what|how|show|check|give|get|tell|is|current|local|nice|good|bad|best|worst|great|lovely|beautiful|terrible|awful|crazy|strange|extreme|severe|"
                    r"space|live|hot|cold|warm|wet|dry|sunny|cloudy|windy|humid|snow|rain|outdoor|high|low|room|body|cpu|gpu|water|oven)\b)[a-zà-ÿ][a-zà-ÿ '\-]{2,30}) (?:weather|temperature|forecast)$")
_ASKS = re.compile(r"^(?:what|who|how|is|are|am|will|would|do|does|any|when|which|should|can|show|check|give|get|tell|read)\b")
_REMARK = re.compile(r"\b(?:i|we|it|there|is|are|am|was|will|do|does|did|have|has|had|got|be)\b")
_HOWTO = re.compile(r"\bhow (?:do|does|did|to|can|could|should|would|come)\b|\bwhat (?:is|are) an?\b|\bshould (?!i (?:take|carry|bring))")
FILL = set("what is are the how it any there do i have we my our of for on in at to be will going and please got get show me tell check give read current latest report update about".split())

# topic: (one of these must be there · what else may be said with it)
TOPICS = {
    "sun": (r"\bsun(?:rise|set|rises|sets)?\b", "sunrise sunset sun rise set rises sets time when what does go goes down up"),
    "air": (r"\bair quality\b|\baqi\b|\bpollution\b|\bpolluted\b|\bair\b", "air quality aqi pollution polluted index level levels safe clean bad good unhealthy healthy breathe today"),
    "rain": (r"\brain(?:ing|y)?\b|\bumbrella\b|\bdrizzling\b|\bpouring\b", "rain raining rainy umbrella drizzling pouring need take carry bring should an a chance chances probability likely expected"),
    "weather": (r"\bweather\b|\btemperature\b|\bforecast\b|\bhot\b|\bcold\b|\bwarm\b|\bsunny\b|\bcloudy\b|\bhumid(?:ity)?\b|\bwindy?\b|\bdegrees\b|\buv\b|\bsnow(?:ing)?\b",
                "weather temperature forecast hot cold warm cool sunny cloudy humid humidity wind windy degrees uv snow snowing speed look looking feel feels index many high low outdoor very too like"),
    "hazards": (r"\b(?:earth)?quakes?\b|\bfloods?\b|\bflooding\b|\bstorms?\b|\bcyclones?\b|\bhurricanes?\b|\btyphoons?\b|\bwild ?fires?\b|\bfires?\b|\bvolcano(?:es)?\b|\btsunamis?\b|\bdisasters?\b|\bhazards?\b|\blandslides?\b|"
                r"\b(?:weather|hazard|disaster|official|flood|storm) (?:alerts?|warnings?)\b",
                "earthquake earthquakes quake quakes flood floods flooding storm storms cyclone cyclones hurricane hurricanes typhoon typhoons wildfire wildfires fire fires volcano volcanoes tsunami tsunamis disaster disasters "
                "hazard hazards landslide landslides weather official alert alerts warning warnings a an active new recent biggest strongest largest big major severe natural risk danger world worldwide globally anywhere happening wild from"),
    "services": (r"\bgithub\b|\bcloudflare\b|\bopenai\b|\bchatgpt\b|\bclaude\b|\banthropic\b|\bdiscord\b|\bzoom\b|\breddit\b|\bslack\b|\boutages?\b",
                 "github cloudflare openai chatgpt claude anthropic discord zoom reddit slack outage outages service services internet down up working ok okay online offline having problems issues an status world worldwide"),
    "planes": (r"\bplanes?\b|\baircraft\b|\bairplanes?\b|\baeroplanes?\b|\bhelicopters?\b|\bflights?\b|\boverhead\b|\bflying\b|\bradar\b|\bsituational awareness\b",
               "plane planes aircraft airplane airplanes aeroplane aeroplanes helicopter helicopters flight flights overhead flying radar status picture situational awareness how many above near around close over sky us head house who"),
    "meeting": (r"\bmeetings?\b|\bcalendar\b|\bagenda\b|\bschedules?\b|\bappointments?\b|\bevents?\b|\bplans?\b|\bday look\b|\bfree\b|\bbusy\b",
                "meeting meetings calendar agenda schedule appointment appointments event events plan plans day look looks like does am free busy next first upcoming time when many left remaining coming more clear another"),
    "inbox": (r"\binbox\b|\bemails?\b|\bmails?\b|\bmailbox\b", "inbox email emails mail mails mailbox new unread important urgent priority many last newest recent waiting messages message"),
    "system": (r"\bcpu\b|\bprocessor\b|\bmemory\b|\bram\b|\bdisk\b|\bdrive\b|\bstorage\b|\bbattery\b|\bvitals\b|\btelemetry\b|\bcomputer\b|\blaptop\b|\bpc\b|\bmachine\b|\bsystem\b|\buptime\b",
               "cpu processor memory ram disk drive hard storage battery vitals telemetry computer laptop pc machine system uptime usage use used load level levels percentage percent status state health healthy free full left "
               "available remaining space much long doing ok okay fine good running been has busy slow fast performance performing charging charged plugged room"),
    "network": (r"\binternet\b|\bwifi\b|\bconnection\b|\bnetwork\b|\bping\b|\blatency\b|\bonline\b|\boffline\b|\bbandwidth\b",
                "internet wifi connection network ping latency online offline bandwidth speed fast slow good bad ok okay fine stable working up down doing connected am still status"),
    "news": (r"\bnews\b|\bheadlines?\b|\bhappening in the world\b|\bnew in the world\b", "news headlines headline top new world breaking main happening big important morning evening there"),
    "sentinel": (r"\bdefcon\b|\b(?:threat|security) level\b|\battacks?\b|\battacked\b|\bintrusions?\b|\bintruders?\b|\bbreakins?\b|\bsafe\b|\bsecure\b|\bhacked\b|\bcompromised\b|\bcode (?:intact|tampered)\b|\bintegrity\b|\binjections?\b|\bsentinel\b",
                 "defcon threat security level attack attacks attacked under being intrusion intrusions intruder intruders breakin breakins safe secure hacked compromised bucs dashboard system computer laptop pc machine code intact tampered "
                 "integrity scan verify injection injections prompt attempt attempts shield sentinel status been has watch still am"),
    "threats": (r"\bthreats?\b|\brisks?\b|\bsecurity status\b", "threat threats risk risks security status level active open new right"),
}
# topic: (when this is said · this must be said too). Otherwise the words may mean something else: "is it free", "what are the risks", "claude"
_NEEDS = {
    "sentinel": [(r"\b(?:safe|secure|hacked|compromised)\b", r"\b(?:we|bucs|dashboard|system|computer|laptop|pc|machine|code)\b")],
    "system": [(r"^(?!.*\b(?:cpu|processor|memory|ram|disk|drive|storage|battery|vitals|telemetry|uptime)\b)", r"\b(?:how|status|state|health\w*|ok|okay|fine|good|slow|fast|busy|performance|usage|load|charging|plugged)\b"),
               (r"^(?:(?:show|check|open) )?my memory$", r"\bram\b")],
    "services": [(r"", r"\b(?:down|up|working|ok|okay|online|offline|problems|issues|status|outages?)\b")],
    "planes": [(r"\bmy flights?\b", r"\bover\b")],
    "meeting": [(r"\b(?:free|busy)\b", r"^(?!.*\bwhen\b).*\b(?:am i|are we|my)\b")],
    "inbox": [(r"^(?:a )?new (?:e?mail|message)$", r"\bany\b")],
    "threats": [(r"\brisks?\b", r"\b(?:level|any|status)\b")],
}
_NO_WHEN = {"system", "network", "services", "planes", "threats", "sentinel", "inbox"}      # only about now
_PLACED = {"sun", "air", "rain", "weather"}                                                # may name a place
_LOCAL = _PLACED | {"hazards", "planes"}                                                    # may say "here"
_TIME = re.compile(r"(?:what time (?:is it|it is)|what (?:is )?(?:the )?(?:current |exact |local )?time(?: is it)?|(?:the |current |local |check |show |give me |tell me )*(?:the )?time|do you have the time)")
_DATE = re.compile(r"(?:(?:what|which) (?:is )?(?:the )?(?:date|day|month|year)(?: of the week)?(?: is it| it is| is)?|(?:the |current |tell me |give me )*(?:the )?date|what (?:is )?(?:the )?day and date)")


def words(s: str) -> list[str]:
    return re.findall(r"[a-zà-ÿ0-9]+", s)


def filler(s: str) -> bool:
    """Only words that change nothing: the rest of a sentence a rule has understood."""
    return all(w in FILL or w in {"a", "an", "you", "us", "sir", "jarvis", "all", "status", "now", "today", "right", "so", "far", "just", "quick", "again", "can", "could", "s"} for w in words(clean(s)))


def clean(text: str) -> str:
    s = f" {(text or '').lower()} "
    for rx, to in _SHORT:
        s = re.sub(rx, to, s)
    s = re.sub(r"\s+", " ", s).strip()
    for _ in range(3):
        s = _TAIL.sub("", _LEAD.sub("", s)).strip()
    return s


def split_when(s: str) -> tuple[str | None, str | None, str]:
    when = part = None
    for name, rx in _WHEN:
        m = rx.search(s)
        if m:
            when = m.group("day") if name == "weekday" else name
            s = f"{s[:m.start()]} {s[m.end():]}"
            break
    m = _PART.search(s)
    if m:
        part, s = m.group(1), f"{s[:m.start()]} {s[m.end():]}"
    return when, part, re.sub(r"\s+", " ", s).strip()


def understand(text: str) -> Ask | None:
    """What is asked, or None when even one word is not understood."""
    s = clean(text)
    if not s or len(s) > 140 or _HOWTO.search(s) or re.search(r"\bthere$", s):      # "there" = the place we talked about: the agent knows it
        return None
    when, part, s = split_when(s)
    place = None
    m = _HERE.search(s)
    here = bool(m)
    if m:
        s = re.sub(r"\s+", " ", f"{s[:m.start()]} {s[m.end():]}").strip()
    s = re.sub(r"\s+(?:in|at|for|on|of|the|it is)$", "", s) if when or here else s
    said = bool(when or part or here)
    got = _topic(s, when, part, here, said)
    if got is None and not here:
        m = _PLACE.search(" " + s)
        rest = (" " + s)[:m.start()].strip() if m else "weather"
        m = m or _FIRST.match(s)
        if m:
            place = m.group(1).strip(" .,'-")
            got = _topic(rest, when, part, False, True, place)
            s = rest
    return Ask(got, s, when, part, here, place) if got else None


def _topic(s, when, part, here, said, place=None) -> str | None:
    if _TIME.fullmatch(s) and part is None and when in (None, "now", "today") and (said or "the" in words(s) or not s.startswith("what is")):
        return "time"
    if not place and not here and part is None and when not in ("week", "weekend", "now") and (_DATE.fullmatch(s) or when and s == "what is"):
        return "date"
    if (when or part) and when != "now" and re.fullmatch(r"what (?:do (?:i|we) have|have i got|am i doing|is planned|is scheduled|is on)(?: on| planned| scheduled| going on| coming up)?", s):
        return "meeting"
    if _REMARK.search(s) and not _ASKS.match(s):
        return None                                            # "my battery is low", "i have a meeting": a remark, not a question
    ws = words(s)
    if here and set(ws) <= FILL | {"alert", "alerts", "warning", "warnings", "official", "active", "new", "a", "an"} and re.search(r"\b(?:alert|warning)s?\b", s) and when in (None, "now", "today"):
        return "hazards"                                       # "any alerts near me"
    for name, (core, more) in TOPICS.items():
        if not re.search(core, s) or not set(ws) <= FILL | set(more.split()):
            continue
        if not said and re.fullmatch(r"what (?:is|are) [a-z]+(?: [a-z]+)?", s) and not re.search(r"\b(?:the|my|our)\b", s):
            return None                                        # "what is ram", "what is air quality": the meaning of a word
        if place and name not in _PLACED or here and name not in _LOCAL or (when or part) and when not in ("now", "today") and name in _NO_WHEN:
            continue
        if not all(re.search(need, s) for on, need in _NEEDS.get(name, ()) if re.search(on, s)):
            continue
        if name == "planes" and not here and not re.search(r"\b(?:overhead|above|near|around|over|flying|radar|awareness)\b", s) or name == "meeting" and re.search(r"\bplans?\b", s) and not when and "my" not in ws:
            continue
        return name
    return None


# ───────────────────────── answers ─────────────────────────

def _r(say, agent="jarvis", target=None, intent="", **k) -> dict:
    return {"say": say, "agent": agent, "intent": intent, **({"ui": [{"type": "dash-cmd", "target": target}]} if target else {}), **k}


def _sky(r: dict) -> str:
    """", clear": nothing at all when the service sent no condition."""
    s = str(r.get("label") or "").lower()
    return f", {s}" if s and s != "—" else ""


def _deg(v) -> str:
    return "—" if v is None else f"{v:.0f}"


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def _clock(ts: float, offset: float | None = None) -> str:
    return time.strftime("%H:%M", time.gmtime(ts + offset) if offset is not None else time.localtime(ts))


async def _place_weather(ctx, ask):
    """(weather, short name of the place) · (None, name) when the service is silent · (None, None) when that is no place: a question for the agent."""
    import travel
    if not ask.place:
        d = await travel.dashboard_weather(ctx)
        if d is None and travel.dashboard_location(ctx) is None and not getattr(ctx.get("weather"), "chosen", True):
            return "nowhere", None
        return d, ((d or {}).get("city") or "").split(",")[0] or "your area"
    import places
    try:
        p = await places.find(ask.place, places.home_country(ctx), sure=True)
    except places.Unreachable:
        return None, ask.place.title()
    if p is None or ctx.get("weather") is None:
        return None, None
    d = await ctx["weather"].get(lat=p["lat"], lon=p["lon"])
    return (None if not d or d.get("error") else d), p["short"]


def _old(d) -> str:
    return f" That is the reading from {_clock(d['fetched_at'])}; the weather service doesn't answer right now." if d.get("stale") and d.get("fetched_at") else ""


def _rows(d, when) -> list[tuple[str, dict]]:
    """The forecast days that were asked for, each with its name. [] = further ahead than the forecast reaches."""
    rows = d.get("daily") or []
    name = lambda i: "Today" if i == 0 else "Tomorrow" if i == 1 else rows[i]["day"]
    if when in (None, "now", "today"):
        idx = [0]
    elif when in ("tomorrow", "after"):
        idx = [1 if when == "tomorrow" else 2]
    elif when == "week":
        idx = list(range(len(rows)))
    elif when == "weekend":
        idx = [i for i, r in enumerate(rows) if r["day"] in ("Saturday", "Sunday")]
        idx = idx[:1] if idx and rows[idx[0]]["day"] == "Sunday" else idx[:2]
    else:
        idx = [i for i, r in enumerate(rows) if r["day"].lower() == when][:1]
    return [(name(i), rows[i]) for i in idx if i < len(rows)]


def _at(ts: float, offset: float) -> datetime:
    """The clock and calendar of a place with that distance from UTC."""
    return datetime.fromtimestamp(ts + offset, timezone.utc).replace(tzinfo=None)


async def _hours(ctx, d, when, part) -> list[dict]:
    """The hours of that part of the day at that place (the hourly forecast reaches two days)."""
    import horizon
    fc, aq, _, _ = await horizon.get(ctx).hourly(d["lat"], d["lon"])
    if fc is None:
        return []
    off = fc.get("utc_offset_seconds") or 0
    local = lambda t: _at(t, off)
    today = local(time.time()).replace(hour=0, minute=0, second=0, microsecond=0)
    a, b = PARTS[part]
    if when is None and local(time.time()).hour >= b:           # "in the morning", said in the afternoon, is tomorrow's
        when = "tomorrow"
    day = today + timedelta(days={"tomorrow": 1}.get(when, 0))
    return [h for h in horizon.build_hours(fc, aq, time.time(), 72) if day + timedelta(hours=a) <= local(h["t"]) < day + timedelta(hours=b)]


def _span(when, part) -> str:
    return {("today", "night"): "Tonight", (None, "night"): "Tonight"}.get((when, part)) or f"{'Tomorrow' if when == 'tomorrow' else 'This'} {part}"


def _chance(pct, mm=None) -> str:
    amount = f", about {mm:.0f} mm" if (mm or 0) >= 1 else ""
    return f"{pct:.0f}% chance of rain{amount}"


def _rain_line(pct, mm, umbrella, day, where) -> str:
    if pct is None:
        return f"The forecast gives no rain chance for {where} {day}."
    likely = "Rain is likely" if pct >= 60 else "Rain is possible" if pct >= 30 else "No rain is expected"
    tip = ("Yes, take an umbrella. " if pct >= 60 else "An umbrella is a good idea. " if pct >= 30 else "No, you won't need an umbrella. ") if umbrella else ""
    return f"{tip}{likely} in {where} {day}: {_chance(pct, mm)}."


async def _weather(ctx, ask):
    d, where = await _place_weather(ctx, ask)
    if d == "nowhere":
        return _r("I don't know where you are yet. Set your place in TRAVEL MODE or allow your location, or ask me for a city.", target="travel", intent="weather")
    if where is None:
        return None
    if d is None:
        return _r(f"The weather service doesn't answer right now, so I don't know the weather in {where}.", intent="weather")
    s, when, part = ask.text, ask.when, ask.part
    in_ = f"in {where}"
    if ask.topic == "sun":
        rows = _rows(d, when)
        keys = [k for k in ("sunrise", "sunset") if re.search(k[3:], s)] or ["sunrise", "sunset"]
        if not rows or any(not rows[0][1].get(k) for k in keys):
            return _r(f"The forecast has no {_and(keys)} for {where} on that day.", intent="weather")
        name, r = rows[0]
        return _r(f"{_and([f'{k.capitalize() if i == 0 else k} at {r[k]}' for i, k in enumerate(keys)])}, {name.lower() if name in ('Today', 'Tomorrow') else 'on ' + name}, {in_}.", intent="weather")
    if ask.topic == "air":
        from regionmap import aqi_band
        import horizon
        import travel
        if when not in (None, "now", "today", "tomorrow"):
            return _r("The air quality forecast reaches two days, today and tomorrow.", intent="weather")
        fc, aq, _, _ = await horizon.get(ctx).hourly(d["lat"], d["lon"])
        hours = [h for h in (horizon.build_hours(fc, aq, time.time(), 72) if fc else []) if h.get("aqi") is not None]
        if when == "tomorrow" and hours:
            off = fc.get("utc_offset_seconds") or 0
            hours = [h for h in hours if (_at(h["t"], off).date() - _at(time.time(), off).date()).days == 1]
        if not hours:
            return _r(f"The air quality service doesn't answer right now, so I don't know the air {in_}.", intent="weather")
        v = max(h["aqi"] for h in hours) if when == "tomorrow" else min(hours, key=lambda h: abs(h["t"] - time.time()))["aqi"]
        tip = "Good to be outside." if v <= 50 else travel.aqi_band(v)["advice"]           # the same advice as in TRAVEL MODE
        return _r(f"The air {in_} is {aqi_band(v)}{', at its worst tomorrow' if when == 'tomorrow' else ''}: US index {v:.0f}. {tip}", intent="weather")
    if part and when in (None, "today", "tomorrow"):
        hs = await _hours(ctx, d, when, part)
        if hs:
            t, p, mm = [h["temp"] for h in hs if h["temp"] is not None], max((h["rain_prob"] for h in hs if h["rain_prob"] is not None), default=None), sum(h["rain_mm"] or 0 for h in hs)
            span = _span(when, part)
            if ask.topic == "rain":
                return _r(_rain_line(p, mm, "umbrella" in s, span[0].lower() + span[1:], where), intent="weather")
            sky = max((h["sky"] for h in hs if h["sky"]), key=[h["sky"] for h in hs].count, default="")
            return _r(f"{span} {in_}: {_deg(min(t))} to {_deg(max(t))} degrees{', ' + sky.lower() if sky else ''}{', ' + _chance(p, mm) if p is not None else ''}." if t else f"No hourly forecast for {where}.", intent="weather")
    if ask.topic == "rain" and re.search(r"\b(?:raining|rainy|drizzling|pouring)\b", s) and when in (None, "now") and not re.search(r"\bwill\b|\bgoing\b", s):
        if d.get("code") is None and "code" in d:
            return _r(f"The weather service doesn't say right now whether it rains {in_}. It is {_deg(d['temp_c'])} degrees there.", intent="weather")
        wet = (d.get("code") or 0) in range(51, 100) and d.get("code") not in (71, 73, 75, 77, 85, 86)
        later = (d.get("daily") or [{}])[0].get("rain_pct")
        return _r((f"Yes, {in_}: {d['label'].lower()}, {_deg(d['temp_c'])} degrees." if wet else f"No, not {in_}: {d['label'].lower()}, {_deg(d['temp_c'])} degrees." +
                   (f" Today's chance is {later:.0f}%." if later is not None else "")) + _old(d), intent="weather")
    if ask.topic == "weather" and when in (None, "now") and not re.search(r"\b(?:will|going|forecast)\b", s):
        r = (d.get("daily") or [{}])[0]
        if re.search(r"\bhumid", s):
            line = f"Humidity {in_} is {_deg(d.get('humidity'))}%, at {_deg(d['temp_c'])} degrees."
        elif re.search(r"\bwind", s):
            line = f"Wind {in_}: {_deg(d.get('wind_kmh'))} kilometres an hour."
        elif re.search(r"\buv\b", s):
            line = f"The UV index {in_} goes up to {_deg(r.get('uv'))} today." if r.get("uv") is not None else f"No UV reading for {where}."
        else:
            line = f"{where}: {_deg(d['temp_c'])} degrees{_sky(d)}, feels like {_deg(d.get('feels_c'))}, humidity {_deg(d.get('humidity'))}%."
            if r.get("high_c") is not None:
                line += f" Today {_deg(r['low_c'])} to {_deg(r['high_c'])}" + (f", {_chance(r['rain_pct'], r.get('rain_mm'))}" if r.get("rain_pct") is not None else "") + "."
        return _r(line + _old(d), intent="weather")
    rows = _rows(d, when)
    if not rows:
        return _r(f"The forecast for {where} reaches seven days, no further." if d.get("daily") else f"The forecast for {where} isn't loaded yet. Right now it is {_deg(d['temp_c'])} degrees there.", intent="weather")
    if ask.topic == "rain":
        if all(r.get("rain_pct") is None for _, r in rows):
            return _r(f"The forecast for {where} has no chance of rain in it right now, so I can't say.", intent="weather")
        if len(rows) > 2:
            wet = [f"{n} {r['rain_pct']:.0f}%" for n, r in rows if (r.get("rain_pct") or 0) >= 30]
            return _r(f"Rain {in_} in the next {len(rows)} days: {_and(wet)}." if wet else f"No rain is expected {in_} in the next {len(rows)} days.", intent="weather")
        return _r(" ".join(_rain_line(r.get("rain_pct"), r.get("rain_mm"), "umbrella" in s and not i, n.lower() if n in ("Today", "Tomorrow") else "on " + n, where) for i, (n, r) in enumerate(rows)) + _old(d), intent="weather")
    if len(rows) > 2:
        return _r(f"{where}, the next {len(rows)} days: " + "; ".join(f"{n} {_deg(r['low_c'])} to {_deg(r['high_c'])}{_sky(r)}" for n, r in rows) + "." + _old(d), intent="weather")
    return _r(" ".join(f"{n} {in_ if not i else ''}".strip() + f": {_deg(r['low_c'])} to {_deg(r['high_c'])} degrees{_sky(r)}" +
                       (f", {_chance(r['rain_pct'], r.get('rain_mm'))}" if r.get("rain_pct") is not None else "") + "." for i, (n, r) in enumerate(rows)) + _old(d), intent="weather")


async def _time(ctx, ask):
    if not ask.place:
        return _r(f"It's {datetime.now().strftime('%H:%M')}.", intent="time")
    d, where = await _place_weather(ctx, ask)
    if where is None:
        return None
    if d is None or d.get("utc_offset_s") is None:
        return _r(f"The service that knows the time zones doesn't answer right now, so I can't tell the time in {where}.", intent="time")
    there = _at(time.time(), d["utc_offset_s"])
    days = (there.date() - datetime.now().date()).days
    return _r(f"It's {there.strftime('%H:%M')} in {where}{', tomorrow already' if days > 0 else ', still yesterday' if days < 0 else ''}.", intent="time")


async def _date(ctx, ask):
    now = datetime.now()
    d = {"tomorrow": 1, "after": 2}.get(ask.when, 0)
    if ask.when in DAYS:
        d = (DAYS.index(ask.when) - now.weekday()) % 7 or 7
    day = now + timedelta(days=d)
    lead = "Today is" if not d else "Tomorrow is" if d == 1 and ask.when == "tomorrow" else "That is"
    return _r(f"{lead} {day.strftime('%A')}, {day.day} {day.strftime('%B %Y')}.", intent="time")


async def _system(ctx, ask):
    m = getattr(ctx.get("sysmon"), "latest", None) or {}
    if "cpu" not in m:
        return _r("The first readings of this computer are still coming in. Ask me again in a moment.", "stark", intent="system")
    s, out, low = ask.text, [], ""
    import psutil
    import alwayson
    gb = lambda v: f"{v / 2**30:.0f}" if v >= 20 * 2**30 else f"{v / 2**30:.1f}"
    everything = not re.search(r"\b(?:cpu|processor|memory|ram|disk|drive|storage|battery|charging|charged|plugged|uptime|long)\b", s)
    if everything or re.search(r"\bcpu\b|\bprocessor\b", s):
        out.append(f"CPU at {m['cpu']:.0f}%")
    if everything or re.search(r"\bmemory\b|\bram\b", s):
        v = psutil.virtual_memory()
        out.append(f"memory at {m['mem']:.0f}%, {gb(v.available)} of {gb(v.total)} GB free")
    if everything or re.search(r"\bdisk\b|\bdrive\b|\bstorage\b", s):
        try:
            u = psutil.disk_usage(getattr(ctx.get("sysmon"), "disk_path", None) or "/")
            free = f", {gb(u.free)} of {gb(u.total)} GB free"
        except Exception:
            free = ""
        out.append(f"disk at {m['disk']:.0f}%{free}")
    if re.search(r"\bbattery\b|\bcharging\b|\bcharged\b|\bplugged\b", s) or everything:
        b = alwayson.battery()
        if b is not None:
            left = f", about {alwayson.lasting(b['left'])} left" if b["left"] else ", not charging"
            out.append(f"battery at {b['percent']}%{', charging' if b['plugged'] and b['percent'] < 99 else ', plugged in' if b['plugged'] else left}")
            if not b["plugged"] and b["percent"] <= 15:
                low = "The battery is nearly empty: please connect the charger. "
        elif not everything:
            out.append("this computer reports no battery")
    if re.search(r"\buptime\b|\blong\b", s):
        up = time.time() - psutil.boot_time()
        out.append(f"running for {up // 86400:.0f} days {up % 86400 // 3600:.0f} hours" if up >= 86400 else f"running for {up // 3600:.0f} h {up % 3600 // 60:.0f} min")
    line = "; ".join(out)
    if everything:
        full = [w for w, v, lim in (("memory", m["mem"], 92), ("the disk", m["disk"], 92)) if v >= lim]
        low += (f"{_and(full).capitalize()} {'are' if len(full) > 1 else 'is'} nearly full. " if full else "") + ("The processor is very busy. " if m["cpu"] >= 90 else "")
        low = low or "All in order. "
    return _r(f"{low}{line[0].upper()}{line[1:]}.", "hulk" if re.search(r"\bmemory\b|\bram\b", s) and "cpu" not in s else "stark", "readiness", "system")


async def _network(ctx, ask):
    net = ctx.get("net")
    if net is None:
        return None
    snap = net.snapshot()
    sp, ms, loss = snap.get("speed") or {}, snap.get("latency_ms"), snap.get("loss_pct")
    if ms is None and not snap.get("probes", 1):
        return _r("The connection hasn't been measured yet. Say \"run a speed test\" and I'll measure it.", "stark", intent="network")
    if ms is None:
        return _r("No answer from the internet at the last check: this computer looks offline.", "stark", intent="network")
    bits = [f"it answers in {ms:.0f} milliseconds"]
    if sp.get("ok"):
        old = (time.time() - sp["ts"]) / 60 if sp.get("ts") else None
        bits.append(f"last measured {sp['down_mbps']:.0f} megabits down and {sp['up_mbps']:.0f} up" + (f", {old / 60:.0f} hours ago" if old and old >= 90 else f", {old:.0f} minutes ago" if old and old >= 2 else ""))
    elif re.search(r"\b(?:speed|fast|slow|bandwidth)\b", ask.text):
        bits.append("the speed hasn't been measured yet: say \"run a speed test\"")
    if loss:
        bits.append(f"{loss:.0f}% of the checks failed")
    return _r("The internet works: " + "; ".join(bits) + ".", "stark", intent="network")


def _day_of(when) -> tuple[datetime, int, str]:
    """(first day, how many days, how to say it)"""
    t = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if when in DAYS:
        n = (DAYS.index(when) - t.weekday()) % 7
        return t + timedelta(days=n), 1, "on " + when.capitalize() if n else "today"
    if when == "weekend":
        n = 0 if t.weekday() >= 5 else 5 - t.weekday()
        return t + timedelta(days=n), 1 if t.weekday() == 6 else 2, "at the weekend"
    return {"tomorrow": (t + timedelta(days=1), 1, "tomorrow"), "after": (t + timedelta(days=2), 1, "the day after tomorrow"), "week": (t, 7, "in the next seven days")}.get(when, (t, 1, "today"))


async def _meeting(ctx, ask):
    ag = ctx.get("agenda")
    if ag is None:
        return None
    snap = ag.snapshot()
    evs = snap.get("events") or []
    connected = snap.get("source") == "google" or bool(snap.get("sources"))
    if not connected and not evs:                              # events added in BUCS and calendars other than Google count too
        return _r("No calendar is connected and nothing is on your BUCS agenda. Connect one in the Connections Hub, or tell me an event to add.", "captain", "connections", "calendar")
    s, now = ask.text, time.time()
    everyone = [{"title": e.title, "start_ts": e.start.timestamp(), "minutes_until": (e.start.timestamp() - now) / 60, "min": e.duration_min} for e in getattr(ag, "events", None) or []] or evs
    coming = sorted((e for e in everyone if e.get("minutes_until", 0) + (e.get("min") or 0) > 0), key=lambda e: e.get("minutes_until", 0))
    known = "" if connected else " Only events added in BUCS are counted: no calendar is connected."
    if re.search(r"\bnext\b|\bfirst\b|\bwhen\b|\bwhat time\b", s) and ask.when is None:
        if not coming:
            return _r("Nothing is coming up on your calendar." + known, "captain", "agenda", "calendar")
        return _r(f"Next is {_event(coming[0], True)}.{known}", "captain", "agenda", "calendar")
    start, n, say = _day_of(ask.when)
    a, b = (PARTS[ask.part] if ask.part else (0, 24))
    lo, hi = (start + timedelta(hours=a)).timestamp(), (start + timedelta(days=n - 1, hours=b)).timestamp()
    if ask.part:
        say = {"today": f"this {ask.part}", "tomorrow": f"tomorrow {ask.part}"}.get(say, f"{say} in the {ask.part}")
    mine = [e for e in coming if e.get("start_ts") is None or lo <= e["start_ts"] < hi]
    if not mine:
        nxt = f" Next is {_event(coming[0], True)}." if coming else ""
        lead = f"Yes, you are free {say}: your calendar is clear." if re.search(r"\bfree\b", s) else f"No, your calendar is clear {say}." if re.search(r"\bbusy\b", s) else f"Your calendar is clear {say}."
        return _r(lead + nxt + known, "captain", "agenda", "calendar")
    more = f" and {len(mine) - 4} more" if len(mine) > 4 else ""
    clash = (snap.get("intel") or {}).get("conflicts") if say == "today" else 0
    return _r(f"You have {len(mine)} event{'s' if len(mine) != 1 else ''} {say}: " + ", ".join(_event(e, n > 1) for e in mine[:4]) + more + "." +
              (f" {clash} of them overlap." if clash else "") + known, "captain", "agenda", "calendar")


def _event(e, day=False) -> str:
    m = e.get("minutes_until")
    if e.get("start_ts") is None:
        return f"{e['title']} in {max(0, round(m or 0))} minutes"
    t = datetime.fromtimestamp(e["start_ts"])
    gone = (t.date() - datetime.now().date()).days
    when = t.strftime("%H:%M") if not day or gone == 0 else f"tomorrow at {t:%H:%M}" if gone == 1 else f"{t:%A} at {t:%H:%M}"
    soon = " (now)" if m is not None and m <= 0 else f" (in {round(m)} minutes)" if m is not None and m < 60 else ""
    return f"{e['title']} {'at ' if when[0].isdigit() else ''}{when}{soon}"


async def _inbox(ctx, ask):
    ag = ctx.get("agenda")
    if ag is None:
        return None
    snap = ag.snapshot()
    mails = snap.get("emails") or []
    if snap.get("source") != "google" and not mails and not any(s for s in (snap.get("sources") or []) if s != "local"):
        return _r("No mailbox is connected yet. Connect Gmail or Outlook in the Connections Hub.", "thor", "connections", "inbox")
    if not mails:
        return _r("No new mail.", "thor", intent="inbox")
    who = lambda m: re.sub(r"\s*<.*?>|@\S+", "", m.get("sender") or "").strip(' "') or "an unknown sender"
    prio = [m for m in mails if m.get("priority") == "priority"]
    line = f"{len(mails)} message{'s' if len(mails) != 1 else ''} in view" + (f", {len(prio)} marked priority. First: {prio[0]['subject']}, from {who(prio[0])}." if prio else f". Newest: {mails[0]['subject']}, from {who(mails[0])}.")
    return _r(line, "thor", "agenda", "inbox")


_KIND = {"earthquake": r"quake", "flood": r"flood", "cyclone": r"cyclone|hurricane|typhoon", "storm": r"storm", "wildfire": r"fire", "volcano": r"volcan", "landslide": r"landslide", "tsunami": r"tsunami"}


async def _hazards(ctx, ask):
    import disaster
    d = ctx.get("disaster")
    if d is None:
        return None
    if ask.when not in (None, "now", "today"):
        return None                                            # hazards to come are a matter for the agent and the forecast
    if not disaster.known(ctx):
        return _r(disaster.gap(ctx), "hawkeye", "disaster", "hazards")
    snap = d.snapshot()
    kinds = [k for k, rx in _KIND.items() if re.search(rx, ask.text)]
    items = [i for i in snap["items"] if i["category"] == "physical" and not i.get("muted") and (not kinds or any(re.search(_KIND[k], f"{i['type']} {i['title']}".lower()) for k in kinds))]
    what = {"earthquake": "earthquakes", "flood": "floods", "cyclone": "cyclones", "storm": "storms", "wildfire": "wildfires", "volcano": "volcanoes", "landslide": "landslides", "tsunami": "tsunamis"}
    name = " or ".join(what[k] for k in kinds) if kinds else "hazards"
    near = [i for i in items if i.get("near")]
    loc = (snap.get("location") or {}).get("label")
    line = (f"{len(near)} within {snap['near_km']} km of you: " + "; ".join(f"{i['title']}, {i['distance_km']} km away" for i in near[:3]) + "." if near else
            f"No {name} within {snap['near_km']} km of you." if loc else "I don't know where you are, so I can't say what is near you.")
    if not ask.here:
        line += f" Worldwide: {len(items)} in the feeds, the most serious: {items[0]['title']}." if items else f" No {name} in the feeds worldwide."
    return _r(f"{line} {snap.get('gap') or ''}".strip(), "hawkeye", "disaster", "hazards")


async def hazards(ctx, near=False) -> dict:
    return await _hazards(ctx, Ask("hazards", "hazards", here=near))


async def _services(ctx, ask):
    d = ctx.get("disaster")
    rows = ((getattr(d, "cache", {}) or {}).get("status") or {}).get("services") or []
    s = ask.text
    alias = {"chatgpt": "openai", "anthropic": "claude"}
    asked = [alias.get(w, w) for w in words(s) if w in ("github", "cloudflare", "openai", "chatgpt", "claude", "anthropic", "discord", "zoom", "reddit", "slack")]
    if not asked and "internet" in s and d is not None:
        io = d.cache.get("ioda") or {}
        if not io.get("last_ok"):
            return _r("The feed of internet outages doesn't answer right now, so I don't know.", "hawkeye", "disaster", "services")
        n = [i["title"].split("·")[-1].strip() for i in io.get("items") or []]
        return _r(f"Internet outage signals right now: {_and(n[:5])}{f' and {len(n) - 5} more' if len(n) > 5 else ''}." if n else "No country-wide internet outage is being measured right now.", "hawkeye", "disaster", "services")
    rows = [r for r in rows if r["name"].lower() in asked] if asked else rows
    if not rows:
        return _r(f"{'The status page of ' + asked[0].capitalize() if asked else 'The status pages'} didn't answer, so I don't know.", "hawkeye", "disaster", "services")
    bad = [r for r in rows if (r.get("severity") or 0) > 0]
    if asked:
        r = rows[0]
        return _r(f"{r['name']}: {r['description']}." if not bad else f"{r['name']} reports a problem: {r['description']}.", "hawkeye", "disaster", "services")
    return _r("Problems reported by " + _and([f"{r['name']} ({r['description']})" for r in bad]) + "." if bad else f"All {len(rows)} services BUCS watches report normal operation: {_and([r['name'] for r in rows])}.",
              "hawkeye", "disaster", "services")


async def _planes(ctx, ask):
    import radar
    r = ctx.get("radar")
    if r is None:
        r = ctx["radar"] = radar.Radar(ctx)
    return _r(r.summary_text(await r.snapshot(150)), "hawkeye", "radar", "radar", action={"name": "radar.report"})


async def _news(ctx, ask):
    items = list(getattr(ctx.get("news"), "recent", None) or [])
    if not items:
        return _r("No headlines have arrived yet; the feeds are asked every ten minutes.", "widow", intent="news")
    return _r("Top headlines: " + "; ".join(f"{a['title']} ({a['source']})" for a in items[:3]) + ".", "widow", "news", "news")


async def _threats(ctx, ask):
    t = ctx.get("threats")
    return _r(t.summary_text(), "widow", intent="threats") if t is not None else None


async def _sentinel(ctx, ask):
    s = ctx.get("doomsentinel")
    if s is None:
        return _r("DOOM Sentinel isn't loaded on this install.", "doom", intent="sentinel")
    if re.search(r"\bintegrity\b|\bcode\b", ask.text):
        try:
            await s.integrity()
        except Exception:
            pass
    return _r(s.summary(), "doom", "sentinel", "sentinel", action={"name": "sentinel.report"})


ANSWERS = {"time": _time, "date": _date, "sun": _weather, "air": _weather, "rain": _weather, "weather": _weather, "system": _system, "network": _network, "meeting": _meeting,
           "inbox": _inbox, "hazards": _hazards, "services": _services, "planes": _planes, "news": _news, "threats": _threats, "sentinel": _sentinel}


async def answer(ctx: dict, text: str) -> dict | None:
    """The instant answer, or None: the agent takes the question."""
    ask = understand(text)
    return await ANSWERS[ask.topic](ctx, ask) if ask else None


async def nearest(ctx: dict, text: str) -> dict | None:
    """Without any AI: what BUCS can read about the subject of a question it does not understand, and it says so."""
    s = split_when(clean(text))[2]
    if re.search(r"\b(?:safe|dangerous|risky)\b.*\b(?:outside|outdoors|out|drive|travel|walk|run|fly)\b|\balerts?\b|\bwarnings?\b", s):
        got = [r["say"] for r in (await ANSWERS["hazards"](ctx, Ask("hazards", "hazards", here=True)), await ANSWERS["weather"](ctx, Ask("weather", "weather"))) if r]
        return _r("No AI model is connected, so I can't judge that. What I can read: " + " ".join(got), target="disaster", intent="hazards") if got else None
    for name, (core, _) in TOPICS.items():
        if name in ("sun", "air", "rain", "weather", "hazards", "system", "network", "news", "meeting", "inbox", "threats") and re.search(core, s) and not re.search(r"\b(?:write|draft|send|compose|poem|story|joke)\b", s):
            r = await ANSWERS[name](ctx, Ask(name, {"system": " ".join(re.findall(core, s)), "meeting": "meetings"}.get(name, name)))
            if r:
                return {**r, "say": "No AI model is connected, so I can't answer that question itself. What I can read: " + r["say"]}
    return None
