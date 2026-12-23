# Phone calls: the listener's protocol

iPhone calls on this computer, over Bluetooth hands-free (HFP): the computer is the hands-free unit, the iPhone the
audio gateway. PipeWire's `org.pipewire.Telephony` service (session bus, PipeWire 1.4 or later) has the calls, and
WirePlumber carries the sound. Nothing here goes through the device daemon or pymobiledevice3.

```
iPhone ── Bluetooth HFP ── WirePlumber (org.pipewire.Telephony) ── D-Bus ── listener ── calls.sock ─┬─ popup (calls.qml)
                                                                            (systemd user unit)      └─ app (CallService)
```

- **Listener**: `helper/run.py iosstudio.calls.listener`, the system Python with PyGObject. One per user, unit
  `ios-studio-calls.service` ([The units](#the-units)), only while the user has turned the feature on. Event driven: it
  sleeps until D-Bus or a client wakes it, and polls nothing. While no call is there, the only timers are ones that end
  by themselves: the 5 s before it connects an iPhone for calls and that attempt (`connecting`), the list of phones
  asked for again (`service`), a planned or running read of the contacts, and `contacts-watch`. It starts the popup when
  a call appears and keeps no history. No number, name or raw error text is in its log (the journal). After an update it
  starts again with the new code, or with a new unit file (exit 76), between calls: one that started a moment ago first
  waits until PipeWire has said which calls there are. New code that finds itself under an older unit writes the new one
  first: the old one can forbid what the code needs.
- **What outlives the listener in a call**: the call itself, a mute (see `mute`) and `since`. For the last one there is
  `call-times.json` (0600) in the socket's folder while a call is active: PipeWire's name on the bus, its path and the
  start time of each call, no number or name. It counts only for the same PipeWire, and goes with the last call.
- **Popup**: `qs -n -p <repo>/calls.qml`, a layer-shell surface in its own process. It runs only during a call.
  - It quits by itself after the last call. 10 s after it, the listener ends it.
  - When the user closes it, it sends `hide` with the calls it shows, then quits. Those stay hidden until they end: only
    another call brings it back. A call that comes before the process has ended wasn't named, so the listener starts a new
    popup. The exit code alone couldn't tell the two apart.
  - An exit that leaves a call without a popup, whatever its code, is a crash: started again at most twice until all
    calls are over, then one desktop notification says that there is a call and to use the iPhone; it names nobody
    ("Incoming call" / "Answer it on your iPhone.", or "Call on your iPhone" / "Use your iPhone to end it."). The
    notification service is another program, so no name and no number goes there. It is sent over D-Bus and marked
    `transient`, which keeps it out of the notification history.
  - A popup that hangs counts as a crash too: see [`ping`](#ping-listener--popup).
  - Its environment has `IOSSTUDIO_RUNTIME_DIR` (the folder that holds the folder of the listener that started it: the
    popup finds the socket by the same rule, see [Socket](#socket)),
    `QS_DISABLE_CRASH_HANDLER=1` (Quickshell would otherwise start the config again by itself, unseen by the listener,
    next to a crash report window), `QS_DISABLE_FILE_WATCHER=1` and `QS_NO_RELOAD_POPUP=1`.
  - It ends with the listener, also when the listener crashes (`setpriv --pdeathsig`, and the unit's control group).
- The listener never answers, declines or dials by itself, and there is no MCP tool for calls.

## Socket

`calls.sock` in a folder of the listener's own, in the runtime folder:

| | Folder |
|---|---|
| a demo (`IOSSTUDIO_DEMO` or `IOSSTUDIO_DEMO_CALLS` is set) | `$XDG_RUNTIME_DIR/ios-studio-demo/`, so it never meets the real listener |
| else | `$XDG_RUNTIME_DIR/ios-studio/` |

`IOSSTUDIO_RUNTIME_DIR`, when it is set, stands in for `$XDG_RUNTIME_DIR` in both rows, as it does for the device
daemon: the socket is `<that folder>/ios-studio/calls.sock`. The listener closes its own folder to everybody else
(0700) and deletes in it what a crash left behind (`call-photos/`, `phonebook-…/`, `call-times.json`). It never does
either to the folder that a variable names, which can hold other things.

Without `XDG_RUNTIME_DIR` the helper and the listener take `/run/user/<uid>`; the app and the popup
(`services/CallSocket.qml`) then have no socket at all, which no window can meet: a Wayland client always has that
variable (`tests/helper/test_calls_socket_path.py` has every case). A folder whose name is too long for a socket in
it (107 bytes with `/ios-studio/calls.sock`) ends the listener for good: see [The units](#the-units).

Folder 0700, socket 0600, and the peer's uid (SO_PEERCRED) must be the listener's. One listener per folder
(`calls.lock`). JSON lines, at most 16 KB each way per line; at most 8 clients, each with at most 16 commands waiting for
an answer. A client that sends a longer or malformed line, or doesn't read, is disconnected. Two more clients than 8 get
in for one command, sent within a second, and are disconnected after its answer: so iOS Studio's helper always gets through.

### State (listener → client)

Sent on connect and after every change. Always the whole state: the newest line wins. No line is sent for an event
that changed nothing in it, so two lines in a row always differ in more than `seq`.

```json
{"event": "state", "seq": 12, "service": "ready", "sound": "computer", "muted": false,
 "computer": "omarchy", "iphone": "ready", "iphoneName": "Alex's iPhone", "connecting": false, "contacts": "ready", "book": 7,
 "phones": [{"id": "ag482113", "name": "Alex's iPhone", "audio": false, "switching": false}],
 "calls": [{"id": "ag482113/call730518", "phone": "ag482113", "state": "incoming", "number": "+14155550118", "withheld": false,
            "name": "Anna Petrosyan", "photo": "/run/user/1000/ios-studio/call-photos/3f9c….jpg", "since": null}]}
```

| Field | Values |
|---|---|
| `event`, `seq` | `state`, and a number that goes up by one with every state that is sent. It names the same state for every client: one that connects gets the newest number, not one of its own. It starts from the beginning again with a new listener, so it only orders the lines of one connection |
| `service` | `ready`, `no-telephony` (PipeWire's service isn't there, or hasn't said yet which phones it has: when that question fails it is asked again after 1, 5 and 25 s, then not until the sound service starts again), `no-bluetooth` (no adapter, or it is off) |
| `sound` | `computer`, or `iphone` (the call's sound stays on the iPhone) |
| `muted` | the microphone of the call is muted, as PipeWire reports it: by `mute`, or in a volume mixer. WirePlumber puts a mixer's mute on the stream of that iPhone's next call too. Nobody muted that call, so the listener takes it off the first stream of a call that began while it ran: once, and `muted` stays `false` meanwhile (`true` if PipeWire refuses). A mixer's mute that comes later in the call is the user's and stays, also over the new stream at the answer. So does one that the listener finds when it starts in the middle of a call, or when an iPhone connects in one: nobody knows who set it |
| `computer` | this computer's name in the iPhone's Bluetooth settings (BlueZ's `Alias` of the adapter that is on), or empty. Cleaned like the other texts below |
| `iphone` | how far the connection is: `none` (no paired iPhone), `paired` (paired, not connected), `connected` (connected, but not for calls yet), `ready` (in `phones`). The furthest one with several iPhones. From BlueZ's signals, so each step shows at once. A phone that stays `connected` for 5 s is connected for calls by the listener, once per connection (and once more when the computer's sound service was restarted), never one that is only `paired` |
| `iphoneName` | the name of the iPhone that `iphone` is about, cleaned like the other names; empty with `none` |
| `connecting` | the listener is connecting that iPhone for calls, or will in a moment: true during the 5 s after it got `connected` and while an attempt runs, the listener's own or one that `connect` started. An attempt runs until the iPhone is `ready` (BlueZ says yes a moment before PipeWire shows the phone), BlueZ says no, or 30 s are over. False at all other times, so `connected` with `connecting` false means: it was tried and failed, or the iPhone left hands-free again. Offer `connect` and the reason then, without waiting. Always false with `none` and `ready` |
| `contacts` | `off`, `loading`, `ready`, `not-allowed` (the iPhone refuses, or reports 0 contacts and 0 calls), `unavailable` (no obexd, no phonebook service on the phone, or it failed). iOS reports 0 of everything while Sync Contacts is off, but so would an iPhone that really has neither. So `not-allowed` is what is probably wrong, not a fact, and the text for it has to be right for both |
| `book` | goes up when the [lists for the Calls page](#lists-for-the-calls-page) changed |
| `phones`, `calls` | the iPhones that are connected for calls, and their calls, oldest first. Both empty most of the time |
| `phones[].id`, `calls[].id` | opaque. Never used again for another connection or call, also not after the listener restarted. A call keeps its id when its number or name arrives late |
| `phones[].name` | the iPhone's Bluetooth name, or empty. Cleaned like the other texts below |
| `phones[].audio` | a call's sound is on this computer right now |
| `phones[].switching` | the sound is on its way: the iPhone opens the link, or closed it a moment ago to open it again, as it does when a call is answered (a gap of about 0.3 s). Never together with `audio`, and over after 1.5 s without news. With both false the call is heard on the iPhone |
| `calls[].phone` | the `id` of the iPhone the call is on, one of `phones`. `swap`, `tones` and `dial` take it |
| `calls[].state` | `incoming`, `waiting` (a second call), `dialing`, `alerting`, `active`, `held` |
| `number`, `name` | `name` is the contact's, else the network's, else empty. Untrusted text: control, bidi and other invisible characters removed, at most 6 accents on a letter and 80 characters. A name with nothing to see in it is empty |
| `photo` | path of the contact's picture, or empty. A checked JPEG or PNG in the socket's folder; gone after the call |
| `withheld` | the caller hides the number (`number` is then empty). PipeWire 1.6 never reports it: a hidden number looks like one that hasn't arrived yet, so an empty `number` with `withheld` false is "Unknown caller", not "Hidden" |
| `since` | Unix time the call became active, or null: not answered yet, or already active when the first listener saw it |

A call that ended is not in the list any more. The number often arrives a moment after the call. At most 4 iPhones and 12
calls are listed.

### Ping (listener → popup)

`{"event": "ping"}` goes to the popup that the listener started (known by its pid), and to nobody else, only while a call is
there: when it connects, at once with a new call, and 2 s after each answer. The popup answers
`{"id": 1, "cmd": "alive", "seq": 12}` once it shows the state with that `seq`, from its event loop, not from the code that
reads the socket: a loop that hangs doesn't answer. One answer for several pings is fine.

An answer counts when its `seq` is at least the one of the state before the ping. Without one for 4 s, or for 10 s after its
start, the popup is killed and another one started, as after a crash. A popup whose connection ended has the same 4 s
to connect again and answer. Measured with the real popup (8 cores), an answer
took 1 ms, and at most 0.2 s with 24 busy loops beside it and a quarter of its memory swapped out; the first one came after 0.5 s, at most
3 s. The clock behind these limits stands still while the computer sleeps. After a minute of answers earlier crashes
don't count any more. The listener that pings and the popup are always of the same version: the popup ends with its
listener, and the listener renews itself only between calls. (A popup of an updated folder can meet an older listener,
which then doesn't ping.)

### Commands (client → listener)

`{"id": 1, "cmd": "answer", "call": "ag482113/call730518"}` → `{"id": 1, "ok": true}` or
`{"id": 1, "ok": false, "error": {"code": "call-gone", "message": "The call has already ended."}}`

`id` is an integer (64 bits) or a string of at most 64 characters. Anything else is answered with `"id": null` and
`bad-args`, and the command isn't carried out.

| `cmd` | Arguments | Does |
|---|---|---|
| `answer` | `call` | Answers an `incoming` call. A `waiting` one: puts the active call on hold and answers |
| `hangup` | `call` | Declines or ends that call |
| `swap` | `phone` | Swaps the active and the held call, or resumes a held one. A single active call can't be put on hold: PipeWire has no command for it |
| `tones` | `phone`, `tones` | Keypad tones: 1 to 32 of `0-9*#`, sent one after the other. The answer comes after the last |
| `mute` | `on` | Mutes the microphone for the calls only, not for other apps. `mute-failed` while no call's sound is on this computer or on its way here (`phones[].switching`). In that gap it is answered when the new stream is muted, or fails after 2 s. `muted` stays true over the gap; the new stream is open for the moment until PipeWire has muted it. Follows the call when its sound comes back here; ends with the last call. Off also ends a mute of a volume mixer |
| `sound` | `where` | `computer` or `iphone`; remembered. `computer` also fetches the sound of a running call. `iphone` counts from the next time the iPhone starts a call's sound, normally the next call: sound that is already here stays (the iPhone's own audio menu moves it) |
| `dial` | `phone`, `number` | `[0-9+*#]{1,40}` after removing spaces, dashes, dots and brackets |
| `book-switch` | `on` | Contact names, photos and the lists on or off; remembered. On again while it is on tries again now, after `not-allowed` or `unavailable`. Off is answered when it is done: a read that was going on has ended, the files are deleted and a state line without the names is out |
| `connect` | | Connects a paired iPhone for calls (`iphone` is `paired` or `connected`); with several the one that was connected last, or the first while that isn't known. OK at once when one is `ready`. Answers when it is connected or can't be: `no-phone` without a paired one, `failed` when it is out of range or refuses, or when Bluetooth or the sound service went away meanwhile, `timeout` after 30 s. There is one attempt per iPhone at a time: a `connect` during the listener's own attempt, or a second client's, waits for that attempt and gets its answer. While something else connects the iPhone (PipeWire, a Bluetooth panel) BlueZ refuses a second request and doesn't say how the first one ends, so it is asked again every second, inside the same 30 s. `connecting` is true all the while |
| `contacts-watch` | `on` | The client shows the Sync Contacts step. While one does and `contacts` is `not-allowed`, the iPhone is asked every 5 s how much it shares, one question at a time and none during a call; `contacts` turns to `loading` and `ready` by itself. The answer to `on` true has `"seconds": 600`: for so long the listener goes on asking for this client, so that one that forgot can't keep it going. When they are over, nothing is asked until the client sends `on` true again. It also ends with `on` false and with the client's connection; a question that was planned for later isn't asked then. At no other time is anything asked repeatedly |
| `hide` | `calls` (at most 12 ids) | The user closed the popup while it showed these calls: they don't bring it back, until they end. Ids of calls that are over or unknown are ignored |
| `alive` | `seq` | The popup's answer to a [ping](#ping-listener--popup): the `seq` of the state it shows. It counts only from the popup that the listener started; from anybody else it is answered and changes nothing |

The commands for contacts and recent calls are [below](#lists-for-the-calls-page). A command that isn't in these two
tables is answered with `bad-args`.

A muted microphone never opens by itself while a call is there. The one exception is a mixer's mute of an earlier call
(see `muted`). When the listener stops or crashes in a call, the mute stays,
and the listener that starts next takes it over and shows it. When none starts again (calls were turned off, iOS Studio was
removed, or it crashed too often) the user is heard again by moving the call's sound to the iPhone; the next call isn't
muted. A listener that is told to stop in a call with a muted microphone says so with a desktop notification ("Your
microphone is still muted"). Being heard without knowing it would be worse.

A command names its call, and the listener refuses it (`call-gone`, `call-changed`) when that call isn't in a state the
command is for. So a click can't reach another call that took its place. Repeated clicks are sent to the iPhone once.

Bluetooth's commands act on "the held call" or "the other call", not on a call by name. `call-changed` also refuses what
would make the iPhone answer or decline another call than the one named:

- `swap` while a call rings or waits; `hangup` of the active or the held call while there is a held one and a third waits;
  `hangup` of an `incoming` call while another is on hold
- `dial` while a call rings, while another one is being dialled, or with an active and a held call

A `dial` is pending from the moment it is sent until its call shows up, the iPhone refuses it, or the iPhone goes. While it
is, the same number again shares its answer (a double click) and any other number is `call-changed`. An iPhone that took the
number and then shows no call is waited for 10 s.

### Errors

`error` is `{code, message}`. `message` is a plain sentence for the user, written by the listener: it never quotes the
iPhone, PipeWire or BlueZ, and has no number and no name in it. There is no `fix`: the client that shows it knows where
it is.

| Code | When |
|---|---|
| `bad-args` | the command, its `id` or an argument is missing or not what the table says; also a number that the iPhone can't take |
| `call-gone` | the call has ended; `mute` on without any call |
| `call-changed` | the call isn't in a state the command is for, or the command would reach another call (above) |
| `no-phone` | that iPhone isn't connected for calls any more; for `connect`: no iPhone is paired |
| `not-ready` | no contacts or recent calls to list ([below](#lists-for-the-calls-page)) |
| `mute-failed` | the call's sound isn't on this computer, or PipeWire didn't take the mute or the unmute |
| `timeout` | the iPhone didn't answer in 10 s; for `connect`: in 30 s |
| `failed` | everything else: the iPhone refused, Bluetooth is off, the sound service isn't running or didn't take a change, or something unexpected went wrong in the listener |

## Contact names and photos

Off until the user turns it on. Hands-free calls carry no picture and often no name, so the listener reads the iPhone's
phonebook over Bluetooth (PBAP) through BlueZ's `obexd` (package `bluez-obex`), which the iPhone allows with Sync
Contacts in its Bluetooth settings.

- Every list is asked for its size first (`GetSize`), and one with 0 entries isn't read. With Sync Contacts off iOS opens
  the session and says 0 for every list, contacts included; with it on, the owner's own card counts too. 0 everywhere is
  `not-allowed` (see [State](#state-listener--client) for what else it can mean).
- Read 3 s after the iPhone connects, unless that was done in the last 10 minutes, and again after a call when the last
  read is over 12 h old. Never while a call is there: a call ends a read at once, and nothing of it waits for `obexd`.
  One read at a time. `Offset=1` leaves out the owner's card. Only names, numbers and photos are kept.
- A read that failed is tried again after 30 s, 2 minutes and 10 minutes, then with the next connection or call. A
  phonebook that took over 30 s to go through isn't (it would take as long again): only with the next connection or
  call, or when the switch is turned on again. An iPhone
  that says no is asked again with the next connection, 5 s after a call, with `book-refresh` and `book-switch`, and every
  5 s under `contacts-watch`. `contacts` stays `not-allowed` until there are entries. Shortly
  after another session its no is taken for "too soon" first.
- Every session goes over RFCOMM: the listener asks the phone for the channel of its phonebook service (SDP, `sdp.py`) and
  names it in `CreateSession`. There is no way back to L2CAP, see [obexd's crash](#obexds-crash). A phone that offers no
  channel gives `unavailable`; none is known, as Bluetooth's phonebook profile asks for one.
- Every step has a limit (the channel 10 s, a session 45 s, a transfer without progress 30 s, a read 5 minutes). Each read has a D-Bus
  connection of its own: `obexd` ends the session when that closes, also when the listener crashes.
- Kept in the listener's memory only. obexd needs a file: it is in the socket's folder (memory-backed, 0600), and its name
  is deleted as soon as obexd has it open, long before the iPhone's data is in it. Turning it off, or the listener ending,
  forgets everything; so does an iPhone that no longer allows it. `contacts` is `ready` while no iPhone is connected.
  For a transfer that didn't finish (a call came, a limit was reached) obexd wants to delete the file by its name, and
  writes `remove(…/phonebook-…/pb.vcf): No such file or directory` to the journal. That line is expected: the name has
  to be gone before the data comes, and obexd has no other way to be told.
- Bounds: 32 MB per read, 10,000 contacts, 64 numbers each and 40,000 together, 256 KB per photo, 16 MB of photos. What is
  over is left out. A read that reaches 32 MB, or 2 MB in one list of calls, ends its session at once, so obexd stops
  writing; what came until then counts, and the lists behind it aren't read. The contacts of 4 iPhones are kept. Of an
  iPhone that isn't connected anything at all is remembered (also when it was last asked) only while it is among the last
  4 that left.
- A photo is a JPEG (baseline or progressive, 8 bit, grey or colour) or a PNG of at most 1024 pixels a side. A file of a few KB can cost a decoder
  seconds, so what the work depends on is limited too: 20 scans, 1000 segments or chunks, and a PNG that unpacks to no
  more than its pixels need. That is checked by unpacking, as far as the PNG's header says and no further, and it is the
  one check that costs the listener more than the size of the file (2 ms for each MB of rows; 8 KB can stand for 8 MB). So
  the PNGs of one phonebook have 256 MB of rows together, half a second: one that doesn't fit any more is left out by what
  its header says, and its contact keeps name and numbers. An iPhone sends JPEGs, which this doesn't touch.
  Only what draws the picture is kept; Exif, colour profiles, texts and thumbnails are cut out.
  Among 1,200 pictures made to be slow, the slowest that is accepted took Qt 72 ms to decode (developer's desktop, Qt 6.12).
- The photo of a running call is written to `call-photos/` (0700) under a random name, and deleted with the call.
- A number matches a contact when both are the same number, with or without the country code. When two different
  contacts match, neither is shown. A lookup goes to the numbers with the same last seven digits (a dictionary, built
  when the phonebook is read), so it costs the same with 100 contacts and with 10,000.
- The full-screen call background (Contact Poster) isn't available to other devices.

Where this comes from: BlueZ 5.88's source for what `obexd` does, and two projects that recorded what iPhones do (nothing
was copied from them), [BlueFerry](https://github.com/bjarnetv/BlueFerry) and [blue](https://github.com/gutbash/blue): vCard
3.0 without a `Fields` filter brings photos, and a session right after another one can be refused. Both saw iOS 26 show
Sync Contacts only for a computer that looks like a car's hands-free, sometimes minutes after it connected. iOS Studio
doesn't change how the computer looks, so on some iPhones the switch may be missing. The one iPhone tried so far (December
2026) offered it to a laptop as it is, and gave its contacts, their photos and 281 recent calls in under 3 s (over L2CAP).

### obexd's crash

`obexd` 5.88 can crash whenever a session over L2CAP ends, whatever was done in it; with an iPhone about every second
one did. `read_packet()` (BlueZ, `gobex/gobex.c`, line 1312) builds an error text from `read_err->message`, but at the end of
the connection GLib gives no error, so that is a null pointer. It gets there when the phone closes the connection right
behind its answer to the goodbye: the kernel then reports the end instead of the answer. Only BlueZ can fix that line, and
its current code still has it. Over RFCOMM `obexd` uses `read_stream()`, which doesn't look at an error: ten of ten
sessions with an iPhone ended well.

It matters because a crashed `obexd` had the contacts in its memory, and systemd-coredump keeps the memory of crashed
programs in `/var/lib/systemd/coredump` for some days. As a second barrier the listener sets `obexd`'s soft limit for core
dumps to 0 before it reads anything. That needs no rights, as `obexd` runs as the user. What it changes: if that
`obexd` crashes for any reason, also in a file transfer of another program, the journal still says so, but there is no core
to look at. It lasts until `obexd` ends (at the latest when the user logs out). Cores from before aren't touched.

## Lists for the Calls page

Contacts and recent calls come from the same session with the iPhone and the same switch, and live only in the listener's
memory. With two iPhones the lists are those of the connected one that was read last; without one, of the last that was here.
The state has just `"book": 7`, a counter that goes up when either list changed; the page then asks again for what it shows.

| `cmd` | Arguments | Answer, next to `ok` |
|---|---|---|
| `contacts` | `query` (at most 64 characters, may be empty), `offset`, `limit` (1 to 50) | `total`, `book`, `items: [{id, name, photo, numbers: [{label, number}]}]`, sorted by name |
| `recents` | `list` (`all`, the one list there is), `offset`, `limit` (1 to 50) | `total`, `book`, `items: [{id, name, photo, number, kind, time, count}]`, newest first |
| `photo` | `contact` (an `id` of `contacts` or `recents`) | `path` of the picture as in `calls[].photo`, or empty |
| `book-refresh` | | reads the recent calls again when the last read is over 60 s old, or everything after `not-allowed`. Recent calls that couldn't be read are asked for again without that minute, 5 s after the last session at the earliest. Answers at once |

- An answer has as many items as fit into its 16 KB line, so it can be shorter than `limit`; go on at `offset` + its length.
- `query` matches the beginning of any word of the name, without case and accents, or three or more digits anywhere in a
  number. With several words each has to match. At most 5 numbers per contact, as digits with a `+` when the country code
  is known. `label` is `mobile`, `home`, `work`, `main`, `fax`, `pager` or empty. `photo` in `items` is only true or false.
  Contacts without a number aren't listed.
- In `recents`, `id` is the contact's id as in `contacts`, or empty when the number belongs to no contact or to several.
  Ids change with `book`. `number` is empty for a hidden caller.
- `kind` is `incoming`, `outgoing` or `missed`: missed calls are in the same list, there is no list of their own. `time` is Unix time or null. Calls in a row with the same kind and contact
  (without one: the same number) are one item with `count`, and the `number` and `time` of the newest. The iPhone shares about 100 calls of each kind (`ich`, `och`, `mch`; the combined list isn't
  reliable). A missed call that is among the incoming ones too counts once. Read when the iPhone connects, 5 s after a call, and with `book-refresh`; never while a call is there.
  A list that can't be read costs neither the others nor the names; the last recent calls then stay.
- At most 64 pictures for the page are in `call-photos/`; the one asked for longest ago goes first. All go when the last client that asked for
  one disconnects, and with the switch.
- `not-ready` is the code while the lists are off, not read yet or couldn't be read; its message says which. Ask again when
  `book` or `contacts` changes. Calls keep working without them.
- A click on a contact or a recent call uses `dial` with that number, which the row shows. A service code (`*`, `#`) or a
  number over 20 digits goes into the number field first, and only a click or Enter there dials it
  (`PhoneBook.checkFirst` in `lib/PhoneBook.js`; the listener itself takes what the table above says). Nothing else dials.

## Helper commands (group `calls`)

| Command | Answer |
|---|---|
| `calls status` | `{enabled, running, sound, contacts, requirements: [{id, ok, message, fix}]}` from files, systemd, BlueZ's `Powered` and, while the listener runs, its state line. Quick, changes nothing. When a part hangs it still answers, in 6 s at most, far inside the 20 s that the app waits: systemd has 5 s for this question (then `enabled` is what the files say and `running` is false), the listener 1 s after it, and Bluetooth is asked beside the two, of one adapter after the other until one is on or one doesn't answer (4 s) |
| `calls enable` | writes both units ([below](#the-units)) and starts the listener, then the same object. A listener that already runs is started again only when its own unit file changed. It returns when the listener takes clients, or when systemd has given up on it: about 10 s for one that fails at its start. Without systemd it answers `no-systemd` and writes nothing |
| `calls restart` | for the app's "Start it again", when calls are on and the listener doesn't answer: writes the units for this folder when they differ, takes the listener out of a start limit and starts a new process in place of whatever is there (`systemctl restart`), then the same object. The switch stays on: what fails is the start (`systemd`, "The background service for calls didn't start."), and nothing is turned off on the way. Nothing when calls are off |
| `calls contacts --on` / `--off` | saves the choice, then tells the listener and waits until it has followed; one that can't be told is restarted. Then the same object, or `not-told` when the listener still does otherwise. `--on` while it is on tries again |
| `calls contacts --install` | installs `bluez-obex` with one `pkexec` (Setup's root tasks) and reads the contacts when they are on. JSON lines: `step`, `progress`, `log`, then `done` with the same object in `data` |
| `calls disable` | stops the listener, removes both units and deletes what a crashed listener left in its folder (photos, phonebook files, `call-times.json`), then the same object. Nothing when calls are off. The choices stay: `calls.json`, `calls-contacts.json` and the popup's place (`calls-popup.json`) have no number and no name, and are there again when calls are turned on |
| `calls refresh` | for `install.sh`, after an update or a move: when the units are there, writes both for this folder and restarts the listener. During a call the listener isn't touched and renews itself after it. One that had failed is started. Then the same object |

`contacts` is true or false: what the running listener does, else the saved choice (`calls-contacts.json`, which the listener
reads when it starts; only a saved `true` is a yes, so a damaged file reads nobody's contacts). How reading them goes is the socket's `contacts`.

`requirements[]` has these, in this order; `sync-contacts` only while `contacts` is on. `obex` is always there, so that the app
can say beforehand that a password will be asked. Those two never keep calls from working and don't make calls incomplete. `message` says what is missing (or that it's fine), and `fix` is
null or `{label, action}` for the app's button (`services/CallSetupService.qml` knows the actions):

| `id` | Is there when | `fix.action` |
|---|---|---|
| `pipewire` | PipeWire's Bluetooth plugin has the telephony service (1.4 or later) | `update` |
| `bluetooth` | an adapter is on, or BlueZ couldn't be asked whether it is (`message` is then "This computer has Bluetooth."; the socket's `service` says `no-bluetooth` when it is off). Without any adapter `fix` is null | `bluetooth-on` |
| `pygobject` | the system Python can import PyGObject | `update` |
| `obex` | `bluez-obex` is installed | `contacts-install`: run `calls contacts --install` |
| `sync-contacts` | the listener didn't say `not-allowed`. `message` has the steps on the iPhone | `contacts-watch`: the socket's command, "Check again" in the app's step once the listener has stopped asking |

Whether PipeWire's service is running is the socket's `service`. Demo: [development.md](development.md#running-from-source).

An error is the helper's usual `{ok: false, error: {code, message, fix}}`; in the stream of `--install` it is in `done`.
Those of this group:

| Code | When | `fix` |
|---|---|---|
| `bad-args` | `calls contacts` without exactly one of `--on`, `--off` and `--install` | none |
| `no-systemd` | this computer has no `systemctl`: `enable`, before anything is written, and any other command that has to ask systemd. Nothing in the app can change that | none |
| `systemd` | `systemctl` refused: the listener didn't start, restart or stop. `detail` has what it printed | Settings |
| `systemd-timeout` | `systemctl` didn't answer in 25 s, or everything that one command asked of systemd took 30 s together. The app waits 40 s for a command (`services/CallSetupService.qml`), so this reason arrives before the app gives up | Settings |
| `unsafe-path` | iOS Studio's folder name has a quote, a backslash or a line break, which a unit file can't hold. Nothing is written | Settings |
| `not-told` | `contacts`: the listener still does otherwise after it was told and restarted | Settings |
| `not-installed` | `contacts --install`: the package is installed, and obexd's service file still isn't there | Try again |

"Settings" is `{label: "Open Settings", page: "settings", section: "calls"}`: the page opens at Settings › Phone calls,
where the same switch can be tried again. The app shows such an error under the switch or the step's button that
failed (`CallSetup.failureAt` in `lib/CallSetup.js`), and leaves the button out where it would lead to the place the
user is looking at. "Try again" is `{label: "Try again", page: "settings", action:
"contacts-install"}`. `contacts --install` also passes on the code of whatever stopped Setup's root step (`cancelled`,
`auth-cancelled`, `no-pkexec`, `pacman-locked` and the like), with that same "Try again".

The helper waits 1 s for the listener's state line and 5 s for its answer to a command.
`IOSSTUDIO_CALLS_STATUS_TIMEOUT` and `IOSSTUDIO_CALLS_COMMAND_TIMEOUT` (seconds, 0.05 to 60; anything else is ignored)
replace the two, for tests of a listener that never answers.

### The units

`calls enable` writes two systemd user units into `~/.config/systemd/user/`, and `calls disable` removes both. Their
texts are in `features/calls/unit.py`, with the reason beside each line.

- `ios-studio-calls.service` is the listener: `Type=notify`, part of the graphical session, `Restart=on-failure` after
  2 s. It is hardened as far as a program that starts a Wayland client can be (no new privileges, only Unix, netlink and
  Bluetooth sockets, no core dumps), and limited to 832 MB and 256 tasks for the listener and its popup together.
- `ios-studio-calls-failed.service` runs `helper/run.py iosstudio.calls.gave_up` once. Only the listener's `OnFailure=`
  starts it.

What both run with doesn't depend on what the session left in the service manager's environment:

- **`Environment="PATH=…"`.** The session's PATH has folders of the home directory before `/usr/bin`, and the listener
  starts `qs`, `setpriv`, `pw-dump`, `pw-cli`, `busctl` and `systemctl` by name: a file there with one of these names
  (a version manager's shim, a wrapper) would run in its place. The units' PATH is `/usr/local/bin:/usr/bin:/bin`. A
  tool that is in none of these, a Quickshell that somebody built say, adds the folder where the helper finds it, after
  the three, so nothing else in that folder stands in for a tool that the system has. A folder that its group or
  everybody can write to, or that belongs to another user, is left out. It is decided whenever the units are written
  (`calls enable`, `restart`, `refresh`, and the listener after an update).
- **`UnsetEnvironment=…`.** Every switch of demos and tests that the listener's code reads (`IOSSTUDIO_DEMO`,
  `IOSSTUDIO_DEMO_CALLS`, `IOSSTUDIO_DEMO_CONTACTS`, `IOSSTUDIO_DEMO_POPUP`, `IOSSTUDIO_DEMO_DELAY`,
  `IOSSTUDIO_CALLS_STATUS_TIMEOUT`, `IOSSTUDIO_CALLS_COMMAND_TIMEOUT`, `IOSSTUDIO_PORTAL_PYTHON`): with one of them
  in the session, the unit would otherwise run the made-up iPhone. A demo's listener is started by the helper, never
  by a unit. `IOSSTUDIO_RUNTIME_DIR` stays: it says where the socket is, and the app, the helper and the listener
  have to agree on that. `tests/cli/test_calls_unit_environment.py` keeps the list complete.
- **No core dump** twice: `LimitCORE=0` here, and the listener sets the same limit itself as its first step, for one
  that runs without a unit (a demo's, or one started by hand). What it starts inherits it: the popup, `pw-dump`,
  `pw-cli`.

How the listener can end:

| Exit | Meaning | systemd then |
|---|---|---|
| 0 | it was told to stop | nothing |
| 1 | the session bus is gone, or an error nobody expected | starts it again |
| 75 | another listener holds `calls.lock` | starts it again |
| 76 | its unit file changed, and the last call is over | starts it again with the new unit; not a failure |
| 78 | PyGObject is missing, or the runtime folder's name is too long for a socket in it: trying again doesn't help. One line in the journal says which | gives up at once |

New code alone is no exit: between calls the listener replaces itself with the new program (`exec`), and systemd sees
the same process go on.

Five failures in five minutes (`StartLimitBurst=5`, `StartLimitIntervalSec=300`) or one exit 78, and systemd gives up:
the unit is `failed`, and nothing starts the listener until `calls enable`, `calls restart` or `calls refresh` (all
three take it out of the start limit) or the next login. A start that takes over 15 s and a listener that had to be killed count as failures
too. Then, and only then, systemd starts `ios-studio-calls-failed.service`. The "stopped working" notice needs no
particular systemd: from 254 `RestartMode=direct` keeps restarts from counting as failures, older versions never
counted them. The unit's `Result` differs by version (`start-limit-hit` from 260, else the last exit) and nothing
reads it. It shows one desktop
notification, "Phone calls stopped working", which says where to turn them on again and that a call muted on this
computer stays muted. The text is the same every time, without a name or number, so `busctl` can carry it on its
command line. It is only shown while calls are on: a listener that had to be killed to turn them off counts as failed
too.

## For QML: `services/CallService.qml`

A client of the socket, used by the popup and the app (`app.calls`). Connected while `active`; it connects again by
itself after 0.25 s, then twice as long each time up to 15 s, and nothing runs while it isn't active. The app sets `active` while
calls are on and Settings or the Calls page is on screen. The Calls page doesn't wait for `calls status` to know that they
are: it connects as soon as it is shown, and until the helper has answered, a listener that says that an iPhone and its
lists are there is enough to show them (`early` and `proven` in `services/CallSetupService.qml`).

| Member | |
|---|---|
| `property bool active` | connect while true |
| `property string socketPath` | empty: `calls.sock` in the [usual folder](#socket) |
| `readonly property bool connected` | the listener answers: its first state is here. Check it before a button is offered |
| `readonly property var phones, calls`; `string serviceState, sound, contacts, computer, iphone, iphoneName`; `int book`; `bool muted, connecting` | the last state the listener sent (`serviceState` is the wire's `service`); empty ones while not `active` |
| `readonly property string folder` | the socket's folder, where photos are; empty while not connected |
| `answer(id, cb)`, `hangup(id, cb)`, `swap(phone, cb)`, `tones(phone, t, cb)`, `setMuted(on, cb)`, `setSound(where, cb)`, `dial(phone, number, cb)` | `cb(ok, error)`, always called once: with the listener's answer, after 12 s without one, or when the connection ends |
| `connectPhone(cb)` | `connect`; it has 35 s, as the listener itself takes 30 |
| `watchContacts(on, cb)` | `contacts-watch`. On: `cb(ok, error, reply)`, and `reply.seconds` is how long the listener goes on asking (`CallSetup.watchSeconds(reply)`). Off sends it and waits for no answer |
| `hide(ids, cb)` | `hide`, for the popup |
| `signal pinged(int seq)`, `alive(seq)` | the listener's ping with the `seq` of the last state, and the answer to it. `alive` waits for nothing, so a full list of commands doesn't hold it back (`components/calls/CallPulse.qml`) |
| `request(cmd, cb)` | any other command, for the lists: `cb(ok, error, reply)` with the listener's whole answer. It may use half of the 16 places, so lists never stand in the way of a call |

What it makes of a state line (`Calls.parseState` in `lib/Calls.js`): a line with a lower `seq` than the last one of this
connection is dropped. Texts are cleaned once more. At most 12 phones and 12 calls are kept. `iphone` is `ready` whenever
`phones` isn't empty. `connecting` is false only when the listener says so; a listener from before that field is taken
as still at it. A `photo` counts only as a plain path inside `folder`. A call's `since` is moved to `Clock.now()`'s
scale (seconds), so setting the computer's clock doesn't change how long a call has lasted. An object that didn't
change is the same object as before, so bindings on it don't run again.

`error` is the listener's `{code, message}` (a missing code reads `failed`), or one that the service makes itself:

| Code | When |
|---|---|
| `disconnected` | the listener doesn't answer, or the connection ended while the command waited |
| `busy` | 16 commands of this client already wait (8 for `request`) |
| `timeout` | no answer in 12 s (35 s for `connectPhone`). The listener's own `timeout` has the same code |

Pure helpers are in `lib/Calls.js`: which call is which (`ringing(calls)`, `current(calls)`, `held(calls)`,
`view(calls)` for the popup), what a click may do (`canHangup(calls, call)`, `canSwap(calls, phone)`), the words
(`caller(call)`, `callerDetail(call)`, `formatNumber`, `duration(since, now)`, `stateLabel(call)`), and where the popup
is (`placeAt`, `boxOf`, `readPlaces`, `writePlaces`).
