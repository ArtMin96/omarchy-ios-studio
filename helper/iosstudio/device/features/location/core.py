"""GPX routes: reading a .gpx file safely and playing it (stdlib only, shared by real.py and demo.py).

read_gpx(path) -> Route. Streams the file through expat, so nothing but the points is kept; a file with a
DTD or entities, one over MAX_BYTES and one with over MAX_POINTS points are refused. Points come from the
first kind the file has: track points (<trkpt>), route points (<rtept>), or waypoints (<wpt>, what Xcode's
simulated-location files use).

Player moves along a Route once a second in "route time": seconds since the first point, times the speed. It
interpolates between points, so a file with a point every minute still moves smoothly and one with ten points
a second doesn't flood the phone; a speed change applies at once, without a jump.
"""
from __future__ import annotations

import asyncio
import contextlib
import math
import stat
import time
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import accumulate
from pathlib import Path
from typing import Any, Awaitable, Callable, Protocol
from xml.parsers import expat

from iosstudio.device.protocol import DeviceError

ROUTE_KEY = "location.route"      # the held resource
MAX_BYTES = 20 << 20
MAX_POINTS = 100_000
WALK_MPS = 1.4                    # pace between points without usable times: 5 km/h
MAX_GAP_S = 300.0                 # a longer pause between two points (a break, two tracks) is cut to this
TICK_S = 1.0
SPEED_MIN, SPEED_MAX = 0.1, 100.0
EARTH_M = 6_371_000
UNDO_S = 30.0                     # taking back a place that was sent but not kept
IMAGE_MISSING = ("ddi", "ddi-downloading", "ddi-download")     # no developer image on the phone: nothing was sent
KINDS = ("trkpt", "rtept", "wpt")   # first kind present wins


def bad_file(message: str, detail: str | None = None) -> DeviceError:
    return DeviceError("bad-gpx", message, None, detail)


