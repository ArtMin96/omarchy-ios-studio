---
paths:
  - "helper/iosstudio/calls/**"
  - "helper/iosstudio/features/calls/**"
  - "helper/iosstudio/demo/calls_demo.py"
  - "calls.qml"
  - "components/calls/**"
  - "components/callspage/**"
  - "services/Call*.qml"
  - "lib/Calls.js"
  - "lib/CallSetup.js"
---
# Phone calls rules (the listener, its popup, the `calls` helper group)

Contract: [docs/calls-protocol.md](../../docs/calls-protocol.md). What the user sees:
[docs/features/calls.md](../../docs/features/calls.md). Why it is closed to agents: SECURITY.md, "Phone calls".

## Only a click

- Nothing answers, ends or dials but a click (or key) of the user on the popup or the Calls page. No MCP tool, IPC
  function, deep link, command-line flag or clipboard text does, and the listener never does it by itself.
- A command names its call or iPhone by the id the client was shown, and the listener refuses it when that call isn't
  in a state the command is for (`commands.py`). In the popup every control goes through `CallPress`: a release counts
  only for the state at the press.

- The iPhone's own apps for calls, contacts and messages are refused by the device daemon (`private-app`); never add an
  exception for a tool.
- A row of the Calls page shows the number it calls, and calls only an ordinary one: a service code (`*`, `#`) or a
  number over 20 digits goes into the number field first (`PhoneBook.checkFirst`).

## Numbers and names

- Never in a log (the journal), a notification, a command line, an exception's text or a file outside the runtime
  folder. Log an exception with `tasks.where(exc)` (type and lines, no text); `Refused(code, message)` and
  `HelperError` messages are our own sentences, never the iPhone's, PipeWire's or BlueZ's.
- Contacts and recent calls live in the listener's memory only. The files that may hold a name or number are listed
  in docs/development.md, "Where things live"; a new one needs a reason, 0600 in the runtime folder, and a line there.
- Text from the network goes through `protocol.clean_text` in the listener and `Calls.clean` in QML before it is shown.
- What a crash left in the runtime folder is deleted by the exact name the code gives it (`calls/leftovers.py`), only in
  the listener's own `ios-studio[-demo]/`, never in the folder that a variable names.
- Test data uses obvious placeholders, never a real-looking number or name.

## The listener (helper/iosstudio/calls)

- Stdlib only, on `/usr/bin/python3 -I`. Only `telephony.py` imports `gi` at the top; `phonebook.py` imports it inside
  `ObexLink`. Everything else must import without it, so `tests/helper` runs with pytest alone.
- Event driven: no polling. A timer needs an end that the code can name, and no timer runs for nothing while no call
  is there. Every buffer, list and store has a cap (`protocol.py`, `server.py`, `phonebook.py`).
- One asyncio loop. Background work is a `Tasks.start(coro, over)`; what has to happen after it goes in `over`, not in a
  `finally` of the coroutine (a task cancelled before its first step never enters it). Handlers called before a state
  line goes out must not wait.
- A program the listener starts (`pw-dump`, `pw-cli`, the popup) has a limit (time, output) and is ended by the
  listener when it is over or the listener stops; the popup with its whole process group.
  In `features/calls/` external programs go through `core.subproc.run_cmd` with a timeout, like the rest of the helper.
- A state line goes out only when the state changed (`server.push`), and `seq` counts the lines that were sent. A test
  never waits for a line after something that changed nothing.
- A command, an error code, a state field or a helper action that changes is changed in docs/calls-protocol.md in the
  same commit: `tests/helper/test_docs_calls_protocol.py` compares the two, both ways.
- Real and demo (`demo.py`, `demo/calls_demo.py`) refuse the same things in the same words
  (`tests/cli/test_calls_parity.py`).

## The units

- `features/calls/unit.py` writes both unit files. No option that needs a mount or user namespace (the popup is a
  normal Wayland client), and what the listener newly needs (a socket family, memory) is allowed there first:
  `tests/cli/test_calls_unit_limits.py` runs it under the real limits.
- The units set their own PATH (system folders first) and take our demo and test variables out of the environment. A new
  `IOSSTUDIO_*` variable that the listener reads goes into `unit.CLEAN`, a new program into `unit.TOOLS`
  (`tests/cli/test_calls_unit_environment.py`).
- The helper's `calls` commands load nothing of the listener (no asyncio) and nothing of projects:
  `tests/cli/test_calls_imports.py`.
- Errors of the `calls` group carry the fix that opens Settings › Phone calls (`unit.SETTINGS`), except where nothing
  in the app can help.

## Checks

- `.venv/bin/pytest tests/helper/test_calls_*.py tests/cli/test_calls_*.py tests/helper/test_docs_calls_protocol.py`
  for the listener and the helper group; `.venv/bin/pytest tests/qml` for the popup, the page and `lib/Calls.js`.
- Never use the real iPhone, Bluetooth or the owner's `ios-studio-calls.service` for a test: the fakes are
  `tests/support/fake_telephony.py`, `fake_obex.py`, `calls.py`, `calls_socket.py` and `headless.py`.
- A calls test waits for what happens (a state line, a log entry, the end of a process), never for a time. A limit of
  the listener that a test is about is passed in `tune`; all others get the tests' own (`PATIENT` in
  `tests/support/calls.py`).
- A folder for a socket comes from `tests/support/short_dir.py` (`short_dir(prefix)`), never from a loose
  `mkdtemp(dir="/tmp")`. The tests under the real systemd skip without a user manager, and fail there when
  `IOSSTUDIO_TESTS_SYSTEMD=required` is set (CI's Python jobs).
