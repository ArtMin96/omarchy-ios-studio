"""The iPhone's display settings (light/dark, text size, contrast, motion, ...), shared by real.py and demo.py.

They are the user's real settings, so the values from before iOS Studio's first change are written to a small file
per iPhone *before* anything changes, and stay there until they're back:

    original   setting -> the user's own value; null for the ones an iPhone can only be told (WRITE_ONLY)
    written    WRITE_ONLY setting -> what iOS Studio set last (the only thing known about it)
    hold       setting -> its value before a client's temporary change (always a subset of `original`)

appearance.set keeps a change until appearance.reset. With `hold: true` the change belongs to the client: it's the
d.resources resource "appearance", and it ends on appearance.release, when the client disconnects, after HOLD_S or
at shutdown, which puts back what was there before the hold (not necessarily the user's own values). A put-back that
can't reach the phone is tried again once it's connected, also by the next daemon.

Protocol: docs/deviced-protocol.md#appearance. Stdlib only.
"""
from __future__ import annotations

import asyncio
import copy
import time
from pathlib import Path
from typing import Any, Callable

from iosstudio.core import fileio
from iosstudio.core.output import HelperError

KEY = "appearance"
HOLD_S = 1800              # a temporary change ends by itself after this long without another appearance.set
SETTLE = (0.2, 0.4, 0.8)   # waits between looks at whether the iPhone took a change
FORGET_S = 30              # a value that is the user's own again is forgotten once iOS had time to report changes
RETRY_S = (0, 5, 20, 60)   # put-back attempts after one that couldn't reach the iPhone

STYLES = ("light", "dark")
TEXT_SIZES = ("extraSmall", "small", "medium", "large", "extraLarge", "extraExtraLarge", "extraExtraExtraLarge",
              "accessibilityMedium", "accessibilityLarge", "accessibilityExtraLarge", "accessibilityExtraExtraLarge",
              "accessibilityExtraExtraExtraLarge")
# The only filter name seen on the wire. A filter the user already has on is read, shown and restored whatever it is.
COLOR_FILTERS = ("Protanopia",)
SWITCHES = ("increaseContrast", "reduceMotion", "reduceTransparency", "showBorders")
SETTINGS = ("style", "textSize", *SWITCHES, "colorFilter", "liquidGlass")
# No getter on the iPhone. The value is what restoring falls back to: nobody can know the user's own.
WRITE_ONLY = {"increaseContrast": False, "liquidGlass": 1.0}
READABLE = tuple(k for k in SETTINGS if k not in WRITE_ONLY)


class Unsupported(Exception):
    """The iPhone refused one setting (its iOS doesn't have it)."""


def bad(message: str) -> HelperError:
    return HelperError("bad-args", message)


def clean(values: Any) -> dict[str, Any]:
    """`values` of appearance.set, checked. A colour filter becomes the dict the iPhone uses."""
    if not isinstance(values, dict):
        raise bad("values must be an object such as {\"style\": \"dark\"}.")
    out: dict[str, Any] = {}
    for key, v in values.items():
        if key == "style":
            if v not in STYLES:
                raise bad("The appearance is light or dark.")
        elif key == "textSize":
            if v not in TEXT_SIZES:
                raise bad(f"The text size is one of: {', '.join(TEXT_SIZES)}.")
        elif key in SWITCHES:
            if not isinstance(v, bool):
                raise bad(f"{key} is true or false.")
        elif key == "colorFilter":
            if v == "off":
                v = {"enabled": False}
            elif v in COLOR_FILTERS:
                v = {"enabled": True, "type": v, "intensity": 1.0}
            else:
                raise bad(f"The colour filter is one of: off, {', '.join(COLOR_FILTERS)}.")
        elif key == "liquidGlass":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise bad("The Liquid Glass opacity is a number from 0 to 1.")
            v = float(v)
        else:
            raise bad(f"Unknown setting {key!r}. Known: {', '.join(SETTINGS)}.")
        out[key] = v
    return out


def show(key: str, value: Any) -> Any:
    """A setting's value as clients see it: a colour filter is its name, or "off"."""
    if key == "colorFilter" and isinstance(value, dict):
        return (value.get("type") or "on") if value.get("enabled") else "off"
    return value


