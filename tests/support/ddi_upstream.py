"""The developer image's download without GitHub: ImageServer, a local HTTPS server that is slow, stalls, drops or
fails on demand, and source(), pymobiledevice3's side of it (link.ddi_source()) with a cache folder of its own.

With the real pymobiledevice3 installed (the device tests' venv) source() is its real code; otherwise the functions
below, which are shaped like 11.82's fetch_personalized_ddi and fetch_cryptex_ddi."""
from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import plistlib
import ssl
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from support.pmd3_stub import have_pmd3

REAL = have_pmd3()                               # asked now: a test's stubs would say yes later
BUILD = "27C47"
IMAGE = bytes(range(256)) * 1024                 # 256 KB
FOLDERS = {"personalized": "Xcode_iOS_DDI_Personalized", "cryptex": "Xcode_iOS_DDI_Cryptex"}
_CRYPTEX = {"Cryptex1,GenericDmg": "Image.dmg", "Cryptex1,GenericTrustCache": "Image.dmg.trustcache",
            "Cryptex1,CryptexInfoPlist": "Image.dmg.cryptex_info", "Cryptex1,GenericVolume": "Image.dmg.root_hash"}
_PERSONALIZED = {"PersonalizedDMG": "Image.dmg", "LoadableTrustCache": "Image.dmg.trustcache"}


def body(name: str) -> bytes:
    return IMAGE if name == "Image.dmg" else name.encode()


def manifest(build: str = BUILD, padding: int = 0) -> bytes:
    """Like the published ones: each file with its SHA-384."""
    def entries(keys):
        return {key: {"Digest": hashlib.sha384(body(name)).digest(), "Info": {"Path": name}} for key, name in keys.items()}
    cryptex = {"Cryptex1,UseProductClass": True, "Cryptex1,SubType": 1, "Cryptex1,NonceDomain": 4,
               "Cryptex1,Version": "1", "Cryptex1,PreauthorizationVersion": "1"}
    return plistlib.dumps({"ProductBuildVersion": build, "BuildIdentities": [
        {"Info": {"Variant": "Customer Developer PDI"}, "Manifest": entries(_PERSONALIZED)},
        {"Info": {"Variant": "Customer Developer Disk Image Cryptex"}, "Manifest": entries(_CRYPTEX), **cryptex}],
        "Padding": bytes(padding)})


@functools.cache
def certificate() -> str:
    """A self-signed certificate for 127.0.0.1 with its key, made for this test run."""
    folder = tempfile.TemporaryDirectory()
    certificate.folder = folder                  # removed when the process ends
    pem = Path(folder.name) / "server.pem"
    made = subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                           "-nodes", "-days", "2", "-subj", "/CN=iOS Studio tests", "-addext", "subjectAltName=IP:127.0.0.1",
                           "-keyout", "-", "-out", "-"], capture_output=True, check=True, timeout=30)
    pem.write_bytes(made.stdout)
    return str(pem)


def trusted() -> ssl.SSLContext:
    """What ddi_download.tls_context() returns, for this server's certificate instead of the public ones."""
    return ssl.create_default_context(cafile=certificate())


