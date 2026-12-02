"""HEADER TOOL ACTIONS (v9.6) — the six header cards now DO things, not only show figures.

  GET  /api/diag/selftest     AI DIAGNOSTICS · end-to-end check of the brain (offline + cloud),
                              voice (speech model, mic level, recognition speed), the instant-command
                              path and the real-time engine, each with a plain fix when it fails.
  POST /api/network/ping      NETWORK ACTIVITY · TCP connect time to three public resolvers + DNS
                              lookup time (no ICMP privileges needed).
  GET  /api/network/apps      NETWORK ACTIVITY · which apps hold internet connections right now
                              (psutil; counts only, nothing leaves this PC).
Every figure is measured when you press the button; nothing is estimated.
"""
import asyncio
import shutil
import socket
import statistics
import time

from fastapi import APIRouter, Request

PING_TARGETS = [("Cloudflare", "1.1.1.1"), ("Google", "8.8.8.8"), ("Quad9", "9.9.9.9")]
FAST_PROBES = ["scroll down", "operator view", "exit full screen", "what time is it", "scroll to the global map"]


def _check(name: str, status: str, detail: str, fix: str | None = None, ms: float | None = None) -> dict:
    return {"name": name, "status": status, "detail": detail, "fix": fix, "ms": None if ms is None else round(ms)}


async def selftest(state: dict) -> dict:
    t_all = time.perf_counter()
    checks = []
    # 1 · offline AI (Ollama)
    oa = state.get("offlineai")
    if oa is None:
        import offlineai
        oa = state["offlineai"] = offlineai.OfflineAI(state)
    st = await oa.status()
    if st["running"] and st["models"]:
        llm = state.get("local_llm")
        model = getattr(llm, "model", None) or st["models"][0]["name"]
        try:
            import httpx
            t = time.perf_counter()
            async with httpx.AsyncClient(timeout=60, trust_env=False) as c:
                r = await c.post("http://127.0.0.1:11434/api/generate",
                                 json={"model": model, "prompt": "Reply with the single word OK.", "stream": False,
                                       "options": {"num_predict": 4}})
            ms = (time.perf_counter() - t) * 1000
            ok = r.status_code == 200 and bool((r.json().get("response") or "").strip())
            checks.append(_check("Offline AI", "ok" if ok and ms < 8000 else "warn",
                                 f"{model} answered in {ms / 1000:.1f} s" if ok else f"{model} returned HTTP {r.status_code}",
                                 None if ok and ms < 8000 else "the first answer loads the model into memory; run the test again", ms))
        except Exception as e:
            checks.append(_check("Offline AI", "fail", f"generation failed: {type(e).__name__}", "press START OFFLINE AI, then retry"))
    else:
        checks.append(_check("Offline AI", "warn" if st["installed"] else "fail",
                             "installed, not running" if st["installed"] and not st["running"]
                             else "running, no model downloaded" if st["running"] else "Ollama not installed",
                             st["next_step"]["say"]))
    checks.append(_check("Active brain", "ok" if st.get("offline_active") else "info",
                         "offline (runs on this PC)" if st.get("offline_active") else f"{st.get('active_brain') or 'auto'} (may use the internet)",
                         None if st.get("offline_active") else "press USE OFFLINE AI to keep every request on this PC"))
    # 2 · cloud brain
    cl = shutil.which("claude")
    checks.append(_check("Claude CLI (optional)", "ok" if cl else "info", "found" if cl else "not installed",
                         None if cl else "optional: BUCS works fully offline without it"))
    # 3 · voice
    v = state.get("voice")
    if v is not None and hasattr(v, "diagnostics"):
        d = v.diagnostics()
        heard = [u for u in d.get("utterances") or [] if u.get("text")]
        stt = statistics.median([u["stt_ms"] for u in heard]) if heard else None
        status = str(d.get("status") or "")
        checks.append(_check("Voice listener", "ok" if status == "listening" else "warn", f"{status or 'unknown'} · speech model {d.get('model')}",
                             None if status == "listening" else "check the microphone is connected and allowed for desktop apps"))
        if stt is not None:
            checks.append(_check("Speech recognition speed", "ok" if stt < 1500 else "warn",
                                 f"median {stt / 1000:.2f} s over the last {len(heard)} phrases", None if stt < 1500 else
                                 "set JARVIS_WHISPER_MODEL=base in .env for faster recognition", stt))
        peaks = d.get("mic_peaks") or []
        if peaks:
            quiet = bool(d.get("mic_quiet"))
            checks.append(_check("Microphone level", "fail" if quiet else "ok",
                                 f"last phrases peaked at {max(peaks) * 100 // 32768}% of full scale",
                                 "raise the input volume to 80-100% (Windows: Settings > System > Sound > Input) and speak within 1 m"
                                 if quiet else None))
    else:
        checks.append(_check("Voice listener", "info", "not running on this install", None))
    # 4 · instant commands (no AI needed)
    try:
        import intents
        times, missed = [], []
        for p in FAST_PROBES:
            t = time.perf_counter()
            res = await intents.match(state, p)
            times.append((time.perf_counter() - t) * 1000)
            if not res:
                missed.append(p)
        checks.append(_check("Instant commands", "ok" if not missed else "warn",
                             f"{len(FAST_PROBES) - len(missed)}/{len(FAST_PROBES)} recognised · median {statistics.median(times):.1f} ms"
                             + (f" · missed: {', '.join(missed)}" if missed else ""), None, statistics.median(times)))
    except Exception as e:
        checks.append(_check("Instant commands", "fail", f"error: {type(e).__name__}", None))
    # 5 · real-time engine
    eng = state.get("engine")
    if eng is not None:
        s = eng.snapshot()
        lat = s.get("latency") or {}
        slow = {k: v.get("p50_ms") for k, v in lat.items() if k != "fast" and v.get("p50_ms")}
        worst = max(slow.values()) if slow else None
        checks.append(_check("AI reply speed", "ok" if worst is None or worst < 4000 else "warn",
                             " · ".join(f"{k} p50 {v / 1000:.1f} s" for k, v in slow.items()) or "no AI replies yet",
                             None if worst is None or worst < 4000 else "the offline model usually answers faster than the cloud for short commands",
                             worst))
    # 6 · speech output
    tts = state.get("tts")
    if tts is not None:
        checks.append(_check("Spoken replies", "ok" if getattr(tts, "enabled", False) else "info",
                             "on" if getattr(tts, "enabled", False) else "off (replies are text only)", None))
    score = sum(1 for c in checks if c["status"] == "ok")
    return {"checks": checks, "ok": score, "total": len(checks), "took_ms": round((time.perf_counter() - t_all) * 1000),
            "ts": time.time(), "offline_ai": st}


