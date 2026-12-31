"""Real-Time Interaction & Action Engine — the single command pipeline of BUCS.

Every command — spoken, typed, clicked, clapped, or raised by another
subsystem — flows through Engine.submit():

    RECEIVED → ACK (instant) → ROUTE → [HANDOFF] → REASON (streamed) / ACT
             → RESPOND (spoken sentence-by-sentence) → DONE | FAILED | CANCELLED

and every stage is broadcast on the hub as {"type": "cmd", "stage": …} with
timings, so the dashboard shows exactly what BUCS is doing, live.

Design rules (see CLAUDE.md §6b):
* Fast path first: intents.py answers from live data / runs allow-listed
  actions without an LLM (ms). Only unmatched requests reach an agent.
* Stream everything: Claude/Ollama tokens are pushed as they arrive and
  spoken per sentence, so audio starts long before the reply is finished.
* Never block, always cancellable: each command is its own task; "stop",
  a double clap during speech, or the UI cancel button kills it (incl. the
  CLI subprocess and queued speech).
* One context: voice, text and UI share the conversation memory, so a
  follow-up typed after a spoken question still has context.
* Measure: per-path latency (p50/p95) is kept and exposed at /api/engine.
* Graceful: any failure degrades to the existing behaviour (agent.handle /
  templates); the engine never takes BUCS down.
"""

import asyncio
import contextvars
import re
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

import intents
import rights
from brain import OWN_WORK

SENTENCE_END = re.compile(r"([.!?…])(\s+|$)")
_MD = [(re.compile(r"```.*?```", re.S), " "), (re.compile(r"`([^`]*)`"), r"\1"),
       (re.compile(r"\*\*|__|\*|#+\s*|^\s*[-•>]\s+", re.M), ""), (re.compile(r"\[([^\]]+)\]\([^)]+\)"), r"\1"),
       (re.compile(r"\s*[│·•→←]\s*"), ", "), (re.compile(r"\s{2,}"), " ")]
SPOKEN_STYLE = ("[You are speaking aloud to the operator in a live voice conversation. "
                "Answer in 1-3 short, plain spoken sentences. No markdown, lists, headings "
                "or emoji. Ask a brief follow-up question only if truly needed.] ")
# v9.6 · field data: the model replied "Scrolling up" / "the map is full screen" to commands the fast
# path missed, without anything happening. A chat reply cannot act, so it must never claim to.
ACTION_HONESTY = ("[You cannot scroll, open or close panels, switch map views, go full screen or press any "
                  "dashboard button from this reply: those run only as BUCS commands. Never say or imply you did "
                  "one. If the operator asked for such an action, say plainly that you didn't catch it as a command "
                  "and give the exact words to say, e.g. 'scroll to the global map', 'full screen the map', "
                  "'operator view', 'exit full screen', 'scroll down'.] ")


def speakable(text: str) -> str:
    """Strip markdown/symbols so TTS never reads "asterisk asterisk"."""
    for pat, rep in _MD:
        text = pat.sub(rep, text)
    return text.strip(" ,")


class Kept(tuple):
    """A turn of the conversation: (question, answer, agent). private: only the commander may hear it again (rights.mark).
    here: no later prompt gets it, because BUCS answered it without a model, or because it follows from such a turn already."""
    private, here = "", False


SPOKEN_SOURCES = {"voice", "clap", "text", "ui"}
# sources whose operator is physically at the host (the microphone / clap detector is on this PC)
HOST_SOURCES = {"voice", "clap"}
# the command being processed in the current task (each command runs in its own task), so
# intents/agents can see who asked and from where without changing their signatures
CURRENT_CMD: contextvars.ContextVar = contextvars.ContextVar("bucs_current_cmd", default=None)


