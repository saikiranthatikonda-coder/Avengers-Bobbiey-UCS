import asyncio
import time
from typing import Any


LASTING = ("news", "digest", "risk", "presence")       # sent every few minutes and shown until the next one


class Hub:
    """In-process pub/sub. Backend modules publish dicts; WS clients consume them."""

    def __init__(self) -> None:
        self.subscribers: list[asyncio.Queue] = []
        self.recent: list[dict] = []
        self.max_recent = 200
        self.latest: dict[str, dict] = {}                # the last headlines, digest and risk: a card must not wait for the next round

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self.subscribers.append(q)
        return q

    def catch_up(self, n: int = 30) -> list[dict]:
        """What a page that opens now has to know: the lasting ones, however long ago, then the last messages."""
        last = self.recent[-n:]
        return [m for m in self.latest.values() if not any(m is x for x in last)] + last

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self.subscribers:
            self.subscribers.remove(q)

    async def broadcast(self, msg: dict[str, Any]) -> None:
        msg.setdefault("ts", time.time())
        if msg.get("type") in LASTING:
            self.latest[msg["type"]] = msg
        self.recent.append(msg)
        if len(self.recent) > self.max_recent:
            self.recent = self.recent[-self.max_recent :]
        for q in list(self.subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                # v9.11: a slow or frozen tab drops its OLDEST queued message. It used to be
                # unsubscribed, which left its socket open but silent for good (LIVE LINK LOST)
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass
