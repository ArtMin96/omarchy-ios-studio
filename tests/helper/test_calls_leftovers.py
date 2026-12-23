"""What is deleted from the listener's runtime folder after a crash (calls/leftovers.py): the names that this code gives
its own files there, and nothing that only looks like them."""
from __future__ import annotations

from pathlib import Path

import pytest

from iosstudio.calls import leftovers, phonebook

OURS = "phonebook-0123456789abcdef"


def filled(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "file").write_text("placeholder")
    return folder


@pytest.mark.parametrize("name", [
    "phonebook-backup-2026", "phonebook-", "phonebook-1", "phonebook-2026", "my-phonebook-0123456789abcdef",
    "phonebook-0123456789ABCDEF", "phonebook-0123456789abcdef-old", "phonebook-0123456789abcdef0", "phonebook-0123456789abcdeg",
    "phonebook-0123456789abcdef\n", "call-photos-2026"])
def test_a_folder_of_the_user_is_kept(tmp_path, name):
    ours, theirs = filled(tmp_path / OURS), filled(tmp_path / name)
    leftovers.clear(tmp_path)
    assert (theirs / "file").read_text() == "placeholder" and not ours.exists()


def test_what_the_code_creates_is_deleted(tmp_path):
    """Not a copy of the pattern: the folder that a transfer makes for itself."""
    targets = [phonebook.Target(tmp_path) for _ in range(20)]
    for target in targets:
        target.path.write_text("placeholder")
    filled(tmp_path / leftovers.PHOTOS)
    leftovers.clear(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_link_with_such_a_name_leads_nowhere_else(tmp_path):
    theirs = filled(tmp_path / "theirs")
    for name in (OURS, leftovers.PHOTOS):
        (tmp_path / name).symlink_to(theirs)
    leftovers.clear(tmp_path)
    assert (theirs / "file").read_text() == "placeholder"


def test_a_folder_that_is_not_there(tmp_path):
    leftovers.clear(tmp_path / "missing")
