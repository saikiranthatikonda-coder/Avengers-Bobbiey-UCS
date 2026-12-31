import asyncio
import json
import mimetypes
import os
import sys
import threading
import time

import httpx

import nethttp
nethttp.install()        # v9.4: one shared TLS context; a new httpx client used to block the event loop 250-420 ms
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.triggers.interval import IntervalTrigger
from dotenv import load_dotenv
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import browser
import intents
import connectivity
import pagefiles
import rights
from agenda import Agenda
from audit import Audit
from auth import SESSION_TTL, AuthManager
from billing import Billing
from web3mod import Web3Service
from agents import build_team
from brain import OWN_WORK, Brain
from decisions import DecisionEngine
from fleet import Fleet
from google_sync import GoogleCalendar
from hub import Hub
from insights import InsightsEngine
from knowledge import KnowledgeHub
from llm_local import LocalLLM
from local_brain import LocalBrain
from memory import OperatorMemory
from netspeed import NetMonitor
from realtime import Engine
from devagent import DevAgent
from commander_memory import CommanderMemory
from llm_providers import PRESETS, ProviderRegistry
from licensing import Licensing
from updater import Updater, request_exit
import agents as agents_mod
from orchestrator import Orchestrator
import peripherals
from productivity import Productivity
from roadmap import Roadmap
from routines import schedule_all
from services import NewsService, SystemMonitor
from shared_memory import TeamMemory
from threats import ThreatEngine
from tts import TTSPlayer
from voice import VoiceLoop
from weather import WeatherService
from atomicio import atomic_write_text

load_dotenv()

ROOT = Path(__file__).parent
STATIC = ROOT / "static"

state: dict = {}

# Phase 4 · authenticated remote access — the perimeter for 0.0.0.0 exposure.
AUTH = AuthManager()

LOOPBACK = ("127.0.0.1", "::1", "localhost")

# paths a remote client may reach WITHOUT a session (login surface + public
# marketing page; static assets are needed by the login page itself)
# /phone/twilio/: telephony webhooks reach BUCS through the owner's tunnel; phone.py verifies the
# provider signature on every request (HMAC), so no session is needed there.
PUBLIC_PATHS = ("/login", "/api/auth/login", "/api/auth/status", "/phone/twilio/",
                "/static/", "/sw.js", "/landing", "/api/waitlist", "/favicon.ico")


def _is_loopback(host: str | None) -> bool:
    return (host or "") in LOOPBACK


def _perimeter_event(kind: str, ip: str, path: str = "", why: str = "") -> None:
    """DOOM SENTINEL intrusion watch (doomsentinel.py) — records a refusal. Never raises, never
    blocks, never changes the perimeter's decision. Keeps IP, path (no query), reason, time only."""
    try:
        s = state.get("doomsentinel")
        if s is not None:
            s.record(kind, ip, path, why)
    except Exception:
        pass


def _authed(request: Request) -> bool:
    hdr = request.headers.get("authorization", "")
    if hdr.startswith("Bearer ") and AUTH.verify_api_token(hdr[7:].strip()):
        return True
    return AUTH.verify_session(request.cookies.get("bucs_session", "")) or AUTH.phone(request.cookies.get("bucs_phone", "")) is not None


@asynccontextmanager
async def lifespan(app: FastAPI):
    OWN_WORK.set(True)                        # whatever starts from here is BUCS's own work (brain.py); requests and orders are not
    hub = Hub()
    licensing = Licensing()                   # pay-to-use gate (licensing.py)
    state["licensing"] = licensing

    sysmon = SystemMonitor(hub)
    news = NewsService(api_key=os.getenv("NEWSAPI_KEY"), hub=hub)
    local_brain = LocalBrain(sysmon=sysmon, news=news)
    local_llm = LocalLLM(hub=hub)
    brain = Brain(claude_bin=os.getenv("CLAUDE_BIN", "claude"),
                  local_brain=local_brain, local_llm=local_llm)

    tts = TTSPlayer(hub=hub)
    if os.getenv("JARVIS_TTS", "1") != "0" and licensing.paid:
        if tts.start():
            tts.warm()                    # persistent speaker ready before first reply
            await hub.broadcast({"type": "log", "level": "info",
                                  "msg": "TTS subsystem online — agents will speak"})
        else:
            await hub.broadcast({"type": "log", "level": "warn",
                                  "msg": "TTS unavailable — no system speech engine found"})

    # Probe the LLM chain: claude CLI → local OpenAI-compatible endpoint → templates.
    mode = await brain.probe()
    if mode == "llm":
        await hub.broadcast({"type": "log", "level": "info",
                              "msg": "LLM brain online (claude CLI reachable)"})
    elif mode == "local-llm":
        await hub.broadcast({"type": "log", "level": "info",
                              "msg": f"local LLM brain online ({local_llm.model} @ {local_llm.base_url})"})
    else:
        await hub.broadcast({"type": "log", "level": "warn",
                              "msg": "LLM brain offline — running on local templates. "
                                     "Set CLAUDE_BIN in .env, or run Ollama and set LOCAL_LLM_URL."})
    if local_llm.available:
        await hub.broadcast({"type": "log", "level": "info",
                              "msg": f"insights engine: local LLM available ({local_llm.model})"})

    # restore the operator's brain choice across restarts (model_pref.json):
    # if they last picked a local/Ollama model, keep routing replies to it.
    if local_llm.pref_force_local and local_llm.available:
        brain.force_local = True
        await hub.broadcast({"type": "log", "level": "info",
                              "msg": f"brain restored → local model {local_llm.model} "
                                     "(Claude not used for replies)"})
    elif local_llm.pref_force_local and not local_llm.available:
        await hub.broadcast({"type": "log", "level": "warn",
                              "msg": "saved brain is a local model but the Ollama endpoint "
                                     "is offline — start Ollama and re-select, or replies "
                                     "fall back to Claude"})

    if not os.getenv("NEWSAPI_KEY"):
        await hub.broadcast({"type": "log", "level": "warn",
                              "msg": "News disabled — paste a NEWSAPI_KEY into .env "
                                     "(free at newsapi.org/register)"})

    weather = WeatherService(hub=hub)
    agenda = Agenda(hub=hub)
    # operator-edited dashboard state (world clocks, quick access, tasks, local events…)
    from corestore import CoreStore
    corestore = CoreStore(ROOT / "dashboard_store.json")
    state["corestore"] = corestore
    agenda.set_local_events(corestore.events())
    agenda.local_tasks = corestore.tasks()
    news.store = corestore
    gcal = GoogleCalendar(root=ROOT, hub=hub)
    if gcal.credentials_present():
        await hub.broadcast({"type": "log", "level": "info",
                              "msg": "Google credentials found — calendar sync armed "
                                     + ("(connected)" if gcal.token_present()
                                        else "(POST /api/calendar/connect to authorize)")})

    team_memory = TeamMemory(hub=hub)
    team = build_team(hub=hub, brain=brain, speaker=tts, local_brain=local_brain,
                      team_memory=team_memory)
    insights = InsightsEngine(hub=hub, sysmon=sysmon, news=news, agenda=agenda,
                              team=team, local_llm=local_llm, brain=brain, tts=tts)
    threats = ThreatEngine(hub=hub, sysmon=sysmon, news=news, agenda=agenda,
                           insights=insights, team=team)
    insights.threats = threats
    memory = OperatorMemory(hub=hub, brain=brain)
    insights.memory = memory
    productivity = Productivity(hub=hub, insights=insights, agenda=agenda,
                                memory=memory)
    orchestrator = Orchestrator(hub=hub, team=team, sysmon=sysmon,
                                threats=threats, agenda=agenda,
                                insights=insights, memory=memory,
                                productivity=productivity,
                                team_memory=team_memory)
    knowledge = KnowledgeHub(memory=memory, insights=insights, team=team,
                             threats=threats, agenda=agenda, news=news,
                             brain=brain, team_memory=team_memory)
    scheduler = schedule_all(team=team, news=news, sysmon=sysmon, hub=hub,
                             agenda=agenda, tts=tts,
                             insights=insights if os.getenv("JARVIS_INSIGHTS", "1") != "0" else None,
                             threats=threats, gcal=gcal, memory=memory,
                             orchestrator=orchestrator)
    voice = VoiceLoop(hub=hub, brain=brain, team=team,
                      services={"agenda": agenda, "threats": threats,
                                "insights": insights, "memory": memory}) \
        if os.getenv("JARVIS_VOICE") == "1" else None

    state.update({
        "hub": hub, "team": team, "brain": brain, "tts": tts,
        "sysmon": sysmon, "news": news, "scheduler": scheduler, "voice": voice,
        "local_brain": local_brain, "weather": weather, "agenda": agenda,
        "local_llm": local_llm, "insights": insights,
        "threats": threats, "gcal": gcal, "memory": memory,
        "productivity": productivity, "orchestrator": orchestrator,
        "knowledge": knowledge, "team_memory": team_memory,
    })
    try:
        local_brain.state = state          # DOOM's tick reads the cyber analyst + threat board
    except Exception:
        pass
    # Phase 4 · enterprise: audit trail + role-based command session
    state["auth"] = AUTH
    state["audit"] = Audit(hub=hub)
    state["rbac"] = {"role": "commander", "operator": _load_operators()[0]["name"]}
    await state["audit"].log("system.start", f"platform online — brain {mode}",
                             operator=state["rbac"]["operator"])
    # Phase 4 · multi-site fleet: token + registry + this host as a node
    # (created BEFORE decisions so the decision engine can reference it)
    state["fleet_token"] = _fleet_token()
    state["pair_code"] = _pairing_code()
    from node_probe import NodeProbe
    _self_probe = NodeProbe(name=os.getenv("JARVIS_NODE_NAME"))
    fleet = Fleet(hub=hub, local_id=_self_probe.node_id)
    state["fleet"] = fleet

    async def fleet_self_report():
        loop = asyncio.get_running_loop()
        sample = await loop.run_in_executor(None, _self_probe.sample)
        await fleet.ingest_and_notify(sample)
    scheduler.add_job(fleet_self_report, IntervalTrigger(seconds=8),
                      max_instances=1, coalesce=True)
    await fleet_self_report()   # register the host immediately at boot

    # Phase 5 · supervised decision support (+ fleet-wide autonomous ops)
    decisions = DecisionEngine(hub=hub, brain=brain, local_llm=local_llm,
                               threats=threats, agenda=agenda,
                               insights=insights, productivity=productivity,
                               orchestrator=orchestrator, audit=state["audit"],
                               tts=tts, fleet=fleet)
    state["decisions"] = decisions
    scheduler.add_job(decisions.tick, IntervalTrigger(seconds=45),
                      max_instances=1, coalesce=True)

    # Phase 6 · ecosystem: monetization + optional Web3 (both modular)
    state["billing"] = Billing(hub=hub)
    state["web3"] = Web3Service(hub=hub)

    state["roadmap"] = Roadmap(state)

    # Real-time interaction & action engine — the one command pipeline for
    # voice, text, UI and clap (realtime.py). Everything above plugs into it
    # through `state`, so later phases inherit it automatically.
    engine = Engine(state)
    state["engine"] = engine
    state["dev"] = DevAgent(state)            # JARVIS engineering mode (devagent.py)
    state["commander"] = CommanderMemory()    # long-form private operator profile
    state["providers"] = ProviderRegistry(brain, local_llm)   # LLM switch (llm_providers.py)
    state["providers"].hub = hub
    state["providers"].gate = licensing.allows                # cloud brains need the paid plan
    state["providers"]._apply()

    async def license_loop():                  # a licence expiring mid-run locks the brain too
        while True:
            try:
                state["providers"]._apply()
            except Exception:
                pass
            await asyncio.sleep(3600)
    license_task = asyncio.create_task(license_loop())
    agents_mod.COMMANDER["memory"] = state["commander"]
    agents_mod.COMMANDER["operator"] = state.get("memory")      # shared commander facts (v8.6)
    if voice is not None:
        voice.engine = engine

    # real internet measurements: latency/loss every 15 s, throughput on a slow
    # schedule (JARVIS_SPEEDTEST_MIN minutes, 0 = manual only) — see netspeed.py
    net = NetMonitor()
    state["net"] = net

    async def net_loop():
        speed_every = max(0.0, float(os.getenv("JARVIS_SPEEDTEST_MIN", "60"))) * 60
        next_speed = time.time() + 90 if speed_every else float("inf")
        while True:
            try:
                snap = await net.probe()
                if time.time() >= next_speed:
                    await net.speed_test()
                    snap = net.snapshot()
                    next_speed = time.time() + speed_every
                await hub.broadcast({"type": "net", **snap})
            except Exception:
                pass
            await asyncio.sleep(15)

    tasks: list = []

    async def start_runtime() -> None:
        """Agents, telemetry, voice and schedules. Runs at boot when licensed, or
        the moment a customer activates a key (no restart needed)."""
        if state.get("runtime_started"):
            return
        state["runtime_started"] = True
        OWN_WORK.set(True)                    # also when a licence is activated later, inside a request
        if os.getenv("JARVIS_TTS", "1") != "0" and not tts.enabled and tts.start():
            tts.warm()
        # named, restartable background tasks (the self-healing watchdog revives crashed ones)
        factories = {"network": net_loop, "telemetry": sysmon.run}
        if voice:
            factories["voice"] = voice.run
        state["runtime_factories"] = factories
        state["runtime_tasks"] = {n: asyncio.create_task(f()) for n, f in factories.items()}
        # boot jobs (first Google sync, briefings) are timed "N s after boot"; if the
        # runtime starts later than that (slow boot, licence activated later) run
        # them late instead of silently skipping to the next interval
        for job in scheduler.get_jobs():
            job.modify(misfire_grace_time=None)
        scheduler.start()
        await hub.broadcast({
            "type": "system", "event": "online",
            "msg": f"JARVIS online — brain mode: {mode.upper()}. All agents engaged.",
        })
    state["start_runtime"] = start_runtime
    if licensing.paid:
        await start_runtime()

    updater = Updater()
    state["updater"] = updater

    async def update_loop():
        await asyncio.sleep(25)
        updater.mark_healthy()                 # booted cleanly → disarm automatic rollback
        await asyncio.sleep(35)
        while True:                            # look for a newer signed release twice a day
            snap = await updater.check()
            if snap.get("available"):
                await hub.broadcast({"type": "update", **snap})
            await asyncio.sleep(12 * 3600)
    tasks.append(asyncio.create_task(update_loop()))
    tasks.append(asyncio.create_task(_place_loop()))

    from selfheal import SelfHeal
    state["selfheal"] = SelfHeal(state)
    tasks.append(asyncio.create_task(state["selfheal"].loop()))

    for _fm in state.get("feature_modules", {}).values():     # disaster / devices / secagent loops
        if hasattr(_fm, "start"):
            tasks.append(asyncio.create_task(_fm.start(_feature_ctx)))

    try:
        yield
    finally:
        for _fm in state.get("feature_modules", {}).values():     # what a section holds open (a line to a television, a monitor on a trial input)
            if hasattr(_fm, "stop") and asyncio.iscoroutinefunction(_fm.stop):
                try:
                    await asyncio.wait_for(_fm.stop(), 4)
                except Exception as e:      # noqa: BLE001 - the end must come
                    print(f"[features] stop: {type(e).__name__}")
        for t in list(state.get("runtime_tasks", {}).values()):
            t.cancel()
        for t in tasks:
            t.cancel()
        license_task.cancel()
        if state.get("runtime_started"):
            scheduler.shutdown(wait=False)
        tts.stop()
        if "evolution_sandbox" in sys.modules:
            sys.modules["evolution_sandbox"].stop_all()        # v10.2: a self-test under way ends with BUCS
        state["closed_at"] = time.time()                       # everything is saved and switched off: _end_anyway counts from here
        program = getattr(sys.modules.get("__main__"), "__spec__", None)
        if program and program.name.startswith("uvicorn"):     # Ctrl+C ends it too; never when a test or another program holds this app
            _end_anyway("stop")


