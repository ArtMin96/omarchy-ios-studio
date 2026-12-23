"""A Wayland compositor without a screen for tests with real windows: sway on wlroots' headless backend, with its own
runtime folder, so nothing appears on (or can reach) the desktop the tests are started from. And a mouse for it."""
from __future__ import annotations

import os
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


def missing(kit: bool = True) -> str:
    """What a test with a real window doesn't find here, or "". `kit`: it needs Omarchy's UI kit too (the checkout's
    Commons and Ui links); a test that brings the stand-ins of tests/support/qml/qs doesn't."""
    tools = [tool for tool in ("sway", "grim", "qs") if not Path("/usr/bin", tool).exists()]
    links = [name for name in ("Commons", "Ui") if kit and not (ROOT / name).exists()]
    return ", ".join(tools + links)


def short_folder(prefix: str) -> Path:
    """A new folder for sockets (their paths stop at 107 bytes): in the run's short runtime folder, which
    tests/conftest.py puts into pytest's own temp folder, so a killed run leaves nothing loose in /tmp."""
    root = Path(os.environ.get("IOSSTUDIO_RUNTIME_DIR") or tempfile.gettempdir())
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=prefix, dir=root))


class Headless:
    def __init__(self, outputs: int = 1):
        """`outputs`: how many screens, side by side (HEADLESS-1 at the left, all as large). A Mouse is made for one:
        its places count across all of them."""
        self.runtime = short_folder("w")                          # short: sockets go there, also Quickshell's own
        self.runtime.chmod(0o700)
        config = self.runtime / "config"
        config.write_text(CONFIG + "".join(f"output HEADLESS-{n} resolution 1280x800 position {(n - 1) * 1280} 0\n"
                                           for n in range(2, outputs + 1)))
        self.env = {"XDG_RUNTIME_DIR": str(self.runtime), "WAYLAND_DISPLAY": "wayland-1", "XDG_CURRENT_DESKTOP": "sway",
                    "XDG_SESSION_TYPE": "wayland", "QT_QUICK_BACKEND": "software", "QT_QPA_PLATFORM": "wayland"}
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.runtime), "XDG_RUNTIME_DIR": str(self.runtime),
               "WLR_BACKENDS": "headless", "WLR_LIBINPUT_NO_DEVICES": "1", "WLR_RENDERER": "pixman",
               "WLR_HEADLESS_OUTPUTS": str(outputs)}
        # A copy: Arch's sway carries a file capability (cap_sys_nice), and where that can't be granted (a container,
        # as in CI) the kernel refuses to start the program at all. The copy has none and needs none.
        sway = self.runtime / "sway"
        shutil.copyfile("/usr/bin/sway", sway)
        sway.chmod(0o700)
        self.sway = subprocess.Popen([str(sway), "-c", str(config)], env=env, stdin=subprocess.DEVNULL,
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

    def box(self, floor: int = 8, width: int = 1280, height: int = 800) -> tuple[int, int, int, int] | None:
        """The rectangle (left, top, right, bottom) around everything that is drawn on the empty screen, right and
        bottom just outside it; None when nothing is. `floor`: a channel above it counts as drawn."""
        data, row = self.picture(0, 0, width, height), width * 3
        lit = bytes(1 if value > floor else 0 for value in range(256))
        rows = [data[y * row:(y + 1) * row].translate(lit) for y in range(height)]
        drawn = [y for y, line in enumerate(rows) if 1 in line]
        if not drawn:
            return None
        left = min(rows[y].find(1) for y in drawn) // 3
        right = max(rows[y].rfind(1) for y in drawn) // 3 + 1
        return left, drawn[0], right, drawn[-1] + 1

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

    def button(self, down: bool) -> None:
        """The left button goes down, or up."""
        self._send(5, 2, struct.pack("III", self._now(), 0x110, 1 if down else 0))
        self._send(5, 4)

    def press(self) -> None:
        for down in (1, 0):
            self._send(5, 2, struct.pack("III", self._now(), 0x110, down))
            self._send(5, 4)

    def double(self) -> None:
        """A double click where the pointer is. The second click is 100 ms after the first by its time stamp, with no
        waiting: two presses in the same millisecond aren't a double click to Qt."""
        start = self._now()
        for after, down in ((0, 1), (40, 0), (100, 1), (140, 0)):
            self._send(5, 2, struct.pack("III", (start + after) & 0xFFFFFFFF, 0x110, down))
            self._send(5, 4)

    def drag(self, start: tuple[float, float], end: tuple[float, float], steps: int = 8) -> None:
        """Press at `start`, go to `end` in `steps` moves, and let go there."""
        self.move(*start)
        self.button(True)
        for step in range(1, steps + 1):
            self.move(start[0] + (end[0] - start[0]) * step / steps, start[1] + (end[1] - start[1]) * step / steps)
        self.button(False)

    def click(self, x: float, y: float) -> None:
        self.move(x, y)
        time.sleep(0.05)                                          # a person is over it first
        self.press()

    @staticmethod
    def _now() -> int:
        return int(time.monotonic() * 1000) & 0xFFFFFFFF

    def close(self) -> None:
        self.sock.close()
