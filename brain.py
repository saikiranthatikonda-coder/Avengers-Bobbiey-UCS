import asyncio
import json
import os
import re
import shutil
import tempfile
import time
from contextvars import ContextVar
from pathlib import Path

from hotline import Line, Session, config_file, fit_picture, read_answer


def resolve_claude_bin(name: str = "claude") -> str:
    """Find the Claude CLI. An explicit path or a PATH hit wins; otherwise
    check the native installer's location (~/.local/bin), which the installer
    does not always add to PATH on Windows."""
    if shutil.which(name):
        return name
    if Path(name).name.lower() in ("claude", "claude.exe"):
        for d in cli_places():
            hit = shutil.which("claude", path=str(d))
            if hit:
                if str(d) not in os.environ.get("PATH", "").split(os.pathsep):       # an installation by npm needs its node, which lies beside it
                    os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + str(d)
                return hit
    return name


def cli_places() -> list[Path]:
    """Where Claude Code installs itself. A program started from the Finder or the Start menu does not get the PATH of a terminal."""
    h = Path.home()
    out = [h / ".local" / "bin", h / ".claude" / "local", h / ".claude" / "local" / "node_modules" / ".bin", h / ".npm-global" / "bin", h / ".bun" / "bin", h / ".volta" / "bin"]
    if os.name == "nt":
        out += [Path(os.environ.get("APPDATA", h)) / "npm", Path(os.environ.get("LOCALAPPDATA", h)) / "Microsoft" / "WinGet" / "Links"]
    else:
        out += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/home/linuxbrew/.linuxbrew/bin"), *sorted((h / ".nvm" / "versions" / "node").glob("*/bin"), reverse=True)]
    return out


# The CLI loads CLAUDE.md / project settings from its working directory. The
# server runs from the repo, whose CLAUDE.md is the *developer* manual — it must
# never leak into operator-facing agent replies, so calls run from a neutral dir.
BRAIN_CWD = Path(tempfile.gettempdir()) / "bobbiey-ucs-brain"


# v11.0.1: True for what BUCS does by itself (main.py's lifespan sets it, and every task started there inherits it), False for what somebody asked
# (requests of a page, orders in realtime.py). A free cloud model with 50 questions a day answers only the second kind.
OWN_WORK: ContextVar = ContextVar("own_work", default=False)