app = FastAPI(lifespan=lifespan, title="JARVIS")
# v9.4: compress large responses (style.css 227 KB, map GeoJSON 152 KB, big API payloads).
# Event streams are excluded by Starlette; WebSockets are not HTTP responses.
from starlette.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1400, compresslevel=5)


class SameComputer:
    """A browser on this very computer gains nothing from a compressed answer, so BUCS doesn't spend time on one (v10)."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and (scope.get("client") or ("",))[0] in ("127.0.0.1", "::1"):
            names = {k for k, _ in scope["headers"]}
            if not names & {b"x-forwarded-for", b"cf-connecting-ip", b"forwarded"}:      # a tunnel's visitors are far away
                scope = {**scope, "headers": [(k, v) for k, v in scope["headers"] if k != b"accept-encoding"]}
        await self.app(scope, receive, send)


app.add_middleware(SameComputer)


@app.exception_handler(RequestValidationError)
async def _refused_fields(request: Request, e: RequestValidationError) -> JSONResponse:
    """Which field was refused, and why. What was sent isn't repeated: it may be a password, and half a letter in it once ended in a server fault."""
    clean = lambda x: x if isinstance(x, int) else str(x).encode("utf-8", "replace").decode()
    return JSONResponse({"detail": [{"loc": [clean(x) for x in d.get("loc", ())], "msg": clean(d.get("msg", "")), "type": d.get("type", "")} for d in e.errors()]}, 422)


mimetypes.add_type("text/javascript", ".mjs")          # Windows may map it to text/plain, and browsers then refuse the map engine
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _guest_writes(request: Request, path: str) -> JSONResponse | None:
    """Signed in means see, ask and stop (rights.py). Anything else that writes needs this PC, a phone with FULL CONTROL, or a program with a token made at this PC."""
    if request.method in ("GET", "HEAD", "OPTIONS") or not path.startswith("/api/") or rights.may(path) or _hands(request):
        return None
    hdr = request.headers.get("authorization", "")
    if hdr.startswith("Bearer ") and AUTH.verify_api_token(hdr[7:].strip()):
        return None
    p = AUTH.phone(request.cookies.get("bucs_phone", ""))
    plain = bool(p and p["control"])                                  # it has the right, only the address is not encrypted
    return JSONResponse({"ok": False, "error": rights.HTTPS if plain else rights.CONTROL, "needs": "https" if plain else "control"}, status_code=403)


def _from_afar(c, token: str = "") -> tuple:
    """rights.ORIGIN of a request or a live line that does not come from this PC."""
    p = AUTH.phone(c.cookies.get("bucs_phone", ""))
    if p:
        return p["id"], p["name"], _hands(c) and _commander()
    return ("program", "a program", _commander()) if token and AUTH.verify_api_token(token) else ("web", "a browser", False)      # a token is made at this PC, for a program


@app.middleware("http")
async def auth_gate(request: Request, call_next):
    """The remote-access perimeter. Loopback (the host console) is always
    trusted; remote requests need a login session or an API bearer token.
    With no password set, remote access is DISABLED (secure default) for everybody
    except a phone that the operator let in at this PC (pairing.py)."""
    client = request.client.host if request.client else ""
    path = request.url.path

    async def _pass():
        resp = await call_next(request)
        # an old app.js/css after an update breaks new panels silently: the page and its files are asked for
        # every time, except a file whose address carries its own time (pagefiles.py)
        if path == "/" or path == "/login" or path.startswith("/static/"):
            resp.headers["Cache-Control"] = pagefiles.cache_control(path, request.query_params.get("v", "")) if resp.status_code in (200, 206, 304) else "no-cache"
        return resp

    if _is_loopback(client):
        far = state["dashhands"].whose(request.headers.get("x-bucs-for", "")) if "dashhands" in state else None      # it can only take rights away
        rights.ORIGIN.set(far or ("", "", _commander()))
        return await _pass()
    bearer = request.headers.get("authorization", "")
    rights.ORIGIN.set(_from_afar(request, bearer[7:].strip() if bearer.startswith("Bearer ") else ""))
    if any(path == p or path.startswith(p) for p in PUBLIC_PATHS):
        return await _pass()
    if path == "/display" or path.startswith("/api/screens/display/"):
        # SCREEN LINK (screens.py): a TV shows its pairing code here; the feed checks the TV's
        # own display-only pass (approved from this PC) and refuses everything else
        return await _pass()
    if path in ("/api/fleet/report", "/api/fleet/pair"):
        # node agents authenticate with their own token / the pairing code
        return await _pass()
    if path in ("/healthlink/setup", "/api/healthlink/in", "/glance", "/api/glance/feed", "/api/glance/hello", "/api/glance/claim"):
        # HEALTH LINK (healthlink.py) and GLANCE (smartgear.py) check their own key or pass; exactly these addresses
        return await _pass()
    if path in ("/pair", "/api/pair"):            # ONE SCAN (pairing.py) checks its own one-time code; exactly these two addresses
        return await _pass()
    if path == "/m" and not _authed(request):     # the icon of an iPhone without a pass: there it gets one, by itself or with a number (pairing.py). The browser keeps what stands behind the #
        return RedirectResponse("/pair")
    if not AUTH.password_set:
        phone = request.cookies.get("bucs_phone", "")
        if AUTH.phone(phone) is not None:         # let in at this PC, one by one: that needs no password
            return no if (no := _guest_writes(request, path)) else await _pass()
        if phone and path.startswith("/api/"):    # removed at the PC: the app must hear that its pass is over
            return JSONResponse({"ok": False, "error": "authentication required"}, status_code=401)
        _perimeter_event("remote_off", client, path)
        if path.startswith("/api/"):
            return JSONResponse({"ok": False, "error":
                                 "remote access disabled — set an access password "
                                 "on the host machine (Remote Access panel)"},
                                status_code=403)
        return RedirectResponse("/login?next=/label" if path == "/label" else "/login")
    if _authed(request):
        return no if (no := _guest_writes(request, path)) else await _pass()
    _perimeter_event("unauth", client, path)
    if path.startswith("/api/"):
        return JSONResponse({"ok": False, "error": "authentication required"},
                            status_code=401)
    return RedirectResponse("/login?next=/label" if path == "/label" else "/login")


# ═══ Browser-origin guard ═══════════════════════════════════════════
# Loopback is trusted, so a web page open in the owner's browser must not be
# able to act as "the local user":
#   * Host allowlist (loopback clients): defeats DNS rebinding (evil.com → 127.0.0.1).
#   * State-changing requests from another origin are refused (CSRF), using the
#     browser's own Origin / Sec-Fetch-Site headers. Non-browser clients (fleet
#     nodes, scripts, tests) send neither and are unaffected.
#   * Cross-site reads of /api are refused too.
LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "::1"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _hostname(netloc: str) -> str:
    netloc = (netloc or "").strip().lower()
    if netloc.startswith("["):                            # [::1]:8765
        return netloc[1:netloc.find("]")] if "]" in netloc else netloc
    return netloc.rsplit(":", 1)[0] if netloc.count(":") == 1 else netloc


def _extra_hosts() -> set[str]:
    return {h.strip().lower() for h in os.getenv("JARVIS_ALLOWED_HOSTS", "").split(",") if h.strip()}


def _origin_problem(method: str, host: str, origin: str | None, fetch_site: str | None,
                    client_is_loopback: bool, is_api: bool) -> str | None:
    """Why this browser request must be refused, or None if it's fine."""
    if client_is_loopback and _hostname(host) not in LOCAL_HOSTNAMES | _extra_hosts():
        return "unexpected Host header"
    if origin and origin != "null":
        from urllib.parse import urlsplit
        if urlsplit(origin).netloc.lower() != (host or "").lower():
            if method not in SAFE_METHODS or is_api:
                return "cross-origin request"
    elif origin == "null" and method not in SAFE_METHODS:
        return "opaque-origin request"
    if fetch_site in ("cross-site", "same-site") and (method not in SAFE_METHODS or is_api):
        return "cross-site request"
    return None


@app.middleware("http")
async def origin_guard(request: Request, call_next):
    client = request.client.host if request.client else ""
    if request.url.path.startswith("/phone/twilio/"):        # provider webhooks via tunnel: signature-checked in phone.py
        return await call_next(request)
    why = _origin_problem(request.method, request.headers.get("host", ""), request.headers.get("origin"),
                          request.headers.get("sec-fetch-site"), _is_loopback(client),
                          request.url.path.startswith("/api/"))
    if why:
        _perimeter_event("origin", client, request.url.path, why)
        return JSONResponse({"ok": False, "error": f"refused: {why}"}, status_code=403)
    return await call_next(request)


# Unlicensed customer installs reach only the activation page + licence API.
LICENCE_OPEN = ("/api/license", "/api/auth/status", "/static/", "/activate", "/favicon.ico",
                "/login", "/api/auth/login", "/api/system/")


@app.middleware("http")
async def licence_gate(request: Request, call_next):
    lic = state.get("licensing")
    path = request.url.path
    if lic is None or lic.paid or any(path == p or path.startswith(p) for p in LICENCE_OPEN):
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"ok": False, "error": "BUCS licence required — activate a key",
                             "licence_required": True}, status_code=402)
    return RedirectResponse("/activate")


@app.get("/activate")
async def activate_page():
    return FileResponse(STATIC / "activate.html")


@app.get("/")
def root():
    return HTMLResponse(pagefiles.page("index.html"))


@app.get("/login")
async def login_page():
    return FileResponse(STATIC / "login.html")


@app.get("/landing")
async def landing():
    return FileResponse(STATIC / "landing.html")


# ═══ PHASE 4 · AUTHENTICATED REMOTE ACCESS ═══════════════════════

class LoginReq(BaseModel):
    password: str


@app.post("/api/auth/login")
async def auth_login(req: LoginReq, request: Request):
    ip = request.client.host if request.client else "?"
    if not AUTH.password_set:
        return {"ok": False, "error": "remote access disabled — no password set on the host"}
    locked = AUTH.is_locked(ip)
    if locked:
        _perimeter_event("lockout", ip, "/api/auth/login")
        return {"ok": False, "error": f"locked out — retry in {locked}s"}
    if not AUTH.verify_password(req.password):
        _perimeter_event("login_fail", ip, "/api/auth/login")
        n = AUTH.record_failure(ip)
        await _audit("auth.login_failed", f"from {ip} (attempt {n})")
        if n >= 5:
            await state["hub"].broadcast({
                "type": "alert", "severity": "warning",
                "title": f"Repeated failed logins from {ip}",
                "detail": f"{n} failed remote login attempts — source locked out.",
                "source": "auth · perimeter",
                "action": "Verify who is probing the command center.",
            })
        return {"ok": False, "error": "incorrect password"}
    AUTH.clear_failures(ip)
    cookie = AUTH.create_session(ip, request.headers.get("user-agent", ""))
    if p := AUTH.phone(request.cookies.get("bucs_phone", "")):
        AUTH.join(cookie, p["id"])
    await _audit("auth.login", f"remote session opened from {ip}")
    resp = JSONResponse({"ok": True})
    resp.set_cookie("bucs_session", cookie, max_age=SESSION_TTL,
                    httponly=True, samesite="lax", path="/")
    return resp


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    sid = (request.cookies.get("bucs_session", "") or "").split(".")[0]
    if sid:
        AUTH.revoke_session(sid)
        await _audit("auth.logout", "remote session closed")
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("bucs_session", path="/")
    return resp


@app.get("/api/auth/status")
async def auth_status(request: Request):
    client = request.client.host if request.client else ""
    local = _is_loopback(client)
    return {
        "password_set": AUTH.password_set,
        "remote": not local,
        "authenticated": local or _authed(request),
        "binding": os.getenv("JARVIS_HOST", "127.0.0.1"),
    }


@app.get("/api/auth/panel")
async def auth_panel(request: Request):
    client = request.client.host if request.client else ""
    return {**AUTH.snapshot(),
            "binding": os.getenv("JARVIS_HOST", "127.0.0.1"),
            "on_host": _is_loopback(client)}


class PasswordReq(BaseModel):
    password: str


@app.post("/api/auth/password")
async def auth_set_password(req: PasswordReq, request: Request):
    """Set/change the remote-access password — host console + commander only."""
    client = request.client.host if request.client else ""
    if not _is_loopback(client):
        return {"ok": False, "error": "password can only be set from the host machine"}
    if not _commander():
        return _locked()
    if not AUTH.set_password(req.password):
        return {"ok": False, "error": "password must be at least 8 characters"}
    await _audit("auth.password_set", "remote-access password updated")
    await state["hub"].broadcast({"type": "log", "level": "info",
                                  "msg": "remote access armed — password set; remote logins now possible"})
    return {"ok": True}


