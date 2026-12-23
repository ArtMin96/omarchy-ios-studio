"""The popup's process and its watchdog (iosstudio.calls.popup) on a clock that jumps: every limit is hit to the
hundredth of a second, and no test waits for one. No process is started either: `Process` is what asyncio would give,
and it ends when the test, or a signal, says so.

The same with a real process and a real socket, at times far from these edges: tests/cli/test_calls_listener.py."""
from __future__ import annotations

import asyncio
import signal
import types

import pytest

from iosstudio.calls import popup
from iosstudio.calls.popup import (
    ANSWER_TIME,
    HEALTHY,
    LINGER,
    PING_EVERY,
    RESTART_PAUSE,
    RESTARTS,
    START_TIME,
    TERM_GRACE,
)
from iosstudio.calls.protocol import Refused

A, B, C = frozenset(["a"]), frozenset(["a", "b"]), frozenset(["c"])
NONE: frozenset[str] = frozenset()
EDGE = 0.01             # seconds before or after a limit


class JumpingLoop(asyncio.SelectorEventLoop):
    """Its clock stands still while something can run, and jumps to the next timer when nothing can. So `sleep(4)`
    takes no time, and everything that is due before its end has happened, in order."""

    def __init__(self):
        super().__init__()
        self.now = 0.0
        select = self._selector.select

        def jump(timeout: float | None = None):
            events = select(0)
            if not events:
                assert timeout is not None, "nothing is left that could happen: the test would wait for ever"
                self.now += timeout
            return events
        self._selector.select = jump

    def time(self) -> float:
        return self.now


class Process:
    """A popup's process: it runs until `end(code)`."""

    def __init__(self, pid: int):
        self.pid, self.returncode = pid, None
        self.signals: list[int] = []
        self.stubborn = False               # doesn't hear SIGTERM
        self.hangs = False                  # doesn't answer a ping any more
        self._over = asyncio.get_running_loop().create_future()

    async def wait(self) -> int:
        return await asyncio.shield(self._over)

    def end(self, code: int) -> None:
        if self.returncode is None:
            self.returncode = code
            self._over.set_result(code)


class World:
    """The listener's side of a Popup: processes it starts, signals it sends, pings, and the notification at the end.
    `answers`: seconds a popup takes for each answer. `connects`: seconds until a new popup has connected, None for one
    that never does."""

    def __init__(self, monkeypatch, answers: float = 0.0, connects: float | None = 0.5):
        self.loop = asyncio.get_running_loop()
        self.answers, self.connects = answers, connects
        self.processes: list[Process] = []
        self.connected: set[int] = set()
        self.pings: list[float] = []
        self.gave_up: list[float] = []
        self.leftovers: list[int] = []      # process groups that were cleared after their popup had ended
        self.seq = 7
        self.missing = False
        monkeypatch.setattr(asyncio, "create_subprocess_exec", self.start)
        monkeypatch.setattr(popup.os, "killpg", self.kill)
        self.popup = popup.Popup(["qs", "-p", "calls.qml"], self.give_up, self.ping)

    async def start(self, *argv: str, **_options) -> Process:
        if self.missing:
            raise FileNotFoundError(argv[0])
        process = Process(100 + len(self.processes))
        self.processes.append(process)
        if self.connects is not None:
            self.loop.call_later(self.connects, self.connect, process)
        return process

    def connect(self, process: Process) -> None:
        if process.returncode is None:
            self.connected.add(process.pid)
            self.popup.connected(process.pid)

    def disconnect(self) -> None:
        self.connected.clear()

    def kill(self, pid: int, sig: int) -> None:
        process = next(p for p in self.processes if p.pid == pid)
        if process.returncode is not None:
            self.leftovers.append(pid)
            raise ProcessLookupError
        process.signals.append(sig)
        if sig == signal.SIGKILL or not process.stubborn:
            self.connected.discard(pid)
            process.end(-sig)

    def ping(self, pid: int) -> int | None:
        if pid not in self.connected:
            return None
        self.pings.append(self.at())
        if not next(p for p in self.processes if p.pid == pid).hangs:
            self.loop.call_later(self.answers, self.answer, pid, self.seq)
        return self.seq

    def answer(self, pid: int, seq: int) -> None:
        """The popup's `alive`, as the listener's server hands it over."""
        if pid in self.connected:
            done = self.popup.alive({"cmd": "alive", "seq": seq}, {}, types.SimpleNamespace(pid=pid))
            with pytest.raises(StopIteration):
                done.send(None)             # it never waits

    async def give_up(self) -> None:
        self.gave_up.append(self.at())

    @property
    def running(self) -> list[Process]:
        return [p for p in self.processes if p.returncode is None]

    def at(self) -> float:
        return round(self.loop.time(), 3)


