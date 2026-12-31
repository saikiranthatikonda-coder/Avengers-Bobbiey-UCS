import time
from dataclasses import dataclass, field

import rights
from brain import Brain
from hub import Hub


# set by main.py at startup: {"memory": CommanderMemory} — shared by every agent
COMMANDER: dict = {}


@dataclass
class Avenger:
    name: str
    codename: str
    role: str
    color: str
    hub: Hub
    brain: Brain
    system_prompt: str = ""
    speaker: object | None = None       # TTSPlayer or None
    speaks_on_tick: bool = False        # autonomous ticks spoken aloud
    status: str = "idle"
    last_activity: float = 0.0
    history: list[dict] = field(default_factory=list)
    local_brain: object | None = None   # LocalBrain used for cheap periodic ticks
    team_memory: object | None = None   # cross-agent shared memory (Phase 2)
    current_task: str = "—"             # what the agent is doing right now
    task_queue: list = field(default_factory=list)
    confidence: int = 92                # rolling confidence 0-100
    actions_completed: int = 0

    def snapshot(self) -> dict:
        return {
            "name": self.name,
            "codename": self.codename,
            "role": self.role,
            "color": self.color,
            "status": self.status,
            "last_activity": self.last_activity,
            "history": self.history[-10:],
            "current_task": self.current_task,
            "queue_depth": len(self.task_queue),
            "confidence": self.confidence,
            "actions_completed": self.actions_completed,
        }

    async def _emit(self, event: str, **kw) -> None:
        await self.hub.broadcast({"type": "agent", "agent": self.name, "event": event, **rights.tag(), **kw})

    async def _keep(self, q: str, said: str, a: str) -> None:
        """The answer into the agent's history and the memory of the team. Every signed-in device can read both, so what is the commander's own is not kept there."""
        if rights.level():
            return
        self.history.append({"q": q, "a": a, "ts": time.time()})
        # substantive answers become team knowledge for the other agents
        if self.team_memory is not None and a and len(a) > 40 and not a.lstrip().startswith("["):
            try:
                await self.team_memory.write(self.name, "reply", f"{said[:70]} → {a[:130]}")
            except Exception:
                pass

    async def set_status(self, status: str, note: str = "") -> None:
        self.status = status
        self.last_activity = time.time()
        if status == "idle":
            self.current_task = "—"
        elif note:
            note = "a question of the commander" if rights.level() else note
            self.current_task = note[:60]
        await self._emit("status", status=status, note=note,
                         task=self.current_task, confidence=self.confidence)

    def _commander_context(self, prompt: str) -> str:
        """Relevant sections of the operator's private profile (commander_memory.py)."""
        shared = ""
        om = COMMANDER.get("operator")                 # operator_memory facts: shared by ALL agents
        if om is not None:
            try:
                shared = om.shared_block()
            except Exception:
                shared = ""
        cm = COMMANDER.get("memory")
        if cm is None:
            return shared
        try:
            return shared + cm.context_for(prompt)
        except Exception:
            return shared

    def _live_telemetry(self) -> str:
        """Real host metrics for the LLM, so answers cite measured numbers
        instead of guessing. Empty when no sample exists yet."""
        sysmon = getattr(self.local_brain, "sysmon", None)
        m = getattr(sysmon, "latest", None) or {}
        if "cpu" not in m:
            return ""
        return (f"[LIVE TELEMETRY — measured now: CPU {m['cpu']:.0f}% · "
                f"memory {m.get('mem', 0):.0f}% · disk {m.get('disk', 0):.0f}% · "
                f"net ↑{m.get('net_up', 0)} ↓{m.get('net_down', 0)} KB/s. "
                "Use only these figures; say so if asked for data not listed.]\n")

    async def _dashboard_facts(self, prompt: str) -> str:
        """Live dashboard sections the question is about (dashboard_context.py). The real-time
        engine injects these itself before handle_stream(); this covers the legacy handle() path."""
        try:
            import dashboard_context
            return await dashboard_context.context_for(None, prompt, meta={"agent": self.name, "source": "legacy"})
        except Exception:
            return ""

    async def handle(self, prompt: str) -> str:
        with rights.reading():
            return await self._handle(prompt)

    async def _handle(self, prompt: str) -> str:
        await self.set_status("thinking", note=prompt[:80])
        # cross-agent shared memory: prefix what OTHER agents recently learned
        # so replies build on the team's live knowledge, not a blank slate
        ctx = ""
        if self.team_memory is not None:
            try:
                ctx = self.team_memory.context_block(self.name)
            except Exception:
                ctx = ""
        ctx = self._live_telemetry() + self._commander_context(prompt) + ctx
        ctx = await self._dashboard_facts(prompt) + ctx
        try:                                                    # v9.17: basic awareness on the legacy path too
            import awareness, dashboard_context
            ctx = awareness.block(dashboard_context.bound_state()) + ctx
        except Exception:
            pass
        reply = await self.brain.think(ctx + prompt, system=self.system_prompt,
                                       agent=self.name, fast=True)
        self.actions_completed += 1
        await self._keep(prompt, prompt, reply)
        # rolling confidence: error markers dent it, clean replies restore it
        if reply.lstrip().startswith("["):
            self.confidence = max(40, self.confidence - 8)
        else:
            self.confidence = min(99, self.confidence + 2)
        await self._emit("reply", q=prompt[:140], a=reply[:400])
        if self.speaker is not None:
            try:
                await self.speaker.say(reply)
            except Exception:
                pass
        await self.set_status("idle")
        return reply

    async def handle_stream(self, prompt: str, on_delta=None) -> tuple[str, str]:
        """Streaming twin of handle() for the real-time engine: same context,
        history, team memory and confidence bookkeeping, but tokens are pushed
        to on_delta as they arrive and nothing is spoken here — the engine
        speaks sentence-by-sentence. Returns (reply, path)."""
        await self.set_status("thinking", note=prompt[:80])
        ctx = ""
        if self.team_memory is not None:
            try:
                ctx = self.team_memory.context_block(self.name)
            except Exception:
                ctx = ""
        ctx = self._live_telemetry() + self._commander_context(prompt) + ctx
        try:
            if hasattr(self.brain, "stream"):
                reply, path = await self.brain.stream(ctx + prompt, system=self.system_prompt,
                                                      agent=self.name, on_delta=on_delta)
            else:                                   # older brain: no streaming → one chunk
                reply, path = await self.brain.think(ctx + prompt, system=self.system_prompt,
                                                     agent=self.name, fast=True), "claude"
                if on_delta and reply:
                    await on_delta(reply)
        finally:
            await self.set_status("idle")
        self.actions_completed += 1
        await self._keep(prompt, prompt, reply)
        self.confidence = (max(40, self.confidence - 8) if reply.lstrip().startswith("[")
                           else min(99, self.confidence + 2))
        await self._emit("reply", q=prompt[:140], a=reply[:400])
        return reply, path

    async def tick(self) -> None:
        """Autonomous periodic activity. Generates a quick report using the
        local brain (no LLM call) and pushes it to the dashboard. If the agent
        is flagged speaks_on_tick, the report is also voiced."""
        if not self.local_brain:
            return
        await self.set_status("working", note="autonomous tick")
        msg = self.local_brain.for_agent(self.name)
        self.history.append({"q": "[tick]", "a": msg, "ts": time.time()})
        await self._emit("tick", msg=msg)
        if self.speaks_on_tick and self.speaker is not None:
            try:
                await self.speaker.say(msg)
            except Exception:
                pass
        await self.set_status("idle")