class TokenReq(BaseModel):
    label: str = "token"


@app.post("/api/auth/token")
async def auth_create_token(req: TokenReq, request: Request):
    """Mint an API bearer token — host console + commander only; shown once."""
    client = request.client.host if request.client else ""
    if not _is_loopback(client):
        return {"ok": False, "error": "tokens can only be created on the host machine"}
    if not _commander():
        return _locked()
    raw = AUTH.create_api_token(req.label)
    await _audit("auth.token_created", f"API token '{req.label}' ({raw[:12]}…)")
    return {"ok": True, "token": raw}


class RevokeReq(BaseModel):
    prefix: str | None = None    # token prefix
    sid: str | None = None       # session id prefix


@app.post("/api/auth/revoke")
async def auth_revoke(req: RevokeReq):
    if not _commander():
        return _locked()
    if req.prefix:
        ok = AUTH.revoke_api_token(req.prefix)
        if ok:
            await _audit("auth.token_revoked", req.prefix)
        return {"ok": ok}
    if req.sid:
        ok = AUTH.revoke_session(req.sid)
        if ok:
            await _audit("auth.session_revoked", req.sid)
        return {"ok": ok}
    return {"ok": False, "error": "nothing to revoke"}


class Ask(BaseModel):
    prompt: str
    agent: str | None = None


@app.post("/api/ask")
async def ask(req: Ask, request: Request):
    team = state["team"]
    hub: Hub = state["hub"]
    tts: TTSPlayer = state["tts"]

    key = (req.agent or "jarvis").lower()
    target = team.get(key)
    if not target:
        return {"error": f"Unknown agent: {req.agent}",
                "available": list(team.keys())}

    # ── browser intent fast-path ──────────────────────────────────
    intent = intents.browser_intent(req.prompt) if _hands(request) else None
    if intent:
        try:
            result = await asyncio.to_thread(browser.open_url, intent["url"], intent["fullscreen"])
            success = bool(result.get("opened"))
        except Exception as e:
            result = {"opened": False, "error": str(e)}
            success = False

        fs = " in fullscreen" if intent["fullscreen"] else ""
        reply = (
            f"Opening {intent['name']}{fs}, sir."
            if success
            else f"Unable to open {intent['name']}. {result.get('error', '')}"
        )

        await target._emit("reply", q=req.prompt[:140], a=reply)
        await hub.broadcast({
            "type": "browser", "event": "opened",
            "url": intent["url"], "name": intent["name"],
            "fullscreen": intent["fullscreen"], **result,
        })
        if tts.enabled:
            await tts.say(reply, channel="conversation")
        return {"reply": reply, "agent": target.name, "browser": result}

    # ── normal agent flow (via the real-time engine) ───────────────
    await _audit("agent.ask", f"@{target.name}: {'(private)' if rights.words(req.prompt, state) else req.prompt[:80]}")
    engine = state.get("engine")
    if engine is None:                       # engine unavailable → legacy path
        reply = await target.handle(req.prompt)
        return {"reply": reply, "agent": target.name, "codename": target.codename}
    cmd = await engine.submit(req.prompt, source="api", agent=target.name if req.agent else None,
                              wait=True, speak=bool(state["tts"].enabled), host=_hands(request))
    who = team.get(cmd.handled_by) or target
    return {"reply": cmd.reply, "agent": who.name, "codename": who.codename,
            "id": cmd.id, "path": cmd.path, "intent": cmd.intent, "marks": cmd.marks,
            **({"error": cmd.error} if cmd.error and cmd.error != "cancelled" else {})}


# ═══ REAL-TIME ENGINE · one pipeline for voice / text / UI / clap ═══

class CommandReq(BaseModel):
    text: str
    agent: str | None = None
    source: str = "text"
    speak: bool | None = None


@app.post("/api/command")
async def command(req: CommandReq, request: Request):
    """Non-blocking: returns the command id at once; progress, streamed reply
    and timings arrive over /ws as {"type": "cmd", ...}."""
    if req.agent and req.agent.lower() not in state["team"]:
        return {"ok": False, "error": f"Unknown agent: {req.agent}", "available": list(state["team"].keys())}
    src = req.source if req.source in ("text", "ui", "api") else "text"
    cmd = await state["engine"].submit(req.text, source=src, agent=req.agent, speak=req.speak,
                                       host=_hands(request))
    return {"ok": True, "id": cmd.id}


class CancelReq(BaseModel):
    id: str | None = None


@app.post("/api/command/cancel")
async def command_cancel(req: CancelReq):
    n = await state["engine"].cancel(req.id, reason="ui")
    return {"ok": True, "stopped": n}


# ═══ JARVIS ENGINEERING MODE · diagnose → approve → apply → test → keep/undo/ship ═══

class DevReq(BaseModel):
    request: str


@app.get("/api/dev")
async def dev_status():
    return state["dev"].snapshot()


@app.post("/api/dev/diagnose")
async def dev_diagnose(req: DevReq):
    if not _commander():
        return _locked()
    if not state["licensing"].allows("engineering"):
        return {"ok": False, "error": "Engineering mode is a Pro feature — activate a licence in LICENSE"}
    asyncio.create_task(state["dev"].diagnose(req.request[:1000]))   # streams over /ws
    return {"ok": True}


@app.post("/api/dev/{action}")
async def dev_action(action: str):
    if not _commander():
        return _locked()
    dev = state["dev"]
    fn = {"apply": dev.apply, "undo": dev.undo, "keep": dev.keep, "ship": dev.ship}.get(action)
    if fn is None:
        return {"ok": False, "error": "unknown action"}
    if action == "apply":
        asyncio.create_task(fn())                                        # long-running; streams
        return {"ok": True}
    return await fn()


# ═══ COMMANDER MEMORY · long-form private profile (commander_memory.py) ═══

class ProfileReq(BaseModel):
    content: str
    mode: str = "replace"          # replace | append


@app.get("/api/memory/profile")
async def profile_meta():
    return state["commander"].meta()


@app.get("/api/memory/profile/text")
async def profile_text():
    """Full text for the dashboard editor (loopback/authenticated only, like every API)."""
    if not _commander():
        return _locked()
    return {"content": state["commander"].text}


@app.post("/api/memory/profile")
async def profile_save(req: ProfileReq):
    if not _commander():
        return _locked()
    res = state["commander"].save(req.content, mode="append" if req.mode == "append" else "replace")
    if res.get("ok"):
        await _audit("memory.profile", f"{req.mode}: {res['chars']:,} chars, {res['sections']} sections")
        await _sync("profile")
    return res


@app.post("/api/memory/profile/clear")
async def profile_clear():
    if not _commander():
        return _locked()
    state["commander"].clear()
    await _audit("memory.profile", "cleared")
    await _sync("profile")
    return {"ok": True}


@app.get("/api/memory/profile/search")
async def profile_search(q: str):
    return {"q": q, "hits": [{"title": h["title"], "score": h["score"], "preview": h["text"][:200]}
                             for h in state["commander"].search(q, k=5)]}


# ═══ LLM SWITCH · provider registry (llm_providers.py) ═══

@app.get("/api/llm/providers")
async def llm_providers():
    reg = state["providers"]
    return {"active": reg.active, "providers": reg.list(),
            "presets": {k: {kk: vv for kk, vv in v.items()} for k, v in PRESETS.items()},
            "path": getattr(state["brain"], "provider_name", None),
            "usage": {"replies": dict(getattr(state["brain"], "route_counts", {})),
                      "last_ms": dict(getattr(state["brain"], "route_ms", {})),
                      "cloud_locked": getattr(state["brain"], "cloud_locked", False)}}


class ProviderReq(BaseModel):
    name: str
    base_url: str
    model: str
    api_key: str | None = None
    id: str | None = None


@app.post("/api/llm/providers")
async def llm_provider_save(req: ProviderReq):
    if not _commander():
        return _locked()
    res = state["providers"].upsert(req.name, req.base_url, req.model, req.api_key, req.id)
    if res.get("ok"):
        await _audit("llm.provider", f"saved {res['id']} ({req.base_url})")       # never the key
        await state["hub"].broadcast({"type": "models-updated"})
    return res


@app.post("/api/llm/providers/{pid}/delete")
async def llm_provider_delete(pid: str):
    if not _commander():
        return _locked()
    await _audit("llm.provider", f"removed {pid}")
    res = state["providers"].remove(pid)
    await state["hub"].broadcast({"type": "models-updated"})   # removing the active one falls back to auto
    return res


@app.post("/api/llm/providers/{pid}/test")
async def llm_provider_test(pid: str):
    res = await state["providers"].test(pid)
    await state["hub"].broadcast({"type": "models-updated"})   # its health dot changed
    return res


class ActiveReq(BaseModel):
    id: str


@app.post("/api/llm/active")
async def llm_active(req: ActiveReq):
    if not _commander():
        return _locked()
    gate = state.get("licensing")
    if gate is not None:
        p = state["providers"].get(req.id) or {}
        if p.get("locked"):
            return {"ok": False, "error": "cloud AI providers need a Pro licence — activate one in LICENSE"}
    res = state["providers"].set_active(req.id)
    if res.get("ok"):
        await _audit("brain.switch", f"provider → {req.id}")
        await state["hub"].broadcast({"type": "models-updated"})
        await state["hub"].broadcast({"type": "log", "level": "info", "msg": f"brain switched → {req.id}"})
    return res


@app.get("/api/digest")
async def digest_endpoint():
    d = state["insights"].last_digest
    return d or await state["insights"].digest()


@app.get("/api/engine")
async def engine_status():
    return state["engine"].snapshot()


@app.get("/api/dashboard/ai-performance")
async def dashboard_ai_performance():
    """AI PERFORMANCE card: only measured values. Command outcomes and
    first-token latency come from the realtime engine, route usage from the
    brain's per-route counters, model speed from the local LLM's last calls.
    Anything not measured yet is None (the card shows "—"), never a guess."""
    import time as _t
    eng = state["engine"].snapshot() if state.get("engine") else {}
    tot = eng.get("totals") or {}
    n = int(tot.get("commands") or 0)
    bad = int(tot.get("failed") or 0) + int(tot.get("cancelled") or 0)
    brain = state.get("brain")
    routes = dict(getattr(brain, "route_counts", {}) or {})
    route_ms = dict(getattr(brain, "route_ms", {}) or {})
    ins = getattr(state.get("insights"), "status", {}) or {}
    llm = state.get("local_llm")
    try:
        perf = llm.perf() if llm else {}
    except Exception:
        perf = {}
    reg = state.get("providers")
    return {
        "ts": _t.time(),
        "commands": n,
        "fast": int(tot.get("fast") or 0),
        "llm": int(tot.get("llm") or 0),
        "failed": int(tot.get("failed") or 0),
        "cancelled": int(tot.get("cancelled") or 0),
        "success_pct": round((n - bad) * 100 / n, 1) if n else None,
        "first_token_p50_ms": eng.get("first_token_p50_ms"),
        "first_speech_p50_ms": eng.get("first_speech_p50_ms"),
        "routes": routes,
        "route_ms": route_ms,
        "replies": sum(int(v or 0) for v in routes.values()),
        "brain_mode": getattr(brain, "mode", None),
        "active_provider": getattr(reg, "active", None),
        "insight_engine": {"source": ins.get("source"), "model": ins.get("model"),
                           "latency_ms": ins.get("latency_ms"), "last_run": ins.get("last_run")},
        "local_model": {"latency_ms": perf.get("latency_ms"), "tokens_per_sec": perf.get("tokens_per_sec"),
                        "calls": perf.get("calls_total")},
        "sources": ["realtime engine (/api/engine)", "brain route counters", "insights engine status",
                    "local LLM perf"],
    }


class ConversationReq(BaseModel):
    on: bool | None = None
    agent: str | None = None              # hands-free: who you're talking to
    asleep: bool | None = None            # hands-free: pause / resume listening
    idle_sleep_min: int | None = None     # hands-free: auto-pause after this many quiet minutes (0 = never)
    handsfree: bool | None = None         # hands-free on/off (separate from conversation on/off, v8.6)


@app.get("/api/conversation")
async def conversation_get():
    t = state["tts"]
    v = state.get("voice")
    hf = v.handsfree_state() if v is not None and hasattr(v, "handsfree_state") else {
        "agent": "jarvis", "asleep": False, "idle_sleep_min": 10, "enabled": True, "idle_range_min": [0, 240],
        "agents": sorted((state.get("team") or {}).keys())}
    mode = ("hands-free" if hf.get("enabled", True) else "wake-word") if t.conversation_mode else "strict-wake-phrase"
    return {"on": t.conversation_mode, "mode": mode, "agent": hf["agent"], "handsfree": hf,
            "voice_running": v is not None, "ambient_dropped": t.ambient_dropped}


@app.post("/api/conversation")
async def conversation_set(req: ConversationReq):
    """Conversation Mode = HANDS-FREE: talk back-to-back with no wake word. Name an agent once
    ("Doom, …") to switch; background agent speech stays on screen only."""
    if not _commander():
        return {"ok": False, "error": "observer role: switch to COMMANDER to change voice settings"}
    if req.on is not None:
        state["tts"].set_conversation_mode(req.on)
        await _audit("voice.conversation_mode", "on" if req.on else "off")
        await state["hub"].broadcast({"type": "conversation", "on": req.on})
    v = state.get("voice")
    if any(x is not None for x in (req.agent, req.asleep, req.idle_sleep_min, req.handsfree)):
        if v is None or not hasattr(v, "set_handsfree"):
            return {"ok": False, "error": "voice is not running (start BUCS with voice enabled)"}
        try:
            r = await v.set_handsfree(agent=req.agent, asleep=req.asleep, idle_sleep_min=req.idle_sleep_min,
                                      enabled=req.handsfree)
        except (TypeError, ValueError):
            return {"ok": False, "error": "idle_sleep_min must be a whole number"}
        if not r.get("ok"):
            return r
        await _audit("voice.handsfree", f"enabled={r.get('enabled')} agent={r['agent']} asleep={r['asleep']} "
                                        f"idle={r['idle_sleep_min']}m")
    return {"ok": True, **(await conversation_get())}




