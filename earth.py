"""GOOGLE 3D EARTH · optional Google Photorealistic 3D Tiles and Street View in the Global Activity Map (v9.18).

Google does not let other apps embed Google Earth itself. The closest real thing is Google's Map Tiles API
(photorealistic 3D cities, the same 3D data Google Earth uses), rendered here with CesiumJS. It needs the
operator's own Google Cloud API key with the Map Tiles API enabled (Street View additionally needs the Maps
Embed API). Without a key everything keeps working on the keyless globe (Esri imagery, terrain, NASA daily
imagery, live satellite/radar/webcams).

The key is stored in .update/earth.json (private, gitignored). It is a browser key by design: Google's tiles
are fetched by the browser, so the dashboard page receives it. It is given to the commander's dashboard only,
and the setup card tells the operator to restrict it to this PC's address in Google Cloud."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

ROOT = Path(__file__).parent
FILE = ROOT / ".update" / "earth.json"
KEY_RX = re.compile(r"^AIza[0-9A-Za-z_\-]{35}$")
TILES_ROOT = "https://tile.googleapis.com/v1/3dtiles/root.json"


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        from atomicio import atomic_write_text
        atomic_write_text(FILE, json.dumps(d, indent=1))
    except Exception:
        FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def valid_format(key: str) -> bool:
    return bool(KEY_RX.match((key or "").strip()))


async def check_key(key: str, client: httpx.AsyncClient | None = None, origin: str = "") -> dict:
    """Ask Google whether this key can load photorealistic 3D tiles. Returns {ok, error?}."""
    own = client is None
    c = client or httpx.AsyncClient(timeout=12)
    try:
        # a key restricted to this dashboard's address (as the setup card advises) only answers requests
        # that come "from" that address, so the check presents the dashboard's own origin
        hdr = {"Referer": origin.rstrip("/") + "/"} if re.match(r"^https?://[\w.\-\[\]:]+$", origin or "") else {}
        r = await c.get(TILES_ROOT, params={"key": key}, headers=hdr)
        if r.status_code == 200:
            return {"ok": True}
        msg = ""
        try:
            msg = (r.json().get("error") or {}).get("message", "")
        except Exception:
            pass
        if r.status_code == 403 and ("not been used" in msg or "disabled" in msg):
            msg = "the Map Tiles API is not enabled for this key's project (enable it in Google Cloud, then try again)"
        elif r.status_code in (400, 403) and not msg:
            msg = "Google refused this key"
        return {"ok": False, "error": (msg or f"Google answered {r.status_code}")[:300]}
    except Exception as e:
        return {"ok": False, "error": f"could not reach Google ({type(e).__name__})"}
    finally:
        if own:
            await c.aclose()


class KeyReq(BaseModel):
    key: str = ""
    street_view: bool = True
    origin: str = ""


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def commander() -> bool:
        try:
            return bool(ctx["commander"]())
        except Exception:
            return True

    @r.get("/api/earth")
    async def earth_state():
        d = load()
        has = bool(d.get("key"))
        out = {"ok": True, "google": has, "street_view": has and d.get("street_view", True),
               "engine": "CesiumJS + Google Map Tiles API (photorealistic 3D tiles)" if has else None}
        if has and commander():
            out["key"] = d["key"]
        return out

    @r.post("/api/earth/key")
    async def earth_key(req: KeyReq):
        if not commander():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        key = (req.key or "").strip()
        if not valid_format(key):
            return {"ok": False, "error": "that doesn't look like a Google API key (they start with AIza and are 39 characters)"}
        res = await check_key(key, origin=req.origin)
        if not res["ok"]:
            return res
        save({"key": key, "street_view": bool(req.street_view)})
        return {"ok": True, "google": True}

    @r.delete("/api/earth/key")
    async def earth_key_delete():
        if not commander():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        try:
            FILE.unlink()
        except FileNotFoundError:
            pass
        return {"ok": True, "google": False}

    return r
