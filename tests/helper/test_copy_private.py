"""This computer's clipboard from the window (lib/Model.js COPY_PRIVATE, PASTE_TEXT, CLIPBOARD_LIMIT): Get clipboard's
copy is marked as sensitive so that clipboard histories skip a password, and a clipboard that hangs ends by itself.
Runs the shell lines themselves with a fake wl-copy and wl-paste, never the real ones."""
from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

import pytest

from support import write_exe

ROOT = Path(__file__).resolve().parents[2]
MODEL = (ROOT / "lib/Model.js").read_text()
FAKE = """#!/bin/bash
[[ $1 == --help ]] && { echo "Usage: wl-copy"; [[ $NEW ]] && echo "    --sensitive  Hint"; exit 0; }
[[ $1 && ! ( $NEW && $1 == --sensitive ) ]] && { echo "unrecognized option '$1'" >&2; exit 1; }
[[ $BROKEN ]] && exit 1
echo "$*" > "$OUT.args"
cat > "$OUT"
"""


@pytest.mark.parametrize("env, code, args", [
    ({"NEW": "1"}, 0, "--sensitive"),
    ({}, 3, ""),                             # an older wl-copy: copied, and the exit code says it isn't marked
    ({"BROKEN": "1"}, 1, None),
    ({"NEW": "1", "BROKEN": "1"}, 1, None),
])
def test_the_copy(tmp_path, env, code, args):
    unmarked = re.search(r"var COPIED_UNMARKED = (\d+)", MODEL)[1]
    line = re.search(r'var COPY_PRIVATE = "([^"]+)" \+ COPIED_UNMARKED', MODEL)[1] + unmarked
    (tmp_path / "bin").mkdir()
    write_exe(tmp_path / "bin/wl-copy", FAKE)
    out = tmp_path / "copied"
    r = subprocess.run(["sh", "-c", line], input="pässword\n", text=True, timeout=20, capture_output=True,
                       env={"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "OUT": str(out), **env})
    assert r.returncode == code, r.stderr
    if args is None:
        assert not out.exists()
    else:
        assert (out.read_text(), Path(f"{out}.args").read_text().strip()) == ("pässword\n", args)


def test_get_clipboard_uses_it_and_warns():
    card = (ROOT / "components/device/DeviceControlCard.qml").read_text()
    assert "logs.copyPrivateText(d.text" in card and "logs.copyText(" not in card and "clipboard history" in card
    assert "Model.COPY_PRIVATE" in (ROOT / "services/LogService.qml").read_text()


LIMIT = re.search(r'var CLIPBOARD_LIMIT = "([^"]+)"', MODEL)[1]
SHORT = "timeout -k 1 0.5"          # the same command, with less to wait for


def _env(tmp_path, name: str, script: str) -> dict:
    (tmp_path / "bin").mkdir()
    write_exe(tmp_path / f"bin/{name}", "#!/bin/bash\n" + script)
    return {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "OUT": str(tmp_path / "out")}


@pytest.mark.parametrize("script, code, text", [
    ("printf 'hi\\nyou'", 0, "hi\nyou"),
    ("echo 'Nothing is copied' >&2; exit 1", 1, ""),
    ("sleep 30", 124, ""),
    ("trap '' TERM; while :; do sleep 0.1; done", 137, ""),
])
def test_a_paste_ends(tmp_path, script, code, text):
    before, after = re.search(r'var PASTE_TEXT = "([^"]+)" \+ CLIPBOARD_LIMIT \+ "([^"]+)"', MODEL).groups()
    assert LIMIT.startswith("timeout -k ")
    r = subprocess.run(["bash", "-c", before + SHORT + after], capture_output=True, text=True, timeout=10,
                       env=_env(tmp_path, "wl-paste", script))
    assert (r.returncode, r.stdout) == (code, text)


def test_a_longer_text_is_cut_one_byte_over_the_limit(tmp_path):
    before, after = re.search(r'var PASTE_TEXT = "([^"]+)" \+ CLIPBOARD_LIMIT \+ "([^"]+)"', MODEL).groups()
    r = subprocess.run(["bash", "-c", before + LIMIT + after], capture_output=True, timeout=10,
                       env=_env(tmp_path, "wl-paste", "head -c 3000000 /dev/zero"))
    assert len(r.stdout) == (1 << 20) + 1 and r.returncode not in (124, 137)


def test_the_bound_ends_a_hung_copy_but_not_what_serves_it(tmp_path):
    env = _env(tmp_path, "wl-copy", """[[ $1 == hang ]] && exec sleep 30
cat > "$OUT"; ( sleep 1.2; echo served >> "$OUT" ) >/dev/null 2>&1 &""")
    assert subprocess.run([*SHORT.split(), "wl-copy", "hang"], env=env, timeout=10).returncode == 124
    assert subprocess.run([*SHORT.split(), "wl-copy"], env=env, input=b"text\n", timeout=10).returncode == 0
    until = time.monotonic() + 5
    while "served" not in (tmp_path / "out").read_text() and time.monotonic() < until:
        time.sleep(0.05)
    assert (tmp_path / "out").read_text() == "text\nserved\n"      # alive after the bound had passed


def test_every_use_is_bounded():
    for file in [ROOT / "AppState.qml", *(f for d in ("components", "services", "core", "pages") for f in (ROOT / d).rglob("*.qml"))]:
        for n, line in enumerate(file.read_text().splitlines(), 1):
            if re.search(r"""["']wl-(copy|paste)\b""", line):
                assert "Model.clipboardArgv(" in line, f"{file}:{n}"
    card = (ROOT / "components/device/DeviceControlCard.qml").read_text()
    assert "Model.PASTE_TEXT" in card and "clipboardHung" in card
