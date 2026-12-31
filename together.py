"""TOGETHER (v10.8): every computer, phone, camera and smart device as one system, and one list of what they all do.

GET  /api/together/devices       every machine once, with what it told last and the buttons that really work for it
POST /api/together/same          "Is this the same machine?" answered at the PC
GET  /api/together/tasks         what runs, what waits, what is done, and which device started it
POST /api/together/tasks/stop    exactly one of them

It stores nothing about the devices: it joins what FLEET (fleet.py), MOBILE COMMAND (phonecard.py), DEVICE MESH and DEVICES (devicemesh.py, devices.py) and
Tailscale know. Only the operator's own answers to "is this the same machine?" are kept, in .update/together.json.
No address, token or serial number leaves this file. A figure that nobody told stays None: the page shows "–", never 0.
Two devices are joined by themselves only when their Tailscale address is the same. The same name alone is a question to the operator.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import nethttp
import rights

FILE = Path(__file__).parent / ".update" / "together.json"
TAIL_S, OLD_S = 45, 600                                          # how long Tailscale's list is kept; a figure older than this is told with its age
_SALT = secrets.token_bytes(12)                                  # ids made from addresses can't be turned back
LOW_BAT, FULL_DISK = 15, 90


def tag(kind: str, what) -> str:
    return kind + ":" + hashlib.sha256(_SALT + str(what).encode()).hexdigest()[:12]


def _norm(name) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name or "").lower().split(".")[0])


def num(v):
    return round(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


class Together:
    def __init__(self, state: dict, store: Path | None = None, peers=None, now=time.time) -> None:
        self.state, self.store, self.now = state, store or FILE, now
        self._look = peers                                       # async () -> pairing.tailnet's answer; tests give their own
        self.tail, self.tail_ts, self.busy = {}, 0.0, None
        self.where: dict[str, str] = {}                          # phone id -> the address it spoke from last (never shown)
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        self.pairs = {k: [p for p in d.get(k) or [] if isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p)][-60:] for k in ("same", "apart")}

    # ── Tailscale: asked in the background, never while somebody waits ──
    async def refresh(self) -> None:
        if self._look is None:
            import pairing
            self._look = pairing.look
        try:
            self.tail = await self._look() or {}
        except Exception:
            self.tail = {}
        self.tail_ts = self.now()

    def fresh(self) -> None:
        if self.now() - self.tail_ts > TAIL_S and (self.busy is None or self.busy.done()):
            try:
                self.busy = asyncio.get_running_loop().create_task(self.refresh())
            except RuntimeError:
                pass

    async def ready(self) -> None:
        """Before a question is answered: what Tailscale says now, if it says it within three seconds."""
        self.fresh()
        if self.busy is not None and not self.busy.done() and self.now() - self.tail_ts > 120:
            try:
                await asyncio.wait_for(asyncio.shield(self.busy), 3)
            except asyncio.TimeoutError:
                pass

    # ── the parts ──
    def _parts(self) -> list[dict]:
        st, out = self.state, []
        fl = st.get("fleet")
        for n in (fl.snapshot().get("nodes") or []) if fl else []:
            p, o = n.get("power") or {}, n.get("ollama") or {}
            out.append({"id": "node:" + str(n.get("node_id")), "where": "fleet", "kind": "pc" if n.get("is_local") else "computer", "name": n.get("name") or "computer",
                        "state": {"online": "on", "stale": "away"}.get(n.get("status"), "off"), "seen_s": n.get("last_seen_sec"), "cpu": num(n.get("cpu")), "mem": num(n.get("mem")), "disk": num(n.get("disk")),
                        "gpu": num(n.get("gpu")), "battery": num(p.get("percent")) if p.get("present") else None, "charging": bool(p.get("plugged")) if p.get("present") else None,
                        "os": str(n.get("platform") or "")[:40], "models": [str(m) for m in o.get("models") or []] if o.get("available") else [], "ip": n.get("ip") or ""})
        cards = st.get("phone_cards")
        auth = (st.get("talk_ctx") or {}).get("auth")
        for p in auth.phone_list() if auth and cards else []:
            c = cards.card(p["id"])
            out.append({"id": "phone:" + p["id"], "where": "phone", "kind": "phone", "name": p["name"], "state": "on" if c["live"] else "away", "seen_s": c["heard_s"] if c["heard_s"] is not None else p["seen_min"] * 60,
                        "battery": c["battery"], "charging": c["charging"] if c["battery"] is not None else None, "net": c["net"], "disk": c.get("disk"), "mem": c.get("mem"),
                        "control": p["control"], "ring": bool(c["may_ring"] and c["live"]), "rings": c["ring"], "ip": self.where.get(p["id"], "")})
        mesh = st.get("mesh")
        for c in list(getattr(mesh, "cams", {}).values()):
            s = mesh.cam_status.get(c["id"]) or {}
            out.append({"id": tag("cam", c["id"]), "where": "mesh", "kind": "camera", "name": "camera" if c["name"] == (urlsplit(str(c.get("url") or "")).hostname or "")[:40] else c["name"], "state": {True: "on", False: "off"}.get(s.get("online"), "unknown"), "seen_s": None})
        import devices
        for d in list(devices._devices.values()):
            p = devices.public(d)
            s = p.get("status") or {}
            out.append({"id": tag("dev", d["id"]), "where": "devices", "kind": "smart", "name": d.get("name") or p.get("label") or "device", "state": {True: "on", False: "off"}.get(s.get("online"), "unknown"),
                        "seen_s": None, "label": str(p.get("label") or "").split(" (")[0][:40], "control": bool(p.get("control")), "dev": d["id"], "controls": p.get("controls") or []})
        for p in devices.pc_public():
            out.append({"id": tag("own", p["id"]), "where": "devices", "kind": "screen", "name": p["name"], "state": "on", "seen_s": None, "label": "This PC", "control": p["control"], "dev": p["id"], "controls": p["controls"]})
        old = self.now() - self.tail_ts > 120                     # what Tailscale said long ago is no news
        for p in self.tail.get("peers") or []:
            out.append({"id": tag("tail", p["id"]), "where": "tailscale", "kind": p["kind"], "name": p["name"], "state": "unknown" if old else "on" if p["online"] else "off", "seen_s": None, "os": p["os"], "ips": p["ips"]})
        return out

    # ── each machine once ──
    def machines(self) -> tuple[list[dict], list[dict]]:
        import pairing
        self.fresh()
        parts, groups = self._parts(), []
        same = {tuple(sorted(p)) for p in self.pairs["same"]}
        apart = {tuple(sorted(p)) for p in self.pairs["apart"]}
        key = {p["id"]: self.stable(p) for p in parts}

        def told(a, b, pairs):
            return tuple(sorted((key[a["id"]], key[b["id"]]))) in pairs

        for p in parts:
            home = None
            for g in groups:
                if any(told(p, q, apart) for q in g):
                    continue
                if any(told(p, q, same) or p.get("ips") and q.get("ip") and pairing.same(q["ip"], p["ips"]) or q.get("ips") and p.get("ip") and pairing.same(p["ip"], q["ips"]) for q in g):
                    home = g
                    break
            if home is None:
                groups.append([p])
            else:
                home.append(p)
                if home[0]["where"] == "phone" and p["where"] == "tailscale" and not told(p, home[0], same):      # proven by the address once: after a restart nobody knows the address until the phone speaks
                    self.pairs["same"].append(sorted((key[p["id"]], key[home[0]["id"]])))
                    self.save()
        out, ask = [], []
        for g in groups:
            first = g[0]                                         # the richest one: fleet, then phone, comes first in _parts
            m = {k: next((q[k] for q in g if q.get(k) not in (None, "", [])), None) for k in ("battery", "charging", "disk", "mem", "cpu", "gpu", "net", "os", "label", "control", "models", "ring", "rings", "dev", "controls")}
            live = [q["state"] for q in g if q["where"] != "tailscale"] or [first["state"]]
            m.update(id=first["id"], name=first["name"], kind=first["kind"], seen_s=first["seen_s"], state=next((s for s in ("on", "away", "off") if s in live), "unknown"),
                     parts=[q["where"] for q in g], agent=any(q["where"] in ("fleet", "phone", "mesh", "devices") for q in g), keys=[key[q["id"]] for q in g])
            out.append(m)
        for i, a in enumerate(out):                              # the same name, but nobody proved it is the same machine: the operator knows
            for b in out[i + 1:]:
                if a["kind"] in ("pc", "computer", "phone") and b["kind"] in ("computer", "phone") and a["parts"][0] != b["parts"][0] and _norm(a["name"]) and _norm(a["name"]) == _norm(b["name"]) \
                        and not any(tuple(sorted((x, y))) in apart for x in a["keys"] for y in b["keys"]):
                    ask.append({"a": a["id"], "b": b["id"], "name": a["name"], "parts": [a["parts"][0], b["parts"][0]]})
        order = {"pc": 0, "screen": 1, "computer": 2, "phone": 3, "camera": 4, "smart": 5}
        out.sort(key=lambda m: (order.get(m["kind"], 9), m["state"] != "on", str(m["name"]).lower()))
        return out, ask[:3]

    @staticmethod
    def stable(p: dict) -> str:
        """The same after a restart, unlike the ids that the page gets; without an address in it."""
        return p["id"] if p["where"] in ("fleet", "phone") else p["where"] + ":" + _norm(p["name"])

    def answer(self, a: str, b: str, yes: bool) -> dict:
        ms, _ = self.machines()
        ka, kb = (next((m["keys"][0] for m in ms if m["id"] == x), None) for x in (a, b))
        if not ka or not kb or ka == kb:
            return {"ok": False, "error": "one of them is no longer there"}
        pair = sorted((ka, kb))
        for k in self.pairs:
            self.pairs[k] = [p for p in self.pairs[k] if sorted(p) != pair]
        self.pairs["same" if yes else "apart"].append(pair)
        self.save()
        return {"ok": True}

    def save(self) -> None:
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            t = self.store.with_suffix(".tmp")
            t.write_text(json.dumps(self.pairs), encoding="utf-8")
            t.replace(self.store)
        except OSError:
            pass

    # ── what leaves this file ──
    def public(self, full: bool) -> dict:
        ms, ask = self.machines()
        out, n = [], 0
        for m in ms:
            low = [w for w, bad in (("battery low", m["state"] == "on" and m["battery"] is not None and m["battery"] <= LOW_BAT and not m["charging"]), ("disk nearly full", (m["disk"] or 0) >= FULL_DISK), ("offline", m["state"] == "off" and m["agent"])) if bad]
            d = {k: m[k] for k in ("id", "name", "kind", "state", "seen_s", "battery", "charging", "disk", "mem", "cpu", "gpu", "net", "os", "label", "control", "rings")}
            d.update(models=len(m["models"] or []), parts=m["parts"], look=low, can=self.can(m), dev=m.get("dev"), controls=m.get("controls") or [])
            if not full:
                d.update(dev=None, controls=[])
                n += m["kind"] == "phone"
                d = {**d, "can": [], "net": None, **({"id": f"phone:{n}", "name": "a phone" if n == 1 else f"phone {n}", "battery": None, "charging": None, "disk": None, "mem": None, "rings": "", "look": []} if m["kind"] == "phone" else {})}
            out.append(d)
        import devices
        known = {d.get("host") for d in devices._devices.values()}
        found = sum(1 for i in devices._discovery.get("items", []) if i.get("host") not in known)
        return {"ok": True, "full": full, "devices": out, "ask": ask if full else [], "found": found, "tailscale": bool(self.tail.get("ok")),
                "totals": {"all": sum(d["kind"] != "screen" for d in out), "on": sum(d["state"] == "on" and d["kind"] != "screen" for d in out), "off": sum(d["state"] == "off" for d in out), "look": sum(bool(d["look"]) for d in out)}}

    @staticmethod
    def can(m: dict) -> list[dict]:
        """Only what works now: a word the page and the app know ("ring", "send", "go") or a sentence that BUCS understands."""
        if m["kind"] == "phone" and "phone" in m["parts"]:
            on = m["rings"] in ("asked", "ringing")
            return ([{"label": "STOP RINGING" if on else "RING IT", "do": "hush" if on else "ring", "id": m["id"][6:]}] if m["ring"] or on else []) + [{"label": "SEND TO IT", "do": "send", "id": m["id"][6:]}]
        if m["kind"] == "pc":
            return [{"label": "LOCK IT", "say": "lock the computer"}, {"label": "HOW IS IT?", "say": "how is my computer doing?"}]
        if m["kind"] == "camera":
            return [{"label": "SEE IT", "do": "go", "id": "mesh"}]
        if m["kind"] in ("smart", "screen"):
            import devspeak
            return devspeak.sentences(m, devspeak.all_devices()) + [{"label": "ALL ITS BUTTONS" if m.get("controls") else "OPEN", "do": "go", "id": "devices"}]
        return [{"label": "CONNECT IT", "do": "go", "id": "fleet"}] if m["parts"] == ["tailscale"] and m["kind"] == "computer" else []


def get(state: dict) -> Together:
    if "together" not in state:
        state["together"] = Together(state)
    return state["together"]


# ═══ ASK ALL MY DEVICES ═══════════════════════════════════════════════════════
KIND = [("phone", r"phones?|mobiles?"), ("computer", r"computers?|pcs?|laptops?|machines?"), ("camera", r"cameras?"), ("smart", r"smart (?:devices?|things?)"), ("", r"devices?|(?:every|any)thing|gadgets?")]
_K = "(?:" + "|".join(p for _, p in KIND) + ")"
_MY = r"(?:of )?(?:all )?(?:(?:of )?(?:my|our|the|your) )?(?:connected |linked )?"
_LEAD = r"^(?:(?:please|jarvis|bucs|sidekick|hey|and|so|can you tell me|tell me|show me|check)[ ,]+)*"
_ASKS = [("battery", re.compile(_LEAD + rf"(?:which|what)(?: one)? {_MY}(?P<k>{_K}) (?:is|are|has|have|needs?|must) (?:running |the |a |to be |getting )*(?:(?:low|lowest|least|less|little|empty|weak)(?: on| in)?(?: the)? ?(?:battery|power|charge)|charg(?:ed|ing)|(?:battery|charge) (?:is )?(?:low|lowest))(?: (?:left|now|right now))?[ ?.!]*$", re.I)),
         ("batteries", re.compile(_LEAD + rf"(?:how (?:is|are)|what(?:'s| is| are)) (?:the )?batter(?:y|ies)(?: levels?)? (?:of|on|in|for) {_MY}(?P<k>{_K})[ ?.!]*$", re.I)),
         ("space", re.compile(_LEAD + rf"(?:which|what)(?: one)? {_MY}(?P<k>{_K}) (?:has|have|with|got) (?:got )?(?:the )?(?P<w>most|least|more|less|little|enough) (?:free |empty )?(?:disk |storage |hard drive )?(?:space|storage|disk|room)(?: (?:left|free|available))*[ ?.!]*$", re.I)),
         ("full", re.compile(_LEAD + rf"(?:is|are) (?:the |a |any )?(?:disk|drive|storage)s? (?:of|on|in) (?:any|one) {_MY}(?P<k>{_K}) (?:nearly |almost |getting )?full[ ?.!]*$|" + _LEAD + rf"(?:which|what) {_MY}(?P<k2>{_K}) (?:is|are) (?:nearly |almost |getting )*(?:full|out of (?:space|storage))[ ?.!]*$", re.I)),
         ("load", re.compile(_LEAD + rf"(?:which|what)(?: one)? {_MY}(?P<k>{_K}) (?:is|are|works?|has|have) (?:working )?(?:the )?(?P<w>busiest|hardest|most busy|least busy|idle|busy|free)(?: (?:now|right now|at the moment))?[ ?.!]*$", re.I)),
         ("off", re.compile(_LEAD + rf"(?:(?:which|what)(?: of)? {_MY}(?P<k>{_K}) (?:is|are) (?:offline|off|not (?:connected|online|reachable)|disconnected|away|missing)|what(?:'s| is) offline|is (?:any|one) {_MY}(?P<k2>{_K}) (?:offline|disconnected))(?: (?:now|right now))?[ ?.!]*$", re.I)),
         ("on", re.compile(_LEAD + rf"(?:which|what|how many)(?: of)? {_MY}(?P<k>{_K}) (?:is|are|do i have) ?(?:online|on|connected|awake|linked|there|reachable|in the mesh)?(?: (?:now|right now))?[ ?.!]*$", re.I)),
         ("model", re.compile(_LEAD + rf"(?:where (?:does|is|can)|(?:which|what) {_MY}(?P<k>{_K}) (?:runs?|has|have|is running)) (?:the |my )?(?:model )?(?P<m>(?:llama|qwen|gemma|mistral|phi|deepseek|gpt-oss)[\w.:-]*)(?: (?:run|running|installed))?[ ?.!]*$", re.I)),
         ("all", re.compile(_LEAD + rf"(?:how (?:is|are) (?:all (?:of )?|every one of )?(?:my |our )?(?:connected |linked )?(?P<k>devices|computers|phones|machines|laptops|gadgets)(?: doing| today| now)?|(?:status|state|report|overview) (?:of|on|about) all (?:of )?(?:my |our )?(?P<k2>devices|computers|phones|machines))[ ?.!]*$", re.I))]


def understand(text: str) -> dict | None:
    q = re.sub(r"\s+", " ", (text or "").replace("\u2019", "'")).strip()
    if len(q) > 110:
        return None
    for what, p in _ASKS:
        if m := p.match(q):
            g = m.groupdict()
            w = (g.get("k") or g.get("k2") or "devices").lower()
            return {"what": what, "kind": next((k for k, r in KIND if re.fullmatch(r, w)), ""), "how": (g.get("w") or "").lower(), "model": (g.get("m") or "").lower()}
    return None


def _ands(xs: list[str], most: int = 4) -> str:
    xs, more = xs[:most], len(xs) - most
    if more > 0:
        return ", ".join(xs) + f" and {more} more"
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _aged(m: dict) -> str:
    s = m.get("seen_s")
    if m["state"] == "on" and (s is None or s < OLD_S) or s is None:
        return ""
    return f" ({'%d minutes' % max(1, round(s / 60)) if s < 5400 else '%d hours' % round(s / 3600) if s < 172800 else '%d days' % round(s / 86400)} ago)"


NAMES = {"phone": ("phone", "phones"), "computer": ("computer", "computers"), "camera": ("camera", "cameras"), "smart": ("smart device", "smart devices"), "screen": ("screen of this PC", "screens of this PC"), "": ("device", "devices")}


def tell(want: dict, ms: list[dict]) -> dict:
    """The answer from what is known now, in one or two sentences, and the devices it is about. Nothing is guessed: who told nothing is named."""
    k = want["kind"]
    ms = [m for m in ms if m["kind"] != "screen"]              # the screens of this PC are part of it, not devices to count
    ms = [m for m in ms if not k or m["kind"] == k or k == "computer" and m["kind"] == "pc"]
    one, many = NAMES[k]
    if not ms:
        return {"say": f"I know no {one} yet.", "ids": []}

    def out(say, xs):
        return {"say": say, "ids": [m["id"] for m in xs]}
    w = want["what"]
    if w in ("battery", "batteries"):
        have = sorted([m for m in ms if m["battery"] is not None], key=lambda m: m["battery"])
        quiet = [m["name"] for m in ms if m["battery"] is None and m["kind"] == "phone" and m["agent"] and not m.get("hidden")]
        rest = f" {_ands(quiet)} {'has' if len(quiet) == 1 else 'have'} not told me." if quiet else ""
        rest += " What your phones told is shown only to a device with FULL CONTROL." if any(m.get("hidden") for m in ms) else ""
        if not have:
            return out(f"None of your {many} has told me its battery." if not rest else rest.strip(), [])
        said = [f"{m['name']} {m['battery']} percent{' and charging' if m['charging'] else ''}{_aged(m)}" for m in have]
        if w == "batteries":
            return out(_ands(said) + "." + rest, have)
        low = [m for m in have if m["battery"] <= 20 and not m["charging"]]
        m = have[0]
        first = f"{m['name']} has the lowest: {m['battery']} percent{', and it is charging' if m['charging'] else ''}{_aged(m)}." if len(have) > 1 else f"{m['name']} has {m['battery']} percent{' and is charging' if m['charging'] else ''}{_aged(m)}. It is the only one that told me."
        others = [x for x in low if x is not m]                    # the lowest may be on the charger; then the next one is the one that needs it
        more = _ands([x["name"] + " with " + str(x["battery"]) + " percent" for x in others])
        more = "" if not others else f" Also low: {more}." if m in low else f" {more} needs the charger." if len(others) == 1 else f" These need the charger: {more}."
        return out(first + (" That is not low." if len(have) > 1 and m["battery"] > 20 else "") + more + rest, low or have[:1])
    if w in ("space", "full"):
        have = sorted([m for m in ms if m["disk"] is not None], key=lambda m: m["disk"])
        if not have:
            return out(f"None of your {many} has told me about its disk.", [])
        if w == "full":
            bad = [m for m in have if m["disk"] >= FULL_DISK]
            return out(_ands([f"{m['name']} is {m['disk']} percent full" for m in reversed(bad)]) + "." if bad else f"No. The fullest is {have[-1]['name']} with {have[-1]['disk']} percent used.", bad or have[-1:])
        m = have[-1] if want["how"] in ("least", "less", "little") else have[0]
        return out(f"{m['name']}: {100 - m['disk']} percent of its disk is free{_aged(m)}." + (f" I compared {len(have)} {many}." if len(have) > 1 else " It is the only one that told me."), [m])
    if w == "load":
        have = sorted([m for m in ms if m["cpu"] is not None and m["state"] == "on"], key=lambda m: m["cpu"])
        if not have:
            return out(f"None of your {many} tells me its load now.", [])
        m = have[0] if want["how"] in ("least busy", "idle", "free") else have[-1]
        return out(f"{m['name']}: its processor is at {m['cpu']} percent." + ("" if len(have) > 1 else " It is the only one that tells me."), [m])
    if w == "model":
        have = [m for m in ms if any(want["model"] in x.lower() for x in m["models"] or [])]
        return out(f"{want['model'].capitalize()} is on {_ands([m['name'] for m in have])}." if have else f"I see {want['model'].capitalize()} on none of your {many}.", have)
    off, away, on = ([m for m in ms if m["state"] == s] for s in ("off", "away", "on"))
    gone = [m for m in off + away if m["agent"]]
    if w == "off" and not gone:
        unk, known = [m for m in ms if m["state"] == "unknown"], [m for m in on if m["agent"]]
        if unk:
            return out(f"I have not reached {_ands([m['name'] for m in unk])} yet, so I can't tell." + (f" The other {'one is' if len(known) == 1 else str(len(known)) + ' are'} connected." if known else ""), unk)
        if not known:
            return out(f"None of your {many} is linked with BUCS itself, so I can't tell.", [])
    if w == "off":
        return out(f"{_ands([m['name'] + _aged(m) for m in gone])} {'is' if len(gone) == 1 else 'are'} not connected now." if gone else f"All your {many} that BUCS works with are connected.", gone)
    if w == "on":
        return out(f"{len(on)} of {len(ms)} {many if len(ms) != 1 else one} {'is' if len(on) == 1 else 'are'} connected" + (f": {_ands([m['name'] for m in on], 6)}." if on else "."), on)
    trouble = [f"{m['name']} is {'low on battery with %d percent' % m['battery'] if m['battery'] is not None and m['battery'] <= LOW_BAT and not m['charging'] else 'nearly full with %d percent of its disk used' % m['disk']}"
               for m in ms if m["state"] == "on" and (m["battery"] is not None and m["battery"] <= LOW_BAT and not m["charging"] or (m["disk"] or 0) >= FULL_DISK)]
    return out(f"{len(on)} of {len(ms)} {many if len(ms) != 1 else one} {'is' if len(on) == 1 else 'are'} connected." + (f" {_ands(trouble)}." if trouble else " None of them needs you now." if on else "")
               + (f" Not here: {_ands([m['name'] for m in gone])}." if gone else ""), [m for m in ms if m["state"] == "on"])


def veiled(ms: list[dict]) -> list[dict]:
    """For a caller without the right to act: phones have no name and no figures."""
    out, n = [], 0
    for m in ms:                                                   # the same numbers as in public(False), so an answer fits the page
        n += m["kind"] == "phone"
        out.append({**m, "id": f"phone:{n}", "name": "a phone" if n == 1 else f"phone {n}", "battery": None, "charging": None, "disk": None, "mem": None, "hidden": True} if m["kind"] == "phone" else m)
    return out


# ═══ SHARED TASKS ═════════════════════════════════════════════════════════════
def _by(state: dict, dev) -> dict:
    """Who started it: a phone's own name, or this PC."""
    i, name = dev if isinstance(dev, (tuple, list)) and len(dev) == 2 else ("", "")
    return {"id": i or "pc", "name": name or "THIS PC"}


