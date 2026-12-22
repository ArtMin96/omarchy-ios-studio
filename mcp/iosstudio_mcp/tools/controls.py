"""Phone controls: clipboard, rotate, restart, sysdiagnose and Darwin notifications, through the shared device daemon
("Phone controls" and "Sysdiagnose" in docs/deviced-protocol.md).

The clipboard is private: it is read only by an explicit ios_clipboard_get, never by another tool, a job or a
resource, and its text is in no log line and no error. A sysdiagnose and a notification watch are jobs of this
server (kinds 'sysdiagnose' and 'notifications'): the tool waits up to 25 s, then returns job_id.
"""
from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .. import helper
from ..backends.device import dcall
from ..core.job_status import still_running, wait_with_progress
from ..core.jobs import Job
from ..core.params import OptJobId, Udid, WaitSeconds
from ..core.registry import MAX_WAIT, dry_run, tool
from ..models import ActionResult, Out, iso
from ..state import get_state

CLIP_BYTES = 5000          # of the clipboard's text in one result
EVENTS_SHOWN = 100
PRIVATE = ("It holds personal data (logs, network names, locations, app usage): tell the user, and don't send it "
           "anywhere without their OK.")
HINTS = {
    "ddi-outdated": "Ask the user, then call ios_device_prepare(update_image=true) and retry.",
    "service-missing": "Rotating and the clipboard need iOS 27 or later (ios_device_info shows the version).",
    "clipboard-timeout": "Retry once. If it stalls again, ask the user to copy the text from another app.",
    "iphone-busy": "Stop what it names (or ask the user to), then retry.",
    "disk-full": "Ask the user to free some space on this computer.",
}


async def _call(state, cmd: str, args: dict | None = None, **kw) -> Any:
    return await dcall(state, cmd, args, hints=HINTS, **kw) or {}


# ------------------------------------------------------------------ models

class Clipboard(Out):
    kind: str = Field(description="text | empty | other (a picture or file) | slow (text the iPhone hasn't loaded yet)")
    text: str | None = None
    bytes: int = 0
    truncated: bool = False
    note: str | None = None


class Orientation(Out):
    orientation: str = Field(description="portrait | landscapeLeft | portraitUpsideDown | landscapeRight | unknown")
    locked: bool | None = Field(None, description="Orientation lock, when the iPhone reports it")
    note: str | None = None


class Sysdiagnose(Out):
    job_id: str
    state: str = Field(description="running | done | failed | cancelled")
    phase: str = Field(description="collecting | copying | done | failed | cancelled")
    file: str | None = Field(None, description="The .tar.gz on this computer")
    bytes: int = 0
    total_bytes: int | None = None
    seconds: float | None = None
    error: str | None = None
    next_steps: list[str] = Field(default_factory=list)


class SeenNotification(Out):
    name: str
    time: str | None = None
    state: str | None = Field(None, description="Its 64-bit state value, when iOS reports one")


class Notifications(Out):
    job_id: str
    state: str = Field(description="running | done | failed | cancelled")
    names: list[str]
    total: int = 0
    events: list[SeenNotification] = Field(default_factory=list)
    truncated: bool = False
    next_steps: list[str] = Field(default_factory=list)


# ------------------------------------------------------------------ jobs

def _state(job: Job) -> str:
    return "running" if not job.finished else "done" if job.state == "succeeded" else job.state


async def _follow_sysdiagnose(state, job: Job, started: dict) -> dict:
    """The job's body: poll sysdiagnose.status until this one ends; its last status is the result."""
    while True:
        st = await _call(state, "sysdiagnose.status", timeout=20)
        if st.get("startedAt") != started.get("startedAt"):
            raise ToolError("This sysdiagnose ended and another one was started, or the device service restarted.")
        job.data["status"] = st
        if not st.get("running"):
            if st.get("phase") == "done":
                return st
            raise ToolError((st.get("error") or {}).get("message") or f"It was stopped ({st.get('reason')}).")
        done, total = st.get("bytes") or 0, st.get("total") or 0
        job.report(0.5 + 0.49 * done / total if total else None,
                   f"copying, {done >> 20} of {total >> 20} MB" if total else "the iPhone is collecting")
        await asyncio.sleep(1)


def _sysdiagnose(job: Job) -> Sysdiagnose:
    st = job.data.get("status") or {}
    state = _state(job)
    if state == "running":
        steps = ["Collecting takes several minutes; keep the iPhone awake and unlocked. " + still_running(job)]
    elif state == "done":
        steps = [PRIVATE, "It's a .tar.gz: list it first, then extract only the logs you need."]
    else:
        steps = ["Nothing was saved. The iPhone may still finish collecting by itself for a few minutes; wait for "
                 "that before starting another."]
    return Sysdiagnose(
        job_id=job.id, state=state, phase=str(st.get("phase") or "collecting") if state in ("running", "done") else state,
        file=helper.tilde(st.get("path")) if state == "done" else None, bytes=int(st.get("bytes") or 0),
        total_bytes=st.get("total"), seconds=st.get("seconds"),
        error=(job.error or {}).get("message") if state == "failed" else None, next_steps=steps)


