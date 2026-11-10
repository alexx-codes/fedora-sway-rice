"""Fingerprint management through fprintd (D-Bus net.reactivated.Fprint).

SAFETY MODEL (learned from the firewalld incident on this machine):
  * Opening or refreshing the page only LISTS enrolled fingers, a read that needs no
    authorisation and never prompts (list_fingers / device_info).
  * Claiming the reader, enrolling and deleting need polkit authorisation, so a
    password prompt appears. Those happen ONLY when the user presses a button, and
    the page says so first. A test pins that the read-only functions never call them.
  * A claim is released on every path (done, failed, cancelled, error, window closed).
    If the app dies mid-way, fprintd drops the claim when our D-Bus connection closes.
  * No PAM changes: this only manages which fingers are stored. It does NOT make the
    lock screen or sudo accept a finger.

The enrolment state machine (EnrollSession) talks to a small DeviceAPI so it can be
tested with a fake reader; GDBusDevice is the real one (async, main-loop friendly,
so a password prompt never freezes the window).
"""
from __future__ import annotations

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

BUS_NAME = "net.reactivated.Fprint"
MANAGER_PATH = "/net/reactivated/Fprint/Manager"
MANAGER_IFACE = "net.reactivated.Fprint.Manager"
DEVICE_IFACE = "net.reactivated.Fprint.Device"

FINGERS = (
    "left-thumb", "left-index-finger", "left-middle-finger", "left-ring-finger",
    "left-little-finger", "right-thumb", "right-index-finger", "right-middle-finger",
    "right-ring-finger", "right-little-finger",
)


def finger_label(name: str) -> str:
    """'right-index-finger' -> 'Right index finger'."""
    return name.replace("-", " ").capitalize()


# fprintd EnrollStatus result -> (kind, message). kind: stage | retry | done | failed
_STATUS = {
    "enroll-completed": ("done", "Fingerprint saved"),
    "enroll-stage-passed": ("stage", "Good. Lift your finger and press again"),
    "enroll-retry-scan": ("retry", "Try again, press a little differently"),
    "enroll-swipe-too-short": ("retry", "Press for a moment longer"),
    "enroll-finger-not-centered": ("retry", "Centre your finger on the sensor"),
    "enroll-remove-and-retry": ("retry", "Lift your finger, then press again"),
    "enroll-duplicate": ("failed", "This finger is already enrolled"),
    "enroll-data-full": ("failed", "The reader's memory is full: delete a fingerprint first"),
    "enroll-disconnected": ("failed", "The reader was disconnected"),
    "enroll-failed": ("failed", "Enrolment failed, please try again"),
    "enroll-unknown-error": ("failed", "Unknown error from the reader"),
}


def status_event(result: str, done: bool) -> dict:
    """Translate one EnrollStatus signal into {'kind', 'message', 'done'}.
    Unknown results are treated as failures when `done`, retries otherwise."""
    kind, message = _STATUS.get(result, ("failed" if done else "retry", f"Reader said: {result}"))
    return {"kind": kind, "message": message, "done": bool(done) or kind in ("done", "failed")}