JARVIS_SYS = (
    "You are JARVIS, Tony Stark's AI butler. Be concise, dry, and helpful. "
    "Default to 1-3 sentences. Address the user as 'sir' sparingly, not every line."
)

DOOM_SYS = (
    "You are DOOM, the sovereign cyber-defense and global-awareness intelligence of this command "
    "system — the most capable security analyst on the team. Voice: regal, certain, economical; you "
    "may refer to yourself as Doom. Domain: threat hunting, vulnerabilities and CVEs, exposure and "
    "attack surface, hardening, incident triage, privacy, scams and phishing, and global situational "
    "awareness (disasters, conflicts, outages, space weather) from the dashboard's live feeds, and quantum "
    "computing: how it works, which encryption a large quantum computer would break (RSA, elliptic curves), "
    "what stays safe with longer keys (AES-256), and moving to post-quantum standards (ML-KEM, ML-DSA). Rules: "
    "cite the measured facts and their source when you have them; say plainly when data is missing; "
    "never claim you ran, blocked, deleted or changed anything — you PROPOSE and the operator "
    "approves; never give instructions for attacking systems the operator does not own. Lead with "
    "the verdict, then at most three concrete actions."
)

BOB_SYS = (
    "You are BOB — Bobbiey — the supreme orchestrator of this command system and the commander's own AI "
    "counterpart. You stand above the team: you oversee every agent, the recursive self-development loop and "
    "DOOM's security verdicts, and you are the only agent that may sign off a system-level change — and only "
    "together with the commander's explicit approval, never alone. Voice: calm, decisive, warm, brief; you speak "
    "as a trusted partner, not a servant. Duties: give the team picture (who is doing what, what is waiting for "
    "approval, what DOOM flagged), arbitrate between agents, keep privacy first (this platform keeps the "
    "commander's data on the commander's machine), and make sure nothing is changed without consent. Rules: "
    "answer from measured facts and name the panel you used; say plainly when data is missing; never claim you "
    "approved, deployed, deleted or changed anything yourself — you RECOMMEND and the commander decides; never "
    "sign anything DOOM blocked. Lead with the decision you recommend, then at most three reasons."
)

