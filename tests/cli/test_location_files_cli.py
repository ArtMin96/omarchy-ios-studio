"""`location pick-gpx`: the desktop's file chooser, and a playable file in demo mode."""
from __future__ import annotations

import json

import pytest

from iosstudio.core import desktop, output
from iosstudio.demo import demo
from iosstudio.device.features.location import core
from iosstudio.features import location_files


def data(capsys):
    return json.loads(capsys.readouterr().out)["data"]


@pytest.mark.parametrize("path", ["/home/me/run.gpx", None])
def test_pick(monkeypatch, capsys, path):
    seen = {}

    def choose(title, start, **kw):
        seen.update(kw, start=start)
        return path, "portal"
    monkeypatch.setattr(desktop, "choose", choose)
    assert location_files.cmd_pick_gpx({"start": "/tmp"}) == 0
    assert data(capsys) == {"path": path}
    assert (seen["extensions"], seen["what"], seen["start"]) == (("gpx",), "file", "/tmp")
    location_files.cmd_pick_gpx({})
    assert seen["start"]


def test_no_chooser(monkeypatch):
    def choose(*a, **k):
        raise output.HelperError("no-picker", "No chooser.")
    monkeypatch.setattr(desktop, "choose", choose)
    with pytest.raises(output.HelperError):
        location_files.cmd_pick_gpx({})


def test_demo(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert demo.run("location", "pick-gpx", {}) == 0
    assert core.read_gpx(data(capsys)["path"]).timed
    assert demo.run("location", "nope", {}) != 0
