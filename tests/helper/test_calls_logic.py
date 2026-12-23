"""The calls listener without D-Bus: the wire format, the state, which command fits which calls, the socket and the
microphone's stream (helper/iosstudio/calls/). No gi, so this runs with nothing but pytest."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import stat

import pytest

from iosstudio.calls import commands, mic, protocol, server, times
from iosstudio.calls.lists import Lists
from iosstudio.calls.model import State
from iosstudio.calls.popup import Popup
from iosstudio.calls.protocol import Refused, clean_text
from iosstudio.calls.tasks import Tasks
from support.calls import IPHONE, stream

AG = "/org/pipewire/Telephony/ag1"


# ---------------------------------------------------------------- text and numbers

@pytest.mark.parametrize("raw, shown", [
    ("+37499000000", "+37499000000"),
    ("Anna\u00a0\n\tMaria  K.", "Anna Maria K."),
    ("\u202e\u2066evil\u2069\u200b\ufeff", "evil"),
    ("a\x00b\x1b[31m\x7f\x9bc", "ab[31mc"),
    ("\ud800x\ue000", "x"),
    ("Արթուր 👋", "Արթուր 👋"),
    ("9" * 1000, "9" * 80),
    ("\x00" * 100_000 + "x", ""),
    (None, ""), (12, ""), (["x"], ""),
    ("\u3164", ""), ("\u115f\u1160\uffa0", ""), ("\u2800 \u2800", ""), ("\U0001d159", ""), ("A\u3164B", "A B"),      # nothing to see
    ("\u0301\ufe0f\u034f", ""), (" \u0301x", "x"), ("e" + "\u0301" * 500 + "x", "e" + "\u0301" * 6 + "x"),               # accents
    ("❤️ Mom", "❤️ Mom"), ("မျှို့", "မျှို့"), ("नि\u0301", "नि\u0301"),
])
def test_clean_text(raw, shown):
    assert clean_text(raw) == shown


@pytest.mark.parametrize("raw, number", [
    ("+1 (415) 555-01.23", "+14155550123"), ("*100#", "*100#"), ("112", "112"), ("1" * 40, "1" * 40),
    ("1" * 41, None), ("", None), ("+", None), ("*#", None), ("12a", None), ("1;ATD2", None), ("1\r\nAT+CHUP", None),
    ("٣٤", None), (112, None), (None, None), ("1" + " " * 500, None),
])
def test_dial_number(raw, number):
    assert protocol.dial_number(raw) == number


@pytest.mark.parametrize("raw, ok", [("0", True), ("0123456789*#", True), ("1" * 32, True), ("1" * 33, False), ("", False),
                                     ("1\n", False), ("A", False), ("+", False), (5, False), (None, False)])
def test_tones(raw, ok):
    assert protocol.tones(raw) == (raw if ok else None)


def test_the_longest_state_fits_one_line():
    state = State()
    for p in range(1, protocol.MAX_PHONES + 3):
        phone = state.add_phone(f"/t/ag{p}")
        if phone:
            phone.name = clean_text("\U0001f468" * 200)
    for c in range(1, protocol.MAX_CALLS + 3):
        state.add_call(f"/t/ag1/call{c}", {"State": "incoming", "Name": "\U0001f468" * 200, "LineIdentification": '"' * 200})
    for call in state.calls.values():
        call.photo = "/run/user/1000/ios-studio/call-photos/" + "0" * 40 + ".jpg"
    assert len(state.phones) == protocol.MAX_PHONES and len(state.calls) == protocol.MAX_CALLS
    assert len(protocol.encode({"event": "state", "seq": 1 << 60, **state.public()})) < protocol.MAX_LINE


# ---------------------------------------------------------------- the state

def test_since_is_kept_over_hold_and_unknown_when_late():
    clock = iter([100.0, 200.0, 300.0, 400.0, 500.0])
    state = State(now=lambda: next(clock))
    state.add_phone(AG)
    call = state.add_call(f"{AG}/call1", {"State": "incoming"})
    assert call.since is None
    state.update_call(call.path, {"State": "active"})
    assert call.since == 200.0
    state.update_call(call.path, {"State": "held"})
    state.update_call(call.path, {"State": "active"})
    assert call.since == 200.0
    assert state.add_call(f"{AG}/call2", {"State": "held"}, live=False).since is None


def test_a_contact_replaces_the_networks_name_and_keeps_the_id():
    state = State()
    state.add_phone(AG)
    call = state.add_call(f"{AG}/call1", {"State": "incoming", "Name": "ANNA P"})
    first = call.public()
    assert (first["name"], first["photo"], state.public()["contacts"]) == ("ANNA P", "", "off")
    assert state.set_contact(call, "Anna\u202e Petrosyan", "/x.jpg") and not state.set_contact(call, "Anna Petrosyan", "/x.jpg")
    state.update_call(call.path, {"Name": "ANNA P."})               # the network's comes later: the contact stays
    assert call.public() == {**first, "name": "Anna Petrosyan", "photo": "/x.jpg"}
    assert state.set_contact(call, "") and call.public() == {**first, "name": "ANNA P."}


def test_unknown_states_and_types_are_ignored():
    state = State()
    phone = state.add_phone(AG)
    assert state.add_call(f"{AG}/call1", {"State": "exploding"}) is None
    assert state.add_call("/elsewhere/call1", {"State": "incoming"}) is None
    call = state.add_call(f"{AG}/call1", {"State": "incoming", "LineIdentification": 5, "Name": None})
    assert not state.update_call(call.path, {"State": "exploding"}) and call.state == "incoming"
    assert state.sync_calls(phone, {}, live=True) and not state.calls


def test_ids_differ_between_listeners():
    ids = set()
    for _ in range(8):
        state = State()
        state.add_phone(AG)
        ids.add(state.add_call(f"{AG}/call1", {"State": "incoming"}).id)
    assert len(ids) > 1


# ---------------------------------------------------------------- commands

class Phone:
    """The backend: records what would reach the iPhone."""

    def __init__(self):
        self.sent = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def _do(self, *what):
        self.sent.append(what)
        await self.gate.wait()

    async def answer(self, call): await self._do("answer", call.path[-5:])
    async def hangup(self, call): await self._do("hangup", call.path[-5:])
    async def hold_and_answer(self, phone): await self._do("hold_and_answer")
    async def swap(self, phone): await self._do("swap")
    async def tone(self, phone, tone): await self._do("tone", tone)
    async def dial(self, phone, number): await self._do("dial", number)


def setup(*states):
    async def nothing(_value):
        pass
    state, phone = State(), Phone()
    state.add_phone(AG)
    calls = [state.add_call(f"{AG}/call{i}", {"State": s}) for i, s in enumerate(states, 1)]
    return state, phone, commands.Commands(state, phone, nothing, nothing, Lists(None, nothing).handlers), calls


def code(reply):
    return "ok" if reply["ok"] else reply["error"]["code"]


@pytest.mark.parametrize("states, cmd, which, result, sent", [
    # answer
    (["incoming"], "answer", 0, "ok", [("answer", "call1")]),
    (["active", "waiting"], "answer", 1, "ok", [("hold_and_answer",)]),
    (["held", "waiting"], "answer", 1, "ok", [("swap",)]),
    (["waiting"], "answer", 0, "call-changed", []),
    (["active"], "answer", 0, "call-changed", []),
    (["held"], "answer", 0, "call-changed", []),
    # hangup: PipeWire sends AT+CHUP, or AT+CHLD=1 with a held call, or AT+CHLD=0 for a held or waiting one
    (["incoming"], "hangup", 0, "ok", [("hangup", "call1")]),
    (["dialing"], "hangup", 0, "ok", [("hangup", "call1")]),
    (["active", "held"], "hangup", 0, "ok", [("hangup", "call1")]),
    (["active", "held"], "hangup", 1, "ok", [("hangup", "call2")]),
    (["active", "waiting"], "hangup", 0, "ok", [("hangup", "call1")]),
    (["active", "waiting"], "hangup", 1, "ok", [("hangup", "call2")]),
    (["active", "held", "waiting"], "hangup", 0, "call-changed", []),   # would answer the waiting one
    (["active", "held", "waiting"], "hangup", 1, "call-changed", []),   # would decline the waiting one
    (["active", "held", "waiting"], "hangup", 2, "ok", [("hangup", "call3")]),
    (["held", "incoming"], "hangup", 1, "call-changed", []),            # would answer it
])
def test_answer_and_hangup(states, cmd, which, result, sent):
    async def run():
        _, phone, cmds, calls = setup(*states)
        reply = await cmds.run({"id": 7, "cmd": cmd, "call": calls[which].id})
        assert (reply["id"], code(reply), phone.sent) == (7, result, sent)
    asyncio.run(run())


@pytest.mark.parametrize("states, result", [
    (["active", "held"], "ok"), (["held"], "ok"), (["active"], "call-changed"), ([], "call-gone"),
    (["active", "waiting"], "call-changed"), (["active", "held", "waiting"], "call-changed"),
])
def test_swap(states, result):
    async def run():
        state, phone, cmds, _ = setup(*states)
        assert code(await cmds.run({"id": 1, "cmd": "swap", "phone": state.phones[AG].id})) == result
        assert phone.sent == ([("swap",)] if result == "ok" else [])
    asyncio.run(run())


@pytest.mark.parametrize("states, result", [
    ([], "ok"), (["active"], "ok"), (["incoming"], "call-changed"), (["active", "waiting"], "call-changed"),
    (["dialing"], "call-changed"), (["active", "held"], "call-changed"),
])
def test_dial(states, result):
    async def run():
        state, phone, cmds, _ = setup(*states)
        msg = {"id": 1, "cmd": "dial", "phone": state.phones[AG].id, "number": "112"}
        assert [code(await cmds.run(msg)) for _ in range(2)] == [result] * 2
        assert phone.sent == ([("dial", "112")] if result == "ok" else [])     # a double click dials once
    asyncio.run(run())


@pytest.mark.parametrize("msg", [
    {}, {"cmd": 5}, {"cmd": ["answer"]}, {"cmd": "explode"}, {"cmd": "answer"}, {"cmd": "answer", "call": {"a": 1}},
    {"cmd": "hangup", "call": None}, {"cmd": "swap"}, {"cmd": "mute"}, {"cmd": "mute", "on": 1}, {"cmd": "mute", "on": "yes"},
    {"cmd": "sound"}, {"cmd": "sound", "where": "moon"}, {"cmd": "sound", "where": []}, {"cmd": "tones", "tones": "x"},
    {"cmd": "dial", "number": "1"}, {"cmd": "book-switch"}, {"cmd": "book-switch", "on": 1},
])
def test_malformed_commands(msg):
    async def run():
        _, phone, cmds, _ = setup("active")
        reply = await cmds.run({"id": 5, **msg})
        assert code(reply) == "bad-args" and reply["id"] == 5 and phone.sent == []
    asyncio.run(run())


@pytest.mark.parametrize("value, good", [
    (0, True), (-5, True), ("x" * 64, True), ("é", True), ((1 << 63) - 1, True),
    (None, False), ({"not": "an id"}, False), (True, False), (1.5, False), ("x" * 65, False), ("\ud800", False), (1 << 63, False),
    (int("9" * 4000), False)])
def test_ids(value, good):
    """Whatever comes, the client gets an answer that can be sent."""
    async def run():
        _, phone, cmds, [call] = setup("active")
        reply = await cmds.run(json.loads(json.dumps({"id": value, "cmd": "hangup", "call": call.id})))
        assert (code(reply), reply["id"], len(phone.sent)) == (("ok", value, 1) if good else ("bad-args", None, 0))
        assert len(protocol.encode(reply)) < 300
    asyncio.run(run())


OTHER = {"id": 2, "cmd": "dial", "number": "222"}


def test_one_dial_at_a_time():
    """111 and then 222, before the first call shows up: only the first one is sent."""
    async def run():
        state, phone, cmds, _ = setup()
        ag = state.phones[AG].id
        phone.gate.clear()
        first, again = (asyncio.ensure_future(cmds.run({"id": 1, "cmd": "dial", "phone": ag, "number": "1 11"})) for _ in range(2))
        await asyncio.sleep(0)
        assert code(await cmds.run({**OTHER, "phone": ag})) == "call-changed"      # the iPhone hasn't answered yet
        phone.gate.set()
        assert code(await first) == code(await again) == "ok"
        assert code(await cmds.run({**OTHER, "phone": ag})) == "call-changed"      # it took the number, no call yet
        state.add_call(f"{AG}/call1", {"State": "incoming"})
        state.remove_call(f"{AG}/call1")
        assert code(await cmds.run({**OTHER, "phone": ag})) == "call-changed"      # that call was somebody else's
        state.add_call(f"{AG}/call2", {"State": "dialing"})
        state.remove_call(f"{AG}/call2")
        assert code(await cmds.run({**OTHER, "phone": ag})) == "ok" and phone.sent == [("dial", "111"), ("dial", "222")]
    asyncio.run(run())


def test_a_dial_that_fails_or_whose_iphone_goes_is_over():
    async def run():
        state, phone, cmds, _ = setup()
        ag = state.phones[AG].id

        async def refuse(_phone, number):
            phone.sent.append(number)
            raise Refused("failed", "x")
        good, phone.dial = phone.dial, refuse
        assert code(await cmds.run({"id": 1, "cmd": "dial", "phone": ag, "number": "111"})) == "failed"
        phone.dial = good
        assert code(await cmds.run({**OTHER, "phone": ag})) == "ok"
        state.add_phone(AG)                                    # it connected again
        assert code(await cmds.run({"id": 1, "cmd": "dial", "phone": state.phones[AG].id, "number": "333"})) == "ok"
        assert phone.sent == ["111", ("dial", "222"), ("dial", "333")]
    asyncio.run(run())


def test_a_call_that_never_shows_up_is_waited_for_10_seconds(monkeypatch):
    async def run():
        state, phone, cmds, _ = setup()
        now = [100.0]
        monkeypatch.setattr(commands.time, "monotonic", lambda: now[0])
        ag = state.phones[AG].id
        await cmds.run({"id": 1, "cmd": "dial", "phone": ag, "number": "111"})
        now[0] += protocol.PHONE_TIMEOUT - 0.1
        assert code(await cmds.run({**OTHER, "phone": ag})) == "call-changed"
        now[0] += 0.2
        assert code(await cmds.run({**OTHER, "phone": ag})) == "ok"
        monkeypatch.undo()
    asyncio.run(run())


@pytest.mark.parametrize("calls, hidden", [(["1", "gone"], {"1"}), ([], set()), ("1", None), ([1], None), (["x"] * 99, None), (None, None)])
def test_hide(calls, hidden):
    async def run():
        state, phone, cmds, [call] = setup("active")
        popup = Popup(None, None, None)
        popup.update(frozenset([call.id]))
        cmds._others.update(popup.handlers)
        named = [call.id if c == "1" else c for c in calls] if isinstance(calls, list) else calls
        reply = await cmds.run({"id": 1, "cmd": "hide", "calls": named})
        assert (code(reply), popup.hidden) == ("bad-args" if hidden is None else "ok", {call.id} if hidden else set())
        popup.update(frozenset())
        assert not popup.hidden                                # over with the call
    asyncio.run(run())


# ---------------------------------------------------------------- the start of a call, over a restart

def test_start_times_belong_to_one_pipewire(tmp_path):
    def since(source, path, state="active", now=2000.0):
        phones = State(times=times.load(tmp_path), source=source, now=lambda: now)
        phone = phones.add_phone(AG, IPHONE)
        phones.sync_calls(phone, {path: {"State": state}}, live=False)
        return phones.calls[path].since
    times.save(tmp_path, ":1.7", {AG + "/call1": 1000.0})
    assert since(":1.7", AG + "/call1") == 1000.0 and since(":1.7", AG + "/call1", "held") == 1000.0
    assert since(":1.8", AG + "/call1") is None                # PipeWire started again: another call
    assert since(":1.7", AG + "/call2") is None and since(":1.7", AG + "/call1", "incoming") is None
    assert since(":1.7", AG + "/call1", now=900.0) is None     # the clock was set back
    assert (tmp_path / "call-times.json").stat().st_mode & 0o777 == 0o600
    times.save(tmp_path, ":1.7", {})
    assert not list(tmp_path.iterdir()) and times.load(tmp_path) == {}


@pytest.mark.parametrize("text", ["", "[]", '{"source": 1, "since": {}}', '{"source": "a", "since": []}',
                                  '{"source": "a", "since": {"/x": "1", "/y": NaN}}'])
def test_start_times_that_cant_be_read(tmp_path, text):
    (tmp_path / "call-times.json").write_text(text)
    assert times.load(tmp_path) == {}


# ---------------------------------------------------------------- background tasks

def test_what_comes_after_a_task_also_comes_after_one_that_never_began(caplog):
    async def run():
        tasks, over = Tasks(), []

        async def work(fail=False):
            if fail:
                raise ValueError("+14155550118")
            await asyncio.Event().wait()
        tasks.start(work(), lambda t: over.append(t.cancelled())).cancel()
        tasks.start(work(True), lambda t: over.append(t.cancelled()))
        await asyncio.sleep(0.01)
        assert over == [True, False] and not tasks
        tasks.start(work(), lambda t: tasks.start(work()) if len(over) < 3 and not over.append(1) else None)
        await tasks.stop()
        assert not tasks and len(over) == 3
    asyncio.run(run())
    assert "ValueError at test_calls_logic.py" in caplog.text and "4155550118" not in caplog.text


def test_clicks_while_the_first_is_on_its_way_share_it():
    async def run():
        state, phone, cmds, [call] = setup("active")
        phone.gate.clear()
        clicks = [asyncio.ensure_future(cmds.run({"id": 1, "cmd": "hangup", "call": call.id})) for _ in range(5)]
        await asyncio.sleep(0)
        clicks[0].cancel()                 # that client went away: the others still get their answer
        phone.gate.set()
        replies = await asyncio.gather(*clicks[1:])
        assert all(r["ok"] for r in replies) and phone.sent == [("hangup", "call1")]
        assert code(await cmds.run({"id": 1, "cmd": "hangup", "call": call.id})) == "ok" and len(phone.sent) == 1
        state.remove_call(call.path)
        assert code(await cmds.run({"id": 1, "cmd": "hangup", "call": call.id})) == "call-gone"
        assert not cmds._running
    asyncio.run(run())


def test_a_failed_command_can_be_sent_again():
    async def run():
        _, phone, cmds, [call] = setup("incoming")

        async def fail(_call):
            phone.sent.append("failed")
            raise Refused("timeout", "x")
        good, phone.answer = phone.answer, fail
        assert code(await cmds.run({"id": 1, "cmd": "answer", "call": call.id})) == "timeout"
        phone.answer = good
        assert code(await cmds.run({"id": 1, "cmd": "answer", "call": call.id})) == "ok"
        assert phone.sent == ["failed", ("answer", "call1")]
    asyncio.run(run())


def test_tones_stop_when_the_call_ends():
    async def run():
        state, phone, cmds, [call] = setup("active")
        phone.gate.clear()
        task = asyncio.ensure_future(cmds.run({"id": 1, "cmd": "tones", "phone": call.phone.id, "tones": "123"}))
        while not phone.sent:
            await asyncio.sleep(0)
        state.remove_call(call.path)
        phone.gate.set()
        assert code(await task) == "call-gone" and phone.sent == [("tone", "1")]
    asyncio.run(run())


# ---------------------------------------------------------------- the socket

@pytest.fixture
def served(tmp_path):
    """run(test): `test(server, connect)` with a server that echoes a command's `n` after its `gate`."""
    def run(test, handle=None):
        async def main():
            async def echo(msg, _client):
                return {"id": msg.get("id"), "ok": True}
            srv = server.Server(tmp_path / "s", lambda: {"calls": []}, handle or echo)

            async def connect():
                return await asyncio.open_unix_connection(str(srv.path), limit=1 << 20)
            await srv.start()
            try:
                await test(srv, connect)
            finally:
                await srv.stop()
            assert not srv.clients and not srv.tasks and not srv.path.exists()
        asyncio.run(main())
    return run