def tasks(state: dict, who: str, full: bool) -> dict:
    import connection
    import sidekick
    eng, cu, sw = state.get("engine"), state.get("computeruse"), state.get("swarm")
    active = getattr(eng, "active", {}) or {}
    t = getattr(cu, "task", None)
    dev = {**{i: c.dev for i, c in active.items() if hasattr(c, "dev")}, "cu": (t or {}).get("dev"), "swarm": (sw.runs[0].get("dev") if getattr(sw, "runs", None) else None)}
    run = []
    for w in connection.work(state):
        if w.get("ended") is not None:
            continue
        by = _by(state, dev[w["id"]]) if w["id"] in dev else {"id": "", "name": ""}      # AI CORE and add-ons do not say who started them
        run.append({"id": f"cu:{t['id']}" if w["id"] == "cu" else f"swarm:{sw.runs[0].get('id', '')}" if w["id"] == "swarm" else w["id"], "kind": w["kind"], "title": w["title"], "private": w.get("private", ""), "state": w["state"], "line": w["line"],
                    **{k: w[k] for k in ("n", "max", "pct") if w.get(k) is not None}, "from": by, "started": w["started"], "can": ["stop"] if w["kind"] in ("SCREEN", "BROWSER", "SWARM", "ANSWER") else []})
    done = [{"id": c.id, "kind": "ANSWER", "title": connection.said(state, c), "ok": c.stage == "done", "line": (c.reply or c.error or "")[:240] if rights.hears(state, getattr(c, "private", "")) else "", "private": getattr(c, "private", ""), "agent": c.handled_by or c.agent or "", "from": _by(state, getattr(c, "dev", None)), "ended": c.wall}
            for c in list(getattr(eng, "recent", []))[::-1] if c.text][:14]
    if t and t.get("ended"):
        done.append({"id": f"cu:{t['id']}", "kind": "SCREEN", "title": t["task"][:200], "ok": t["status"] in ("done", "completed"), "line": (t["summary"] or t["error"] or "")[:240], "agent": "stark", "from": _by(state, t.get("dev")), "ended": t["ended"]})
    for r in list(getattr(sw, "runs", []))[1 if getattr(sw, "busy", False) else 0:4]:
        done.append({"id": f"swarm:{r.get('id', '')}", "kind": "SWARM", "title": str(r.get("goal", ""))[:200], "ok": r.get("status") == "done", "line": str(r.get("answer") or r.get("summary") or r.get("status") or "")[:240], "agent": "bob", "from": _by(state, r.get("dev")), "ended": r.get("finished") or r.get("started")})
    done.sort(key=lambda d: -(d["ended"] or 0))
    p = sidekick.pending(state, 86400)
    wait = [{**p, "can": ["answer"] if p["kind"] == "question" else ["yes", "no"]}] if p else []
    out = {"ok": True, "full": full, "running": run, "waiting": wait, "done": done[:16]}
    if not full:                                                 # only its own; of the others the number, and no question that it may not answer
        mine = [r for r in run if r["from"]["id"] == who]
        out.update(running=mine, waiting=[], done=[d for d in done if d["from"]["id"] == who], others=len(run) - len(mine), waits=len(wait))
    return out


