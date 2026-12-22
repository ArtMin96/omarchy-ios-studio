"""The Apple sign-in helper server fix: Setup patches the pinned xtool, notices builds without the patch, and a build
or account error from that server says so instead of "Certificate problem".

The builds run in process against tests/support/setup_upgrade.py (real git on local remotes, a fake swift that puts
the checkout's server line into the binary it "builds").
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import types
from pathlib import Path

import pytest

from iosstudio.core import output, subproc
from iosstudio.core.output import HelperError
from iosstudio.features import account, build_settings, diagnostics, signin_server
from iosstudio.features.projects import runner as build_runner
from iosstudio.features.setup import channel, facts, installers, pins, sdk_version, sources, steps, toolchain
from support.setup_upgrade import OLD_SERVER, Machine, facts_for, git, setup_machine

# ================================================================ the shipped patches


def test_shipped_patches_are_the_pinned_ones():
    assert sorted(p.name for p in pins.XTOOL_PATCH_DIR.iterdir()) == sorted(n for n, _, _ in pins.XTOOL_PATCHES)
    for name, sha256, text in pins.XTOOL_PATCHES:
        data = (pins.XTOOL_PATCH_DIR / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == sha256, name
        lines = data.decode().splitlines()
        assert all(ln.startswith("diff --git a/Sources/") for ln in lines if ln.startswith("diff ")), name
        assert any(ln.startswith("+") and text in ln for ln in lines), name


def test_server_patch_replaces_the_old_default():
    lines = (pins.XTOOL_PATCH_DIR / "539-anisette-server.patch").read_text().splitlines()
    old = pins.XTOOL_OLD_SERVER.decode()
    assert [ln[0] for ln in lines if old in ln] == ["-"]
    assert any(ln.startswith("+") and pins.XTOOL_SERVER_ENV.decode() in ln for ln in lines)


@pytest.mark.parametrize("data, old", [
    (b"x https://mac-ani.jkcoxson.com y", True),
    (b"x https://ani.sidestore.io XTL_OMNISETTE_URL", False),
    (b"servers: ani.sidestore.io mac-ani.jkcoxson.com XTL_OMNISETTE_URL", False),    # one of several is fine
    (b"a compressed AppImage", False), (b"", None)])
def test_binary_has_old_server(tmp_path, data, old):
    (tmp_path / "xtool").write_bytes(data)
    assert facts.binary_has_old_server(tmp_path / "xtool") is old


class Binary:
    """An xtool of a few MB, an own cache file, and how often the binary is searched."""

    def __init__(self, tmp_path, monkeypatch):
        self.path, self.cache, self.searches = tmp_path / "xtool", tmp_path / "cache/strings.json", 0
        monkeypatch.setattr(facts, "STRINGS_CACHE", self.cache)
        now, search = time.time_ns, facts.mmap.mmap
        monkeypatch.setattr(facts.time, "time_ns", lambda: now() + 3_000_000_000)      # the file is 3 s old

        def counted(*a, **kw):
            self.searches += 1
            return search(*a, **kw)
        monkeypatch.setattr(facts.mmap, "mmap", counted)

    def write(self, text: bytes, at: int = 0) -> None:
        self.path.write_bytes(text.rjust(at + len(text), b"\0").ljust(3 << 20, b"\0"))

    def look(self) -> tuple:
        return facts.binary_has_old_ua(self.path), facts.binary_has_old_server(self.path)


def test_a_binary_is_searched_once_until_it_changes(tmp_path, monkeypatch):
    b = Binary(tmp_path, monkeypatch)
    b.write(b"https://mac-ani.jkcoxson.com")
    assert (b.look(), b.look(), b.searches) == ((False, True), (False, True), 1)
    st = b.path.stat()
    b.write(b"https://ani.sidestore.io XTL")                    # a rebuild with the same size, times and inode
    os.utime(b.path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert (b.path.stat().st_size, b.path.stat().st_mtime_ns, b.path.stat().st_ino) == (st.st_size, st.st_mtime_ns, st.st_ino)
    assert (b.look(), b.searches) == ((False, False), 2)
    other = tmp_path / "other"
    other.write_bytes(b.path.read_bytes().replace(b"ani.sidestore.io", b"mac-ani.jkcoxson.com"))
    os.replace(other, b.path)
    assert b.look() == (False, True)
    monkeypatch.setattr(facts, "XTOOL_STRINGS", (*facts.XTOOL_STRINGS, b"a string of the next version"))
    searches = b.searches
    assert (b.look(), b.searches) == ((False, True), searches + 1)


def test_a_binary_still_being_written_is_not_remembered(tmp_path, monkeypatch):
    b = Binary(tmp_path, monkeypatch)
    b.write(b"x")
    monkeypatch.setattr(facts.time, "time_ns", lambda: b.path.stat().st_ctime_ns + 1_000_000_000)
    assert b.look() == (False, False) and not b.cache.exists()


def test_a_string_across_two_windows_is_found(tmp_path, monkeypatch):
    b = Binary(tmp_path, monkeypatch)
    for at in (facts.SCAN_WINDOW - 1, facts.SCAN_WINDOW - len(pins.XTOOL_OLD_UA) + 1, (3 << 20) - len(pins.XTOOL_OLD_UA)):
        b.write(pins.XTOOL_OLD_UA, at)
        assert b.look() == (True, False)


def test_a_damaged_cache_file_is_ignored(tmp_path, monkeypatch):
    b = Binary(tmp_path, monkeypatch)
    b.write(pins.XTOOL_OLD_UA)
    b.look()
    good = json.loads(b.cache.read_text())
    texts = ["", "[]", "null", "{", "[" * 200_000, "\0", *(json.dumps({**good, "has": h}) for h in
             (None, "x", 5, ["unknown"], [[]], [{}], good["has"] * 2, {"a": 1})), json.dumps({"has": []}),
             json.dumps({"binary": good["binary"][:-1], "has": []})]
    for text in texts:
        b.cache.write_text(text)
        assert b.look() == (True, False), text[:80]
    b.cache.write_bytes(b"\xff\xfe")
    assert b.look() == (True, False)
    b.cache.unlink()
    b.cache.mkdir()                                             # it can't be written: still an answer
    assert b.look() == (True, False)


# ================================================================ Setup

@pytest.fixture
def machine(tmp_path, monkeypatch) -> Machine:
    return setup_machine(tmp_path, monkeypatch)


def pin_xtool(m: Machine, monkeypatch, sha: str) -> None:
    """Scripts of the user's own that pin `sha` (Setup never moves those)."""
    (m.apple_dev / "install-toolchain.sh").write_text(m.install_script(sha))
    monkeypatch.setattr(steps, "APPLE_DEV_HOME", m.root / "elsewhere")


