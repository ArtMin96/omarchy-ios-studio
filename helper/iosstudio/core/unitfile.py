"""Paths in the text of a systemd unit file: what has to be escaped, and what systemd can't take at all."""
from __future__ import annotations


def _checked(path: str) -> str:
    """A path a unit file can hold: absolute, on one line, and no double quote or backslash (systemd refuses those in
    an executable path, escaped or not). ValueError otherwise; the caller says for people what doesn't work now."""
    if not path.startswith("/") or any(c in path for c in '\n\r\0"\\'):
        raise ValueError("a path that a unit file can't hold")
    return path


def exec_path(path: str) -> str:
    """The executable word of ExecStart= (systemd.service(5) "Command lines"), double-quoted so spaces work.

    Specifiers expand in the whole line (literal %: %%). $VAR substitution only applies to the arguments,
    never the executable path, so a $ stays as it is (writing $$ would look for a file named "$$")."""
    return '"' + _checked(path).replace("%", "%%") + '"'


def condition_path(path: str) -> str:
    """A path for a Condition*= setting: no quoting or C escapes there (systemd takes the rest of the line
    as the path, spaces and $ included, and reads \\x20 literally); only %-specifiers expand."""
    return _checked(path).replace("%", "%%")