async def _tcp_ms(host: str, port: int = 443, timeout: float = 3.0) -> float | None:
    t = time.perf_counter()
    try:
        _r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        w.close()
        try:
            await w.wait_closed()
        except Exception:
            pass
        return (time.perf_counter() - t) * 1000
    except Exception:
        return None


async def ping() -> dict:
    out = []
    for name, ip in PING_TARGETS:
        samples = [await _tcp_ms(ip) for _ in range(4)]
        ok = [s for s in samples if s is not None]
        out.append({"name": name, "ip": ip, "ms": round(statistics.median(ok), 1) if ok else None,
                    "min": round(min(ok), 1) if ok else None, "max": round(max(ok), 1) if ok else None,
                    "jitter": round(statistics.pstdev(ok), 1) if len(ok) > 1 else None,
                    "loss_pct": round(100 * (len(samples) - len(ok)) / len(samples))})
    loop = asyncio.get_running_loop()
    t = time.perf_counter()
    try:
        await loop.getaddrinfo("example.com", 443)
        dns = round((time.perf_counter() - t) * 1000, 1)
    except Exception:
        dns = None
    best = min((r["ms"] for r in out if r["ms"] is not None), default=None)
    verdict = ("offline: no resolver answered" if best is None else "excellent" if best < 25 else "good" if best < 60
               else "fair" if best < 120 else "slow")
    return {"targets": out, "dns_ms": dns, "best_ms": best, "verdict": verdict, "ts": time.time(),
            "method": "TCP connect to port 443 (4 samples each), median"}


def apps() -> dict:
    import psutil
    by: dict[str, dict] = {}
    try:
        conns = psutil.net_connections(kind="inet")
    except Exception as e:
        return {"error": f"connection list unavailable ({type(e).__name__})", "apps": []}
    names: dict[int, str] = {}
    for c in conns:
        if not c.raddr or c.status not in ("ESTABLISHED", "SYN_SENT"):
            continue
        ip = c.raddr.ip
        if ip.startswith(("127.", "::1")) or ip == "::ffff:127.0.0.1":
            continue
        pid = c.pid or 0
        if pid not in names:
            try:
                names[pid] = psutil.Process(pid).name() if pid else "system"
            except Exception:
                names[pid] = f"pid {pid}"
        a = by.setdefault(names[pid], {"app": names[pid], "connections": 0, "hosts": set()})
        a["connections"] += 1
        a["hosts"].add(ip)
    rows = sorted(({"app": a["app"], "connections": a["connections"], "remote_hosts": len(a["hosts"])} for a in by.values()),
                  key=lambda r: -r["connections"])
    return {"apps": rows[:20], "total": sum(r["connections"] for r in rows), "ts": time.time(),
            "note": "open internet connections per app right now (not bytes); measured on this PC only"}


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/diag/selftest")
    async def diag_selftest():
        return await selftest(ctx["state"])

    @r.post("/api/network/ping")
    async def net_ping(request: Request):
        return await ping()

    @r.get("/api/network/apps")
    async def net_apps(request: Request):
        if not ctx["host_only"](request):
            return {"error": "only from this PC", "apps": []}
        return await asyncio.get_running_loop().run_in_executor(None, apps)

    return r
