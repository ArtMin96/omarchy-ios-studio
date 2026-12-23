"""The iPhone's own apps for calls, contacts and messages. No command of the device daemon starts, stops, reads or
presses in them (SECURITY.md, "Phone calls": an agent can't place or take a call and can't read who you know).

Not a feature module (the loader only imports real.py and demo.py). Stdlib only; the real and the demo side use the
same list and raise the same error.

    refuse_private(bundle_id)                  an app a caller asked for by bundle id
    refuse_private(bundle_id, in_front=True)   the app the daemon found in front by itself
    await refuse_launch(bundle_id, args, env, entry)   every way to start an app: the list, and no launch
                                               arguments or environment for one of the iPhone's own apps

What the code sees is always a bundle id from the iPhone's app list (installation_proxy): a caller's `bundleId`, or
the list's entry for a running process's .app folder. Bundle ids are compared without case, and in the `XTL-<TEAM>.`
form too. A process that the app list doesn't know (SpringBoard on iOS 27) is never picked at all.

The daemon can't tell a click in the iOS Studio window from an agent's tool call (both are clients of the same
socket), so the window's own Screen inspector is refused as well.
"""
from __future__ import annotations

from typing import Awaitable, Callable

from iosstudio.device.protocol import DeviceError

CODE = "private-app"
SYSTEM_CODE = "system-app"

# casefolded bundle id -> the name people know it by
PRIVATE_APPS: dict[str, str] = {
    # calls
    "com.apple.mobilephone": "Phone",
    "com.apple.incallservice": "the call screen",            # a call's full screen and its banner over other apps
    "com.apple.facetime": "FaceTime",
    "com.apple.facetimelinktrampoline": "FaceTime",          # opens FaceTime links
    "com.apple.sosbuddy": "Emergency SOS",                   # reaches emergency services over satellite
    # contacts
    "com.apple.mobileaddressbook": "Contacts",
    "com.apple.peopleviewservice": "Contacts",               # the contact list other apps show to pick from
    "com.apple.contactsui.carousel": "Contacts",
    "com.apple.contactsui.limitedaccesspromptview": "Contacts",
    # messages
    "com.apple.mobilesms": "Messages",
    "com.apple.mobilesms.compose": "Messages",               # the message sheet other apps show
    "com.apple.messages.remotealerts": "Messages",
    # system surfaces that suggest people, show a call or act on a request to call
    "com.apple.springboard": "the Home Screen",              # also the Lock Screen
    "com.apple.spotlight": "Search",
    "com.apple.siri": "Siri",
    "com.apple.siriapp": "Siri",
    "com.apple.campo": "Siri",
}


def private_name(bundle_id) -> str | None:
    """The app's name when `bundle_id` (any case, plain or XTL-<TEAM>.) is on the list, else None."""
    low = str(bundle_id or "").strip().casefold()
    if low.startswith("xtl-") and "." in low:
        low = low.split(".", 1)[1]
    return PRIVATE_APPS.get(low)


def refuse_private(bundle_id, in_front: bool = False) -> None:
    """Raise `private-app` when the app is on the list. No `fix`: there is nowhere in iOS Studio to go.
    in_front: the daemon found the app in front by itself, nobody asked for it."""
    name = private_name(bundle_id)
    if name is None:
        return
    mine = "calls, contacts and messages on the iPhone are yours alone."
    if in_front:
        raise DeviceError(CODE, f"{name[0].upper()}{name[1:]} is in front on the iPhone. iOS Studio never reads or "
                                f"presses there: {mine} Open your app on the iPhone, then try again.")
    raise DeviceError(CODE, f"iOS Studio never starts, stops, reads or presses in {name}: {mine} "
                            "Use the iPhone itself for that.")


def refuse_system_options(app: dict | None, args, env) -> None:
    """Raise `system-app` when launch arguments or environment are meant for one of the iPhone's own apps (an index
    entry with `system`). Safari takes a web address as an argument, and an address can ask iOS to start a call."""
    if app and app.get("system") and (args or env):
        raise DeviceError(SYSTEM_CODE, f"Launch arguments and environment variables only go to apps you installed. "
                                       f"{app.get('name') or app.get('bundleId')} is one of the iPhone's own apps: "
                                       "start it without them.")


async def refuse_launch(bundle_id, args, env, entry: Callable[[], Awaitable[dict | None]]) -> None:
    """Before an app is started. `entry()` gives the app's AppIndex entry; it is only asked for when the launch
    carries arguments or environment."""
    refuse_private(bundle_id)
    if args or env:
        refuse_system_options(await entry(), args, env)
