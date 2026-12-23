"""The mute of a call (iosstudio.calls.mic) in process: which mute is the user's and which one WirePlumber brought along
from an earlier call, and what happens when PipeWire's tools are missing, crash, fail or print without end.

The first half has no process at all: the streams are put there by the test, and `pw-cli` is a function that keeps what
it was told. The second half runs the real Microphone against small programs named pw-dump and pw-cli in a folder of the
test."""
from __future__ import annotations

import asyncio
import logging
import os

import pytest

from iosstudio.calls import mic
from iosstudio.calls.model import State
from iosstudio.calls.protocol import Refused
from support import write_exe
from support.calls import IPHONE, WAIT

AG = "/org/pipewire/Telephony/ag1"
OTHER = "11:22:33:44:55:66"
CLEAR, KEEP = "{ mute: false }", "{ mute: true }"


class PipeWire(mic.Microphone):
    """PipeWire without its tools. `put()` is what pw-dump would report; what pw-cli is asked to set is kept in `sets`,
    and the stream takes it over as PipeWire does, unless it is `deaf` (nothing happens) or `broken` (pw-cli fails)."""

    def __init__(self, monkeypatch):
        super().__init__()
        self.sets: list[tuple[int, str]] = []
        self.deaf = self.broken = False
        self.followed = False
        monkeypatch.setattr(mic, "run_tool", self.tool)

    def follow(self, on: bool) -> None:
        self.followed = on
        if not on:
            self._streams = {}

    def put(self, *streams: mic.Stream) -> None:
        self._streams = {s.id: s for s in streams}
        self.on_change()

    def change(self, node: int, **values: bool) -> None:
        """A volume mixer, or WirePlumber."""
        for name, value in values.items():
            setattr(self._streams[node], name, value)
        self.on_change()

    async def tool(self, *argv: str) -> None:
        assert argv[:2] == ("pw-cli", "set-param") and argv[3] == "Props", argv
        node, value = int(argv[2]), argv[4]
        self.sets.append((node, value))
        if self.broken:
            raise mic.MicError("pw-cli failed")
        stream = self._streams.get(node)
        if self.deaf or stream is None:
            return
        if "lock-volumes" in value:
            stream.soft, stream.locked = "softMute: true" in value, '"channelmix.lock-volumes" true' in value
        else:
            stream.mute = "true" in value
        self.on_change()


class Scene:
    """One iPhone, its calls and the listener's Mute. `shown` is every `muted` that went out to the clients."""

    def __init__(self, monkeypatch, listed: bool | None = True):
        self.state = State()
        self.pipewire = PipeWire(monkeypatch)
        self.shown: list[bool] = []
        self.tasks: list[asyncio.Task] = []
        self.mute = mic.Mute(self.state, self.pipewire, lambda: self.shown.append(self.state.muted),
                             lambda coro: self.tasks.append(asyncio.ensure_future(coro)))
        self.phone = self.connect(listed)

    def connect(self, listed: bool | None = True, path: str = AG, address: str = IPHONE):
        phone = self.state.add_phone(path, address)
        phone.listed = listed
        self.mute.look()
        return phone

    def call(self, state: str = "incoming", live: bool = True, phone=None) -> None:
        phone = phone or self.phone
        self.state.add_call(f"{phone.path}/call{len(self.state.calls) + 1}", {"State": state}, live)
        self.mute.look()

    def end(self) -> None:
        self.state.calls.clear()
        self.mute.look()

    def sound(self, audio: bool, switching: bool = False, phone=None) -> None:
        phone = phone or self.phone
        phone.audio, phone.switching = audio, switching
        self.mute.look()

    async def settled(self) -> None:
        """Until everything Mute started by itself has ended."""
        while self.tasks:
            await self.tasks.pop(0)

    @property
    def sets(self) -> list[tuple[int, str]]:
        return self.pipewire.sets


def play(scene_test) -> None:
    asyncio.run(scene_test())


# ---------------------------------------------------------------- a mute that WirePlumber brought from an earlier call

