"""Recognises "the Apple sign-in helper server didn't answer" in xtool's output, for builds and the Account page.

xtool can't make the machine headers Apple wants with an Apple ID sign-in (X-Apple-I-MD…) itself: it asks an
"omnisette" server for them before every request to Apple, and Apple's own sign-in service (GrandSlam, gsa.apple.com)
answers 503 or drops connections now and then. Either way nothing is wrong with the account or its certificates,
though xtool's message names the request it was preparing (certificates_getCollection, profiles_…).
"""
from __future__ import annotations

import re

from iosstudio.core.output import HelperError, fix

# Every repetition is bounded, and so is the text (_ends): the output can hold megabytes an attacker chose.
_DOWN = re.compile(
    r"keynotfound.{0,200}x-apple-i-md|x-apple-i-md[\w-]{0,40}['\"]? not found"   # an answer without the headers
    r"|/v3/(get_headers|client_info|provisioning_session)\b"                     # xtool names these only when they fail
    r"|expected message '\w{1,80}', got"                                         # the provisioning conversation broke
    r"|developerapixcodeauthmiddleware\W{0,3} threw an error"                    # it only fetches the headers
    r"|gsa\.apple\.com\S{0,200}\s{1,9}failed: http 5\d\d"
    r"|gsa\.apple\.com.{0,300}(connection reset|remoteconnectionclosed)"
    r"|anisette.{0,200}\b50[234]\b|\b50[234]\b.{0,200}anisette|server busy", re.I | re.S)
# Without a host name these mean the sign-in service only where nothing else is being talked to.
_RESET = re.compile(r"connection reset|remoteconnectionclosed|\bhttp 50[234]\b", re.I)
# Apple wants a new sign-in, or this computer is offline: other advice.
_OTHER = re.compile(r"log ?in again|logged out|session.{0,40}expired|network is unreachable|name resolution|"
                    r"not connected to the internet", re.I)
_HEAD, _TAIL = 4 << 10, 12 << 10      # characters that are searched: what failed comes first or last


def _ends(text: str) -> str:
    return text if len(text) <= _HEAD + _TAIL else f"{text[:_HEAD]}\n{text[-_TAIL:]}"


def is_down(text: str, *, signing: bool = False) -> bool:
    """`signing`: the text is from a moment when xtool was only talking to Apple (not to a package host or iPhone)."""
    text = _ends(text)
    if _OTHER.search(text):
        return False
    return bool(_DOWN.search(text) or signing and _RESET.search(text))


def error(detail: str | None, retry: dict | None = None) -> HelperError:
    """The user-facing error: try again (`retry`), or update an xtool that only knows the unreliable server."""
    from iosstudio.features.setup.facts import installed_xtool_has_old_server
    what = "The Apple sign-in helper server is unavailable. Nothing is wrong with your Apple ID or certificates."
    if installed_xtool_has_old_server():
        return HelperError("apple-unreachable", f"{what} Your xtool uses a server that is often down: update xtool, "
                           "then try again.", fix("Update xtool", "setup", step="xtool"), detail)
    return HelperError("apple-unreachable", f"{what} This is usually temporary; try again in a minute.", retry, detail)
