"""Every `fix.action` the helper's `calls` group can send is one the app does something for.

The helper names a button of the app in a fix: of a requirement of `calls status` ({label, action}) and of an error
({label, page, action}). The app's list is ACTIONS in lib/CallSetup.js, which services/CallSetupService.qml's run() does
(tests/qml/ui/tst_calls_setup_actions.qml runs each one). An action the helper sends that isn't there would be a button
that does nothing. A place ("calls...") is no action: pages/SettingsPage.qml shows the section for it.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [*sorted((ROOT / "helper/iosstudio/features/calls").glob("*.py")), ROOT / "helper/iosstudio/demo/calls_demo.py"]


def sent(source: Path) -> set[str]:
    """The actions in the file's fixes: {"action": "x"} and fix(label, page, step, "x") / fix(..., action="x")."""
    found = set()
    for node in ast.walk(ast.parse(source.read_text())):
        values: list[ast.expr] = []
        if isinstance(node, ast.Dict):
            values = [v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == "action"]
        elif isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "fix":
            values = [k.value for k in node.keywords if k.arg == "action"] + node.args[3:4]
        for value in values:
            assert isinstance(value, ast.Constant) and isinstance(value.value, str), f"{source.name}:{value.lineno}: an action that isn't a plain text"
            found.add(value.value)
    return found


def app_actions() -> set[str]:
    listed = re.search(r"^var ACTIONS = \[(.*?)\]", (ROOT / "lib/CallSetup.js").read_text(), flags=re.M | re.S)
    assert listed, "ACTIONS in lib/CallSetup.js"
    return set(re.findall(r'"([^"]+)"', listed.group(1)))


def test_the_helper_sends_fix_actions() -> None:
    """The scan finds them: the ones this was written for are there."""
    actions = set().union(*(sent(s) for s in SOURCES))
    assert {"update", "bluetooth-on", "contacts-install", "contacts-retry"} <= actions


def test_the_app_does_every_action_the_helper_sends() -> None:
    known = app_actions()
    for source in SOURCES:
        unknown = {a for a in sent(source) if a not in known and not re.match(r"calls(-|$)", a)}
        assert not unknown, f"{source.name} sends {sorted(unknown)}: lib/CallSetup.js ACTIONS and CallSetupService.run() don't know it"


def test_every_action_has_a_branch_in_the_service() -> None:
    """A name in the list that run() never looks at would be a button that does nothing."""
    service = (ROOT / "services/CallSetupService.qml").read_text()
    run = service[service.index("  function run(step)"):service.index("  function runOther(step)")]
    commands = service[service.index("readonly property var _commands"):service.index("  function run(step)")]
    for action in app_actions():
        assert f'step.action === "{action}"' in run or f'"{action}": {{ argv:' in commands, action
