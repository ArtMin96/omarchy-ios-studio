"""A private D-Bus session bus with a fake file manager (org.freedesktop.FileManager1) and a fake file-chooser portal
(org.freedesktop.portal.Desktop), so `projects reveal` and the pickers run their real gdbus / portal_chooser.py
code without opening a window on the desktop.

The bus has no service directories, so nothing real (Folio, Nautilus, xdg-desktop-portal) can be activated on it.
The fake service runs under the system Python (PyGObject) and logs every call as a JSON line to FAKE_BUS_LOG.
OpenFile answers with FAKE_PICK (a path) as a file:// URI, or cancels (response 1) when FAKE_PICK is empty.

    with DesktopBus(tmp) as bus:          # skips the test when dbus-daemon or PyGObject is missing
        env = {**env, **bus.env}
        ... bus.calls() ...
"""
from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path

SYSTEM_PYTHON = "/usr/bin/python3"

SERVICE = r'''
import json, os, sys
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

LOG = os.environ["FAKE_BUS_LOG"]
FM = """<node><interface name="org.freedesktop.FileManager1">
  <method name="ShowFolders"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
  <method name="ShowItems"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
PORTAL = """<node><interface name="org.freedesktop.portal.FileChooser">
  <method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
    <arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
</interface></node>"""


def log(entry):
    with open(LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def on_fm(conn, sender, path, iface, method, params, inv):
    uris, startup = params.unpack()
    log({"method": method, "uris": uris, "startup": startup})
    inv.return_value(None)


def on_portal(conn, sender, path, iface, method, params, inv):
    parent, title, opts = params.unpack()
    cur = opts.get("current_folder")
    log({"method": method, "title": title, "directory": bool(opts.get("directory")),
         "current_folder": bytes(cur).rstrip(b"\0").decode() if cur else None,
         "filters": [f[0] for f in opts.get("filters", [])]})
    token = opts.get("handle_token", "t")
    handle = "/org/freedesktop/portal/desktop/request/%s/%s" % (sender[1:].replace(".", "_"), token)
    inv.return_value(GLib.Variant("(o)", (handle,)))
    pick = os.environ.get("FAKE_PICK", "")

    def answer():
        results = {"uris": GLib.Variant("as", [GLib.filename_to_uri(pick, None)])} if pick else {}
        conn.emit_signal(sender, handle, "org.freedesktop.portal.Request", "Response",
                         GLib.Variant("(ua{sv})", (0 if pick else 1, results)))
        return False
    GLib.timeout_add(50, answer)


bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
bus.register_object("/org/freedesktop/FileManager1", Gio.DBusNodeInfo.new_for_xml(FM).interfaces[0], on_fm, None, None)
bus.register_object("/org/freedesktop/portal/desktop", Gio.DBusNodeInfo.new_for_xml(PORTAL).interfaces[0],
                    on_portal, None, None)
for name in ("org.freedesktop.FileManager1", "org.freedesktop.portal.Desktop"):
    bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                  GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, -1, None)
print("ready", flush=True)
GLib.MainLoop().run()
'''

CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={sock}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


# What the fake services import. `import gi` alone also works with a folder that is left of the package.
_NEEDS = 'import gi; gi.require_version("Gio", "2.0"); from gi.repository import Gio, GLib'


@functools.cache
def has_pygobject() -> bool:
    """Asked once in a run: every test with a private bus asks, and the answer is a Python that starts (0.1 s)."""
    if not os.access(SYSTEM_PYTHON, os.X_OK):
        return False
    return subprocess.run([SYSTEM_PYTHON, "-I", "-c", _NEEDS], capture_output=True, timeout=60).returncode == 0


class DesktopBus:
    def __init__(self, tmp: Path, pick: str = ""):
        self.tmp = Path(tmp)
        self.log = self.tmp / "bus-calls.log"
        self.pick = pick
        self.procs: list[subprocess.Popen] = []

    def __enter__(self) -> DesktopBus:
        daemon = shutil.which("dbus-daemon")
        if not daemon or not has_pygobject():
            raise unittest.SkipTest("needs dbus-daemon and PyGObject")
        sock = self.tmp / "bus.sock"
        conf = self.tmp / "bus.conf"
        conf.write_text(CONFIG.format(sock=sock))
        self.address = f"unix:path={sock}"
        self.procs.append(subprocess.Popen([daemon, f"--config-file={conf}", "--nofork", "--nopidfile"],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for _ in range(100):
            if sock.exists():
                break
            time.sleep(0.05)
        svc_env = {"PATH": "/usr/bin:/bin", "DBUS_SESSION_BUS_ADDRESS": self.address,
                   "FAKE_BUS_LOG": str(self.log), "FAKE_PICK": self.pick}
        svc = subprocess.Popen([SYSTEM_PYTHON, "-I", "-c", SERVICE], env=svc_env, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True)
        self.procs.append(svc)
        if svc.stdout.readline().strip() != "ready":
            self.__exit__()
            raise RuntimeError("the fake desktop service didn't start")
        return self

    @property
    def env(self) -> dict:
        """For the helper: this bus, no display (nothing may open a window) and the system Python for the portal."""
        return {"DBUS_SESSION_BUS_ADDRESS": self.address, "WAYLAND_DISPLAY": "", "DISPLAY": "",
                "IOSSTUDIO_PORTAL_PYTHON": SYSTEM_PYTHON}

    def calls(self) -> list[dict]:
        return [json.loads(ln) for ln in self.log.read_text().splitlines()] if self.log.exists() else []

    def __exit__(self, *exc) -> None:
        for p in reversed(self.procs):
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
            if p.stdout:
                p.stdout.close()
