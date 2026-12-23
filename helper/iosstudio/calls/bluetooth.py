"""What BlueZ says about this computer's Bluetooth and the paired iPhones, as plain data: no D-Bus here, telephony.py feeds it.

Only paired devices are kept: while a Bluetooth panel searches, BlueZ announces everything in the neighbourhood, and
reports the signal strength of each device again and again. wanted() tells that news apart from ours before it costs
the listener anything.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from iosstudio.calls.protocol import clean_text

ADAPTER, DEVICE = "org.bluez.Adapter1", "org.bluez.Device1"
NONE, PAIRED, CONNECTED, READY = "none", "paired", "connected", "ready"      # `iphone` of the protocol
MAX_DEVICES = 64
_KEPT = {ADAPTER: ("Powered", "Alias"), DEVICE: ("Address", "Alias", "Paired", "Connected", "Class", "Icon", "Modalias")}
_PHONE = 2                                                   # major device class
_APPLE = {"bluetooth:v004C", "usb:v05AC"}


def wanted(iface: str, names: Iterable[str]) -> bool:
    """Whether a change of these properties of an adapter or a device is news for us: one of them is kept. For the thread
    that receives BlueZ's signals (telephony.py), so that the others, RSSI, TxPower, ManufacturerData and the like, dozens
    a second during a search, never wake the listener's loop. `Paired` is kept: it is how a new iPhone is noticed."""
    kept = _KEPT.get(iface, ())
    return any(name in kept for name in names)


def is_iphone(props: dict[str, Any]) -> bool:
    """A phone, and not one that names another maker. Modalias can be missing: it comes with the phone's list of services."""
    kind = props.get("Class")
    if props.get("Icon") != "phone" and not (isinstance(kind, int) and kind >> 8 & 0x1F == _PHONE):
        return False
    maker = re.match(r"(?:bluetooth|usb):v[0-9A-F]{4}", str(props.get("Modalias") or ""))
    return not maker or maker.group() in _APPLE


class Bluetooth:
    def __init__(self):
        self.known = False                                   # BlueZ has answered, or isn't there
        self._adapters: dict[str, dict[str, Any]] = {}       # by D-Bus path
        self._devices: dict[str, dict[str, Any]] = {}
        self._last = ""                                      # the iPhone that was connected last

    # ---------------------------------------------------------------- what BlueZ sends

    def clear(self, known: bool) -> None:
        self.known = known
        self._adapters, self._devices = {}, {}

    def load(self, objects: dict[str, dict]) -> None:
        self.clear(True)
        for path, ifaces in objects.items():
            self.add(path, ifaces)

    def add(self, path: str, ifaces: dict[str, dict]) -> None:
        for iface, kept in _KEPT.items():
            if iface not in ifaces:
                continue
            props = {name: value for name, value in ifaces[iface].items() if name in kept}
            if iface == ADAPTER:
                self._adapters[path] = props
            elif props.get("Paired") and len(self._devices) < MAX_DEVICES:
                self._devices[path] = props
                self._see(path)

    def remove(self, path: str, ifaces: list[str]) -> None:
        if ADAPTER in ifaces:
            self._adapters.pop(path, None)
        if DEVICE in ifaces:
            self._devices.pop(path, None)

    def change(self, path: str, iface: str, props: dict[str, Any]) -> bool:
        """False when the device was paired just now, so the rest of it has to be asked for."""
        known = (self._adapters if iface == ADAPTER else self._devices).get(path)
        if known is None:
            return not (iface == DEVICE and props.get("Paired"))
        known.update((name, value) for name, value in props.items() if name in _KEPT[iface])
        if iface == DEVICE:
            if not known.get("Paired"):
                del self._devices[path]
            else:
                self._see(path)
        return True

    def _see(self, path: str) -> None:
        if self._devices[path].get("Connected") and is_iphone(self._devices[path]):
            self._last = path

    # ---------------------------------------------------------------- what it means

    @property
    def adapters(self) -> list[str]:
        return list(self._adapters)

    @property
    def on(self) -> bool:
        return any(a.get("Powered") for a in self._adapters.values())

    @property
    def computer(self) -> str:
        """This computer's name as a phone shows it."""
        return next((clean_text(a.get("Alias")) for a in self._adapters.values() if a.get("Powered")), "")

    def iphones(self, connected: bool) -> list[str]:
        """The paired ones that are connected or aren't, the one that was connected last first."""
        found = [path for path, d in self._devices.items() if bool(d.get("Connected")) is connected and is_iphone(d)]
        return sorted(found, key=lambda path: path != self._last)

    def nearest(self) -> tuple[str, str]:
        """How far the connection to an iPhone is, and its path."""
        for state, connected in ((CONNECTED, True), (PAIRED, False)):
            if found := self.iphones(connected):
                return state, found[0]
        return NONE, ""

    def name(self, path: str) -> str:
        return clean_text(self._devices.get(path, {}).get("Alias"))

    def name_of(self, address: str) -> str:
        return next((self.name(path) for path in self._devices if self.address(path) == address.upper()), "")

    def address(self, path: str) -> str:
        return str(self._devices.get(path, {}).get("Address", "")).upper()