def test_a_mute_from_an_earlier_call_is_taken_off_the_first_stream(monkeypatch, caplog):
    """WirePlumber put the mixer's mute of the call before on the new call's stream. Nobody muted this call."""
    async def run():
        s = Scene(monkeypatch)
        s.call("incoming")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True))
        await s.settled()
        assert s.sets == [(50, CLEAR)]
        assert s.state.muted is False and s.shown == []            # it never said "muted": the user is about to be heard
        s.pipewire.change(50, mute=True)                           # from here on a mixer's mute is the user's
        await s.settled()
        assert s.state.muted is True and s.sets == [(50, CLEAR)]
    with caplog.at_level(logging.INFO, logger="calls"):
        play(run)
    assert "earlier call" in caplog.text


def test_a_mixer_mute_while_it_rings_survives_the_new_stream_at_the_answer(monkeypatch):
    async def run():
        s = Scene(monkeypatch)
        s.call("incoming")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE))
        s.pipewire.change(50, mute=True)
        await s.settled()
        assert s.state.muted is True and s.sets == []
        next(iter(s.state.calls.values())).state = "active"
        s.sound(False, switching=True)                             # the gap at the answer
        s.pipewire.put()
        s.sound(True)
        s.pipewire.put(mic.Stream(51, IPHONE, mute=True))          # WirePlumber gave it what the user set while it rang
        await s.settled()
        assert s.state.muted is True and s.sets == []
        assert await s.mute.command(False) is None                 # and Unmute still ends it
        assert s.sets == [(51, CLEAR)] and s.state.muted is False
    play(run)


@pytest.mark.parametrize("how", ["the listener starts", "the iPhone connects", "the list of calls failed"])
def test_a_mute_that_is_found_in_the_middle_of_a_call_is_kept(monkeypatch, how):
    """Then nobody knows who set it, or when. It shows, and only the user ends it."""
    async def run():
        s = Scene(monkeypatch, listed=None)
        if how == "the iPhone connects":                           # another connection of an iPhone that was idle before
            s.phone.listed = True
            s.mute.look()
            s.state.remove_phone(AG)
            s.phone = s.connect(listed=None)
        s.phone.audio = True
        s.mute.look()
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True))
        assert s.shown == []                                       # whether there is a call isn't known yet
        s.phone.listed = how != "the list of calls failed"
        if s.phone.listed:
            s.call("active", live=False)
        s.mute.look()
        await s.settled()
        assert s.sets == [] and s.state.muted is True
    play(run)


def test_a_phone_whose_list_of_calls_failed_has_no_new_call(monkeypatch):
    """It was seen without a call, and then asking again failed: the call that shows up after may be an old one."""
    async def run():
        s = Scene(monkeypatch)
        s.phone.listed = False
        s.mute.look()
        s.phone.listed = True
        s.call("active", live=False)
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True))
        await s.settled()
        assert s.sets == [] and s.state.muted is True
    play(run)


def test_only_the_first_stream_of_a_call_counts_and_only_of_its_iphone(monkeypatch):
    async def run():
        s = Scene(monkeypatch)
        other = s.connect(listed=None, path="/org/pipewire/Telephony/ag2", address=OTHER)    # found in a call
        other.listed = True
        s.call("active", live=False, phone=other)
        s.sound(True, phone=other)
        s.call("incoming")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True), mic.Stream(60, OTHER, mute=True))
        await s.settled()
        assert s.sets == [(50, CLEAR)]
        assert s.state.muted is False                              # one of the two is open
        s.sound(False, switching=True)
        s.pipewire.put(mic.Stream(60, OTHER, mute=True))
        s.sound(True)
        s.pipewire.put(mic.Stream(51, IPHONE, mute=True), mic.Stream(60, OTHER, mute=True))   # not the first any more
        await s.settled()
        assert s.sets == [(50, CLEAR)] and s.state.muted is True
    play(run)


def test_a_call_that_ends_without_sound_here_leaves_nothing_behind(monkeypatch):
    """Its stream never came. A stream that shows up later, without a call, isn't a call's first one."""
    async def run():
        s = Scene(monkeypatch)
        s.call("incoming")
        s.end()
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True))
        await s.settled()
        assert s.sets == [] and s.state.muted is False             # no call: not ours to change, and nothing to show
        s.call("incoming")                                         # the next call finds that stream, as it is
        await s.settled()
        assert s.sets == [(50, CLEAR)] and s.state.muted is False
    play(run)