@app.get("/api/voice/diagnostics")
async def voice_diagnostics():
    v = state.get("voice")
    if v is None:
        return {"enabled": False, "hint": "set JARVIS_VOICE=1 in .env"}
    d = v.diagnostics()
    if not rights.own(state):
        d["utterances"] = [{**u, "text": ""} if rights.words(u.get("text") or "", state) else u for u in d["utterances"]]
    return d


class BrowserReq(BaseModel):
    url: str
    fullscreen: bool = False
    app_mode: bool = True


@app.post("/api/browser/open")
async def browser_open(req: BrowserReq):
    result = await asyncio.to_thread(browser.open_url, req.url, req.fullscreen, req.app_mode)
    await state["hub"].broadcast({
        "type": "browser", "event": "opened",
        "url": req.url, "name": req.url, **result,
    })
    return result


@app.post("/api/speak")
async def speak(payload: dict):
    text = (payload or {}).get("text", "").strip()
    if not text:
        return {"spoken": False, "error": "empty text"}
    if why := state["tts"].silent_because():
        return {"spoken": False, "error": why}
    await state["tts"].say(text, channel="conversation")
    return {"spoken": True}


@app.get("/api/audio")
async def audio_get():
    return state["tts"].audio_state()


class AudioReq(BaseModel):
    muted: bool | None = None
    volume: int | None = None


@app.post("/api/audio")
async def audio_set(req: AudioReq):
    """Runtime dashboard-audio control: mute/unmute + volume for agent speech
    (server-side TTS). Persists across restarts."""
    tts = state["tts"]
    if req.muted is not None:
        tts.set_muted(req.muted)
    if req.volume is not None:
        tts.set_volume(req.volume)
    await state["hub"].broadcast({"type": "audio", **tts.audio_state()})
    return {"ok": True, **tts.audio_state()}


@app.get("/api/status")
async def status():
    return {
        "agents": [a.snapshot() for a in state["team"].values()],
        "metrics": state["sysmon"].latest,
        "news_count": len(state["news"].recent),
        "news_source": state["news"].source,
        "tts_enabled": state["tts"].enabled,
        "brain_mode": state["brain"].mode,
    }


@app.post("/api/news/refresh")
async def refresh_news():
    items = await state["news"].fetch_top()
    return {"count": len(items)}


@app.get("/api/weather")
async def weather(lat: float | None = None, lon: float | None = None, auto: bool = False):
    # the operator's saved location (WEATHER → LOCATION) wins over the detected one
    tg = None if auto else _travel_geo()
    if tg:
        data = await state["weather"].get(lat=tg["lat"], lon=tg["lon"])
        if data and not data.get("error"):
            data = {**data, "city": tg["city"], "location_mode": "travel"}
        return data or {"error": "unavailable"}
    loc = None if auto else (state["corestore"].data.get("weather_location") if state.get("corestore") else None)
    if loc:
        data = await state["weather"].get(lat=loc["lat"], lon=loc["lon"])
        if data and not data.get("error"):
            data = {**data, "city": loc["name"], "location_mode": "override"}
        return data or {"error": "unavailable"}
    w = state["weather"]
    if lat is None or lon is None:                # v10.1: the detected place; none known: say so, never the weather of a built-in city
        g = state.get("geo") or {}
        lat, lon = g.get("lat"), g.get("lon")
        if lat is None and not getattr(w, "chosen", True):
            return {"error": "no place known yet", "location_mode": "unknown"}
    data = await w.get(lat=lat, lon=lon)
    if data and not data.get("error"):
        data = {**data, "location_mode": "detected" if lat is not None else "default"}
    return data or {"error": "unavailable"}


@app.get("/api/agenda")
async def agenda():
    return state["agenda"].snapshot()


_conn_cache = {"ts": 0.0, "data": None}
_conn_lock = asyncio.Lock()
_conn_task = None          # the single in-flight background refresh, if any


async def _refresh_conn():
    async with _conn_lock:
        _conn_cache["data"] = await connectivity.gather()
        _conn_cache["ts"] = time.time()


@app.get("/api/connectivity")
async def connectivity_endpoint():
    # the probes spawn netsh/PowerShell (~7 s here). Serve the cached result at once and
    # refresh it in ONE background task when it is older than 15 s (stale-while-revalidate);
    # only the very first call after boot waits for the probes.
    global _conn_task
    if _conn_cache["data"] is None:
        async with _conn_lock:
            if _conn_cache["data"] is None:
                _conn_cache["data"] = await connectivity.gather()
                _conn_cache["ts"] = time.time()
    elif time.time() - _conn_cache["ts"] > 15 and (_conn_task is None or _conn_task.done()):
        _conn_task = asyncio.create_task(_refresh_conn())
    d = dict(_conn_cache["data"])
    d["age_s"] = round(max(0.0, time.time() - _conn_cache["ts"]), 1)   # honest freshness
    net = state.get("net")
    if net is not None:
        d["net"] = net.snapshot()
        if net.last_latency_ms is not None:      # true RTT beats the HTTPS timing
            d["ping_ms"] = int(round(net.last_latency_ms))
    return d


@app.get("/api/network")
async def network_endpoint():
    return state["net"].snapshot()


@app.post("/api/network/speedtest")
async def network_speedtest():
    """Run a real throughput test now (~33 MB of traffic). Audited."""
    await _audit("network.speedtest", "manual speed test")
    res = await state["net"].speed_test()
    await state["hub"].broadcast({"type": "net", **state["net"].snapshot()})
    return res


def _scan_processes() -> list[dict]:
    """One-call process snapshot (procscan.py) — ~10 ms instead of ~2 s of psutil."""
    import procscan
    return procscan.snapshot()


# One shared snapshot for every caller: however many dashboards poll, the
# machine is scanned at most once per PROC_TTL seconds (and never concurrently).
PROC_TTL = 4.0
_proc_cache = {"ts": 0.0, "rows": None}
_proc_lock = asyncio.Lock()


async def _proc_rows() -> list[dict]:
    async with _proc_lock:
        if _proc_cache["rows"] is None or time.time() - _proc_cache["ts"] > PROC_TTL:
            loop = asyncio.get_running_loop()
            _proc_cache["rows"] = await loop.run_in_executor(None, _scan_processes)
            _proc_cache["ts"] = time.time()
        return [dict(r) for r in _proc_cache["rows"]]


_gpu_cache = {"ts": 0.0, "pct": None}


def _read_gpu() -> float | None:
    """Real GPU utilization via nvidia-smi; None when no NVIDIA GPU present."""
    import platform
    if platform.system() == "Darwin":
        return None
    import subprocess
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0 and r.stdout.strip():
            return float(r.stdout.strip().splitlines()[0])
    except Exception:
        pass
    return None


@app.get("/api/processes")
async def processes_endpoint():
    """Top processes by CPU and memory, aggregated by name (chrome ×40 → one row)."""
    import time as _t
    loop = asyncio.get_running_loop()
    rows = await _proc_rows()
    for r in rows:
        r["cpu"] = round(r["cpu"], 1)
        r["mem_mb"] = round(r["mem_mb"], 1)
    by_mem = sorted(rows, key=lambda r: r["mem_mb"], reverse=True)[:12]
    by_cpu = sorted(rows, key=lambda r: r["cpu"], reverse=True)[:12]
    # psutil's first sample reports 0% for everything — fall back to memory order
    if by_cpu and by_cpu[0]["cpu"] == 0:
        by_cpu = by_mem
    # real GPU (cached 10s); null when machine has no NVIDIA GPU
    if _t.time() - _gpu_cache["ts"] > 10:
        _gpu_cache["pct"] = await loop.run_in_executor(None, _read_gpu)
        _gpu_cache["ts"] = _t.time()
    return {"top_cpu": by_cpu, "top_mem": by_mem, "gpu": _gpu_cache["pct"]}


@app.get("/api/metrics/history")
async def metrics_history():
    """The last half hour of CPU and memory, one point per 10 s: the forecast card starts with it instead of with nothing."""
    m = state["sysmon"]
    return {"step_s": m.STEP, "points": [list(p) for p in m.history]}


# ── real geolocation (public-IP based, cached long) ─────────────
_geo_cache = {"ts": 0.0, "data": None}


GEO_LAST = ROOT / ".update" / "geo_last.json"      # private: the place found last, for a start without internet


async def _resolve_geo() -> dict:
    """Approximate location from the host's public IP: real city, region, ISP and coordinates. When the lookup fails: the place found
    last ("last-known"), else "unknown" without any place. (Until v10.0 a failed lookup claimed Hyderabad for an hour, wherever BUCS was.)"""
    import httpx as _httpx
    for url, mapper in (
        ("http://ip-api.com/json/?fields=status,country,regionName,city,lat,lon,isp,query",
         lambda d: {"city": d.get("city"), "region": d.get("regionName"),
                    "country": d.get("country"), "lat": d.get("lat"),
                    "lon": d.get("lon"), "isp": d.get("isp"), "ip": d.get("query")}
         if d.get("status") == "success" else None),
    ):
        try:
            async with _httpx.AsyncClient(timeout=6, trust_env=False) as c:
                r = await c.get(url)
                r.raise_for_status()
                m = mapper(r.json())
                if m and m.get("lat") is not None:
                    try:
                        GEO_LAST.parent.mkdir(exist_ok=True)
                        GEO_LAST.write_text(json.dumps({**m, "ts": time.time()}), encoding="utf-8")
                    except Exception:
                        pass
                    return {**m, "source": "ip-geo"}
        except Exception:
            continue
    try:
        last = _geo_cache["data"] if (_geo_cache["data"] or {}).get("lat") is not None else json.loads(GEO_LAST.read_text(encoding="utf-8"))
        return {**{k: last.get(k) for k in ("city", "region", "country", "lat", "lon", "isp", "ip")}, "source": "last-known"}
    except Exception:
        return {"city": None, "region": None, "country": None, "lat": None, "lon": None, "isp": None, "ip": None, "source": "unknown"}


async def _detected_geo() -> dict:
    """The looked-up place, kept for an hour; while there is none, asked again after a minute."""
    d = _geo_cache["data"]
    if d is None or time.time() - _geo_cache["ts"] > (3600 if d["source"] == "ip-geo" else 60):
        _geo_cache["data"] = state["geo"] = await _resolve_geo()       # state["geo"]: for travel.dashboard_location()
        _geo_cache["ts"] = time.time()
    return _geo_cache["data"]


async def _place_loop() -> None:
    """Voice, phone and agents need the place too, not only an open page (v10.1). Nothing is looked up while a better source is known:
    this device's GPS, TRAVEL MODE or the place you set yourself."""
    import travel
    await asyncio.sleep(3)
    while True:
        here = travel.dashboard_location(state)
        if here is None or here["source"] in ("ip-geo", "last-known"):
            await _detected_geo()
            here = travel.dashboard_location(state)
        await asyncio.sleep(60 if here is None or here["source"] == "last-known" else 300)      # no internet yet: try again soon


def _travel_geo() -> dict | None:
    t = state.get("travel")
    try:
        return t.geo() if t is not None else None
    except Exception:
        return None


@app.get("/api/geo")
async def geo_endpoint():
    import time as _t
    import devicefix
    mode = devicefix.mode(state)
    await _detected_geo()
    f = devicefix.winning(state)    # v9.18 GPS FIRST: where the device opening the dashboard is
    if f:
        parts = [p.strip() for p in str(f.get("name") or "").split(",") if p.strip()]
        det = _geo_cache["data"] or {}
        return {"city": parts[0] if parts else None, "region": parts[1] if len(parts) > 2 else None,
                "country": parts[-1] if len(parts) > 1 else None, "lat": f["lat"], "lon": f["lon"],
                "accuracy_m": f.get("accuracy"), "device": f.get("device") or None, "age_s": round(_t.time() - f["ts"]),
                "isp": det.get("isp"), "ip": det.get("ip"), "source": "gps", "mode": mode}
    tg = _travel_geo()              # TRAVEL MODE: the operator said where they are working from
    if tg:
        return dict(tg, mode=mode)
    loc = (state["corestore"].data.get("weather_location") if state.get("corestore") else None)
    if isinstance(loc, dict) and loc.get("lat") is not None:   # the place set on the weather card: one location everywhere
        parts = [p.strip() for p in str(loc.get("name") or "").split(",") if p.strip()]
        det = _geo_cache["data"] or {}
        return {"city": parts[0] if parts else None, "region": parts[1] if len(parts) > 2 else None,
                "country": parts[-1] if len(parts) > 1 else None, "lat": loc["lat"], "lon": loc["lon"],
                "isp": det.get("isp"), "ip": det.get("ip"), "source": "set", "mode": mode}
    return dict(_geo_cache["data"] or {}, mode=mode) if _geo_cache["data"] else _geo_cache["data"]


# ── fleet token + human-friendly pairing code ───────────────────
FLEET_TOKEN_FILE = ROOT / "fleet_token.txt"
PAIRCODE_FILE = ROOT / "pair_code.txt"
# unambiguous alphabet (no 0/O/1/I/L) so codes are easy to read + type
_PAIR_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _new_pair_code() -> str:
    import secrets
    return "".join(secrets.choice(_PAIR_ALPHABET) for _ in range(6))


def _pairing_code() -> str:
    try:
        c = PAIRCODE_FILE.read_text(encoding="utf-8").strip()
        if c:
            return c
    except Exception:
        pass
    c = _new_pair_code()
    try:
        PAIRCODE_FILE.write_text(c, encoding="utf-8")
    except Exception:
        pass
    return c


def _fleet_token() -> str:
    tok = os.getenv("JARVIS_FLEET_TOKEN")
    if tok:
        return tok.strip()
    try:
        existing = FLEET_TOKEN_FILE.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    except Exception:
        pass
    import secrets
    tok = secrets.token_hex(16)
    try:
        FLEET_TOKEN_FILE.write_text(tok, encoding="utf-8")
    except Exception:
        pass
    return tok


# ── external hardware: power · storage · network · peripherals ───
_hw_cache = {"ts": 0.0, "data": None}
_periph_cache = {"ts": 0.0, "data": None}


