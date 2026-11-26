"""WebSocket listener for wss://auctionhouse.tk.gg/api/live.

* One connection per process (the sync service owns the single instance).
* Sends ``{"type":"sub","key":...}`` after connecting and whenever the market changes.
* Heartbeat: sends ``ping`` every N seconds and expects ``pong``; a missing pong forces a reconnect.
* Reconnects with exponential backoff + jitter, capped at 60 s.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from typing import Any

import websockets
from websockets.exceptions import ConnectionClosed

log = logging.getLogger(__name__)

MessageHandler = Callable[[dict[str, Any]], Awaitable[None]]
StateHandler = Callable[[str, str | None], Awaitable[None]]


class LiveListener:
    def __init__(
        self,
        url: str,
        on_message: MessageHandler,
        on_state: StateHandler,
        heartbeat_seconds: float = 30,
        pong_timeout_seconds: float = 15,
        max_backoff: float = 60,
        connect: Callable[..., Any] | None = None,
    ) -> None:
        self.url = url
        self.on_message = on_message
        self.on_state = on_state
        self.heartbeat_seconds = heartbeat_seconds
        self.pong_timeout_seconds = pong_timeout_seconds
        self.max_backoff = max_backoff
        self._connect = connect or websockets.connect
        self._ws: Any = None
        self._stop = asyncio.Event()
        self._sub_key: str | None = None
        self._last_pong: float = 0.0
        self.reconnects = 0
        self.connected = False

    async def subscribe(self, key: str | None) -> None:
        self._sub_key = key
        if self._ws is not None and key:
            try:
                await self._ws.send(json.dumps({"type": "sub", "key": key}))
            except ConnectionClosed:
                pass

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                await self.on_state("connecting", None)
                async with self._connect(self.url, ping_interval=None, open_timeout=20, close_timeout=5, max_size=2**20) as ws:
                    self._ws = ws
                    self.connected = True
                    backoff = 1.0
                    await self.on_state("connected", None)
                    if self._sub_key:
                        await ws.send(json.dumps({"type": "sub", "key": self._sub_key}))
                    await self._session(ws)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - any failure leads to a controlled reconnect
                log.warning("live websocket error: %s", exc)
                await self.on_state("error", str(exc))
            finally:
                self._ws = None
                if self.connected:
                    self.connected = False
                await self.on_state("disconnected", None)
            if self._stop.is_set():
                break
            self.reconnects += 1
            delay = min(self.max_backoff, backoff) * (0.8 + random.random() * 0.4)
            backoff = min(self.max_backoff, backoff * 2)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    async def _session(self, ws: Any) -> None:
        loop = asyncio.get_running_loop()
        self._last_pong = loop.time()
        heartbeat = asyncio.create_task(self._heartbeat(ws))
        stopper = asyncio.create_task(self._stop.wait())
        try:
            while True:
                recv = asyncio.create_task(ws.recv())
                done, _ = await asyncio.wait({recv, heartbeat, stopper}, return_when=asyncio.FIRST_COMPLETED)
                if stopper in done:
                    recv.cancel()
                    await ws.close()
                    return
                if heartbeat in done:
                    recv.cancel()
                    exc = heartbeat.exception()
                    raise exc or ConnectionError("heartbeat stopped")
                raw = recv.result()
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", "replace")
                if raw == "pong":
                    self._last_pong = loop.time()
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    log.debug("ignoring non-JSON live message: %r", raw[:80])
                    continue
                if isinstance(msg, dict):
                    self._last_pong = loop.time()  # any traffic proves liveness
                    await self.on_message(msg)
        finally:
            heartbeat.cancel()
            stopper.cancel()

    async def _heartbeat(self, ws: Any) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(self.heartbeat_seconds)
            await ws.send("ping")
            sent = loop.time()
            await asyncio.sleep(self.pong_timeout_seconds)
            if self._last_pong < sent:
                raise TimeoutError("no pong received – reconnecting")
