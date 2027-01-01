#!/usr/bin/env python3
"""Windows 7 guest agent: window capture + keyboard/mouse input."""
import argparse
import asyncio
import ctypes
import json
import os
import subprocess
import sys
import time

import psutil
import websockets

user32 = ctypes.windll.user32
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040

VK = {
    "BACKSPACE": 0x08, "TAB": 0x09, "ENTER": 0x0D, "SHIFT": 0x10,
    "CTRL": 0x11, "ALT": 0x12, "PAUSE": 0x13, "CAPSLOCK": 0x14,
    "ESC": 0x1B, "SPACE": 0x20, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "END": 0x23, "HOME": 0x24, "LEFT": 0x25, "UP": 0x26,
    "RIGHT": 0x27, "DOWN": 0x28, "INSERT": 0x2D, "DELETE": 0x2E,
}
for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    VK[c] = ord(c)
for c in "0123456789":
    VK[c] = ord(c)


def window_rect(title):
    found = []
    enum_cb = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if title.lower() in buf.value.lower() and user32.IsWindowVisible(hwnd):
                rect = ctypes.wintypes.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    found.append((hwnd, rect.left, rect.top, rect.right, rect.bottom))
                    return False
        return True

    user32.EnumWindows(enum_cb(visit), 0)
    return found[0] if found else None


def key_event(name, down):
    code = VK.get(str(name).upper())
    if code:
        user32.keybd_event(code, 0, 0 if down else KEYEVENTF_KEYUP, 0)


def mouse_button(name, down):
    flags = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }
    pair = flags.get(name)
    if pair:
        user32.mouse_event(pair[0] if down else pair[1], 0, 0, 0, 0)


def active_games():
    result = []
    for proc in psutil.process_iter():
        try:
            name = proc.name()
            if name and name.lower().endswith((".exe",)):
                result.append(name)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return sorted(set(result), key=str.lower)[:100]


async def run(args):
    if sys.platform != "win32":
        raise SystemExit("The guest agent must run inside Windows.")
    if not os.path.isfile(args.ffmpeg):
        raise SystemExit("FFmpeg executable not found.")
    with open(args.library, "r", encoding="utf-8") as f:
        library = json.load(f)
    game = next((g for g in library.get("games", []) if g.get("id") == args.game_id), None)
    if not game:
        raise SystemExit("Game id is not present in the local allow-list.")

    title = game["window_title"]
    rect = window_rect(title)
    if not rect:
        if args.launch and game.get("executable"):
            subprocess.Popen([game["executable"]], cwd=game.get("working_directory") or None)
            for _ in range(45):
                await asyncio.sleep(1)
                rect = window_rect(title)
                if rect:
                    break
        if not rect:
            raise SystemExit("The configured game window was not found.")

    _, left, top, right, bottom = rect
    width, height = max(1, right-left), max(1, bottom-top)
    command = [
        args.ffmpeg, "-hide_banner", "-loglevel", "error",
        "-f", "gdigrab", "-framerate", str(args.fps),
        "-offset_x", str(max(0, left)), "-offset_y", str(max(0, top)),
        "-video_size", f"{width}x{height}", "-i", "desktop",
        "-vf", f"crop={width}:{height}:{max(0,left)}:{max(0,top)},scale={args.width}:-2",
        "-q:v", str(args.jpeg_quality), "-f", "image2pipe",
        "-vcodec", "mjpeg", "pipe:1"
    ]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    async with websockets.connect(args.server + "?token=" + args.token, max_size=4*1024*1024, ping_interval=20) as ws:
        async def frames():
            buffer = bytearray()
            while proc.poll() is None:
                chunk = await asyncio.get_running_loop().run_in_executor(None, proc.stdout.read, 65536)
                if not chunk:
                    await asyncio.sleep(0.005)
                    continue
                buffer.extend(chunk)
                while True:
                    start = buffer.find(b"\xff\xd8")
                    end = buffer.find(b"\xff\xd9", start + 2) if start >= 0 else -1
                    if start < 0:
                        if len(buffer) > 2:
                            del buffer[:-1]
                        break
                    if end < 0:
                        if start:
                            del buffer[:start]
                        break
                    frame = bytes(buffer[start:end+2])
                    del buffer[:end+2]
                    await ws.send(frame)

        async def controls():
            pressed = set()
            buttons = set()
            try:
                async for raw in ws:
                    if not isinstance(raw, str):
                        continue
                    data = json.loads(raw)
                    if data.get("type") == "control":
                        keys = set(data.get("keys", []))
                        for k in pressed - keys:
                            key_event(k, False)
                        for k in keys - pressed:
                            key_event(k, True)
                        pressed = keys
                        m = data.get("mouse", {})
                        if isinstance(m, dict):
                            x = max(0.0, min(1.0, float(m.get("x", 0.5))))
                            y = max(0.0, min(1.0, float(m.get("y", 0.5))))
                            current = window_rect(title)
                            if current:
                                _, l, t, r, b = current
                                user32.SetCursorPos(int(l + x * max(1, r-l)), int(t + y * max(1, b-t)))
                            next_buttons = set(m.get("buttons", [])) & {"left", "right", "middle"}
                            for bname in buttons - next_buttons:
                                mouse_button(bname, False)
                            for bname in next_buttons - buttons:
                                mouse_button(bname, True)
                            buttons = next_buttons
            finally:
                for k in pressed:
                    key_event(k, False)
                for bname in buttons:
                    mouse_button(bname, False)

        try:
            await asyncio.gather(frames(), controls())
        finally:
            proc.terminate()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True, help="wss://host/stream/guest")
    p.add_argument("--token", required=True)
    p.add_argument("--ffmpeg", required=True)
    p.add_argument("--library", default=os.path.join(os.path.dirname(__file__), "games.json"))
    p.add_argument("--game-id", required=True)
    p.add_argument("--launch", action="store_true")
    p.add_argument("--fps", type=int, default=20)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--jpeg-quality", type=int, default=8)
    args = p.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
