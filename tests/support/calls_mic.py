"""For tests that play a volume mixer on the call's stream (support/calls.py has the listener and its fake tools).

The listener takes a `mute` that the first stream of a new call comes with for one of an earlier call, and takes it off.
So a test that mutes "in a mixer" has to do it after pw-dump printed the stream unmuted, as a person would: wait for
`reported()` first. `follow_reports()` gives the listener a pw-dump that says what it has printed."""
from __future__ import annotations

import json

from support import write_exe
from support.calls import ListenerProcess, until
from support.fake_desktop_bus import SYSTEM_PYTHON

# pw-dump of support/calls.py, and after every print it writes {node: mute} of what it has printed to $FAKE_PW.dumped.
PW_DUMP = f"""#!{SYSTEM_PYTHON} -I
import json, os, sys, time
path = os.environ["FAKE_PW"]
assert sys.argv[1:] == ["-N", "-m"]
parent, known = os.getppid(), None
while os.getppid() == parent:                    # as the unit's cgroup ends it with a listener that crashed
    now = {{o["id"]: o for o in json.load(open(path))["streams"]}}
    if now != known:
        gone = [{{"id": i, "info": None}} for i in known or () if i not in now]
        changed = [o for i, o in now.items() if o != (known or {{}}).get(i)]
        for some in ([*changed],) if known is None else [[o] for o in gone + changed]:
            print(json.dumps(some, indent=2).replace("[]", "[\\n]"), flush=True)
        known = now
        with open(path + ".dumped.new", "w") as f:
            json.dump({{i: o["info"]["params"]["Props"][0]["mute"] for i, o in now.items()}}, f)
        os.replace(path + ".dumped.new", path + ".dumped")
    time.sleep(0.01)
"""


def follow_reports(listener: ListenerProcess) -> None:
    """Call it before the first call's sound: no pw-dump runs until then."""
    write_exe(listener.tmp / "bin" / "pw-dump", PW_DUMP)


def reported(listener: ListenerProcess, streams: dict[int, bool]) -> None:
    """Wait until pw-dump has printed exactly these streams: {node: mute}."""
    path = listener.pw.with_name(listener.pw.name + ".dumped")
    want = {str(node): muted for node, muted in streams.items()}
    until(lambda: path.exists() and json.loads(path.read_text()) == want, f"pw-dump to report {want}")
