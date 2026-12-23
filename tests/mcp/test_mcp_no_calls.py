"""Phone calls, contacts and recent calls are out of an agent's reach: SECURITY.md, "Phone calls" ("No tool for
agents", and "no link, IPC call or clipboard text" dials). Each test fails the day someone opens a way in:

- what the server tells an agent (tools, their parameters and values, prompts, resources, instructions, the guide)
  has nothing for calls;
- no file of the server names the helper group `calls`, the listener (its socket, files, service, Python package),
  the telephony bus behind it or the Calls page;
- ios_open_app opens every page it offers and refuses the Calls page, under each name the window has for it;
- a link (`ios-studio calls`, the window's IPC) picks the Calls page and one of its tabs, nothing more: it carries no
  number and nothing dials, answers or ends a call.

The launcher is a fake here, never the real window.

    python -m pytest tests/mcp/test_mcp_no_calls.py
"""
from __future__ import annotations

import ast
import asyncio
import json
import os
import re
from pathlib import Path
from unittest import mock

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from iosstudio_mcp import helper
from iosstudio_mcp.core import errors
from iosstudio_mcp.tools import app as APP
from support import write_exe

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "mcp" / "iosstudio_mcp"
MODEL = (ROOT / "lib" / "Model.js").read_text()

# Telephony in a sentence an agent reads ("call again with job_id" and "a polkit dialog" are not).
TELEPHONY = re.compile(r"phone calls?|incoming calls?|recent calls?|calls page|\bcaller|\bdial(s|led|ling)?\b|"
                       r"\bcontacts?\b|phone ?book|\bhang ?up\b|voicemail|hands-?free|\bhfp\b|bluetooth|\bsms\b", re.I)
# Telephony as a word of a tool's or a parameter's name (ios_<word>_<word>).
NAME_WORDS = {"call", "calls", "caller", "dial", "contact", "contacts", "phonebook", "recents", "voicemail",
              "answer", "decline", "hangup", "sms"}
# The listener by any of its names: socket, lock, files, service, Python packages, the buses it speaks to; and a hint
# that sends an agent to the Calls page.
LISTENER = re.compile(r"calls\.(sock|lock|json|qml)|calls-(contacts|popup)|call-(photos|times)|phonebook|"
                      r"ios-studio-calls|iosstudio[./]calls|features[./]calls|calls_demo|org\.pipewire|org\.bluez|"
                      r"obex|page=\\?['\"](calls?|contacts|recents)", re.I)


def server():
    with mock.patch.dict(os.environ, {"IOSSTUDIO_DEMO": "1"}):
        from iosstudio_mcp import server
        return server


def window_names_for_calls() -> set[str]:
    """The Calls page's key and every alias of it in lib/Model.js (PAGES, PAGE_ALIASES)."""
    assert re.search(r'\{\s*key:\s*"calls"', MODEL), "lib/Model.js has no Calls page any more: update this test"
    aliases = re.search(r"var PAGE_ALIASES = \{(.*?)\n\}", MODEL, re.S).group(1)
    return {"calls"} | {m.group(1).strip('"') for m in re.finditer(r'("[^"]+"|[\w$]+)\s*:\s*"calls"', aliases)}


def own_files(*suffixes: str) -> list[Path]:
    """The app's own files with these suffixes (not the UI kit's links, the tests or hidden folders)."""
    out = []
    for top in sorted(ROOT.iterdir()):
        if top.name.startswith(".") or top.is_symlink() or top.name == "tests":
            continue
        if top.is_file():
            out += [top] if top.suffix in suffixes else []
            continue
        for folder, _dirs, names in os.walk(top):
            out += [Path(folder, n) for n in sorted(names) if Path(n).suffix in suffixes]
    return out


def code(text: str) -> str:
    """QML or JavaScript without its comments."""
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)


