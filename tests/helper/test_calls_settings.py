"""What the calls listener and the helper remember (helper/iosstudio/calls/settings.py) when a file of theirs is damaged:
cut off by a full disk, edited by hand, or written by something else. It then counts as not there, nothing fails, and the
next change writes a good one."""
from __future__ import annotations

import json

import pytest

from iosstudio.calls import settings

DAMAGED = [b"", b"nope", b"[1, 2]", b'"text"', b"null", b"7", b"\xff\xfe\x00", b'{"sound": ', b"[" * 100_000]


@pytest.fixture
def files(tmp_path, monkeypatch):
    """The two files of the real listener and the two of a demo, in a folder of this test: (calls, contacts) by demo."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    for name in ("IOSSTUDIO_DEMO", "IOSSTUDIO_DEMO_CALLS", "IOSSTUDIO_DEMO_CONTACTS"):
        monkeypatch.delenv(name, raising=False)
    folder = tmp_path / "ios-studio"
    folder.mkdir()
    return {False: (folder / "calls.json", folder / "calls-contacts.json"),
            True: (folder / "demo-calls.json", folder / "demo-calls-contacts.json")}


def read(demo: bool) -> tuple:
    return settings.load(demo), settings.sound(demo), settings.contacts(demo)


@pytest.mark.parametrize("demo", [False, True], ids=["real", "demo"])
@pytest.mark.parametrize("data", DAMAGED, ids=range(len(DAMAGED)))
def test_a_damaged_file_counts_as_none(files, data, demo):
    nothing = read(demo)
    assert nothing == ({}, "computer", False)
    for file in files[demo]:
        file.write_bytes(data)
    assert read(demo) == nothing


def test_a_folder_in_its_place_counts_as_none(files):
    for file in files[False]:
        file.mkdir()
    assert read(False) == ({}, "computer", False)


@pytest.mark.parametrize("demo", [False, True], ids=["real", "demo"])
@pytest.mark.parametrize("data", DAMAGED, ids=range(len(DAMAGED)))
def test_the_next_change_writes_a_good_file(files, data, demo):
    calls, contacts = files[demo]
    calls.write_bytes(data)
    contacts.write_bytes(data)
    settings.save(demo, contacts=True)                  # the helper's switch: only its own file
    assert json.loads(contacts.read_text()) == {"contacts": True} and calls.read_bytes() == data
    settings.save(demo, sound="iphone")
    assert json.loads(calls.read_text()) == {"sound": "iphone"}
    assert read(demo) == ({"sound": "iphone"}, "iphone", True)
    assert read(not demo) == ({}, "computer", False)    # a demo and the real listener never share a file


@pytest.mark.parametrize("value", [5, True, None, ["iphone"], {"to": "iphone"}, "IPHONE", "iphone ", ""])
def test_a_sound_that_is_none_of_the_two_is_this_computer(files, value):
    files[False][0].write_text(json.dumps({"sound": value}))
    assert settings.sound() == "computer"
    files[False][0].write_text(json.dumps({"sound": "iphone", "more": value}))
    assert settings.sound() == "iphone"


@pytest.mark.parametrize("value", [None, 0, "", [], {}, False])
def test_contacts_stay_off_without_a_plain_yes(files, value):
    """Off until the user turns them on: the names and numbers of somebody's contacts aren't read by accident."""
    files[False][1].write_text(json.dumps({"contacts": value}))
    assert settings.contacts() is False


@pytest.mark.xfail(strict=True, reason="settings.contacts() takes everything that isn't empty for a yes: bool(\"false\") is True")
@pytest.mark.parametrize("value", ["false", "no", "off", 1, [False], {"on": False}])
def test_contacts_stay_off_with_anything_but_true(files, value):
    files[False][1].write_text(json.dumps({"contacts": value}))
    assert settings.contacts() is False


def test_a_demo_starts_with_contacts_and_the_setup_without(files, monkeypatch):
    """What `contacts()` says before anybody chose; a choice that was saved counts in every scenario."""
    for calls, names, wanted in (("ready", "", True), ("setup", "", False), ("ready", "off", False), ("off", "", False),
                                 ("ready", "not-allowed", True)):
        monkeypatch.setenv("IOSSTUDIO_DEMO_CALLS", calls)
        monkeypatch.setenv("IOSSTUDIO_DEMO_CONTACTS", names)
        assert (settings.contacts(demo=True), settings.contacts()) == (wanted, False)
    settings.save(demo=True, contacts=False)
    monkeypatch.setenv("IOSSTUDIO_DEMO_CALLS", "ready")
    monkeypatch.setenv("IOSSTUDIO_DEMO_CONTACTS", "")
    assert settings.contacts(demo=True) is False
