"""Live statistics sources. Each source runs in a background thread and reports through callbacks.

- PipeSource: reads the game's named pipe directly (Windows, game started with ``/pipe``).
- SseSource: reads the ``/statistics`` Server-Sent-Events feed of the anno117-game-connector app
  (use this when the connector is running, or on Linux via Proton/remote).
- ReplaySource: plays back a JSONL file of feed payloads (demo / offline testing).

Only one program can hold the game's pipe at a time; if the connector app is running, use SseSource.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from paxplanner.live.protocol import MAX_MESSAGE_SIZE, PIPE_NAME, AreaStatistics, Message, MessageType, decode_text, parse_message

DEFAULT_FEED_URL = "http://127.0.0.1:53117/statistics"

StatusCallback = Callable[[str, str], None]  # (state, detail) state: waiting | connected | disconnected | error | stopped
AreaCallback = Callable[[AreaStatistics], None]
SessionCallback = Callable[[str | None], None]  # session name on start, None on end
DataCallback = Callable[[Message], None]  # protocol 3: the player's trade routes, the traders' item offers


class Source:
    name = "source"

    def __init__(self, on_area: AreaCallback, on_status: StatusCallback, on_session: SessionCallback, on_data: DataCallback | None = None):
        self.on_area = on_area
        self.on_status = on_status
        self.on_session = on_session
        self.on_data = on_data
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._guarded_run, name=f"live-{self.name}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def _guarded_run(self) -> None:
        try:
            self.run()
        except Exception as e:  # noqa: BLE001 - never let a reader thread die silently
            self.on_status("error", str(e))
        finally:
            self.on_status("stopped", "")

    def run(self) -> None:
        raise NotImplementedError


class PipeSource(Source):
    name = "pipe"

    @staticmethod
    def available() -> bool:
        return sys.platform == "win32"

    def run(self) -> None:
        if not self.available():
            self.on_status("error", "pipe-windows-only")
            return
        reason = None
        while not self.stopped:
            try:
                pipe = open(PIPE_NAME, "rb", buffering=0)  # noqa: SIM115 - long lived handle
            except OSError as e:
                if self.reason(e) != reason:  # report a new reason once, not every retry
                    reason = self.reason(e)
                    self.on_status("waiting", reason)
                self._stop.wait(2.0)
                continue
            reason = None
            self.on_status("connected", PIPE_NAME)
            try:
                with pipe:
                    while not self.stopped:
                        header = self._read_exact(pipe, 4)
                        if header is None:
                            break
                        size = int.from_bytes(header, "little", signed=True)
                        if size <= 0 or size > MAX_MESSAGE_SIZE:
                            continue
                        payload = self._read_exact(pipe, size)
                        if payload is None:
                            break
                        self._dispatch(payload)
            except OSError as e:
                self.on_status("disconnected", str(e))
            self.on_session(None)
            self.on_status("disconnected", "")
            self._stop.wait(1.0)

    @staticmethod
    def reason(error: OSError) -> str:
        """Why the pipe cannot be opened: "missing" (game not running or started without /pipe), "busy" (another
        program, e.g. the Game Connector, reads it) or "denied" (the game runs with other rights, e.g. as
        administrator)."""
        if getattr(error, "winerror", None) == 231:  # ERROR_PIPE_BUSY
            return "busy"
        if isinstance(error, PermissionError):
            return "denied"
        return "missing"

    @staticmethod
    def _read_exact(pipe, size: int) -> bytes | None:
        data = bytearray()
        while len(data) < size:
            chunk = pipe.read(size - len(data))
            if not chunk:
                return None
            data += chunk
        return bytes(data)

    def _dispatch(self, payload: bytes) -> None:
        message = parse_message(payload)
        if message is None:
            return
        if message.type == MessageType.SESSION_START:
            self.on_session(message.session_name or "")
        elif message.type == MessageType.SESSION_END:
            self.on_session(None)
        elif message.type == MessageType.AREA_PRODUCTION_STATISTICS and message.area:
            self.on_area(message.area)
        elif message.type in (MessageType.TRADE_ROUTES, MessageType.ITEM_OFFERS) and self.on_data is not None:
            self.on_data(message)


class SseSource(Source):
    name = "sse"

    def __init__(
        self,
        on_area: AreaCallback,
        on_status: StatusCallback,
        on_session: SessionCallback,
        on_data: DataCallback | None = None,
        url: str = DEFAULT_FEED_URL,
    ):
        super().__init__(on_area, on_status, on_session, on_data)
        self.url = url

    def run(self) -> None:
        while not self.stopped:
            self.on_status("waiting", self.url)
            try:
                request = urllib.request.Request(self.url, headers={"Accept": "text/event-stream"})
                with urllib.request.urlopen(request, timeout=30) as response:
                    self.on_status("connected", self.url)
                    data_lines: list[str] = []
                    for raw in response:
                        if self.stopped:
                            return
                        line = decode_text(raw).rstrip("\r\n")
                        if line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
                        elif line == "" and data_lines:
                            self._dispatch("\n".join(data_lines))
                            data_lines = []
            except Exception as e:  # noqa: BLE001 - network errors of any kind -> reconnect
                self.on_status("disconnected", str(e))
            self._stop.wait(3.0)

    def _dispatch(self, text: str) -> None:
        try:
            self.on_area(AreaStatistics.from_json(json.loads(text)))
        except (ValueError, KeyError):
            pass


class ReplaySource(Source):
    name = "replay"

    def __init__(
        self,
        on_area: AreaCallback,
        on_status: StatusCallback,
        on_session: SessionCallback,
        on_data: DataCallback | None = None,
        path: Path = Path(),
        interval: float = 2.0,
        loop: bool = True,
    ):
        super().__init__(on_area, on_status, on_session, on_data)
        self.path = path
        self.interval = interval
        self.loop = loop

    def run(self) -> None:
        lines = [ln for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            self.on_status("error", f"empty replay {self.path}")
            return
        self.on_status("connected", str(self.path))
        self.on_session("Replay")
        tick = 0
        while not self.stopped:
            for line in lines:
                if self.stopped:
                    return
                text = line[5:].strip() if line.startswith("data:") else line
                try:
                    area = AreaStatistics.from_json(json.loads(text))
                except (ValueError, KeyError):
                    continue
                # Replay files usually hold one snapshot per island: add a little movement so charts are alive.
                area.timestamp = int(time.time() * 1000)
                if tick:
                    for entry in area.entries:
                        wobble = 1.0 + 0.03 * ((hash((entry.product, tick)) % 7) - 3) / 3.0
                        entry.generation *= wobble
                        entry.delta = entry.generation - entry.consumption
                self.on_area(area)
            tick += 1
            if not self.loop:
                break
            self._stop.wait(self.interval)