def _scan_hardware() -> dict:
    """Real hardware state via psutil — works on Windows/macOS/Linux."""
    import psutil
    # power
    power = {"present": False, "ac": True}
    try:
        b = psutil.sensors_battery()
        if b is not None:
            power = {"present": True, "percent": round(b.percent),
                     "plugged": bool(b.power_plugged),
                     "secs_left": (b.secsleft if b.secsleft and b.secsleft > 0 else None)}
    except Exception:
        pass
    # storage volumes
    vols = []
    try:
        for part in psutil.disk_partitions(all=False):
            try:
                u = psutil.disk_usage(part.mountpoint)
            except Exception:
                continue
            mp = part.mountpoint or ""
            if mp.startswith("/System/Volumes/") and mp != "/System/Volumes/Data":
                continue
            removable = "removable" in (part.opts or "").lower() or "cdrom" in (part.opts or "").lower()
            vols.append({
                "name": part.device.replace("\\", "").rstrip(":") + ":" if ":" in part.device else part.mountpoint,
                "mount": part.mountpoint,
                "fstype": part.fstype or "—",
                "total_gb": round(u.total / 1e9, 1),
                "used_pct": round(u.percent),
                "removable": removable,
            })
    except Exception:
        pass
    # network interfaces (only those that are up)
    nets = []
    try:
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
        import socket as _sock
        for name, st in stats.items():
            if not st.isup:
                continue
            ip = ""
            for a in addrs.get(name, []):
                if a.family == _sock.AF_INET:
                    ip = a.address
                    break
            if ip.startswith("127.") or name.lower() in ("lo", "lo0") or "loopback" in name.lower():
                continue                                      # the computer talking to itself is no network
            nets.append({"name": name[:22], "speed_mbps": st.speed or 0, "addr": ip})
        nets.sort(key=lambda n: (-(n["speed_mbps"] or 0), n["name"]))
    except Exception:
        pass
    return {"power": power, "volumes": vols[:6], "net": nets[:6]}


_hw_lock = asyncio.Lock()


@app.get("/api/hardware")
async def hardware_endpoint():
    """Power, drives, networks and what is plugged in. One look serves every panel that asks within a few seconds."""
    async with _hw_lock:
        if time.time() - _hw_cache["ts"] > 4:
            _hw_cache["data"] = await asyncio.to_thread(_scan_hardware)
            _hw_cache["ts"] = time.time()
        if time.time() - _periph_cache["ts"] > (8 if os.name == "nt" else 60):      # Windows answers in milliseconds, the others start a program
            _periph_cache["data"] = await asyncio.to_thread(peripherals.scan)
            _periph_cache["ts"] = time.time()
    return {**(_hw_cache["data"] or {}), "peripherals": _periph_cache["data"] or []}


# ── real personal notes (persisted to notes.json, gitignored) ────
NOTES_FILE = ROOT / "notes.json"


def _load_notes() -> list[dict]:
    import json as _json
    try:
        return _json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_notes(notes: list[dict]) -> None:
    import json as _json
    atomic_write_text(NOTES_FILE, _json.dumps(notes, indent=1, ensure_ascii=False),
                          encoding="utf-8")


@app.get("/api/notes")
async def notes_get():
    return {"notes": _load_notes()}


class NoteReq(BaseModel):
    text: str


@app.post("/api/notes")
async def notes_add(req: NoteReq):
    return await _note_add(req.text)


async def _note_add(text: str) -> dict:
    import time as _t
    import uuid as _uuid
    text = text.strip()[:200]
    if not text:
        return {"ok": False}
    notes = _load_notes()
    if len(notes) >= 500:                                     # v10.5: until then the 31st note silently pushed the oldest one out
        return {"ok": False, "error": "500 notes are the limit: delete one first"}
    notes.insert(0, {"id": _uuid.uuid4().hex[:8], "text": text, "ts": _t.time()})
    _save_notes(notes)
    await _sync("notes")
    return {"ok": True}


state["note_add"] = _note_add                                # "take a note …" (intents.py)


@app.delete("/api/notes/{note_id}")
async def notes_delete(note_id: str):
    if not _commander():
        return _locked()
    notes = [n for n in _load_notes() if n.get("id") != note_id]
    _save_notes(notes)
    await _sync("notes")
    return {"ok": True}


@app.get("/api/insights")
async def insights_endpoint():
    eng: InsightsEngine = state["insights"]
    return {"insights": eng.recent[:8], "engine": eng.status,
            "presence": eng.presence}


@app.get("/api/aiops")
async def aiops_endpoint():
    return state["insights"].aiops_status()


class PresenceReq(BaseModel):
    state: str
    motion: float = 0.0


@app.post("/api/presence")
async def presence_endpoint(req: PresenceReq):
    allowed = {"active", "idle", "away", "no-user", "offline"}
    st = req.state if req.state in allowed else "no-user"
    result = await state["insights"].update_presence(st, req.motion)
    try:
        await state["memory"].record_presence(st, result.get("prev", "offline"))
    except Exception:
        pass
    return {"ok": True, **result}


@app.get("/api/threats")
async def threats_endpoint():
    return state["threats"].snapshot()


_vision_state = {"ts": 0.0, "n": 0}

# Rotating lenses so frequent webcam comments stay varied, not repetitive.
_VISION_LENSES = [
    "note what the operator appears to be doing or their current state (present and working, away, on a call, stepped out, etc)",
    "comment briefly on the operator's focus or energy level, like a butler checking in",
    "note the lighting or environment around the operator and whether conditions look good for work",
    "give a short, warm morale-boosting remark based on how engaged the operator looks",
    "note whether the operator seems present and attentive, or distracted / away from the desk",
]


class VisionReq(BaseModel):
    frame: str            # data URL or raw base64 JPEG
    prompt: str | None = None
    speak: bool = True
    camera: str | None = None   # Phase 3: which camera this frame came from


@app.post("/api/vision/analyze")
async def vision_analyze(req: VisionReq):
    """Real-time webcam insight via Claude. The browser sends a frame; Claude
    (the operator's own subscription, via the CLI) describes it in one sentence,
    which is displayed + spoken. Rate-limited to protect Claude usage."""
    import base64 as _b64
    import time as _t
    now = _t.time()
    gap = now - _vision_state["ts"]
    if gap < 12:
        return {"ok": False, "error": "rate-limited", "retry_in": round(12 - gap, 1)}
    _vision_state["ts"] = now

    try:
        raw = req.frame.split(",", 1)[-1]
        data = _b64.b64decode(raw)
        if len(data) < 500:
            return {"ok": False, "error": "empty frame"}
    except Exception:
        return {"ok": False, "error": "bad frame"}

    path = ROOT / "vision_frame.jpg"
    path.write_bytes(data)

    lens = _VISION_LENSES[_vision_state["n"] % len(_VISION_LENSES)]
    _vision_state["n"] += 1
    mem: OperatorMemory = state["memory"]

    # Recognition block: description-based (text sketch from enrollment),
    # NOT biometric. Claude judges whether the person matches the sketch.
    recog = ""
    if mem.enrolled:
        recog = (
            "\nKNOWN OPERATOR (text description, non-biometric): "
            f"{mem.data['profile']['appearance']}\n"
            "Start your reply with exactly one tag on its own line: "
            "WHO: OPERATOR (matches the description) | WHO: GUEST (a different "
            "person) | WHO: MULTIPLE (more than one person) | WHO: NONE (nobody "
            "visible). Then give the observation sentence on the next line.")

    # the prompt is always built server-side; a client-supplied prompt is ignored
    prompt = (
        "You are JARVIS observing your operator through their webcam feed. "
        f"In ONE concise, warm butler-style sentence, {lens}. "
        "Do NOT state the person's name or identity — presence and activity only. "
        "Vary your phrasing from a typical status line." + recog)
    try:
        obs = await state["brain"].see(str(path), prompt, timeout=60)
    except Exception as e:
        return {"ok": False, "error": str(e)}

    if not obs or obs.lstrip().startswith("["):
        return {"ok": False, "error": "vision unavailable — Claude CLI required (set CLAUDE_BIN)"}

    # parse WHO tag when recognition was requested
    who = "unknown"
    text = obs.strip()
    if mem.enrolled:
        import re as _re
        m = _re.search(r"WHO:\s*(OPERATOR|GUEST|MULTIPLE|NONE)", text, _re.IGNORECASE)
        if m:
            who = m.group(1).lower()
            text = _re.sub(r"WHO:\s*(OPERATOR|GUEST|MULTIPLE|NONE)\s*", "", text,
                           flags=_re.IGNORECASE).strip()
    text = text[:280]

    cam = (req.camera or "primary")[:40]
    _vision_state.setdefault("cameras", set()).add(cam)
    await mem.record_observation(text, who=who)
    await state["hub"].broadcast({
        "type": "insight", "insight": text, "recommendation": "",
        "severity": "info", "confidence": 90,
        "source": f"vision-ai · {cam}", "ts": now,
    })
    await state["hub"].broadcast({"type": "vision-obs", "text": text, "who": who,
                                  "camera": cam})
    if who in ("guest", "multiple"):
        await state["hub"].broadcast({
            "type": "alert", "severity": "warning",
            "title": "Unrecognized person at the console" if who == "guest"
                     else "Multiple people at the console",
            "detail": text, "source": "vision-ai · recognition",
            "action": "Verify who is at the workstation.",
        })
    if req.speak and state["tts"].enabled:
        await state["tts"].say(text)
    return {"ok": True, "observation": text, "who": who}


class EnrollReq(BaseModel):
    frame: str
    name: str | None = None


@app.post("/api/memory/enroll")
async def memory_enroll(req: EnrollReq):
    """'Remember me': Claude writes a short TEXT appearance sketch of the person
    in frame (no biometrics), stored in operator_memory.json for description-
    based recognition."""
    if not _commander():
        return _locked()
    import base64 as _b64
    try:
        data = _b64.b64decode(req.frame.split(",", 1)[-1])
        if len(data) < 500:
            return {"ok": False, "error": "empty frame"}
    except Exception:
        return {"ok": False, "error": "bad frame"}
    await _audit("memory.enroll", f"operator enrollment ({req.name or 'unnamed'})")
    path = ROOT / "vision_frame.jpg"
    path.write_bytes(data)
    desc = await state["brain"].see(
        str(path),
        "Describe the person in this frame in 2-3 short factual sentences for "
        "later TEXT-based re-identification: hair, glasses/no glasses, general "
        "build, clothing style, notable accessories. No name, no age guess, no "
        "ethnicity. If nobody is clearly visible reply exactly: NOBODY",
        timeout=60)
    low = (desc or "").lower()
    if (not desc or desc.lstrip().startswith("[") or "NOBODY" in desc.upper()[:12]
            or any(s in low for s in ("no image", "not attached", "cannot read",
                                       "nothing to analyze", "unable to", "no file"))):
        return {"ok": False, "error": "couldn't read the camera frame — ensure the camera is live and retry"}
    mem: OperatorMemory = state["memory"]
    await mem.enroll(desc.strip(), name=req.name)
    who_name = req.name or "sir"
    line = f"Enrollment complete — I will remember you, {who_name}."
    await state["hub"].broadcast({"type": "log", "level": "info",
                                  "msg": f"memory: operator enrolled ({who_name})"})
    if state["tts"].enabled:
        await state["tts"].say(line, channel="conversation")
    return {"ok": True, "appearance": desc.strip()[:600]}


@app.get("/api/memory")
async def memory_get():
    return state["memory"].snapshot()


class FactReq(BaseModel):
    text: str


@app.post("/api/memory/fact")
async def memory_fact(req: FactReq):
    await state["memory"].add_fact(req.text, source="manual")
    return {"ok": True}


@app.post("/api/memory/forget")
async def memory_forget():
    if not _commander():
        return _locked()
    await _audit("memory.forget", "operator memory wiped")
    await state["memory"].forget()
    await state["hub"].broadcast({"type": "log", "level": "warn",
                                  "msg": "memory: operator memory wiped"})
    return {"ok": True}


@app.post("/api/memory/speak")
async def memory_speak():
    """JARVIS says what it knows about the operator."""
    text = state["memory"].summary_text()
    await state["hub"].broadcast({
        "type": "insight", "insight": text, "recommendation": "",
        "severity": "info", "confidence": 88, "source": "memory",
        "ts": __import__("time").time(),
    })
    if state["tts"].enabled:
        await state["tts"].say(text, channel="conversation")
    return {"ok": True, "summary": text}


@app.get("/api/models")
async def models_endpoint():
    llm = state["local_llm"]
    brain = state["brain"]
    # which brain is actually answering right now (provider registry first: a
    # custom / smart provider answers even though force_local is off)
    reg = state.get("providers")
    pname = getattr(brain, "provider_name", None)
    if pname and reg is not None and reg.active == pname:
        active = "smart" if pname == "smart" else "provider:" + str(pname)
    elif getattr(brain, "force_local", False):
        active = "local:" + str(llm.model)
    else:
        active = "claude" if brain.mode == "llm" else brain.mode
    return {
        "local": await llm.list_models(),
        "selected": llm.model,
        "local_available": llm.available,
        "endpoint": llm.base_url,
        "cloud_claude": brain.mode == "llm",
        "brain_mode": brain.mode,
        "active_brain": active,
        "resting": dict(zip(("who", "why"), brain.stand_in())) if brain.stand_in()[1] else None,
        "force_local": getattr(brain, "force_local", False),
    }


class ModelSel(BaseModel):
    model: str   # a local model name, or "claude" to switch back to the cloud brain


@app.post("/api/models/select")
async def models_select(req: ModelSel):
    if not _commander():
        return _locked()
    llm = state["local_llm"]
    brain = state["brain"]
    name = req.model.strip()
    await _audit("brain.switch", f"model → {name}")
    if name.lower() == "claude":
        state["providers"].set_active("auto")
        brain.force_local = False
        llm.save_pref(force_local=False)   # persist: next boot uses Claude
        await state["hub"].broadcast({"type": "log", "level": "info",
                                      "msg": "brain switched → Claude (cloud)"})
        await state["hub"].broadcast({"type": "models-updated"})
        return {"ok": True, "selected": "claude", "active_brain": "claude"}
    # a local model: point the client at it, mark available, and REDIRECT the
    # brain to actually use it for replies (verify with a quick probe first)
    llm.model = name
    ok = await llm.probe()          # confirms endpoint + keeps model
    llm.model = name                # probe may overwrite; pin the chosen one
    llm.available = True
    llm.save_pref(force_local=True)  # persist: next boot keeps this brain
    state["providers"].set_active("ollama")
    brain.force_local = True
    await state["hub"].broadcast({
        "type": "log", "level": "info",
        "msg": f"brain switched → local model {name}"
               + ("" if ok else " (endpoint probe failed — is Ollama running?)"),
    })
    await state["hub"].broadcast({"type": "models-updated"})
    return {"ok": True, "selected": name, "active_brain": "local:" + name,
            "endpoint_ok": ok}


