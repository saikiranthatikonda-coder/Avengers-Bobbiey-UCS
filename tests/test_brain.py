"""Brain provider-chain regression tests (stdlib unittest, no credentials).

Run:  .venv\\Scripts\\python.exe -m unittest discover -s tests -v
Live Claude CLI check (spends a real call):  set UCS_LIVE_AI=1 first.
"""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import brain  # noqa: E402
from brain import Brain, resolve_claude_bin, BRAIN_CWD  # noqa: E402
from local_brain import LocalBrain  # noqa: E402


class ResolveClaudeBin(unittest.TestCase):
    def test_path_hit_is_kept(self):
        with mock.patch.object(brain.shutil, "which", return_value="/x/claude"):
            self.assertEqual(resolve_claude_bin("claude"), "claude")

    def test_native_install_location_is_found_off_path(self):
        with tempfile.TemporaryDirectory() as home:
            exe = Path(home) / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
            exe.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": ""}), mock.patch.object(brain.Path, "home", return_value=Path(home)):
                self.assertEqual(resolve_claude_bin("claude").lower(), str(exe).lower())

    def test_unknown_custom_name_is_left_alone(self):
        with mock.patch.object(brain.shutil, "which", return_value=None):
            self.assertEqual(resolve_claude_bin("my-llm"), "my-llm")

    def test_brain_cwd_is_outside_repo(self):
        self.assertNotIn(str(ROOT).lower(), str(BRAIN_CWD.resolve()).lower())


class FallbackChain(unittest.TestCase):
    def test_missing_cli_falls_back_to_templates(self):
        b = Brain(claude_bin="definitely-not-a-real-claude-bin",
                  local_brain=LocalBrain(), local_llm=None)
        self.assertEqual(asyncio.run(b.probe()), "local")
        reply = asyncio.run(b.think("status?", agent="jarvis"))
        self.assertTrue(reply and not reply.startswith("[brain"))

    def test_no_providers_is_offline(self):
        b = Brain(claude_bin="definitely-not-a-real-claude-bin")
        self.assertEqual(asyncio.run(b.probe()), "offline")


class Routing(unittest.TestCase):
    """Claude first whenever reachable; local only for insights / failover."""

    def _brain(self, mode, claude_reply="from-claude"):
        local = mock.Mock(available=True, last_latency_ms=500)   # "proven fast"
        local.chat = mock.AsyncMock(return_value="from-local")
        b = Brain(claude_bin="claude", local_brain=LocalBrain(), local_llm=local)
        b.mode = mode
        b._llm_call = mock.AsyncMock(return_value=claude_reply)
        return b, local

    def test_fast_local_does_not_preempt_claude(self):
        b, local = self._brain("llm")
        self.assertEqual(asyncio.run(b.think("hi", fast=True)), "from-claude")
        local.chat.assert_not_called()

    def test_local_takes_over_when_claude_fails(self):
        b, _ = self._brain("llm", claude_reply="[brain timeout]")
        self.assertEqual(asyncio.run(b.think("hi", fast=True)), "from-local")

    def test_fast_path_still_used_without_claude(self):
        b, _ = self._brain("local-llm")
        self.assertEqual(asyncio.run(b.think("hi", fast=True)), "from-local")

    def test_operator_forced_local_is_respected(self):
        b, _ = self._brain("llm")
        b.force_local = True
        self.assertEqual(asyncio.run(b.think("hi")), "from-local")


class CliArgs(unittest.TestCase):
    """The CLI gets no tools (text and pictures), runs outside the repo, and never sees the question on its command line."""

    def _capture(self, call):
        seen = {}

        async def fake_exec(*args, **opts):
            seen["args"], seen["cwd"] = list(args), opts.get("cwd")
            raise FileNotFoundError

        with mock.patch.object(brain.asyncio, "create_subprocess_exec", fake_exec):
            seen["reply"] = asyncio.run(call(Brain(claude_bin="claude")))
        return seen

    def test_text_call_disables_tools(self):
        s = self._capture(lambda b: b._llm_call("hi", None, 5))
        self.assertEqual(s["args"][s["args"].index("--tools") + 1], "")
        self.assertNotIn("--dangerously-skip-permissions", s["args"])
        self.assertEqual(s["cwd"], str(BRAIN_CWD))
        self.assertEqual(s["reply"], "[brain offline: claude CLI not found]")

    def test_picture_call_has_no_tools_either(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "frame.jpg"
            p.write_bytes(b"\xff\xd8" + b"0" * 900)
            s = self._capture(lambda b: b.see(str(p), "what is this?"))
        self.assertEqual(s["args"][s["args"].index("--tools") + 1], "")
        self.assertFalse([a for a in s["args"] if "Read" in a or "frame" in a])

    def test_the_question_is_not_on_the_command_line(self):
        s = self._capture(lambda b: b._llm_call("where did I park", "be brief", 5))
        self.assertFalse([a for a in s["args"] if "park" in a])
        self.assertEqual(s["args"][s["args"].index("--input-format") + 1], "stream-json")
        self.assertEqual(s["args"][s["args"].index("--system-prompt") + 1], "be brief")

    def test_only_options_this_cli_knows(self):
        b = Brain(claude_bin="claude")
        self.assertNotIn("--no-session-persistence", b._cli_args("s", effort="low"))
        self.assertNotIn("--effort", b._cli_args("s", effort="low"))
        b.flags = frozenset({"--no-session-persistence", "--effort"})
        self.assertIn("--no-session-persistence", b._cli_args("s"))
        self.assertEqual(b._cli_args("s", effort="low")[-4:], ["--effort", "low", "--system-prompt", "s"])


class AgentTelemetryContext(unittest.TestCase):
    def test_real_metrics_are_injected(self):
        from agents import Avenger
        sysmon = mock.Mock(latest={"cpu": 12.3, "mem": 45.0, "disk": 60.0,
                                   "net_up": 1.5, "net_down": 2.5})
        a = Avenger(name="stark", codename="STARK", role="r", color="#fff",
                    hub=None, brain=None, local_brain=mock.Mock(sysmon=sysmon))
        line = a._live_telemetry()
        self.assertIn("CPU 12%", line)
        self.assertIn("memory 45%", line)

    def test_no_sample_means_no_numbers(self):
        from agents import Avenger
        a = Avenger(name="stark", codename="STARK", role="r", color="#fff",
                    hub=None, brain=None, local_brain=mock.Mock(sysmon=mock.Mock(latest={})))
        self.assertEqual(a._live_telemetry(), "")


@unittest.skipUnless(os.getenv("UCS_LIVE_AI") == "1", "set UCS_LIVE_AI=1 for the live CLI test")
class LiveClaude(unittest.TestCase):
    def test_live_reply_without_dev_context(self):
        b = Brain()
        self.assertEqual(asyncio.run(b.probe()), "llm", "Claude CLI not reachable")
        reply = asyncio.run(b.think(
            "One line: is any CLAUDE.md project instruction file loaded in your "
            "context? Start your answer with YES or NO.", timeout=90))
        self.assertFalse(reply.startswith("["), reply)
        self.assertTrue(reply.strip().upper().startswith("NO"), reply)


if __name__ == "__main__":
    unittest.main()
