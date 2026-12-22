"""Mutes the microphone of the call, not the computer's microphone.

While a call's sound is on this computer, WirePlumber has a stream for it that records from the default microphone and
sends that to the iPhone: media.class Stream/Input/Audio, api.bluez5.profile headset-audio-gateway, api.bluez5.address
the phone's address. It comes and goes with the sound link. Muting that stream leaves other apps' recordings alone.

Two switches of the stream silence it (WirePlumber 0.5.19, node/state-stream.lua, and tried on both):
- `mute`, which a volume mixer sets. WirePlumber saves it by the stream's name, and the next call of this iPhone starts
  with it: muted, in every program.
- `softMute`, ours. WirePlumber doesn't save it, and it goes with the stream: a crash can't silence the next call. Setting
  a volume would undo it unnoticed, so `channelmix.lock-volumes` is set in the same step, and PipeWire then ignores volume
  changes until the unmute.
`state.muted` is what is true of both. So a call that starts muted shows it, and Unmute clears both.

A muted microphone never opens by itself while a call is there, whatever happens to the listener: it leaves the mute when
it stops or crashes, and takes it over when it starts. Without a listener the user is heard again by moving the call's
sound to the iPhone, and the next call isn't muted.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass
from typing import Callable, Iterable

from iosstudio.calls.model import State
from iosstudio.calls.protocol import Refused
from iosstudio.calls.tasks import Tasks

log = logging.getLogger("calls")

TOOL_TIMEOUT = 3.0       # pw-cli takes about 20 ms; longer only when PipeWire hangs
CONFIRM = 2.0            # for a new stream to show up, and for PipeWire to say that it took a change over: 10 ms or never
AGAIN = (0.1, 1.0, 5.0)  # pauses before pw-dump is started again in the same call, should it crash
MAX_DUMP = 16 * 1024 * 1024
MUTE = '{ softMute: true, params: [ "channelmix.lock-volumes" true ] }'
UNLOCK = '{ params: [ "channelmix.lock-volumes" false ], softMute: false }'   # in this order: a lock blocks softMute


class MicError(Exception):
    """PipeWire didn't do it, or its tools didn't answer."""


@dataclass
class Stream:
    id: int
    address: str
    soft: bool = False
    locked: bool = False
    mute: bool = False       # the stream's own switch, as a volume mixer sets it

    @property
    def silent(self) -> bool:
        return self.soft or self.mute


async def run_tool(*argv: str) -> None:
    """A PipeWire tool, bounded in time. Raises MicError."""
    try:
        proc = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    except OSError as exc:
        raise MicError(f"{argv[0]} can't be started") from exc
    try:
        async with asyncio.timeout(TOOL_TIMEOUT):
            if await proc.wait() != 0:
                raise MicError(f"{argv[0]} failed")
    except TimeoutError as exc:
        raise MicError(f"{argv[0]} didn't answer") from exc
    finally:
        await _end(proc)


async def _end(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
    while proc.stdout and await proc.stdout.read(1 << 16):     # Python 3.11's wait() also waits for the pipe's end
        pass
    await proc.wait()


def _param(items: list, name: str):
    """Props' `params` is a flat list: name, value, name, value."""
    return next((items[i + 1] for i in range(0, len(items) - 1, 2) if items[i] == name), None)


def take(streams: dict[int, Stream], array: bytes) -> None:
    """One array of `pw-dump --monitor`: every object at first, then what changed of one. `info` null: it is gone."""
    try:
        objects = json.loads(array)
    except ValueError as exc:
        raise MicError("pw-dump's output can't be read") from exc
    for obj in objects if isinstance(objects, list) else []:
        info, found = obj.get("info"), streams.get(obj.get("id"))
        if not info:
            streams.pop(obj.get("id"), None)
            continue
        props = info.get("props") or {}
        if (not found and str(obj.get("type", "")).endswith(":Node") and "Input" in str(props.get("media.class"))
                and props.get("api.bluez5.profile") == "headset-audio-gateway"):
            found = streams[obj["id"]] = Stream(int(obj["id"]), str(props.get("api.bluez5.address")).upper())
        values = [p for p in (info.get("params") or {}).get("Props") or [] if isinstance(p, dict)]
        if found and values:
            found.soft = any(p.get("softMute") is True for p in values)
            found.locked = any(_param(p.get("params") or [], "channelmix.lock-volumes") is True for p in values)
            found.mute = any(p.get("mute") is True for p in values)