class Brain:
    """LLM brain via Claude Code in headless mode (`claude -p`).

    Probes for the CLI at startup. If unavailable, falls back to a local
    template brain so agents stay responsive. The dashboard displays which
    mode is active.
    """

    def __init__(self, claude_bin: str = "claude", local_brain=None, local_llm=None) -> None:
        self.claude_bin = resolve_claude_bin(claude_bin)
        self.local = local_brain
        self.local_llm = local_llm  # LocalLLM (OpenAI-compatible endpoint) or None
        self.mode: str = "unknown"  # "llm" | "local-llm" | "local" | "unknown"
        self.force_local = False    # user picked a local model → route replies to it
        self.provider = None        # llm_providers: selected custom provider client
        self.provider_name = None
        self.prefer_claude = False
        self.cloud_locked = False   # unlicensed customer install: no Claude calls (licensing.py)
        self.route_counts: dict[str, int] = {}   # replies per route since start (AI BRAIN ROUTER card)
        self.route_ms: dict[str, float] = {}     # last reply latency per route
        self.hotline = None         # hotline.py: sessions that wait for the next question
        self.flags: frozenset = frozenset()   # options this version of the CLI knows
        self.cli_name = claude_bin
        self.cli_here = self.signed_out = False   # Claude Code is on this computer; it is, but nobody is signed in

    async def _cli_says(self, arg: str, *more: str) -> str:
        proc = await asyncio.create_subprocess_exec(self.claude_bin, arg, *more, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=8.0)
        return out.decode(errors="ignore") if proc.returncode == 0 or arg == "auth" else ""

    def claude_path(self) -> str:
        return shutil.which(self.claude_bin) or self.claude_bin

    async def _signed_in(self) -> bool:
        """Only a clear "no" counts: older versions do not know the question. Nothing else of the answer is read or kept."""
        try:
            return json.loads(await self._cli_says("auth", "status")).get("loggedIn") is not False
        except Exception:
            return True

    async def probe(self) -> str:
        """Resolve brain mode: claude CLI → local LLM endpoint → templates."""
        self.claude_bin = resolve_claude_bin(self.cli_name)     # it may have been installed in the meantime
        try:
            version, options = await asyncio.gather(self._cli_says("--version"), self._cli_says("--help"), return_exceptions=True)
            self.cli_here = bool(isinstance(version, str) and version)
            self.signed_out = self.cli_here and not await self._signed_in()
            if self.cli_here and not self.signed_out:
                self.mode = "llm"
                if isinstance(options, str):
                    self.flags = frozenset(re.findall(r"--[a-z][a-z-]+", options))
                # still probe the local endpoint so the insights engine can use it
                if self.local_llm:
                    await self.local_llm.probe()
                return self.mode
        except Exception:
            pass
        if self.local_llm and await self.local_llm.probe():
            self.mode = "local-llm"
            return self.mode
        self.mode = "local" if self.local else "offline"
        return self.mode

    def picked(self):
        """The provider the operator chose, unless this is BUCS's own work and that provider counts its questions."""
        p = self.provider
        return None if p is not None and OWN_WORK.get() and getattr(p, "limited", False) is True else p

    def stand_in(self) -> tuple[str, str]:
        """(who answers, why the chosen provider does not). The reason is empty while it answers itself."""
        p = self.provider
        until = getattr(p, "rests_until", 0) if p is not None else 0
        if not isinstance(until, (int, float)) or until <= time.time():
            return self.provider_name or "", ""
        who = "Claude" if self.mode == "llm" and not self.cloud_locked else "the local model" if self.local_llm and self.local_llm.available else "BUCS without an AI model"
        return who, str(p.last_error or "It does not answer right now.")

    async def think(
        self,
        prompt: str,
        system: str | None = None,
        agent: str = "jarvis",
        timeout: float = 120.0,
        fast: bool = False,
    ) -> str:
        p = self.picked()
        if p is not None:                                # operator-selected provider first
            alt = await p.chat(prompt, system=system, timeout=timeout)
            if alt:
                return alt
        # Forced-local: the operator explicitly picked a local model in the UI,
        # so ALL replies route through it (falls back to Claude only if it errors).
        if self.force_local and self.local_llm and self.local_llm.available:
            alt = await self.local_llm.chat(prompt + " /no_think", system=system,
                                            timeout=timeout, max_tokens=220)
            if alt:
                return alt
            # local failed — fall through to Claude/templates below

        # Fast path (voice / typed chat) — only when Claude is NOT the active
        # brain. Operator policy (2026-09-28): Claude first whenever reachable;
        # latency-based switching made replies flip between Claude and a small
        # local model depending on the last insights call. Local still covers
        # insights and takes over if a Claude call fails (below).
        # "/no_think" suppresses Qwen3 reasoning.
        local_fast = (self.local_llm and self.local_llm.available
                      and self.local_llm.last_latency_ms is not None
                      and self.local_llm.last_latency_ms < 4000)
        if fast and local_fast and self.mode != "llm":
            alt = await self.local_llm.chat(prompt + " /no_think", system=system,
                                            timeout=min(timeout, 20), max_tokens=180)
            if alt:
                return alt
        if self.mode == "llm":
            reply = await self._llm_call(prompt, system, timeout)
            if reply.startswith("[brain"):
                # claude failed at runtime — try local LLM, then templates
                if self.local_llm and self.local_llm.available:
                    alt = await self.local_llm.chat(prompt, system=system, timeout=timeout)
                    if alt:
                        return alt
                if self.local:
                    return self.local.for_agent(agent, prompt)
            return reply
        if self.mode == "local-llm" and self.local_llm:
            reply = await self.local_llm.chat(prompt, system=system, timeout=timeout)
            if reply:
                return reply
            if self.local:
                return self.local.for_agent(agent, prompt)
            return "[brain unavailable]"
        # local / offline
        if self.local:
            return self.local.for_agent(agent, prompt)
        return "[brain unavailable]"

    def claude_ready(self) -> bool:
        """Claude answers right now (no other provider picked, not locked, the CLI is there)."""
        return self.mode == "llm" and self.provider is None and not self.force_local and not self.cloud_locked

    def open_session(self, system: str, kind: str = "plan", effort: str = "low") -> Session:
        """A conversation of several questions for one task (screen control, browser tasks)."""
        return Session(self, system, kind, effort)

    async def see(self, image_path: str, prompt: str, timeout: float = 60.0) -> str:
        """Look at a picture. It travels inside the message, so the CLI needs no tool at all: a prompt, or text held up to the
        webcam, cannot make it open a file. (Until v9.20 it opened the file itself, which took a second round trip.)"""
        try:
            data = await asyncio.to_thread(lambda: fit_picture(Path(image_path).read_bytes()))
        except Exception as e:
            return f"[brain error: the picture could not be read ({type(e).__name__})]"
        return await self._claude_stream(prompt, None, timeout, images=[data])

    def _cli_args(self, system: str | None, mcp: str | None = None, effort: str = "") -> list[str]:
        args: list[str] = [self.claude_bin, "-p", "--input-format", "stream-json"]     # questions arrive through the input pipe
        if mcp:
            # v9.19 TALK: the CLI's web search plus BUCS's own tools (talk.py), nothing else.
            # No shell and no file access; every BUCS tool call is checked by talk.call().
            args += ["--tools", "WebSearch", "--allowedTools", "WebSearch", "mcp__bucs", "--mcp-config", mcp]
        else:
            # pure reasoning over what we pass in, pictures included; with tools on, the CLI tries
            # (blocked) shell commands and stalls ~30 s.
            args += ["--tools", ""]
        # stream-json: words arrive as they are written, and we stop reading at the end of the answer (the CLI
        # tidies up for a while after it). --strict-mcp-config: skip the operator's claude.ai connectors, which the
        # CLI otherwise starts on every call.
        args += ["--output-format", "stream-json", "--include-partial-messages", "--verbose", "--strict-mcp-config"]
        if "--no-session-persistence" in self.flags:
            args.append("--no-session-persistence")           # the operator's questions are not written to the CLI's own history
        if effort and "--effort" in self.flags:
            args += ["--effort", effort]
        if system:
            args += ["--system-prompt", system]
        return args

    async def new_line(self, key: tuple, turn=None, reserve: bool = False) -> Line:
        """Start a session for (instructions, kind, effort). kind "talk" gets BUCS's tools: for `turn`, or `reserve`d for
        whoever asks next on this PC (hotline.py)."""
        system, kind, effort = key
        BRAIN_CWD.mkdir(parents=True, exist_ok=True)
        cfg = None
        if kind == "talk" and (turn is not None or reserve):
            import talk
            turn = turn or talk.reserve(self.hotline.state)
            cfg = config_file(BRAIN_CWD, turn)
        try:
            return await Line.start(self._cli_args(system or None, str(cfg) if cfg else None, effort), BRAIN_CWD, cfg, turn)
        except BaseException:
            if cfg is not None:
                cfg.unlink(missing_ok=True)
            raise

    async def _claude_stream(self, prompt: str, system: str | None, timeout: float, on_delta=None, images=()) -> str:
        """Ask Claude one question. Calls on_delta(text) as the words arrive and returns at the last one. Uses the waiting
        session when there is one (hotline.py). Errors come back as "[brain …]" strings."""
        if self.cloud_locked:
            return "[brain locked: cloud AI needs a Pro licence]"
        import talk
        turn = None if images else talk.TURN.get()            # v9.19: a conversational turn with tools
        if turn is not None:
            timeout = max(timeout, talk.TURN_TIMEOUT)
        key = (system or "", "talk" if turn is not None else "text", "")
        hot, t0, first = self.hotline, time.perf_counter(), None
        said: list = []

        async def delta(t: str) -> None:
            nonlocal first
            if first is None:
                first = (time.perf_counter() - t0) * 1000
            if on_delta:
                await on_delta(t)
        for attempt in range(2):
            line, ready, out = None, False, None
            try:
                line = hot.take(key, turn) if hot is not None and attempt == 0 else None
                ready = line is not None
                line = line or await self.new_line(key, turn)
                await line.ask(prompt, images)
                out = await asyncio.wait_for(read_answer(line, said, delta, turn), timeout - (time.perf_counter() - t0))
                if out is None and not ready:
                    await asyncio.wait_for(line.proc.wait(), 3)
                    await asyncio.sleep(0.05)
                    out = f"[brain error: {(list(line.errors) or ['the session ended early'])[-1][:200]}]"
            except FileNotFoundError:
                return "[brain offline: claude CLI not found]"
            except asyncio.TimeoutError:
                return "[brain timeout]"
            except asyncio.CancelledError:
                raise                                         # cancellation is the caller's decision
            except Exception as e:
                out = None if ready else f"[brain error: {e}]"
            finally:
                if line is not None:
                    line.close()                              # one question per session
            if out is None and (said or (turn is not None and turn.used)):
                out = "[brain error: the connection to the AI broke off]"
            if hot is not None and out is not None:
                hot.done(key, ready, first, not out.startswith("[brain"), turn is not None)
            if out is not None:
                return out
        return "[brain error: no answer]"

    async def _llm_call(self, prompt: str, system: str | None, timeout: float) -> str:
        return await self._claude_stream(prompt, system, timeout)

    # ── streaming entry point (real-time engine) ──────────────────
    async def stream(self, prompt: str, system: str | None = None, agent: str = "jarvis",
                     on_delta=None, timeout: float = 90.0) -> tuple[str, str]:
        t0 = time.perf_counter()
        reply, path = await self._stream(prompt, system, agent, on_delta, timeout)
        self.route_counts[path] = self.route_counts.get(path, 0) + 1
        self.route_ms[path] = round((time.perf_counter() - t0) * 1000)
        return reply, path

    async def _stream(self, prompt: str, system: str | None, agent: str,
                      on_delta, timeout: float) -> tuple[str, str]:
        """Like think(), but pushes text as it is generated. Returns (reply,
        path) with path in {"claude", "local-llm", "template"}. Same provider
        policy as think(): operator-forced local first, then Claude, then the
        local LLM, then rule templates — so nothing ever goes silent."""
        async def _emit_all(txt):
            if on_delta and txt:
                await on_delta(txt)

        p = self.picked()
        if p is not None:                                # operator-selected provider first
            r = await p.chat_stream(prompt, system=system, on_delta=on_delta, timeout=timeout)
            if r:
                return r, f"provider:{self.provider_name}"
        llm = self.local_llm
        local_ok = bool(llm and (llm.available or await llm.probe()))        # v10.3: it may have been started in the meantime
        if self.force_local and local_ok:
            r = await llm.chat_stream(prompt, system=system, on_delta=on_delta, timeout=timeout)
            if r:
                return r, "local-llm"
        if self.mode == "llm":
            r = await self._claude_stream(prompt, system, timeout, on_delta=on_delta)
            if not r.startswith("[brain"):
                return r, "claude"
        if local_ok:
            r = await llm.chat_stream(prompt, system=system, on_delta=on_delta, timeout=timeout)
            if r:
                return r, "local-llm"
        if self.local:
            r = self.local.for_agent(agent, prompt)
            why = getattr(p, "last_error", None)
            if isinstance(why, str) and why:                # no AI is left: the reason helps more than a fixed phrase
                r = f"{why} Start Ollama or sign in to Claude, and that one answers meanwhile."
            await _emit_all(r)
            return r, "template"
        return "[brain offline]", "offline"
