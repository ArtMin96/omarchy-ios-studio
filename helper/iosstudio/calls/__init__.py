"""Phone calls: the background listener between the iPhone (Bluetooth hands-free, PipeWire's org.pipewire.Telephony)
and the popup and the app (docs/calls-protocol.md). `run.py iosstudio.calls.listener`, a systemd user unit.

  protocol.py   the wire format: limits, error codes, cleaning text that comes from the network, sizes
  model.py      phones and calls as they are now, and the ids clients see
  commands.py   checks a client's command against the current state and sends it
  server.py     calls.sock: who may connect, line limits, slow clients
  mic.py        mutes the call's microphone in PipeWire, and reads it back
  popup.py      starts, restarts and ends the popup (calls.qml), and asks it whether it still follows
  tasks.py      the lifetime of background tasks
  times.py      since when a call is active, for a listener that starts again in the middle of it
  settings.py   where the call's sound goes and whether to read the contacts, remembered
  contacts.py   the iPhone's contacts: vCards, which numbers are the same, photos
  lists.py      contacts, recent calls and pictures for the Calls page, a page at a time
  phonebook.py  when to read them, and reading them through BlueZ's obexd (imports gi for that only)
  telephony.py  D-Bus (PyGObject's Gio): needs gi, imported only by the listener process
  demo.py       a made-up iPhone instead of D-Bus (IOSSTUDIO_DEMO_CALLS)
  listener.py   puts them together
"""