def parse_time(text: str) -> float | None:
    """A GPX <time> as epoch seconds; None for a missing or odd one. Without a zone it is UTC, as GPX says."""
    try:
        t = datetime.fromisoformat(text.strip())
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OverflowError):
        return None


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Metres between two (lat, lon) points (haversine)."""
    la, lb = math.radians(a[0]), math.radians(b[0])
    h = (math.sin((lb - la) / 2) ** 2
         + math.cos(la) * math.cos(lb) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2)
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


@dataclass
class Route:
    path: str
    name: str
    points: list[tuple[float, float]]
    times: list[float]             # seconds from the start at each point, never decreasing
    metres: float
    timed: bool                    # the file's own times set the pace

    @property
    def duration(self) -> float:
        return self.times[-1]

    def at(self, t: float) -> tuple[float, float]:
        """Where the route is `t` seconds after its start."""
        i = bisect_right(self.times, t)
        if i == 0:
            return self.points[0]
        if i >= len(self.points):
            return self.points[-1]
        (la, oa), (lb, ob) = self.points[i - 1], self.points[i]
        f = (t - self.times[i - 1]) / (self.times[i] - self.times[i - 1])
        turn = (ob - oa + 180) % 360 - 180          # the short way round, also across the 180° line
        return round(la + (lb - la) * f, 7), round((oa + turn * f + 180) % 360 - 180, 7)

    def describe(self) -> dict:
        return {"file": self.path, "name": self.name, "points": len(self.points), "metres": round(self.metres),
                "duration": round(self.duration, 1), "timed": self.timed}


def make_route(path: str, name: str, found: list[tuple[float, float, float | None]]) -> Route:
    steps, timed, metres = [0.0], False, 0.0
    for (la, oa, ta), (lb, ob, tb) in zip(found, found[1:]):
        d = distance((la, oa), (lb, ob))
        metres += d
        if ta is not None and tb is not None and tb >= ta:
            timed = timed or tb > ta
            steps.append(min(tb - ta, MAX_GAP_S))
        else:
            steps.append(d / WALK_MPS)
    if not timed:       # no times, or the same one on every point
        pts = [(a, b) for a, b, _ in found]
        steps = [0.0] + [distance(a, b) / WALK_MPS for a, b in zip(pts, pts[1:])]
    return Route(path, name, [(a, b) for a, b, _ in found], list(accumulate(steps)), metres, timed)


class _Reader:
    """expat handlers that collect the points of one file."""

    def __init__(self):
        self.found: dict[str, list] = {k: [] for k in KINDS}
        self.name = ""
        self.stack: list[str] = []
        self.text: list[str] | None = None
        self.count = 0

    def start(self, tag: str, attrs: dict) -> None:
        tag = tag.rpartition(":")[2]
        self.stack.append(tag)
        if len(self.stack) == 1 and tag != "gpx":
            raise bad_file("That isn't a GPX file.", f"root element <{tag[:40]}>")
        if len(self.stack) > 50:
            raise bad_file("That GPX file is damaged.", "nested too deep")
        if tag in KINDS:
            self.count += 1
            if self.count > MAX_POINTS:
                raise bad_file(f"That GPX file has more than {MAX_POINTS:,} points. Use a shorter route.")
            try:
                lat, lon = float(attrs["lat"]), float(attrs["lon"])
            except (KeyError, ValueError):
                lat = lon = math.nan
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):     # also false for nan
                raise bad_file(f"Point {self.count} in that GPX file has no valid latitude and longitude.")
            self.found[tag].append((lat, lon, None))
        elif tag == "time" and len(self.stack) > 1 and self.stack[-2] in KINDS:
            self.text = []
        elif tag == "name" and not self.name and len(self.stack) > 1 and self.stack[-2] in ("trk", "rte", "metadata"):
            self.text = []

    def data(self, text: str) -> None:
        if self.text is not None and len(self.text) < 50:
            self.text.append(text[:200])

    def end(self, _tag: str) -> None:
        tag = self.stack.pop()
        if self.text is None:
            return
        text, self.text = "".join(self.text).strip(), None
        if tag == "name":
            self.name = " ".join(text.split())[:80]
        elif tag == "time":
            pts = self.found[self.stack[-1]]
            pts[-1] = (*pts[-1][:2], parse_time(text))


def read_gpx(path) -> Route:
    """The route in a .gpx file, or DeviceError `bad-gpx` / `not-found`. Blocking: call it off the event loop."""
    p = Path(str(path)).expanduser()
    try:
        st = p.stat()
        if not stat.S_ISREG(st.st_mode):          # a pipe would block the read
            raise bad_file("That isn't a GPX file.", "not a regular file")
        with open(p, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    except OSError as exc:
        raise DeviceError("not-found", "That GPX file couldn't be opened.", None, str(exc)) from None
    if len(raw) > MAX_BYTES:
        raise bad_file(f"That GPX file is bigger than {MAX_BYTES >> 20} MB. Use a shorter route.")

    def refuse(*_a) -> None:
        raise bad_file("That GPX file uses XML features iOS Studio doesn't read for safety.", "DTD or entities")

    r = _Reader()
    x = expat.ParserCreate()
    x.StartDoctypeDeclHandler = x.EntityDeclHandler = x.ExternalEntityRefHandler = refuse
    x.StartElementHandler, x.EndElementHandler, x.CharacterDataHandler = r.start, r.end, r.data
    try:
        x.Parse(raw, True)
    except (expat.ExpatError, ValueError, LookupError) as exc:   # Value/LookupError: an encoding Python can't read
        raise bad_file("That GPX file is damaged or isn't a GPX file.", str(exc)) from None
    found = next((r.found[k] for k in KINDS if r.found[k]), None)
    if not found:
        raise bad_file("That GPX file has no track, route or waypoints in it.")
    return make_route(str(p), r.name or p.stem, found)


def parse_speed(value) -> float:
    try:
        speed = float(value)
    except (TypeError, ValueError):
        speed = math.nan
    if not SPEED_MIN <= speed <= SPEED_MAX:
        raise DeviceError("bad-args", f"The speed must be between {SPEED_MIN:g} and {SPEED_MAX:g} times.")
    return speed


IDLE = {"active": False, "state": "idle"}
REASONS = {"released": "stopped", "client": "client-gone", "tunnel": "tunnel-lost", "session": "tunnel-lost"}


class Player:
    """Plays one Route: run(apply) awaits apply(lat, lon) about once a second and calls announce(status).
    At the end it stays on the last point (state "finished") until whoever holds it lets go."""

    def __init__(self, route: Route, speed: float, announce: Callable[[dict], None], by: str = "background"):
        self.route, self.speed, self.announce, self.by = route, speed, announce, by
        self.t = 0.0                      # route time
        self.last = time.monotonic()
        self.state = "playing"
        self.started = time.time()
        self.error: dict | None = None
        self.reason = ""
        self.replacing = False            # another place or route takes over: don't show the real one between
        self.task: asyncio.Task | None = None
        self.stopping = False             # stop() was called; a cancel alone can get lost (see run)

    def _advance(self) -> None:
        now = time.monotonic()
        if self.state == "playing":
            self.t = min(self.route.duration, self.t + (now - self.last) * self.speed)
        self.last = now

    def set_speed(self, speed: float) -> None:
        self._advance()
        self.speed = speed

    def status(self) -> dict:
        lat, lon = self.route.at(self.t)
        total = self.route.duration
        out = {"active": self.state in ("playing", "finished"), "state": self.state, **self.route.describe(),
               "speed": self.speed, "elapsed": round(self.t, 1), "progress": round(self.t / total, 4) if total else 1.0,
               "lat": lat, "lon": lon, "startedAt": self.started, "startedBy": self.by}
        if self.reason:
            out["reason"] = self.reason
        if self.error:
            out["error"] = self.error
        return out

    async def run(self, apply: Callable[[float, float], Awaitable[None]]) -> None:
        self.last = time.monotonic()
        while not self.stopping:
            await apply(*self.route.at(self.t))
            if self.stopping:      # Python 3.11's wait_for drops a cancel that comes just as its call is done
                return
            if self.t >= self.route.duration:
                self.state = "finished"
                self.announce(self.status())
                return
            self.announce(self.status())
            await asyncio.sleep(TICK_S)
            self._advance()

    async def stop(self, reason: str) -> None:
        """End it (state "stopped", or "failed" when it has an error) and wait for the last apply() to end."""
        self.stopping = True
        t, self.task = self.task, None
        try:
            if t is not None and not t.done():
                t.cancel()
                await asyncio.wait({t}, timeout=3)
        finally:
            self.state = "failed" if self.error else "stopped"
            self.reason = "error" if self.error else REASONS.get(reason, reason)
            self.announce(self.status())


# ====================================================================== the commands

class Phone(Protocol):
    """What register() needs from the real or the made-up iPhone. `s` is whatever session() returned."""

    async def session(self, ctx, args: dict) -> Any: ...
    async def put(self, s, lat: float, lon: float) -> None: ...
    async def clear(self, s) -> None: ...                        # back to the real position
    def note(self, s, place: dict | None) -> None: ...           # remember it for device.info and send deviceInfo
    def emit(self, name: str, data: dict) -> None: ...
    def error(self, exc: BaseException) -> dict: ...             # an exception from put() -> protocol error


def register(reg, phone: Phone) -> None:
    """location.set / clear (one place, kept until cleared) and location.check / play / speed / stop / route
    (a GPX route, a resource of the client that plays it: letting go of it brings the real location back)."""
    cur: dict[str, Player | None] = {"player": None}
    switching = asyncio.Lock()       # one location.set or location.play at a time takes over
    sent = 0                         # places those two sent: which of them the phone's location is from

    @contextlib.asynccontextmanager
    async def taking_over(ctx, s):
        """Around sending a place until it is recorded. A call that fails or is cancelled in between may have moved
        the phone, so what was there before comes back: the route still playing, or the real location. In the
        background, as nobody may be waiting any more; a newer place wins."""
        nonlocal sent
        async with switching:
            sent += 1
            mine = sent
            try:
                yield
            except BaseException as exc:
                if getattr(exc, "code", "") in IMAGE_MISSING:     # and nothing is simulated any more
                    if ctx.resources.handle(ROUTE_KEY) is None:
                        phone.note(s, None)
                    raise
                async def undo() -> None:
                    async with switching:
                        if sent != mine:
                            return
                        p = ctx.resources.handle(ROUTE_KEY)
                        if p is not None:
                            await phone.put(s, *p.route.at(p.t))
                        else:
                            await phone.clear(s)
                            phone.note(s, None)
                ctx.bg.spawn(asyncio.wait_for(undo(), UNDO_S), name="location-undo")
                raise

    async def drop_route(ctx) -> None:
        """Another place takes over from the route that is playing, without a jump to the real one."""
        p = ctx.resources.handle(ROUTE_KEY)
        if p is not None:
            p.replacing = True
            await ctx.resources.close(ROUTE_KEY, "replaced")

    @reg.command("location.set")
    async def c_set(ctx, a):
        try:
            lat, lon = float(a["lat"]), float(a["lon"])
        except (KeyError, TypeError, ValueError):
            raise DeviceError("bad-args", "Enter a latitude and longitude (numbers).") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise DeviceError("bad-args", "Latitude must be between -90 and 90, longitude between -180 and 180.")
        s = await phone.session(ctx, a)
        async with taking_over(ctx, s):
            await drop_route(ctx)
            await phone.put(s, lat, lon)
            phone.note(s, {"lat": lat, "lon": lon})
        return {"lat": lat, "lon": lon}

    @reg.command("location.clear")
    async def c_clear(ctx, a):
        s = await phone.session(ctx, a)
        if not await ctx.resources.close(ROUTE_KEY, "released"):
            await phone.clear(s)
            phone.note(s, None)
        return {}

    @reg.command("location.check")
    async def c_check(ctx, a):
        return (await asyncio.to_thread(read_gpx, a.get("path") or "")).describe()

    @reg.command("location.play")
    async def c_play(ctx, a):
        speed = parse_speed(a.get("speed", 1))
        route = await asyncio.to_thread(read_gpx, a.get("path") or "")
        s = await phone.session(ctx, a)
        client = ctx.client()
        p = Player(route, speed, lambda st: phone.emit("locationRoute", st), getattr(client, "name", None) or "background")

        async def put(lat: float, lon: float) -> None:
            await phone.put(s, lat, lon)

        def ended(t: asyncio.Task) -> None:
            if t.cancelled() or t.exception() is None:
                return
            p.error = phone.error(t.exception())
            if ctx.resources.handle(ROUTE_KEY) is p:
                ctx.bg.spawn(ctx.resources.close(ROUTE_KEY, "error"), name="route-failed")

        def open_() -> Player:
            p.task = asyncio.create_task(p.run(put), name="location-route")
            p.task.add_done_callback(ended)
            return p

        async def close(_h, reason: str) -> None:
            await p.stop(reason)
            if p.replacing:
                return
            phone.note(s, None)
            if reason != "tunnel":                 # iOS brings the real location back when the link is gone
                await phone.clear(s)

        lat, lon = route.points[0]
        async with taking_over(ctx, s):
            await put(lat, lon)          # a phone that can't do this says so here, not in an event
            if asyncio.current_task().cancelling():      # Python 3.11 can lose the cancel, see Player.run
                raise asyncio.CancelledError
            await drop_route(ctx)
            await ctx.resources.acquire(ROUTE_KEY, client, open_, close, scope="tunnel")
            cur["player"] = p
            phone.note(s, {"lat": lat, "lon": lon, "label": route.name})
        return p.status()

    @reg.command("location.speed")
    async def c_speed(ctx, a):
        speed = parse_speed(a.get("speed"))
        p = ctx.resources.handle(ROUTE_KEY)
        if p is None:
            raise DeviceError("not-found", "No route is playing.")
        p.set_speed(speed)
        phone.emit("locationRoute", p.status())
        return p.status()

    @reg.command("location.stop")
    async def c_stop(ctx, a):
        await ctx.resources.close(ROUTE_KEY, "released")
        return cur["player"].status() if cur["player"] else dict(IDLE)

    @reg.command("location.route")
    async def c_route(ctx, a):
        return cur["player"].status() if cur["player"] else dict(IDLE)

    @reg.welcome
    def snapshot(ctx):
        p = ctx.resources.handle(ROUTE_KEY)
        return [("locationRoute", p.status())] if p is not None else []
