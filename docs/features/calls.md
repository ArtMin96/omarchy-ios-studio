# Phone calls

When your iPhone rings, a small popup on this computer lets you answer or decline, talk, and end the call. It works
while iOS Studio is closed. The Calls page calls people from this computer: your recent calls, your contacts, or a number.

![The popup for a ringing iPhone: photo, name and number, Decline and Answer](../screenshots/calls-popup-ringing.png)

It is off until you turn it on. It uses Bluetooth, the way a car or a headset does: this computer is the hands-free
unit, the iPhone makes the call. No Apple ID, cable, Developer Mode or developer image is involved.

**Known problem: the other side may not hear you.** In our tests with one iPhone and one laptop (Intel Bluetooth,
8087:0a2b), the caller was heard on the computer, but the other side didn't hear the laptop's microphone. We don't know
the cause yet, or whether other computers have it. If it happens to you,
[move the sound to the iPhone](#if-the-other-side-doesnt-hear-you).

## Set it up

Open Calls in the sidebar. It shows one step at a time and goes on by itself when a step is done.

1. **Turn on.** Press Turn on phone calls.
2. **Connect iPhone.** On the iPhone, open Settings › Bluetooth and stay there: it can only be found while that screen is
   open. Press Open Bluetooth, pick your iPhone in Omarchy's Bluetooth panel (also on Super + Ctrl + B) and confirm the
   code on both. You do this once. It is separate from the pairing on the iPhone page, which is for installing apps.
3. **Contacts.** Press Show contacts to see your contacts and recent calls, and the names of callers. If the package
   `bluez-obex` is missing, the same button installs it and you're asked for your password once. Then, on the iPhone, go to
   Settings › Bluetooth, tap ⓘ next to this computer's name and turn on Sync Contacts.

![Calls, step 3: where Sync Contacts is on the iPhone](../screenshots/calls-setup.png)

The third step can wait: press Not now. You can still type a number to call it, and answer calls. Set up on the Calls page
brings the step back.

If the Sync Contacts switch isn't there, leave that page on the iPhone and open it again: it can take a few minutes to
appear. Two other projects saw some iPhones offer it only to cars. An iPhone without any contacts and calls looks the same
to iOS Studio as one that doesn't share them, so the step stays there; use Not now.

When something is missing later, such as Bluetooth being off, the page shows that step again. Settings › Phone calls has the
same steps, and the switches to turn calls or contacts off.

![Settings › Phone calls](../screenshots/settings-calls.png)

Calls need PipeWire 1.4 or newer. With an older one, step 1 says so and opens Omarchy's update menu.

### Reconnecting

The iPhone should reconnect by itself when it comes back in range. If it doesn't, press Connect on the Calls page, or tap
this computer's name in the iPhone's Bluetooth settings.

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
start again during the call. A call muted in a volume mixer shows as muted here too. Your computer remembers the mixer's mute
for the next call; Unmute here ends it.

![The open card: number, time, Keypad and where the sound is](../screenshots/calls-popup-card.png)

When a second call comes in, the card opens by itself. Hold and answer puts the first call on hold.

![A second call ringing, with the first one below it](../screenshots/calls-popup-two.png)

Drag the popup by any part that isn't a button to move it. It stays there for the next calls too, on each monitor
separately. A double click puts it back in the top right corner.

### The Calls page

![Calls › Recents](../screenshots/calls.png)

Recents shows who called and whom you called, with missed calls in red and repeated calls in one row. Contacts lists the
people on your iPhone. Point at a row, or select it, to see its Call button.

![Calls › Contacts, with the numbers of one person](../screenshots/calls-contacts.png)

On the Calls page (key 5) the field is ready to type in. `↑` and `↓` select a row, Enter calls it, Esc clears the field,
`←` and `→` switch between Recents and Contacts when the field isn't focused. A click on a row only selects it. Someone
with several numbers gets a short list to choose from. The button beside the field opens a keypad; hold 0 for +.

A number can have digits, `+`, `*` and `#`, at most 40 of them. Spaces, dashes, dots and brackets are removed. iOS
Studio dials only when you press a Call button or Enter: not from a link, not from the clipboard, not for an agent. A
caller who hid their number can't be called back. While a call rings or is being dialled, or while two are going on, the
Call buttons are off. With two iPhones connected, the line under the title says which one
calls.

The Calls page doesn't need the iPhone to be set up on the iPhone page; Bluetooth is enough.

### Where the sound is

Sound of a call in Settings › Phone calls: This computer uses its microphone and speakers. iPhone keeps the sound on the
phone, and you still answer and end calls here. With a Bluetooth headset connected to this computer the sound goes to the
headset, and the audio button on the iPhone's call screen can move it back to the phone.

### If the other side doesn't hear you

First check that this computer's microphone isn't muted and works in other apps. If it does, this is the known problem from
the top of this page. Until its cause is found, talk on the iPhone:

- During a call: press the audio button on the iPhone's call screen and choose iPhone.
- For every call: choose iPhone under Sound of a call in Settings › Phone calls.

You can still answer, end and start calls here.

## What is sent where

| What | Where it goes |
|---|---|
| The caller's number, and the name if the network sends one | iPhone → Bluetooth → this computer's memory, until the call ends |
| Your voice and the caller's | Between the iPhone and this computer over Bluetooth, while the sound is on this computer |
| The number you dial | This computer → Bluetooth → iPhone |
| With the second switch on: names, numbers and photos of your contacts, and the recent calls | iPhone → Bluetooth → this computer's memory, until you turn it off or the service ends |
| The pictures the Calls page shows | Files in a folder that is in memory and only yours, until you leave the page |
| The switches, the choice of sound and the popup's place on each monitor | Files in your home folder |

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
there. It waits for events, so it does nothing between calls. When a call appears it starts the popup, a separate
process that ends with the call. The popup and the window talk to the service over a socket only you can open:
[calls-protocol.md](../calls-protocol.md).

The window connects to that socket only while the switch is on and Settings or the Calls page is on screen.
The lists stay in the service: the page asks for 50 rows at a time around what you see, and forgets them when you leave.

There is no agent (MCP) tool for calls, on purpose: see [SECURITY.md](../../SECURITY.md#phone-calls).

## Code and tests

- `helper/iosstudio/calls/` (the listener) and the helper group `calls` (`status`, `enable`, `disable`, `contacts`)
- `calls.qml`, `components/calls/` (the popup), `services/CallService.qml` and `lib/Calls.js` (the socket's client)
- `pages/CallsPage.qml`, `components/callspage/`, `components/people/` (lists of people, which know nothing about calls),
  `services/PhoneBook.qml`, `services/PagedList.qml` and `lib/PhoneBook.js` (the Calls page)
- `components/settings/CallsSection.qml`, `services/CallSetupService.qml` and `lib/CallSetup.js` (the switches and the
  guided setup)
- Tests: `tests/qml/tst_calls_app.qml` (the steps, and the check of a number), `tests/qml/tst_phone_book.qml` (the
  lists, the search and the pictures), and with real clicks and keys `tests/qml/ui/tst_calls_setup.qml`
  (the setup from nothing to the first call, in and out of order), `tst_calls_page.qml` and
  `tst_calls_popup.qml` (the list or the call changes at every step of a click), `tst_calls_service.qml`,
  `tst_calls_state.qml`, `tst_calls_pulse.qml`, `tests/e2e/test_calls_popup.py` (the real popup under the real
  service, on a compositor without a screen; needs `sway` and `grim`)

If something doesn't work, see [Troubleshooting](../troubleshooting.md#phone-calls).
