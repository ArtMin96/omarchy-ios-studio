"""BlueZ's news about signal strength never reaches the listener's loop (helper/iosstudio/calls/telephony.py, with
wanted() of bluetooth.py). While something searches for devices, BlueZ sends a PropertiesChanged for every device in range
again and again; each one woke the asyncio loop only to be thrown away there. Now the thread that receives the signals
drops them.

The real `Telephony` under the system Python, and the BlueZ of support/fake_telephony.py on a private bus. Counted: what
is handed to the loop. Nothing is timed; a change that is news marks the end of the storm.
"""
from __future__ import annotations

import json
import select
import subprocess

import pytest

from support import ROOT
from support.calls import WAIT, CallsBus
from support.fake_desktop_bus import SYSTEM_PYTHON

IPHONE, STRANGER = "AA:BB:CC:DD:EE:FF", "11:22:33:44:55:66"
DONE = "placeholder-done"


def path(address: str) -> str:
    return "/org/bluez/hci0/dev_" + address.replace(":", "_")

# Prints "ready" when it knows the fake's devices. Then it waits for the computer's name to be DONE and for as many paired
# iPhones that aren't connected as it was told (a device that was paired just now is asked for, and BlueZ's answer comes
# behind the signals), and prints what was handed to the loop until then.
WATCH = """
import asyncio, contextlib, json, sys
sys.path.insert(0, sys.argv[1])
from iosstudio.calls.model import State
from iosstudio.calls.telephony import Telephony

crossed, post = [], Telephony._post
def counting(self, fn, *args):
    crossed.append(getattr(fn, "__name__", "reply"))
    post(self, fn, *args)
Telephony._post = counting

async def until(check):
    with contextlib.suppress(TimeoutError):          # what is printed then says what is missing
        async with asyncio.timeout(float(sys.argv[3])):
            while not check():
                await asyncio.sleep(0.005)

async def main():
    telephony = Telephony(State(), lambda: None, lambda _phone: None, lambda: None)
    telephony.start()
    bluetooth = telephony.bluetooth
    await until(lambda: bluetooth.known and bluetooth.iphones(connected=False))
    crossed.clear()
    print("ready", flush=True)
    await until(lambda: bluetooth.computer == sys.argv[2] and len(bluetooth.iphones(connected=False)) == int(sys.argv[4]))
    print(json.dumps({"changes": crossed.count("_bluetooth_changed"), "connected": bluetooth.iphones(connected=True),
                      "paired": bluetooth.iphones(connected=False), "computer": bluetooth.computer}), flush=True)
    await telephony.stop()
asyncio.run(main())
"""


@pytest.fixture
def watcher(tmp_path):
    bus = CallsBus()
    procs = []

    def start(paired: int) -> tuple[CallsBus, subprocess.Popen]:
        bus.op("bluez")
        bus.op("device", address=IPHONE, Alias="Placeholder iPhone", Paired=True, Icon="phone")
        bus.op("device", address=STRANGER, Alias="Placeholder", Icon="phone")               # only near
        env = {"PATH": "/usr/bin:/bin", "DBUS_SESSION_BUS_ADDRESS": bus.address, "DBUS_SYSTEM_BUS_ADDRESS": bus.address}
        proc = subprocess.Popen([SYSTEM_PYTHON, "-I", "-X", f"pycache_prefix={tmp_path / 'pycache'}", "-c", WATCH, str(ROOT / "helper"),
                                 DONE, str(WAIT), str(paired)], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        procs.append(proc)
        assert line(proc) == "ready"
        return bus, proc
    yield start
    for proc in procs:
        proc.kill()
        proc.communicate()
    bus.close()


def line(proc: subprocess.Popen) -> str:
    ready, _, _ = select.select([proc.stdout], [], [], 2 * WAIT)
    text = proc.stdout.readline().strip() if ready else ""
    assert text, "the watcher said nothing"
    return text


@pytest.mark.slow
def test_signal_strength_never_reaches_the_loop(watcher):
    bus, proc = watcher(paired=1)
    for step in range(100):                                     # a search: every device in range, again and again
        bus.op("device", address=STRANGER, RSSI=-40 - step % 50)
        bus.op("device", address=IPHONE, RSSI=-90 + step % 50)
    bus.op("rename", name=DONE)                                 # news: the end of the storm, in the order of the bus
    assert json.loads(line(proc)) == {"changes": 1, "connected": [], "paired": [path(IPHONE)], "computer": DONE}


@pytest.mark.slow
def test_news_in_a_storm_still_arrives(watcher):
    """The iPhone connects, and the stranger's phone is paired: `Paired` of a device that isn't known has to get through."""
    bus, proc = watcher(paired=1)
    for step in range(20):
        bus.op("device", address=STRANGER, RSSI=-40 - step)
    bus.op("device", address=IPHONE, Connected=True, RSSI=-30)
    bus.op("device", address=STRANGER, Paired=True)
    bus.op("device", address=STRANGER, RSSI=-35)
    bus.op("rename", name=DONE)
    assert json.loads(line(proc)) == {"changes": 3, "connected": [path(IPHONE)], "paired": [path(STRANGER)], "computer": DONE}
