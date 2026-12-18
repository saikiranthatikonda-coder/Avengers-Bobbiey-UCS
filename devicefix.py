"""GPS FIRST · the dashboard shows where the device opening it actually is (v9.18).

Each browser that opens the dashboard asks for its own position (GPS on phones, Wi-Fi positioning on
laptops) and shows it on its own screen. The newest good fix is also reported here, so the agents, the
weather, Horizon and disaster alerts use it too.

Order of precedence (travel.dashboard_location):
  1. this device's GPS, while the location mode is "gps" (the default) and the fix is fresh
  2. a TRAVEL MODE trip or pin   3. the place set on the weather card   4. the detected (IP) location
Choosing a place yourself (a trip, a pin, the weather card) switches the mode to "manual" so GPS stops
overriding it; "📍 USE MY GPS" (or ending the trip / clearing the place) switches back.

Fixes coarser than 5 km are ignored (a PC without GPS may guess a different town). Fixes live in memory only;
just the mode is saved, in .update/location.json (private, gitignored)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

ROOT = Path(__file__).parent
FILE = ROOT / ".update" / "location.json"
FRESH_S = 3 * 3600
MAX_ACCURACY_M = 5000


def mode(state: dict | None) -> str:
    st = state if state is not None else {}
    m = st.get("location_mode")
    if m is None:
        try:
            m = json.loads(FILE.read_text(encoding="utf-8")).get("mode")
        except Exception:
            m = None
        m = m if m in ("gps", "manual") else "gps"
        st["location_mode"] = m
    return m


def set_mode(state: dict, m: str) -> str:
    m = m if m in ("gps", "manual") else "gps"
    state["location_mode"] = m
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps({"mode": m}), encoding="utf-8")
    except Exception:
        pass
    return m


def fix(state: dict | None, now: float | None = None) -> dict | None:
    f = (state or {}).get("device_fix")
    if not isinstance(f, dict):
        return None
    if (now or time.time()) - f.get("ts", 0) > FRESH_S:
        return None
    return f


def winning(state: dict | None) -> dict | None:
    """The device fix, when GPS currently decides the dashboard's location."""
    if state is None or mode(state) != "gps":
        return None
    return fix(state)


def accept(state: dict, lat: float, lon: float, accuracy: float, name: str = "", device: str = "") -> dict:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return {"ok": False, "error": "coordinates out of range"}
    if accuracy is None or accuracy <= 0 or accuracy > MAX_ACCURACY_M:
        return {"ok": False, "error": f"fix too coarse (±{round(accuracy or 0)} m); BUCS keeps the current location"}
    prev = state.get("device_fix") or {}
    state["device_fix"] = {"lat": round(lat, 6), "lon": round(lon, 6), "accuracy": round(accuracy),
                           "name": (name or prev.get("name") or "").strip()[:120], "device": (device or "").strip()[:40],
                           "ts": time.time()}
    return {"ok": True, "mode": mode(state), "used": mode(state) == "gps"}


class FixReq(BaseModel):
    lat: float
    lon: float
    accuracy: float
    name: str = ""
    device: str = ""


class ModeReq(BaseModel):
    mode: str = "gps"


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]

    def commander() -> bool:
        try:
            return bool(ctx["commander"]())
        except Exception:
            return True

    async def changed():
        try:
            await st["hub"].broadcast({"type": "location", "mode": mode(st), "source": "gps" if winning(st) else None})
        except Exception:
            pass

    @r.post("/api/geo/device")
    async def geo_device(req: FixReq):
        if not commander():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        before = winning(st)
        res = accept(st, req.lat, req.lon, req.accuracy, req.name, req.device)
        if res.get("ok") and res.get("used") and (before is None):
            await changed()
        return res

    @r.get("/api/geo/mode")
    async def geo_mode():
        f = fix(st)
        return {"ok": True, "mode": mode(st), "gps_fix": bool(f), "accuracy_m": f and f["accuracy"],
                "age_s": f and round(time.time() - f["ts"])}

    @r.post("/api/geo/mode")
    async def geo_mode_set(req: ModeReq):
        if not commander():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        m = set_mode(st, req.mode)
        await changed()
        return {"ok": True, "mode": m}

    return r
