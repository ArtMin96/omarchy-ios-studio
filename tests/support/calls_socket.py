"""A stand-in for the calls listener (docs/calls-protocol.md): serves calls.sock with made-up calls, so the popup and
CallService can be tried without a phone, Bluetooth or PipeWire.

    with CallsSocket(path) as calls:
        calls.set(calls=[call("c1", "incoming", number="+14155550118")])
        ... calls.commands ...                  # what the clients asked, oldest first

    python3 tests/support/calls_socket.py       # serves the socket where the popup looks; reads one of these per line:
        ring | waiting | active | held | dial | two | end  a scene (scenes())
        photo on | photo off                               the next scenes with or without contact photos
        {"muted": true}                                    fields to change, as in the state
        here | there                                       the call's sound is on this computer | on the iPhone
        fail [message] | slow SECONDS | ok | quiet         how the next commands are answered
        drop | quit                                        disconnect the clients | stop

It plays the phone: answer, hangup, swap, mute, sound and dial change the state. Commands are printed as JSON lines.
"""
from __future__ import annotations

import json
import secrets
import shutil
import socket
import struct
import sys
import threading
import time
import zlib
from collections import deque
from pathlib import Path

PHONE = {"id": "ag0", "name": "Alex's iPhone", "audio": True, "switching": False}
MAX_LINE = 16 * 1024


def call(cid: str, state: str, **fields) -> dict:
    out = {"id": cid, "phone": "ag0", "state": state, "number": "", "withheld": False, "name": "",
           "photo": "", "since": time.time() if state in ("active", "held") else None}
    return {**out, **fields}


def picture(size: int = 192, first=(64, 120, 216), second=(240, 150, 96)) -> bytes:
    """A made-up contact photo: a diagonal blend with two discs."""
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            u, v = x / size, y / size
            t = (u + v) / 2
            color = [round(a + (b - a) * t) for a, b in zip(first, second)]
            if (u - 0.5) ** 2 + (v - 0.38) ** 2 < 0.03 or (u - 0.5) ** 2 + (v - 1) ** 2 < 0.12:
                color = [min(255, c + 70) for c in color]
            rows += bytes(color)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


def scenes(name: str = "Anna Petrosyan", number: str = "+14155550118", photo: str = "",
           photo2: str = "") -> dict[str, list[dict]]:
    first = {"name": name, "number": number, "photo": photo}
    second = {"name": "", "number": "+14155550123", "photo": photo2}
    since = time.time() - 134
    return {
        "ring": [call("c1", "incoming", **first)],
        "dial": [call("c1", "dialing", **first)],
        "active": [call("c1", "active", since=since, **first)],
        "held": [call("c1", "held", since=since, **first)],
        "waiting": [call("c1", "active", since=since, **first), call("c2", "waiting", **second)],
        "two": [call("c1", "held", since=since, **first), call("c2", "active", since=time.time() - 8, **second)],
        "end": [],
    }