def same(key: str, a: Any, b: Any) -> bool:
    if key == "colorFilter" and isinstance(a, dict) and isinstance(b, dict):
        if not a.get("enabled") or not b.get("enabled"):
            return bool(a.get("enabled")) == bool(b.get("enabled"))
        ia, ib = a.get("intensity"), b.get("intensity")
        return a.get("type") == b.get("type") and (ia is None or ib is None or abs(ia - ib) < 0.01)
    return a == b


class Store:
    """What is remembered per iPhone: <folder>/<udid>.json, only while something is changed. folder None = memory."""

    def __init__(self, folder: Path | None):
        self.folder = folder
        self._mem: dict[str, dict] = {}

    def _path(self, udid: str) -> Path:
        return self.folder / ("".join(c if c.isalnum() or c in "-_" else "_" for c in udid) + ".json")

    def load(self, udid: str) -> dict:
        if udid not in self._mem:
            raw = fileio.load_json(self._path(udid), {}) if self.folder else {}
            raw = raw if isinstance(raw, dict) else {}
            part = {name: {k: v for k, v in (raw.get(name) if isinstance(raw.get(name), dict) else {}).items()
                           if k in SETTINGS and (v is not None or k in WRITE_ONLY)}
                    for name in ("original", "written", "hold")}
            part["hold"] = {k: v for k, v in part["hold"].items() if k in part["original"]}
            self._mem[udid] = {**part, "at": raw.get("at") if isinstance(raw.get("at"), (int, float)) else 0.0}
        return copy.deepcopy(self._mem[udid])

    def save(self, udid: str, saved: dict) -> None:
        if self.folder:
            if saved["original"]:
                fileio.save_json(self._path(udid), {"udid": udid, **saved})
            else:
                self._path(udid).unlink(missing_ok=True)
        self._mem[udid] = copy.deepcopy(saved)


