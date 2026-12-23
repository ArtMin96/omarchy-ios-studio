"""The docs people read say what the app has: README.md, docs/guide.md, docs/troubleshooting.md, docs/features/calls.md
and SECURITY.md against lib/Model.js, the texts of the calls feature and the files on disk.

Each test names something that was wrong once after the Calls page came (a guide with eight pages, a README without
`calls`, a quoted message that no code has, test files that were renamed). Nothing here checks wording: only names,
counts and texts that are copied from the code.

    python -m pytest tests/helper/test_docs_calls.py
"""
from __future__ import annotations

import itertools
import re
from pathlib import Path

from iosstudio.calls import gave_up
from iosstudio.features.calls import contacts, requirements

ROOT = Path(__file__).resolve().parents[2]
MODEL = (ROOT / "lib" / "Model.js").read_text()
README = (ROOT / "README.md").read_text()
GUIDE = (ROOT / "docs" / "guide.md").read_text()
TROUBLE = (ROOT / "docs" / "troubleshooting.md").read_text()
CALLS = (ROOT / "docs" / "features" / "calls.md").read_text()


def table(name: str) -> list[dict[str, str]]:
    """`var NAME = [ {a: "x", b: "y"}, … ]` of lib/Model.js: the string fields of each entry."""
    found = re.search(rf"^var {name} = \[\n(.*?)^\]", MODEL, re.S | re.M)
    assert found, f"lib/Model.js has no {name} any more: update this test"
    rows = [dict(re.findall(r'(\w+):\s*"((?:[^"\\]|\\.)*)"', line)) for line in found.group(1).splitlines()]
    return [row for row in rows if row]


PAGES = table("PAGES")
SHORTCUTS = table("SHORTCUTS")


def section(text: str, heading: str) -> str:
    """What stands under `## heading`, up to the next heading of that level."""
    found = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert found, f"no section '{heading}'"
    return found.group(1)


def test_the_model_was_read():
    assert len(PAGES) >= 9 and all(p.get("key") and p.get("label") and p.get("file") for p in PAGES)
    assert sorted(p["file"] for p in PAGES) == sorted(p.name for p in (ROOT / "pages").glob("*Page.qml"))
    assert len(SHORTCUTS) > 30 and all(s.get("group") and s.get("keys") and s.get("text") for s in SHORTCUTS)


# ------------------------------------------------------------------ the pages

def test_the_guide_walks_through_every_page_in_the_sidebars_order():
    assert re.findall(r"^### (.+)$", section(GUIDE, "The pages"), re.M) == [p["label"] for p in PAGES]


def test_the_page_names_of_the_launcher_are_the_apps_pages():
    """`ios-studio <page>`: the README, the guide and the launcher's own help name every page, and no other."""
    keys = [p["key"] for p in PAGES]
    for name, text in (("README.md", README), ("docs/guide.md", GUIDE)):
        lines = [line for line in text.splitlines() if "`ios-studio <page>`" in line]
        assert len(lines) == 1, f"{name}: the line about `ios-studio <page>` moved"
        assert re.findall(r"`([a-z]+)`", lines[0]) == keys, name
    said = re.search(r"ios-studio <page> .*\(([a-z, ]+)\)", (ROOT / "bin" / "ios-studio").read_text())
    assert said and said.group(1).split(", ") == keys, "bin/ios-studio --help"


# ------------------------------------------------------------------ the keys

def shortcut_rows() -> dict[str, str]:
    """The guide's table: action -> keys."""
    rows = re.findall(r"^\| (.+?) \| (.+?) \|$", section(GUIDE, "Keyboard shortcuts"), re.M)
    return {action: keys for keys, action in rows if keys not in ("Keys", "---")}


def test_the_guide_counts_the_pages_as_the_sheet_does():
    count = len(PAGES)
    assert [s["keys"] for s in SHORTCUTS if s["text"] == "Jump to a page"] == [f"1 – {count}"], "the ? sheet"
    assert shortcut_rows().get("Jump to a page") == f"`1` – `{count}`"


def test_the_guide_names_the_same_pages_for_a_key_as_the_sheet():
    """"Search (iPhone, Calls, Projects, Logs)": a key that works on some pages says on which, in both places."""
    labels = {p["label"] for p in PAGES}
    actions = list(shortcut_rows())
    checked = 0
    for entry in SHORTCUTS:
        pages = re.search(r"\(([^)]+)\)$", entry["text"])
        if not pages or not set(pages.group(1).split(", ")) <= labels:
            continue
        checked += 1
        assert any(a.endswith(f"({pages.group(1)})") for a in actions), entry["text"]
    assert checked >= 2


def test_every_key_of_the_sheet_is_in_the_guide():
    written = set(re.findall(r"`([^`]+)`", section(GUIDE, "Keyboard shortcuts")))
    other_name = {"Del": "Delete"}
    keys = {key for entry in SHORTCUTS for key in entry["keys"].split() if key != "–"}
    assert len(keys) > 40
    assert not sorted(k for k in keys if other_name.get(k, k) not in written)


def test_the_guide_says_what_the_keys_do_on_every_page_that_has_its_own():
    """The paragraph under the table: every group of the sheet that is a page, and Calls, whose keys are the lists'."""
    part = section(GUIDE, "Keyboard shortcuts")
    labels = {p["label"] for p in PAGES}
    for page in sorted({s["group"] for s in SHORTCUTS if s["group"] in labels} | {"Calls"}):
        assert re.search(rf"\b(On|In) (the )?{page}\b|\b{page} also has\b", part), page


# ------------------------------------------------------------------ the texts that are quoted

