"""docs/calls-protocol.md is what the listener, the popup and the app agree on, so it has to say what the code does: every
command the socket takes, every error code it answers with, every field of a state line, and the same for the helper's
`calls` commands. And it names nothing that isn't there. The code is asked (its tables of commands, its exceptions as they
are written); nothing here starts a listener, and nothing needs gi."""
from __future__ import annotations

import ast
import asyncio
import json
import re
from pathlib import Path

import pytest

from iosstudio.calls import bluetooth, model, phonebook
from iosstudio.calls.commands import Commands
from iosstudio.calls.lists import Lists
from iosstudio.calls.popup import Popup
from iosstudio.features import calls as helper_group
from iosstudio.features.calls import requirements

REPO = Path(__file__).resolve().parents[2]
DOC = REPO / "docs/calls-protocol.md"
LISTENER = sorted((REPO / "helper/iosstudio/calls").glob("*.py"))
HELPER = [*sorted((REPO / "helper/iosstudio/features/calls").glob("*.py")), REPO / "helper/iosstudio/demo/calls_demo.py"]

# ---------------------------------------------------------------- reading the document


def section(title: str) -> str:
    """What stands under the heading that begins with `title`, down to the next heading of its level or above."""
    lines, fenced, start, level = DOC.read_text().splitlines(), False, None, 0
    for number, line in enumerate(lines):
        fenced ^= line.startswith("```")
        depth = len(line) - len(line.lstrip("#")) if line.startswith("#") and not fenced else 0
        if start is None and depth and line.lstrip("# ").startswith(title):
            start, level = number, depth
        elif start is not None and 0 < depth <= level:
            return "\n".join(lines[start + 1:number])
    assert start is not None, f"docs/calls-protocol.md has no section “{title}”"
    return "\n".join(lines[start + 1:])


def rows(text: str, header: str) -> list[list[str]]:
    """The rows of every table in `text` whose first column is headed `header`, as cells."""
    out: list[list[str]] = []
    inside = False
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")] if line.lstrip().startswith("|") else None
        if cells is None:
            inside = False
        elif cells[0] == header:
            inside = True
        elif inside and not set(line) <= set("|-: "):
            out.append(cells)
    return out


def names(cell: str) -> list[str]:
    """What a cell has in backticks."""
    return re.findall(r"`([^`]+)`", cell)


def first_names(text: str, header: str) -> set[str]:
    found = rows(text, header)
    assert found, f"no table with the first column “{header}”"
    return {names(row[0])[0] for row in found}


def row_of(text: str, header: str, name: str) -> list[str]:
    for row in rows(text, header):
        if name in names(row[0]):
            return row
    pytest.fail(f"docs/calls-protocol.md: the table “{header}” has no row for `{name}`")


# ---------------------------------------------------------------- reading the code

def codes(files: list[Path], exception: str) -> set[str]:
    """The codes that `exception("code", …)` is made with in these files, and those written out as {"code": "…"}. A code
    that is neither written out nor passed on from a caught error (`exc.code`) fails: nobody could tell which it is."""
    found: set[str] = set()
    for file in files:
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.Call) and node.args and exception in (getattr(node.func, "id", ""), getattr(node.func, "attr", "")):
                found |= _written(node.args[0], f"{file.name}:{node.lineno}")
            elif isinstance(node, ast.Dict):
                found |= {value.value for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant)
                          and key.value == "code" and isinstance(value, ast.Constant) and isinstance(value.value, str)}
    return found


def _written(node: ast.expr, where: str) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _written(node.body, where) | _written(node.orelse, where)
    if isinstance(node, ast.Attribute) and node.attr == "code":
        return set()                            # the code of an error that somebody else made
    pytest.fail(f"{where}: an error code that isn't written out; docs/calls-protocol.md can't be checked against it")


class Nothing:
    """The iPhone and the phonebook for a command without arguments: `connect` and `book-refresh` are the two that get so far."""

    async def connect(self) -> None:
        pass

    def refresh(self) -> None:
        pass


def listener_commands() -> Commands:
    """As Listener puts them together (calls/listener.py), without the iPhone behind them."""
    others = {**Lists(Nothing(), None).handlers, **Popup(None, None, None).handlers}
    return Commands(model.State(), Nothing(), None, None, others)


