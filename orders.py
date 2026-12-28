"""ORDERS (v10.3) · a very small free model on this computer turns loosely spoken words into one of BUCS's own orders.

intents.py and acts.py understand an order at once and without a model. What they do not know ("could you get rid of that map thing", "camera ko
band karo") comes here: a model of about one gigabyte or less picks ONE order and ONE section out of fixed lists. It never acts and never writes a
command itself: the answer is turned into a plain sentence like "close the map", which goes the ordinary way with all its checks. "none" means
that it is a question or a task, and the agent answers it.

Which models are good enough was measured (tests/fixtures/order_sentences.json, .github/workflows/models.yml), not taken from a table.
"""

from __future__ import annotations

import json
import re
import time

import httpx

import nethttp

SECTIONS = {"calendar": "agenda, meetings", "camera": "webcam", "map": "world map, globe", "news": "headlines", "weather": "forecast", "threats": "security threats", "radar": "surroundings",
            "phone": "calls", "network": "internet, wifi", "system": "cpu, memory", "devices": "smart home", "agents": "the agent army", "mission swarm": "team missions", "travel": "trips",
            "disaster": "earthquakes, storms", "privacy": "privacy shield", "time machine": "history", "computer use": "screen control"}
SAY = {"open": "open {s}", "close": "close {s}", "full screen": "full screen {s}", "refresh": "refresh {s}", "camera on": "turn on the camera", "camera off": "turn off the camera", "scroll down": "scroll down",
       "scroll up": "scroll up", "next section": "next section", "go back": "go back", "mute": "mute", "volume up": "volume up", "volume down": "volume down", "stop": "stop", "none": ""}
ANY = "it"                                                    # the last thing that was opened
SCHEMA = {"type": "object", "properties": {"order": {"type": "string", "enum": list(SAY)}, "section": {"type": "string", "enum": [ANY, *SECTIONS]}}, "required": ["order", "section"]}
SYSTEM = ("You turn what a person says to a dashboard into one order. Answer in JSON only.\n"
          "order: open, close, full screen, refresh, camera on, camera off, scroll down, scroll up, next section, go back, mute, volume up, volume down, stop, none.\n"
          "section: " + "; ".join(f"{k} ({v})" for k, v in SECTIONS.items()) + f"; {ANY} (no section was named).\n"
          "Use none for every question, for small talk and for any task that is not one of these orders.\n"
          'get rid of that map → {"order":"close","section":"map"}\n'
          'can you pull up my meetings → {"order":"open","section":"calendar"}\n'
          'okay shut it → {"order":"close","section":"it"}\n'
          'what is on my calendar today → {"order":"none","section":"it"}\n'
          'camera band karo → {"order":"camera off","section":"it"}\n'
          'write an email to Ravi → {"order":"none","section":"it"}\n'
          'make it louder → {"order":"volume up","section":"it"}')
# Measured on 28 Dec 2026 on a computer with 4 processors and no graphics card: 40 spoken orders, 10 sentences that are none. Right orders, wrongly taken
# sentences, usual time. Not good enough: functiongemma 7 (7 wrongly taken), gemma3:270m 6 (10), granite4:350m 16 (10), llama3.2:1b 20 (4), gemma3:1b 23 (2),
# qwen3:0.6b 22 (0), qwen3.5:0.8b 28 (3). Too slow: qwen3.5:2b 35 in 7.4 s, granite4:micro-h 37 in 12 s, lfm3:1.7b 30 in 5.9 s.
MEASURED = {"qwen2.5:1.5b": (32, 1, 662), "granite4.2:3b": (34, 0, 1702), "llama3.2:3b": (32, 1, 1451), "qwen3:1.7b": (28, 0, 898)}
GOOD = list(MEASURED)                                         # the first one that is in memory is used
_QUESTION = re.compile(r"^\W*(?:what|why|who|whose|when|where|which|how|is|are|was|were|do|does|did|should|will|tell me|explain|write|draft|send|search|find|calculate|translate|remind)\b", re.I)


def worth_asking(text: str) -> bool:
    """Short, and no plain question or task: only then a second look is worth its time."""
    return 1 < len((text or "").split()) <= 14 and "?" not in text and not _QUESTION.match(text)


def sentence(d: dict) -> str | None:
    """The model's choice as a sentence BUCS knows. Anything outside the lists is nothing."""
    order, sec = d.get("order"), d.get("section")
    if order not in SAY or order == "none":
        return None
    if sec not in SECTIONS:
        sec = ANY
    if "{s}" in SAY[order] and sec == ANY and order == "open":
        return None                                           # "open something": the agent asks what
    return SAY[order].format(s=ANY if sec == ANY else f"the {sec}")


async def choose(base: str, model: str, text: str, timeout: float = 6.0, minutes: int = 30) -> tuple[dict, float]:
    """One question to the model → (its choice, milliseconds)."""
    t = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as c:
        body = {"model": model, "stream": False, "keep_alive": f"{minutes}m", "format": SCHEMA, "options": {"temperature": 0, "num_predict": 40, "num_ctx": 1024},
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text[:160]}]}
        if re.match(r"qwen3|lfm|deepseek|gemma4|granite4\.2", model):
            body["think"] = False
        r = await c.post(f"{base}/api/chat", json=body)
        r.raise_for_status()
        try:
            d = json.loads(r.json()["message"]["content"])
        except ValueError:
            d = {}
    return d if isinstance(d, dict) else {}, (time.perf_counter() - t) * 1000


async def understand(state: dict, text: str) -> str | None:
    """The order in BUCS's own words, or None. Only with a model that is in memory already: nobody waits ten seconds for "close it"."""
    llm = state.get("local_llm")
    if llm is None or not worth_asking(text):
        return None
    root = llm.base_url[:-3] if llm.base_url.endswith("/v1") else llm.base_url
    if not await nethttp.listening(root):
        return None
    loaded = {m["name"] for m in await llm.running()}
    model = next((m for m in GOOD if m in loaded), None)
    if model is None:
        return None
    try:
        d, ms = await choose(root, model, text)
    except (httpx.HTTPError, KeyError, ValueError):
        return None
    state["orders_last"] = {"model": model, "ms": round(ms), "order": d.get("order"), "t": time.time()}
    return sentence(d)