def shown() -> list[str]:
    """Every text the calls feature can show: the helper's check in each of its answers, its errors (they stand under the
    switch or the step that failed), the notifications, and the strings of the page's, the popup's and the settings' QML
    and JavaScript."""
    texts = [gave_up.TITLE, gave_up.BODY]
    for telephony, adapter, powered, pygobject in itertools.product((True, False), (True, False), (True, False, None),
                                                                    (True, False)):
        texts += [r["message"] for r in requirements.answers(telephony, adapter, powered, pygobject)]
    for obexd, allowed in itertools.product((True, False), repeat=2):
        texts += [r["message"] for r in requirements.for_contacts(obexd, True, allowed)]
    files = [ROOT / "lib" / "CallSetup.js", ROOT / "lib" / "Calls.js", ROOT / "pages" / "CallsPage.qml",
             ROOT / "components" / "settings" / "CallsSection.qml", ROOT / "services" / "CallSetupService.qml",
             ROOT / "helper" / "iosstudio" / "calls" / "listener.py",
             ROOT / "helper" / "iosstudio" / "features" / "calls" / "unit.py",
             ROOT / "helper" / "iosstudio" / "features" / "calls" / "contacts.py",
             *sorted((ROOT / "components" / "callspage").glob("*.qml")),
             *sorted((ROOT / "components" / "calls").glob("*.qml"))]
    assert len(files) > 14
    for path in files:
        for literal in re.findall(r'"((?:[^"\\\n]|\\.)*)"', path.read_text()):
            texts.append(literal.replace("\\u00a0", " ").replace('\\"', '"'))
    return texts


def test_what_troubleshooting_quotes_about_calls_is_on_screen_somewhere():
    """A text in quotes is what the reader looks for on the screen. `…` stands for a name that changes."""
    part = section(TROUBLE, "Phone calls")
    quoted = re.findall(r'"([^"\n]+)"', part)
    headings = re.findall(r'^### "([^"\n]+)"$', part, re.M)
    assert len(headings) >= 4 and len(quoted) >= len(headings)
    texts = shown()
    for quote in quoted:
        for piece in filter(None, (p.strip() for p in quote.split("…"))):
            assert any(piece in text for text in texts), f'"{quote}" is in no text of the calls feature'


def test_the_packages_and_the_version_are_the_ones_the_check_asks_for():
    missing = [r["message"] for r in requirements.answers(False, True, True, False)
               + requirements.for_contacts(False, True, True)]
    packages = set(re.findall(r"\(([a-z][a-z0-9-]+)\)", " ".join(missing)))
    assert contacts.PACKAGE in packages and len(packages) == 2
    version = re.search(r"version (\d+\.\d+) or newer", " ".join(missing)).group(1)
    for name, text in (("docs/features/calls.md", CALLS), ("docs/troubleshooting.md", section(TROUBLE, "Phone calls"))):
        for package in sorted(packages):
            assert f"`{package}`" in text, f"{name}: {package}"
        assert f"PipeWire {version} or newer" in text, name
        assert not re.findall(r"PipeWire (?!%s )\d+\.\d+ or newer" % re.escape(version), text), name
    assert f"`{contacts.PACKAGE}`" in README


def test_the_units_of_the_background_service_are_named_where_the_install_is_described():
    """What turning calls on adds to the computer: the README's list of changes and the feature's page name both units."""
    from iosstudio.features.calls import unit
    for name, text in (("README.md", README), ("docs/features/calls.md", CALLS), ("SECURITY.md", (ROOT / "SECURITY.md").read_text())):
        for file in (unit.UNIT, unit.GAVE_UP):
            assert f"`{file}`" in text, f"{name}: {file}"


def test_uninstall_is_described_as_install_sh_does_it():
    """install.sh turns the two background jobs off by itself, phone calls first (turn_off_calls, before anything is
    removed). No doc asks the reader to do one of them first."""
    installer = (ROOT / "install.sh").read_text()

    def function(name: str) -> str:
        body = installer[installer.index(f"\n{name}() {{"):]
        return body[:body.index("\n}\n")]
    body = function("uninstall")
    assert "calls disable" in function("turn_off_calls") and "autorenew --disable" in body, "install.sh changed: update this test"
    assert body.index("turn_off_calls") < body.index("rm -f") < body.index("autorenew --disable"), "install.sh changed: update this test"
    readme = README.split("\n## Uninstall\n", 1)[1].split("\n## ", 1)[0]
    bullets = [line for line in section(GUIDE, "The pages").splitlines() if line.startswith("- Uninstall iOS Studio ")]
    assert len(bullets) == 1, "docs/guide.md: the line about Settings › Uninstall moved"
    for name, text in (("README.md", readme), ("docs/guide.md", bullets[0])):
        assert "turns off automatic re-signing and phone calls" in text, name
    assert not re.search(r"turn (it|them|phone calls) off", readme, re.I)


# ------------------------------------------------------------------ the files that are named

def test_the_files_named_in_calls_md_exist_and_no_test_of_calls_is_left_out():
    part = section(CALLS, "Code and tests")
    paths = [p for p in re.findall(r"`([^`\s]+)`", part) if "/" in p or re.fullmatch(r"[\w*]+\.(qml|js|py)", p)]
    assert len(paths) > 20
    bare = [p for p in paths if re.match(r"(tst|test)_", p)]
    assert not bare, f"a test without its folder: {bare}"
    found = {p: list(ROOT.glob(p.rstrip("/"))) for p in paths}
    assert not [p for p, files in found.items() if not files], "named, and not there"
    named = {file for files in found.values() for file in files}
    tests = [p for p in (ROOT / "tests").rglob("*")
             if re.fullmatch(r"(tst|test)_\w*(calls|phone_book)\w*\.(qml|py)", p.name) and "support" not in p.parts]
    assert len(tests) > 40
    assert not sorted(str(p.relative_to(ROOT)) for p in tests if p not in named)
