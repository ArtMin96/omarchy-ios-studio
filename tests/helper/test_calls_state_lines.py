"""A state line goes out when the state changed, and only then (helper/iosstudio/calls/server.py: push). The listener
calls push() after every event, and many events change nothing that a client sees: the sound that is about to come, the
iPhone that answers the same as a minute ago. Each such line made every client parse it and work through its bindings.

`seq` counts the states that went out, and it is the same number for everybody: the listener asks the popup which state
it shows (ping), and that answer is only worth something when every client was sent the state with the newest number."""
from __future__ import annotations

import asyncio
import json

import pytest

from iosstudio.calls import server


@pytest.fixture
def served(tmp_path):
    """run(test): `test(srv, state, connect)` with a server whose state is the dict `state`."""
    def run(test):
        async def main():
            state = {"calls": [], "muted": False}

            async def echo(msg, _client):
                return {"id": msg.get("id"), "ok": True}
            srv = server.Server(tmp_path / "s", lambda: {**state, "calls": list(state["calls"])}, echo)

            async def connect():
                return await asyncio.open_unix_connection(str(srv.path))
            await srv.start()
            try:
                async with asyncio.timeout(30):
                    await test(srv, state, connect)
            finally:
                await srv.stop()
        asyncio.run(main())
    return run


async def line(reader) -> dict:
    return json.loads(await reader.readline())


async def lines_so_far(reader, writer) -> list[dict]:
    """Every line that was sent to this client before now: a command is answered after them, in the order they went
    out, so its answer is the end of them. Nothing is waited for that might not come."""
    writer.write(b'{"id":"mark"}\n')
    got = []
    while (msg := await line(reader)).get("id") != "mark":
        got.append(msg)
    return got


def test_a_push_that_changes_nothing_sends_nothing(served):
    async def test(srv, state, connect):
        reader, writer = await connect()
        assert await line(reader) == {"event": "state", "seq": 0, "calls": [], "muted": False}
        for _ in range(3):
            srv.push()
        assert await lines_so_far(reader, writer) == [] and srv.seq == 0
        state["muted"] = True
        for _ in range(3):
            srv.push()
        assert await lines_so_far(reader, writer) == [{"event": "state", "seq": 1, "calls": [], "muted": True}]
        state["muted"] = False                                  # back to what it was before: that is a change too
        srv.push()
        assert await lines_so_far(reader, writer) == [{"event": "state", "seq": 2, "calls": [], "muted": False}]
        writer.close()
    served(test)


def test_a_new_client_gets_the_state_though_nothing_changed(served):
    async def test(srv, state, connect):
        first = await connect()
        assert (await line(first[0]))["seq"] == 0
        state["calls"].append({"id": "c1"})
        srv.push()
        assert (await line(first[0]))["seq"] == 1
        second = await connect()
        assert await line(second[0]) == {"event": "state", "seq": 1, "calls": [{"id": "c1"}], "muted": False}
        assert await lines_so_far(*first) == []                 # the one who was there has it already
        srv.push()
        assert await lines_so_far(*first) == [] and await lines_so_far(*second) == []
        for _reader, writer in (first, second):
            writer.close()
    served(test)


def test_a_client_that_comes_before_a_change_went_out_gets_it_once_and_so_do_the_others(served):
    """The state changes, and a client connects before the listener's push() ran. It gets the new state, under a new
    number, and the others get that line too: the next push() has nothing left to send to anybody."""
    async def test(srv, state, connect):
        first = await connect()
        assert (await line(first[0]))["seq"] == 0
        state["calls"].append({"id": "c1"})                     # and no push() yet
        second = await connect()
        new = {"event": "state", "seq": 1, "calls": [{"id": "c1"}], "muted": False}
        assert await line(second[0]) == new
        assert await lines_so_far(*first) == [new]
        srv.push()
        assert await lines_so_far(*first) == [] and await lines_so_far(*second) == [] and srv.seq == 1
        for _reader, writer in (first, second):
            writer.close()
    served(test)


def test_a_ping_names_the_state_that_its_client_was_sent(served):
    async def test(srv, state, connect):
        reader, writer = await connect()
        await line(reader)
        [client] = srv.clients
        for _ in range(4):
            srv.push()                                          # nothing changed: the number must not run ahead
        assert srv.ping(client.pid) == 0
        assert await lines_so_far(reader, writer) == [{"event": "ping"}]
        state["muted"] = True
        srv.push()
        assert srv.ping(client.pid) == 1
        assert await lines_so_far(reader, writer) == [{"event": "state", "seq": 1, "calls": [], "muted": True}, {"event": "ping"}]
        assert srv.ping(client.pid + 1) is None
        writer.close()
    served(test)