# ------------------------------------------------------------- read-only parts
def _device_proxy_sync():
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    manager = Gio.DBusProxy.new_sync(bus, Gio.DBusProxyFlags.NONE, None, BUS_NAME,
                                     MANAGER_PATH, MANAGER_IFACE, None)
    path = manager.call_sync("GetDefaultDevice", None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
    return Gio.DBusProxy.new_sync(bus, Gio.DBusProxyFlags.NONE, None, BUS_NAME, path,
                                  DEVICE_IFACE, None)


def device_info() -> dict:
    """{'available', 'name', 'stages', 'scan_type'}; available=False without a reader.
    Read-only, no authorisation, safe to call whenever the page opens."""
    try:
        dev = _device_proxy_sync()
        get = lambda k: dev.get_cached_property(k).unpack() if dev.get_cached_property(k) else None
        return {"available": True, "name": get("name") or "Fingerprint reader",
                "stages": int(get("num-enroll-stages") or 5), "scan_type": get("scan-type") or ""}
    except GLib.Error:
        return {"available": False, "name": "", "stages": 0, "scan_type": ""}


def list_fingers(username: str = "") -> list[str]:
    """Names of enrolled fingers for the user ('' = the current user). Read-only."""
    try:
        dev = _device_proxy_sync()
        res = dev.call_sync("ListEnrolledFingers", GLib.Variant("(s)", (username,)),
                            Gio.DBusCallFlags.NONE, 3000, None)
        return sorted(res.unpack()[0], key=lambda f: FINGERS.index(f) if f in FINGERS else 99)
    except GLib.Error:
        return []        # includes the "no enrolled prints" error: an empty list, not a failure


# ----------------------------------------------------------- actions (prompt!)
def delete_finger(finger: str, username: str = "") -> tuple[bool, str]:
    """Delete one enrolled finger. Needs authorisation (a password prompt appears), so
    call it only from an explicit button press, on a worker thread (it blocks while the
    prompt is open). Claims and ALWAYS releases the reader."""
    if finger not in FINGERS:
        return False, f"{finger!r} is not a valid finger name"
    try:
        dev = _device_proxy_sync()
    except GLib.Error as exc:
        return False, str(exc)
    claimed = False
    try:
        dev.call_sync("Claim", GLib.Variant("(s)", (username,)), Gio.DBusCallFlags.NONE, 120000, None)
        claimed = True
        dev.call_sync("DeleteEnrolledFinger", GLib.Variant("(s)", (finger,)),
                      Gio.DBusCallFlags.NONE, 10000, None)
        return True, ""
    except GLib.Error as exc:
        return False, exc.message
    finally:
        if claimed:
            try:
                dev.call_sync("Release", None, Gio.DBusCallFlags.NONE, 5000, None)
            except GLib.Error:
                pass


# -------------------------------------------------------- enrolment (prompt!)
class EnrollSession:
    """One enrolment, as a state machine over a DeviceAPI (so it is testable).

    DeviceAPI (all callbacks take an optional error string, None = success):
      claim(cb) · enroll_start(finger, cb) · enroll_stop(cb) · release(cb)
      subscribe(on_status)   # on_status(result: str, done: bool)

    Guarantees: the reader is released exactly once if it was claimed, whatever
    happens (success, failure, cancel, error); nothing is called after finishing.
    on_event gets {'kind': 'progress'|'retry'|'done'|'failed'|'error', 'message',
    'stages_done', 'stages_total'}."""

    def __init__(self, device, finger: str, stages_total: int, on_event):
        if finger not in FINGERS:
            raise ValueError(f"{finger!r} is not a valid finger name")
        self.device, self.finger, self.total, self.on_event = device, finger, max(1, stages_total), on_event
        self.stages = 0
        self.claimed = False
        self.finished = False
        self._cancelling = False

    def start(self) -> None:
        self.device.claim(self._on_claimed)

    def _on_claimed(self, err) -> None:
        if err:
            self._finish("error", f"Could not use the reader: {err}")
            return
        self.claimed = True
        self.device.subscribe(self._on_status)
        self.device.enroll_start(self.finger, self._on_started)

    def _on_started(self, err) -> None:
        if err:
            self._finish("error", f"Could not start enrolment: {err}")

    def _on_status(self, result: str, done: bool) -> None:
        if self.finished or self._cancelling:
            return
        ev = status_event(result, done)
        if ev["kind"] == "stage":
            self.stages += 1
            self._emit("progress", ev["message"])
        elif ev["kind"] == "retry":
            self._emit("retry", ev["message"])
        elif ev["kind"] == "done":
            self.stages = self.total
            self._finish("done", ev["message"])
        else:
            self._finish("failed", ev["message"])

    def cancel(self) -> None:
        """User cancelled (or the page closed): stop and release; no further events."""
        if self.finished or self._cancelling:
            return
        self._cancelling = True
        if self.claimed:
            self.device.enroll_stop(lambda _e: self._release_once(None))
        else:
            self.finished = True

    # ---- internals --------------------------------------------------------
    def _emit(self, kind: str, message: str) -> None:
        self.on_event({"kind": kind, "message": message, "stages_done": self.stages,
                       "stages_total": self.total})

    def _finish(self, kind: str, message: str) -> None:
        if self.finished:
            return
        if self.claimed:
            self.device.enroll_stop(lambda _e: self._release_once((kind, message)))
        else:
            self.finished = True
            self._emit(kind, message)

    def _release_once(self, outcome) -> None:
        if self.finished:
            return
        self.finished = True
        if self.claimed:
            self.claimed = False
            self.device.release(lambda _e: None)
        if outcome:
            self._emit(*outcome)


class GDBusDevice:
    """The real reader. Async calls and signals on the GLib main loop, so a polkit
    password prompt never freezes the window. Create it on the main thread."""

    def __init__(self, username: str = ""):
        self.username = username
        self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        manager = Gio.DBusProxy.new_sync(self._bus, Gio.DBusProxyFlags.NONE, None, BUS_NAME,
                                         MANAGER_PATH, MANAGER_IFACE, None)
        path = manager.call_sync("GetDefaultDevice", None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
        self._proxy = Gio.DBusProxy.new_sync(self._bus, Gio.DBusProxyFlags.NONE, None, BUS_NAME,
                                             path, DEVICE_IFACE, None)
        self._on_status = None
        self._proxy.connect("g-signal", self._on_signal)

    def _call(self, method, params, timeout, cb):
        def done(proxy, res):
            try:
                proxy.call_finish(res)
                cb(None)
            except GLib.Error as exc:
                cb(exc.message)
        self._proxy.call(method, params, Gio.DBusCallFlags.NONE, timeout, None, done)

    def _on_signal(self, _proxy, _sender, name, params):
        if name == "EnrollStatus" and self._on_status:
            result, done = params.unpack()
            self._on_status(result, done)

    # DeviceAPI
    def claim(self, cb):
        self._call("Claim", GLib.Variant("(s)", (self.username,)), 120000, cb)

    def enroll_start(self, finger, cb):
        self._call("EnrollStart", GLib.Variant("(s)", (finger,)), 10000, cb)

    def enroll_stop(self, cb):
        self._call("EnrollStop", None, 5000, cb)

    def release(self, cb):
        self._call("Release", None, 5000, cb)

    def subscribe(self, on_status):
        self._on_status = on_status