@pytest.mark.parametrize("fault", ["deaf", "broken"])
def test_the_earlier_mute_is_taken_off_once_and_shows_when_that_fails(monkeypatch, caplog, fault):
    """Never a second try: from the first one on, a mute on that stream counts as the user's."""
    async def run():
        monkeypatch.setattr(mic, "CONFIRM", 0)
        s = Scene(monkeypatch)
        setattr(s.pipewire, fault, True)
        s.call("incoming")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True))
        await s.settled()
        assert s.sets == [(50, CLEAR)]
        assert s.state.muted is True and s.shown == [True]         # what is true: the user isn't heard
        s.mute.look()
        s.pipewire.change(50, mute=True)
        await s.settled()
        assert s.sets == [(50, CLEAR)]
    play(run)
    assert ("not confirmed" if fault == "deaf" else "pw-cli failed") in caplog.text


def test_mute_before_the_first_stream_and_the_earlier_mute_goes_with_it(monkeypatch):
    """The user asked for Mute while the sound was on its way. The stream is muted our way, and when that ends, the
    mute of the earlier call isn't left on it."""
    async def run():
        s = Scene(monkeypatch)
        s.call("incoming")
        s.sound(False, switching=True)
        asked = asyncio.ensure_future(s.mute.command(True))
        await asyncio.sleep(0)
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, mute=True))
        await asked
        assert s.sets == [(50, mic.MUTE)] and s.state.muted is True
        s.end()                                                    # the sound link stays open for a moment
        await s.settled()
        assert s.sets == [(50, mic.MUTE), (50, mic.UNLOCK), (50, CLEAR)]
        assert s.state.muted is False and not s.pipewire._streams[50].mute
    play(run)


def test_a_mute_of_this_call_never_ends_by_itself(monkeypatch):
    """The other side of all of the above: a mixer's mute of this call is left alone when our own mute ends with the call."""
    async def run():
        s = Scene(monkeypatch)
        s.call("active")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE))
        s.pipewire.change(50, mute=True)
        await s.mute.command(True)
        s.pipewire.put(mic.Stream(51, IPHONE, mute=True))          # another sound link in the same call
        await s.settled()
        assert s.sets == [(50, mic.MUTE), (51, mic.MUTE)] and s.state.muted is True
        s.end()
        await s.settled()
        assert s.sets[2:] == [(51, mic.UNLOCK), (51, KEEP)]
    play(run)


# ---------------------------------------------------------------- PipeWire's answers that are errors

def test_a_mute_that_fails_half_way_is_taken_back(monkeypatch):
    """Two streams, and the second one can't be muted: the first isn't left muted behind an error."""
    async def run():
        s = Scene(monkeypatch)
        s.call("active")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE), mic.Stream(51, IPHONE))
        tool = s.pipewire.tool

        async def fails_on_51(*argv: str) -> None:
            if argv[2] == "51" and argv[4] == mic.MUTE:
                s.sets.append((51, argv[4]))
                raise mic.MicError("pw-cli failed")
            await tool(*argv)
        monkeypatch.setattr(mic, "run_tool", fails_on_51)
        with pytest.raises(Refused) as refused:
            await s.mute.command(True)
        assert refused.value.code == "mute-failed" and "Mute it on your iPhone" in refused.value.message
        assert s.sets == [(50, mic.MUTE), (51, mic.MUTE), (50, mic.UNLOCK), (50, CLEAR), (51, mic.UNLOCK), (51, CLEAR)]
        assert s.mute.wanted is False and s.state.muted is False
        assert not any(x.soft or x.locked or x.mute for x in s.pipewire._streams.values())
    play(run)


def test_a_mute_that_pipewire_never_confirms_is_taken_back(monkeypatch):
    """Also the part that PipeWire didn't report: pw-cli was told to mute, so the stream may be muted. Left like that, the
    user would be told "couldn't mute" and not be heard for the rest of the call."""
    async def run():
        monkeypatch.setattr(mic, "CONFIRM", 0)
        s = Scene(monkeypatch)
        s.pipewire.deaf = True
        s.call("active")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE))
        with pytest.raises(Refused) as refused:
            await s.mute.command(True)
        assert refused.value.code == "mute-failed"
        assert s.sets == [(50, mic.MUTE), (50, mic.UNLOCK), (50, CLEAR)] and s.mute.wanted is False
    play(run)