@dataclass
class Command:
    text: str
    source: str = "text"                 # voice | text | ui | clap | api | agent
    agent: str | None = None             # explicit target (wake word / @mention)
    host: bool = False                   # asked from the host machine (loopback / local mic)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created: float = field(default_factory=time.perf_counter)
    wall: float = field(default_factory=time.time)
    stage: str = "received"
    path: str = ""                       # fast | claude | local-llm | template | control
    intent: str = ""
    handled_by: str = ""
    reply: str = ""
    error: str = ""
    marks: dict = field(default_factory=dict)   # stage → ms since created
    acted: bool | None = None            # an action's real outcome, None when nothing was to be done
    speak: bool = False                  # replies to this command are spoken
    dev: tuple = ("", "")                # which device asked: (id, name) of a phone, ("", "") = this PC (rights.ORIGIN)
    answer: tuple | None = None          # (question, yes): a press on YES or NO of exactly this waiting question (sidekick.py)
    private: str = ""                    # what it says is the commander's own: rights.OWN or rights.HERE (rights.mark)
    follows: bool = False                # its prompt held such an answer (_said_before)
    note: str = ""                       # what happened just before (an approved step), for the agent only
    tools: list = field(default_factory=list)
    task: asyncio.Task | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)

    def mark(self, key: str) -> float:
        ms = round((time.perf_counter() - self.created) * 1000, 1)
        self.marks.setdefault(key, ms)
        return ms

    def public(self, shown: bool = True) -> dict:
        return {"id": self.id, "text": self.text[:200] if shown else "", "source": self.source, "stage": self.stage,
                "agent": self.handled_by or self.agent, "path": self.path, "intent": self.intent,
                "reply": self.reply[:600] if shown else "", "error": self.error if shown else "", "marks": self.marks, "ts": self.wall}


class SentenceChunker:
    """Turns a token stream into speakable sentences (first one ASAP)."""

    def __init__(self, min_len: int = 24, max_len: int = 220, first_min: int = 4) -> None:
        # the FIRST sentence goes out as soon as it's complete (time-to-first-
        # audio); later short ones merge so speech doesn't sound choppy
        self.buf = ""
        self.min_len, self.max_len, self.first_min = min_len, max_len, first_min
        self.sent = 0

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out = []
        while True:
            m = None
            need = self.first_min if (self.sent + len(out)) == 0 else self.min_len
            for mm in SENTENCE_END.finditer(self.buf):
                if mm.end() >= need:
                    m = mm
                    break
            if m:
                out.append(self.buf[:m.end()].strip())
                self.buf = self.buf[m.end():]
                continue
            if len(self.buf) > self.max_len:                     # run-on: break at a comma/space
                cut = max(self.buf.rfind(", ", 0, self.max_len), self.buf.rfind(" ", 0, self.max_len))
                cut = cut if cut > self.min_len else self.max_len
                out.append(self.buf[:cut + 1].strip())
                self.buf = self.buf[cut + 1:]
                continue
            out = [s for s in out if s]
            self.sent += len(out)
            return out

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []


