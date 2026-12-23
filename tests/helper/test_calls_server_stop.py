"""The socket's server closes everything it took, also what came a moment before it stopped
(helper/iosstudio/calls/server.py: stop).

asyncio's own server gave an incoming connection to a task that nobody could wait for. A client that connected one turn
of the loop before the stop was let in after it: its connection was never closed, and Python 3.13 and later wrote an
"Exception ignored" about it, with a traceback, into the listener's log at every such stop. The moment can't be met by
waiting, so the test counts the loop's turns between the connection and the stop, each count in a Python of its own:
what a process forgot to close shows when it ends."""
from __future__ import annotations

import subprocess
import sys

import pytest

from support import ROOT

# A client connects; `turns` turns of the loop later the server stops. Then the client reads to the end of its connection.
SCRIPT = """
import asyncio, socket, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from iosstudio.calls.server import Server

async def main(path, turns):
    async def never(_msg, _client):
        raise AssertionError("no command is sent")
    server = Server(Path(path), lambda: {"calls": []}, never)
    await server.start()
    client = socket.socket(socket.AF_UNIX)
    client.connect(path)
    for _ in range(turns):
        await asyncio.sleep(0)
    await server.stop()
    assert not server.clients and not Path(path).exists()
    client.settimeout(30)
    try:
        while client.recv(65536):
            pass
    except ConnectionResetError:
        pass
    client.close()
    print("closed")

asyncio.run(main(sys.argv[2], int(sys.argv[3])))
"""


@pytest.mark.parametrize("turns", range(7))
def test_a_client_that_comes_as_the_server_stops_is_closed(tmp_path, turns):
    """`turns` 0: still waiting in the kernel. 1, 2: taken, and not yet known as a client. From 3 on: a client."""
    ended = subprocess.run([sys.executable, "-I", "-W", "always::ResourceWarning", "-c", SCRIPT, str(ROOT / "helper"),
                            str(tmp_path / "s"), str(turns)], capture_output=True, text=True, timeout=60)
    assert (ended.returncode, ended.stdout) == (0, "closed\n"), ended.stderr       # the client saw its connection end
    assert "Exception ignored" not in ended.stderr and "ResourceWarning" not in ended.stderr, ended.stderr
    assert ended.stderr == ""
