# Security

If you find a security problem in iOS Studio, please report it privately. Open the [Security tab](https://github.com/ArtMin96/omarchy-ios-studio/security) on GitHub and click "Report a vulnerability". Only the maintainer sees the report. Please don't open a public issue for it.

Include what you found, how to reproduce it, and which version or commit you used. I'll reply as soon as I can and keep you posted while it gets fixed.

## What's in scope

Everything in this repository: the app, the helper (`bin/iosstudio-helper`), the device daemon (`bin/iosstudio-deviced`), the MCP server (`bin/iosstudio-mcp`), the root script Setup runs through pkexec (`helper/root/root-tasks.sh`), the calls listener and its popup (`helper/iosstudio/calls/`, `calls.qml`), the Omarchy plugin (`plugin/`) and `install.sh`. I care most about bugs that could:

- leak Apple ID credentials, 2FA codes, signing keys or certificates
- let something install, launch or remove apps, change settings or pair with an iPhone without the owner's consent
- answer, end or place a phone call, or learn who is calling, without the owner's click
- run commands or write files outside what a feature is meant to do, including through an AI agent connected to the MCP server

Bugs in xtool, pymobiledevice3, omarchy-apple-dev or Omarchy itself belong in those projects, though a heads-up here is welcome if iOS Studio exposes them.

## Phone calls

Off by default. Once it's on, a background service (`ios-studio-calls.service`, your user, no root) can answer, end and place calls on the iPhone you paired over Bluetooth. A second unit, `ios-studio-calls-failed.service` (your user, no root), runs only when the first one has failed for good: it sends one desktop notification and ends.

- **The socket.** The popup and the window reach it through `$XDG_RUNTIME_DIR/ios-studio/calls.sock`. The folder is 0700, the socket 0600, and the service checks that the program on the other end runs as your user. Lines, clients and buffers have limits. Nothing listens on the network. The popup and the window don't check who is at the other end: they trust the folder, which is yours alone. `IOSSTUDIO_RUNTIME_DIR` (for development) moves that folder to `<the folder it names>/ios-studio/`; point it only at a folder that nobody else can write to. The service makes, closes and clears only its own `ios-studio/` folder there, never the folder you named.
- **Who can use it.** Any program running as you. Such a program can already reach the same calls through PipeWire on the session bus, so the socket gives it nothing new. It doesn't protect you from malware in your own account.
- **What the service runs.** Its units name their own PATH, the system's folders first, so a file in your home folder that is named like one of its tools (`qs`, `pw-cli`, …) doesn't run in its place. They also drop iOS Studio's demo and test switches from their environment: the service is the real one whatever your session has set. Neither is a wall against a program running as you, which can change the unit files themselves.
- **Who can connect a phone.** Any iPhone you paired and connected over Bluetooth. Pairing happens in Omarchy's Bluetooth panel.
- **Only on a click.** The service never answers, declines or dials by itself. In the window, dialling needs a Call button or Enter on the Calls page while that page is on screen; no link, IPC call or clipboard text can do it.
- **No tool for agents.** The MCP server has none for calls. `ios_open_app` refuses the Calls page too. A call costs money, reaches a real person and can't be taken back, and an agent can be steered by text it reads. Who calls you and who your contacts are is private too.
- **The iPhone's own apps.** The tools that work on the iPhone itself are no way around that. The device service refuses to start, stop, read or press in Phone, the call screen, FaceTime, Contacts, Messages, Search, Siri and the Home Screen, whether a tool names the app or finds it in front. So a ringing call is not read and not answered. A tool works on one app and leaves out what belongs to another process, such as a call's banner over your app, and can't press it. Launch arguments only go to apps you installed, so no tool can hand Safari an address that asks for a call. The window's own Screen inspector is refused in these apps too, because the service can't tell your click from an agent's call. Not covered: a screenshot, a recording and the mirror show whatever is on the iPhone's screen, also a call or a conversation you have open or that comes in. Other apps that show a person or a number (Mail, Maps, Notes, Safari, Settings, Shortcuts, other apps for calls) are not refused, and a press there can lead to a call or to one of the apps above. An app that an agent builds for you can ask iOS to call or to read your contacts; iOS asks you on the iPhone first.
- **Text from outside.** A caller's number and name come from the phone network, contacts from the iPhone. They are shortened, stripped of control and direction characters and shown as plain text.
- **Contacts and recent calls.** A second switch, off by default. The service reads them over Bluetooth, keeps them in its memory only and forgets them when you turn the switch off. The Calls page asks for a few rows at a time. Pictures are files in the socket's folder, which is in memory and only yours; they are deleted when the call ends or the page is left. The contacts pass through such a file while they are read; its name is deleted before the iPhone's data is in it. Any program running as you can ask the socket for them while the switch is on, and can turn the switch on itself, through the socket or the helper.
- **Nothing kept.** iOS Studio writes no number, name, time or sound of a call, and no contact, to disk or a log. But if the app's window crashes, the core dump that systemd keeps of it can hold the contacts and recent calls that the Calls page had loaded; the service and the popup leave no core dump, whoever started the service (the unit forbids it, and the service sets the same limit for itself and everything it starts; systemd's core dump handler, which Omarchy uses, keeps nothing of a process with that limit), and BlueZ's `obexd`, which reads the contacts for the service, is told not to leave one either. One thing outside iOS Studio can write a number down: PipeWire logs the number you dial at its "info" log level. That level is off by default; if you raise WirePlumber's log level, dialled numbers go to the journal.
- **Notifications.** Three things are said with a desktop notification, which goes to another program: a call whose popup couldn't be shown, a microphone that is still muted when the service stops during a call, and a service that has failed for good. Each text is fixed and has no name and no number in it. The first two are marked as not to be kept in the notification history.
- **The right person.** A click or Enter counts only for the person and number, or the call, it began on, also when the list or the call changes meanwhile. A row calls only the number it shows. A service code (`*`, `#`) or a number over 20 digits goes into the number field first; its button says Check first.

The details are in [docs/calls-protocol.md](docs/calls-protocol.md).

## Bounties

iOS Studio is a free open source project, so there are no bug bounties. I'm happy to credit you in the fix if you'd like.