class Microphone:
    """The calls' streams as PipeWire reports them, while `follow(True)`: one `pw-dump --monitor`, silent and asleep until
    something changes."""

    def __init__(self):
        self.on_change: Callable[[], None] = lambda: None
        self._streams: dict[int, Stream] = {}
        self._tasks = Tasks()
        self._watching: asyncio.Task | None = None

    def follow(self, on: bool) -> None:
        if on and not self._watching:
            self._watching = self._tasks.start(self._watch())
        elif not on and self._watching:
            self._watching.cancel()
            self._watching = None
            self._streams = {}

    def streams(self, addresses: Iterable[str]) -> list[Stream]:
        wanted = {a.upper() for a in addresses}
        return [s for s in self._streams.values() if s.address in wanted]

    async def stop(self) -> None:
        self.follow(False)
        await self._tasks.stop()

    async def _watch(self) -> None:
        for pause in (*AGAIN, None):
            try:
                await self._read()
            except MicError as exc:
                log.warning("microphone: %s", exc)
            if pause is not None:            # what was known last counts until there is something newer
                await asyncio.sleep(pause)

    async def _read(self) -> None:
        try:
            proc = await asyncio.create_subprocess_exec("pw-dump", "-N", "-m", stdin=asyncio.subprocess.DEVNULL,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        except OSError as exc:
            raise MicError("pw-dump can't be started") from exc
        try:
            data, streams = bytearray(), {}
            while chunk := await proc.stdout.read(1 << 16):
                looked = max(0, len(data) - 2)
                data += chunk
                while (end := data.find(b"\n]\n", looked)) >= 0:       # no text in it can have a line end
                    take(streams, bytes(data[:end + 2]))
                    del data[:end + 3]
                    looked = 0
                    self._streams = streams
                    self.on_change()
                if len(data) > MAX_DUMP:
                    raise MicError("pw-dump printed too much")
            raise MicError("pw-dump ended")
        finally:
            await _end(proc)

    async def mute(self, stream: Stream) -> None:
        await run_tool("pw-cli", "set-param", str(stream.id), "Props", MUTE)

    async def unmute(self, stream: Stream, own: bool) -> None:
        """`own`: also the stream's own switch, which a volume mixer set."""
        if stream.soft or stream.locked:
            await run_tool("pw-cli", "set-param", str(stream.id), "Props", UNLOCK)
        # and its own switch in any case: PipeWire keeps using the soft ones until one of the others is set
        await run_tool("pw-cli", "set-param", str(stream.id), "Props", "{ mute: %s }" % ("true" if stream.mute and not own else "false"))


class Mute:
    """What the user wants (`wanted`) and what is true (`state.muted`, only ever from PipeWire)."""

    def __init__(self, state: State, mic: Microphone, changed: Callable[[], None], spawn: Callable):
        self.state = state
        self.mic = mic
        self.changed, self.spawn = changed, spawn
        self.wanted = False
        self._inherits = True           # the first stream may have a mute of the listener before this one
        self._lock = asyncio.Lock()     # one change at a time
        self._news = asyncio.Event()
        mic.on_change = self.look

    async def command(self, on: bool) -> None:
        if on and not self.state.with_sound():
            raise Refused("mute-failed", "The call's sound isn't on this computer, so mute it on your iPhone.")
        self.wanted, self._inherits = on, False
        try:
            await self._settle(own=True)
            self.look()
        except MicError as exc:
            log.warning("mute: %s", exc)
            raise Refused("mute-failed", "This computer couldn't mute the call. Mute it on your iPhone." if on else
                          "This computer couldn't unmute the call. Pick it up on your iPhone, or end it.") from None

    def look(self) -> None:
        """After every change of the calls, their sound (another sound link is another stream) or the streams."""
        self._news.set()
        addresses = self._addresses()
        self.mic.follow(bool(addresses))
        streams = self.mic.streams(addresses)
        phones = self.state.with_sound()
        soft = any(s.soft for s in streams)
        if any(p.listed is None for p in phones):
            return                      # whether there is a call isn't known yet
        # Not knowing it at all (the list of calls failed) counts as a call: a mute must not end then.
        in_call = bool(self.state.calls) or any(not p.listed for p in phones)
        if streams and self._inherits:
            self._inherits, self.wanted = False, soft
        if not in_call:
            self.wanted = False         # it ends with the last call
        # At the answer the iPhone closes the sound link and opens another: no stream for a moment, and then a new one that
        # has to be muted. That isn't an unmute, so it isn't shown as one, unless muting the new one fails.
        kept = self.wanted and self.state.muted and bool(addresses)
        muted = in_call and (kept or bool(streams) and all(s.silent for s in streams))
        if self.state.muted is not muted:
            self.state.muted = muted
            self.changed()
        if not self._lock.locked() and (any(not self._is(s, True) for s in streams) if self.wanted else soft):
            self.spawn(self._quietly())

    async def _quietly(self) -> None:
        try:
            await self._settle(own=False)
            self.look()                 # the call may have ended meanwhile
        except MicError as exc:
            log.warning("mute: %s", exc)
            self.look()                 # `wanted` is off now: show that the user is heard

    async def _settle(self, own: bool) -> None:
        """Make it what the user wants, and wait until PipeWire says so. When muting can't be confirmed, take back whatever
        part of it worked."""
        async with self._lock:
            wanted, sent = self.wanted, set()
            try:
                async with asyncio.timeout(CONFIRM):
                    while True:
                        streams = self.mic.streams(self._addresses())
                        todo = [s for s in streams if not self._is(s, wanted, own)]
                        if not todo and (streams or not wanted):        # no stream: nothing of ours is left
                            return
                        self._news.clear()
                        for stream in todo:
                            if stream.id not in sent:                   # else PipeWire just hasn't reported it yet
                                sent.add(stream.id)
                                await (self.mic.mute(stream) if wanted else self.mic.unmute(stream, own))
                        await self._news.wait()
            except (MicError, TimeoutError) as exc:
                if wanted:
                    self.wanted = False
                    for stream in self.mic.streams(self._addresses()):
                        with contextlib.suppress(MicError):
                            await self.mic.unmute(stream, own=False)
                raise exc if isinstance(exc, MicError) else MicError("not confirmed") from None

    @staticmethod
    def _is(stream: Stream, wanted: bool, own: bool = False) -> bool:
        return stream.soft and stream.locked if wanted else not (stream.soft or stream.locked or own and stream.mute)

    def _addresses(self) -> list[str]:
        return [p.address for p in self.state.with_sound()]

    async def stop(self) -> bool:
        """Whether a call goes on with a muted microphone. A mute without a call doesn't stay."""
        muted = self.state.muted
        if not muted and any(s.soft for s in self.mic.streams(self._addresses())):
            await self._quietly()
        return muted