class ImageServer:
    """`mode`: "ok", "hold" (half of the image or of each range, then nothing until `go` is set), "drop" (half, then
    the connection closes), "damaged" (one wrong byte), "endless" (no length, and more than was announced) or an HTTP status to answer
    with, with `location` as its Location. `reached`: a hold got its half out. `rate`: bytes per second per
    connection, `delay`: seconds before each answer (0: none), `ranges`: parts of the image can be asked for."""

    def __init__(self, build: str = BUILD, tls: bool = True):
        self.mode: str | int = "ok"
        self.location = ""
        self.rate = 0
        self.delay = 0.0
        self.ranges = True
        self.build = build
        self.requests: list[str] = []
        self.heads = 0
        self.go = threading.Event()
        self.reached = threading.Event()
        me = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *a):
                pass

            def do_HEAD(self):
                me.heads += 1
                self.do_GET()

            def do_GET(self):
                me.requests.append(self.path)
                time.sleep(me.delay)
                with contextlib.suppress(OSError):          # the client may have given up
                    self._answer(self.path.rsplit("/", 1)[-1])

            def _answer(self, name):
                if isinstance(me.mode, int):
                    self.send_response(me.mode, "<b>bold</b>")
                    if me.location:
                        self.send_header("Location", me.location)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = manifest(me.build) if name == "BuildManifest.plist" else body(name)
                image = name == "Image.dmg"
                size, wanted = len(data), self.headers.get("Range") if me.ranges else None
                self.send_response(206 if wanted else 200)
                if me.ranges and me.mode != "endless":
                    self.send_header("Accept-Ranges", "bytes")
                if wanted:
                    first, last = map(int, wanted.removeprefix("bytes=").split("-"))
                    data = data[first:last + 1]
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                if image and me.mode == "endless":
                    self.send_header("Connection", "close")
                    self.end_headers()
                    while self.command == "GET":
                        self.wfile.write(data)
                    return
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command == "HEAD":
                    return
                if image and me.mode == "damaged":
                    data = data[:-1] + b"?"
                if image and me.mode in ("hold", "drop"):
                    self.wfile.write(data[:len(data) // 2])
                    self.wfile.flush()
                    me.reached.set()
                    if me.mode == "drop":
                        self.close_connection = True
                        return
                    me.go.wait(20)
                    data = data[len(data) // 2:]
                if me.rate:
                    step = max(1, me.rate // 50)
                    for i in range(0, len(data), step):
                        self.wfile.write(data[i:i + step])
                        time.sleep(step / me.rate)
                else:
                    self.wfile.write(data)

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            block_on_close = False

            def finish_request(self, request, client_address):      # in the connection's own thread
                if tls:
                    request = context.wrap_socket(request, server_side=True)
                try:
                    super().finish_request(request, client_address)
                finally:
                    request.close()

            def handle_error(self, request, client_address):        # a client that gave up
                pass
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certificate())
        self._server = Server(("127.0.0.1", 0), Handler)
        self.url = f"http{'s' if tls else ''}://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self._thread.start()

    @property
    def images(self) -> int:
        """How often a download of the image began."""
        return self.heads

    def close(self) -> None:
        self.go.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)


# ---------------------------------------------------------------- pymobiledevice3's shape

class DeveloperDiskImageRepository:
    @classmethod
    def create(cls, github_token=None, ref="main"):
        return cls(ref)

    def __init__(self, ref):
        raise AssertionError("pymobiledevice3's own download ran")


def get_home_folder():
    raise AssertionError("the real cache was used")


def _cached(build_manifest: Path) -> bool:
    return build_manifest.exists() and plistlib.loads(build_manifest.read_bytes()).get("ProductBuildVersion") == BUILD


def fetch_personalized_ddi():
    local_path = get_home_folder() / "Xcode_iOS_DDI_Personalized"
    local_path.mkdir(parents=True, exist_ok=True)
    image, build_manifest = local_path / "Image.dmg", local_path / "BuildManifest.plist"
    trustcache = local_path / "Image.trustcache"
    if not _cached(build_manifest):
        DeveloperDiskImageRepository.create(ref=f"ddi-{BUILD}")
    return image, build_manifest, trustcache


def fetch_cryptex_ddi():
    local_path = get_home_folder() / "Xcode_iOS_DDI_Cryptex"
    local_path.mkdir(parents=True, exist_ok=True)
    build_manifest = local_path / "BuildManifest.plist"
    if not _cached(build_manifest):
        DeveloperDiskImageRepository.create(ref=f"ddi-{BUILD}")
    return local_path


def source(server: ImageServer, home: Path, kind: str = "cryptex") -> argparse.Namespace:
    if REAL:
        from iosstudio.device import link
        real = link.ddi_source()
        assert real is not None, "pymobiledevice3's names moved: see link.ddi_source"
        fetch, build, ref = real.fetch, real.build, real.ref
    else:
        fetch = {"cryptex": fetch_cryptex_ddi, "personalized": fetch_personalized_ddi}
        build, ref = BUILD, f"ddi-{BUILD}"
    return argparse.Namespace(uses_cryptex=lambda rsd: kind == "cryptex", personalized=lambda rsd: True, fetch=fetch,
                              build=build, ref=ref, url_format=server.url + "/{ref}/{path}", home=lambda: home)