def said(commands: Commands, name: str) -> str:
    """The listener's words about a command that is sent with nothing but its name, "" when it took it."""
    async def ask() -> dict:
        try:
            return await commands.run({"id": 1, "cmd": name})
        finally:
            await commands.tasks.stop()
    return asyncio.run(ask()).get("error", {}).get("message", "")


# ---------------------------------------------------------------- the socket

def test_every_command_of_the_socket_is_in_the_document():
    commands = listener_commands()
    known = set(commands._handlers) | set(commands._others)
    assert {"answer", "contacts", "hide"} <= known          # the phone's, the lists' and the popup's are all in it
    assert known - first_names(DOC.read_text(), "`cmd`") == set()


def test_the_document_names_no_command_that_the_listener_doesnt_know():
    commands = listener_commands()
    unknown = said(commands, "no-such-command")
    assert unknown
    refused = {name for name in first_names(DOC.read_text(), "`cmd`") if said(commands, name) == unknown}
    assert refused == set()


def test_the_error_codes_of_the_socket_are_those_of_the_document():
    assert codes(LISTENER, "Refused") == first_names(section("Socket"), "Code")


def test_a_state_line_is_made_of_what_the_example_shows():
    """The example is what people copy: it has every field, and none that the listener doesn't send."""
    example = json.loads(re.search(r"```json\n(.*?)```", section("State (listener"), re.S).group(1))
    state = model.State()
    phone = model.Phone("/phone", "ag1")
    assert set(example) == {"event", "seq", *state.public()}
    assert set(example["phones"][0]) == set(phone.public(False))
    assert set(example["calls"][0]) == set(model.Call("/phone/call", "ag1/call1", phone).public())


def test_every_field_of_a_state_line_is_explained():
    phone = model.Phone("/phone", "ag1")
    explained = {name.rpartition(".")[2] for row in rows(section("State (listener"), "Field") for name in names(row[0])}
    fields = {*model.State().public(), *phone.public(False), *model.Call("/phone/call", "ag1/call1", phone).public()}
    assert fields - explained == set()


@pytest.mark.parametrize("field, values", [
    ("service", (model.READY, model.NO_TELEPHONY, model.NO_BLUETOOTH)),
    ("sound", (model.COMPUTER, model.IPHONE)),
    ("iphone", (bluetooth.NONE, bluetooth.PAIRED, bluetooth.CONNECTED, bluetooth.READY)),
    ("contacts", (phonebook.OFF, phonebook.LOADING, phonebook.READY, phonebook.NOT_ALLOWED, phonebook.UNAVAILABLE)),
    ("calls[].state", model.STATES)])
def test_every_value_of_a_field_is_in_its_row(field, values):
    row = row_of(section("State (listener"), "Field", field)
    assert set(values) - set(names(row[1])) == set()


def test_the_codes_that_the_qml_service_makes_itself_are_in_its_section():
    """CallService answers a command itself when the listener can't: the page shows those errors like the listener's."""
    own = set(re.findall(r'\{ code: "([a-z-]+)"', (REPO / "services/CallService.qml").read_text()))
    assert {"disconnected", "timeout"} <= own
    assert own - set(names(section("For QML"))) == set()


# ---------------------------------------------------------------- the helper's `calls` group

def helper_section() -> str:
    return section("Helper commands")


def test_the_helper_commands_are_those_of_the_document():
    documented = {names(row[0])[0].split()[1] for row in rows(helper_section(), "Command")}
    assert documented == set(helper_group.GROUPS["calls"])


def test_the_error_codes_of_the_helper_commands_are_those_of_the_document():
    assert codes(HELPER, "HelperError") == first_names(helper_section(), "Code")


def test_the_requirements_are_those_of_the_document_in_its_order():
    missing = requirements.answers(False, True, False, False) + requirements.for_contacts(False, True, False)
    table = rows(helper_section(), "`id`")
    assert [names(row[0])[0] for row in table] == [need["id"] for need in missing]
    for row, need in zip(table, missing):
        assert names(row[2])[0] == need["fix"]["action"], need["id"]