def play(monkeypatch, scene, **options) -> None:
    async def run():
        world = World(monkeypatch, **options)
        try:
            await scene(world)
        finally:
            await world.popup.stop()
        assert not world.running
    with asyncio.Runner(loop_factory=JumpingLoop) as runner:
        runner.run(run())


async def until(world: World, when: float) -> None:
    """Sleep until the clock says `when`."""
    await asyncio.sleep(when - world.loop.time())
    assert world.at() == round(when, 3)


# ---------------------------------------------------------------- answers and hangs

def test_a_slow_answer_inside_the_limit_is_not_a_hang(monkeypatch):
    """Also the first one, which has longer: the popup has to start and to connect."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 60.0)
        assert len(w.processes) == 1 and w.processes[0].signals == [] and not w.gave_up
        first, second = w.pings[:2]
        assert first == START_TIME - ANSWER_TIME                   # asked when it connected; answered just before 10 s
        assert second == round(first + ANSWER_TIME - EDGE + PING_EVERY, 3)                 # and 2 s after each answer
        assert len(w.pings) == 1 + int((60.0 - first) / (ANSWER_TIME - EDGE + PING_EVERY))
    play(monkeypatch, scene, answers=ANSWER_TIME - EDGE, connects=START_TIME - ANSWER_TIME)


def test_no_answer_in_time_is_a_hang_and_the_popup_is_replaced(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        assert w.pings == [0.5, 2.5]                               # when it connected, and 2 s after each answer
        w.processes[0].hangs = True
        asked = 4.5
        await until(w, asked + ANSWER_TIME - EDGE)
        assert w.pings[-1] == asked and len(w.processes) == 1 and w.processes[0].signals == []
        await until(w, asked + ANSWER_TIME + EDGE)
        assert w.processes[0].signals == [signal.SIGKILL] and w.leftovers == [100]
        assert len(w.processes) == 1                               # what made it hang gets a moment to pass
        await until(w, asked + ANSWER_TIME + RESTART_PAUSE + EDGE)
        assert len(w.processes) == 2 and w.popup.crashes == 1 and not w.gave_up
    play(monkeypatch, scene)


def test_a_popup_that_never_connects_has_its_start_time(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, START_TIME - EDGE)
        assert w.processes[0].signals == [] and w.pings == []
        await until(w, START_TIME + EDGE)
        assert w.processes[0].signals == [signal.SIGKILL]
    play(monkeypatch, scene, connects=None)


@pytest.mark.parametrize("wrong", ["an old state", "another process", "after it was killed"])
def test_only_an_answer_of_this_popup_about_this_state_counts(monkeypatch, wrong):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.processes[0].hangs = True
        asked = 4.5
        await until(w, asked + 1.0)
        assert w.pings[-1] == asked
        if wrong == "an old state":
            w.answer(100, w.seq - 1)
        elif wrong == "another process":                           # iOS Studio's window is a client too
            w.connected.add(4242)
            w.answer(4242, w.seq)
        await until(w, asked + ANSWER_TIME + EDGE)
        assert w.processes[0].signals == [signal.SIGKILL]
        if wrong == "after it was killed":                         # its last words, read after it ended
            w.connected.add(100)
            w.answer(100, w.seq)
            w.connected.discard(100)
            await until(w, asked + ANSWER_TIME + RESTART_PAUSE + 1.0)
            assert len(w.processes) == 2 and w.popup.crashes == 1 and w.pings[-1] == asked + ANSWER_TIME + RESTART_PAUSE + 0.5
    play(monkeypatch, scene)


def test_the_state_it_has_to_know_is_the_one_before_the_ping(monkeypatch):
    """A state that went out after the question may still be on its way: the answer needn't have it."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.processes[0].hangs = True
        asked = 4.5
        await until(w, asked + 1.0)
        w.seq += 5
        w.popup.update(B)                                          # a second call: no second question while one is open
        assert w.pings[-1] == asked
        w.answer(100, w.seq - 5)
        await until(w, asked + 1.0 + PING_EVERY + EDGE)
        assert w.pings[-1] == asked + 1.0 + PING_EVERY and w.processes[0].signals == []     # it counted
    play(monkeypatch, scene)


def test_a_new_call_is_asked_about_at_once(monkeypatch):
    """Its buttons have to work for that one too: not only 2 s later."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 1.0)
        asked = len(w.pings)
        w.popup.update(B)
        assert len(w.pings) == asked + 1 and w.pings[-1] == 1.0
        w.popup.update(B)                                          # the same calls again: nothing new
        assert len(w.pings) == asked + 1
    play(monkeypatch, scene)


def test_a_popup_that_lost_its_connection_has_to_come_back(monkeypatch):
    """It runs, and nobody can ask it anything: it shows an old state and its buttons do nothing. It gets the time of an
    answer to connect again, then it is replaced."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        asked = 4.5                                                # when the next question is due
        w.disconnect()
        await until(w, asked + ANSWER_TIME - EDGE)
        assert w.processes[0].signals == []
        await until(w, asked + ANSWER_TIME + EDGE)
        assert w.processes[0].signals == [signal.SIGKILL]
        await until(w, asked + ANSWER_TIME + RESTART_PAUSE + EDGE)
        assert len(w.processes) == 2
    play(monkeypatch, scene)


