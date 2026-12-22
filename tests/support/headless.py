"""A Wayland compositor without a screen for tests with real windows: sway on wlroots' headless backend, with its own
runtime folder, so nothing appears on (or can reach) the desktop the tests are started from. And a mouse for it."""
from __future__ import annotations

import shutil
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from support import ROOT

CONFIG = """output HEADLESS-1 resolution 1280x800 position 0 0
default_border none
xwayland disable
"""


def missing() -> str:
    """What a test with a real window doesn't find here, or ""."""
    tools = [tool for tool in ("sway", "grim", "qs") if not Path("/usr/bin", tool).exists()]
    links = [name for name in ("Commons", "Ui") if not (ROOT / name).exists()]
    return ", ".join(tools + links)


class Headless:
    def __init__(self):
        self.runtime = Path(tempfile.mkdtemp(prefix="sway-", dir="/tmp"))       # short: sockets go there
        self.runtime.chmod(0o700)
        config = self.runtime / "config"
        config.write_text(CONFIG)
        self.env = {"XDG_RUNTIME_DIR": str(self.runtime), "WAYLAND_DISPLAY": "wayland-1", "XDG_CURRENT_DESKTOP": "sway",
                    "XDG_SESSION_TYPE": "wayland", "QT_QUICK_BACKEND": "software", "QT_QPA_PLATFORM": "wayland"}
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.runtime), "XDG_RUNTIME_DIR": str(self.runtime),
               "WLR_BACKENDS": "headless", "WLR_LIBINPUT_NO_DEVICES": "1", "WLR_RENDERER": "pixman"}
        self.sway = subprocess.Popen(["/usr/bin/sway", "-c", str(config)], env=env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=(self.runtime / "log").open("wb"))
        end = time.monotonic() + 15
        while not (self.runtime / "wayland-1").exists():
            if self.sway.poll() is not None or time.monotonic() > end:
                log = (self.runtime / "log").read_text()
                self.close()
                raise RuntimeError("sway didn't start: " + log[-1000:])
            time.sleep(0.02)

    def picture(self, x: int, y: int, width: int, height: int) -> bytes:
        """The pixels of a part of the screen, three bytes each."""
        out = subprocess.run(["/usr/bin/grim", "-t", "ppm", "-g", f"{x},{y} {width}x{height}", "-"], check=True, timeout=10,
                             env={"PATH": "/usr/bin", **self.env}, capture_output=True).stdout
        return out.split(b"\n", 3)[3]

    def close(self) -> None:
        self.sway.terminate()
        try:
            self.sway.wait(5)
        except subprocess.TimeoutExpired:
            self.sway.kill()
            self.sway.wait()
        shutil.rmtree(self.runtime, ignore_errors=True)


class Mouse:
    """zwlr_virtual_pointer_v1, spoken directly: a client that only ever moves and clicks."""

    def __init__(self, screen: Headless, width: int = 1280, height: int = 800):
        self.size = width, height
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        self.sock.connect(str(screen.runtime / "wayland-1"))
        self._send(1, 1, struct.pack("I", 2))                     # wl_display.get_registry
        names = self._globals()
        name, version = names["zwlr_virtual_pointer_manager_v1"]
        text = b"zwlr_virtual_pointer_manager_v1\0"
        text += b"\0" * (-len(text) % 4)
        self._send(2, 0, struct.pack("II", name, 32) + text + struct.pack("II", min(version, 1), 4))      # bind as 4
        self._send(4, 0, struct.pack("II", 0, 5))                 # create_virtual_pointer(no seat) as 5

    def _send(self, obj: int, opcode: int, body: bytes = b"") -> None:
        self.sock.sendall(struct.pack("IHH", obj, opcode, 8 + len(body)) + body)

    def _globals(self) -> dict[str, tuple[int, int]]:
        self._send(1, 0, struct.pack("I", 3))                     # sync: the list is complete when 3 is done
        found, data = {}, b""
        while True:
            data += self.sock.recv(65536)
            while len(data) >= 8 and len(data) >= (size := struct.unpack_from("H", data, 6)[0]):
                obj, opcode = struct.unpack_from("IH", data)
                body, data = data[8:size], data[size:]
                if obj == 3:
                    return found
                if obj == 2 and opcode == 0:
                    name, length = struct.unpack_from("II", body)
                    at = 8 + length + (-length % 4)
                    found[body[8:8 + length - 1].decode()] = name, struct.unpack_from("I", body, at)[0]

    def move(self, x: float, y: float) -> None:
        self._send(5, 1, struct.pack("IIIII", self._now(), round(x), round(y), *self.size))
        self._send(5, 4)

    def press(self) -> None:
        for down in (1, 0):
            self._send(5, 2, struct.pack("III", self._now(), 0x110, down))
            self._send(5, 4)

    def click(self, x: float, y: float) -> None:
        self.move(x, y)
        time.sleep(0.05)                                          # a person is over it first
        self.press()

    @staticmethod
    def _now() -> int:
        return int(time.monotonic() * 1000) & 0xFFFFFFFF

    def close(self) -> None:
        self.sock.close()
