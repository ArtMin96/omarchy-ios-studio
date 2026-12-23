# Phone calls

When your iPhone rings, a small popup on this computer lets you answer or decline, talk, and end the call. It works
while iOS Studio is closed. The Calls page calls people from this computer: your recent calls, your contacts, or a number.

![The popup for a ringing iPhone: photo, name and number, Decline and Answer](../screenshots/calls-popup-ringing.png)

It is off until you turn it on. It uses Bluetooth, the way a car or a headset does: this computer is the hands-free
unit, the iPhone makes the call. No Apple ID, cable, Developer Mode or developer image is involved.

**Known problem: the other side may not hear you.** In our tests so far, with one iPhone 17 Pro and one laptop that has
a common Intel Bluetooth adapter (USB ID 8087:0a2b), the caller was heard on the computer, but the other side didn't
hear the laptop's microphone. We are working on the cause. We don't know yet whether other iPhones or other computers
have the problem. Until it is fixed, [move the call's sound to the iPhone](#if-the-other-side-doesnt-hear-you) with the
Audio button on the iPhone's call screen.

## Set it up

Open Calls in the sidebar. It shows one step at a time and goes on by itself when a step is done.

1. **Turn on.** Press Turn on phone calls.
2. **Connect iPhone.** On the iPhone, open Settings › Bluetooth and stay there: it can only be found while that screen is
   open. Press Open Bluetooth, pick your iPhone in Omarchy's Bluetooth panel (also on Super + Ctrl + B) and confirm the
   code on both. You do this once. It is separate from the pairing on the iPhone page, which is for installing apps.
3. **Contacts.** Press Show contacts to see your contacts and recent calls, and the names of callers. If the package
   `bluez-obex` is missing, the same button installs it and you're asked for your password once. Then, on the iPhone, go to
   Settings › Bluetooth, tap ⓘ next to this computer's name and turn on Sync Contacts. The page notices by itself. After
   ten minutes it stops asking the iPhone, and the step gets a Check again button.

![Calls, step 3: where Sync Contacts is on the iPhone](../screenshots/calls-setup.png)

The third step can wait: press Not now. You can still type a number to call it, and answer calls. Set up on the Calls page
brings the step back.

If the Sync Contacts switch isn't there, leave that page on the iPhone and open it again: it can take a few minutes to
appear. Two other projects saw some iPhones offer it only to cars. An iPhone without any contacts and calls looks the same
to iOS Studio as one that doesn't share them, so the step stays there; use Not now.

A step that waits says so, and after half a minute it adds what usually helps. When a step's button or a switch in
Settings › Phone calls doesn't work, the reason stands right under it, with a button when there is something to
press. It goes away when you try again. Step 2 can look different:

- Your iPhone was paired before and isn't connected: the step has Connect. Open Bluetooth beside it is for another
  iPhone, or for one that never connects: pair it again there.
- Your iPhone is connected, but not for calls: on the iPhone, open Settings › Bluetooth, tap this computer's name to
  disconnect, and tap it again. Then press Try again.

When something is missing later, such as Bluetooth being off, the page shows that step again. Settings › Phone calls has the
same steps, and the switches to turn calls or contacts off.

![Settings › Phone calls](../screenshots/settings-calls.png)

Calls need PipeWire 1.4 or newer with its Bluetooth support, and the package `python-gobject`. A current Omarchy has
both. If one is missing, step 1 says so: Update Omarchy opens Omarchy's menu on Update. Choose Omarchy there, and press
Check again when the update is done.

If step 1 says that this computer's sound service isn't ready for calls, press Restart sound. Sound stops for a few
seconds. If that doesn't help, the step gets a Troubleshooting button, which opens the troubleshooting file. The part to
read there is [about WirePlumber's settings](../troubleshooting.md#this-computers-sound-service-isnt-ready-for-calls).

### Reconnecting

The iPhone should reconnect by itself when it comes back in range. If it doesn't, press Connect on the Calls page, or tap
this computer's name in the iPhone's Bluetooth settings.

![Calls, step 2 for an iPhone that was paired before: Connect, and Open Bluetooth beside it](../screenshots/calls-reconnect.png)

## Use it

| Where | What |
|---|---|
| The popup | Appears when the iPhone rings or calls someone, with the window open or closed, and goes when the call ends |
| Calls | Recent calls and contacts, each with Call. Type a name to search or a number to call it. A call that is going on shows beside the title, with End, or Answer and Decline |
| Settings › Phone calls | On or off, contacts and recent calls, the step that is missing, and where a call's sound goes |

### The popup

It opens in the top right corner of the monitor you're working on.

While the iPhone rings you can Answer or Decline. The ✕ only hides the popup for this call: your iPhone keeps ringing, and another
call brings the popup back.

![The slim bar during a call: name, time, an arrow, Mute and End call](../screenshots/calls-popup-bar.png)

Once you talk, the popup shrinks to a slim bar with the name, the time, Mute and End call. The arrow, or a click on the
name, opens the card with the number, the keypad and where the sound is. The arrow on the card shrinks it again.

Mute is for this call's microphone only, not for other apps, and ends with the call. It stays on when the service has to
start again during the call. A call muted in a volume mixer shows as muted here too, and Unmute here ends that as well.
A mixer's mute ends with the call too: the next call starts unmuted.

![The open card: number, time, Keypad and where the sound is](../screenshots/calls-popup-card.png)

When a second call comes in, the card opens by itself. Hold and answer puts the first call on hold.

![A second call ringing, with the first one below it](../screenshots/calls-popup-two.png)

Drag the popup by any part that isn't a button to move it. It stays there for the next calls too, on each monitor
separately. A double click puts it back in the top right corner.

### The Calls page

![Calls › Recents](../screenshots/calls.png)

Recents shows who called and whom you called, with missed calls in red and repeated calls in one row. Contacts lists the
people on your iPhone. Point at a row, or select it, to see its Call button.

A row calls only the number it shows. Someone with several numbers has "3 numbers" there instead, and the button opens
the list of them. A service code (`*`, `#`) or a number over 20 digits goes into the number field first; its button says
Check first. An iPhone can take such a code as an order (`**21*…#` forwards all calls), and a contact card that you got
from somebody can have one. In the field you see all of it, and Call calls it.

When the page needs more than a moment, it says what it waits for: Checking phone calls…, then Reading your iPhone's
contacts and recent calls…. A list that can't be read says Couldn't load this list, with the reason and Try again.

A call that is going on has a row beside the page's title, with End, or with Answer and Decline while it rings. These
buttons stay when the popup is hidden. In a narrow window they are round and show only their icon; point at one to see
its name.

![Calls › Contacts, with the numbers of one person](../screenshots/calls-contacts.png)

On the Calls page (key 5) the field is ready to type in. `↑` and `↓` select a row, Enter calls it, Esc clears the field,
`←` and `→` switch between Recents and Contacts when the field isn't focused. A click on a row only selects it. Someone
with several numbers gets a short list to choose from. The button beside the field opens a keypad; hold 0 for +.

A number can have digits, `+`, `*` and `#`, at most 40 of them. Spaces, dashes, dots and brackets are removed. iOS
Studio dials only when you press a Call button or Enter: not from a link, not from the clipboard, not for an agent. A
caller who hid their number is listed as Hidden number and can't be called back. While a call rings or is being dialled,
or while two are going on, the Call buttons are off. With two iPhones connected, the line under the title says which one
calls.

The Calls page doesn't need the iPhone to be set up on the iPhone page; Bluetooth is enough.

### Where the sound is

Sound of a call in Settings › Phone calls: This computer uses its microphone and speakers. iPhone keeps the sound on the
phone, and you still answer and end calls here. With a Bluetooth headset connected to this computer the sound goes to the
headset, and the Audio button on the iPhone's call screen can move it back to the phone.

### If the other side doesn't hear you

First check that this computer's microphone isn't muted and works in other apps. If it does, this is the known problem from
the top of this page. It was seen with one iPhone 17 Pro and one laptop, and its cause is being worked on. Until it is
fixed, talk on the iPhone:

- During a call: press the Audio button on the iPhone's call screen and choose iPhone.
- For every call: choose iPhone under Sound of a call in Settings › Phone calls.

You can still answer, end and start calls here.

### Notifications

Three things come as a desktop notification, because there is no popup to say them. None of them has a name or a number
in it.

- Incoming call, or Call on your iPhone: the popup couldn't be shown. Use the iPhone for this call.
- Your microphone is still muted: the background service stopped during a call that you had muted here. The call goes
  on. To be heard, move its sound to the iPhone, or unmute when the popup shows the call again.
- Phone calls stopped working: the background service kept failing and was stopped. Open Settings › Phone calls. It
  shows what is missing, or Start it again. A call that you muted here stays muted: to be heard, move its sound to the
  iPhone.

## What is sent where

| What | Where it goes |
|---|---|
| The caller's number, and the name if the network sends one | iPhone → Bluetooth → this computer's memory, until the call ends |
| Your voice and the caller's | Between the iPhone and this computer over Bluetooth, while the sound is on this computer |
| The number you dial | This computer → Bluetooth → iPhone |
| With the second switch on: names, numbers and photos of your contacts, and the recent calls | iPhone → Bluetooth → this computer's memory, until you turn it off or the service ends |
| The pictures the Calls page shows | Files in a folder that is in memory and only yours, until you leave the page |
| The switches, the choice of sound and the popup's place on each monitor | Files in your home folder |
| The [notifications](#notifications) about a popup that can't be shown, a microphone that is still muted and a service that stopped | This computer's notification service. They say what to do, with no name and no number in them |

Nothing goes to the internet from iOS Studio, and nothing about a call is stored or logged: no number, name, time or
sound. Your contacts and recent calls are read only with the second switch on. If the app's window crashes, the
core dump that systemd keeps of it can hold the contacts and recent calls that the Calls page had loaded. The part of
Bluetooth that reads the contacts (`obexd`) is told not to leave a core dump from then on, until you log out.

## Limits

- The iPhone has to be in Bluetooth range, and Bluetooth has to be on at both ends.
- While it's connected, the iPhone may play its other sound here too, such as music. Pick another output on the iPhone in
  Control Center, or disconnect it in Omarchy's Bluetooth panel.
- With contacts off, names show only if the network sends them.
- Recent calls are about the last 100 of each kind, as the iPhone shares them. FaceTime and other apps' calls may be
  missing. At most 10,000 contacts are read, and 5 numbers each are shown.
- Messages can't be read or sent.
- FaceTime calls and calls in other apps, such as WhatsApp, may not come through.
- Turning the switch off stops the popup and the background service. The iPhone stays paired, so a call's sound may
  still come to this computer until you disconnect it in the Bluetooth panel.
- Emergency calls: use the iPhone.

## How it works

PipeWire's Bluetooth support (run by WirePlumber) speaks the hands-free protocol to the iPhone and offers its calls to
programs on the session bus. A small background service, the systemd user unit `ios-studio-calls.service`, listens
there. It waits for events, so it does nothing between calls, and it sends the popup and the window a new state only when
something changed. When a call appears it starts the popup, a separate process that ends with the call. The popup and the
window talk to the service over a socket only you can open: [calls-protocol.md](../calls-protocol.md). Without a graphics
card the caller's photo is painted by `CallPaintedPhoto.qml`.

systemd starts the service again when it fails. After five failures in five minutes, or when a part of the system that
it needs is missing, systemd gives up and runs a second unit once, `ios-studio-calls-failed.service`. That one only shows
the notification Phone calls stopped working. Both units are there only while phone calls are on.

The window connects to that socket only while the switch is on and Settings or the Calls page is on screen. When the Calls
page opens it tries the socket at once, before it knows about the switch, so the lists don't wait for that check.
The lists stay in the service: the page asks for 50 rows at a time around what you see, and forgets them when you leave.

There is no agent (MCP) tool for calls, on purpose: see [SECURITY.md](../../SECURITY.md#phone-calls). `ios_open_app`
refuses the Calls page too.

## Code and tests

- `helper/iosstudio/calls/` (the listener; `helper/iosstudio/calls/gave_up.py` is the second unit's notification)
- `helper/iosstudio/features/calls/` (the helper group `calls`: `status`, `enable`, `restart`, `disable`, `contacts`,
  `refresh`; what is missing, and the two [systemd units](../calls-protocol.md#the-units))
- `calls.qml`, `components/calls/` (the popup), `services/CallService.qml` and `lib/Calls.js` (the socket's client)
- `pages/CallsPage.qml`, `components/callspage/`, `components/people/` (lists of people, which know nothing about calls),
  `services/PhoneBook.qml`, `services/PagedList.qml` and `lib/PhoneBook.js` (the Calls page)
- `components/settings/CallsSection.qml`, `services/CallSetupService.qml` and `lib/CallSetup.js` (the switches and the
  guided setup)

Tests:

- `tests/helper/test_calls_*.py`: the listener's parts in process (contacts and recent calls, the phone book's reads and
  their limits, mute, the popup's watchdog, pictures, the notifications' texts; where the socket is, what is deleted
  after a crash, that a state line goes out only when something changed, and that a stop closes every connection)
- `tests/cli/test_calls_*.py`: the helper's `calls` commands and the real listener as a process, against a fake PipeWire,
  BlueZ and obexd on a private D-Bus; how the listener starts, restarts and stops; the units' limits, PATH and
  environment under the real systemd; no core dump of a listener that no unit started, nor of its popup; how long the
  commands wait for a systemd or a Bluetooth that hangs, and what they load
- `tests/cli/test_install_sh_uninstall_calls.py`: uninstalling turns phone calls off before anything is removed, and
  stops with a reason when it can't
- The logic without a window, `tests/qml/tst_calls_*.qml`: `tests/qml/tst_calls_app.qml` and
  `tests/qml/tst_calls_setup_steps.qml` (the steps of the setup, and the check of a number),
  `tests/qml/tst_calls_setup_errors.qml` (where an error is shown, with which button, and when it is over),
  `tests/qml/tst_calls_model.qml` (what the listener sends, and how a call reads on screen) and
  `tests/qml/tst_calls_place.qml` (where the popup is); `tests/qml/tst_calls_row_dials.qml` (which numbers a row dials,
  and which go into the field first); `tests/qml/tst_phone_book.qml` (the lists, the search and the pictures) and
  `tests/qml/tst_phone_book_photos.qml` (a picture on screen stays, whatever else is asked for)
- With real clicks and keys, `tests/qml/ui/tst_calls_*.qml`: `tests/qml/ui/tst_calls_setup.qml` (the setup from nothing
  to the first call, in and out of order), `tests/qml/ui/tst_calls_guide.qml` (the steps' buttons, also in a narrow
  window), `tests/qml/ui/tst_calls_page.qml` (the list or the call changes at every step of a click),
  `tests/qml/ui/tst_calls_page_states.qml` (nothing known yet, an error, an empty list, a slow one),
  `tests/qml/ui/tst_calls_first_open.qml` (the page is there as soon as the listener has answered),
  `tests/qml/ui/tst_calls_row_number.qml` (a row shows the number it calls, and Check first),
  `tests/qml/ui/tst_calls_page_narrow.qml` (the calls beside the title in a narrow window),
  `tests/qml/ui/tst_calls_settings.qml` (Settings › Phone calls and the links to it),
  `tests/qml/ui/tst_calls_failures.qml` (a switch or a step's button that fails says so beside it),
  `tests/qml/ui/tst_calls_setup_actions.qml` (what each button of a step or an error does),
  `tests/qml/ui/tst_calls_uninstall.qml` (Settings › Uninstall turns calls off first),
  `tests/qml/ui/tst_calls_hidden_caller.qml` (one wording for a hidden number), `tests/qml/ui/tst_calls_popup.qml`
  and `tests/qml/ui/tst_calls_popup_look.qml` (the popup's clicks; its texts, layout in every corner and scale, keys,
  tips and photos), `tests/qml/ui/tst_calls_service.qml`, `tests/qml/ui/tst_calls_state.qml`,
  `tests/qml/ui/tst_calls_pulse.qml`; the lists' own parts in `tests/qml/ui/tst_people_list_length.qml`,
  `tests/qml/ui/tst_people_list_photos.qml` and `tests/qml/ui/tst_person_circle.qml`
- `tests/qml/test_calls_fix_actions.py`: every button the helper names in an error or a missing part is one the app
  does something for
- `tests/qml/test_calls_popup_window.py`: the popup's real window with a stand-in listener, on a compositor without a
  screen: shown, answered, dragged, its saved place (needs `sway`, `grim` and `qs`; runs in CI)
- `tests/qml/test_calls_popup_start.py`: which files the popup reads before a ringing call shows, and that its files import
  only small folders (the last test needs the same three programs)
- `tests/e2e/test_calls_popup.py`: the real popup under the real listener, on a compositor without a screen (needs `sway`
  and `grim`)
- `tests/mcp/test_mcp_no_calls.py`: no agent tool, link or IPC call reaches calls, contacts or the Calls page
- `tests/helper/test_docs_calls*.py`: the docs name the pages, keys, packages, messages, files and protocol fields that
  exist (`tests/helper/test_docs_calls_protocol.py` holds [calls-protocol.md](../calls-protocol.md) to the code)

If something doesn't work, see [Troubleshooting](../troubleshooting.md#phone-calls).
