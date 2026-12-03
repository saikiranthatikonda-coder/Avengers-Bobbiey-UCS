"""SECTION ACTIONS (v9.8) — the drill-downs that let seven dashboard sections really operate as named.

Read-only views over engines that already run, plus one commander action. Nothing is invented:
every row is a copy of what a live engine holds, and an empty list stays empty.

  GET  /api/sections/threats?minutes=&severity=&category=   THREAT ANALYTICS · the incidents behind a bar
  GET  /api/sections/sentinel/events?hour=&kind=&ip=          DOOM SENTINEL · the refusals behind an hour/kind/source
  POST /api/sections/sentinel/shield-test {text}              DOOM SENTINEL · dry-run of the injection shield (counts nothing)
  GET  /api/sections/fleet/history                            COMMAND FLEET · per-node CPU/MEM/DISK samples (last hour)
  GET  /api/sections/heal/history                             SELF-HEALING · per-check status/value samples (last 2 h)
  GET  /api/sections/brief/{ts}                               SITUATION BRIEF · one earlier brief in full
  GET  /api/sections/privacy/labels                           PRIVACY SHIELD · hosts the commander has judged
  POST /api/sections/privacy/label {ip, purpose}              commander + host console · label / unlabel a host

Fleet and self-heal samples are kept in memory only (reset on restart). Privacy labels are kept in
.update/privacy_labels.json (private, git-ignored with the rest of .update/).
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

HERE = Path(__file__).resolve().parent
LABELS = HERE / ".update" / "privacy_labels.json"
SAMPLE_EVERY = 15
FLEET_KEEP = 240            # 240 × 15 s = 1 h per node
HEAL_KEEP = 240             # self-heal checks run every 30 s → 2 h
SEVERITIES = ("critical", "high", "medium", "low", "info")


class SectionData:
    def __init__(self, state: dict | None = None, labels_path: Path = LABELS, now=time.time):
        self.state = state if state is not None else {}
        self.now = now
        self.labels_path = labels_path
        self.fleet: dict[str, deque] = {}
        self._fleet_last: dict[str, float] = {}
        self.heal: dict[str, deque] = {}
        self._heal_last: dict[str, float] = {}
        self.labels: dict[str, dict] = self._read_labels()

    # ── privacy labels ──
    def _read_labels(self) -> dict:
        try:
            d = json.loads(self.labels_path.read_text(encoding="utf-8"))
            return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_labels(self) -> None:
        from atomicio import atomic_write_text
        self.labels_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.labels_path, json.dumps(self.labels, indent=1))

    def set_label(self, ip: str, purpose: str) -> dict:
        ip = str(ip or "").strip()
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            return {"ok": False, "error": "ip must be a plain IPv4 / IPv6 address"}
        purpose = " ".join(str(purpose or "").split())[:60]
        if purpose:
            self.labels[ip] = {"purpose": purpose, "ts": round(self.now())}
        else:
            self.labels.pop(ip, None)
        self._save_labels()
        self.apply_labels()
        return {"ok": True, "ip": ip, "label": self.labels.get(ip), "labels": self.labels}

    def apply_labels(self) -> None:
        """Re-apply the commander's judgements to the Privacy Shield ledger (its sampler relabels
        every host from the fixed table on each pass, so this runs after every sample)."""
        ps = self.state.get("privacy")
        led = getattr(ps, "ledger", None)
        if not isinstance(led, dict):
            return
        for ip, e in led.items():
            lab = self.labels.get(ip)
            if lab:
                e["purpose"] = f"{lab['purpose']} (labelled by you)"
                e["user_label"] = True
            elif e.get("user_label"):
                e.pop("user_label", None)
                e["purpose"] = "local network device" if e.get("scope") == "lan" else None

    def hook_privacy(self) -> bool:
        ps = self.state.get("privacy")
        if ps is None or getattr(ps, "_s98_hooked", False):
            return ps is not None
        orig = ps.sample

        async def sample(*a, **k):
            await orig(*a, **k)
            self.apply_labels()
            return ps.snapshot()
        ps.sample = sample
        ps._s98_hooked = True
        self.apply_labels()
        return True

    # ── samplers ──
    def sample_fleet(self) -> None:
        fl = self.state.get("fleet")
        if fl is None:
            return
        try:
            nodes = fl.snapshot().get("nodes", [])
        except Exception:
            return
        for n in nodes:
            nid, lr = n.get("node_id"), n.get("last_report")
            if not nid or not lr or self._fleet_last.get(nid) == lr:
                continue
            self._fleet_last[nid] = lr
            self.fleet.setdefault(nid, deque(maxlen=FLEET_KEEP)).append(
                [round(lr), n.get("cpu"), n.get("mem"), n.get("disk")])

    def sample_heal(self) -> None:
        sh = self.state.get("selfheal")
        checks = getattr(sh, "checks", None) if sh is not None else None
        if not isinstance(checks, dict):
            return
        for k, c in list(checks.items()):
            ts = c.get("ts")
            if not ts or self._heal_last.get(k) == ts:
                continue
            self._heal_last[k] = ts
            v = c.get("value")
            self.heal.setdefault(k, deque(maxlen=HEAL_KEEP)).append(
                [round(ts), c.get("status"), v if isinstance(v, (int, float)) and not isinstance(v, bool) else None])

    def sample(self) -> None:
        self.sample_fleet()
        self.sample_heal()
        self.hook_privacy()

    # ── views ──
    def threats(self, minutes: float | None = None, severity: str | None = None, category: str | None = None) -> dict:
        th = self.state.get("threats")
        if th is None:
            return {"ok": False, "error": "threat engine not running", "events": []}
        now = self.now()
        evs = list(getattr(th, "events", []))
        if minutes:
            evs = [e for e in evs if now - e.get("ts", 0) <= float(minutes) * 60]
        by_sev: dict[str, int] = {}
        by_cat: dict[str, int] = {}
        for e in evs:
            by_sev[e.get("severity")] = by_sev.get(e.get("severity"), 0) + 1
            by_cat[e.get("category")] = by_cat.get(e.get("category"), 0) + 1
        if severity:
            evs = [e for e in evs if e.get("severity") == severity]
        if category:
            evs = [e for e in evs if e.get("category") == category]
        out = []
        for e in evs[:60]:
            o = {k: v for k, v in e.items() if k != "cond"}
            try:
                o["stage"] = th._stage(e)
            except Exception:
                o["stage"] = "active"
            out.append(o)
        return {"ok": True, "minutes": minutes, "severity": severity, "category": category, "events": out,
                "by_severity": by_sev, "by_category": by_cat, "board_max": getattr(getattr(th, "events", None), "maxlen", None),
                "note": "the threat engine keeps its latest incidents in memory; older ones roll off the board"}

    def sentinel_events(self, hour: int | None = None, kind: str | None = None, ip: str | None = None, limit: int = 120) -> dict:
        sn = self.state.get("doomsentinel")
        if sn is None:
            return {"ok": False, "error": "DOOM Sentinel not running", "events": []}
        now = self.now()
        evs = [e for e in list(sn.events) if now - e["t"] <= 86400]
        if hour is not None:                           # hour index as in intrusion()["hourly"]: 0 = oldest, 23 = this hour
            h = 23 - int(hour)
            evs = [e for e in evs if int((now - e["t"]) // 3600) == h]
        if kind:
            evs = [e for e in evs if e["kind"] == kind]
        if ip:
            evs = [e for e in evs if e["ip"] == ip]
        evs = evs[::-1][:max(1, min(int(limit), 500))]
        try:
            from doomsentinel import KINDS
        except Exception:
            KINDS = {}
        return {"ok": True, "events": evs, "count": len(evs), "kinds": KINDS,
                "note": "memory only: IP, path (no query), reason, time"}

    @staticmethod
    def shield_test(text: str) -> dict:
        from doomsentinel import REMOVED, shield_text
        text = str(text or "")[:4000]
        clean, hits = shield_text(text)
        return {"ok": True, "hits": hits, "clean": clean, "removed_marker": REMOVED,
                "note": "dry run: nothing was counted or stored"}

    def fleet_history(self) -> dict:
        self.sample_fleet()
        return {"ok": True, "fields": ["ts", "cpu", "mem", "disk"],
                "nodes": {k: list(v) for k, v in self.fleet.items()}, "every_s": SAMPLE_EVERY,
                "note": "sampled from each node's own reports since this server started (memory only)"}

    def heal_history(self) -> dict:
        self.sample_heal()
        return {"ok": True, "fields": ["ts", "status", "value"],
                "checks": {k: list(v) for k, v in self.heal.items()},
                "note": "each watchdog pass since this server started (memory only)"}

    def brief_at(self, ts: float) -> dict | None:
        b = self.state.get("brief")
        for h in getattr(b, "history", []) or []:
            if abs(float(h.get("ts", 0)) - ts) < 1:
                return h
        return None


def _data(ctx) -> SectionData:
    st = ctx["state"]
    if "sectionactions" not in st:
        st["sectionactions"] = SectionData(st)
    return st["sectionactions"]


async def start(ctx) -> None:
    d = _data(ctx)
    await asyncio.sleep(5)
    while True:
        try:
            d.sample()
        except Exception as e:
            print(f"[sections] {type(e).__name__}: {e}")
        await asyncio.sleep(SAMPLE_EVERY)


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def denied(msg="OBSERVER role: switch to COMMANDER."):
        return JSONResponse({"ok": False, "error": msg}, status_code=403)

    @r.get("/api/sections/threats")
    async def s_threats(minutes: float | None = None, severity: str | None = None, category: str | None = None):
        if severity and severity not in SEVERITIES:
            return JSONResponse({"ok": False, "error": "unknown severity"}, status_code=400)
        return _data(ctx).threats(max(1.0, min(minutes, 1440.0)) if minutes else None, severity, (category or "")[:40] or None)

    @r.get("/api/sections/sentinel/events")
    async def s_sentinel(hour: int | None = None, kind: str | None = None, ip: str | None = None, limit: int = 120):
        if hour is not None and not 0 <= hour <= 23:
            return JSONResponse({"ok": False, "error": "hour must be 0..23"}, status_code=400)
        return _data(ctx).sentinel_events(hour, (kind or "")[:20] or None, (ip or "")[:64] or None, limit)

    @r.post("/api/sections/sentinel/shield-test")
    async def s_shield(request: Request):
        try:
            b = await request.json()
        except Exception:
            b = {}
        text = b.get("text") if isinstance(b, dict) else None
        if not isinstance(text, str) or not text.strip():
            return JSONResponse({"ok": False, "error": "paste some text to test"}, status_code=400)
        return SectionData.shield_test(text)

    @r.get("/api/sections/fleet/history")
    async def s_fleet():
        return _data(ctx).fleet_history()

    @r.get("/api/sections/heal/history")
    async def s_heal():
        return _data(ctx).heal_history()

    @r.get("/api/sections/brief/{ts}")
    async def s_brief(ts: float):
        b = _data(ctx).brief_at(ts)
        if b is None:
            return JSONResponse({"ok": False, "error": "that brief is no longer kept (the last 30 are)"}, status_code=404)
        return {"ok": True, "brief": b}

    @r.get("/api/sections/privacy/labels")
    async def s_labels():
        return {"ok": True, "labels": _data(ctx).labels}

    @r.post("/api/sections/privacy/label")
    async def s_label(request: Request):
        if not ctx["commander"]():
            return denied("OBSERVER role: switch to COMMANDER to label a host.")
        if not ctx["host_only"](request):
            return denied("Labelling hosts is only allowed from the host console.")
        try:
            b = await request.json()
        except Exception:
            b = {}
        if not isinstance(b, dict):
            b = {}
        d = _data(ctx)
        d.hook_privacy()
        res = d.set_label(b.get("ip"), b.get("purpose"))
        if res.get("ok"):
            lab = res.get("label")
            try:
                await ctx["audit"]("privacy.label", f"{res['ip']} → {lab['purpose']}" if lab else f"{res['ip']} label removed")
            except Exception:
                pass
        return res if res.get("ok") else JSONResponse(res, status_code=400)

    return r
