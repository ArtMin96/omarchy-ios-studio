"""A folder or module that the docs don't list is one that nobody finds. Every folder under components/ has a row in the
folder table of docs/components.md, a line in the file layout of docs/development.md, and is named among the QML screens
in ARCHITECTURE.md. Every module of the calls listener is in the map at the top of its package and in that file layout."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import iosstudio.calls

REPO = Path(__file__).resolve().parents[2]
FOLDERS = sorted(p.name for p in (REPO / "components").iterdir() if p.is_dir() and any(p.glob("*.qml")))
MODULES = sorted(p.name for p in (REPO / "helper/iosstudio/calls").glob("*.py") if p.name != "__init__.py")


def layout() -> str:
    """The block under "File layout" in docs/development.md."""
    text = (REPO / "docs/development.md").read_text()
    return text[text.index("## File layout"):].split("```")[1]


def test_there_is_something_to_check():
    assert {"common", "calls", "callspage"} <= set(FOLDERS)
    assert {"listener.py", "protocol.py"} <= set(MODULES)


@pytest.mark.parametrize("folder", FOLDERS)
def test_the_folder_table_of_components_md_has_it(folder):
    table = re.findall(r"^\| `components/([a-z]+)/` \|", (REPO / "docs/components.md").read_text(), re.M)
    assert folder in table


@pytest.mark.parametrize("folder", FOLDERS)
def test_the_file_layout_of_development_md_has_it(folder):
    components = layout()[layout().index("\ncomponents/"):layout().index("\nhelper/")]
    assert re.search(rf"^  {folder}/ ", components, re.M)


@pytest.mark.parametrize("folder", FOLDERS)
def test_architecture_md_names_it_among_the_screens(folder):
    row = next(line for line in (REPO / "ARCHITECTURE.md").read_text().splitlines() if line.startswith("| QML screens |"))
    assert f"`{folder}/`" in row


@pytest.mark.parametrize("module", MODULES)
def test_the_map_of_the_calls_package_has_every_module(module):
    assert re.search(rf"^  {re.escape(module)} ", iosstudio.calls.__doc__, re.M)


@pytest.mark.parametrize("module", MODULES)
def test_the_file_layout_names_every_module_of_the_listener(module):
    listener = layout()[layout().index("\n    calls/ "):layout().index("\n    features/ ")]
    assert re.search(rf"\b{re.escape(module)}", listener)
