#!/usr/bin/env python3
"""Tests for backend_fingerprint. The enrolment state machine runs against a FAKE reader,
so nothing here touches your real fingerprint data or asks for a password.
Run: python3 -I settings/test_fingerprint.py
"""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_fingerprint as f  # noqa: E402


class FakeDevice:
    """Records every call; callbacks run immediately. Push signals with emit()."""

    def __init__(self, claim_error=None, start_error=None):
        self.calls, self.claim_error, self.start_error = [], claim_error, start_error
        self._status = None

    def claim(self, cb):
        self.calls.append("claim")
        cb(self.claim_error)

    def enroll_start(self, finger, cb):
        self.calls.append(f"enroll_start:{finger}")
        cb(self.start_error)

    def enroll_stop(self, cb):
        self.calls.append("enroll_stop")
        cb(None)

    def release(self, cb):
        self.calls.append("release")
        cb(None)

    def subscribe(self, on_status):
        self._status = on_status

    def emit(self, result, done=False):
        self._status(result, done)


def run(device, stages=3, finger="right-index-finger"):
    events = []
    session = f.EnrollSession(device, finger, stages, events.append)
    session.start()
    return session, events


class TestStatusEvents(unittest.TestCase):
    def test_known_results(self):
        self.assertEqual(f.status_event("enroll-stage-passed", False)["kind"], "stage")
        self.assertEqual(f.status_event("enroll-retry-scan", False)["kind"], "retry")
        self.assertEqual(f.status_event("enroll-swipe-too-short", False)["kind"], "retry")
        ev = f.status_event("enroll-completed", True)
        self.assertEqual((ev["kind"], ev["done"]), ("done", True))
        self.assertEqual(f.status_event("enroll-data-full", True)["kind"], "failed")

    def test_unknown_results_are_not_silently_successful(self):
        self.assertEqual(f.status_event("brand-new-status", True)["kind"], "failed")
        self.assertEqual(f.status_event("brand-new-status", False)["kind"], "retry")

    def test_labels_and_names(self):
        self.assertEqual(f.finger_label("right-index-finger"), "Right index finger")
        self.assertEqual(len(f.FINGERS), 10)
        self.assertEqual(len(set(f.FINGERS)), 10)


class TestEnrollSession(unittest.TestCase):
    def test_happy_path_counts_stages_then_releases_once(self):
        dev = FakeDevice()
        session, events = run(dev, stages=3)
        self.assertEqual(dev.calls, ["claim", "enroll_start:right-index-finger"])
        dev.emit("enroll-stage-passed")
        dev.emit("enroll-stage-passed")
        self.assertEqual([e["stages_done"] for e in events], [1, 2])
        dev.emit("enroll-completed", True)
        self.assertEqual(events[-1]["kind"], "done")
        self.assertEqual(events[-1]["stages_done"], 3)
        self.assertEqual(dev.calls[-2:], ["enroll_stop", "release"])
        self.assertEqual(dev.calls.count("release"), 1)
        self.assertTrue(session.finished)

    def test_retries_do_not_advance_progress(self):
        dev = FakeDevice()
        _s, events = run(dev, stages=3)
        dev.emit("enroll-stage-passed")
        dev.emit("enroll-retry-scan")
        dev.emit("enroll-finger-not-centered")
        self.assertEqual([(e["kind"], e["stages_done"]) for e in events],
                         [("progress", 1), ("retry", 1), ("retry", 1)])

    def test_failure_releases(self):
        dev = FakeDevice()
        _s, events = run(dev)
        dev.emit("enroll-failed", True)
        self.assertEqual(events[-1]["kind"], "failed")
        self.assertEqual(dev.calls.count("release"), 1)

    def test_claim_failure_never_releases_and_reports_error(self):
        dev = FakeDevice(claim_error="Authorization failed")
        _s, events = run(dev)
        self.assertEqual(events[-1]["kind"], "error")
        self.assertIn("Authorization failed", events[-1]["message"])
        self.assertNotIn("release", dev.calls)
        self.assertNotIn("enroll_start:right-index-finger", dev.calls)

    def test_start_failure_after_claim_still_releases(self):
        dev = FakeDevice(start_error="busy")
        _s, events = run(dev)
        self.assertEqual(events[-1]["kind"], "error")
        self.assertEqual(dev.calls.count("release"), 1)

    def test_cancel_midway_stops_and_releases_without_more_events(self):
        dev = FakeDevice()
        session, events = run(dev, stages=4)
        dev.emit("enroll-stage-passed")
        n = len(events)
        session.cancel()
        self.assertEqual(dev.calls[-2:], ["enroll_stop", "release"])
        dev.emit("enroll-stage-passed")          # a late signal must be ignored
        dev.emit("enroll-completed", True)
        self.assertEqual(len(events), n)
        self.assertEqual(dev.calls.count("release"), 1)

    def test_cancel_twice_and_after_finish_is_harmless(self):
        dev = FakeDevice()
        session, _events = run(dev)
        session.cancel()
        session.cancel()
        self.assertEqual(dev.calls.count("release"), 1)
        dev2 = FakeDevice()
        s2, _e = run(dev2)
        dev2.emit("enroll-completed", True)
        s2.cancel()
        self.assertEqual(dev2.calls.count("release"), 1)

    def test_invalid_finger_name_is_rejected_before_any_call(self):
        dev = FakeDevice()
        with self.assertRaises(ValueError):
            f.EnrollSession(dev, "left-elbow", 5, lambda e: None)
        self.assertEqual(dev.calls, [])


class TestSafetyModel(unittest.TestCase):
    def test_read_only_functions_never_claim_enroll_or_delete(self):
        """Opening the page must never trigger an authorisation prompt."""
        for fn in (f.list_fingers, f.device_info, f._device_proxy_sync):
            src = inspect.getsource(fn)
            for forbidden in ("Claim", "EnrollStart", "Delete", "Release"):
                self.assertNotIn(forbidden, src, f"{fn.__name__} must stay read-only")

    def test_delete_validates_the_finger_name_and_releases_in_finally(self):
        self.assertEqual(f.delete_finger("../../etc")[0], False)
        src = inspect.getsource(f.delete_finger)
        self.assertIn("finally", src)
        self.assertIn('"Release"', src)

    def test_module_makes_no_pam_changes(self):
        src = inspect.getsource(f)
        self.assertNotIn("/etc/pam", src)
        self.assertNotIn("authselect", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