class CallsSocket:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.state = {"service": "ready", "contacts": "ready", "sound": "computer", "muted": False, "phones": [PHONE], "calls": []}
        # the rest of what the real listener says (helper/iosstudio/calls/model.py: State.public)
        self.state.update(computer="This computer", iphone="ready", iphoneName=PHONE["name"], connecting=False, book=1)
        self.commands: deque[dict] = deque(maxlen=1000)
        self.on_command = None               # called with each command
        self.error: dict | None = None       # answer commands with this instead of doing them
        self.delay = 0.0                     # seconds before a command is answered
        self.quiet = False                   # don't answer at all
        self._seq = 0
        self._lock = threading.RLock()
        self._clients: list[socket.socket] = []
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)

    def __enter__(self) -> CallsSocket:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.unlink(missing_ok=True)
        self._server.bind(str(self.path))
        self.path.chmod(0o600)
        self._server.listen(8)
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    def __exit__(self, *_exc) -> None:
        self._server.close()
        self.drop()
        self.path.unlink(missing_ok=True)
        shutil.rmtree(self.path.parent / "call-photos", ignore_errors=True)

    def photo(self, data: bytes | None = None) -> str:
        """Puts a picture where the listener puts a contact's photo, and returns its path."""
        folder = self.path.parent / "call-photos"
        folder.mkdir(mode=0o700, exist_ok=True)
        file = folder / f"{secrets.token_hex(8)}.png"
        file.write_bytes(picture() if data is None else data)
        return str(file)

    def set(self, **fields) -> None:
        """Changes the state. Like the listener, it says nothing to anybody when that changed nothing."""
        with self._lock:
            before = dict(self.state)
            self.state.update(fields)
            if self.state == before:
                return
            self._seq += 1
            line = self._line()
            for client in list(self._clients):
                self._send(client, line)

    def drop(self) -> None:
        with self._lock:
            for client in self._clients:
                try:
                    client.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            self._clients.clear()

    def send_raw(self, text: str) -> None:
        with self._lock:
            for client in list(self._clients):
                self._send(client, text)

    def audio(self, here: bool) -> None:
        """Whether the call's sound is on this computer."""
        self.set(phones=[{**PHONE, "audio": here}])

    def _line(self) -> str:
        return json.dumps({"event": "state", "seq": self._seq, **self.state}, ensure_ascii=False) + "\n"

    def _send(self, client: socket.socket, text: str) -> None:
        try:
            client.sendall(text.encode())
        except OSError:
            if client in self._clients:
                self._clients.remove(client)

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            with self._lock:
                self._clients.append(client)
                self._send(client, self._line())
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        with client, client.makefile("rb") as lines:
            try:
                while line := lines.readline(MAX_LINE):
                    cmd = json.loads(line)
                    self.commands.append(cmd)
                    if self.on_command:
                        self.on_command(cmd)
                    if self.quiet:
                        continue
                    if self.delay:
                        time.sleep(self.delay)
                    error = self.error or self._do(cmd)
                    reply = {"id": cmd["id"], "ok": error is None, **({"error": error} if error else {})}
                    self._send(client, json.dumps(reply) + "\n")
            except (OSError, ValueError):
                pass
            with self._lock:
                if client in self._clients:
                    self._clients.remove(client)

    def _do(self, cmd: dict) -> dict | None:
        """What the phone does; returns an error or None."""
        with self._lock:
            calls = [dict(c) for c in self.state["calls"]]
            target = next((c for c in calls if c["id"] == cmd.get("call")), None)
            kind = cmd["cmd"]
            if kind in ("answer", "hangup") and target is None:
                return {"code": "call-gone", "message": "The call has already ended."}
            on_phone = {c["state"] for c in calls}
            if kind == "swap" and ("held" not in on_phone or on_phone & {"incoming", "waiting"}):
                return {"code": "call-changed", "message": "There's no call on hold."}
            if kind == "mute" and not self.state["phones"][0]["audio"]:
                return {"code": "mute-failed", "message": "The call is on your iPhone. Mute it there."}
            if kind == "answer":
                for c in calls:
                    if c["state"] == "active":
                        c["state"] = "held"
                target.update(state="active", since=time.time())
                self.set(calls=calls)
            elif kind == "hangup":
                self.set(calls=[c for c in calls if c is not target])
            elif kind == "swap":
                for c in calls:
                    c["state"] = {"active": "held", "held": "active"}.get(c["state"], c["state"])
                self.set(calls=calls)
            elif kind == "mute":
                self.set(muted=cmd["on"])
            elif kind == "sound":
                phones = [{**p, "audio": p["audio"] or cmd["where"] == "computer"} for p in self.state["phones"]]
                self.set(sound=cmd["where"], phones=phones)
            elif kind == "dial":
                self.set(calls=[*calls, call(f"d{self._seq}", "dialing", number=cmd["number"])])
        return None


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "helper"))
    from iosstudio.calls import protocol  # where the popup looks: the helper's own rule, with a demo's own folder
    with CallsSocket(protocol.socket_path()) as calls:
        calls.on_command = lambda cmd: print(json.dumps(cmd), flush=True)
        photos = ("", "")
        for raw in sys.stdin:
            word, _, rest = raw.strip().partition(" ")
            if word in scenes():
                calls.set(calls=scenes(photo=photos[0], photo2=photos[1])[word])
            elif word == "photo":
                photos = (calls.photo(), calls.photo(picture(192, (52, 160, 140), (180, 90, 200)))) if rest == "on" else ("", "")
            elif word.startswith("{"):
                calls.set(**json.loads(raw))
            elif word in ("here", "there"):
                calls.audio(word == "here")
            elif word == "fail":
                calls.error = {"code": "failed", "message": rest or "Your iPhone didn't take the call."}
            elif word == "slow":
                calls.delay = float(rest)
            elif word == "quiet":
                calls.quiet = True
            elif word == "ok":
                calls.error, calls.delay, calls.quiet = None, 0.0, False
            elif word == "drop":
                calls.drop()
            elif word == "quit":
                return


if __name__ == "__main__":
    main()