async def stop(state: dict, i: str) -> dict:
    """Exactly this one. An old id never stops what came after it."""
    eng, cu, sw = state.get("engine"), state.get("computeruse"), state.get("swarm")
    if i.startswith("cu:"):
        t = getattr(cu, "task", None)
        ok = bool(t and t["id"] == i[3:] and t["ended"] is None and cu.control("stop", "SHARED TASKS").get("ok"))
    elif i.startswith("swarm:"):
        ok = bool(getattr(sw, "busy", False) and sw.runs and str(sw.runs[0].get("id", "")) == i[6:] and sw.stop())
    else:
        ok = bool(eng and i in eng.active and await eng.cancel(i, reason="SHARED TASKS"))
    return {"ok": ok} if ok else {"ok": False, "error": "it does not run any more"}


def buttons(items: list) -> list[dict]:
    """What a section offers, as a phone can show it: no headings, clocks and doubles, none of the small tools that every section has."""
    out, seen = [], {"ask", "say it", "copy", "focus", "lens", "refresh"}
    for x in items:
        name = str(x.get("name") or "")
        label = re.sub(r"\s+", " ", re.sub(r"[^\w\s&/+×%?!.,:'“”()·-]", " ", name)).strip(" ·:,.-")
        if len(re.findall(r"[^\W\d_]", label)) < 2 or len(label) > 34 or len(re.findall(r"\d+", label)) > 2 or label.lower() in seen or x.get("kind") not in ("button", "switch", "list", "field"):
            continue
        seen.add(label.lower())
        out.append({"name": name, "label": label, **{k: x[k] for k in ("kind", "on", "options") if k in x}})
    return out[:30]


