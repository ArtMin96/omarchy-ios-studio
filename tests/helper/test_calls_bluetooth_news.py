"""Which of BlueZ's property changes are news for the listener (wanted() in helper/iosstudio/calls/bluetooth.py). While
something searches for devices, BlueZ reports the signal strength of every device in range again and again; the thread
that receives the signals asks wanted() and drops those, so they never wake the listener's loop.

What is dropped must be exactly what Bluetooth.change() would have ignored: every case here is held against it.
"""
from __future__ import annotations

import pytest

from iosstudio.calls import bluetooth
from iosstudio.calls.bluetooth import ADAPTER, DEVICE, Bluetooth, wanted

IPHONE = {"Address": "AA:BB:CC:DD:EE:FF", "Alias": "Placeholder iPhone", "Paired": True, "Connected": False, "Class": 0x7A020C,
          "Icon": "phone", "Modalias": "bluetooth:v004Cp7A07dE601"}
# What BlueZ 5.88 sends for a device during a search, and for an adapter that searches (doc/org.bluez.Device.rst, Adapter.rst)
NOISE = [(DEVICE, {"RSSI": -60}), (DEVICE, {"TxPower": 4}), (DEVICE, {"ManufacturerData": {76: b"placeholder"}}),
         (DEVICE, {"ServiceData": {}}), (DEVICE, {"RSSI": -61, "TxPower": 4, "ManufacturerData": {}}), (DEVICE, {"UUIDs": []}),
         (DEVICE, {"ServicesResolved": True}), (DEVICE, {"Trusted": True}), (DEVICE, {"Blocked": False}), (DEVICE, {"Bonded": True}),
         (DEVICE, {"AdvertisingFlags": b""}), (DEVICE, {}), (ADAPTER, {"Discovering": True}), (ADAPTER, {"Discoverable": True}),
         (ADAPTER, {"Pairable": False}), (ADAPTER, {"UUIDs": []}), (ADAPTER, {"Class": 0x7C010C}), (ADAPTER, {})]
NEWS = [(DEVICE, {"Connected": True}), (DEVICE, {"Paired": True}), (DEVICE, {"Paired": False}), (DEVICE, {"Alias": "Placeholder"}),
        (DEVICE, {"Address": "AA:BB:CC:DD:EE:00"}), (DEVICE, {"Class": 0x240418}), (DEVICE, {"Icon": "computer"}),
        (DEVICE, {"Modalias": "usb:v05ACp12A8d1000"}), (DEVICE, {"RSSI": -60, "Connected": True}), (ADAPTER, {"Powered": False}),
        (ADAPTER, {"Alias": "placeholder"}), (ADAPTER, {"Discovering": False, "Powered": True})]


def seen(b: Bluetooth) -> tuple:
    """Everything the listener reads from it."""
    near = b.nearest()
    return (b.known, b.on, b.computer, near, b.name(near[1]), b.address(near[1]), b.iphones(True), b.iphones(False), b.adapters,
            b._adapters, b._devices, b._last)


def home() -> Bluetooth:
    """An adapter, a paired iPhone, and a stranger's device that is only near."""
    b = Bluetooth()
    b.load({"/hci0": {ADAPTER: {"Powered": True, "Alias": "placeholder-computer"}}, "/iphone": {DEVICE: dict(IPHONE)}})
    return b


@pytest.mark.parametrize("iface, props", NOISE, ids=lambda value: ",".join(value) if isinstance(value, dict) else value.rpartition(".")[2])
def test_noise_is_not_wanted_and_would_have_changed_nothing(iface, props):
    assert not wanted(iface, props)
    for path in ("/hci0" if iface == ADAPTER else "/iphone", "/stranger"):
        b = home()
        before = repr(seen(b))
        assert b.change(path, iface, props) is True          # True: nothing has to be asked for either
        assert repr(seen(b)) == before


@pytest.mark.parametrize("iface, props", NEWS, ids=lambda value: ",".join(value) if isinstance(value, dict) else value.rpartition(".")[2])
def test_news_is_wanted(iface, props):
    assert wanted(iface, props) and wanted(iface, iter(props))


def test_every_property_that_is_kept_is_wanted_and_no_other_interface():
    for iface, names in bluetooth._KEPT.items():
        assert all(wanted(iface, [name]) for name in names)
        assert not wanted(iface, [name.lower() for name in names])
    assert not wanted("org.bluez.MediaTransport1", ["Connected", "Powered"]) and not wanted("", ["Paired"])


def test_a_device_that_is_paired_just_now_is_noticed():
    """Its other properties aren't known: change() says that they have to be asked for. The filter must let that through."""
    b = home()
    assert wanted(DEVICE, {"Paired": True}) and b.change("/stranger", DEVICE, {"Paired": True}) is False
