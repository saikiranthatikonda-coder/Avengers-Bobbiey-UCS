"""Reads a request to its end before the answer goes out. main.py puts it around everything else."""
import asyncio


class HearsOut:
    """An answer that is ready before the request was read (a refusal at the gate) got lost now and then: Windows cuts a line that is
    closed with unread bytes in it, and the phone saw "no connection" instead of the reason. So the rest is read first: at most 1 MB and 2 s (v10.9)."""

    WAIT = 2.0

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        size = next((v for k, v in scope["headers"] if k == b"content-length"), b"0") if scope["type"] == "http" else b"0"
        if not size.isdigit() or not 0 < int(size) <= 1_048_576:
            return await self.app(scope, receive, send)
        read = False

        async def hear():
            nonlocal read
            m = await receive()
            read = read or m["type"] != "http.request" or not m.get("more_body")
            return m

        async def answer(m):
            if m["type"] == "http.response.start" and not read:
                async def rest():
                    while not read:
                        await hear()
                try:
                    await asyncio.wait_for(rest(), self.WAIT)
                except asyncio.TimeoutError:
                    pass
            await send(m)

        await self.app(scope, hear, answer)
