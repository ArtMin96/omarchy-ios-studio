"""What the phone call tests themselves stand on (tests/support): what every test would pay for is paid once in a run, and
a computer that lacks a part makes them skip, not fail."""
from __future__ import annotations

import contextlib
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import test_calls_phonebook

import support.calls
from support import fake_desktop_bus, headless, short_dir, write_exe


@pytest.fixture
def asked_again():
    """has_pygobject() without what it remembers, before and after: the answer of a test never reaches another one."""
    fake_desktop_bus.has_pygobject.cache_clear()
    yield
    fake_desktop_bus.has_pygobject.cache_clear()


def test_the_system_python_is_asked_once_in_a_run(asked_again, monkeypatch):
    """Every test with a private bus asks, and each time is a Python that starts and loads PyGObject: 0.1 s."""
    real, runs = subprocess.run, []

    def run(*args, **kwargs):
        runs.append(args)
        return real(*args, **kwargs)
    monkeypatch.setattr(fake_desktop_bus.subprocess, "run", run)
    answers = {fake_desktop_bus.has_pygobject() for _ in range(5)}
    assert len(answers) == 1 and len(runs) <= 1


def test_no_system_python_is_no_pygobject(asked_again, monkeypatch, tmp_path):
    monkeypatch.setattr(fake_desktop_bus, "SYSTEM_PYTHON", str(tmp_path / "python3"))
    assert fake_desktop_bus.has_pygobject() is False


def test_a_pygobject_without_gio_counts_as_missing(asked_again, monkeypatch, tmp_path):
    """A `gi` folder that is left of a package, or one without GLib's part: `import gi` works there, and the fake services
    would fail one test after the other instead of skipping them."""
    (tmp_path / "gi").mkdir()
    python = write_exe(tmp_path / "python3", f"""#!/bin/sh
[ "$1 $2" = "-I -c" ] || exit 64
exec {sys.executable} -c 'import sys; sys.path.insert(0, sys.argv[1]); exec(sys.argv[2])' {tmp_path} "$3"
""")
    assert subprocess.run([str(python), "-I", "-c", "import gi"], timeout=30).returncode == 0
    monkeypatch.setattr(fake_desktop_bus, "SYSTEM_PYTHON", str(python))
    assert fake_desktop_bus.has_pygobject() is False


def leftovers(folder: Path) -> list[str]:
    """Programs that still run with something of `folder` in their command line."""
    found = []
    for proc in Path("/proc").iterdir():
        if proc.name.isdigit():
            with contextlib.suppress(OSError):
                line = (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
                if str(folder) in line:
                    found.append(line)
    return found


@pytest.mark.parametrize("module, name", [(support.calls, "CallsBus"), (test_calls_phonebook, "ObexBus")])
def test_a_bus_whose_fake_service_does_not_start_leaves_nothing(module, name, monkeypatch, tmp_path):
    """The dbus-daemon is running by then. Left behind, every test that fails this way adds one that stays for good."""
    made, real = [], tempfile.mkdtemp

    def mkdtemp(**kwargs):
        made.append(Path(real(**kwargs)))
        return str(made[-1])
    getattr(module, name)().close()                          # skips here without dbus-daemon or PyGObject
    monkeypatch.setattr(module, "SYSTEM_PYTHON", str(write_exe(tmp_path / "python3", "#!/bin/sh\nexit 1\n")))
    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp)        # whoever makes the bus's folder, with whatever helper
    with pytest.raises(RuntimeError, match="didn't start"):
        getattr(module, name)()
    [folder] = made
    assert not folder.exists() and leftovers(folder) == []


def test_folders_for_sockets_come_from_one_place_whoever_asks(monkeypatch, tmp_path):
    """support/short_dir.py makes them, also under the older name in support/headless.py: in the run's own folder, short
    enough for a socket, and not somewhere else because a test has pointed its own runtime folder there."""
    monkeypatch.setenv("IOSSTUDIO_RUNTIME_DIR", str(tmp_path / "of-this-test-only"))
    made = [short_dir.short_dir("a-"), headless.short_folder("b-")]
    try:
        assert {folder.parent for folder in made} == {short_dir.short_root()}
        assert not (tmp_path / "of-this-test-only").exists()
        for folder in made:
            assert folder.stat().st_mode & 0o777 == 0o700 and len(str(folder / "calls.sock")) <= 107 - 20
    finally:
        for folder in made:
            folder.rmdir()