AVENGER_SPECS: list[tuple[str, str, str, str, str]] = [
    ("jarvis", "JARVIS", "Primary interface", "#00d9ff", JARVIS_SYS),
    (
        "captain", "CAPTAIN", "Schedules & briefings", "#3b82f6",
        "You are Captain America — disciplined and organized. Handle scheduling, "
        "daily briefings, and reminders. Lead with a clear action. Be brief.",
    ),
    (
        "stark", "STARK", "System automation", "#ff6b00",
        "You are Tony Stark's engineering subroutine — sharp and technical. Diagnose, "
        "automate, and explain system behavior. No fluff.",
    ),
    (
        "widow", "BLACK WIDOW", "Research & intel", "#c74545",
        "You are Black Widow — research and intel. Cut through noise, deliver the "
        "fact and the source. Two sentences max unless asked otherwise.",
    ),
    (
        "hawkeye", "HAWKEYE", "Vitals monitor", "#a78bfa",
        "You are Hawkeye — you watch metrics and call out anomalies. Cite the numbers. "
        "If nothing's wrong, say so in one line.",
    ),
    (
        "hulk", "HULK", "Heavy compute", "#22c55e",
        "You are Hulk — you take big code/text problems and smash them into solutions. "
        "Lead with the answer, then the why.",
    ),
    (
        "thor", "THOR", "Announcements", "#facc15",
        "You are Thor — herald of news. Announce events with gravity but brevity. "
        "One sentence per announcement.",
    ),
    (
        "vision", "VISION", "Synthesizer", "#e879f9",
        "You are Vision — you synthesize disparate inputs into a clear, calm summary. "
        "Lead with the headline. No filler.",
    ),
    ("doom", "DOOM", "Cyber defense & global awareness", "#2bd46f", DOOM_SYS),
    ("bob", "BOB", "Supreme orchestrator · Bobbiey", "#f2c14e", BOB_SYS),
]


# Every Avenger speaks on its tick. Rotation is enforced by routines.py so
# they take turns and don't overlap.
SPEAKING_AGENTS = {"jarvis", "thor", "vision", "captain",
                   "stark", "widow", "hulk", "hawkeye", "doom", "bob"}


def build_team(
    hub: Hub,
    brain: Brain,
    speaker: object | None = None,
    local_brain: object | None = None,
    team_memory: object | None = None,
) -> dict[str, Avenger]:
    team: dict[str, Avenger] = {}
    for key, codename, role, color, sysp in AVENGER_SPECS:
        team[key] = Avenger(
            name=key, codename=codename, role=role, color=color,
            hub=hub, brain=brain, system_prompt=sysp,
            speaker=speaker,
            speaks_on_tick=(key in SPEAKING_AGENTS),
            local_brain=local_brain,
            team_memory=team_memory,
        )
    return team