def install_unpatched(m: Machine, sha: str) -> Path:
    """The xtool an earlier iOS Studio built from `sha`: the pinned commit without the server fix."""
    d = m.lib / f"xtool-{sha}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "xtool").write_text((m.root / "xtool-template").read_text() + OLD_SERVER)
    (d / "xtool").chmod(0o755)
    (d / "libswiftCore.so").write_text("runtime")
    link = m.local_bin / "xtool"
    link.unlink()
    link.symlink_to(d / "xtool")
    return d / "xtool"


def logs(capsys) -> list[str]:
    evs = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    return [e["text"] for e in evs if e.get("event") == "log"]


def row(m: Machine) -> dict:
    return next(s for s in steps.build_steps(steps.gather())[0] if s["id"] == "xtool")


def test_a_build_without_the_fix_is_repaired_in_place(machine, monkeypatch, capsys):
    pin_xtool(machine, monkeypatch, machine.x_new)
    xt = install_unpatched(machine, machine.x_new)
    s = row(machine)
    assert (s["state"], s["action"]["label"], s["canAutoInstall"]) == ("broken", "Repair", True)
    assert "sign-in helper server" in s["detail"]
    item = next(i for i in toolchain.info()["items"] if i["id"] == "xtool")
    assert item["status"] == "update" and item["hasFix"] is False       # it works part of the time

    assert installers.install({"step": "xtool", "yes": True}) == 0
    assert "applied 1-server" in logs(capsys)
    assert os.path.realpath(machine.local_bin / "xtool") == str(xt)           # same commit, same folder, new build
    assert facts.binary_has_old_server(xt) is False and "ani.sidestore.io" in xt.read_text()
    assert row(machine)["state"] == "done"
    assert next(i for i in toolchain.info()["items"] if i["id"] == "xtool")["hasFix"] is True

    # rebuilding from the source tree that is already patched starts from the commit again
    assert installers.install({"step": "xtool", "yes": True, "force": True}) == 0
    assert "applied 1-server" in logs(capsys)
    assert facts.binary_has_old_server(xt) is False


