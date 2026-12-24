"""Turns away requests that are too large, before anything reads them."""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .screenshot import MAX_PICTURE_BYTES, MAX_PICTURES

_MOST = 1_000_000
_MOST_PICTURES = MAX_PICTURES * MAX_PICTURE_BYTES * 4 // 3 + 10_000
"""Pictures travel as text, which makes them a third larger."""


class _TooLargeError(Exception):
    pass


class Door:
    """Also answers whether the server is alive, for a host that asks without a name."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        if scope["path"] == "/healthz":
            await _answer(send, 200, b'{"status":"ok"}')
            return
        most = _MOST_PICTURES if scope["path"] == "/api/screenshots" else _MOST
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or int(length) > most:
            await _answer(send, 413, b'{"detail":"This is too large"}')
            return
        read, started = 0, False

        async def counted() -> Message:
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > most:
                raise _TooLargeError
            return message

        async def noticed(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self._app(scope, counted, noticed)
        except _TooLargeError:
            if not started:
                await _answer(send, 413, b'{"detail":"This is too large"}')


async def _answer(send: Send, status: int, body: bytes) -> None:
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        (b"connection", b"close" if status == 413 else b"keep-alive"),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