def _notifications(job: Job) -> Notifications:
    st = job.result if isinstance(job.result, dict) else {}
    events = st.get("events") or []
    state = _state(job)
    if state == "running":
        steps = ["Trigger what should post it now. " + still_running(job)]
    elif state != "done":
        steps = [(job.error or {}).get("message") or "Stopped before it finished."]
    elif not events:
        steps = ["None of them was posted while watching. Start watching first (wait_seconds=0), then trigger it; "
                 "names are case-sensitive."]
    else:
        steps = []
    return Notifications(
        job_id=job.id, state=state, names=job.data.get("names") or [],
        total=len(events), truncated=bool(st.get("truncated")) or len(events) > EVENTS_SHOWN, next_steps=steps,
        events=[SeenNotification(name=e["name"], time=iso(e.get("ts")), state=e.get("state"))
                for e in events[:EVENTS_SHOWN]])


# ------------------------------------------------------------------ tools

def register(mcp: MCPServer) -> None:
    @tool(mcp, "Read the iPhone's clipboard", kind="read_remote", idempotent=False)
    async def ios_clipboard_get(ctx: Context, udid: Udid = None) -> Clipboard:
        """Return the text on the user's private iPhone clipboard. It can hold a password or a personal message:
        call it only when the user asked for the clipboard, and don't repeat or store the text elsewhere. Text
        only; needs iOS 27."""
        r = await _call(get_state(ctx), "clipboard.get", {}, udid=udid, timeout=MAX_WAIT)
        text, note = r.get("text"), None
        if r.get("kind") == "slow":
            note = ("The app it was copied in hasn't handed the text over, and loading it can block the clipboard for "
                    "a minute. The user can get it with iPhone › Screen › Clipboard in iOS Studio.")
        cut = bool(text) and len(text.encode()) > CLIP_BYTES
        if cut:
            text = text.encode()[:CLIP_BYTES].decode("utf-8", "ignore")
            note = f"Only the first {CLIP_BYTES // 1000} KB are shown."
        return Clipboard(kind=r.get("kind") or "empty", text=text, bytes=int(r.get("bytes") or 0), truncated=cut, note=note)

    @tool(mcp, "Copy text to the iPhone", kind="write", idempotent=True, open_world=True)
    async def ios_clipboard_set(
        ctx: Context,
        text: Annotated[str, Field(min_length=1, max_length=1 << 20, description="Replaces what was copied before")],
        udid: Udid = None,
    ) -> ActionResult:
        """Put text on the iPhone's clipboard, ready to paste in any app (e.g. a long URL or test input).
        Replaces the user's current clipboard. Needs iOS 27."""
        r = await _call(get_state(ctx), "clipboard.set", {"text": text}, udid=udid, timeout=MAX_WAIT)
        return ActionResult(done=True, message=f"Copied {r.get('chars', len(text))} characters to the iPhone's clipboard.")

    @tool(mcp, "Rotate the iPhone", kind="write", idempotent=False, open_world=True)
    async def ios_rotate(
        ctx: Context,
        direction: Annotated[Literal["left", "right"] | None, Field(
            description="A quarter turn; leave out to only read the orientation")] = None,
        udid: Udid = None,
    ) -> Orientation:
        """Turn the iPhone a quarter left or right, as if the user turned it, to test landscape layouts; without
        `direction`, just say how it is turned. It stays that way until the phone is moved: rotate it back when
        done. Rotating needs iOS 27."""
        state = get_state(ctx)
        if direction is None:
            r = await _call(state, "orientation.get", {}, udid=udid, timeout=MAX_WAIT)
            return Orientation(orientation=r.get("orientation") or "unknown", locked=r.get("locked"))
        r = await _call(state, "orientation.rotate", {"direction": direction}, udid=udid, timeout=MAX_WAIT)
        note = ("Orientation lock is on, so the screen may not follow. Ask the user to turn it off in Control Centre."
                if r.get("locked") else "An app that supports only portrait doesn't turn. Check with ios_screenshot.")
        return Orientation(orientation=r.get("orientation") or "unknown", locked=r.get("locked"), note=note)

    @tool(mcp, "Restart the iPhone", kind="destructive", idempotent=False, open_world=True)
    async def ios_device_restart(
        ctx: Context,
        confirm: Annotated[bool, Field(description="false = dry run; true after the user agreed")] = False,
        udid: Udid = None,
    ) -> ActionResult:
        """Restart the iPhone. A dry run unless confirm=true (ask the user first): it closes every app, and
        afterwards someone has to type the passcode on the phone before anything works again. Refused while an
        install, debug session or recording runs."""
        state = get_state(ctx)
        if not confirm:
            busy = (await _call(state, "device.restart", {"check": True}, udid=udid, timeout=MAX_WAIT)).get("busy")
            would = ["Restart the iPhone and close every app",
                     "Need the passcode typed on the iPhone afterwards; until then installs and tools fail",
                     "End a simulated location, network condition and mirroring"]
            if busy:
                would.append(f"Be refused right now: {', '.join(busy)} is running")
            return dry_run("This would restart the iPhone.", would, {"busy": busy or []})
        await _call(state, "device.restart", {}, udid=udid, timeout=MAX_WAIT)
        return ActionResult(done=True, message="The iPhone is restarting; it takes about a minute.",
                            next_steps=["Ask the user to type the passcode on the iPhone once it is back. iOS Studio "
                                        "reconnects by itself: check with ios_device_list."])

    @tool(mcp, "Collect a sysdiagnose", kind="write", idempotent=False, open_world=True)
    async def ios_sysdiagnose(
        ctx: Context,
        job_id: OptJobId = None,
        wait_seconds: WaitSeconds = MAX_WAIT,
        udid: Udid = None,
    ) -> Sysdiagnose:
        """Collect iOS's full diagnostic archive (.tar.gz: system logs, crashes, network state) for problems the
        logs don't explain. Slow (minutes) and hundreds of MB; it contains the user's personal data, so ask them
        first. Returns state='running' + job_id: call again with job_id (ios_job_cancel stops it)."""
        state = get_state(ctx)
        if job_id:
            job = state.jobs.get(job_id, "sysdiagnose")
        else:
            started = await _call(state, "sysdiagnose.start", {}, udid=udid, timeout=MAX_WAIT)

            async def stop(_j: Job) -> None:
                await _call(state, "sysdiagnose.cancel", timeout=30)
            job = state.jobs.run(lambda j: _follow_sysdiagnose(state, j, started), "sysdiagnose",
                                 title="Collect a sysdiagnose", tool="ios_sysdiagnose", data={"status": started},
                                 on_cancel=stop)
        await wait_with_progress(state, job, wait_seconds, ctx)
        return _sysdiagnose(job)

    @tool(mcp, "Post a Darwin notification", kind="write", idempotent=False, open_world=True)
    async def ios_notification_post(
        ctx: Context,
        name: Annotated[str, Field(min_length=1, max_length=200, description="e.g. 'com.example.myapp.refresh'")],
        udid: Udid = None,
    ) -> ActionResult:
        """Post a Darwin notification on the iPhone (notify_post: a name without data), to trigger an app or
        extension that observes it. This is not a push or banner notification. Post only names of the user's own
        apps: system names can change how iOS behaves."""
        r = await _call(get_state(ctx), "notify.post", {"name": name}, udid=udid, timeout=MAX_WAIT)
        return ActionResult(done=True, message=f"Posted {r.get('name', name)}. The iPhone doesn't say whether an app "
                                               "observed it.")

    @tool(mcp, "Watch Darwin notifications", kind="read_remote", idempotent=False)
    async def ios_notification_observe(
        ctx: Context,
        names: Annotated[list[str] | None, Field(max_length=20, description="Exact names to watch, up to 20 (not "
                                                                            "needed with job_id)")] = None,
        seconds: Annotated[int, Field(ge=1, le=120, description="How long to watch")] = 15,
        job_id: OptJobId = None,
        wait_seconds: WaitSeconds = MAX_WAIT,
        udid: Udid = None,
    ) -> Notifications:
        """Watch named Darwin notifications on the iPhone and list when each was posted. To watch while you
        trigger something, pass wait_seconds=0, do it, then call again with job_id."""
        state = get_state(ctx)
        if job_id:
            job = state.jobs.get(job_id, "notifications")
        elif not names:
            raise ToolError("names is required: the notifications to watch, e.g. ['com.example.myapp.refresh'].")
        else:
            async def watch(_job: Job) -> dict:
                return await _call(state, "notify.observe", {"names": names, "seconds": seconds}, udid=udid,
                                   timeout=seconds + 60)
            job = state.jobs.run(watch, "notifications", title=f"Watch {len(names)} notification(s)",
                                 tool="ios_notification_observe", data={"names": names})
        await wait_with_progress(state, job, wait_seconds, ctx)
        return _notifications(job)