class AlertReq(BaseModel):
    severity: str = "info"          # info | warning | critical | emergency
    title: str
    detail: str | None = ""
    source: str | None = "manual"
    action: str | None = ""


@app.post("/api/alert")
async def alert_endpoint(req: AlertReq):
    sev = req.severity if req.severity in ("info", "warning", "critical", "emergency") else "info"
    await _audit("alert.raise", f"[{sev}] {req.title[:80]}")
    await state["hub"].broadcast({
        "type": "alert", "severity": sev, "title": req.title[:140],
        "detail": (req.detail or "")[:240], "source": req.source or "manual",
        "action": (req.action or "")[:140],
    })
    return {"ok": True, "severity": sev}


@app.post("/api/briefing")
async def briefing_endpoint():
    return await state["insights"].briefing(speak=True)


@app.get("/api/calendar/status")
async def calendar_status():
    return state["gcal"].status()


class GoogleClientReq(BaseModel):
    content: str


@app.post("/api/google/credentials")
async def google_credentials(req: GoogleClientReq):
    """Dashboard upload of the OAuth client JSON downloaded from Google Cloud
    Console. Validated, saved as credentials.json (gitignored), never echoed."""
    if not _commander():
        return _locked()
    if len(req.content) > 20000:
        return {"ok": False, "error": "file too large for an OAuth client JSON"}
    res = state["gcal"].save_client_config(req.content)
    await _audit("google.credentials", "OAuth client file " + ("stored" if res.get("ok") else "rejected"))
    return res


@app.get("/api/google/setup")
async def google_setup():
    g = state["gcal"].status()
    nxt = ("upload" if not g["credentials_present"] else
           "enable_apis" if g["api_issues"] else
           "connected" if g["connected"] else "connect")
    return {**g, "next": nxt}


@app.post("/api/calendar/connect")
async def calendar_connect():
    """Kick the OAuth flow (opens a browser on this machine). Then syncs."""
    if not _commander():
        return _locked()
    if not state["licensing"].allows("google_sync"):
        return {"ok": False, "error": "Google sync is a Pro feature — activate a licence in LICENSE"}
    await _audit("google.connect", "OAuth authorization initiated")
    result = await state["gcal"].connect()
    if result.get("ok"):
        events = await state["gcal"].sync()
        if events is not None:
            state["agenda"].set_events(events)
            result["synced"] = len(events)
        mails = await state["gcal"].fetch_emails()
        if mails is not None:
            state["agenda"].set_emails(mails)
            result["emails"] = len(mails)
        tasks = await state["gcal"].fetch_tasks()
        if tasks is not None:
            state["agenda"].set_tasks(tasks)
            result["tasks"] = len(tasks)
        result["account"] = state["gcal"].account
        result["calendars"] = state["gcal"].calendars
        result["api_issues"] = state["gcal"].api_issues
    return result


class WaitlistReq(BaseModel):
    name: str
    email: str
    organization: str | None = ""
    use_case: str | None = ""
    intent: str | None = "waitlist"


_wl_rate: list[float] = []


@app.post("/api/waitlist")
async def waitlist_endpoint(req: WaitlistReq):
    import json as _json
    import time as _time
    # public endpoint: bounded field sizes, a per-minute cap and a file-size cap
    now = _time.time()
    _wl_rate[:] = [t for t in _wl_rate if now - t < 60]
    path = ROOT / "waitlist.jsonl"
    if len(_wl_rate) >= 20 or (path.exists() and path.stat().st_size > 5_000_000):
        return {"ok": False, "error": "too many requests, try again later"}
    _wl_rate.append(now)
    entry = {k: (str(v)[:300] if v is not None else None) for k, v in req.model_dump().items()}
    entry["ts"] = now
    with open(path, "a", encoding="utf-8") as f:
        f.write(_json.dumps(entry) + "\n")
    await state["hub"].broadcast({
        "type": "log", "level": "info",
        "msg": f"waitlist signup ({entry.get('intent')}): {req.name} <{req.email}>",
    })
    return {"ok": True}


# ═══ PHASE 4 · ENTERPRISE: RBAC + OPERATORS + AUDIT + EXPORT ═════

OPERATORS_FILE = ROOT / "operators.json"


def _load_operators() -> list[dict]:
    import json as _json
    try:
        ops = _json.loads(OPERATORS_FILE.read_text(encoding="utf-8"))
        if ops:
            return ops
    except Exception:
        pass
    return [{"name": "operator-1", "role": "commander", "created": 0}]


def _save_operators(ops: list[dict]) -> None:
    import json as _json
    atomic_write_text(OPERATORS_FILE, _json.dumps(ops, indent=1), encoding="utf-8")


def _commander() -> bool:
    return state.get("rbac", {}).get("role") == "commander"


def _locked() -> dict:
    return {"ok": False, "error": "OBSERVER role — command actions are locked. "
                                  "Switch to COMMANDER to proceed."}


async def _sync(topic: str) -> None:
    """Tell every open dashboard that a shared setting changed, so each one
    re-reads it through the same refresh function (app.js uiSyncRun)."""
    hub = state.get("hub")
    if hub is not None:
        await hub.broadcast({"type": "sync", "topic": topic})


async def _audit(action: str, detail: str = "") -> None:
    a = state.get("audit")
    if a is not None:
        rb = state.get("rbac", {})
        await a.log(action, detail, operator=rb.get("operator", "operator"),
                    role=rb.get("role", "commander"))


@app.get("/api/enterprise")
async def enterprise_endpoint():
    rb = state.get("rbac", {})
    return {
        "role": rb.get("role"),
        "operator": rb.get("operator"),
        "pin_required": bool(os.getenv("JARVIS_PIN")),
        "operators": _load_operators(),
        "audit": state["audit"].snapshot(),
    }


class RoleReq(BaseModel):
    role: str                 # commander | observer
    pin: str | None = None


@app.post("/api/role")
async def role_endpoint(req: RoleReq):
    role = req.role if req.role in ("commander", "observer") else "observer"
    if role == "commander":
        refused = await _pin_check(req.pin, "commander elevation")
        if refused:
            return refused
    state["rbac"]["role"] = role
    await _audit("role.switch", f"session role → {role}")
    await state["hub"].broadcast({"type": "log", "level": "warn" if role == "observer" else "info",
                                  "msg": f"command session role → {role.upper()}"})
    await _sync("enterprise")
    return {"ok": True, "role": role}


class OperatorReq(BaseModel):
    name: str
    role: str | None = "observer"


@app.post("/api/operators")
async def operators_add(req: OperatorReq):
    if not _commander():
        return _locked()
    import time as _t
    name = req.name.strip()[:40]
    if not name:
        return {"ok": False, "error": "empty name"}
    ops = _load_operators()
    if any(o["name"].lower() == name.lower() for o in ops):
        return {"ok": False, "error": "operator already registered"}
    ops.append({"name": name,
                "role": req.role if req.role in ("commander", "observer") else "observer",
                "created": _t.time()})
    _save_operators(ops)
    await _audit("operator.add", f"registered {name} ({req.role})")
    await _sync("enterprise")
    return {"ok": True, "operators": ops}


class ActiveOpReq(BaseModel):
    name: str
    pin: str | None = None


# Commander elevation PIN (JARVIS_PIN): constant-time compare + lockout after
# repeated failures, shared by role switching and operator switching.
_pin_fail = {"n": 0, "until": 0.0}


async def _pin_check(pin: str | None, what: str) -> dict | None:
    import hmac
    want = os.getenv("JARVIS_PIN")
    if not want:
        return None
    if time.time() < _pin_fail["until"]:
        return {"ok": False, "error": f"too many wrong PINs, try again in {int(_pin_fail['until'] - time.time())} s"}
    if hmac.compare_digest((pin or "").encode(), want.encode()):
        _pin_fail["n"] = 0
        return None
    _pin_fail["n"] += 1
    if _pin_fail["n"] >= 5:
        _pin_fail.update(n=0, until=time.time() + 60)
    await _audit("role.denied", f"bad PIN on {what}")
    return {"ok": False, "error": "PIN incorrect — command remains locked"}


@app.post("/api/operator")
async def operator_switch(req: ActiveOpReq):
    ops = _load_operators()
    match = next((o for o in ops if o["name"].lower() == req.name.strip().lower()), None)
    if not match:
        return {"ok": False, "error": "unknown operator"}
    if match["role"] == "commander" and state["rbac"].get("role") != "commander":
        refused = await _pin_check(req.pin, "operator switch")      # no PIN bypass via operator switch
        if refused:
            return refused
    state["rbac"]["operator"] = match["name"]
    state["rbac"]["role"] = match["role"]
    await _audit("operator.switch", f"active operator → {match['name']} ({match['role']})")
    await _sync("enterprise")
    return {"ok": True, "operator": match["name"], "role": match["role"]}


@app.get("/api/export")
async def export_endpoint():
    """Compliance tooling: full data-portability export of everything the
    platform holds about this operator (JSON bundle, commander only)."""
    if not _commander():
        return _locked()
    import json as _json
    import time as _t

    def _read(p):
        try:
            return _json.loads((ROOT / p).read_text(encoding="utf-8"))
        except Exception:
            return None

    bundle = {
        "product": "Bobbiey UCS",
        "exported_at": _t.time(),
        "operator": state["rbac"].get("operator"),
        "operator_memory": _read("operator_memory.json"),
        "notes": _read("notes.json"),
        "productivity": _read("productivity.json"),
        "team_memory": _read("team_memory.json"),
        "operators": _load_operators(),
        "audit_recent": state["audit"].recent(120),
    }
    await _audit("data.export", "full compliance export generated")
    return bundle


# ═══ PHASE 2 · MULTI-AGENT INTELLIGENCE + PRODUCT EVOLUTION ═══════

@app.get("/api/orchestrator")
async def orchestrator_endpoint():
    return state["orchestrator"].snapshot()


@app.get("/api/team-memory")
async def team_memory_endpoint():
    return state["team_memory"].snapshot()


# ═══ PHASE 6 · MONETIZATION (editions · AI credits · entitlements) ═══

@app.get("/api/billing")
async def billing_endpoint():
    return {**state["billing"].snapshot(), "license": state["licensing"].snapshot()}


# ═══ SYSTEM · version, updates, shutdown (updater.py) ═══

def _host_only(request: Request) -> bool:
    return _is_loopback(request.client.host if request.client else "")


def _hands(request: Request) -> bool:
    """May this request give orders to the computer itself and answer its approvals? This PC, or a phone the operator gave FULL CONTROL
    at this PC (mobile.py), and that only over https. Everything else that is host-only stays host-only."""
    if _host_only(request):
        return True
    p = AUTH.phone(request.cookies.get("bucs_phone", ""))
    return bool(p and p["control"] and request.url.scheme in ("https", "wss"))


def _exit_soon(reason: str) -> None:
    """Flag the launcher (shutdown = close, restart = relaunch), then stop uvicorn
    the same way Ctrl+C does, so the lifespan shuts every subsystem down cleanly."""
    import signal
    request_exit(Path(__file__).parent, reason)
    asyncio.get_running_loop().call_later(0.8, signal.raise_signal, signal.SIGINT)
    _end_anyway(reason)


