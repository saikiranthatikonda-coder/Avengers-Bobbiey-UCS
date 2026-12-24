"""HOTLINE · the AI is already on the line (v10).

Every Claude answer used to start a new program first. HOTLINE keeps one session started and waiting, so an answer begins
as soon as the question is asked. Measured on the owner's PC with the same questions, 2026-12-24: first word after 1.6-2.4 s
with a fresh start (4.5 s when the PC is busy), 0.8-1.7 s from the waiting session. The live figures are at /api/hotline.

* One question per session. Once it is answered the session is closed, so nothing from one question can reach another, and
  a fresh one is started for the next. Only the rounds of one screen or browser task share a session (class Session).
* A waiting session knows nothing but its standing instructions. Nothing is sent to the AI while it waits, so it costs nothing.
* The same locks as every BUCS call to the CLI (Brain._cli_args): no shell, no files, never a permission bypass. Questions go
  through the input pipe, never the command line, where other programs on the PC could read them.
* It gives memory back: a session starts only while the PC has room, and closes when memory runs low or nobody has talked for
  a while. Without a waiting session everything still works, just with the start-up time.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
import uuid
from collections import deque
from statistics import median

from fastapi import APIRouter

IDLE_S = 600                    # nobody talked for this long: close the waiting sessions
MAX_AGE_S = 3000
ROOM_MB, SECOND_MB, LOW_MB = 900, 1600, 400          # free memory to start one, to start another, to give them back
PICTURE_MAX = 3_500_000


def free_mb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / 1e6
    except Exception:
        return 0.0


def picture_type(b: bytes) -> str:
    return ("image/png" if b[:8] == b"\x89PNG\r\n\x1a\n" else "image/gif" if b[:4] == b"GIF8" else
            "image/webp" if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else "image/jpeg")


def fit_picture(b: bytes) -> bytes:
    """Small enough for the model; a picture that already fits is sent untouched."""
    if len(b) <= PICTURE_MAX and (b[:2] == b"\xff\xd8" or picture_type(b) != "image/jpeg"):
        return b
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(b)).convert("RGB")
    im.thumbnail((1568, 1568))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82)
    return out.getvalue()


class Line:
    """One Claude Code session: started, then asked through its input pipe."""

    def __init__(self, proc, cfg=None, turn=None) -> None:
        self.proc, self.cfg, self.turn = proc, cfg, turn
        self.born = time.monotonic()
        self.asked = self.ended = 0
        self.errors: deque = deque(maxlen=4)
        self._err = asyncio.create_task(self._read_errors()) if getattr(proc, "stderr", None) else None

    @classmethod
    async def start(cls, args: list[str], cwd, cfg=None, turn=None) -> "Line":
        proc = await asyncio.create_subprocess_exec(
            *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd), limit=1 << 23, creationflags=0x08000000 if os.name == "nt" else 0)      # no console window
        return cls(proc, cfg, turn)

    async def _read_errors(self) -> None:
        async for raw in self.proc.stderr:
            if raw.strip():
                self.errors.append(raw.decode(errors="ignore").strip()[:300])

    @property
    def alive(self) -> bool:
        return self.proc.returncode is None

    @property
    def age(self) -> float:
        return time.monotonic() - self.born

    async def ask(self, text: str, images=()) -> None:
        content = [{"type": "image", "source": {"type": "base64", "media_type": picture_type(b), "data": base64.b64encode(b).decode()}}
                   for b in images]
        content.append({"type": "text", "text": text})
        self.proc.stdin.write((json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n").encode())
        await self.proc.stdin.drain()
        self.asked += 1

    async def event(self) -> dict | None:
        """The next event of the newest question (the tail of an earlier answer is skipped); None when the session ended."""
        while True:
            raw = await self.proc.stdout.readline()
            if not raw:
                return None
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            old = self.ended < self.asked - 1
            if ev.get("type") == "result":
                self.ended += 1
            if not old:
                return ev

    def forget_file(self) -> None:
        if self.cfg is not None:
            self.cfg.unlink(missing_ok=True)
            self.cfg = None

    def close(self) -> None:
        self.forget_file()
        if self.turn is not None:
            import talk
            if self.turn.cmd is None:                       # never used: its token dies with it
                talk.close_turn(self.turn)
        if self.alive:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass


async def read_answer(line: Line, text: list, on_delta=None, turn=None) -> str | None:
    """Read one answer as it is written. Returns at the last word, without waiting for the CLI's own tidying up. `text`
    collects what has been said so far. None = the session ended without an answer."""
    stop = ""
    while True:
        ev = await line.event()
        if ev is None:
            return "".join(text).strip() or None
        kind = ev.get("type")
        if kind == "stream_event":
            e = ev.get("event") or {}
            d = e.get("delta") or {}
            if d.get("type") == "text_delta" and d.get("text"):
                text.append(d["text"])
                if on_delta:
                    await on_delta(d["text"])
            elif e.get("type") == "content_block_start" and turn is not None:
                b = e.get("content_block") or {}
                if b.get("type") == "tool_use" and not str(b.get("name")).startswith("mcp__bucs"):
                    import talk
                    talk.on_builtin_tool(turn, str(b.get("name")))
            elif e.get("type") == "message_delta":
                stop = d.get("stop_reason") or ""
            elif e.get("type") == "message_stop" and text:
                if stop == "tool_use":                       # it spoke first, now it works: keep reading
                    if not text[-1].endswith("\n"):
                        text.append("\n")
                        if on_delta:
                            await on_delta("\n")
                    continue
                return "".join(text).strip()
        elif kind == "user" and turn is not None:             # search results: their links may be opened
            turn.see_urls(json.dumps(ev.get("message") or {}, ensure_ascii=False).replace('\\"', '"'))
        elif kind == "result":
            if ev.get("is_error"):
                return f"[brain error: {str(ev.get('result') or ev.get('subtype'))[:200]}]"
            final = ev.get("result")
            return (final if isinstance(final, str) and final.strip() else "".join(text)).strip() or "[brain returned empty]"


class Hotline:
    """Keeps the sessions the operator is likely to need next. Used by brain.Brain; every method is safe without it."""

    def __init__(self, brain, state: dict | None = None) -> None:
        self.brain, self.state = brain, state if state is not None else {}
        self.enabled = os.getenv("BUCS_HOTLINE", "1") != "0"
        self.lines: dict[tuple, Line] = {}
        self.starting: set = set()
        self.recent: dict[tuple, float] = {}
        self.touched = self.rest_until = 0.0
        self.fails = 0
        self.first = {"ready": deque(maxlen=40), "cold": deque(maxlen=40)}
        self.served = {"ready": 0, "cold": 0}
        self.note = ""

    # ── what is worth keeping ready ──
    def usable(self) -> bool:
        b = self.brain
        return bool(self.enabled and getattr(b, "mode", "") == "llm" and getattr(b, "provider", None) is None
                    and not getattr(b, "force_local", False) and not getattr(b, "cloud_locked", False) and time.time() >= self.rest_until)

    def wanted(self) -> list[tuple]:
        out, now = [], time.time()
        j = (self.state.get("team") or {}).get("jarvis")
        if j is not None and isinstance(getattr(j, "system_prompt", None), str):
            out.append((j.system_prompt, "talk" if self.state.get("talk_ready") else "text", ""))
        for k, t in sorted(self.recent.items(), key=lambda kv: -kv[1]):
            if now - t < IDLE_S and k not in out:
                out.append(k)
        plan = self.state.get("reflex_key")                  # LIVE CONTROL is on: the screen planner answers next
        if plan and plan not in out:
            import talk
            if talk.live(self.state):
                out.insert(1, plan)
        return out[:3]

    def touch(self) -> None:
        """Somebody is about to ask something."""
        self.touched = time.time()
        if self.usable():
            try:
                asyncio.get_running_loop().create_task(self.keep_ready())
            except RuntimeError:
                pass

    async def keep_ready(self) -> None:
        for k in self.wanted():
            await self.prepare(k)

    async def prepare(self, key: tuple) -> bool:
        if not self.usable() or key in self.lines or key in self.starting:
            return False
        if free_mb() < (SECOND_MB if self.lines or self.starting else ROOM_MB):
            self.note = "waiting for free memory"
            return False
        self.starting.add(key)
        try:
            self.lines[key] = await self.brain.new_line(key, reserve=True)
            self.note = ""
            return True
        except Exception as e:
            self.note = f"{type(e).__name__}: {str(e)[:120]}"
            self.rest_until = time.time() + 120
            return False
        finally:
            self.starting.discard(key)

    def take(self, key: tuple, turn=None) -> Line | None:
        """The waiting session for this kind of question, or None (then the caller starts one)."""
        if turn is not None and not turn.host:               # the waiting one may use this PC: only for this PC's operator
            return None
        line = self.lines.pop(key, None)
        if line is None:
            return None
        if not line.alive or line.age > MAX_AGE_S:
            line.close()
            return None
        if turn is not None:
            import talk
            talk.adopt(turn, line.turn)
            line.turn = turn
        return line

    def done(self, key: tuple, ready: bool, first_ms: float | None, ok: bool, again: bool) -> None:
        self.served["ready" if ready else "cold"] += 1
        if first_ms is not None:
            self.first["ready" if ready else "cold"].append(first_ms)
        self.fails = 0 if ok else self.fails + 1
        if self.fails >= 2:                                  # signed out, or the plan's limit: don't keep starting programs
            self.rest_until, self.fails = time.time() + 600, 0
        if again:
            self.recent[key] = time.time()
            for k in sorted(self.recent, key=self.recent.get)[:-4]:
                self.recent.pop(k)
            self.touch()

    def tidy(self) -> None:
        idle = time.time() - self.touched > IDLE_S
        low = free_mb() < LOW_MB
        for k, line in list(self.lines.items()):
            if line.turn is not None and getattr(line.turn, "listed", False):
                line.forget_file()                           # the CLI has read it
            if idle or low or not line.alive or line.age > MAX_AGE_S or not self.usable():
                self.lines.pop(k, None)
                line.close()
        if low:
            self.note = "closed to give memory back"

    def close(self) -> None:
        for line in self.lines.values():
            line.close()
        self.lines.clear()

    def snapshot(self) -> dict:
        med = {k: round(median(v)) if v else None for k, v in self.first.items()}
        return {"ok": True, "enabled": self.enabled, "usable": self.usable(), "ready": len(self.lines), "starting": len(self.starting),
                "kinds": [{"kind": k[1], "waiting_s": round(v.age)} for k, v in self.lines.items()], "first_word_ms": med,
                "answers": self.served, "note": self.note}

    async def loop(self) -> None:
        """Get ready when the operator starts to talk or type; tidy up the rest of the time."""
        import talk
        hub = self.state.get("hub")
        q = hub.subscribe() if hub is not None else None
        last = 0.0
        try:
            self.touch()
            while True:
                try:
                    m = await asyncio.wait_for(q.get(), 4) if q is not None else await asyncio.sleep(4)
                    if m and (m.get("type") == "voice" and m.get("event") in ("listening", "summon") or
                              m.get("type") == "cmd" and m.get("stage") == "received" and m.get("source") in ("voice", "clap", "ui", "text")):
                        self.touch()
                except asyncio.TimeoutError:
                    pass
                if time.monotonic() - last > 4:
                    last = time.monotonic()
                    if talk.live(self.state):
                        self.touch()
                    self.tidy()
        finally:
            if q is not None:
                hub.unsubscribe(q)
            self.close()


class Session:
    """Several questions in one conversation: the rounds of one task. Works with every brain; with Claude the session stays
    open between rounds (the second answer starts after about half a second)."""

    def __init__(self, brain, system: str, kind: str = "plan", effort: str = "low") -> None:
        self.brain, self.key = brain, (system, kind, effort)
        self.line: Line | None = None
        self.said: list[tuple[str, str]] = []
        self.first_ms: float | None = None

    async def ask(self, text: str, images=(), on_delta=None, timeout: float = 60.0) -> str:
        b, t0 = self.brain, time.perf_counter()
        first = None

        async def delta(t):
            nonlocal first
            if first is None:
                first = round((time.perf_counter() - t0) * 1000)
            if on_delta:
                await on_delta(t)
        reply = None
        if b.claude_ready():
            for _ in range(2):
                hot = self.line is not None
                if self.line is None:
                    self.line = (b.hotline.take(self.key) if b.hotline else None)
                    hot = self.line is not None
                    self.line = self.line or await b.new_line(self.key)
                    text_now = self._with_history(text)
                else:
                    text_now = text
                got: list = []
                try:
                    await self.line.ask(text_now, [fit_picture(i) for i in images])
                    reply = await asyncio.wait_for(read_answer(self.line, got, delta), timeout)
                except asyncio.TimeoutError:                  # before OSError: since Python 3.11 a time-out is one
                    self.close()
                    raise
                except OSError:
                    reply = None
                if b.hotline:
                    b.hotline.done(self.key, hot, first, bool(reply) and not str(reply).startswith("[brain"), False)
                if reply is not None or got:
                    break
                self.close()                                  # it had died: once more with a new one
            if reply is None or reply.startswith("[brain"):
                self.close()
                reply = None
        if reply is None and not images:                      # another provider, a local model, or Claude is away
            reply, _ = await b.stream(self._with_history(text), system=self.key[0], on_delta=delta, timeout=timeout)
        self.first_ms = first
        reply = reply or "[brain unavailable]"
        self.said.append((text, reply))
        return reply

    def _with_history(self, text: str) -> str:
        if not self.said:
            return text
        past = "\n".join(f"EARLIER MESSAGE:\n{q[:3000]}\nYOUR ANSWER:\n{a[:1500]}" for q, a in self.said[-3:])
        return f"{past}\n\nNOW:\n{text}"

    def close(self) -> None:
        if self.line is not None:
            self.line.close()
            self.line = None


# ── feature module ───────────────────────────────────────────────────────────
def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]

    def get() -> Hotline | None:
        return getattr(st.get("brain"), "hotline", None)

    @r.get("/api/hotline")
    async def hl_state():
        h = get()
        return h.snapshot() if h else {"ok": True, "enabled": False, "usable": False, "ready": 0, "starting": 0, "kinds": [],
                                       "first_word_ms": {"ready": None, "cold": None}, "answers": {"ready": 0, "cold": 0}, "note": ""}

    @r.post("/api/hotline/ready")
    async def hl_ready():                                    # the ask box got the cursor
        h = get()
        if h:
            h.touch()
        return {"ok": bool(h)}

    return r


async def start(ctx) -> None:
    st = ctx["state"]
    brain = st.get("brain")
    if brain is None or not hasattr(brain, "new_line"):
        return
    brain.hotline = Hotline(brain, st)
    await asyncio.sleep(12)                                  # the server's own start comes first
    await brain.hotline.loop()


def config_file(folder, turn):
    """The CLI reads its tool server from a file, so the turn's token is not on the command line."""
    import talk
    p = folder / f"talk-{uuid.uuid4().hex[:12]}.json"
    p.write_text(json.dumps(talk.mcp_config(turn)), encoding="utf-8")
    return p
