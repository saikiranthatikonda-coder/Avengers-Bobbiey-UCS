"""OpenRouter: many AI models behind one key, some of them free (v11.0.1).

Why it has its own client: an account without credit gets 50 free questions a day for ALL free models together. BUCS's own background work
(insights, self-healing, scouting) used them up within hours, and afterwards every model looked broken, because the reason was thrown away.

  * a free model answers what somebody asked. BUCS's own work goes to the other brains (brain.OWN_WORK)
  * when the day is used up BUCS knows until when, asks no more, and says so in plain words; the other brains answer meanwhile
  * most of these models think before they write, and the thinking counts as answer: they get room for it, and think briefly where they can
  * a free model that is overloaded is replaced by another free one for that question (openrouter/free), never by a paid one

Facts about a model (does it think, can that be switched off) come from OpenRouter's public list. Reading it needs no key and sends nothing about you.
"""

import asyncio
import hashlib
import time

import httpx

from llm_local import LocalLLM, Refused

BASE = "https://openrouter.ai/api/v1"
FREE = "openrouter/free"                 # OpenRouter's own choice among the free models of the moment
ROOM = 2500                              # tokens for the thinking, on top of the answer
KEEP_S = 6 * 3600
_list: dict = {"t": 0.0, "models": {}, "task": None}
_used_up: dict[str, float] = {}          # account (a hash of its key) → when its free questions come back


def is_free(model: str) -> bool:
    return (model or "").endswith(":free") or model == FREE


def ours(base_url: str) -> bool:
    return httpx.URL(base_url or "http://-").host == "openrouter.ai"


async def _read() -> None:
    async with httpx.AsyncClient(timeout=12) as h:
        d = (await h.get(BASE + "/models", headers={"User-Agent": "Mozilla/5.0"})).json()["data"]
    _list.update(t=time.time(), models={m["id"]: m for m in d if isinstance(m, dict) and m.get("id")})


async def models(wait: float = 13.0) -> dict:
    """OpenRouter's public list, read again after six hours. Whoever does not get it in time goes on with the old one, or with none."""
    if not _list["models"] or time.time() - _list["t"] > KEEP_S:
        t = _list["task"]
        if t is None or t.done() or t.get_loop() is not asyncio.get_running_loop():
            t = _list["task"] = asyncio.ensure_future(_read())
            t.add_done_callback(lambda t: t.cancelled() or t.exception())
        await asyncio.wait({t}, timeout=wait)
    return _list["models"]


def thinking(info: dict | None) -> tuple[dict | None, bool]:
    """(what to ask for, does it think) for one entry of the list."""
    r = (info or {}).get("reasoning")
    if not isinstance(r, dict) or r.get("default_enabled") is False and not r.get("mandatory"):
        return None, False                                      # it does not think unless asked to
    can = r.get("supported_efforts") or []
    for brief in ("low", "minimal"):
        if brief in can:
            return {"effort": brief}, True
    if r.get("mandatory"):
        return None, True                                       # it always thinks: only room helps
    return ({"effort": "none"} if "none" in can else {"enabled": False}), True


class OpenRouter(LocalLLM):
    name = "OpenRouter"

    @property
    def limited(self) -> bool:
        return is_free(self.model)

    @property
    def _account(self) -> str:
        return hashlib.sha256((self.api_key or "").encode()).hexdigest()[:16]

    @property
    def rests_until(self) -> float:
        day = _used_up.get(self._account, 0.0) if self.limited else 0.0
        return max(day, self._rests)

    def wake(self) -> None:
        """Somebody pressed TEST or chose a model: ask again, whatever was said before."""
        self._rests = 0.0
        _used_up.pop(self._account, None)

    async def _body(self, messages: list, max_tokens: int, stream: bool, plain: bool = False) -> dict:
        b = await super()._body(messages, max_tokens, stream)
        info = (await models(3.0)).get(self.model)
        ask, thinks = thinking(info)
        if thinks or info is None or self.model == FREE:        # unknown: room costs nothing unless it is used
            most = ((info or {}).get("top_provider") or {}).get("max_completion_tokens")
            b["max_tokens"] = min(max_tokens + ROOM, most or 10 ** 9)
        if plain:
            return b
        if ask:
            b["reasoning"] = ask
        if self.limited and self.model != FREE:
            b["models"] = [self.model, FREE]
        return b

    def _why(self, code: int, said: str, head, meta: dict) -> Refused:
        if code == 429 and ("free-models-per-day" in said or meta.get("limit_source") == "openrouter_free_tier_daily"):
            now = time.time()
            try:
                at = float(head.get("x-ratelimit-reset") or (meta.get("headers") or {}).get("X-RateLimit-Reset")) / 1000
            except (TypeError, ValueError):
                at = 0.0
            if not now < at < now + 26 * 3600:
                at = (now // 86400 + 1) * 86400                 # their day ends at midnight UTC
            _used_up[self._account] = at
            return Refused(f"Today's free questions of your OpenRouter account are used up, for all its free models. They come back at {clock(at)}.", at)
        if code == 402:
            return Refused("This model costs money and your OpenRouter account has no credit. Choose one under FREE IN THE CLOUD in MODEL LIBRARY.")
        if code == 404:
            return Refused("OpenRouter has nobody who runs this model for you right now. Choose another one, or look at openrouter.ai/settings/privacy: "
                           "strict settings there exclude most free models.")
        return super()._why(code, said, head, meta)

    async def left(self) -> dict | None:
        """How many free questions this account has left today, from OpenRouter itself. Asking this costs none of them."""
        if not self.api_key:
            return None
        try:
            async with httpx.AsyncClient(timeout=8, trust_env=False) as h:
                r = await h.get(BASE + "/key", headers=self._headers())
            d = (r.json().get("data") or {}).get("free_model_daily_requests") if r.status_code == 200 else None
            return {k: int(d[k]) for k in ("used", "limit", "remaining")} if d else None
        except Exception:
            return None


def clock(at: float) -> str:
    t, now = time.localtime(at), time.localtime()
    return time.strftime("%H:%M", t) + ("" if t[:3] == now[:3] else time.strftime(" on %d ", t).replace(" 0", " ") + time.strftime("%B", t))