async def closed(reader):
    with pytest.raises((asyncio.IncompleteReadError, ConnectionResetError)):
        async with asyncio.timeout(10):
            while True:
                await reader.readuntil(b"\n")


def test_folder_and_socket_are_private(served, tmp_path):
    os.chmod(tmp_path, 0o755)

    async def test(srv, connect):
        assert stat.S_IMODE(os.stat(tmp_path).st_mode) == 0o700
        assert stat.S_IMODE(os.stat(srv.path).st_mode) == 0o600
        reader, writer = await connect()
        assert json.loads(await reader.readline()) == {"event": "state", "seq": 0, "calls": []}
        srv.state = lambda: {"calls": [], "muted": True}       # a line goes out when the state changed (test_calls_state_lines.py)
        srv.push()
        assert json.loads(await reader.readline())["seq"] == 1
        writer.write(b'{"id":1}\n{"id":"b"}\n')
        assert [json.loads(await reader.readline())["id"] for _ in range(2)] == [1, "b"]
        writer.close()
    served(test)


def test_another_users_process_is_refused(served, monkeypatch):
    monkeypatch.setattr(server, "peer", lambda _sock: (1, os.getuid() + 1))

    async def test(srv, connect):
        reader, _ = await connect()
        await closed(reader)
        assert not srv.clients
    served(test)