# ═══ routes ═══════════════════════════════════════════════════════════════════
class Same(BaseModel):
    a: str = Field("", max_length=80)
    b: str = Field("", max_length=80)
    yes: bool = False


class One(BaseModel):
    id: str = Field("", max_length=80)


class Said(BaseModel):
    q: str = Field("", max_length=200)


class Press(BaseModel):
    section: str = Field("", max_length=40)
    do: str = "press"
    name: str = Field("", max_length=120)
    text: str = Field("", max_length=2000)
    sure: bool = False


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    get(st)

    def full(request: Request) -> bool:
        return bool((ctx.get("hands") or ctx["host_only"])(request) and ctx["commander"]())

    @r.get("/api/together/devices")
    async def devices_():
        return nethttp.quick_json(get(st).public(rights.origin()["full"]))

    @r.post("/api/together/same")
    async def same(req: Same, request: Request):
        if not ctx["host_only"](request) or not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "that is answered at the PC"}, status_code=403)
        return get(st).answer(req.a, req.b, req.yes)

    @r.post("/api/together/ask")
    async def ask(req: Said, request: Request):
        """The box of ALL DEVICES. It only reads. What it does not know is an ordinary question for the agents."""
        w = understand(req.q)
        if w is None:
            return {"ok": False, "agent": True}
        await get(st).ready()
        ms, _ = get(st).machines()
        return {"ok": True, **tell(w, ms if full(request) else veiled(ms))}

    @r.get("/api/together/tasks")
    async def tasks_(request: Request):
        return nethttp.quick_json(tasks(st, rights.origin()["id"] or "pc", full(request)))

    # ── RUN IT ON MY PC: a page at the PC does it and says what came of it (dashhands.py). Not for sections about keys, rights and money ──
    def named(section: str) -> str:
        """The app sends the key of a section, a page the place on the dashboard ("trips" is the section "travel")."""
        import mobilesections
        return section if section in mobilesections.BY else next((k for k, v in mobilesections.BY.items() if v[3] == section), "")

    def far(request: Request, section: str):
        import dashhands
        import mobilesections
        section = named(section)
        if not full(request):
            return JSONResponse({"ok": False, "error": rights.CONTROL, "needs": "control"}, status_code=403)
        if not section:
            return JSONResponse({"ok": False, "error": "no such section"}, status_code=404)
        return JSONResponse({"ok": False, "error": dashhands.AT_PC}, status_code=403) if mobilesections.BY[section][3] in dashhands.PC_ONLY else None

    async def hands(section: str, do: str, name: str = "", text: str = "", sure: bool = False, wait: float = 7.0) -> dict:
        import dashhands
        import mobilesections
        h, go = dashhands.get(st), mobilesections.BY[named(section)][3]
        d = await h.ask(do, go, name, text, sure, wait)
        if d.get("gone") and st.get("show_dashboard"):            # no page is open at the PC: BUCS opens one, and then it is done there
            await asyncio.to_thread(st["show_dashboard"])
            for _ in range(5):
                await asyncio.sleep(1)
                d = await h.ask(do, go, name, text, sure, wait)
                if not d.get("gone"):
                    break
        return {k: d[k] for k in ("ok", "say", "error", "name", "needs", "items") if d.get(k) not in (None, "")}

    @r.get("/api/together/controls/{section}")
    async def controls(section: str, request: Request):
        if g := far(request, section):
            return g
        d = await hands(section, "list")
        return {**d, "items": buttons(d.get("items") or [])} if d.get("ok") else d

    @r.post("/api/together/show")
    async def show(req: Press, request: Request):
        if g := far(request, req.section):
            return g
        await ctx["audit"]("together.show", f"{req.section} from {rights.origin()['name'] or 'THIS PC'}")
        return await hands(req.section, "open")

    @r.post("/api/together/press")
    async def press(req: Press, request: Request):
        if g := far(request, req.section):
            return g
        if req.do not in ("press", "type", "enter", "choose", "on", "off"):
            return {"ok": False, "error": "press, type, enter, choose, on or off"}
        await ctx["audit"]("together.press", f"{req.section}: {req.do} {req.name[:60]} from {rights.origin()['name'] or 'THIS PC'}")
        return await hands(req.section, req.do, req.name, req.text, req.sure)

    @r.post("/api/together/tasks/stop")
    async def stop_(req: One):
        return await stop(st, req.id)
    return r
