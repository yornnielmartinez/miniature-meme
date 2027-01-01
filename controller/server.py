#!/usr/bin/env python3
"""Authenticated-by-proxy browser controller bridge for QEMU QMP."""
import asyncio
import json
import os
import websockets

QMP_HOST = os.getenv("QMP_HOST", "127.0.0.1")
QMP_PORT = int(os.getenv("QMP_PORT", "4444"))
WS_HOST = os.getenv("WS_HOST", "127.0.0.1")
WS_PORT = int(os.getenv("WS_PORT", "8766"))
ALLOWED = {"up","down","left","right","w","a","s","d","space","enter",
           "esc","shift","ctrl","e","q","f","tab","1","2","3","4"}

class QMP:
    def __init__(self):
        self.reader = self.writer = None
        self.lock = asyncio.Lock()

    async def connect(self):
        self.reader, self.writer = await asyncio.open_connection(QMP_HOST, QMP_PORT)
        greeting = await self.reader.readline()
        if not greeting:
            raise ConnectionError("Missing QMP greeting")
        self.writer.write((json.dumps({"execute":"qmp_capabilities"})+"\r\n").encode())
        await self.writer.drain()
        while True:
            line = await self.reader.readline()
            if not line:
                raise ConnectionError("QMP closed during negotiation")
            obj = json.loads(line)
            if "error" in obj:
                raise RuntimeError(obj["error"])
            if "return" in obj:
                break

    async def key(self, key, down):
        async with self.lock:
            if not self.writer or self.writer.is_closing():
                await self.connect()
            command = {"execute":"input-send-event","arguments":{"events":[{
                "type":"key","data":{"down":bool(down),
                "key":{"type":"qcode","data":key}}}]}}
            self.writer.write((json.dumps(command)+"\r\n").encode())
            await self.writer.drain()
            while True:
                line = await self.reader.readline()
                if not line:
                    self.writer = None
                    raise ConnectionError("QMP disconnected")
                obj = json.loads(line)
                if "error" in obj:
                    raise RuntimeError(obj["error"])
                if "return" in obj:
                    break

qmp = QMP()

async def handler(ws):
    pressed = set()
    try:
        async for raw in ws:
            try:
                data = json.loads(raw)
                requested = set(data.get("keys", []))
                if len(requested) > 12 or not requested.issubset(ALLOWED):
                    continue
                for key in pressed - requested:
                    await qmp.key(key, False)
                for key in requested - pressed:
                    await qmp.key(key, True)
                pressed = requested
                await ws.send(json.dumps({"ok":True,"pressed":sorted(pressed)}))
            except (ValueError, TypeError, AttributeError):
                continue
    finally:
        for key in pressed:
            try:
                await qmp.key(key, False)
            except Exception:
                pass

async def main():
    await qmp.connect()
    async with websockets.serve(handler, WS_HOST, WS_PORT, max_size=2048,
                                ping_interval=20, ping_timeout=20):
        print(f"Controller bridge listening on {WS_HOST}:{WS_PORT}", flush=True)
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
