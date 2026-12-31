"""THE AI, FOUND BY ITSELF (v11.2). Until now BUCS looked for Claude and Ollama once, while it started: whoever installed or signed in later was told to
start BUCS again, and a Claude Code that was there but signed out counted as working. Now BUCS goes on looking while nobody answers, knows the
difference between "not here" and "signed out", and opens the sign-in with one press.

The sign-in itself happens in Claude's own window. BUCS never sees a password, an address or a token: of `claude auth status` it reads one word, signed in or not.
"""

from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

LOOK_S = 45


def found(brain) -> bool:
    return bool(getattr(brain, "cli_here", False))


async def look(state: dict) -> dict:
    """Look now. Tells the page when something changed."""
    b = state["brain"]
    before = (b.mode, getattr(b, "signed_out", False))
    await b.probe()
    now = (b.mode, getattr(b, "signed_out", False))
    if now != before:
        prov, hub = state.get("providers"), state.get("hub")
        if prov is not None:
            prov._apply()
        if hub is not None:
            await hub.broadcast({"type": "models-updated"})
            if b.mode in ("llm", "local-llm"):
                await hub.broadcast({"type": "log", "level": "info", "msg": ("Claude" if b.mode == "llm" else "A local model") + " is here: the agents answer with AI now"})
    return view(state)


def view(state: dict) -> dict:
    b = state.get("brain")
    mode = getattr(b, "mode", "offline")
    return {"ok": True, "mode": mode, "answers": mode in ("llm", "local-llm") or getattr(b, "provider", None) is not None,
            "claude": "ready" if mode == "llm" else "signed out" if getattr(b, "signed_out", False) else "found" if found(b) else "missing"}


async def watch(state: dict, every: float = LOOK_S) -> None:
    asked = time.time()
    while True:
        await asyncio.sleep(every)
        b = state.get("brain")
        if b is None:
            continue
        fails = getattr(getattr(b, "hotline", None), "fails", 0)
        if b.mode != "llm" or (isinstance(fails, int) and fails >= 2 and time.time() - asked > 300):       # nobody, a stand-in, or Claude has stopped answering
            asked = time.time()
            try:
                await look(state)
            except Exception:                                    # noqa: BLE001 - the next round tries again
                pass


def login_command(exe: str, system: str = sys.platform) -> list[str]:
    """What opens a window of its own in which Claude signs the operator in."""
    if system == "win32":
        return ["cmd.exe", "/k", exe, "auth", "login"]
    if system == "darwin":
        f = Path(tempfile.mkdtemp(prefix="bucs-sign-in-")) / "Sign in to Claude.command"
        f.write_text(f"#!/bin/sh\nrm -f \"$0\"\nPATH={shlex.quote(os.environ.get('PATH', ''))}\nexport PATH\n{shlex.quote(exe)} auth login\necho\necho 'You can close this window. BUCS finds Claude by itself.'\n", encoding="utf-8")
        f.chmod(0o700)
        return ["open", str(f)]
    import shutil
    term = next((t for t in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm") if shutil.which(t)), None)
    return [] if term is None else [term, "--", exe, "auth", "login"] if term == "gnome-terminal" else [term, "-e", shlex.join([exe, "auth", "login"])]


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]

    @r.post("/api/brain/look")
    async def bl_look(request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "Observer role: only the commander changes the AI."}, status_code=403)
        return await look(st)

    @r.post("/api/brain/claude-login")
    async def bl_login(request: Request):
        if not ctx["host_only"](request) or not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "Signing in is done by the commander, at the computer BUCS runs on."}, status_code=403)
        b = st["brain"]
        if not found(b):
            return {"ok": False, "error": "Claude Code is not on this computer yet."}
        cmd = login_command(b.claude_path())
        if not cmd or os.environ.get("BUCS_PROGRAMS") == "off":     # a test server opens no window
            return {"ok": False, "error": "Open a terminal and type: claude auth login"}
        subprocess.Popen(cmd, stdin=None if os.name == "nt" else subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        await ctx["audit"]("brain.sign-in", "Claude's own sign-in window opened")
        return {"ok": True, "say": "Sign in in the window that opened. BUCS notices it by itself."}

    return r


async def start(ctx) -> None:
    asyncio.create_task(watch(ctx["state"]))