def test_an_unmute_that_pipewire_refuses_isnt_tried_in_a_loop(monkeypatch, caplog):
    """A mute that is left without a call, and pw-cli fails: one try, and the next one with the next thing that happens."""
    async def run():
        s = Scene(monkeypatch)
        s.pipewire.broken = True
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, soft=True, locked=True))
        for _ in range(5):
            if s.tasks:
                await s.tasks.pop(0)
        assert s.sets == [(50, mic.UNLOCK)] and not s.tasks
        s.pipewire.broken = False
        s.call("incoming")                                         # something happens: now it works
        await s.settled()
        assert s.sets[1:] == [(50, mic.UNLOCK), (50, CLEAR)] and s.state.muted is False
    play(run)
    assert caplog.text.count("mute: pw-cli failed") == 1


def test_an_unmute_that_fails_says_so_and_the_mute_stays(monkeypatch):
    async def run():
        s = Scene(monkeypatch)
        s.call("active")
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE))
        await s.mute.command(True)
        s.pipewire.broken = True
        with pytest.raises(Refused) as refused:
            await s.mute.command(False)
        assert refused.value.code == "mute-failed" and "couldn't unmute" in refused.value.message
        s.mute.look()
        assert s.state.muted is True                               # only ever what PipeWire reports
    play(run)


def test_while_the_list_of_calls_failed_a_mute_does_not_end(monkeypatch):
    """Not knowing whether there is a call counts as a call."""
    async def run():
        s = Scene(monkeypatch, listed=False)
        s.sound(True)
        s.pipewire.put(mic.Stream(50, IPHONE, soft=True, locked=True))     # of the listener before this one
        await s.settled()
        assert s.sets == [] and s.state.muted is True and s.mute.wanted is True
        s.phone.listed = True                                      # now it is known: no call
        s.mute.look()
        await s.settled()
        assert s.sets == [(50, mic.UNLOCK), (50, CLEAR)] and s.state.muted is False
    play(run)


# ---------------------------------------------------------------- the real Microphone and tools that misbehave

