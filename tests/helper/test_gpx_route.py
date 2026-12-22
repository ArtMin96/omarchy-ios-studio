"""GPX routes (device/features/location/core.py): reading files safely, and moving along them."""
from __future__ import annotations

import asyncio
import os

import pytest

from iosstudio.demo import location_files
from iosstudio.device.features.location import core
from iosstudio.device.protocol import DeviceError


def write(tmp_path, body, name="route.gpx"):
    p = tmp_path / name
    p.write_bytes(body if isinstance(body, bytes) else body.encode())
    return p


def gpx(inner):
    return f'<?xml version="1.0"?><gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">{inner}</gpx>'


def pt(lat, lon, time=None, tag="trkpt"):
    t = f"<time>{time}</time>" if time else ""
    return f'<{tag} lat="{lat}" lon="{lon}">{t}</{tag}>'


def code(path):
    with pytest.raises(DeviceError) as e:
        core.read_gpx(path)
    return e.value


def test_track_with_times(tmp_path):
    p = write(tmp_path, gpx("<metadata><time>2020-01-01T00:00:00Z</time></metadata><trk><name> My\n  run </name><trkseg>"
                            + pt(1, 2, "2026-01-01T10:00:00Z") + pt(1, 2.001, "2026-01-01T10:00:10.5Z")
                            + pt(1, 2.002, "2026-01-01T12:00:31+02:00") + "</trkseg></trk>" + pt(9, 9, tag="wpt")))
    r = core.read_gpx(p)
    assert r.name == "My run" and r.timed
    assert r.points == [(1, 2), (1, 2.001), (1, 2.002)]
    assert r.times == [0, 10.5, 31]
    assert r.describe() == {"file": str(p), "name": "My run", "points": 3, "metres": round(r.metres), "duration": 31.0,
                            "timed": True}
    assert 220 < r.metres < 224


def test_waypoints_and_no_times_use_walking_pace(tmp_path):
    r = core.read_gpx(write(tmp_path, gpx(pt(0, 0, tag="wpt") + pt(0, 0.01, tag="wpt")), "Loop.gpx"))
    assert r.name == "Loop" and not r.timed
    assert r.duration == pytest.approx(r.metres / core.WALK_MPS)
    assert r.at(r.duration / 2) == (0, 0.005)
    assert r.at(-1) == (0, 0) and r.at(1e9) == (0, 0.01)


def test_odd_times(tmp_path):
    same = "2026-01-01T10:00:00Z"
    r = core.read_gpx(write(tmp_path, gpx(pt(0, 0, same) + pt(0, 0.01, same))))
    assert not r.timed and r.duration > 700          # one time on every point: walk, don't jump
    r = core.read_gpx(write(tmp_path, gpx(pt(0, 0, same) + pt(0, 1, "2026-01-02T10:00:00Z") + pt(0, 1, "2020-01-01T00:00:00Z"))))
    assert r.times == [0, core.MAX_GAP_S, core.MAX_GAP_S]      # a day's pause is cut, going back in time ignored
    r = core.read_gpx(write(tmp_path, gpx(pt(0, 0, "yesterday") + pt(0, 0.01, "nope"))))
    assert not r.timed


def test_single_point_and_the_date_line(tmp_path):
    r = core.read_gpx(write(tmp_path, gpx(pt(5, 6))))
    assert r.duration == 0 and r.at(0) == (5, 6)
    r = core.read_gpx(write(tmp_path, gpx(pt(0, 179.99) + pt(0, -179.99))))
    assert r.metres < 3000
    assert abs(r.at(r.duration / 2)[1]) == 180


@pytest.mark.parametrize("body", [
    "", "not xml", "<gpx><trkpt", "<html></html>", gpx(""), gpx(pt(91, 0)), gpx(pt("nan", 0)), gpx('<trkpt lat="1"/>'),
    '<!DOCTYPE gpx [<!ENTITY a "b">]><gpx/>', '<!DOCTYPE gpx SYSTEM "file:///etc/passwd"><gpx/>',
    b'<?xml version="1.0" encoding="made-up"?><gpx/>', gpx("<extensions>" + "<a>" * 60 + "</a>" * 60 + "</extensions>")])
def test_bad_files(tmp_path, body):
    e = code(write(tmp_path, body))
    assert e.code == "bad-gpx" and e.message.endswith(".")


def test_refuses_what_could_hang_or_fill_memory(tmp_path, monkeypatch):
    assert code(tmp_path / "missing.gpx").code == "not-found"
    assert code(tmp_path).code == "bad-gpx"
    fifo = tmp_path / "pipe.gpx"
    os.mkfifo(fifo)
    assert code(fifo).code == "bad-gpx"
    p = write(tmp_path, gpx(pt(0, 0) * 5))
    monkeypatch.setattr(core, "MAX_POINTS", 4)
    assert "more than 4 points" in code(p).message
    monkeypatch.setattr(core, "MAX_BYTES", 100)
    assert "bigger than" in code(p).message


def test_bad_speeds():
    for v in (None, "fast", 0, -1, 101, float("nan")):
        with pytest.raises(DeviceError):
            core.parse_speed(v)
    assert core.parse_speed("2.5") == 2.5


def test_demo_file_plays(tmp_path):
    r = core.read_gpx(write(tmp_path, location_files.gpx()))
    assert r.name == location_files.NAME and r.timed and len(r.points) == len(location_files.WALK)
    assert r.duration == location_files.STEP_S * (len(location_files.WALK) - 1)


def test_player_speed_and_finish(tmp_path, monkeypatch):
    route = core.read_gpx(write(tmp_path, gpx(pt(0, 0, "2026-01-01T10:00:00Z") + pt(0, 0.1, "2026-01-01T10:00:10Z"))))
    now = [100.0]
    monkeypatch.setattr(core.time, "monotonic", lambda: now[0])
    sent, said = [], []

    async def go():
        p = core.Player(route, 1, said.append)

        async def apply(lat, lon):
            sent.append(lon)
            if len(sent) == 3:
                now[0] += 1          # one more second at the old speed ...
                p.set_speed(5)       # ... then five times as fast
            now[0] += 1
        monkeypatch.setattr(core, "TICK_S", 0)
        await p.run(apply)
        return p
    p = asyncio.run(go())
    assert sent == [0, 0.01, 0.02, 0.08, 0.1]
    assert p.state == "finished" and said[-1]["progress"] == 1 and said[-1]["active"]
    assert [round(s["elapsed"]) for s in said[:2]] == [0, 1]
