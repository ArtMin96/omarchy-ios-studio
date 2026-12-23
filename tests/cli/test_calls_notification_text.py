"""A notification's body is markup to the desktop (the notification specification), so whatever the listener sends there
goes out escaped. Today every text is one of ours and has nothing to escape; this keeps it true for the next one.
The real `Telephony.notify` under the system Python, and the notification service of support/fake_telephony.py."""
from __future__ import annotations

import subprocess

import pytest

from support import ROOT
from support.calls import CallsBus
from support.fake_desktop_bus import SYSTEM_PYTHON

SEND = """
import asyncio, sys
sys.path.insert(0, sys.argv[1])
from iosstudio.calls.model import State
from iosstudio.calls.telephony import Telephony

async def main():
    telephony = Telephony(State(), lambda: None, lambda _phone: None, lambda: None)
    telephony.start()
    await telephony.notify(sys.argv[2], sys.argv[3])
    await telephony.stop()
asyncio.run(main())
"""


@pytest.fixture
def bus():
    bus = CallsBus()
    yield bus
    bus.close()


def test_the_body_goes_out_escaped_and_stays_out_of_the_history(bus, tmp_path):
    env = {"PATH": "/usr/bin:/bin", "DBUS_SESSION_BUS_ADDRESS": bus.address,
           "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/nonexistent"}
    sent = subprocess.run([SYSTEM_PYTHON, "-I", "-X", f"pycache_prefix={tmp_path / 'pycache'}", "-c", SEND, str(ROOT / "helper"),
                           "Title & more", '<b>Bold</b> & "more"'], env=env, capture_output=True, text=True, timeout=60)
    assert sent.returncode == 0, sent.stderr
    assert bus.op("log") == [["notify", "iOS Studio", "Title & more", '&lt;b&gt;Bold&lt;/b&gt; &amp; "more"', True]]