def block(text: str, at: int) -> str:
    """The {...} that opens at or after `at`, braces matched."""
    start = text.index("{", at)
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] == "{") - (text[i] == "}")
        if depth == 0:
            return text[start:i + 1]
    raise AssertionError("unbalanced braces")


def function(text: str, name: str) -> str:
    """The body of `function name(...)`."""
    found = re.search(rf"function {name}\(", text)
    assert found, f"function {name} is gone: update this test"
    return block(text, found.end())


# ------------------------------------------------------------------ what the server tells an agent

@pytest.fixture(scope="module")
def wire() -> list[dict]:
    return [t.model_dump(mode="json", by_alias=True, exclude_none=True)
            for t in asyncio.run(server().mcp.list_tools())]


def walk(node, path=""):
    """(path, key, value) for every entry of a JSON value, at any depth."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield path, k, v
            yield from walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for v in node:
            yield from walk(v, path)


def test_no_tool_is_about_calls(wire):
    assert len(wire) >= 100
    for t in wire:
        assert not NAME_WORDS & set(t["name"].split("_")), t["name"]
        assert not TELEPHONY.search(json.dumps(t)), f"{t['name']}: {TELEPHONY.search(json.dumps(t)).group()}"


def test_no_parameter_or_value_is_about_calls(wire):
    names = window_names_for_calls()
    for t in wire:
        for path, key, value in walk(t["inputSchema"]):
            if path.endswith(".properties"):
                assert not NAME_WORDS & set(key.lower().split("_")), f"{t['name']}.{key}"
            if key in ("enum", "const", "default", "examples"):
                values = value if isinstance(value, list) else [value]
                assert not names & {str(v).strip().lower() for v in values}, f"{t['name']}{path}"


def test_no_prompt_resource_or_instruction_is_about_calls():
    s = server()
    listed = {
        "prompts": [p.model_dump(mode="json", exclude_none=True) for p in asyncio.run(s.mcp.list_prompts())],
        "resources": [r.model_dump(mode="json", exclude_none=True) for r in asyncio.run(s.mcp.list_resources())],
        "templates": [r.model_dump(mode="json", exclude_none=True)
                      for r in asyncio.run(s.mcp.list_resource_templates())],
        "instructions": s.INSTRUCTIONS,
        "guide.md": (PKG / "guide.md").read_text(),
        "prompts.py": (PKG / "prompts.py").read_text(),
    }
    assert listed["prompts"] and listed["resources"] and listed["templates"]
    for what, value in listed.items():
        found = TELEPHONY.search(value if isinstance(value, str) else json.dumps(value))
        assert not found, f"{what}: {found.group()}"


# ------------------------------------------------------------------ what the server's code can reach

def test_no_file_of_the_server_names_the_listener_or_its_helper_group():
    files = [p for p in sorted(PKG.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    assert len(files) > 40
    for path in files:
        where = path.relative_to(ROOT)
        assert not re.search(r"call|phone|contact|dial", path.stem, re.I), f"{where}: a module for calls"
        text = path.read_text()
        found = LISTENER.search(text)
        assert not found, f"{where}: {found.group()}"
        if path.suffix != ".py":
            continue
        tree = ast.parse(text)
        # The one place that spells the Calls page's names: the list ios_open_app refuses.
        skip = {id(n) for a in ast.walk(tree) if isinstance(a, ast.Assign) and path == PKG / "tools" / "app.py"
                and any(isinstance(t, ast.Name) and t.id == "CALLS_PAGES" for t in a.targets) for n in ast.walk(a)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
                # helper.call("calls", …), jobs.start("calls", …), a page or a fix named "calls"
                assert node.value.strip().lower() != "calls", f"{where}:{node.lineno}: the word 'calls' alone"
            if isinstance(node, ast.Import | ast.ImportFrom):
                mods = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                assert not any(part.startswith("calls") for m in mods for part in m.split(".")), \
                    f"{where}:{node.lineno}: imports {mods}"


def test_the_helper_is_started_in_one_place():
    """Every helper command an agent's tool runs is built by helper.build_argv from a group named in the server's
    code (checked above); nothing else starts bin/iosstudio-helper."""
    users = {str(p.relative_to(PKG)) for p in PKG.rglob("*.py") if re.search(r"\bHELPER\b", p.read_text())}
    assert users == {"helper.py"}
    assert len(re.findall(r"\bHELPER\b", (PKG / "helper.py").read_text())) == 2      # its path, and build_argv


def test_no_error_sends_an_agent_to_the_calls_page():
    names = window_names_for_calls()
    assert not names & set(helper.NEXT_BY_PAGE)
    tables = [helper.NEXT_BY_PAGE, helper.NEXT_BY_CODE, APP.HUMAN_STEP,
              *(t for t in vars(errors).values() if isinstance(t, dict))]
    hints = [text for table in tables for text in table.values() if isinstance(text, str)]
    assert len(hints) > 50
    for text in hints:
        assert not TELEPHONY.search(text), text
    # A helper error whose fix is on the Calls page reaches the agent as its message only, with no tool to call.
    said = helper.format_error({"code": "calls-off", "message": "Calls are off.", "fix": {"page": "calls"}})
    assert said == "Calls are off. [calls-off]"


# ------------------------------------------------------------------ ios_open_app

@pytest.fixture
def launcher(tmp_path, monkeypatch) -> Path:
    """A fake bin/ios-studio that writes its arguments to the returned file, in a session that could open a window."""
    args = tmp_path / "launcher.args"
    exe = write_exe(tmp_path / "ios-studio", f'#!/bin/sh\necho "$@" > {args}\n')
    monkeypatch.setattr(helper, "APP_LAUNCHER", exe)
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "test")
    monkeypatch.delenv("IOSSTUDIO_DEMO", raising=False)
    return args


def open_app(page: str):
    """ios_open_app the way an agent calls it: through the real server, arguments checked."""
    return asyncio.run(server().mcp.call_tool("ios_open_app", {"page": page}))


def test_the_pages_on_offer_dont_include_calls(wire):
    names = window_names_for_calls()
    assert {"calls", "call", "contacts", "recents"} <= names
    assert names == set(APP.CALLS_PAGES), "lib/Model.js and tools/app.py name the Calls page differently"
    assert not names & set(APP.PAGES)
    schema = next(t for t in wire if t["name"] == "ios_open_app")["inputSchema"]["properties"]["page"]
    assert schema["enum"] == list(APP.PAGES)
    assert schema["default"] == "home"


def test_every_page_on_offer_opens(launcher):
    for page in APP.PAGES:
        launcher.unlink(missing_ok=True)
        result = open_app(page).structured_content
        assert result["done"] is True, page
        assert launcher.read_text().split() == [page]


@pytest.mark.parametrize("page", ["calls", "call", "contacts", "recents", "Calls", " calls ", "CALL", "calls:recents",
                                  "calls/contacts", "recents:dial", "contacts : +10000000000", "call\n"])
def test_the_calls_page_is_refused(launcher, page):
    with pytest.raises(ToolError) as refused:
        open_app(page)
    text = str(refused.value)
    assert text.endswith(APP.NO_CALLS)
    assert "\n" not in text and "validation" not in text and len(text) < 240
    assert "+10000000000" not in text
    assert not launcher.exists(), "the launcher ran"


def test_the_calls_page_is_refused_without_a_window_too(launcher, monkeypatch, tmp_path):
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))       # no Hyprland here to find
    with pytest.raises(ToolError) as refused:
        open_app("calls")
    assert str(refused.value).endswith(APP.NO_CALLS)           # not "ask the user to go to the 'calls' page"


def test_a_page_that_isnt_offered_is_refused_in_one_line(launcher):
    for page in ("nope", "home:calls", "home ", "no\npe", "x" * 500):
        with pytest.raises(ToolError) as refused:
            open_app(page)
        text = str(refused.value)
        assert "There is no page" in text and "home, setup, account" in text
        assert "\n" not in text and len(text) < 240
        assert not launcher.exists(), page


# ------------------------------------------------------------------ links and the window's IPC

def test_the_launcher_and_the_window_take_a_page_only():
    """`ios-studio <page>` is the only link there is: one IPC call, `nav`, with the page's name."""
    assert re.findall(r"qs ipc[^\n]*\bcall (\w+) (\w+)", (ROOT / "bin" / "ios-studio").read_text()) == [
        ("iosstudio", "nav")]
    for path in [ROOT / "install.sh", *sorted((ROOT / "bin").iterdir()), *own_files(".desktop", ".sh")]:
        assert not re.search(r"x-scheme-handler|MimeType=", path.read_text()), f"{path.name} registers a link"


