"""MICROPHONE ON / OFF · one press, for everybody (v11.2).

Until now the voice listener ran only where somebody had written JARVIS_VOICE=1 into the settings file and installed the speech parts by hand. On a
customer's computer SIDEKICK was deaf, and its microphone key did nothing. Now the key fetches what is missing (after a yes: it is a download), starts
the listener while BUCS runs, and remembers the choice. The settings file still counts until the switch has been used once.

Only on the computer itself: nobody switches a microphone on from somewhere else.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import addons

FILE = Path(__file__).parent / ".update" / "voicepower.json"
MODEL_MB = {"tiny": 76, "base": 146, "small": 485, "medium": 1530, "distil-small": 335, "distil-large-v3": 1510, "large-v3": 3090}


def wanted(file: Path = None) -> bool:
    try:
        on = json.loads((file or FILE).read_text(encoding="utf-8")).get("on")
        if isinstance(on, bool):
            return on
    except (OSError, ValueError, AttributeError):
        pass
    return os.getenv("JARVIS_VOICE") == "1"


def keep(on: bool, file: Path = None) -> None:
    f = file or FILE
    try:
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps({"on": on}), encoding="utf-8")
    except OSError:
        pass                                                     # it works now, and is asked again after the next start


def model() -> str:
    return os.getenv("JARVIS_WHISPER_MODEL") or "small"


def model_dir(name: str = "") -> Path:
    root = os.getenv("HF_HUB_CACHE") or (Path(os.getenv("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub")
    return Path(root) / f"models--Systran--faster-{'' if (name or model()).startswith('distil') else 'whisper-'}{(name or model()).replace('distil-', 'distil-whisper-', 1)}"


def model_mb(name: str = "") -> int:
    n = (name or model()).removesuffix(".en")
    return MODEL_MB.get(n, 485)


def have_model(name: str = "") -> bool:
    if os.path.isdir(name or model()):
        return True
    return any(p.is_file() for p in model_dir(name).glob("snapshots/*/model.bin"))


def got_mb(name: str = "") -> int:
    """What has arrived so far, counted in the folder itself."""
    try:
        return round(sum(p.stat().st_size for p in model_dir(name).glob("blobs/*")) / 1e6)
    except OSError:
        return 0


def missing() -> int:
    """How many MB have to be fetched before BUCS can hear. 0: everything is here."""
    return (0 if addons.installed("voice") else addons.view("voice")["mb"]) + (0 if have_model() else model_mb())


class Power:
    def __init__(self, state: dict, file: Path = None) -> None:
        self.state, self.file, self.job, self.err, self.t = state, file or FILE, None, "", 0.0

    def view(self) -> dict:
        v, busy = self.state.get("voice"), self.job is not None and not self.job.done()
        s = str(getattr(v, "status", "") or "")
        need = 0 if v is not None or busy else missing()
        d = {"ok": True, "on": v is not None or busy, "need_mb": need, "model": model(), "pct": None, "error": "", "asleep": bool(getattr(v, "hf_asleep", False))}
        part = addons.BUSY.get("voice")
        if busy and v is None:
            return {**d, "state": "parts", "line": "Fetching the listening part" + (f": {part['step']}" if part and part.get("step") not in (None, "starting") else "") + "…"}
        if v is None:
            return {**d, "state": "off", "error": self.err,
                    "line": self.err or ("The microphone is off. Switching it on fetches about " + f"{need} MB, once." if need else "The microphone is off.")}
        if s.startswith("loading") and not have_model(getattr(v, "model_name", "")):
            got, all_ = got_mb(getattr(v, "model_name", "")), model_mb(getattr(v, "model_name", ""))
            return {**d, "state": "model", "pct": min(99, round(got * 100 / all_)), "line": f"Fetching the speech model: {got} of about {all_} MB…"}
        if s.startswith("error"):
            return {**d, "state": "error", "error": s[7:].strip(), "line": f"The microphone stopped: {s[7:].strip()[:140]}"}
        if s == "listening":
            return {**d, "state": "on", "line": "The microphone is on, but paused." if d["asleep"] else "Listening. The sound never leaves this computer."}
        if s.startswith("waiting"):
            return {**d, "state": "wait", "line": "No microphone answers. Plug one in, or allow BUCS to use it in the privacy settings of this computer."}
        return {**d, "state": "start", "line": "Starting the listener…"}

    async def tell(self) -> None:
        await self.state["hub"].broadcast({"type": "voice-power", **self.view()})

    async def on(self, fetch: bool = False) -> dict:
        if self.state.get("voice") is not None or (self.job and not self.job.done()):
            keep(True, self.file)
            return self.view()
        need = await asyncio.to_thread(missing)
        if need and not fetch:
            return {**self.view(), "ok": False, "need_mb": need,
                    "error": f"I need my ears first: about {need} MB from the internet, once. Press again to fetch them."}
        self.err = ""
        self.job = asyncio.create_task(self._start())
        await asyncio.sleep(0)
        return self.view()

    async def _start(self) -> None:
        try:
            if not addons.installed("voice"):
                addons.BUSY["voice"] = {"pct": None, "step": "starting"}

                async def step(pct, text):
                    addons.BUSY["voice"] = {"pct": pct, "step": text}
                    await self.tell()
                try:
                    await addons.install("voice", step)
                finally:
                    addons.BUSY.pop("voice", None)
            st = self.state
            v = st["make_voice"]()
            v.engine = st.get("engine")
            st["voice"] = v
            keep(True, self.file)
            if st.get("runtime_started"):
                st.setdefault("runtime_factories", {})["voice"] = v.run
                st.setdefault("runtime_tasks", {})["voice"] = asyncio.create_task(v.run())
        except addons.Refused as e:
            self.err = f"The listening part could not be added: {e}"
        except Exception as e:                                   # noqa: BLE001 - said in the panel, and in the log
            self.err = f"The microphone could not be started ({type(e).__name__})."
        self.job = None
        await self.tell()
        last = None
        end = time.time() + 1800
        while self.state.get("voice") is not None and time.time() < end:      # the panels follow until it hears
            d = self.view()
            if (d["state"], d["pct"]) != last:
                last = d["state"], d["pct"]
                await self.tell()
            if d["state"] in ("on", "error", "wait"):
                return
            await asyncio.sleep(1)

    async def off(self) -> dict:
        keep(False, self.file)
        st, self.err = self.state, ""
        if self.job and not self.job.done():
            self.job.cancel()
        self.job = None
        st.get("runtime_factories", {}).pop("voice", None)
        t = st.get("runtime_tasks", {}).pop("voice", None)
        st["voice"] = None
        if t is not None:
            t.cancel()
            await asyncio.wait([t], timeout=3)
        await st["hub"].broadcast({"type": "voice", "event": "off"})
        await self.tell()
        return self.view()


def power(state: dict) -> Power:
    p = state.get("voicepower")
    if p is None:
        p = state["voicepower"] = Power(state)
    return p


class Switch(BaseModel):
    on: bool
    fetch: bool = False                                          # yes, download what is missing


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    p = power(st)

    @r.get("/api/voice/power")
    async def vp_get():
        return await asyncio.to_thread(p.view)

    @r.post("/api/voice/power")
    async def vp_set(s: Switch, request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "The microphone is switched on only at the computer BUCS runs on."}, status_code=403)
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "Observer role: only the commander switches the microphone."}, status_code=403)
        d = await (p.on(s.fetch) if s.on else p.off())
        await ctx["audit"]("voice.power", "on" if s.on and d["ok"] else "off" if not s.on else "asked for the download")
        return d

    return r
