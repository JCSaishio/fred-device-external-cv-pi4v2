"""Receive fiber diameter measurements streamed from an external computer.

This module replaces the on-board camera + computer-vision pipeline that used
to live in ``fiber_camera.py``. The fiber diameter is now measured on a
separate computer (see the *FrED Fiber Measure with Streaming* program) and
streamed to the Raspberry Pi over a USB serial link.

A background thread reads the incoming messages and exposes the most recent
diameter. The :meth:`ExternalDiameter.update` method is a drop-in replacement
for the old ``FiberCamera.camera_feedback`` call: it pushes the latest reading
into the same :class:`~database.Database` buffers and the diameter plot, so the
rest of the device code does not need to know where the number came from.

Wire protocol (newline-delimited JSON, UTF-8, 115200 baud 8N1)::

    {"v": 1, "d": 0.352, "u": "mm", "t": 12.345, "found": true}

    v      protocol version (int)
    d      diameter value, in the units given by ``u``
    u      unit string ("mm" or "px")
    t      sender elapsed seconds (informational)
    found  whether a fiber was detected in that frame

A keepalive line ``{"v": 1, "hb": true}`` may also be sent. Malformed lines are
ignored. The link is optional: if no port is found (or pyserial is missing) the
interface still runs, simply reporting zero diameter until a stream connects.
"""
import glob
import json
import threading
import time
from typing import TYPE_CHECKING, Tuple

try:
    import serial
    import serial.tools.list_ports
    SERIAL_AVAILABLE = True
except ImportError:  # pyserial not installed -> run without a diameter link
    SERIAL_AVAILABLE = False

from database import Database

if TYPE_CHECKING:
    from PyQt5.QtWidgets import QDoubleSpinBox
    from user_interface import UserInterface


class ExternalDiameter:
    """Read streamed fiber diameter from a USB serial link in the background."""

    BAUD_RATE = 115200
    PROTOCOL_VERSION = 1
    RECONNECT_INTERVAL = 2.0   # seconds between connection attempts
    STREAM_TIMEOUT = 2.0       # seconds without data before "no signal"

    def __init__(self, target_diameter: "QDoubleSpinBox", gui: "UserInterface",
                 port: str = None) -> None:
        self.target_diameter = target_diameter
        self.gui = gui
        self.port = port               # None -> auto-detect

        self.serial = None
        self.connected = False
        self.latest_diameter = 0.0
        self.latest_units = "mm"
        self.latest_found = False
        self.last_message_time = 0.0
        self.previous_time = 0.0

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._buffer = b""

        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ #
    # Connection management
    # ------------------------------------------------------------------ #
    def _candidate_ports(self):
        """Return an ordered list of serial devices to try."""
        if self.port:
            return [self.port]
        ports = []
        if SERIAL_AVAILABLE:
            try:
                for info in serial.tools.list_ports.comports():
                    ports.append(info.device)
            except Exception:
                pass
        # Common Linux USB-serial / USB-gadget device names as a fallback.
        for pattern in ("/dev/ttyACM*", "/dev/ttyUSB*", "/dev/ttyGS*"):
            ports.extend(glob.glob(pattern))
        # De-duplicate while preserving order.
        seen, unique = set(), []
        for dev in ports:
            if dev not in seen:
                seen.add(dev)
                unique.append(dev)
        return unique

    def _try_open(self) -> bool:
        for device in self._candidate_ports():
            try:
                self.serial = serial.Serial(device, self.BAUD_RATE, timeout=0.2)
                self.port = device
                self.connected = True
                self._buffer = b""
                print(f"[ExternalDiameter] Connected to {device}")
                return True
            except Exception:
                continue
        return False

    def _close_serial(self) -> None:
        self.connected = False
        if self.serial is not None:
            try:
                self.serial.close()
            except Exception:
                pass
        self.serial = None

    # ------------------------------------------------------------------ #
    # Background reader
    # ------------------------------------------------------------------ #
    def _reader_loop(self) -> None:
        if not SERIAL_AVAILABLE:
            print("[ExternalDiameter] pyserial not installed; diameter link "
                  "disabled. Install it with 'pip install pyserial'.")
            return
        while not self._stop.is_set():
            if not self.connected:
                if not self._try_open():
                    time.sleep(self.RECONNECT_INTERVAL)
                    continue
            try:
                data = self.serial.read(256)
                if data:
                    self._buffer += data
                    while b"\n" in self._buffer:
                        line, self._buffer = self._buffer.split(b"\n", 1)
                        self._handle_line(line)
            except Exception as exc:
                print(f"[ExternalDiameter] Serial error: {exc}")
                self._close_serial()
                time.sleep(self.RECONNECT_INTERVAL)

    def _handle_line(self, raw: bytes) -> None:
        try:
            text = raw.decode("utf-8", errors="ignore").strip()
            if not text:
                return
            message = json.loads(text)
        except (ValueError, json.JSONDecodeError):
            return  # ignore malformed lines / partial frames

        if message.get("hb"):  # heartbeat / keepalive
            with self._lock:
                self.last_message_time = time.time()
            return
        if "d" not in message:
            return
        try:
            diameter = float(message.get("d", 0.0))
        except (TypeError, ValueError):
            return
        with self._lock:
            self.latest_diameter = diameter
            self.latest_units = message.get("u", "mm")
            self.latest_found = bool(message.get("found", True))
            self.last_message_time = time.time()

    # ------------------------------------------------------------------ #
    # Public access
    # ------------------------------------------------------------------ #
    def get_latest(self) -> Tuple[float, bool, float]:
        """Return (diameter, found, seconds_since_last_message)."""
        with self._lock:
            age = time.time() - self.last_message_time if self.last_message_time else float("inf")
            return self.latest_diameter, self.latest_found, age

    def is_streaming(self) -> bool:
        """True if connected and a message arrived recently."""
        with self._lock:
            if not self.connected or not self.last_message_time:
                return False
            return (time.time() - self.last_message_time) < self.STREAM_TIMEOUT

    def status_text(self) -> str:
        """Human-readable status string for the GUI."""
        if not SERIAL_AVAILABLE:
            return "pyserial not installed - diameter link disabled"
        if not self.connected:
            return "Diameter source: searching for USB link..."
        if self.is_streaming():
            diameter, found, _ = self.get_latest()
            if found:
                return f"Diameter source: {self.port} - {diameter:.4f} mm"
            return f"Diameter source: {self.port} - no fiber detected"
        return f"Diameter source: {self.port} - connected, waiting for data..."

    # ------------------------------------------------------------------ #
    # Hardware-loop hook (replaces FiberCamera.camera_feedback)
    # ------------------------------------------------------------------ #
    def update(self, current_time: float) -> None:
        """Feed the latest streamed diameter into the plot and the database."""
        try:
            diameter, _found, _age = self.get_latest()
            target = self.target_diameter.value()

            self.gui.diameter_plot.update_plot(current_time, diameter, target)

            Database.camera_timestamps.append(current_time)
            Database.diameter_readings.append(diameter)
            Database.diameter_setpoint.append(target)
            Database.diameter_delta_time.append(current_time - self.previous_time)
            self.previous_time = current_time
        except Exception as exc:
            print(f"Error in external diameter update: {exc}")

    def close(self) -> None:
        """Stop the reader thread and release the serial port."""
        self._stop.set()
        self._close_serial()