def test_a_pin_that_has_the_fix_skips_the_patch(machine, monkeypatch, capsys):
    pin_xtool(machine, monkeypatch, machine.x_fixed)
    assert installers.install({"step": "xtool", "yes": True}) == 0
    assert f"xtool {machine.x_fixed[:7]} already has 1-server" in logs(capsys)
    assert row(machine)["state"] == "done"


@pytest.mark.parametrize("latest", [False, True])
def test_a_patch_that_does_not_fit_stops_before_building(machine, monkeypatch, capsys, latest):
    pin_xtool(machine, monkeypatch, machine.x_moved)
    if latest:
        monkeypatch.setattr(steps, "effective_pins", lambda: channel.effective_pins("tested", {
            "apple-dev": {"commit": "1" * 40}}))
    before = os.path.realpath(machine.local_bin / "xtool")
    with pytest.raises(HelperError) as e:
        installers.install({"step": "xtool", "yes": True})
    assert e.value.code == "xtool-patch" and machine.x_moved[:7] in e.value.message
    assert ("go back to the tested versions" in e.value.message) is latest
    assert e.value.fix["page"] == "settings" and e.value.fix["section"] == "updates"
    assert not machine.calls("swift build") and os.path.realpath(machine.local_bin / "xtool") == before
    capsys.readouterr()


def test_a_changed_patch_file_is_refused(machine, monkeypatch, capsys):
    pin_xtool(machine, monkeypatch, machine.x_new)
    with (sources.XTOOL_PATCH_DIR / "1-server.patch").open("a") as f:
        f.write("\n")
    with pytest.raises(HelperError) as e:
        installers.install({"step": "xtool", "yes": True})
    assert e.value.code == "xtool-patch" and "1-server.patch" in e.value.message
    assert not machine.calls("swift build")
    capsys.readouterr()


def test_a_new_build_that_does_not_start_leaves_the_old_one(machine, monkeypatch, capsys):
    pin_xtool(machine, monkeypatch, machine.x_new)
    xt = install_unpatched(machine, machine.x_new)
    before = xt.read_text()
    (machine.root / "xtool-template").write_text("#!/bin/sh\nexit 1\n")
    with pytest.raises(HelperError) as e:
        installers.install({"step": "xtool", "yes": True})
    assert "doesn't start" in e.value.message and xt.read_text() == before
    assert not list(machine.lib.glob("*.partial"))
    capsys.readouterr()


def test_updating_the_scripts_also_rebuilds_an_xtool_without_the_fix(machine, capsys):
    legacy = machine.lib / f"xtool-{machine.x_old[:7]}-gsa406/xtool"
    legacy.write_text(legacy.read_text() + OLD_SERVER)
    assert row(machine)["state"] == "broken"
    (machine.bundle / facts.ACTOOL_IN_SDK).touch()
    os.utime(machine.bundle / facts.ACTOOL_IN_SDK, (2**31, 2**31))            # the SDK needs nothing
    assert installers.install({"step": "apple-dev", "yes": True}) == 0
    capsys.readouterr()
    assert Path(os.path.realpath(machine.local_bin / "xtool")).parent.name == f"xtool-{machine.x_new}"
    assert row(machine)["state"] == "done"
    assert git("rev-parse", "HEAD", cwd=machine.apple_dev) == machine.ad_new


def test_a_row_without_the_new_fact_still_builds(machine):
    F = facts_for(machine)
    del F["xtool_old_server"]
    assert next(s for s in steps.build_steps(F)[0] if s["id"] == "xtool")["state"] == "done"


# ================================================================ errors

WRAP = ("Client encountered an error invoking the operation \"certificates_getCollection\", caused by \"Middleware of "
        "type 'DeveloperAPIXcodeAuthMiddleware' threw an error.\", underlying error: ")
