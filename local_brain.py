"""Templated fallback brain that produces contextual, varied responses using
real-time system data. No LLM required — used when the `claude` CLI is
unavailable, and for the cheap periodic ticks of every agent."""
import re

import os
import platform
import random
import time
from datetime import datetime
from pathlib import Path


def _greeting() -> str:
    h = datetime.now().hour
    if h < 5:   return "Late night, sir"
    if h < 12:  return "Good morning, sir"
    if h < 17:  return "Good afternoon, sir"
    if h < 21:  return "Good evening, sir"
    return "Evening, sir"


def _human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def _scan_folder(path: Path, max_items: int = 5000) -> tuple[int, int]:
    """Cheap folder scan: returns (file_count, total_bytes). Bounded by max_items."""
    count, total = 0, 0
    try:
        for entry in path.rglob("*"):
            if count >= max_items:
                break
            try:
                if entry.is_file():
                    count += 1
                    total += entry.stat().st_size
            except (OSError, PermissionError):
                continue
    except (OSError, PermissionError):
        pass
    return count, total


class LocalBrain:
    """Drop-in brain that returns context-aware responses without an LLM."""

    def __init__(self, sysmon=None, news=None) -> None:
        self.sysmon = sysmon
        self.news = news
        self.state: dict | None = None        # bound by main.py (DOOM reads secagent / threats)
        self._stark_step = 0
        self._widow_step = 0
        self._hulk_step = 0
        self._vision_step = 0

    # ── the operator's words, without the context the agents prepend ──
    _CTX_BLOCKS = (
        re.compile(r"\[COMMANDER CONTEXT.*?\[END COMMANDER CONTEXT\]\s*", re.S),
        re.compile(r"\[DASHBOARD FACTS.*?\n\]\s*", re.S),
        re.compile(r"^\[LIVE TELEMETRY[^\n]*\n?", re.M),
        re.compile(r"\[BUCS AWARENESS —.*?\]\n?", re.S),          # v9.17
        re.compile(r"^\[NOW — [^\n]*\]\n?", re.M),
        re.compile(r"TEAM MEMORY \(.*?\n\n", re.S),
        re.compile(r"\[You (?:are speaking aloud|cannot scroll).*?\]\s*", re.S),      # v9.20: how to answer, not what was asked
    )

    @classmethod
    def user_text(cls, prompt: str) -> str:
        """Agents send ctx + question (telemetry, the private commander profile, dashboard
        facts, team memory). Offline routines must match and quote only the question, never
        the context (v9.15: the fallback was echoing "[LIVE TELEMETRY …" and could echo the
        private profile)."""
        t = prompt or ""
        for rx in cls._CTX_BLOCKS:
            t = rx.sub("", t)
        t = t.strip()
        if t.startswith("[") or "TEAM MEMORY" in t or "COMMANDER CONTEXT" in t:
            lines = [x for x in t.splitlines() if x.strip()]
            t = lines[-1].strip() if lines else ""      # the question is always appended last
            if t.startswith("[") and t.endswith("]"):
                t = ""
        return t

    # ── public API ─────────────────────────────────────────────
    def for_agent(self, agent: str, prompt: str = "") -> str:
        fn = {
            "jarvis":  self._jarvis,
            "captain": self._captain,
            "stark":   self._stark,
            "widow":   self._widow,
            "hawkeye": self._hawkeye,
            "hulk":    self._hulk,
            "thor":    self._thor,
            "vision":  self._vision,
            "doom":    self._doom,
            "bob":     self._bob,
        }.get(agent, self._jarvis)
        # telemetry-quoting agents must not read 0% before the first sample
        if agent in ("stark", "hulk", "hawkeye") and "cpu" not in self._m():
            return "Telemetry warming up — first readings in a moment, sir."
        prompt = self.user_text(prompt)
        try:
            return fn(prompt)
        except Exception as e:
            return f"Standing by, sir. [local-brain note: {e}]"

    # ── helpers ────────────────────────────────────────────────
    def _m(self) -> dict:
        return (self.sysmon.latest if self.sysmon else {}) or {}

    def _articles(self) -> list[dict]:
        return list(self.news.recent) if self.news else []

    # ── per-agent voices ──────────────────────────────────────
    def _bob(self, prompt: str) -> str:
        """The orchestrator's picture: team size, approvals waiting on the commander, DOOM's posture."""
        st = self.state or {}
        lines = []
        team = st.get("team") or {}
        if team:
            busy = [k for k, a in team.items() if getattr(a, "status", "idle") not in ("idle", "standby")]
            lines.append(f"{len(team)} agents on the team" + (f", {len(busy)} working" if busy else ", all on watch") + ".")
        evo = st.get("evolution")
        if evo is not None:
            try:
                waiting = [i for i in evo.backlog.items.values() if i.get("stage") == "awaiting_approval"]
                if waiting:
                    lines.append(f"{len(waiting)} self-improvement change{'s' if len(waiting) > 1 else ''} await your approval; "
                                 "DOOM scans each one before I sign.")
            except Exception:
                pass
        sa = st.get("secagent")
        if sa is not None:
            try:
                s = sa.snapshot()
                if s.get("score") is not None:
                    lines.append(f"DOOM's posture reads {s.get('score')} of 100.")
            except Exception:
                pass
        if not lines:
            return "BOB here. The team is assembled; nothing needs your decision right now."
        return "BOB here. " + " ".join(lines)

    def _doom(self, prompt: str) -> str:
        """Measured posture only: the cyber analyst's score / findings and the threat board."""
        st = self.state or {}
        lines = []
        sa = st.get("secagent")
        if sa is not None:
            try:
                s = sa.snapshot()
                c = s.get("counts") or {}
                hi = int(c.get("critical", 0)) + int(c.get("high", 0))
                if s.get("last_scan", {}).get("full") or s.get("last_scan", {}).get("light"):
                    lines.append(f"Posture {s.get('score')} of 100"
                                 + (f", {hi} high-severity findings await your judgement." if hi
                                    else ". No high-severity findings. Doom is satisfied — for now."))
                else:
                    lines.append("The first security scan has not finished. Doom is patient.")
            except Exception:
                pass
        th = st.get("threats")
        if th is not None:
            try:
                t = th.snapshot()
                n = len([e for e in (t.get("events") or []) if e.get("stage") not in ("resolved", "acknowledged")])
                if n:
                    lines.append(f"{n} open threat events on the board.")
            except Exception:
                pass
        if not lines:
            sn = st.get("doomsentinel")
            if sn is not None:
                try:
                    return sn.summary()                    # measured: DEFCON, refusals, integrity, injections
                except Exception:
                    pass
            return "Security feeds are still warming up. Doom waits."
        return " ".join(lines)

    def _jarvis(self, prompt: str) -> str:
        m = self._m()
        cpu, mem = m.get("cpu", 0), m.get("mem", 0)
        if prompt:
            llm = getattr((self.state or {}).get("brain"), "local_llm", None)
            if getattr(llm, "available", False):              # v10.3: there is one, it only did not answer
                return f"{llm.model} is connected but did not answer this time. Please ask me again."
            return (
                f"{_greeting()}. No AI model is connected, so I can't answer that one. Commands and your live "
                "sections still work. Connect a model in the LLM switch and ask me again."
            )
        measured = "cpu" in m          # no sample yet at boot → don't quote 0%
        team = (self.state or {}).get("team") or {}
        busy = sum(1 for a in team.values() if getattr(a, "status", "idle") not in ("idle", "offline"))
        # every line states only what was measured (v9.4 accuracy audit: no "all eight Avengers
        # synchronized" — there are ten, and nothing measures "synchronized")
        lines = [f"{_greeting()}. {len(team)} agents on station, {busy} working." if team else f"{_greeting()}. Agents are starting up."]
        lines.append(f"CPU {cpu:.0f}%, memory {mem:.0f}%." if measured else "Telemetry warming up, sir. First readings in a moment.")
        return random.choice(lines)

    def _captain(self, prompt: str) -> str:
        now = datetime.now()
        next_hour = (now.replace(minute=0, second=0, microsecond=0)
                     .replace(hour=(now.hour + 1) % 24))
        mins = int((next_hour - now).total_seconds() // 60)
        ag = (self.state or {}).get("agenda")
        if ag is not None:
            try:
                upcoming = sorted((e for e in ag.events if e.start > now), key=lambda e: e.start)
                if upcoming:
                    e = upcoming[0]
                    return f"Next on the calendar: {e.title} at {e.start.strftime('%H:%M')}" + (f" ({e.calendar})." if e.calendar else ".")
                if getattr(ag, "source", "disconnected") != "disconnected":
                    return f"It is {now.strftime('%H:%M')}. No upcoming meetings on the connected calendars."
            except Exception:
                pass
        return f"It is {now.strftime('%H:%M')}. No calendar is connected, so I have no schedule to report."

    def _stark(self, prompt: str) -> str:
        m = self._m()
        cpu, mem = m.get("cpu", 0), m.get("mem", 0)
        disk, up, down = m.get("disk", 0), m.get("net_up", 0), m.get("net_down", 0)
        pool = [
            f"CPU at {cpu:.0f}%. {self._cpu_comment(cpu)}",
            f"Memory load: {mem:.0f}%. {self._mem_comment(mem)}",
            f"Network: ↑{up:.0f} KB/s ↓{down:.0f} KB/s. Pipes are flowing.",
            f"Disk usage at {disk:.0f}%. {self._disk_comment(disk)}",
        ]
        if cpu < 80 and mem < 85 and disk < 90:                 # only when the numbers actually say so
            pool.append(f"CPU {cpu:.0f}%, memory {mem:.0f}%, disk {disk:.0f}%: all within tolerance.")
        self._stark_step += 1
        return pool[self._stark_step % len(pool)]

    def _widow(self, prompt: str) -> str:
        arts = self._articles()
        if not arts:
            return "No headlines from the news feeds yet. Retrying on the next cycle."
        self._widow_step += 1
        art = arts[self._widow_step % len(arts)]
        return f"Intel update: {art['title']} — via {art.get('source', 'unknown')}."

    def _hawkeye(self, prompt: str) -> str:
        m = self._m()
        cpu, mem, disk = m.get("cpu", 0), m.get("mem", 0), m.get("disk", 0)
        alerts = []
        if cpu > 85:  alerts.append(f"CPU {cpu:.0f}%")
        if mem > 85:  alerts.append(f"MEM {mem:.0f}%")
        if disk > 90: alerts.append(f"DISK {disk:.0f}%")
        if alerts:
            return f"Eyes on target. Vitals elevated: {' / '.join(alerts)}."
        return random.choice([
            f"Vitals nominal. CPU {cpu:.0f}%, MEM {mem:.0f}%, DISK {disk:.0f}%.",
            "All clear. Nothing on the scope.",
            "Watching. Nothing moves without me seeing it.",
        ])

    def _hulk(self, prompt: str) -> str:
        # Real work: scan a small folder each tick. Rotates through a few.
        targets = [
            Path.home() / "Desktop",
            Path.home() / "Downloads",
            Path.home() / "Documents",
        ]
        self._hulk_step += 1
        target = targets[self._hulk_step % len(targets)]
        if not target.exists():
            return f"Target folder unreachable. Hulk will try another."
        count, size = _scan_folder(target, max_items=2000)
        return f"Smashed through {target.name}: {count} files, {_human_bytes(size)}."

    def _thor(self, prompt: str) -> str:
        now = datetime.now()
        hour_str = now.strftime("%H:%M")
        return random.choice([
            f"Hear me — the hour stands at {hour_str}.",
            f"By Mjolnir, the time is {hour_str}.",
            f"The clock turns to {hour_str}. Maintain your post, mortal.",
            f"At {hour_str}, the watch continues unbroken.",
        ])

    def _vision(self, prompt: str) -> str:
        self._vision_step += 1
        m = self._m()
        arts = self._articles()
        now = datetime.now().strftime("%H:%M")
        bits = []
        if m:
            bits.append(f"CPU {m.get('cpu', 0):.0f}%, memory {m.get('mem', 0):.0f}%")
        if arts:
            bits.append(f"{len(arts)} headlines tracked")
        if not bits:
            return "Synthesis incomplete. Awaiting more data."
        return f"Synthesis at {now}: {'; '.join(bits)}."

    # ── tone helpers ───────────────────────────────────────────
    @staticmethod
    def _cpu_comment(v: float) -> str:
        if v < 20: return "Plenty of headroom."
        if v < 60: return "Comfortable load."
        if v < 85: return "Working warm but fine."
        return "Approaching saturation — recommend triage."

    @staticmethod
    def _mem_comment(v: float) -> str:
        if v < 50: return "Memory ample."
        if v < 80: return "Memory steady."
        if v < 90: return "Memory tight — close idle tabs if convenient."
        return "Memory critical — paging imminent."

    @staticmethod
    def _disk_comment(v: float) -> str:
        if v < 70: return "Storage healthy."
        if v < 90: return "Storage filling up."
        return "Storage nearly exhausted — recommend a sweep."
