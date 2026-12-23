"""Runs tests/qml/ui/tst_*.qml: the app's real pages and components, clicked and typed at in an offscreen window.

They import Quickshell and Omarchy's shell, which qmltestrunner doesn't have, so tests/support/qml/ stands in for both.
Quickshell also makes every folder's singletons known; here a qmldir in a copy of the tree does. Omarchy's
own kit isn't used, so these run in every checkout and in CI. Skipped where qmltestrunner isn't installed.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from test_qml_core import RUNNER, needs_runner

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).parent / "ui"


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("app")
    for top in ("components", "core", "lib", "pages", "services"):
        for folder in (ROOT / top, *(p for p in (ROOT / top).rglob("*") if p.is_dir())):
            copy = root / folder.relative_to(ROOT)
            copy.mkdir()
            types = []
            for file in folder.glob("*.*"):
                (copy / file.name).symlink_to(file)
                if file.suffix == ".qml" and file.read_text().startswith("pragma Singleton"):
                    types.append(f"singleton {file.stem} 1.0 {file.name}\n")
            own = folder / "qmldir"                 # a folder that lists its types itself (components/common, components/base)
            (copy / "qmldir").write_text(own.read_text() if own.is_file() else "".join(types))
    (root / "tests").symlink_to(TESTS)
    return root


@needs_runner
@pytest.mark.parametrize("test_file", sorted(p.name for p in TESTS.glob("tst_*.qml")))
def test_qml_ui(tree: Path, test_file: str) -> None:
    assert RUNNER, "qmltestrunner is missing"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_CONTROLS_STYLE="Basic", QSG_RHI_BACKEND="software", QT_QUICK_BACKEND="software")
    proc = subprocess.run([RUNNER, "-import", str(ROOT / "tests/support/qml"), "-input", str(tree / "tests" / test_file)],
                          capture_output=True, text=True, timeout=120, env=env)
    assert proc.returncode == 0, proc.stdout[-6000:] + proc.stderr[-2000:]
