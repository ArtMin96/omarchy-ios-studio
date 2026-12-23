"""The `calls` commands (docs/calls-protocol.md, "Helper commands")."""
from __future__ import annotations

from iosstudio.calls import settings
from iosstudio.core import output
from iosstudio.core.output import HelperError
from iosstudio.features.calls import contacts as people
from iosstudio.features.calls import requirements, unit


def state() -> dict:
    unit_state = unit.state()
    live = people.live() if unit_state["running"] else ""       # what is really going on, if it can say
    contacts = live != "off" if live else settings.contacts()
    needs = requirements.check() + requirements.for_contacts(people.installed(), contacts, live != "not-allowed")
    return {**unit_state, "sound": settings.sound(), "contacts": contacts, "requirements": needs}


def answer() -> int:
    return output.ok(state())


def status(_flags: dict) -> int:
    return answer()


def enable(_flags: dict) -> int:
    unit.enable()
    return answer()


def disable(_flags: dict) -> int:
    unit.disable()
    return answer()


def restart(_flags: dict) -> int:
    """The app's "Start it again": one command, so that what fails is the start and calls stay on."""
    unit.start_again()
    return answer()


def contacts(flags: dict) -> int:
    asked = [name for name in ("on", "off", "install") if flags.get(name)]
    if len(asked) != 1:
        raise HelperError("bad-args", "Use one of --on, --off and --install.")
    if asked == ["install"]:
        return _install(flags)
    people.turn(asked == ["on"])
    return answer()


def _install(flags: dict) -> int:
    from iosstudio.features.setup.runtime import streaming  # lazy: Setup's code is only needed here

    def run(_flags: dict) -> int:
        people.install()
        return output.done(True, state())
    return streaming(run)(flags)


def refresh(_flags: dict) -> int:
    """install.sh, after an update or a move: point the unit at this folder and run this code. Nothing when it's off."""
    unit.refresh(people.in_call)
    return answer()
