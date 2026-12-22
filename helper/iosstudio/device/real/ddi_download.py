"""Downloading the developer image, apart from the work on the phone.

pymobiledevice3's auto_mount downloads the image itself (20 MB from GitHub, often 4 minutes) with a
blocking request on the event loop: every other request and the phone's connection freeze meanwhile. So the daemon
fills pymobiledevice3's cache first, from a thread, and auto_mount then finds a complete one.

ImageDownload is the daemon's one download. Requests join it, and it keeps going when the client that started it
leaves. It has no total time limit, only STALL_S without data. GitHub limits the speed of each connection (about
80 KB/s was measured), so the image comes in PARTS ranges at once, which is about as many times faster.

What arrives isn't trusted: HTTPS only (redirects too), fixed file names, a size limit per file, the build id and the
SHA-384 digests in the image's BuildManifest. The files are streamed into a private folder (0700) beside the cache,
which replaces the cached folder in one rename once everything is checked and on disk. So a failed or interrupted
download changes nothing.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import errno
import hashlib
import http.client
import os
import plistlib
import shutil
import socket
import ssl
import tempfile
import threading
import time
import types
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from iosstudio.core.output import fix
from iosstudio.device.protocol import DeviceError

STALL_S = 30.0          # no data for this long ends the download
CONNECT_S = 8.0         # one address of the server; the next one is tried after that
ABORT_S = 2.0           # an aborted thread is waited for this long (only a DNS lookup can take longer)
IMPLICIT_WAIT_S = 8.0   # a screenshot, a launch, ... waits until the download is this old, then answers ddi-downloading
EVENT_S = 0.25          # at least this long between two progress events
CHUNK = 64 << 10
PARTS = 4               # connections for the image; one more has the small files
PART_MIN = 1 << 20      # a smaller part isn't worth a connection
TMP_PREFIX = ".ios-studio-ddi-"
TMP_STALE_S = 3600

MANIFEST, IMAGE = "BuildManifest.plist", "Image.dmg"
MB = 1 << 20
LIMITS = {MANIFEST: 8 * MB, IMAGE: 128 * MB}     # 0.8 and 20 MB today
OTHER_LIMIT = MB                                 # 2 KB today

# Per kind: its folder (the same name on GitHub and in the cache), and for each file besides the manifest its name on
# GitHub -> (its key in the manifest, its name in the cache).
KINDS = {
    "cryptex": ("Xcode_iOS_DDI_Cryptex", {
        "Image.dmg.trustcache": ("Cryptex1,GenericTrustCache", "Image.dmg.trustcache"),
        "Image.dmg.cryptex_info": ("Cryptex1,CryptexInfoPlist", "Image.dmg.cryptex_info"),
        "Image.dmg.root_hash": ("Cryptex1,GenericVolume", "Image.dmg.root_hash"),
        IMAGE: ("Cryptex1,GenericDmg", IMAGE)}),
    "personalized": ("Xcode_iOS_DDI_Personalized", {
        "Image.dmg.trustcache": ("LoadableTrustCache", "Image.trustcache"),
        IMAGE: ("PersonalizedDMG", IMAGE)}),
}

FAILED = "Couldn't download the developer image: "


class DownloadFailed(Exception):
    """str() ends the sentence FAILED starts, in our own words."""


class _Status(Exception):
    def __init__(self, status: int):
        super().__init__(status)
        self.status = status


class _Cancelled(Exception):
    pass


class _OtherLayout(Exception):
    """This pymobiledevice3 keeps its cache differently."""


class _NoDownload:
    """Repository client for asking a fetch function whether its cache is complete."""

    @staticmethod
    def create(*_a, **_k):
        raise _Cancelled


# ---------------------------------------------------------------- the connection

class _Https:
    """One kept-alive HTTPS connection for a thread. abort() (any thread, with `stop` set) ends whatever it is
    doing."""

    def __init__(self, stop: threading.Event, context: ssl.SSLContext):
        self.stop = stop
        self.context = context
        self._lock = threading.Lock()
        self._handle: socket.socket | None = None        # a second handle of the open socket, for abort()
        self._conn: http.client.HTTPSConnection | None = None
        self._host: tuple | None = None

    def abort(self) -> None:
        with self._lock:
            if self._handle is not None:
                with contextlib.suppress(OSError):
                    self._handle.shutdown(socket.SHUT_RDWR)

    def close(self) -> None:
        conn, self._conn, self._host = self._conn, None, None
        if conn is not None:
            conn.close()
        with self._lock:
            handle, self._handle = self._handle, None
        if handle is not None:
            handle.close()

    def _open(self, address, *_a) -> socket.socket:
        """socket.create_connection for http.client, with a handle for abort()."""
        error: OSError = OSError(errno.EHOSTUNREACH, "no address")
        for family, kind, proto, _, where in socket.getaddrinfo(*address, type=socket.SOCK_STREAM):
            sock = socket.socket(family, kind, proto)
            try:
                with self._lock:
                    if self.stop.is_set():
                        raise _Cancelled
                    if self._handle is not None:
                        self._handle.close()
                    self._handle = sock.dup()
                sock.settimeout(CONNECT_S)
                sock.connect(where)
                sock.settimeout(STALL_S)
                return sock
            except OSError as exc:
                sock.close()
                error = exc
            except BaseException:
                sock.close()
                raise
        raise error

    def _use(self, host: str, port: int) -> http.client.HTTPSConnection:
        if self._host != (host, port):
            self.close()
            from urllib.request import getproxies, proxy_bypass
            proxy = None if proxy_bypass(host) else getproxies().get("https")
            if proxy:
                p = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
                if p.scheme != "http" or not p.hostname:
                    raise DownloadFailed("the proxy set on this computer isn't an HTTP proxy.")
                conn = http.client.HTTPSConnection(p.hostname, p.port or 80, timeout=STALL_S, context=self.context)
                auth = f"{urllib.parse.unquote(p.username)}:{urllib.parse.unquote(p.password or '')}" if p.username else ""
                conn.set_tunnel(host, port, {"Proxy-Authorization": "Basic " + base64.b64encode(auth.encode()).decode()}
                                if auth else None)
            else:
                conn = http.client.HTTPSConnection(host, port, timeout=STALL_S, context=self.context)
            conn._create_connection = self._open
            self._conn, self._host = conn, (host, port)
        return self._conn

    def ask(self, url: str, method: str = "GET", **headers: str) -> http.client.HTTPResponse:
        for _ in range(4):
            if self.stop.is_set():
                raise _Cancelled
            u = urllib.parse.urlsplit(url)
            if u.scheme != "https" or not u.hostname:
                raise DownloadFailed("GitHub sent this computer to an address that isn't secure.")
            conn = self._use(u.hostname, u.port or 443)
            conn.request(method, u.path + (f"?{u.query}" if u.query else ""),
                         headers={"User-Agent": "iOS-Studio/1.0", "Accept-Encoding": "identity", **headers})
            response = conn.getresponse()
            if response.status == (206 if "Range" in headers else 200):
                return response
            status, location = response.status, response.getheader("Location")
            response.close()
            self.close()
            if status not in (301, 302, 303, 307, 308) or not location:
                raise _Status(status)
            url = urllib.parse.urljoin(url, location)
        raise DownloadFailed("GitHub sent this computer in circles. Try again in a few minutes.")


def tls_context() -> ssl.SSLContext:
    """Certificates and host names are checked (the default context's settings)."""
    try:
        import certifi  # comes with pymobiledevice3
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


# ---------------------------------------------------------------- one download

class _Job:
    """`moved(job)` is called on the event loop as data arrives, at most every EVENT_S."""

    def __init__(self, kind: str, loop: asyncio.AbstractEventLoop, moved: Callable[["_Job"], None]):
        self.kind = kind
        self.started = self.seen = time.monotonic()   # seen: when data last arrived
        self.bytes = 0
        self.total = 0                # 0 = not known yet
        self.stop = threading.Event()
        self._links: list[_Https] = []
        self._lock = threading.Lock()
        self.tmp: Path | None = None
        self.error: DeviceError | None = None
        self.task: asyncio.Task | None = None
        self._loop, self._moved = loop, moved
        self._shown = 0.0

    @contextlib.contextmanager
    def link(self, context: ssl.SSLContext):
        """A connection for one thread, which abort() ends."""
        link = _Https(self.stop, context)
        with self._lock:
            self._links.append(link)
        try:
            yield link
        finally:
            with self._lock:
                self._links.remove(link)
            link.close()

    def abort(self) -> None:
        self.stop.set()
        with self._lock:
            for link in self._links:
                link.abort()

    def add(self, n: int) -> None:
        with self._lock:
            self.bytes += n
            self.seen = time.monotonic()
            show = self.seen - self._shown >= EVENT_S
            if show:
                self._shown = self.seen
        if show:
            with contextlib.suppress(RuntimeError):      # the loop is gone
                self._loop.call_soon_threadsafe(self._moved, self)

    def fetch(self, link: _Https, url: str, limit: int, write: Callable[[bytes], object], part: tuple | None = None) -> None:
        """Stream `url` into write(), or only its bytes `part` = (first, end)."""
        headers = {"Range": f"bytes={part[0]}-{part[1] - 1}"} if part else {}
        with link.ask(url, **headers) as response:
            length, got = response.length, 0             # None: the server doesn't say
            if part and not (response.getheader("Content-Range") or "").startswith(f"bytes {part[0]}-{part[1] - 1}/"):
                raise DownloadFailed("GitHub sent something else.")
            while (length or 0) <= limit and (chunk := response.read1(CHUNK)):
                got += len(chunk)
                if got > limit:
                    break
                write(chunk)
                self.add(len(chunk))
                if self.stop.is_set():
                    raise _Cancelled
            if max(got, length or 0) > limit:
                raise DownloadFailed("one of its files is larger than it can be.")
            if got != (part[1] - part[0] if part else got if length is None else length):
                raise ConnectionResetError(errno.ECONNRESET, "the file is incomplete")


class ImageDownload:
    """`source`: link.ddi_source() (None: this pymobiledevice3 works differently, and auto_mount downloads by itself).
    `spawn`: the backend's TaskSet.spawn. `emit(data)`: sends the `ddiProgress` event."""

    def __init__(self, source, spawn: Callable, emit: Callable[[dict], None], log: Callable[[str], None]):
        self.source = source
        self._spawn = spawn
        self._emit = emit
        self._log = log
        self.job: _Job | None = None  # the running download
        self.last: dict = {}          # the last ddiProgress event

    # -- progress (the mount reports its phases here too)
    def publish(self, phase: str, **data) -> None:
        self.last = {"phase": phase, **data}
        self._emit(self.last)

    def snapshot(self) -> list:
        """For a new client's welcome."""
        return [("ddiProgress", self.last)] if self.last.get("phase") in ("downloading", "installing") else []

    def _moved(self, job: _Job) -> None:
        if self.job is job and not job.stop.is_set():
            # the small files come on top of the image's size
            self.publish("downloading", bytes=min(job.bytes, job.total) if job.total else job.bytes, total=job.total)

    @property
    def active(self) -> bool:
        return self.job is not None

    # -- the cache
    def kind(self, rsd) -> str | None:
        """The image auto_mount would install on this iPhone, or None when it can't be downloaded separately."""
        if self.source is None or not self.source.personalized(rsd):
            return None
        return "cryptex" if self.source.uses_cryptex(rsd) else "personalized"

    async def ready(self, kind: str | None) -> bool:
        """Is a complete image in the cache (or `kind` None: nothing to do here)?"""
        return kind is None or await asyncio.to_thread(self._complete, kind, Path(self.source.home()))

    def _complete(self, kind: str, home: Path) -> bool:
        """pymobiledevice3's own answer: its fetch function runs on this folder with a client that can't download. (A
        copy of the function with globals of its own: nothing is patched for anyone else.) The files are checked too,
        because it only looks at the manifest and its build id."""
        folder, files = KINDS[kind]
        fetch = self.source.fetch[kind]
        names = {**fetch.__globals__, "get_home_folder": lambda: home, "DeveloperDiskImageRepository": _NoDownload}
        try:
            types.FunctionType(fetch.__code__, names, fetch.__name__, fetch.__defaults__, fetch.__closure__)()
            return all((home / folder / name).stat().st_size > 0 for _, name in files.values())
        except Exception:  # noqa: BLE001 - missing, another build or unreadable: download it
            return False

    # -- the download
    async def get(self, kind: str | None, wait: float | None = None, action: str = "ddi") -> None:
        """Return once the image is in the cache, starting or joining the download. Raises `ddi-downloading` when
        it's still running `wait` seconds after it started (None: wait to the end), and `ddi-download` when it
        failed, with a fix that runs `action`."""
        job = self.job
        if job is None or job.kind != kind:
            if await self.ready(kind):
                return
            job = self._start(kind)
        left = None if wait is None else max(0.0, wait - (time.monotonic() - job.started))
        await asyncio.wait({job.task}, timeout=left)       # never cancels it
        if not job.task.done():
            pct = f" ({min(99, 100 * job.bytes // job.total)}%)" if job.total else ""
            raise DeviceError("ddi-downloading", f"iOS Studio is downloading the developer image for your iPhone{pct}. "
                              "Try again when it's done.", fix("Show progress", "device"))
        if job.task.cancelled():
            raise DeviceError("cancelled", "The download of the developer image was stopped.")
        if job.error is not None:
            e = job.error
            raise DeviceError(e.code, e.message, fix("Try again", "device", action=action), e.detail)

    def _start(self, kind: str) -> _Job:
        if self.job is not None:
            if self.job.kind == kind:         # another request started it while this one looked at the cache
                return self.job
            self.job.task.cancel()            # for an iPhone that isn't selected any more
        job = self.job = _Job(kind, asyncio.get_running_loop(), self._moved)
        job.task = self._spawn(self._run(job), name="ddi-download")
        job.task.add_done_callback(lambda _t: self._ended(job))
        self.publish("downloading", bytes=0, total=0)
        return job

    def _ended(self, job: _Job) -> None:
        if self.job is job:
            self.job = None
            if job.task.cancelled():
                self.publish("cancelled")

    def close(self) -> None:
        if self.job is not None:
            self.job.task.cancel()

    async def _run(self, job: _Job) -> None:
        self._log(f"downloading the developer disk image ({job.kind})")
        threads = ThreadPoolExecutor(1, thread_name_prefix="ddi-download")
        work = asyncio.get_running_loop().run_in_executor(threads, self._work, job)
        threads.shutdown(wait=False)                              # the thread ends with its work
        work.add_done_callback(lambda f: f.cancelled() or f.exception())     # seen, also when nobody waits any more
        try:
            while not work.done():
                left = STALL_S - (time.monotonic() - job.seen)
                if left <= 0:
                    raise TimeoutError
                await asyncio.wait({work}, timeout=left)
            work.result()
        except _OtherLayout:
            self._log("this pymobiledevice3 keeps the developer image differently: it downloads it by itself")
            self.source = None
        except Exception as exc:  # noqa: BLE001 - each waiting request raises it (get)
            job.error = _error(exc, job)
            self._log(f"developer image download failed after {job.bytes} bytes: {job.error.detail}")
            self.publish("failed", error=job.error.to_json())
            return
        finally:
            if not work.done():
                job.abort()
                await asyncio.wait({work}, timeout=ABORT_S)
                if not work.done() and job.tmp is not None:       # a DNS lookup: it ends by itself, without its folder
                    shutil.rmtree(job.tmp, ignore_errors=True)
        self._log(f"developer disk image ready: {job.bytes} bytes in {time.monotonic() - job.started:.1f} s")
        self.publish("downloaded")

    # -- in the download's thread
    def _work(self, job: _Job) -> None:
        home = Path(self.source.home())
        if self._complete(job.kind, home):
            return
        _clean(home)
        with tempfile.TemporaryDirectory(prefix=f"{TMP_PREFIX}{os.getpid()}-", dir=home,
                                         ignore_cleanup_errors=True) as tmp:
            job.tmp = Path(tmp)
            self._fill(job, job.tmp)
            if not self._complete(job.kind, job.tmp):
                raise _OtherLayout
            if job.stop.is_set():
                raise _Cancelled
            _swap(job.tmp, home, KINDS[job.kind][0])

    def _fill(self, job: _Job, tmp: Path) -> None:
        folder, files = KINDS[job.kind]
        place = tmp / folder
        place.mkdir(mode=0o700)
        context = tls_context()
        raw = bytearray()                    # the manifest is written last: it makes a cache count as complete

        def url(name: str) -> str:
            return self.source.url_format.format(ref=self.source.ref, path=f"PersonalizedImages/{folder}/{name}")

        def small_files() -> None:
            with job.link(context) as link:
                job.fetch(link, url(MANIFEST), LIMITS[MANIFEST], raw.extend)
                for name, (_, local) in files.items():
                    if name != IMAGE:
                        with _create(place / local) as out:
                            job.fetch(link, url(name), OTHER_LIMIT, out.write)

        def image(part: tuple | None) -> None:
            with job.link(context) as link, _open(place / IMAGE) as out:
                out.seek(part[0] if part else 0)
                job.fetch(link, url(IMAGE), LIMITS[IMAGE], out.write, part)

        with job.link(context) as link, link.ask(url(IMAGE), "HEAD") as answer:
            size = int(answer.getheader("Content-Length") or 0)
            ranges = answer.getheader("Accept-Ranges") == "bytes"
        if size > LIMITS[IMAGE]:
            raise DownloadFailed("one of its files is larger than it can be.")
        job.total = size
        _create(place / IMAGE).close()
        n = max(1, min(PARTS, size // PART_MIN)) if ranges else 1
        parts = [(size * i // n, size * (i + 1) // n) for i in range(n)] if n > 1 else [None]
        with ThreadPoolExecutor(n + 1, thread_name_prefix="ddi-download") as threads:
            for done in as_completed([threads.submit(small_files), *(threads.submit(image, part) for part in parts)]):
                if done.exception() is not None:
                    job.abort()                          # the others; leaving the block waits for them
                    raise done.exception()

        digests = _digests(bytes(raw), self.source.build, files)
        for name, (_, local) in files.items():           # what is on the disk, not what came in
            with open(place / local, "rb") as f:
                if hashlib.file_digest(f, "sha384").digest() not in digests[name]:
                    raise DownloadFailed("it arrived damaged. Try again.")
                os.fsync(f.fileno())
        with _create(place / MANIFEST) as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        for path in (place, tmp):
            _sync_folder(path)


def _digests(raw: bytes, build: str, files: dict) -> dict[str, set[bytes]]:
    """GitHub name -> the SHA-384 digests the manifest has for it. Raises unless it is the expected build's."""
    try:
        manifest = plistlib.loads(raw)
        ok = manifest["ProductBuildVersion"] == build
        found = {name: {entry["Digest"] for identity in manifest["BuildIdentities"]
                        if (entry := identity["Manifest"].get(key)) and entry["Info"]["Path"] == name}
                 for name, (key, _) in files.items()} if ok else {}
    except Exception as exc:  # noqa: BLE001 - whatever it is, it isn't a BuildManifest
        raise DownloadFailed("GitHub sent something else.") from exc
    if not ok or not all(found.values()):
        raise DownloadFailed("GitHub sent another one than expected. Update the iPhone tools, then try again.")
    return found


def _open(path: Path, flags: int = 0):
    return open(os.open(path, os.O_WRONLY | os.O_NOFOLLOW | flags, 0o600), "wb")


def _create(path: Path):
    return _open(path, os.O_CREAT | os.O_EXCL)


def _sync_folder(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _swap(tmp: Path, home: Path, folder: str) -> None:
    """Rename the new folder into its place; the old one (or a symlink there, not what it points at) goes with `tmp`."""
    place, aside = home / folder, tmp / "old"
    if os.path.lexists(place):
        os.rename(place, aside)
    try:
        os.rename(tmp / folder, place)
    except OSError:
        if os.path.lexists(aside):
            os.rename(aside, place)
        raise


def _clean(home: Path) -> None:
    """Remove what a daemon that was killed left behind."""
    for old in home.glob(TMP_PREFIX + "*"):
        with contextlib.suppress(OSError, ValueError):
            pid = int(old.name.removeprefix(TMP_PREFIX).split("-")[0])
            if time.time() - old.lstat().st_mtime < TMP_STALE_S:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, 0)
                    continue                             # another one's download (a --once process), or our own
            shutil.rmtree(old, ignore_errors=True)       # never follows a symlink


# ---------------------------------------------------------------- errors

def _error(exc: Exception, job: _Job) -> DeviceError:
    """What to tell the user: this is about the computer's internet connection, never about the iPhone. Only our own
    words and error numbers: nothing a server sent."""
    number = getattr(exc, "errno", None)
    status = exc.status if isinstance(exc, _Status) else 0
    code = "ddi-download"
    if isinstance(exc, DownloadFailed):
        why = str(exc)
    elif status == 404:
        why = "GitHub doesn't have the one these iPhone tools need. Update the iPhone tools, then try again."
    elif status in (403, 429):
        why = "GitHub is limiting downloads right now. Try again in a few minutes."
    elif status:
        why = f"GitHub has a problem right now (error {status}). Try again in a few minutes."
    elif number in (errno.ENOSPC, errno.EDQUOT):
        code, why = "disk-full", "this computer's disk is full."
    elif isinstance(exc, socket.gaierror) or number in (errno.ENETUNREACH, errno.ENETDOWN, errno.EHOSTUNREACH):
        why = "this computer seems to be offline. Check its internet connection."
    elif isinstance(exc, TimeoutError) and job.bytes:
        why = f"no data arrived for {STALL_S:g} seconds. Check this computer's internet connection."
    elif isinstance(exc, ssl.SSLCertVerificationError):
        why = "the connection to GitHub isn't secure (its certificate can't be verified)."
    elif isinstance(exc, (TimeoutError, ConnectionRefusedError)):
        why = "GitHub can't be reached. Check this computer's internet connection."
    elif isinstance(exc, (ConnectionError, ssl.SSLError, http.client.HTTPException)):
        why = "the connection to GitHub dropped. Try again."
    else:
        why = "something went wrong on this computer."
    detail = type(exc).__name__ + (f" {status}" if status else f" {number}" if isinstance(number, int) else "")
    return DeviceError(code, FAILED + why, None, detail)