class Engine:
    def __init__(self, state: dict, context_turns: int = 14) -> None:
        self.state = state
        self.active: dict[str, Command] = {}
        self.recent: deque = deque(maxlen=40)
        self.context: deque = deque(maxlen=context_turns)     # shared (q, a, agent)
        self.latency: dict[str, deque] = {}                    # path → deque of total ms
        self.first_token: deque = deque(maxlen=50)
        self.first_speech: deque = deque(maxlen=50)
        self.totals = {"commands": 0, "fast": 0, "llm": 0, "cancelled": 0, "failed": 0}
        self.listeners: list = []                              # callables(cmd) on finish
        try:                                                   # agents can read every dashboard section
            import dashboard_context
            dashboard_context.bind(state)
        except Exception:
            pass

    # ── public API ────────────────────────────────────────────────
    @property
    def hub(self):
        return self.state.get("hub")

    async def submit(self, text: str, source: str = "text", agent: str | None = None,
                     wait: bool = False, speak: bool | None = None, on_done=None,
                     host: bool | None = None, answer: tuple | None = None) -> Command:
        # host: the HTTP layer says whether the request came from the host itself; voice/clap
        # come from this PC's microphone. Anything else (agents, unknown callers) is not host.
        cmd = Command(text=(text or "").strip(), source=source,
                      agent=(agent or None) and agent.lower(),
                      host=bool(host) if host is not None else source in HOST_SOURCES,
                      dev=("", "") if source in HOST_SOURCES else rights.device())
        self.totals["commands"] += 1
        speak = (source in SPOKEN_SOURCES) if speak is None else speak
        # a new request from the operator supersedes speech still playing for an
        # older one (people interrupt each other); running work is not touched
        tts = self.state.get("tts")
        if source in SPOKEN_SOURCES and tts is not None and hasattr(tts, "cancel"):
            busy = getattr(tts, "speaking", False) or getattr(tts, "held", False) is True or (hasattr(tts, "q") and not tts.q.empty())
            if busy:
                tts.cancel()
        cmd.speak, cmd.answer = bool(speak), answer
        self.active[cmd.id] = cmd
        cmd.task = asyncio.create_task(self._run(cmd, speak, on_done))
        if wait:
            await cmd.done.wait()
        return cmd

    async def cancel(self, cmd_id: str | None = None, reason: str = "operator") -> int:
        """Cancel one command (or all active ones) and stop speech now."""
        targets = [self.active[cmd_id]] if cmd_id in self.active else \
                  ([] if cmd_id else list(self.active.values()))
        for c in targets:
            if c.task and not c.task.done():
                c.task.cancel()
        tts = self.state.get("tts")
        stopped_speech = bool(tts and getattr(tts, "cancel", None) and tts.cancel())
        if self.hub and (targets or stopped_speech):
            await self.hub.broadcast({"type": "cmd", "stage": "interrupt", "reason": reason,
                                      "ids": [c.id for c in targets], "speech": stopped_speech})
        return len(targets) + int(stopped_speech)

    async def summon(self, agent: str = "jarvis", source: str = "clap") -> Command:
        """Open a conversation without a request (double clap / bare wake word)."""
        cmd = Command(text="", source=source, agent=agent)
        self.totals["commands"] += 1
        self.active[cmd.id] = cmd
        await self._emit(cmd, "received")
        greeting = "Yes, sir? I'm listening."
        cmd.path, cmd.intent, cmd.handled_by, cmd.reply = "control", "summon", agent, greeting
        await self._agent_reply(agent, "(summoned)", greeting)
        await self._finish(cmd, "done")
        await self._say(greeting, cmd)
        return cmd

    def snapshot(self) -> dict:
        def pct(xs, p):                       # linear-interpolated percentile
            xs = sorted(xs)
            if not xs:
                return None
            k = p * (len(xs) - 1); lo = int(k); hi = min(lo + 1, len(xs) - 1)
            return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)
        seen = lambda c: c.public(rights.hears(self.state, c.private))      # noqa: E731
        return {
            "active": [seen(c) for c in self.active.values()],
            "recent": [seen(c) for c in list(self.recent)[-15:]][::-1],
            "latency": {p: {"n": len(v), "p50_ms": pct(v, 0.5), "p95_ms": pct(v, 0.95)}
                        for p, v in self.latency.items()},
            "first_token_p50_ms": pct(self.first_token, 0.5),
            "first_speech_p50_ms": pct(self.first_speech, 0.5),
            "totals": self.totals,
            "context_turns": len(self.context),
            "actions": __import__("win_actions").catalog(),
        }

    # ── pipeline ──────────────────────────────────────────────────
    async def _run(self, cmd: Command, speak: bool, on_done) -> None:
        CURRENT_CMD.set(cmd)                                   # task-local: this command only
        OWN_WORK.set(False)                                    # somebody asked, also when the microphone loop passed it on
        try:
            if rights.words(cmd.text, self.state):
                rights.mark(self.state)
            await self._emit(cmd, "received")
            await self._emit(cmd, "ack")                       # instant visual acknowledgement
            if not cmd.text:
                return await self._finish(cmd, "done")
            if cmd.answer is None and intents.is_cancel(cmd.text):
                import talk
                hit = talk.stop_everything(self.state) if intents.is_emergency(cmd.text) else talk.stop_all(self.state)
                n = int(bool(hit)) + await self.cancel(reason=f"{cmd.source}: {cmd.text}")
                cmd.path, cmd.intent, cmd.handled_by = "control", "cancel", "jarvis"
                cmd.reply = "Standing down." if n else "Nothing to stop, sir."
                return await self._finish(cmd, "done")

            # custom team members (customagents.py): "<name>, …" addresses one from any source,
            # and a request addressed to one is answered by that agent under its own limits
            # (allowed sections / tools), never by the operator fast path
            member = self._custom_member(cmd)
            if member is None and not cmd.agent:
                cmd.agent = intents.addressed(cmd.text)        # v9.20: "doom, …" typed or tapped is answered by DOOM
            # v9.19: a yes / no BUCS is waiting for, or a correction to the running computer task
            import talk
            got = await talk.settle(self.state, *cmd.answer) if cmd.answer else await talk.on_operator(self.state, cmd) if member is None else None
            if got is None and member is None:
                got = await talk.instant(self.state, cmd)
            if got and "say" in got:
                cmd.path, cmd.intent, cmd.handled_by, cmd.reply = "fast", "talk", cmd.agent or "jarvis", got["say"]
                await self._emit(cmd, "routed", route="fast", intent=cmd.intent)
                await self._agent_reply(cmd.handled_by, cmd.text, cmd.reply)
                if speak:
                    await self._say(cmd.reply, cmd)
                return await self._finish(cmd, "done")
            if got:
                cmd.note = got["note"]
            t = time.perf_counter()
            # v9.19: an instant command answers one-step requests only; with tools on, the agent
            # carries a request with several steps through to the end
            able = member is None and talk.available(self.state, (self.state.get("team") or {}).get(cmd.agent or "jarvis"))
            res = None if member is not None or cmd.note or (able and talk.compound(cmd.text)) else \
                await intents.match(self.state, cmd.text)
            if res and able and talk.missed(cmd.text, res):
                res = None
            if res is None and member is None and not cmd.note and not (able and talk.compound(cmd.text)):
                import orders                                  # v10.3: loosely said orders, by a small model on this computer
                said = await orders.understand(self.state, cmd.text)
                res = await intents.match(self.state, said) if said else None
            if res is None and member is None and not cmd.note and cmd.agent in (None, "", "jarvis") and getattr(self.state.get("brain"), "mode", "") in ("local", "offline"):
                import facts                                   # v10.1: no AI at all: what BUCS can read about it is better than "I can't"
                res = await facts.nearest(self.state, cmd.text)
            cmd.marks["route_ms"] = round((time.perf_counter() - t) * 1000, 2)
            if res:
                await self._fast(cmd, res, speak)
            else:
                await self._reason(cmd, speak)
            await self._finish(cmd, "done")
        except asyncio.CancelledError:
            cmd.error = "cancelled"
            self.totals["cancelled"] += 1
            await self._finish(cmd, "cancelled")
        except Exception as e:                                # never take BUCS down
            cmd.error = str(e)[:300]
            self.totals["failed"] += 1
            await self._finish(cmd, "failed")
        finally:
            if on_done:
                try:
                    on_done(cmd)
                except Exception:
                    pass

    async def _fast(self, cmd: Command, res: dict, speak: bool) -> None:
        cmd.path, cmd.intent = "fast", res.get("intent", "")
        self.totals["fast"] += 1
        rights.mark(self.state, res.get("private"))            # a body reading, a plan, a file: before the first word of it leaves
        agent = cmd.agent if cmd.agent and not res.get("agent") else (res.get("agent") or cmd.agent or "jarvis")
        cmd.handled_by = agent
        await self._emit(cmd, "routed", route="fast", intent=cmd.intent)
        say = res.get("say")
        if res.get("slow") and res.get("run"):
            if say:                                           # instant ack for long work
                await self._agent_reply(agent, cmd.text, say)
                if speak:
                    await self._say(say, cmd)

            async def progress(msg):
                await self._emit(cmd, "progress", detail=msg)
            await self._emit(cmd, "acting", detail=res.get("action", {}).get("name", ""))
            say = await res["run"](progress)
        elif res.get("do"):
            await self._emit(cmd, "acting", detail=res.get("action", {}).get("name", ""))
            out = await asyncio.get_running_loop().run_in_executor(None, res["do"])
            say = out.get("say") or ("Done." if out.get("ok") else "That didn't work, sir.")
            res.setdefault("action", {})["ok"] = cmd.acted = bool(out.get("ok"))
        if res.get("action"):
            await self._audit(f"action.{res['action'].get('name', 'unknown')}",
                              f"{cmd.source}: {'(private)' if cmd.private else cmd.text[:80]} → {'ok' if res['action'].get('ok', True) else 'failed'}")
        import acts
        acts.note(self.state, res.get("action"), cmd.text)     # v10.3: from now on "it" is what was just opened
        for msg in res.get("ui") or []:
            await self.hub.broadcast(msg)
        cmd.reply = say or ""
        await self._agent_reply(agent, cmd.text, cmd.reply)
        if speak and cmd.reply and not res.get("slow"):
            await self._say(cmd.reply, cmd)
        elif speak and res.get("slow") and cmd.reply:
            await self._say(cmd.reply, cmd)

    async def _reason(self, cmd: Command, speak: bool) -> None:
        team = self.state.get("team") or {}
        target = cmd.agent if cmd.agent in team else None
        delegated = None
        if not target and self.conversation_mode():
            target = "jarvis"                       # one consistent agent to talk to
        if not target:
            delegated = intents.delegate(cmd.text)
            target = delegated if delegated in team else "jarvis"
        agent = team.get(target)
        if agent is None:
            raise RuntimeError(f"no agent '{target}'")
        cmd.handled_by = target
        await self._emit(cmd, "routed", route="agent", agent=target)
        if delegated and target != "jarvis":
            await self._emit(cmd, "handoff", **{"from": "jarvis", "to": target})
        import talk
        tools = talk.available(self.state, agent)
        if speak and cmd.source == "voice":
            asyncio.create_task(self._late_ack(cmd))          # v9.19: only when the answer is slow

        prompt = ACTION_HONESTY + cmd.text
        if tools:
            prompt = talk.RULES + cmd.note + cmd.text
        elif cmd.note:
            prompt = ACTION_HONESTY + cmd.note + cmd.text
        if not cmd.host:
            prompt = f"[Asked from a device that may only see and ask. You can't act on the PC for it. If it wants something done there, say this: {rights.CONTROL}] " + prompt
        if cmd.source in ("voice", "clap") or (self.conversation_mode() and cmd.source != "api"):
            prompt = SPOKEN_STYLE + prompt
        prompt = talk.history(self._said_before(cmd)) + prompt
        try:
            import skills                                      # v10.4: "use the meeting notes skill: …"
            how = skills.get(self.state).note(cmd.text)
            if how:
                prompt = how + prompt
                await self._emit(cmd, "grounding", sources="skill")
        except Exception:
            pass
        outside = False                              # did text from outside BUCS reach this prompt?
        # real date/time/location always; live news/Wikipedia/prices for time-sensitive questions
        try:
            import livefacts
            if livefacts.is_time_sensitive(cmd.text):
                outside = True
                await self._emit(cmd, "grounding", sources="live")
            prompt = await livefacts.ground(self.state, cmd.text) + prompt
            cmd.mark("grounded_ms")
        except Exception:
            pass
        # v9.17: basic awareness (location, what's connected, brain, mic, every section) on every request
        try:
            import awareness
            prompt = awareness.block(self.state) + prompt
        except Exception:
            pass
        # live dashboard sections the question is about (threats, map, cyber analyst, computer use…)
        try:
            import dashboard_context
            facts = await dashboard_context.context_for(
                self.state, cmd.text, meta={"cmd_id": cmd.id, "agent": target, "source": cmd.source},
                allow=(agent.sections_allowed                      # custom agents: their sections only
                       if isinstance(getattr(agent, "sections_allowed", None), frozenset) else None))
            if facts:
                outside = True
                await self._emit(cmd, "grounding", sources="dashboard",
                                 sections=dashboard_context.LAST.get("sections", []))
                prompt = facts + prompt
                cmd.mark("dashboard_ms")
        except Exception:
            pass

        chunker = SentenceChunker()
        pending = {"buf": "", "t": 0.0}

        async def on_delta(txt: str):
            cmd.mark("first_token_ms")
            cmd.reply += txt                                   # partial survives a cancel
            pending["buf"] += txt
            now = time.perf_counter()
            if now - pending["t"] > 0.08:                       # throttle UI deltas (~12/s)
                await self._emit(cmd, "delta", text=pending["buf"])
                pending["buf"], pending["t"] = "", now
            if speak:
                for sentence in chunker.feed(txt):
                    await self._say(sentence, cmd)

        await self._emit(cmd, "thinking", agent=target)
        turn = talk.open_turn(self.state, cmd, target, tainted=outside) if tools else None
        var = talk.TURN.set(turn)
        try:
            reply, path = await agent.handle_stream(prompt, on_delta=on_delta)
        finally:
            talk.TURN.reset(var)
            talk.close_turn(turn)
            if turn is not None:
                cmd.tools = list(turn.used)
        if pending["buf"]:
            await self._emit(cmd, "delta", text=pending["buf"])
        if speak:
            for sentence in chunker.flush():
                await self._say(sentence, cmd)
        cmd.path, cmd.reply = path, reply
        self.totals["llm"] += 1

    # ── helpers ───────────────────────────────────────────────────
    def _said_before(self, cmd: Command) -> list:
        """The conversation for the next prompt. What is the commander's own goes along once, for the question right after it, and then that answer is his own, too.
        Not longer: otherwise every later answer would be, and a phone that may only ask would hear of his plan in one of them."""
        turns = list(self.context)
        last = next((c for c in turns[-1:] if getattr(c, "private", "") and not c.here and rights.hears(self.state, c.private)), None)
        if last is not None:
            rights.mark(self.state, last.private)
            cmd.follows = True
        return [c for c in turns if not getattr(c, "private", "") or c is last]

    def _custom_member(self, cmd: Command):
        """The custom team member this command is for, or None. Resolves "<name>, …" through
        state["agent_resolver"] (set by customagents.py) when no agent was targeted."""
        team = self.state.get("team") or {}
        if not cmd.agent:
            resolve = self.state.get("agent_resolver")
            try:
                hit = resolve(cmd.text) if resolve else None
            except Exception:
                hit = None
            if hit and hit[0] in team and hit[1]:
                cmd.agent, cmd.text = hit[0], hit[1]
        agent = team.get(cmd.agent) if cmd.agent else None
        return agent if getattr(agent, "custom", False) is True else None

    def conversation_mode(self) -> bool:
        tts = self.state.get("tts")
        return bool(getattr(tts, "conversation_mode", False))

    _ACKS = ["On it, sir.", "One moment.", "Right away.", "Working on it."]

    def _ack_phrase(self) -> str:
        return self._ACKS[self.totals["commands"] % len(self._ACKS)]

    async def _late_ack(self, cmd: Command, after: float = 2.5) -> None:
        """A short "one moment" only when nothing has been said yet, and never over the operator."""
        await asyncio.sleep(after)
        tts = self.state.get("tts")
        if cmd.done.is_set() or cmd.reply or cmd.error or getattr(tts, "held", False):
            return
        await self._say(self._ack_phrase(), cmd)

    async def _say(self, text: str, cmd: Command) -> None:
        tts = self.state.get("tts")
        if not (tts and text and not text.lstrip().startswith("[")):
            return
        if not (tts.enabled and not tts.muted and tts.volume > 0):
            return
        cmd.mark("speech_queued_ms")
        text = speakable(text)
        if not text:
            return
        # a custom agent may have its own installed system voice (customagents.py)
        voice = getattr((self.state.get("team") or {}).get(cmd.handled_by), "voice", None)
        kw = {"voice": voice} if isinstance(voice, str) and voice else {}
        try:   # first_speech_ms = the moment playback really starts (TTS worker)
            asyncio.create_task(tts.say(text, on_start=lambda: cmd.mark("first_speech_ms"),
                                        channel="conversation", **kw))
        except TypeError:                                      # older TTS without channels
            asyncio.create_task(tts.say(text))

    async def _agent_reply(self, agent_key: str, q: str, a: str) -> None:
        agent = (self.state.get("team") or {}).get(agent_key)
        if agent is not None and a:
            await agent._emit("reply", q=q[:140], a=a[:400])

    async def _audit(self, action: str, detail: str) -> None:
        a = self.state.get("audit")
        if a is not None:
            rb = self.state.get("rbac", {})
            try:
                await a.log(action, detail, operator=rb.get("operator", "operator"),
                            role=rb.get("role", "commander"))
            except Exception:
                pass

    async def _emit(self, cmd: Command, stage: str, **kw) -> None:
        cmd.stage = stage
        ms = cmd.mark(f"{stage}_ms") if stage not in ("delta", "progress") else \
            round((time.perf_counter() - cmd.created) * 1000, 1)
        if self.hub:
            await self.hub.broadcast({"type": "cmd", "id": cmd.id, "stage": stage, "t_ms": ms,
                                      "source": cmd.source, "text": cmd.text[:200],
                                      "agent": cmd.handled_by or cmd.agent, **({"private": cmd.private} if cmd.private else {}), **kw})

    async def _finish(self, cmd: Command, stage: str) -> None:
        total = cmd.mark("total_ms")
        if stage == "done" and cmd.text:
            self.latency.setdefault(cmd.path or "unknown", deque(maxlen=50)).append(total)
            if "first_token_ms" in cmd.marks:
                self.first_token.append(cmd.marks["first_token_ms"])
            if "first_speech_ms" in cmd.marks:
                self.first_speech.append(cmd.marks["first_speech_ms"])
            if cmd.reply and cmd.path != "control":
                turn = Kept((cmd.text, cmd.reply, cmd.handled_by))
                turn.private, turn.here = cmd.private, bool(cmd.private) and (cmd.path == "fast" or cmd.follows)
                self.context.append(turn)
        await self._emit(cmd, stage, reply=cmd.reply[:600], path=cmd.path, intent=cmd.intent,
                         marks=cmd.marks, error=cmd.error, **({} if cmd.acted is None else {"acted": cmd.acted}))
        self.active.pop(cmd.id, None)
        self.recent.append(cmd)
        cmd.done.set()
        for fn in self.listeners:
            try:
                fn(cmd)
            except Exception:
                pass
