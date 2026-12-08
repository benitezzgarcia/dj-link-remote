from __future__ import annotations

import argparse
import ctypes
import itertools
import json
import mimetypes
import os
import queue
import secrets
import socket
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import uiautomation as auto
from PIL import ImageGrab, ImageStat


VERSION = "0.4.0"
DEFAULT_PORT = 8765


def resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def local_ip() -> str:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


class RekordboxError(RuntimeError):
    pass


class RekordboxController:
    def __init__(self) -> None:
        self._lock = threading.RLock()

    def _window(self):
        window = auto.WindowControl(searchDepth=1, Name="rekordbox")
        if not window.Exists(1):
            raise RekordboxError("Abre rekordbox en modo Performance.")
        return window

    @staticmethod
    def _rect_tuple(rect) -> tuple[int, int, int, int]:
        return rect.left, rect.top, rect.right, rect.bottom

    def _track_list(self, window):
        root = window.BoundingRectangle
        direct = auto.ControlFromPoint(
            int(root.left + root.width() * 0.52),
            int(root.top + root.height() * 0.80),
        )
        if direct:
            rect = direct.BoundingRectangle
            if rect.top > root.top + root.height() * 0.50 and rect.width() > root.width() * 0.70:
                return direct

        candidates = []
        for control, _ in auto.WalkControl(window, maxDepth=4):
            rect = control.BoundingRectangle
            if (
                control.ControlTypeName == "CustomControl"
                and rect.left > root.left + root.width() * 0.10
                and rect.width() > root.width() * 0.65
                and root.height() * 0.22 < rect.height() < root.height() * 0.38
                and rect.top > root.top + root.height() * 0.55
            ):
                candidates.append(control)
        if not candidates:
            raise RekordboxError("No encuentro la biblioteca. Déjala visible en rekordbox.")
        return min(candidates, key=lambda control: control.BoundingRectangle.width())

    def _selected_row(self, window) -> tuple[int, int]:
        track_list = self._track_list(window)
        rect = track_list.BoundingRectangle
        image = ImageGrab.grab(bbox=self._rect_tuple(rect))
        sample_left = int(image.width * 0.48)
        sample_right = int(image.width * 0.56)
        scores = []
        for y in range(image.height):
            crop = image.crop((sample_left, y, sample_right, y + 1))
            red, green, blue = ImageStat.Stat(crop).mean[:3]
            scores.append((blue - red) + 0.45 * (green - red))
        best = max(range(len(scores)), key=scores.__getitem__, default=-1)
        if best < 0 or scores[best] < 24:
            raise RekordboxError("Selecciona una pista en la biblioteca de rekordbox.")
        top = bottom = best
        while top > 0 and scores[top - 1] > 24:
            top -= 1
        while bottom + 1 < len(scores) and scores[bottom + 1] > 24:
            bottom += 1
        return rect.top + top, rect.top + bottom + 1

    @staticmethod
    def _activate(window) -> None:
        if ctypes.windll.user32.GetForegroundWindow() != window.NativeWindowHandle:
            window.SetActive()

    @staticmethod
    def _is_number(value: str) -> bool:
        try:
            float(value)
            return True
        except ValueError:
            return False

    def _read_deck(self, controls: list, side: int, root) -> dict:
        midpoint = root.left + root.width() / 2
        if side == 1:
            x_min = root.left + root.width() * 0.035
            x_max = midpoint - root.width() * 0.035
        else:
            x_min = midpoint + root.width() * 0.035
            x_max = root.right - root.width() * 0.02

        items = []
        for control in controls:
            rect = control.BoundingRectangle
            name = (control.Name or "").strip()
            if not name or not (x_min <= rect.left <= x_max):
                continue
            items.append((rect.top, rect.left, rect.width(), name))
        items.sort()

        title_candidates = [
            item for item in items
            if not self._is_number(item[3])
            and ":" not in item[3]
            and item[3] not in {"MIX", "LEVEL", "%", "1", "2"}
        ]
        if not title_candidates:
            return {"title": "Sin canción", "artist": "", "bpm": "—"}

        title = title_candidates[0]
        artist = next(
            (item for item in title_candidates[1:] if item[0] >= title[0] and item[3] != "Not Loaded."),
            None,
        )
        bpm = next(
            (item[3] for item in items if self._is_number(item[3]) and 40 <= float(item[3]) <= 300),
            "—",
        )
        title_text = "Sin canción" if title[3] == "Not Loaded." else title[3]
        return {
            "title": title_text,
            "artist": artist[3] if artist and title_text != "Sin canción" else "",
            "bpm": bpm,
        }

    def decks(self) -> dict:
        with self._lock:
            window = self._window()
            root = window.BoundingRectangle
            top_min = root.top + root.height() * 0.20
            top_max = root.top + root.height() * 0.36
            controls = []
            for control, _ in auto.WalkControl(window, maxDepth=4):
                rect = control.BoundingRectangle
                if (
                    control.ControlTypeName == "TextControl"
                    and top_min <= rect.top <= top_max
                    and rect.width() > 0
                ):
                    controls.append(control)
            return {
                "deck1": self._read_deck(controls, 1, root),
                "deck2": self._read_deck(controls, 2, root),
            }

    def navigate(self, direction: str) -> dict:
        if direction not in {"up", "down"}:
            raise RekordboxError("Dirección de navegación no válida.")
        with self._lock:
            window = self._window()
            track_list = self._track_list(window)
            self._activate(window)
            track_list.SetFocus()
            auto.SendKeys("{UP}" if direction == "up" else "{DOWN}", waitTime=0.02)
            time.sleep(0.02)
            return {"ok": True, "action": f"browse_{direction}"}

    def navigate_library(self, direction: str) -> dict:
        keys = {
            "up": "{UP}",
            "down": "{DOWN}",
            "open": "{RIGHT}",
            "back": "{LEFT}",
        }
        if direction not in keys:
            raise RekordboxError("Dirección de biblioteca no válida.")
        with self._lock:
            window = self._window()
            root = window.BoundingRectangle
            self._activate(window)
            tree = auto.ControlFromPoint(
                int(root.left + root.width() * 0.08),
                int(root.top + root.height() * 0.78),
            )
            if not tree:
                raise RekordboxError("No encuentro el árbol de playlists. Déjalo visible en rekordbox.")
            tree.SetFocus()
            auto.SendKeys(keys[direction], waitTime=0.02)
            time.sleep(0.10)
            return {"ok": True, "action": f"library_{direction}"}

    def focus_tracks(self) -> dict:
        with self._lock:
            window = self._window()
            self._activate(window)
            self._track_list(window).SetFocus()
            return {"ok": True, "action": "focus_tracks"}

    def load(self, deck: int) -> dict:
        if deck not in {1, 2}:
            raise RekordboxError("Deck no válido.")
        with self._lock:
            window = self._window()
            root = window.BoundingRectangle
            self._activate(window)
            time.sleep(0.06)
            top, bottom = self._selected_row(window)
            source_x = int(root.left + root.width() * 0.52)
            source_y = (top + bottom) // 2
            target_x = int(root.left + root.width() * (0.20 if deck == 1 else 0.73))
            target_y = int(root.top + root.height() * 0.265)
            auto.DragDrop(source_x, source_y, target_x, target_y, moveSpeed=4.0, waitTime=0.05)
            time.sleep(0.08)
            return {"ok": True, "action": f"load_{deck}"}


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "DJLinkRemote/0.4.0"

    def log_message(self, fmt: str, *args) -> None:
        return

    @property
    def app(self):
        return self.server.app

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        parsed = urlparse(self.path)
        query_token = parse_qs(parsed.query).get("token", [""])[0]
        header_token = self.headers.get("X-DJLink-Token", "")
        return secrets.compare_digest(query_token or header_token, self.app.token)

    def _static(self, path: str) -> None:
        requested = "index.html" if path in {"", "/"} else unquote(path.lstrip("/"))
        candidate = (self.app.web_dir / requested).resolve()
        if self.app.web_dir.resolve() not in candidate.parents and candidate != self.app.web_dir.resolve():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not candidate.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(candidate.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            if not self._authorized():
                self._json({"ok": False, "error": "Código de enlace incorrecto."}, 401)
                return
            try:
                decks = self.app.call("decks", priority=10)
                self._json({"ok": True, "connected": True, "version": VERSION, **decks})
            except Exception as exc:
                self._json({"ok": False, "connected": False, "version": VERSION, "error": str(exc)}, 503)
            return
        self._static(parsed.path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/action":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not self._authorized():
            self._json({"ok": False, "error": "Código de enlace incorrecto."}, 401)
            return
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 1024)
            payload = json.loads(self.rfile.read(length) or b"{}")
            action = payload.get("action")
            if action == "browse_up":
                result = self.app.call("navigate", "up", priority=0)
            elif action == "browse_down":
                result = self.app.call("navigate", "down", priority=0)
            elif action == "load_1":
                result = self.app.call("load", 1, priority=0)
            elif action == "load_2":
                result = self.app.call("load", 2, priority=0)
            elif action == "library_up":
                result = self.app.call("navigate_library", "up", priority=0)
            elif action == "library_down":
                result = self.app.call("navigate_library", "down", priority=0)
            elif action == "library_open":
                result = self.app.call("navigate_library", "open", priority=0)
            elif action == "library_back":
                result = self.app.call("navigate_library", "back", priority=0)
            elif action == "focus_tracks":
                result = self.app.call("focus_tracks", priority=0)
            else:
                raise RekordboxError("Acción no permitida.")
            self._json(result)
        except RekordboxError as exc:
            self._json({"ok": False, "error": str(exc)}, 409)
        except Exception as exc:
            self._json({"ok": False, "error": f"No se pudo controlar rekordbox: {exc}"}, 500)


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class AutomationWorker:
    def __init__(self, controller: RekordboxController) -> None:
        self.controller = controller
        self.tasks = queue.PriorityQueue()
        self.sequence = itertools.count()
        self.thread = threading.Thread(target=self._run, name="rekordbox-automation", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        with auto.UIAutomationInitializerInThread():
            while True:
                _, _, method, args, result_queue = self.tasks.get()
                try:
                    result_queue.put((True, getattr(self.controller, method)(*args)))
                except Exception as exc:
                    result_queue.put((False, exc))

    def call(self, method: str, *args, priority: int = 5):
        result_queue = queue.Queue(maxsize=1)
        self.tasks.put((priority, next(self.sequence), method, args, result_queue))
        ok, value = result_queue.get(timeout=30)
        if ok:
            return value
        raise value


class BridgeApp:
    def __init__(self, token: str, web_dir: Path):
        self.token = token
        self.web_dir = web_dir
        self.controller = RekordboxController()
        self.worker = AutomationWorker(self.controller)

    def call(self, method: str, *args, priority: int = 5):
        return self.worker.call(method, *args, priority=priority)


def main() -> None:
    parser = argparse.ArgumentParser(description="DJ Link Remote Bridge para Windows")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--token", default=None)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    token = args.token or f"{secrets.randbelow(1_000_000):06d}"
    web_dir = resource_path("web")
    if not web_dir.is_dir():
        raise SystemExit(f"No encuentro la interfaz web: {web_dir}")

    app = BridgeApp(token, web_dir)
    server = BridgeServer(("0.0.0.0", args.port), BridgeHandler)
    server.app = app
    lan_url = f"http://{local_ip()}:{args.port}/?token={token}"
    local_url = f"http://127.0.0.1:{args.port}/?token={token}"

    print("\nDJ LINK REMOTE · WINDOWS + IPAD")
    print("=" * 42)
    print("1. Mantén rekordbox abierto en modo Performance.")
    print("2. Conecta el iPad a la misma Wi-Fi.")
    print("3. Abre esta dirección en Safari:\n")
    print(f"   {lan_url}\n")
    print(f"Código de enlace: {token}")
    print("Pulsa Ctrl+C para cerrar el puente.\n")

    if not args.no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(local_url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