def test_a_popup_that_connects_again_in_time_goes_on(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        asked = 4.5
        w.disconnect()
        await until(w, asked + ANSWER_TIME - EDGE)
        w.connect(w.processes[0])                                  # the listener asks it at once
        assert w.pings[-1] == round(asked + ANSWER_TIME - EDGE, 3)
        await until(w, asked + 60.0)
        assert len(w.processes) == 1 and w.processes[0].signals == []
    play(monkeypatch, scene)


# ---------------------------------------------------------------- how often, and when the user is told

def test_after_the_last_restart_the_user_is_told_once(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 60.0)
        tries = RESTARTS + 1
        assert len(w.processes) == tries and all(p.signals == [signal.SIGKILL] for p in w.processes)
        assert w.gave_up == [round(tries * START_TIME + RESTARTS * RESTART_PAUSE, 3)]
        w.popup.update(B)                                          # another call in the same run: no popup, no word
        await until(w, 120.0)
        assert len(w.processes) == tries and len(w.gave_up) == 1 and w.pings == []
        w.popup.update(NONE)
        w.connects = 0.5
        w.popup.update(C)                                          # the next run of calls gets its popup again
        await until(w, 121.0)
        assert len(w.processes) == tries + 1 and len(w.running) == 1 and w.popup.crashes == 0
    play(monkeypatch, scene, connects=None)


def test_a_minute_of_answers_makes_up_for_earlier_hangs(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        for count in range(1, 2 * RESTARTS + 4):
            started = w.loop.time()
            await until(w, started + HEALTHY + START_TIME)         # a minute and more of answers
            assert len(w.processes) == count and w.popup.crashes == 0
            w.processes[-1].hangs = True
            await until(w, w.loop.time() + PING_EVERY + ANSWER_TIME + RESTART_PAUSE + EDGE)
            assert len(w.processes) == count + 1 and w.popup.crashes == 1
        assert not w.gave_up
    play(monkeypatch, scene)


def test_less_than_a_minute_of_answers_does_not(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, EDGE)
        for count in range(1, RESTARTS + 2):
            assert len(w.running) == 1 and len(w.processes) == count
            await until(w, w.loop.time() + HEALTHY / 2)
            w.processes[-1].hangs = True
            await until(w, w.loop.time() + PING_EVERY + ANSWER_TIME + RESTART_PAUSE + EDGE)
        assert len(w.gave_up) == 1 and not w.running
    play(monkeypatch, scene)


def test_a_popup_that_ends_by_itself_during_a_call_counts_too(monkeypatch):
    """Whatever its exit code: nobody hid the call."""
    async def scene(w: World):
        w.popup.update(A)
        for count in range(1, RESTARTS + 2):
            await until(w, w.loop.time() + 1.0)
            assert len(w.processes) == count
            w.processes[-1].end(0)
        await until(w, w.loop.time() + 1.0)
        assert len(w.processes) == RESTARTS + 1 and len(w.gave_up) == 1
        assert all(p.signals == [] for p in w.processes)
    play(monkeypatch, scene)


def test_a_program_that_cant_be_started_tells_the_user_at_once(monkeypatch, caplog):
    async def scene(w: World):
        w.missing = True
        w.popup.update(A)
        await until(w, 1.0)
        assert w.gave_up == [0.0] and w.processes == []
        w.popup.update(B)
        await until(w, 2.0)
        assert w.gave_up == [0.0]                                  # once per run of calls
        w.popup.update(NONE)
        w.popup.update(C)
        await until(w, 3.0)
        assert w.gave_up == [0.0, 2.0]
    play(monkeypatch, scene)
    assert caplog.text.count("popup: qs can't be started") == 2


# ---------------------------------------------------------------- without a call

def test_nobody_is_asked_without_a_call(monkeypatch):
    async def scene(w: World):
        await until(w, 5.0)
        assert w.processes == [] and w.pings == []                 # no call yet: no popup
        w.popup.update(A)
        await until(w, 8.0)
        asked = len(w.pings)
        assert asked > 1
        w.popup.update(NONE)
        await until(w, 8.0 + LINGER - EDGE)
        assert len(w.pings) == asked and w.processes[0].signals == []
    play(monkeypatch, scene)


@pytest.mark.parametrize("stubborn", [False, True])
def test_a_popup_that_stays_after_the_last_call_is_ended(monkeypatch, stubborn):
    """It should quit by itself. One that doesn't is asked to, and one that doesn't hear that is killed."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.processes[0].stubborn = stubborn
        w.popup.update(NONE)
        await until(w, 3.0 + LINGER - EDGE)
        assert w.processes[0].signals == []
        await until(w, 3.0 + LINGER + EDGE)
        assert w.processes[0].signals == [signal.SIGTERM]
        await until(w, 3.0 + LINGER + TERM_GRACE + EDGE)
        assert w.processes[0].signals == [signal.SIGTERM] + [signal.SIGKILL] * stubborn
        await until(w, 60.0)
        assert len(w.processes) == 1 and not w.running and not w.gave_up and w.popup.crashes == 0
    play(monkeypatch, scene)


def test_a_popup_that_quits_after_the_last_call_gets_no_signal(monkeypatch):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.popup.update(NONE)
        await until(w, 3.3)
        w.processes[0].end(0)                                      # after its closing animation
        await until(w, 60.0)
        assert w.processes[0].signals == [] and len(w.processes) == 1 and w.popup.crashes == 0
        w.popup.update(C)                                          # and the next call starts a new one
        await until(w, 61.0)
        assert len(w.processes) == 2 and len(w.running) == 1
    play(monkeypatch, scene)


def test_a_call_that_comes_while_the_old_popup_is_being_ended_gets_a_new_one(monkeypatch):
    """That isn't a crash: the popup was on its way out when the call came."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.processes[0].stubborn = True
        w.popup.update(NONE)
        await until(w, 3.0 + LINGER + EDGE)
        assert w.processes[0].signals == [signal.SIGTERM]
        w.popup.update(C)
        w.processes[0].end(0)                                      # it heard the SIGTERM after all
        await until(w, 3.0 + LINGER + 1.0)
        assert len(w.processes) == 2 and len(w.running) == 1 and w.popup.crashes == 0
        await until(w, 60.0)
        assert w.processes[1].signals == []                        # the old popup's last warning doesn't hit the new one
    play(monkeypatch, scene)


def test_a_hung_popup_of_the_last_call_is_killed_for_the_next_call(monkeypatch):
    """It ignored the request to end, and a new call needs a popup that works: it is asked at once."""
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.processes[0].stubborn = w.processes[0].hangs = True
        w.popup.update(NONE)
        await until(w, 3.0 + LINGER + EDGE)
        w.popup.update(C)
        asked = w.at()
        assert w.pings[-1] == asked
        await until(w, asked + ANSWER_TIME + EDGE)
        assert w.processes[0].signals == [signal.SIGTERM, signal.SIGKILL]
        await until(w, asked + ANSWER_TIME + RESTART_PAUSE + 1.0)
        assert len(w.processes) == 2 and len(w.running) == 1
    play(monkeypatch, scene)


# ---------------------------------------------------------------- the end, and what a client may send

@pytest.mark.parametrize("stubborn", [False, True])
def test_stop_ends_the_popup_and_starts_none_again(monkeypatch, stubborn):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        w.processes[0].stubborn = stubborn
        await w.popup.stop()
        assert w.at() == (3.0 + TERM_GRACE if stubborn else 3.0)
        assert w.processes[0].signals == [signal.SIGTERM] + [signal.SIGKILL] * stubborn
        w.popup.update(B)
        await until(w, 60.0)
        assert len(w.processes) == 1 and w.popup.proc is None
    play(monkeypatch, scene)


@pytest.mark.parametrize("msg", [{}, {"seq": "7"}, {"seq": True}, {"seq": 7.0}, {"seq": None}, {"seq": [7]}])
def test_alive_without_a_number_is_refused(monkeypatch, msg):
    async def scene(w: World):
        w.popup.update(A)
        await until(w, 3.0)
        with pytest.raises(Refused) as refused:
            await w.popup.alive({"cmd": "alive", **msg}, {}, types.SimpleNamespace(pid=100))
        assert refused.value.code == "bad-args"
    play(monkeypatch, scene)


def test_the_popup_runs_apart_and_cant_bring_its_own_crash_handler(monkeypatch):
    """Its own process group, nothing of its output, and Quickshell's switches that keep a crash a crash."""
    async def scene(w: World):
        seen = {}

        async def start(*argv, **options):
            seen.update(options, argv=argv)
            return await World.start(w, *argv)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
        w.popup.update(A)
        await until(w, 1.0)
        assert seen["argv"] == ("qs", "-p", "calls.qml") and seen["start_new_session"] is True
        assert seen["stdin"] == seen["stdout"] == seen["stderr"] == asyncio.subprocess.DEVNULL
        assert popup.QUICKSHELL.items() <= seen["env"].items()
    play(monkeypatch, scene)