def _end_anyway(reason: str) -> None:
    """v10.2: a thread that waited for a slow answer kept the closed BUCS in memory and its restart from coming back. Now BUCS ends 1.5 s after
    everything is saved and switched off, at the latest after 9 s, and writes down what it did not wait for: names of functions, no contents."""
    if state.get("ending"):
        return
    state["ending"], loop = reason, asyncio.get_running_loop()

    def gone():
        end = time.time() + 9
        while time.time() < end and time.time() - state.get("closed_at", end) < 1.5:
            time.sleep(0.1)
        try:
            import faulthandler
            with open(Path(__file__).parent / ".update" / "closing.log", "w", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {reason}: ended without waiting for these\n")
                for t in asyncio.all_tasks(loop):
                    f.write(f"task {getattr(t.get_coro(), '__qualname__', '?')}: " + " < ".join(f"{Path(s.f_code.co_filename).name}:{s.f_lineno}" for s in t.get_stack(limit=3)) + "\n")
                f.flush()
                faulthandler.dump_traceback(file=f, all_threads=True)
        except Exception:
            pass
        if "evolution_sandbox" in sys.modules:
            sys.modules["evolution_sandbox"].stop_all()
        os._exit(0)
    threading.Thread(target=gone, daemon=True, name="closing").start()


state["exit_soon"] = _exit_soon                                # SELF-HEALING restarts BUCS this way (selfheal.py)


# ═══ FEATURE MODULES (disaster.py, devices.py, secagent.py) ═══
# Each module exposes build_router(ctx) -> APIRouter and may expose async start(ctx) for a
# background loop. ctx gives it the shared state, the audit log and the role checks, so a
# module never imports main.py.
import importlib  # noqa: E402

FEATURE_MODULES = ("addons", "disaster", "devices", "secagent", "computeruse", "phone", "evolution", "agentos", "globalmap",
                   "dashboard_context", "together", "tray", "mobilesections", "customagents", "openintel", "dictation", "globalmap_live", "privacyshield", "regionmap", "doomsentinel", "connectors", "osint", "devicemesh", "timemachine", "zones", "correlate", "brief", "trips", "radar", "adsbgate", "movement", "skywindow", "offlineai", "toolactions", "audiodevices", "screens", "sectionactions", "tactical", "tripwires", "travel", "alwayson", "truth", "horizon", "swarm", "hyperdrive", "frontier", "arena", "lens", "forge", "awareness", "earth", "devicefix", "talk", "autopilot", "dashhands", "links", "scout", "watchtower", "skills", "sidekick", "hotline", "eyes", "mouth", "homelink", "reflex", "webhands", "programs", "connection", "liveline", "mobile", "quote", "healthlink", "smartgear", "intelligence", "futures", "dumbthings", "dayfilm")
state["app"] = app            # v9.17: section readers (dashboard_context) need the ASGI app for live snapshots
_feature_ctx = {"state": state, "app": app, "audit": lambda action, detail="": _audit(action, detail),
                "commander": lambda: _commander(), "host_only": lambda request: _host_only(request),
                "hands": lambda request: _hands(request), "auth": AUTH,
                "ws_gate": lambda ws: _ws_refused(ws)}
for _name in FEATURE_MODULES:
    try:
        _m = importlib.import_module(_name)
        app.include_router(_m.build_router(_feature_ctx))
        state.setdefault("feature_modules", {})[_name] = _m
        if _name == "evolution" and hasattr(_m, "timing_middleware"):   # passive API timing for the evolution loop
            app.middleware("http")(_m.timing_middleware)
    except Exception as _e:      # one broken module must never take the dashboard down
        print(f"[features] {_name} not loaded: {type(_e).__name__}: {_e}")


from hearsout import HearsOut  # noqa: E402
app.add_middleware(HearsOut)          # the outermost one: it has to come after every other


# ═══ SELF-HEALING (selfheal.py) ═══

@app.get("/api/health")
async def health_endpoint():
    sh = state.get("selfheal")
    return sh.snapshot() if sh else {"overall": "unknown", "checks": {}}


@app.post("/api/health/run")
async def health_run():
    """Run every check now. Repairs only if auto-repair is on (commander for manual repair)."""
    return await state["selfheal"].run_checks(repair=state["selfheal"].auto and _commander())


class AutoReq(BaseModel):
    on: bool


@app.post("/api/health/auto")
async def health_auto(req: AutoReq):
    if not _commander():
        return _locked()
    sh = state["selfheal"]
    sh.auto = bool(req.on)
    sh._save()
    await _audit("selfheal.auto", "auto-repair " + ("on" if sh.auto else "off"))
    snap = sh.snapshot()
    await state["hub"].broadcast({"type": "selfheal", "overall": snap.get("overall")})
    return snap


@app.post("/api/health/diagnose")
async def health_diagnose():
    if not _commander():
        return _locked()
    sh = state["selfheal"]
    if not sh.checks:
        await sh.run_checks(repair=False)
    return await sh.diagnose()


@app.post("/api/health/engineer")
async def health_engineer():
    """Hand the current diagnosis to engineering mode — it proposes a fix; nothing is applied
    without the commander's explicit approval in the ENGINEERING panel."""
    if not _commander():
        return _locked()
    sh = state["selfheal"]
    if not sh.ai:
        await sh.diagnose()
    problems = "; ".join(f"{k}: {v['detail']}" for k, v in sh.checks.items() if v["status"] in ("fail", "warn"))
    req = ("Self-healing watchdog report — " + (problems or "no failing checks") +
           ". AI diagnosis: " + (sh.ai or {}).get("text", "")[:400])
    return await state["dev"].diagnose(req[:900])


@app.get("/api/system/version")
async def system_version():
    up = state.get("updater")
    return up.snapshot() if up else {"version": "unknown"}


@app.post("/api/system/update/check")
async def system_update_check(request: Request):
    if not _host_only(request):
        return JSONResponse({"ok": False, "error": "updates are managed on the host machine"}, status_code=403)
    return await state["updater"].check()


@app.post("/api/system/update/apply")
async def system_update_apply(request: Request):
    if not _host_only(request):
        return JSONResponse({"ok": False, "error": "updates are managed on the host machine"}, status_code=403)
    res = await state["updater"].apply()
    if "audit" in state:
        await _audit("system.update", f"{res.get('from')} → {res.get('to')}" if res.get("ok") else f"refused: {res.get('error')}")
    if res.get("ok"):
        await state["hub"].broadcast({"type": "system", "event": "restarting",
                                      "msg": f"Updating BUCS {res['from']} → {res['to']} — restarting"})
        _exit_soon("restart")
    return res


@app.post("/api/system/shutdown")
async def system_shutdown(request: Request):
    if not _host_only(request):
        return JSONResponse({"ok": False, "error": "BUCS can only be shut down from this computer"}, status_code=403)
    if "audit" in state:
        await _audit("system.shutdown", "shut down from the dashboard")
    if "hub" in state:
        await state["hub"].broadcast({"type": "system", "event": "shutdown", "msg": "BUCS is shutting down"})
    _exit_soon("shutdown")
    return {"ok": True}


class LicenseReq(BaseModel):
    key: str


@app.get("/api/license")
async def license_status():
    return state["licensing"].snapshot()


@app.post("/api/license/activate")
async def license_activate(req: LicenseReq):
    lic = state["licensing"]
    res = lic.activate(req.key)
    state["providers"]._apply()
    if res.get("ok") and "start_runtime" in state:
        await state["start_runtime"]()            # bring every system online now
    if "audit" in state:
        await _audit("license.activate", "ok" if res.get("ok") else f"refused: {res.get('error', '')[:80]}")
    if res.get("ok") and "hub" in state:
        await _sync("licence")
        await state["hub"].broadcast({"type": "models-updated"})   # cloud brains unlock
    return res


@app.post("/api/license/deactivate")
async def license_deactivate():
    if not _commander():
        return _locked()
    await _audit("license.deactivate", "licence removed from this install")
    res = state["licensing"].deactivate()
    state["providers"]._apply()
    await _sync("licence")
    await state["hub"].broadcast({"type": "models-updated"})
    return res


class IssueReq(BaseModel):
    customer: str
    days: int = 30
    install_id: str | None = None
    payment_ref: str | None = None


@app.post("/api/license/issue")
async def license_issue(req: IssueReq):
    """Owner only: sign a licence key after confirming a UPI payment."""
    if not _commander():
        return _locked()
    res = state["licensing"].issue(req.customer, req.days, req.install_id, req.payment_ref)
    if res.get("ok"):
        r = res["record"]
        await _audit("license.issue", f"{r['id']} · {r['to']} · {req.days} d · ref {r['payment_ref'] or '—'}")
    return res


@app.get("/api/license/issued")
async def license_issued():
    lic = state["licensing"]
    if not lic.owner:
        return {"ok": False, "error": "owner only"}
    rows = lic.issued()
    now = time.time()
    return {"ok": True, "count": len(rows),
            "active": sum(1 for r in rows if r.get("exp", 0) > now),
            "issued": rows[:50]}


# ═══ MARKET WATCH · live prices (CoinGecko public API, no key, cached 2 min) ═══
_MARKET: dict = {"ts": 0, "data": None, "error": None}
MARKET_IDS = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL", "polygon-ecosystem-token": "POL"}


@app.get("/api/market")
async def market_watch():
    if time.time() - _MARKET["ts"] > 120:
        try:
            async with httpx.AsyncClient(timeout=12) as c:
                r = await c.get("https://api.coingecko.com/api/v3/simple/price",
                                params={"ids": ",".join(MARKET_IDS), "vs_currencies": "usd,inr",
                                        "include_24hr_change": "true"})
                r.raise_for_status()
                raw = r.json()
            _MARKET.update(ts=time.time(), error=None, data=[
                {"symbol": sym, "id": cid, "usd": raw[cid].get("usd"), "inr": raw[cid].get("inr"),
                 "change_24h": raw[cid].get("usd_24h_change")}
                for cid, sym in MARKET_IDS.items() if cid in raw])
        except Exception as e:
            _MARKET.update(ts=time.time(), error=str(e)[:120])
    return {"assets": _MARKET["data"] or [], "fetched_at": _MARKET["ts"],
            "error": _MARKET["error"], "source": "CoinGecko public API"}


# ═══ PHASE 6 · WEB3 COMMAND CENTER (optional, modular) ═══════════

@app.get("/api/web3")
async def web3_endpoint():
    return await state["web3"].snapshot()


class Web3Toggle(BaseModel):
    on: bool


@app.post("/api/web3/toggle")
async def web3_toggle(req: Web3Toggle):
    if not _commander():
        return _locked()
    res = await state["web3"].set_enabled(req.on)
    await _audit("web3.toggle", f"Web3 module {'enabled' if req.on else 'disabled'}")
    return res


# ── wallet ───────────────────────────────────────────────────────

class WalletReq(BaseModel):
    address: str
    chain_id: int | str | None = None
    label: str | None = ""


@app.post("/api/web3/wallet")
async def web3_wallet(req: WalletReq):
    res = await state["web3"].connect_wallet(req.address, req.chain_id, req.label or "")
    if res.get("ok"):
        await _audit("web3.wallet", f"wallet connected {req.address[:10]}…")
    return res


@app.post("/api/web3/wallet/disconnect")
async def web3_wallet_disconnect():
    return await state["web3"].disconnect_wallet()


@app.post("/api/web3/wallet/refresh")
async def web3_wallet_refresh():
    w = await state["web3"].wallet.refresh()
    return {"ok": w is not None, "wallet": w}


@app.get("/api/web3/transactions")
async def web3_transactions():
    return await state["web3"].wallet.transactions()


# ── blockchain ───────────────────────────────────────────────────

@app.get("/api/web3/chain")
async def web3_chain(chain_id: int | None = None):
    return await state["web3"].chain.status(chain_id)


@app.get("/api/web3/chains")
async def web3_chains():
    """Live status across the supported networks (for the network selector)."""
    w3 = state["web3"]
    ids = [c["chain_id"] for c in w3.config.known_chains()][:5]
    return {"chains": await w3.chain.multi_status(ids)}


# ── governance ───────────────────────────────────────────────────

class ProposalReq(BaseModel):
    title: str
    body: str | None = ""


@app.post("/api/web3/governance/propose")
async def web3_propose(req: ProposalReq):
    if not _commander():
        return _locked()
    w3 = state["web3"]
    author = (w3.wallet.current or {}).get("address", "operator")
    res = await w3.governance.create(req.title, req.body or "", author)
    if res.get("ok"):
        await _audit("web3.propose", res["proposal"]["id"] + " " + req.title[:60])
    return res


class VoteReq(BaseModel):
    proposal_id: str
    choice: str          # "for" | "against"


@app.post("/api/web3/governance/vote")
async def web3_vote(req: VoteReq):
    w3 = state["web3"]
    addr = (w3.wallet.current or {}).get("address")
    res = await w3.governance.vote(req.proposal_id, addr, req.choice,
                                   w3._voting_power())
    if res.get("ok"):
        w3.analytics.log("governance", f"voted {req.choice} on {req.proposal_id}")
        await _audit("web3.vote", f"{req.proposal_id} → {req.choice}")
    return res


# ── treasury ─────────────────────────────────────────────────────

class TreasuryMoveReq(BaseModel):
    reserve: str
    delta: float
    note: str | None = ""


@app.post("/api/web3/treasury/record")
async def web3_treasury_record(req: TreasuryMoveReq):
    if not _commander():
        return _locked()
    res = await state["web3"].treasury.record(req.reserve, req.delta, req.note or "")
    await _audit("web3.treasury", f"{req.reserve} {req.delta:+,.0f}")
    return res


# ── marketplace ──────────────────────────────────────────────────

class SlugReq(BaseModel):
    slug: str


@app.post("/api/web3/marketplace/install")
async def web3_install(req: SlugReq):
    if not _commander():
        return _locked()
    res = await state["web3"].marketplace.install(req.slug)
    if res.get("ok"):
        await _audit("web3.install", req.slug)
    return res


@app.post("/api/web3/marketplace/uninstall")
async def web3_uninstall(req: SlugReq):
    if not _commander():
        return _locked()
    return await state["web3"].marketplace.uninstall(req.slug)


class PublishReq(BaseModel):
    name: str
    kind: str = "plugin"
    desc: str | None = ""
    price: float = 0


@app.post("/api/web3/marketplace/publish")
async def web3_publish(req: PublishReq):
    if not _commander():
        return _locked()
    w3 = state["web3"]
    author = (w3.wallet.current or {}).get("address", "operator")
    res = await w3.marketplace.publish(req.name, req.kind, req.desc or "",
                                       req.price, author)
    if res.get("ok"):
        await _audit("web3.publish", req.name[:60])
    return res


# ── configuration (token contract, treasury address, keys) ───────

@app.get("/api/web3/config")
async def web3_config_get():
    return state["web3"].config.data


@app.post("/api/web3/config")
async def web3_config_set(patch: dict):
    """Point the layer at a real token/treasury later — no code change needed."""
    if not _commander():
        return _locked()
    w3 = state["web3"]
    w3.config.update(patch or {})
    w3.token._live_cache = None      # force a fresh contract read
    await _audit("web3.config", ", ".join(list((patch or {}).keys()))[:80])
    return {"ok": True, "config": w3.config.data}


# ═══ PHASE 4 · MULTI-SITE FLEET ══════════════════════════════════

@app.get("/api/fleet")
async def fleet_endpoint():
    snap = state["fleet"].snapshot()
    # geo-locate nodes for the maps: the fleet site (host public-IP location),
    # with a small deterministic per-node offset so co-located nodes are visible
    geo = _travel_geo() or await _detected_geo()
    base_lat, base_lon = geo.get("lat"), geo.get("lon")          # no location known: no pin, never a made-up one
    for n in snap.get("nodes", []) if base_lat is not None and base_lon is not None else []:
        h = sum(ord(c) for c in (n.get("node_id") or "x"))
        n["lat"] = round(base_lat + ((h % 21) - 10) * 0.013, 4)
        n["lon"] = round(base_lon + (((h // 21) % 21) - 10) * 0.013, 4)
        n["site"] = geo.get("city")
    snap["site"] = {"city": geo.get("city"), "region": geo.get("region"),
                    "country": geo.get("country"), "lat": base_lat, "lon": base_lon}
    if not rights.origin()["full"]:                       # who may only see gets the figures, not the addresses and what is plugged in
        snap["nodes"] = [{k: v for k, v in n.items() if k not in ("ip", "net", "volumes", "peripherals", "node_id")} for n in snap["nodes"]]
    return snap


@app.post("/api/fleet/report")
async def fleet_report(report: dict, request: Request):
    """A node agent pushes its telemetry here. Token-gated (crosses machines)."""
    import hmac
    token = request.headers.get("x-fleet-token", "")
    if not hmac.compare_digest(token.encode(), str(state.get("fleet_token") or "").encode()):
        return {"ok": False, "error": "invalid fleet token"}
    if not isinstance(report, dict) or not report.get("node_id"):
        return {"ok": False, "error": "bad report"}
    # record the node's reachable IP so the host can route inference to its
    # Ollama endpoint (on-prem AI cluster)
    report["ip"] = request.client.host if request.client else None
    return await state["fleet"].ingest_and_notify(report)


@app.get("/api/cluster")
async def cluster_endpoint():
    """On-prem AI cluster: fleet nodes that can serve inference, aggregate GPU."""
    snap = state["fleet"].snapshot()
    providers, total_models, gpu_nodes = [], 0, 0
    for n in snap.get("nodes", []):
        oll = n.get("ollama") or {}
        gpu = n.get("gpu")
        if gpu is not None:
            gpu_nodes += 1
        if oll.get("available"):
            total_models += oll.get("count", 0)
            providers.append({
                "node_id": n.get("node_id"), "name": n.get("name"),
                "ip": n.get("ip") if rights.origin()["full"] else None, "status": n.get("status"),
                "gpu": gpu, "models": oll.get("models", []),
                "count": oll.get("count", 0), "is_local": n.get("is_local"),
                "port": oll.get("port", 11434),
            })
    llm = state["local_llm"]
    return {
        "providers": providers,
        "provider_count": len(providers),
        "total_models": total_models,
        "gpu_nodes": gpu_nodes,
        "active_endpoint": llm.base_url,
        "active_model": llm.model,
        "routed_remote": bool(getattr(llm, "remote_node", None)),
        "remote_node": getattr(llm, "remote_node", None),
    }


class ClusterRouteReq(BaseModel):
    node_id: str | None = None    # route brain to this node's Ollama; None = back to local


@app.post("/api/cluster/route")
async def cluster_route(req: ClusterRouteReq):
    """Route the brain's inference to a fleet node's Ollama endpoint (or back
    to the local endpoint). Commander only."""
    if not _commander():
        return _locked()
    llm = state["local_llm"]
    brain = state["brain"]
    if not req.node_id:
        llm.base_url = os.getenv("LOCAL_LLM_URL", "http://127.0.0.1:11434/v1").rstrip("/")
        llm.remote_node = None
        await llm.probe()
        await _audit("cluster.route", "inference routed back to local endpoint")
        await state["hub"].broadcast({"type": "models-updated"})
        return {"ok": True, "endpoint": llm.base_url, "remote": False}
    node = next((n for n in state["fleet"].snapshot()["nodes"]
                 if n.get("node_id") == req.node_id), None)
    if not node or not node.get("ip"):
        return {"ok": False, "error": "node not found or has no reachable IP"}
    oll = node.get("ollama") or {}
    if not oll.get("available"):
        return {"ok": False, "error": "that node is not advertising Ollama"}
    llm.base_url = f"http://{node['ip']}:{oll.get('port', 11434)}/v1"
    llm.remote_node = node.get("name")
    brain.force_local = True
    ok = await llm.probe()
    llm.save_pref(force_local=True)
    await _audit("cluster.route", f"inference routed to {node.get('name')} ({llm.base_url})")
    await state["hub"].broadcast({"type": "log", "level": "info",
                                  "msg": f"cluster: brain inference routed to node {node.get('name')}"})
    await state["hub"].broadcast({"type": "models-updated"})
    return {"ok": True, "endpoint": llm.base_url, "remote": True,
            "node": node.get("name"), "reachable": ok}


@app.get("/api/fleet/token")
async def fleet_token(request: Request):
    """Reveal the fleet token ONLY to a local request on the host — so the
    operator can copy it into agents, without leaking it to remote viewers."""
    client = (request.client.host if request.client else "")
    if client not in ("127.0.0.1", "::1", "localhost"):
        return {"ok": False, "error": "token is only readable from the host machine"}
    return {"ok": True, "token": state.get("fleet_token")}


@app.get("/api/fleet/paircode")
async def fleet_paircode(request: Request):
    """The short access code for another computer: shown on this PC only."""
    if not _host_only(request):
        return {"code": None, "server": "", "error": "The code is shown on the PC only."}
    import socket as _s
    return {"code": state.get("pair_code"), "server": _s.gethostname()}


@app.post("/api/fleet/paircode/rotate")
async def fleet_paircode_rotate():
    if not _commander():
        return _locked()
    code = _new_pair_code()
    state["pair_code"] = code
    try:
        PAIRCODE_FILE.write_text(code, encoding="utf-8")
    except Exception:
        pass
    await _audit("fleet.paircode_rotate", "pairing access code rotated")
    await _sync("fleet")                        # topic only: each viewer re-reads the code itself
    return {"ok": True, "code": code}


class PairReq(BaseModel):
    code: str


@app.post("/api/fleet/pair")
async def fleet_pair(req: PairReq, request: Request):
    """A new node exchanges the short access code for the fleet token.
    Rate-limited per IP (reuses the auth lockout) so the code can't be guessed."""
    import socket as _s
    ip = request.client.host if request.client else "?"
    locked = AUTH.is_locked(ip)
    if locked:
        return {"ok": False, "error": f"too many attempts — locked out {locked}s"}
    if (req.code or "").strip().upper() != str(state.get("pair_code", "")).upper():
        AUTH.record_failure(ip)
        await _audit("fleet.pair_failed", f"bad access code from {ip}")
        return {"ok": False, "error": "invalid access code"}
    AUTH.clear_failures(ip)
    await _audit("fleet.pair", f"new node paired from {ip}")
    await state["hub"].broadcast({"type": "log", "level": "info",
                                  "msg": f"fleet: a new node paired from {ip}"})
    return {"ok": True, "token": state["fleet_token"], "server": _s.gethostname()}


# ═══ PHASE 5 · SUPERVISED DECISION SUPPORT ═══════════════════════

@app.get("/api/decisions")
async def decisions_endpoint():
    return state["decisions"].snapshot()


class DecisionReq(BaseModel):
    id: str


@app.post("/api/decisions/execute")
async def decisions_execute(req: DecisionReq):
    if not _commander():
        return _locked()
    res = await state["decisions"].execute(req.id, approved_by=state["rbac"]["operator"])
    await _sync("decisions")
    return res


@app.post("/api/decisions/dismiss")
async def decisions_dismiss(req: DecisionReq):
    if not _commander():
        return _locked()
    res = await state["decisions"].dismiss(req.id)
    await _sync("decisions")
    return res


class AutonomyReq(BaseModel):
    on: bool


@app.post("/api/decisions/autonomy")
async def decisions_autonomy(req: AutonomyReq):
    if not _commander():
        return _locked()
    res = await state["decisions"].set_autonomy(req.on)
    await _sync("decisions")
    return res


@app.get("/api/roadmap")
async def roadmap_endpoint():
    return state["roadmap"].snapshot()


@app.get("/api/recommendations")
async def recommendations_endpoint():
    return {"recommendations": state["insights"].recommendations(
        productivity=state.get("productivity"),
        orchestrator=state.get("orchestrator"))}


@app.get("/api/productivity")
async def productivity_get():
    return state["productivity"].snapshot()


class ProdReq(BaseModel):
    action: str            # task | task_done | focus_start | focus_stop
    text: str | None = None
    minutes: int | None = None     # action=goal: daily deep-work target


@app.post("/api/productivity")
async def productivity_post(req: ProdReq):
    if not _commander():
        return _locked()
    p = state["productivity"]
    acts = {"task": lambda: p.set_task(req.text or ""), "task_done": p.complete_task,
            "focus_start": p.focus_start, "focus_stop": p.focus_stop,
            "goal": lambda: p.set_goal(req.minutes)}
    if req.action not in acts:
        return {"error": f"unknown action: {req.action}"}
    await _audit("productivity." + req.action,
                 (req.text or "")[:60] if req.action != "goal" else f"{req.minutes} min/day")
    res = await acts[req.action]()
    await _sync("productivity")
    return res


@app.get("/api/knowledge/stats")
async def knowledge_stats():
    return state["knowledge"].stats()


@app.get("/api/knowledge/search")
async def knowledge_search(q: str = ""):
    return state["knowledge"].search(q)


class AskKB(BaseModel):
    query: str


@app.post("/api/knowledge/ask")
async def knowledge_ask(req: AskKB):
    return await state["knowledge"].ask(req.query.strip()[:200])


@app.post("/api/livefacts/sources")
async def livefacts_sources(req: AskKB):
    """Citations (title/source/url) of the live sources fetched for this question in the last
    2 min, so the dashboard can link an answer back to them. Read-only, nothing is fetched here."""
    import livefacts
    return {"sources": livefacts.sources_for(req.query.strip()[:500])}


@app.post("/api/threats/ack/{event_id}")
async def threats_ack(event_id: str):
    if not _commander():
        return _locked()
    ok = state["threats"].acknowledge(event_id)
    if ok:
        await _audit("incident.ack", f"incident {event_id} acknowledged")
    if ok:
        await state["hub"].broadcast({"type": "log", "level": "info",
                                      "msg": f"incident {event_id} acknowledged by operator"})
    return {"ok": ok}


@app.get("/api/models/stats")
async def models_stats():
    """Local AI Control Center: running models (RAM/VRAM/context via Ollama
    /api/ps), measured latency + tokens/sec, and host memory headroom."""
    import psutil
    llm = state["local_llm"]
    vm = psutil.virtual_memory()
    return {
        "running": await llm.running(),
        "perf": llm.perf(),
        "selected": llm.model,
        "force_local": getattr(state["brain"], "force_local", False),
        "endpoint_online": llm.available,
        "host_ram_used_gb": round((vm.total - vm.available) / 1e9, 1),
        "host_ram_total_gb": round(vm.total / 1e9, 1),
    }


_agenda_summary_cache = {"ts": 0.0, "text": None, "sig": None}


@app.get("/api/agenda/summary")
async def agenda_summary():
    """AI-generated one-paragraph schedule summary (cached 10 min per-day-shape)."""
    import time as _t
    snap = state["agenda"].snapshot()
    intel = snap.get("intel") or {}
    if intel.get("source") != "google":
        return {"summary": None, "reason": "calendar not connected"}
    sig = f"{intel.get('meetings_today')}·{intel.get('next_title')}·{intel.get('conflicts')}"
    now = _t.time()
    if (_agenda_summary_cache["text"] and _agenda_summary_cache["sig"] == sig
            and now - _agenda_summary_cache["ts"] < 600):
        return {"summary": _agenda_summary_cache["text"], "cached": True}
    facts = (
        f"{intel.get('meetings_today', 0)} meetings today ({intel.get('meeting_minutes', 0)} min, "
        f"{intel.get('density')}), conflicts: {intel.get('conflicts', 0)}, "
        f"largest free block {intel.get('largest_free_block_min', 0)} min. "
        + (f"Currently in: {intel['current_title']} (ends in {intel['current_ends_min']} min). "
           if intel.get("current_title") else "")
        + (f"Next: {intel['next_title']} in {intel['next_in_min']:.0f} min."
           if intel.get("next_title") else "Nothing else scheduled.")
    )
    text = await state["brain"].think(
        "Summarize this schedule in ONE crisp butler-toned sentence with the "
        "single most useful planning insight: " + facts,
        system="You are JARVIS summarizing sir's calendar. One sentence, plain text.",
        agent="captain", fast=True, timeout=45)
    if not text or text.lstrip().startswith("[brain"):
        text = facts
    text = text.strip()[:300]
    _agenda_summary_cache.update(ts=now, text=text, sig=sig)
    return {"summary": text}


# core dashboard editing (notes, tasks, local events, clocks, quick access, …): coreedit.py
import sys as _sys
import coreedit
app.include_router(coreedit.build_router(_sys.modules[__name__]))


# live link: id of this server run (the tab notices restarts) and keep-alive timing
BOOT_ID = f"{os.getpid()}-{int(time.time())}"
WS_HEARTBEAT = 5.0
WS_SEND_TIMEOUT = 30.0


def _read_version() -> str:
    try:
        return (Path(__file__).parent / "VERSION").read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _ws_refused(ws: WebSocket) -> int:
    """Why this WebSocket must be closed (its close code), or 0. The same perimeter as HTTP: loopback is trusted; remote needs
    the session cookie (sent automatically by the logged-in browser) or ?token="""
    client = ws.client.host if ws.client else ""
    why = _origin_problem("GET", ws.headers.get("host", ""), ws.headers.get("origin"),
                          ws.headers.get("sec-fetch-site"), _is_loopback(client), True)
    if why:                                     # a foreign page can't listen in on the live feed
        return 1008
    if not _is_loopback(client):
        cookie = ws.cookies.get("bucs_session", "")
        token = ws.query_params.get("token", "")
        if AUTH.phone(ws.cookies.get("bucs_phone", "")) is None and not (AUTH.password_set and (AUTH.verify_session(cookie) or AUTH.verify_api_token(token))):
            return 1008
    lic = state.get("licensing")
    return 4402 if lic is not None and not lic.paid else 0       # 4402: unlicensed customer install


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    refused = _ws_refused(ws)
    if refused:
        await ws.close(code=refused)
        return
    await ws.accept()
    hub: Hub = state["hub"]
    q = hub.subscribe()

    async def send(msg):
        # what is the commander's own goes only to who may read it in its section (asked for each message: a right can be taken away meanwhile)
        rights.ORIGIN.set(("", "", _commander()) if _host_only(ws) else _from_afar(ws, ws.query_params.get("token", "")))
        if (msg := rights.heard(state, msg)) is None:
            return
        # a send that can't finish in 30 s means the other end is gone: close, the tab reconnects
        await asyncio.wait_for(ws.send_json(msg), WS_SEND_TIMEOUT)

    cards, own = state.get("phone_cards"), AUTH.phone(ws.cookies.get("bucs_phone", ""))
    if cards and own and cards.line(own["id"], True):      # this phone listens now: its card on the dashboard says so
        await hub.broadcast({"type": "mobile"})
    try:
        await send({
            "type": "snapshot",
            "agents": [a.snapshot() for a in state["team"].values()],
            "boot": BOOT_ID, "version": _read_version(),
        })
        for msg in hub.recent[-30:]:
            await send(msg)
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), WS_HEARTBEAT)
            except asyncio.TimeoutError:
                msg = {"type": "hb", "boot": BOOT_ID}      # quiet spell: prove the link is alive
            if _ws_refused(ws) == 1008:                    # signed out or removed meanwhile: the line ends too, before the next word
                break
            await send(msg)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except Exception:                               # closed mid-send, reset by the OS, …
        pass
    finally:
        hub.unsubscribe(q)
        if cards and own and cards.line(own["id"], False):
            await hub.broadcast({"type": "mobile"})
        try:
            await ws.close()
        except Exception:
            pass
