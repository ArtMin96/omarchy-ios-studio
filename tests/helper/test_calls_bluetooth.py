"""Which paired device is the iPhone, and how far its connection is (iosstudio/calls/bluetooth.py)."""
from __future__ import annotations

import pytest

from iosstudio.calls.bluetooth import ADAPTER, DEVICE, MAX_DEVICES, Bluetooth, is_iphone

IPHONE = {"Address": "aa:bb:cc:dd:ee:ff", "Alias": "Alex's\niPhone", "Paired": True, "Connected": False, "Class": 0x7A020C,
          "Icon": "phone", "Modalias": "bluetooth:v004Cp7A07dE601"}


@pytest.mark.parametrize("props, wanted", [
    (IPHONE, True),
    ({"Class": 0x7A020C}, True),                                         # before its list of services came
    ({"Icon": "phone", "Modalias": "usb:v05ACp12A8d1000"}, True),
    ({**IPHONE, "Modalias": "bluetooth:v0075p0100d0201"}, False),        # another maker's phone
    ({"Class": 0x240418, "Icon": "audio-headphones", "Modalias": "bluetooth:v004Cp200E"}, False),    # AirPods
    ({"Class": 0x38010C, "Icon": "computer", "Modalias": "bluetooth:v004Cp1234"}, False),            # a Mac
    ({"Modalias": "bluetooth:v004Cp1234"}, False),
    ({}, False),
])
def test_what_an_iphone_is(props, wanted):
    assert is_iphone(props) is wanted


def test_from_nothing_to_connected():
    b = Bluetooth()
    assert not b.known and not b.on and b.computer == "" and b.nearest() == ("none", "")
    b.load({"/hci0": {ADAPTER: {"Powered": True, "Alias": "omar\u202echy"}}})
    assert b.known and b.on and b.computer == "omarchy"
    b.add("/a", {DEVICE: {**IPHONE, "Paired": False, "RSSI": -60}})      # only near
    assert b.nearest() == ("none", "") and b.change("/a", DEVICE, {"RSSI": -50})
    assert b.change("/a", DEVICE, {"Paired": True}) is False             # the rest has to be asked for
    b.load({"/hci0": {ADAPTER: {"Powered": True}}, "/a": {DEVICE: IPHONE}})
    assert b.nearest() == ("paired", "/a") and (b.name("/a"), b.address("/a")) == ("Alex's iPhone", "AA:BB:CC:DD:EE:FF")
    assert b.change("/a", DEVICE, {"Connected": True}) and b.nearest() == ("connected", "/a")
    assert b.change("/a", DEVICE, {"Paired": False}) and b.nearest() == ("none", "")
    b.change("/hci0", ADAPTER, {"Powered": False})
    assert not b.on and b.computer == ""


def test_the_iphone_connected_last_comes_first():
    b = Bluetooth()
    b.load({f"/{n}": {DEVICE: IPHONE} for n in "abc"})
    assert b.nearest() == ("paired", "/a")                               # not known: the first
    b.change("/b", DEVICE, {"Connected": True})
    b.change("/b", DEVICE, {"Connected": False})
    assert b.nearest() == ("paired", "/b") and b.iphones(connected=False) == ["/b", "/a", "/c"]
    b.remove("/b", [DEVICE])
    assert b.nearest() == ("paired", "/a")
    b.change("/c", DEVICE, {"Connected": True})
    assert b.nearest() == ("connected", "/c") and b.iphones(connected=True) == ["/c"]


def test_only_what_is_needed_is_kept():
    b = Bluetooth()
    for n in range(MAX_DEVICES + 20):
        b.add(f"/{n}", {DEVICE: {**IPHONE, "UUIDs": ["x"] * 50}})
    assert len(b._devices) == MAX_DEVICES and "UUIDs" not in b._devices["/0"]