def test_no_ipc_call_reaches_calls():
    about_calls = re.compile(r"(?<!Qt\.)\bcall|\bCall|dial|answer|decline|hang ?up|contact|phone|number", re.I)
    handlers = 0
    for path in own_files(".qml"):
        where = path.relative_to(ROOT)
        text = code(path.read_text())
        if re.search(r"call|phonebook", str(where), re.I):
            # The popup, the Calls page and their services: no IPC, and no reading of a link's parameters or of
            # the clipboard. What they do starts with a click or a key in them.
            for word in ("IpcHandler", "pageParams", "onNavigated", "clipboard", "wl-paste", ".paste("):
                assert word.lower() not in text.lower(), f"{where}: {word}"
        for found in re.finditer(r"\bIpcHandler\s*\{", text):
            handlers += 1
            body = block(text, found.start())
            assert not about_calls.search(body), f"{where}: an IPC call about calls: {about_calls.search(body).group()}"
    assert handlers == 1, "the window's IPC moved: update this test"
    # What `status` answers: the page's name and the build services, nothing of the calls.
    status = code(function((ROOT / "AppState.qml").read_text(), "statusJson"))
    assert "page: root.page" in status
    assert not about_calls.search(status)


def test_a_link_carries_a_tab_and_an_action_and_the_calls_page_reads_the_tab_only():
    parse = code(function(MODEL, "parseDeepLink"))
    assert set(re.findall(r"params\.(\w+)\s*=", parse)) == {"tab", "action"}
    assert re.findall(r"params\[(\w+)\]\s*=\s*(\w+)", parse) == [("k", "implied")]       # ALIAS_PARAMS, below
    implied = block(MODEL, MODEL.index("var ALIAS_PARAMS"))
    assert set(re.findall(r"(\w+):\s*\"", implied)) == {"tab"}
    assert set(re.findall(r'(\w+):\s*\{\s*tab:\s*"(?:contacts|recents)"', implied)) == {"contacts", "recents"}

    # `navTab <page> <tab>` (AppState.navLink) adds a tab too, and nothing else.
    assert set(re.findall(r"params\.(\w+)\s*=", function((ROOT / "AppState.qml").read_text(), "navLink"))) == {"tab"}

    activated = code(function((ROOT / "pages" / "CallsPage.qml").read_text(), "activated"))
    assert set(re.findall(r"params\.(\w+)", activated)) == {"tab"}
    assert set(re.findall(r"(\w+)\(", activated)) <= {"String", "setTab", "callLater"}, activated
    assert "action" not in activated and "text" not in activated


# ------------------------------------------------------------------ the promise, where people read it

def test_the_promise_is_written_down():
    security = (ROOT / "SECURITY.md").read_text()
    assert "**No tool for agents.** The MCP server has none for calls." in security
    assert "no link, IPC call or clipboard text can do it" in security
    doc = " ".join((ROOT / "docs" / "mcp.md").read_text().split())
    assert "no tool for phone calls" in doc and "refuses the Calls page" in doc
    assert "test_mcp_no_calls.py" in (ROOT / ".claude" / "rules" / "mcp.md").read_text()
