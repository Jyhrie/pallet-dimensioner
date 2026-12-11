"""WebSocket fan-out. ROS callbacks (any thread) publish; every connected browser receives.
A slow browser loses its oldest messages instead of slowing everyone down."""

import asyncio

from starlette.websockets import WebSocket, WebSocketDisconnect


class Channel:

    def __init__(self, queue_size=4):
        self.loop = None                 # set once the web server runs
        self.queue_size = queue_size
        self.clients = set()

    def publish(self, data):
        """str -> text frame, bytes -> binary frame. Safe to call from any thread."""
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._fan_out, data)

    def _fan_out(self, data):
        for queue in self.clients:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(data)

    async def serve(self, ws: WebSocket, initial=()):
        await ws.accept()
        queue = asyncio.Queue(self.queue_size)
        self.clients.add(queue)
        try:
            for data in initial:
                await send(ws, data)
            while True:
                await send(ws, await queue.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            self.clients.discard(queue)


async def send(ws, data):
    if isinstance(data, bytes):
        await ws.send_bytes(data)
    else:
        await ws.send_text(data)
