#!/usr/bin/env python3
"""Minimal authenticated WebSocket relay for GameStream Center."""
import asyncio
import hmac
import json
import os
from urllib.parse import parse_qs, urlsplit

import websockets

HOST = os.getenv("GAMESTREAM_HOST", "0.0.0.0")
PORT = int(os.getenv("GAMESTREAM_PORT", "8767"))
TOKEN = os.getenv("GAMESTREAM_TOKEN", "")
MAX_FRAME = 4 * 1024 * 1024
guest = None
viewers = set()


def authorized(path):
    query = parse_qs(urlsplit(path).query)
    supplied = query.get("token", [""])[0]
    return bool(TOKEN) and hmac.compare_digest(supplied, TOKEN)


async def send_status(ws, status):
    try:
        await ws.send(json.dumps({"type": "status", "value": status}))
    except Exception:
        pass


async def handler(ws):
    global guest
    parts = urlsplit(ws.path)
    role = parts.path.strip("/")
    if role not in ("guest", "viewer") or not authorized(ws.path):
        await ws.close(code=4001, reason="Unauthorized or invalid endpoint")
        return

    if role == "guest":
        if guest is not None:
            await ws.close(code=4002, reason="Guest already connected")
            return
        guest = ws
        await send_status(ws, "guest-connected")
        for viewer in tuple(viewers):
            await send_status(viewer, "guest-connected")
        try:
            async for message in ws:
                if isinstance(message, bytes):
                    stale = []
                    for viewer in tuple(viewers):
                        try:
                            await viewer.send(message)
                        except Exception:
                            stale.append(viewer)
                    for viewer in stale:
                        viewers.discard(viewer)
                else:
                    for viewer in tuple(viewers):
                        try:
                            await viewer.send(message)
                        except Exception:
                            viewers.discard(viewer)
        finally:
            guest = None
            for viewer in tuple(viewers):
                await send_status(viewer, "guest-disconnected")
    else:
        viewers.add(ws)
        await send_status(ws, "viewer-connected" if guest else "waiting-for-guest")
        try:
            async for message in ws:
                if isinstance(message, str) and guest is not None:
                    # Only small JSON control messages are accepted from viewers.
                    if len(message) <= 4096:
                        await guest.send(message)
        finally:
            viewers.discard(ws)


async def main():
    if len(TOKEN) < 24:
        raise SystemExit("GAMESTREAM_TOKEN must be at least 24 characters.")
    async with websockets.serve(
        handler, HOST, PORT, max_size=MAX_FRAME,
        ping_interval=20, ping_timeout=20, compression=None
    ):
        print(f"GameStream relay listening on {HOST}:{PORT}", flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
