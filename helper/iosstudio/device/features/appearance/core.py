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
FRESH_S = 15               # how long a read of every setting stands in for the ones a command doesn't change
FORGET_S = 30              # a value that is the user's own again is forgotten once iOS had time to report changes
RETRY_S = (0, 5, 20, 60)   # put-back attempts after one that couldn't reach the iPhone
# While the developer image isn't on this computer the put-back waits for it, however long that takes: its download is
# running, or it failed (no internet). It ends with the session, and the file then brings it back.
IMAGE_WAIT_S = {"ddi-downloading": 20, "ddi-download": 300}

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


def _unit(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1


def _name(v: Any) -> bool:
    return isinstance(v, str) and 0 < len(v) <= 100


def storable(key: str, v: Any) -> bool:
    """Is `v` a value of `key` that can be written to the iPhone? For the file, which may be damaged. A text size or
    filter this version doesn't know is fine: the iPhone's own values are remembered as they were read."""
    if key == "colorFilter":
        if not isinstance(v, dict) or not isinstance(v.get("enabled"), bool):
            return False
        kind, intensity = v.get("type"), v.get("intensity")
        return (_name(kind) or kind is None and not v["enabled"]) and (intensity is None or _unit(intensity))
    if key == "style":
        return v in STYLES
    if key in SWITCHES:
        return isinstance(v, bool)
    if key == "liquidGlass":
        return _unit(v)
    return key == "textSize" and _name(v)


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
                           if storable(k, v) or v is None and k in WRITE_ONLY and name != "written"}
                    for name in ("original", "written", "hold")}
            part["written"] = {k: v for k, v in part["written"].items() if k in WRITE_ONLY}
            part["hold"] = {k: v for k, v in part["hold"].items() if k in part["original"]}
            at = raw.get("at")
            known = isinstance(at, (int, float)) and 0 <= at <= time.time()      # not NaN, and not in the future
            self._mem[udid] = {**part, "at": at if known else 0.0}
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
        self.retries: dict[str, tuple[Any, asyncio.Task]] = {}    # udid -> (its session, the background put-back)
        self.seen: tuple[str, float, dict] = ("", 0.0, {})        # udid, when (monotonic), the settings then

    # -- the phone
    async def _read(self, s, keys=READABLE) -> dict[str, Any]:
        """Every readable setting; the ones this iPhone refuses are left out. Each read opens a connection, so with
        `keys` (what a command is about) the others may be from a moment ago."""
        udid, at, seen = self.seen
        known = seen if udid == s.udid and time.monotonic() - at <= FRESH_S else {}
        out, last = {k: v for k, v in known.items() if k not in keys}, None
        if not out:
            at = time.monotonic()
        for key in READABLE:
            if key not in out:
                try:
                    out[key] = await self.phone.read(s, key)
                except Unsupported as exc:
                    last = exc
        if not out:
            raise HelperError("appearance-unavailable", "Your iPhone didn't answer for its display settings. Unlock "
                              "it and try again.", None, str(last))
        self.seen = (s.udid, at, dict(out))
        return out

    async def _write(self, s, key: str, value: Any) -> None:
        self.seen[2].pop(key, None)
        await self.phone.write(s, key, value)

    async def _settle(self, s, now: dict, wanted: dict, *, just_read: bool = False) -> list[str]:
        """Re-read the changed settings into `now` until they match; the names of those that don't. just_read:
        `now` was read after the change, so only what doesn't match yet is read again."""
        left = [k for k in wanted if k in READABLE and not (just_read and same(k, now.get(k), wanted[k]))]
        if not left:
            return left
        for delay in (*SETTLE, None):
            for key in left:
                now[key] = await self.phone.read(s, key)
                if same(key, now[key], wanted[key]):
                    self.seen[2][key] = now[key]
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
                    await self._write(s, key, WRITE_ONLY[key] if before is None else before)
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
            now = await self._read(s, wanted)
            await self._settle(s, now, wanted, just_read=True)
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
        """Put an ended hold back in the background, as soon as the iPhone can be reached. One per iPhone: a new
        session (another iPhone was selected in between) takes over from the old one's, which can't reach it."""
        if s.udid in self.retries:
            if self.retries[s.udid][0] is s:
                return
            self.stop_retry(self.retries[s.udid][0])
        t = d.bg.spawn(self._retry(d, s), name=f"appearance-{s.udid}")
        self.retries[s.udid] = (s, t)
        t.add_done_callback(lambda t: self.retries.get(s.udid) == (s, t) and self.retries.pop(s.udid))

    def stop_retry(self, s) -> None:
        """`s` ended: what is left to put back stays in the file, for recover() on the next session."""
        if self.retries.get(s.udid, (None,))[0] is s:
            self.retries.pop(s.udid)[1].cancel()

    async def _retry(self, d, s) -> None:
        left = iter(RETRY_S)
        delay = next(left)
        while delay is not None:
            await asyncio.sleep(delay)
            try:
                await self.connected(s)
                if self.store.load(s.udid)["hold"]:
                    await self.ready(d, s)      # an iPhone that restarted has no developer image any more
                return await self._put_back(d, s)
            except Exception as exc:  # noqa: BLE001
                self.log(f"appearance: putting the settings back failed: {exc!r}")
                delay = IMAGE_WAIT_S.get(getattr(exc, "code", "")) or next(left, None)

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
            now = await self._read(s)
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
            now = await self._read(s, values)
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
                        await self._write(s, key, value)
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
            wanted, assumed, failed = {}, [], []
            try:
                for key, own in list(saved["original"].items()):
                    value = WRITE_ONLY[key] if key in WRITE_ONLY else own
                    try:
                        await self._write(s, key, value)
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
            now = await self._read(s, wanted)
            failed += await self._settle(s, now, wanted, just_read=True)
            return {**self._announce(self._view(d, s, saved, now)), "restored": [k for k in wanted if k not in failed],
                    "assumed": assumed, "failed": failed}


def register(reg, ap: Appearance) -> None:
    reg.command("appearance.get", ap.get)
    reg.command("appearance.set", ap.set)
    reg.command("appearance.release", ap.release)
    reg.command("appearance.reset", ap.reset)

    @reg.on_session_end
    def session_ended(_d, s):
        ap.stop_retry(s)

    @reg.on_shutdown
    def stop_retries(_d):
        for s, _t in list(ap.retries.values()):
            ap.stop_retry(s)
