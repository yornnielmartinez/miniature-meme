#!/usr/bin/env python3
"""Windows 7 guest agent: allow-listed game discovery, window capture and input."""
import argparse
import asyncio
import ctypes
import ctypes.wintypes
import json
import os
import subprocess
import sys

import psutil
import websockets

user32 = ctypes.windll.user32 if sys.platform == "win32" else None
KEYEVENTF_KEYUP = 0x0002
MOUSE_FLAGS = {
    "left": (0x0002, 0x0004),
    "right": (0x0008, 0x0010),
    "middle": (0x0020, 0x0040),
}
VK = {"BACKSPACE": 0x08, "TAB": 0x09, "ENTER": 0x0D, "SHIFT": 0x10,
      "CTRL": 0x11, "ALT": 0x12, "ESC": 0x1B, "SPACE": 0x20,
      "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28}
for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    VK[char] = ord(char)


def window_rect(title):
    found = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if title.lower() in buf.value.lower():
                    rect = ctypes.wintypes.RECT()
                    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        found.append((hwnd, rect.left, rect.top, rect.right, rect.bottom))
                        return False
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return found[0] if found else None


def running_processes():
    names = set()
    for proc in psutil.process_iter():
        try:
            name = proc.name()
            if name:
                names.add(name.lower())
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return names


def game_is_running(game, processes):
    wanted = (game.get("process_name") or "").lower()
    if wanted and wanted in processes:
        return True
    title = game.get("window_title") or ""
    return bool(title and window_rect(title))


def send_key(name, down):
    code = VK.get(str(name).upper())
    if code:
        user32.keybd_event(code, 0, 0 if down else KEYEVENTF_KEYUP, 0)


def send_button(name, down):
    pair = MOUSE_FLAGS.get(name)
    if pair:
        user32.mouse_event(pair[0] if down else pair[1], 0, 0, 0, 0)


async def main_async(args):
    with open(args.library, "r", encoding="utf-8") as source:
        library = json.load(source)
    games = library.get("games", [])
    if not games:
        raise SystemExit("games.json has no configured games.")

    async with websockets.connect(args.server + "?token=" + args.token,
                                  max_size=4 * 1024 * 1024,
                                  ping_interval=20, ping_timeout=20) as ws:
        await ws.send(json.dumps({"type": "status", "value": "guest-connected"}))
        capture_proc = None
        capture_task = None
        pressed_keys = set()
        pressed_buttons = set()
        active_hwnd = None

        async def send_library():
            processes = running_processes()
            items = []
            for game in games:
                items.append({
                    "id": game["id"],
                    "name": game.get("name", game["id"]),
                    "running": game_is_running(game, processes),
                })
            await ws.send(json.dumps({"type": "games", "items": items}))

        async def stop_capture():
            nonlocal capture_proc, capture_task
            if capture_task:
                capture_task.cancel()
                capture_task = None
            if capture_proc and capture_proc.poll() is None:
                capture_proc.terminate()
            capture_proc = None

        async def stream_frames(proc):
            buffer = bytearray()
            loop = asyncio.get_running_loop()
            while proc.poll() is None:
                chunk = await loop.run_in_executor(None, proc.stdout.read, 65536)
                if not chunk:
                    await asyncio.sleep(0.01)
                    continue
                buffer.extend(chunk)
                while True:
                    start = buffer.find(b"\xff\xd8")
                    end = buffer.find(b"\xff\xd9", start + 2) if start >= 0 else -1
                    if start < 0:
                        if len(buffer) > 1:
                            del buffer[:-1]
                        break
                    if end < 0:
                        if start:
                            del buffer[:start]
                        break
                    frame = bytes(buffer[start:end + 2])
                    del buffer[:end + 2]
                    await ws.send(frame)

        async def launch_game(game_id):
            nonlocal capture_proc, capture_task, active_hwnd
            game = next((item for item in games if item.get("id") == game_id), None)
            if not game:
                await ws.send(json.dumps({"type": "status", "value": "game-not-allowed"}))
                return
            title = game.get("window_title", "")
            rect = window_rect(title) if title else None
            if not rect and game.get("executable"):
                exe = game["executable"]
                if not os.path.isfile(exe):
                    await ws.send(json.dumps({"type": "status", "value": "game-executable-not-found"}))
                    return
                subprocess.Popen([exe], cwd=game.get("working_directory") or None)
                for _ in range(45):
                    await asyncio.sleep(1)
                    rect = window_rect(title) if title else None
                    if rect:
                        break
            if not rect:
                await ws.send(json.dumps({"type": "status", "value": "game-window-not-found"}))
                return
            await stop_capture()
            active_hwnd, left, top, right, bottom = rect
            width, height = max(1, right - left), max(1, bottom - top)
            command = [
                args.ffmpeg, "-hide_banner", "-loglevel", "error",
                "-f", "gdigrab", "-framerate", str(args.fps),
                "-offset_x", str(max(0, left)), "-offset_y", str(max(0, top)),
                "-video_size", "{}x{}".format(width, height), "-i", "desktop",
                "-vf", "scale={}:-2".format(args.width),
                "-q:v", str(args.jpeg_quality), "-f", "image2pipe",
                "-vcodec", "mjpeg", "pipe:1",
            ]
            capture_proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            capture_task = asyncio.ensure_future(stream_frames(capture_proc))
            await ws.send(json.dumps({"type": "game", "name": game.get("name", game_id)}))

        async def controls():
            nonlocal pressed_keys, pressed_buttons, active_hwnd
            async for raw in ws:
                if not isinstance(raw, str):
                    continue
                try:
                    data = json.loads(raw)
                except ValueError:
                    continue
                if data.get("type") == "scan":
                    await send_library()
                    continue
                if data.get("type") == "launch":
                    await launch_game(str(data.get("game_id", "")))
                    continue
                if data.get("type") != "control":
                    continue
                next_keys = set(data.get("keys", [])) & set(VK.keys())
                for key in pressed_keys - next_keys:
                    send_key(key, False)
                for key in next_keys - pressed_keys:
                    send_key(key, True)
                pressed_keys = next_keys

                mouse = data.get("mouse", {})
                if isinstance(mouse, dict):
                    if active_hwnd:
                        rect = window_rect_for_hwnd(active_hwnd)
                        if rect:
                            left, top, right, bottom = rect
                            x = max(0.0, min(1.0, float(mouse.get("x", 0.5))))
                            y = max(0.0, min(1.0, float(mouse.get("y", 0.5))))
                            user32.SetForegroundWindow(active_hwnd)
                            user32.SetCursorPos(int(left + x * max(1, right-left)), int(top + y * max(1, bottom-top)))
                    next_buttons = set(mouse.get("buttons", [])) & set(MOUSE_FLAGS)
                    for button in pressed_buttons - next_buttons:
                        send_button(button, False)
                    for button in next_buttons - pressed_buttons:
                        send_button(button, True)
                    pressed_buttons = next_buttons

        async def periodic_scan():
            while True:
                await send_library()
                await asyncio.sleep(5)

        try:
            await asyncio.gather(controls(), periodic_scan())
        finally:
            await stop_capture()
            for key in pressed_keys:
                send_key(key, False)
            for button in pressed_buttons:
                send_button(button, False)


def window_rect_for_hwnd(hwnd):
    rect = ctypes.wintypes.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return rect.left, rect.top, rect.right, rect.bottom
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", required=True, help="wss://host/stream/guest")
    parser.add_argument("--token", required=True)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--library", default=os.path.join(os.path.dirname(__file__), "games.json"))
    parser.add_argument("--fps", type=int, default=20)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--jpeg-quality", type=int, default=8)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("Run this agent inside the Windows 7 guest.")
    if not os.path.isfile(args.ffmpeg):
        raise SystemExit("FFmpeg executable not found.")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