DOWN = [
    WRAP + "DecodingError.keyNotFound: Key 'X-Apple-I-MD-M' not found in keyed decoding container.",
    WRAP + 'keyNotFound(CodingKeys(stringValue: "X-Apple-I-MD-M", intValue: nil), Swift.DecodingError.Context())',
    WRAP + "POST https://mac-ani.jkcoxson.com/v3/get_headers failed: HTTP 502 Bad Gateway.",
    WRAP + "HTTPClientError.connectTimeout.",
    "DecodingError.keyNotFound: Key 'X-Apple-I-MD-M' not found in keyed decoding container.",
    "GET https://ani.sidestore.io/v3/client_info failed: HTTP 503. Details:",
    "POST https://gsa.apple.com/grandslam/GsService2 failed: HTTP 503. Details:",
    "https://gsa.apple.com/grandslam/MidService/startMachineProvisioning: Connection reset by peer",
]
EXPIRED = ('Unexpected response, expected status code: ok, response: unauthorized(DeveloperAPI.Operations.'
           'CertificatesGetCollection.Output.Unauthorized(body: json(ErrorResponse(errors: [status: "401", '
           'code: "NOT_AUTHORIZED", title: "Unauthorized", detail: "Your session has expired. Please log in."]))))')


@pytest.fixture(autouse=True)
def no_installed_xtool(request, monkeypatch):
    if "machine" not in request.fixturenames:
        monkeypatch.setattr(facts, "xtool_bin", lambda: None)


def build_error(tmp_path, monkeypatch, *out: str) -> tuple[HelperError, list[dict]]:
    monkeypatch.setattr(output, "_write", lambda ev: None)
    r = build_runner.BuildRunner(["compile", "sign"], False, tmp_path / "b.log", None)
    for ln in ("[Provisioning] 66%", *out):
        r.on_line(ln)
    r.flush_diags(failed=True)
    r.close()
    return build_runner.classify_failure(r, 1), r.diags


@pytest.mark.parametrize("text", DOWN)
def test_server_failures_are_not_certificate_problems(text, tmp_path, monkeypatch):
    err, diags = build_error(tmp_path, monkeypatch, "Error: " + text)
    assert err.code == "apple-unreachable" and "helper server is unavailable" in err.message
    assert err.fix["action"] == "retry"
    assert [d["category"] for d in diags] == ["signing"]
    assert diags[0]["message"].startswith("The Apple sign-in helper server didn't answer")
    assert "certificates_getCollection" not in diags[0]["message"]
    assert "don't replace a certificate" in diags[0]["hint"]
    acc = account.classify("Error: " + text)
    assert acc.code == "apple-unreachable" and acc.code in account.TRANSIENT


def test_status_is_kept_in_the_diagnostic():
    assert diagnostics._clean(DOWN[2]) == "The Apple sign-in helper server didn't answer properly (HTTP 502)"


def test_an_xtool_without_the_fix_is_sent_to_its_repair(tmp_path, monkeypatch):
    (tmp_path / "xtool").write_text(OLD_SERVER)
    monkeypatch.setattr(facts, "xtool_bin", lambda: tmp_path / "xtool")
    err, _ = build_error(tmp_path, monkeypatch, "Error: " + DOWN[0])
    assert err.fix == {"label": "Update xtool", "page": "setup", "step": "xtool"} and "update xtool" in err.message


def test_a_bare_reset_counts_only_while_signing(tmp_path, monkeypatch):
    text = "read(descriptor:pointer:size:): Connection reset by peer (errno: 104)"
    assert build_error(tmp_path, monkeypatch, "Error: " + text)[0].code == "apple-unreachable"
    assert not signin_server.is_down(text) and signin_server.is_down(text, signing=True)
    assert account.classify(text).code == "apple-unreachable"


def test_an_expired_session_asks_to_sign_in_again(tmp_path, monkeypatch):
    err, diags = build_error(tmp_path, monkeypatch, "Error: " + EXPIRED)
    assert err.code == "not-signed-in" and err.fix["action"] == "signin"
    assert diags[0]["hint"] == diagnostics.HINTS["auth"]
    for text in (EXPIRED, "Error: Your session has expired."):
        acc = account.classify(text)
        assert acc.code == "not-signed-in" and acc.fix["action"] == "signin" and "Sign in again" in acc.message


def test_real_certificate_and_offline_errors_keep_their_advice():
    assert diagnostics.classify("No signing certificate found")[1] == diagnostics.HINTS["certificate"]
    assert account.classify(WRAP + "network is unreachable").code == "network"


