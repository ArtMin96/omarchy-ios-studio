"""The desktop's file chooser through the xdg-desktop-portal (org.freedesktop.portal.FileChooser.OpenFile).

A child-process script, never imported by the helper: core/desktop.py runs it with the system Python, because it
needs PyGObject (python-gobject), which the stdlib-only helper can't import. The portal answers on a Response
signal sent only to the connection that asked, so one connection has to make the call and wait for the answer;
`gdbus call` and `busctl call` exit before it arrives. Omarchy 4.6's omarchy-file-select works the same way.

  portal_chooser.py --title T [--directory] [--start DIR] [--extensions "png jpg"]
  prints the chosen path; exit 0 = picked, 1 = cancelled, 2 = no chooser (no PyGObject, no portal, no bus).
"""
import argparse
import os
import sys

PICKED, CANCELLED, UNAVAILABLE = 0, 1, 2
ANSWER_TIMEOUT_SEC = 600


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", default="Choose")
    ap.add_argument("--directory", action="store_true")
    ap.add_argument("--start", default="")
    ap.add_argument("--extensions", default="")
    args = ap.parse_args()
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError):
        return UNAVAILABLE
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        loop = GLib.MainLoop()
        answer: dict = {}

        def on_response(_conn, _sender, _path, _iface, _signal, params):
            code, results = params.unpack()
            answer["code"] = code
            answer["uris"] = list(results.get("uris", [])) if code == 0 else []
            loop.quit()

        def subscribe(path):
            bus.signal_subscribe("org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
                                 path, None, Gio.DBusSignalFlags.NONE, on_response)

        # The request path follows from our bus name and token, so listen before asking (a quick answer can't be
        # missed); portals older than the token convention answer on the handle they return instead.
        token = "iosstudio%d" % os.getpid()
        predicted = "/org/freedesktop/portal/desktop/request/%s/%s" % (bus.get_unique_name()[1:].replace(".", "_"), token)
        subscribe(predicted)
        options = {"handle_token": GLib.Variant("s", token), "multiple": GLib.Variant("b", False),
                   "modal": GLib.Variant("b", True)}
        if args.directory:
            options["directory"] = GLib.Variant("b", True)
        if args.start and os.path.isdir(args.start):
            options["current_folder"] = GLib.Variant("ay", os.fsencode(os.path.abspath(args.start)) + b"\0")
        exts = [e.lstrip(".").lower() for e in args.extensions.split()]
        if exts and not args.directory:
            pats = [(0, "*." + e) for e in exts] + [(0, "*." + e.upper()) for e in exts]
            label = " ".join("*." + e for e in exts)
            options["filters"] = GLib.Variant("a(sa(us))", [(label, pats), ("All files", [(0, "*")])])
            options["current_filter"] = GLib.Variant("(sa(us))", (label, pats))
        handle = bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                               "org.freedesktop.portal.FileChooser", "OpenFile",
                               GLib.Variant("(ssa{sv})", ("", args.title, options)), None,
                               Gio.DBusCallFlags.NONE, 30000, None).unpack()[0]
        if handle != predicted:
            subscribe(handle)
        GLib.timeout_add_seconds(ANSWER_TIMEOUT_SEC, loop.quit)
        loop.run()
    except GLib.Error as exc:
        print(exc.message, file=sys.stderr)
        return UNAVAILABLE
    uris = answer.get("uris") or []
    if not uris:
        return CANCELLED
    print(GLib.filename_from_uri(uris[0])[0])
    return PICKED


if __name__ == "__main__":
    sys.exit(main())