ARRAY = ('[\n  {\n    "id": 50, "type": "PipeWire:Interface:Node", "info": {"props": {"api.bluez5.address": "%s", '
         '"api.bluez5.profile": "headset-audio-gateway", "media.class": "Stream/Input/Audio"}, "params": {"Props": '
         '[{"mute": false, "softMute": false, "params": ["channelmix.lock-volumes", false]}]}}\n  }\n]\n' % IPHONE)


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """A folder that is the whole PATH: `tools("pw-dump", script)` puts a program there."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log"))
    monkeypatch.setattr(mic, "AGAIN", (0, 0, 0))

    def add(name: str, script: str) -> None:
        write_exe(folder / name, "#!/bin/sh\n" + script)
    add.log = lambda: (tmp_path / "log").read_text().splitlines() if (tmp_path / "log").exists() else []
    return add


def watched(microphone: mic.Microphone) -> asyncio.Task:
    microphone.follow(True)
    return microphone._watching


def test_without_pipewires_tools_mute_says_that_it_cant(monkeypatch, tools, caplog):
    """No pw-dump and no pw-cli on this computer: an answer for the user, and the listener goes on."""
    async def run():
        monkeypatch.setattr(mic, "CONFIRM", 0)
        state, microphone = State(), mic.Microphone()
        mute = mic.Mute(state, microphone, lambda: None, asyncio.ensure_future)
        phone = state.add_phone(AG, IPHONE)
        phone.listed = phone.audio = True
        state.add_call(AG + "/call1", {"State": "active"})
        mute.look()
        async with asyncio.timeout(WAIT):
            await microphone._watching                             # it gave up, after trying again
        with pytest.raises(Refused) as refused:
            await mute.command(True)
        assert refused.value.code == "mute-failed" and "Mute it on your iPhone" in refused.value.message
        assert state.muted is False and mute.wanted is False
        await microphone.stop()
    play(run)
    assert caplog.text.count("pw-dump can't be started") == len(mic.AGAIN) + 1


def test_pw_cli_that_is_missing_or_fails(tools):
    async def run():
        microphone, stream = mic.Microphone(), mic.Stream(50, IPHONE)
        with pytest.raises(mic.MicError, match="pw-cli can't be started"):
            await microphone.mute(stream)
        tools("pw-cli", 'echo "$*" >> "$FAKE_LOG"\nexit 1\n')
        with pytest.raises(mic.MicError, match="pw-cli failed"):
            await microphone.unmute(mic.Stream(50, IPHONE, soft=True, mute=True), own=False)
    play(run)
    assert tools.log() == [f"set-param 50 Props {mic.UNLOCK}"]     # the first step failed: no second one


def test_what_pw_cli_is_told(tools):
    """The words of the real commands, as PipeWire gets them."""
    async def run():
        tools("pw-cli", 'echo "$*" >> "$FAKE_LOG"\n')
        microphone = mic.Microphone()
        await microphone.mute(mic.Stream(50, IPHONE))
        await microphone.unmute(mic.Stream(50, IPHONE, soft=True, locked=True, mute=True), own=False)
        await microphone.unmute(mic.Stream(51, IPHONE, mute=True), own=True)
    play(run)
    assert tools.log() == [
        'set-param 50 Props { softMute: true, params: [ "channelmix.lock-volumes" true ] }',
        'set-param 50 Props { params: [ "channelmix.lock-volumes" false ], softMute: false }',
        "set-param 50 Props { mute: true }",
        "set-param 51 Props { mute: false }"]


def test_pw_dump_that_keeps_crashing_is_started_again_a_few_times(tools, caplog):
    """In one call: AGAIN says how often. What it reported last counts until then, and after."""
    async def run():
        tools("pw-dump", 'echo "$*" >> "$FAKE_LOG"\n/bin/cat <<\'EOF\'\n' + ARRAY + "EOF\nexit 1\n")
        microphone, changes = mic.Microphone(), []
        microphone.on_change = lambda: changes.append(len(microphone.streams([IPHONE])))
        async with asyncio.timeout(WAIT):
            await watched(microphone)
        assert changes == [1] * (len(mic.AGAIN) + 1)
        assert [s.id for s in microphone.streams([IPHONE.lower()])] == [50]
        microphone.follow(True)                                    # the same call: not once more
        await microphone.stop()
        assert microphone.streams([IPHONE]) == []
    play(run)
    assert tools.log() == ["-N -m"] * (len(mic.AGAIN) + 1)
    assert caplog.text.count("pw-dump ended") == len(mic.AGAIN) + 1


def test_pw_dump_is_started_again_with_the_next_sound_link(tools):
    async def run():
        tools("pw-dump", 'echo "$*" >> "$FAKE_LOG"\n')
        microphone = mic.Microphone()
        async with asyncio.timeout(WAIT):
            await watched(microphone)
            microphone.follow(False)
            await watched(microphone)
        await microphone.stop()
    play(run)
    assert len(tools.log()) == 2 * (len(mic.AGAIN) + 1)


@pytest.mark.parametrize("output, said", [("exec /bin/cat /dev/zero", "printed too much"),
                                          ("echo nope; echo ]; exec /bin/sleep 600", "can't be read")])
def test_pw_dump_that_prints_without_end_or_nonsense_is_ended(tools, tmp_path, monkeypatch, output, said):
    """At most MAX_DUMP bytes are kept of an array that doesn't end, and the program doesn't stay behind."""
    async def run():
        monkeypatch.setattr(mic, "MAX_DUMP", 1 << 20)
        tools("pw-dump", f'echo $$ > "{tmp_path}/pid"\n{output}\n')
        microphone = mic.Microphone()
        with pytest.raises(mic.MicError, match=said):
            async with asyncio.timeout(WAIT):
                await microphone._read()
        pid = int((tmp_path / "pid").read_text())
        with pytest.raises(ProcessLookupError):                    # ended and waited for: not even a zombie
            os.kill(pid, 0)
    play(run)