@pytest.mark.parametrize("kind", ["plain", "swift", "xtool", "setup"])
def test_a_chosen_server_reaches_xtool(kind, monkeypatch):
    monkeypatch.setenv("XTL_OMNISETTE_URL", "https://ani.example.org")
    assert subproc.tool_env(kind)["XTL_OMNISETTE_URL"] == "https://ani.example.org"


BAD_SERVERS = ["http://ani.example.org", "HTTP://ani.example.org", "http://localhost.example.org", "http://localhost@example.org",
               "http://127.0.0.1@example.org/", "http://127.0.0.1\\@example.org", "http://example.org#localhost", "ani.example.org",
               "ftp://localhost", "https://", "https:ani.example.org", " https://ani.example.org", "https://a\nb"]


@pytest.mark.parametrize("url", ["https://ani.example.org:8443/x", "http://localhost:6969", "http://127.0.0.1", "http://[::1]:80/"])
def test_https_or_this_computer_is_a_fine_server(url, monkeypatch):
    monkeypatch.setenv(subproc.SIGNIN_SERVER, url)
    subproc.check_signin_server(os.environ)
    assert subproc.tool_env("xtool")[subproc.SIGNIN_SERVER] == url


@pytest.mark.parametrize("url", BAD_SERVERS)
def test_an_unencrypted_server_never_reaches_xtool(url, monkeypatch, tmp_path):
    monkeypatch.setenv(subproc.SIGNIN_SERVER, url)
    for kind in ("plain", "swift", "xtool", "setup"):
        assert subproc.SIGNIN_SERVER not in subproc.tool_env(kind)
    monkeypatch.setattr(account, "xtool", lambda *a, **k: pytest.fail("xtool was started"))
    monkeypatch.setattr(account.subprocess, "Popen", lambda *a, **k: pytest.fail("xtool was started"))
    monkeypatch.setenv("IOSSTUDIO_XTOOL", str(tmp_path / "xtool"))
    section = account.fetch_section("certificates")
    assert section["error"]["code"] == "insecure-server" and "https://" in section["error"]["message"]
    with pytest.raises(HelperError, match="unencrypted"):
        account.Login("a@example.org", "password").run()


def test_an_unencrypted_server_in_the_build_settings(monkeypatch):
    monkeypatch.delenv(subproc.SIGNIN_SERVER, raising=False)
    env = {"env": {subproc.SIGNIN_SERVER: "http://ani.example.org", "A": "b"}}
    merged = build_settings.merged_env(subproc.tool_env("xtool"), env)
    assert subproc.SIGNIN_SERVER not in merged and merged["A"] == "b"


# ================================================================ megabytes of hostile output

HOSTILE = ["gsa.apple.com", "gsa.apple.com ", "x-apple-i-md", "keynotfound", "anisette 50", "503 ", "session",
           "expected message 'a", "a", "\n"]


def quick(fn, *args):
    """fn(*args), which must not take long: 50 ms when it was written, 1 s so that a busy computer passes."""
    started = time.process_time()
    result = fn(*args)
    assert time.process_time() - started < 1, (fn, args[0][:20])
    return result


@pytest.mark.parametrize("piece", HOSTILE)
def test_hostile_output_is_classified_fast(piece):
    text = piece * (5_000_000 // len(piece))
    assert not quick(signin_server.is_down, text)
    quick(account.classify, text)
    quick(build_runner.classify_failure, types.SimpleNamespace(tail=[text], diags=[], state={}, revoke_answer=None), 1)
    for where in (DOWN[2] + text, text + "\n" + DOWN[2]):       # still found at either end
        assert quick(signin_server.is_down, where)


def test_hostile_versions_and_scripts_are_read_fast(tmp_path):
    quick(channel._release, "1" + ".0" * 2_500_000 + ".1")
    quick(channel._release, "9" * 5_000_000)
    assert channel._release("11.82.0") == channel._release("11.82") == (11, 82)
    linker = tmp_path / sdk_version.LINKER
    linker.parent.mkdir(parents=True)
    linker.write_text((sdk_version.BEGIN + "\n") * 2000)
    assert quick(sdk_version.state, tmp_path) == sdk_version.UNKNOWN
