# Phone controls and GPX routes

Things you would otherwise pick the iPhone up for: move copied text to it and back, turn it, restart it, walk it
along a route, collect a sysdiagnose, and post or watch Darwin notifications.

| What | In the window | For agents | Needs |
|---|---|---|---|
| Clipboard | iPhone › Screen › Live view | `ios_clipboard_get`, `ios_clipboard_set` | iOS 27 |
| Rotate | iPhone › Screen › Live view | `ios_rotate` | iOS 27 (reading works on every iOS) |
| GPX route | iPhone › Location | `ios_location_play`, `ios_location_clear` | Developer Mode |
| Sysdiagnose | iPhone › Info › Maintenance | `ios_sysdiagnose` | Developer Mode |
| Restart | iPhone › Info › Maintenance | `ios_device_restart` | |
| Darwin notifications | | `ios_notification_post`, `ios_notification_observe` | |

Commands and events: [deviced-protocol.md](../deviced-protocol.md#phone-controls).

## Clipboard

It works through CoreDevice's pasteboard service. A clipboard can hold a password, so iOS Studio reads it only when
you press Get clipboard or an agent calls `ios_clipboard_get`. The text goes to this computer's clipboard over a
pipe; iOS Studio doesn't show, store or log it, and errors carry only the type of the failure.

A clipboard history would save it to disk like anything else you copy. So the window copies it with
`wl-copy --sensitive`, which adds the hint `x-kde-passwordManagerHint`; Omarchy's clipboard history skips such copies,
and so should others. An older `wl-copy` can't add the hint: the text is still copied, and the message then says that
it may stay in the clipboard history. A program that owns this computer's clipboard and doesn't answer is given 10
seconds; the window then says so.

For agents, `ios_clipboard_get` isn't marked read-only, so that their app asks you first.

The daemon first asks only what kinds of content were copied, so a picture on its own is never loaded, and then for the
text if that is an item's first type. The iPhone answers both at once. An app can also promise the text instead.
Loading the rest can stall the phone's clipboard for about a minute, for every app, so only the window does that (it
says so after 12 seconds); an agent gets `kind: "slow"`.

Only text and links, up to 1 MB. Pictures and files are reported as `other`.

## Rotate

The iPhone acts as if you turned it: apps that support landscape turn, portrait-only apps don't, and with
orientation lock on nothing turns (iOS Studio says so). It stays turned until you rotate it back or move the phone.
Rotate picture, in the Capture card, only turns the picture on this computer.

Rotating, the clipboard and the sysdiagnose use services of the developer image. If the mounted one is too old, the
error offers Update developer image, which is refused while a route plays or a sysdiagnose runs.

## Restart

The daemon refuses while an app installs, files are copied, or a debug session, recording, packet capture or
sysdiagnose runs, and names what is in the way. After the restart the iPhone needs its passcode before anything
can connect; iOS Studio then reconnects by itself. A simulated location ends with the restart.

## GPX routes

The file is read with the standard library's expat parser. A DTD or entities, more than 20 MB or more than 100,000
points are refused. The daemon moves the phone once a second in route time (seconds since the first point, times
the speed) and interpolates between points, so sparse files move smoothly and a new speed applies without a jump.
Pauses over 5 minutes are shortened to 5; without times the pace is 5 km/h.

A route belongs to the client that plays it: closing the window (or the agent's server) brings the real location
back. A place set with Set location is different: it stays until it's cleared or the device service stops.

pymobiledevice3 has a GPX player too, but it sleeps from point to point, so its speed can't change while it plays.

## Sysdiagnose

iOS collects the archive (several minutes, no progress), then the daemon copies it to
`~/.cache/ios-studio/sysdiagnose/`. It waits up to 30 seconds until the file on the phone has the size iOS announced,
and deletes it there only after a copy of exactly that size. If the size differs, collecting fails and the original
stays on the phone; if iOS announced none, the copy is kept and so is the original. The folder is readable only by you
and keeps the newest 3 archives. **It contains personal data**: logs, network names, app usage. With a cable the copy
is much faster.

For agents, `ios_sysdiagnose` is a dry run until `confirm=true`.

It ends when you cancel it, close iOS Studio or lose the connection. The iPhone can't be told to stop, so it may go on
collecting for a few minutes after a cancel.

## Code and tests

- `helper/iosstudio/device/features/controls/`, `location/` (`core.py`: GPX reader and `Player`) and `sysdiagnose/`
- `helper/iosstudio/features/location_files.py` (the file chooser)
- `mcp/iosstudio_mcp/tools/controls.py`, `ios_location_play` in `tools/device.py`
- `components/device/DeviceControlCard.qml`, `DeviceRouteCard.qml`, `DeviceMaintenanceCard.qml`
- `COPY_PRIVATE` in `lib/Model.js` and `copyPrivateText()` in `services/LogService.qml` (the sensitive copy)
- Tests: `tests/helper/test_copy_private.py`, `test_dev_controls.py`, `test_dev_location_route.py`, `test_dev_sysdiagnose.py`,
  `test_gpx_route.py`, `tests/cli/test_location_files_cli.py`, `tests/mcp/test_mcp_controls.py`