def test_a_runtime_folder_that_is_a_link_is_refused(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with pytest.raises(PermissionError):
        server.prepare_dir(tmp_path / "link")


@pytest.mark.parametrize("data", [b"not json\n", b"[1]\n", b"\xff\xfe\n", b"\n", b"{" * 5000 + b"\n",
                                  b'{"a":"' + b"x" * protocol.MAX_LINE + b'"}\n', b"x" * protocol.MAX_LINE])
def test_malformed_and_long_lines_disconnect(served, data):
    async def test(srv, connect):
        reader, writer = await connect()
        writer.write(data)
        await closed(reader)
        assert not srv.clients
    served(test)


def test_eight_clients_and_places_for_one_command(served, monkeypatch):
    """The ninth can say one thing, soon, and is then disconnected: the helper always gets through."""
    async def slow(msg, _client):
        await asyncio.sleep(msg["n"])
        return {"id": msg["id"], "ok": True}

    async def test(srv, connect):
        monkeypatch.setattr(server, "KEPT_TIME", 0.2)
        writers = []
        for _ in range(protocol.MAX_CLIENTS):
            reader, writer = await connect()
            await reader.readline()
            writers.append(writer)
        for _ in range(3):
            reader, writer = await connect()
            writer.write(b'{"id":1,"n":0.4}\n')
            assert [json.loads(line).get("id") for line in (await reader.read()).splitlines()] == [None, 1]     # to its end
        idle = [await connect() for _ in range(server.KEPT)]
        refused, _ = await connect()
        await closed(refused)
        for reader, _ in idle:
            await closed(reader)
        reader, writer = await connect()
        writer.write(b'{"id":1,"n":0}\n{"id":2,"n":0}\n')
        await closed(reader)
        writers[0].close()
        while len(srv.clients) == protocol.MAX_CLIENTS:
            await asyncio.sleep(0)
        reader, _ = await connect()
        await asyncio.sleep(0.3)
        assert await reader.readline() and len(srv.clients) == protocol.MAX_CLIENTS
    served(test, slow)


def test_a_flood_of_commands_disconnects(served):
    async def never(_msg, _client):
        await asyncio.Event().wait()

    async def test(srv, connect):
        reader, writer = await connect()
        writer.write(b"{}\n" * (server.MAX_PENDING + 1))
        await closed(reader)
        assert len(srv.tasks) <= server.MAX_PENDING
    served(test, never)


def test_a_client_that_doesnt_read_is_disconnected(served):
    async def test(srv, connect):
        sock = socket.socket(socket.AF_UNIX)
        sock.setblocking(False)
        await asyncio.get_running_loop().sock_connect(sock, str(srv.path))
        while not srv.clients:
            await asyncio.sleep(0)
        for n in range(1000):
            srv.state = lambda: {"calls": ["x" * 8000, n]}      # a new one each time: a state that didn't change isn't sent
            srv.push()
            if not srv.clients:
                break
            await asyncio.sleep(0)
        assert not srv.clients
        sock.close()
    served(test)


# ---------------------------------------------------------------- the microphone's stream

def dump(*objects) -> bytes:
    return json.dumps(objects).encode()


def seen(*arrays) -> dict:
    streams = {}
    for array in arrays:
        mic.take(streams, dump(*array))
    return {s.id: (s.address, s.soft, s.locked, s.mute) for s in streams.values()}


def test_only_the_calls_own_stream_counts():
    assert seen([stream(1), stream(2, address="11:22:33:44:55:66"), stream(3, media_class="Stream/Output/Audio"),
                 stream(4, profile="a2dp-sink"), stream(5, address=IPHONE.lower(), muted=True), stream(6, user_mute=True),
                 {"id": 7, "type": "PipeWire:Interface:Node", "info": None}, {"id": 8}]) == {
        1: (IPHONE, False, False, False), 2: ("11:22:33:44:55:66", False, False, False), 5: (IPHONE, True, True, False),
        6: (IPHONE, False, False, True)}


def test_a_stream_is_followed_through_its_changes():
    """pw-dump --monitor prints only the part of an object that changed."""
    changed = {"id": 1, "type": "PipeWire:Interface:Node", "info": {"change-mask": ["params"], "params": {
        "Props": [{"mute": True, "softMute": True, "params": ["channelmix.lock-volumes", False]}]}}}
    state = {"id": 1, "type": "PipeWire:Interface:Node", "info": {"change-mask": ["state"], "state": "running"}}
    other = {"id": 9, "type": "PipeWire:Interface:Client", "info": {"props": {}}}
    assert seen([stream(1)], [changed], [state], [other]) == {1: (IPHONE, True, False, True)}
    assert seen([stream(1)], [{"id": 1, "info": None}]) == {}


@pytest.mark.parametrize("out", [b"", b"nope", b"{"])
def test_unreadable_dump(out):
    with pytest.raises(mic.MicError):
        mic.take({}, out)


def test_a_tool_that_cant_be_started_or_fails():
    """Under the real time limit: a tool that ends only has to end, however long this computer takes to start it."""
    with pytest.raises(mic.MicError, match="can't be started"):
        asyncio.run(mic.run_tool("/nonexistent/pw-dump"))
    with pytest.raises(mic.MicError, match="failed"):
        asyncio.run(mic.run_tool("false"))


def test_a_tool_that_hangs_is_killed(monkeypatch):
    """The short limit is for this one alone: it never ends, so any limit is one that it reaches."""
    started, real = [], asyncio.create_subprocess_exec

    async def start(*args, **kwargs):
        started.append(await real(*args, **kwargs))
        return started[-1]
    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    monkeypatch.setattr(mic, "TOOL_TIMEOUT", 0.1)
    with pytest.raises(mic.MicError, match="didn't answer"):
        asyncio.run(mic.run_tool("sleep", "600"))
    assert [tool.returncode for tool in started] == [-signal.SIGKILL]   # ended, and taken away