class Appearance:
    """The four commands over a `phone` with async read(s, key) and write(s, key, value), which raise Unsupported
    for a setting the iPhone refuses. session(d, args) -> s (has .udid); ready(d, s) checks the requirements;
    connected(s) waits until the phone can be reached and raises if it won't be."""

    def __init__(self, phone, store: Store, *, session: Callable, ready: Callable, connected: Callable,
                 emit: Callable[[str, Any], None], log: Callable[[str], None]):
        self.phone, self.store = phone, store
        self.session, self.ready, self.connected = session, ready, connected
        self.emit, self.log = emit, log
        self.lock = asyncio.Lock()
        self.held_by: str | None = None
        self.retries: dict[str, asyncio.Task] = {}    # udid -> the background put-back

    # -- the phone
    async def _read_all(self, s) -> dict[str, Any]:
        """Every readable setting; the ones this iPhone refuses are left out."""
        out, last = {}, None
        for key in READABLE:
            try:
                out[key] = await self.phone.read(s, key)
            except Unsupported as exc:
                last = exc
        if not out:
            raise HelperError("appearance-unavailable", "Your iPhone didn't answer for its display settings. Unlock "
                              "it and try again.", None, str(last))
        return out

    async def _settle(self, s, now: dict, wanted: dict) -> list[str]:
        """Re-read the changed settings into `now` until they match; the names of those that don't."""
        left = [k for k in wanted if k in READABLE]
        for delay in (*SETTLE, None):
            for key in left:
                now[key] = await self.phone.read(s, key)
            left = [k for k in left if not same(k, now[k], wanted[k])]
            if not left or delay is None:
                return left
            await asyncio.sleep(delay)
        return left

    # -- what is remembered
    @staticmethod
    def _note(saved: dict, key: str, value: Any) -> None:
        """`value` was written: a setting that is the user's own again needs no remembering."""
        saved["at"] = time.time()
        if key in WRITE_ONLY:
            saved["written"][key] = value
        elif key not in saved["hold"] and key in saved["original"] and same(key, value, saved["original"][key]):
            saved["original"].pop(key)

    def _view(self, d, s, saved: dict, now: dict) -> dict:
        rows = []
        for key in SETTINGS:
            readable = key in READABLE
            value = now.get(key) if readable else saved["written"].get(key)
            original = saved["original"].get(key)
            changed = (original is not None and key in now and not same(key, value, original)) if readable \
                else key in saved["written"]
            rows.append({"key": key, "value": show(key, value), "readable": readable,
                         "available": not readable or key in now, "changed": changed,
                         "original": show(key, original) if changed else None})
        return {"udid": s.udid, "settings": rows, "changed": sum(r["changed"] for r in rows),
                "heldBy": self.held_by if d.resources.held(KEY) else None}

    def _announce(self, view: dict) -> dict:
        self.emit(KEY, view)
        return view

    # -- putting back
    async def _end_hold(self, s, saved: dict) -> None:
        """Back to the values from before the hold. What was put back is saved even if a later one fails."""
        if not saved["hold"]:
            return
        try:
            for key, before in list(saved["hold"].items()):
                try:
                    await self.phone.write(s, key, WRITE_ONLY[key] if before is None else before)
                except Unsupported as exc:    # trying again won't help; `original` still offers it in Restore
                    self.log(f"appearance: {key} couldn't be put back: {exc}")
                    saved["hold"].pop(key)
                    continue
                saved["hold"].pop(key)
                self._note(saved, key, before)
                if before is None:            # write-only and never set by iOS Studio before: unknown again
                    saved["written"].pop(key, None)
                    saved["original"].pop(key, None)
        finally:
            self.store.save(s.udid, saved)

    async def _put_back(self, d, s) -> None:
        async with self.lock:
            if d.resources.held(KEY):   # a new temporary change started meanwhile and took care of it
                return
            saved = self.store.load(s.udid)
            wanted = {k: v for k, v in saved["hold"].items() if v is not None}
            await self._end_hold(s, saved)
            now = await self._read_all(s)
            await self._settle(s, now, wanted)
            self._announce(self._view(d, s, saved, now))

    async def _closed(self, d, s, reason: str) -> None:
        """The hold ended without appearance.release (Resources close_fn)."""
        try:
            await self._put_back(d, s)
        except BaseException as exc:
            self.log(f"appearance: couldn't put the settings back ({reason}): {exc!r}")
            if reason not in ("shutdown", "session"):   # recover() picks those up later
                self.retry(d, s)
            raise

    def retry(self, d, s) -> None:
        """Put an ended hold back in the background, as soon as the iPhone can be reached."""
        if s.udid not in self.retries:
            t = self.retries[s.udid] = d.bg.spawn(self._retry(d, s), name=f"appearance-{s.udid}")
            t.add_done_callback(lambda _t: self.retries.pop(s.udid, None))

    async def _retry(self, d, s) -> None:
        for delay in RETRY_S:
            await asyncio.sleep(delay)
            try:
                await self.connected(s)
                return await self._put_back(d, s)
            except Exception as exc:  # noqa: BLE001
                self.log(f"appearance: putting the settings back failed: {exc!r}")

    def recover(self, d, s) -> None:
        """A hold nobody has any more (the last daemon crashed, or the phone was gone at the end): put it back."""
        if self.store.load(s.udid)["hold"] and not d.resources.held(KEY):
            self.retry(d, s)

    # -- commands
    async def get(self, d, a: dict) -> dict:
        s = self.session(d, a)
        async with self.lock:
            await self.ready(d, s)
            saved = self.store.load(s.udid)
            if not d.resources.held(KEY):
                await self._end_hold(s, saved)
            now = await self._read_all(s)
            # Put back on the iPhone itself, in Settings: nothing left to restore. Not right after a change, when
            # iOS may still report the value from before it.
            if time.time() - saved["at"] > FORGET_S:
                gone = [k for k, v in saved["original"].items()
                        if k in now and k not in saved["hold"] and same(k, v, now[k])]
                if gone:
                    saved["original"] = {k: v for k, v in saved["original"].items() if k not in gone}
                    self.store.save(s.udid, saved)
            return self._view(d, s, saved, now)

    async def set(self, d, a: dict) -> dict:
        values, hold = clean(a.get("values")), a.get("hold") is True
        if not values and not hold:
            raise bad("Pick at least one setting to change.")
        s, client = self.session(d, a), d.client()
        async with self.lock:
            if d.resources.held(KEY) and not (hold and d.resources.holds(KEY, client)):
                raise HelperError("busy", "A screenshot run is changing your iPhone's display settings right now. Wait "
                                  "for it to finish, or press Restore.")
            await self.ready(d, s)
            saved = self.store.load(s.udid)
            if not d.resources.held(KEY):
                await self._end_hold(s, saved)
            now = await self._read_all(s)
            targets = dict(values)
            for key in values:
                if key in READABLE and key not in now:
                    raise HelperError("not-supported", f"This iPhone's iOS doesn't let iOS Studio change {key}.")
                if show(key, now.get(key)) == "on" and key == "colorFilter":
                    raise HelperError("not-supported", "A colour filter is on, but your iPhone didn't say which one, so "
                                      "it couldn't be put back. Nothing was changed.")
                before = now.get(key) if key in READABLE else saved["written"].get(key)
                saved["original"].setdefault(key, now.get(key))
                if hold:
                    saved["hold"].setdefault(key, before)
            if hold:   # a hold's set replaces its previous one: the rest goes back to what it was
                for key, before in saved["hold"].items():
                    if key not in values:
                        targets[key] = WRITE_ONLY[key] if before is None else before
            try:
                self.store.save(s.udid, saved)
            except OSError as exc:
                raise HelperError("failed", "Couldn't save your iPhone's own settings on this computer (is the disk "
                                  "full?), so nothing was changed.", None, str(exc)) from None
            if hold:
                self.held_by = getattr(client, "name", None) or "background"
                await d.resources.acquire(KEY, client, lambda: True, lambda _h, why: self._closed(d, s, why),
                                          scope="session", timeout=HOLD_S)
                d.resources.touch(KEY)
            try:
                for key, value in targets.items():
                    try:
                        await self.phone.write(s, key, value)
                    except Unsupported as exc:
                        raise HelperError("not-supported", f"Your iPhone didn't accept the change to {key}.", None,
                                          str(exc)) from None
                    except BaseException:     # no answer: the iPhone may have taken it
                        self._note(saved, key, value)
                        raise
                    self._note(saved, key, value)
            finally:
                # a write-only setting that was never written has nothing to restore
                for key in [k for k in saved["original"] if k in WRITE_ONLY and k not in saved["written"]]:
                    saved["original"].pop(key)
                    saved["hold"].pop(key, None)
                self.store.save(s.udid, saved)
            missed = await self._settle(s, now, targets)
            return {**self._announce(self._view(d, s, saved, now)), "unconfirmed": missed}

    async def release(self, d, a: dict) -> dict:
        s, client = self.session(d, a), d.client()
        async with self.lock:       # a set still running (its caller gave up on it) finishes first
            if not d.resources.holds(KEY, client):
                return {"released": False, "restored": not self.store.load(s.udid)["hold"]}
            d.resources.forget(KEY)
        try:
            await self._put_back(d, s)
        except BaseException as exc:
            self.log(f"appearance: couldn't put the settings back (released): {exc!r}")
            self.retry(d, s)
            if not isinstance(exc, Exception):
                raise
            return {"released": True, "restored": False}
        return {"released": True, "restored": True}

    async def reset(self, d, a: dict) -> dict:
        """The user's own values. Also works during somebody's hold, which then has nothing left to put back."""
        s = self.session(d, a)
        async with self.lock:
            await self.ready(d, s)
            saved = self.store.load(s.udid)
            now = await self._read_all(s)
            wanted, assumed, failed = {}, [], []
            try:
                for key, own in list(saved["original"].items()):
                    value = WRITE_ONLY[key] if key in WRITE_ONLY else own
                    try:
                        await self.phone.write(s, key, value)
                    except Unsupported as exc:
                        self.log(f"appearance: {key} couldn't be restored: {exc}")
                        failed.append(key)
                        continue
                    for part in ("original", "written", "hold"):
                        saved[part].pop(key, None)
                    wanted[key] = value
                    if key in WRITE_ONLY:
                        assumed.append({"key": key, "value": value})
            finally:
                self.store.save(s.udid, saved)
            failed += await self._settle(s, now, wanted)
            return {**self._announce(self._view(d, s, saved, now)), "restored": [k for k in wanted if k not in failed],
                    "assumed": assumed, "failed": failed}


def register(reg, ap: Appearance) -> None:
    reg.command("appearance.get", ap.get)
    reg.command("appearance.set", ap.set)
    reg.command("appearance.release", ap.release)
    reg.command("appearance.reset", ap.reset)

    @reg.on_shutdown
    def stop_retries(_d):
        for t in list(ap.retries.values()):
            t.cancel()
