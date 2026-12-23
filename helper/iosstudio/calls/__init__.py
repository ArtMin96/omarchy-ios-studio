"""Phone calls: the background listener between the iPhone (Bluetooth hands-free, PipeWire's org.pipewire.Telephony)
and the popup and the app (docs/calls-protocol.md). `run.py iosstudio.calls.listener`, a systemd user unit.

  protocol.py   the wire format: limits, error codes, cleaning text that comes from the network, sizes
  model.py      phones and calls as they are now, and the ids clients see
  commands.py   checks a client's command against the current state and sends it
  server.py     calls.sock: who may connect, line limits, slow clients
  mic.py        mutes the call's microphone in PipeWire, and reads it back
  popup.py      starts, restarts and ends the popup (calls.qml), and asks it whether it still follows
  tasks.py      the lifetime of background tasks, and an exception as the log may have it
  times.py      since when a call is active, for a listener that starts again in the middle of it
  settings.py   where the call's sound goes and whether to read the contacts, remembered; where the unit files are
  sound.py      the two words for where a call is heard; apart, so the helper's `calls` commands load nothing else for them
  contacts.py   the iPhone's contacts: vCards, which numbers are the same, photos
  lists.py      contacts, recent calls and pictures for the Calls page, a page at a time
  leftovers.py  what is kept about people in the runtime folder, and deleting it; small, the helper's commands use it too
  phonebook.py  when to read them, and reading them through BlueZ's obexd (imports gi for that only)
  sdp.py        asks the iPhone on which channel its phonebook service is, so obexd never uses L2CAP
  bluetooth.py  what BlueZ says about this computer and the paired iPhones, as plain data
  telephony.py  D-Bus (PyGObject's Gio): needs gi, imported only by the listener process
  demo.py       a made-up iPhone instead of D-Bus (IOSSTUDIO_DEMO_CALLS)
  listener.py   puts them together
  gave_up.py    not part of the listener: the program of ios-studio-calls-failed.service, which says once that the
                listener has failed for good
"""
