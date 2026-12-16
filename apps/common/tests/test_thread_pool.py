import threading
import time
from unittest import TestCase

from common.utils.thread_pool import await_complete_or_cancel


class AwaitCompleteOrCancelTests(TestCase):
    def test_returns_immediately_when_done(self):
        done = threading.Event()
        cancel = threading.Event()
        done.set()
        calls = []

        self.assertFalse(await_complete_or_cancel(done, cancel, lambda: calls.append("cancel")))
        self.assertEqual(calls, [])

    def test_invokes_cancel_callback_when_cancelled(self):
        done = threading.Event()
        cancel = threading.Event()
        cancel.set()
        calls = []

        self.assertTrue(await_complete_or_cancel(done, cancel, lambda: calls.append("cancel")))
        self.assertEqual(calls, ["cancel"])

    def test_waits_until_cancel_event_arrives(self):
        done = threading.Event()
        cancel = threading.Event()
        calls = []
        timer = threading.Timer(0.08, cancel.set)
        timer.start()
        started = time.monotonic()
        try:
            result = await_complete_or_cancel(done, cancel, lambda: calls.append("cancel"))
        finally:
            timer.cancel()

        self.assertTrue(result)
        self.assertEqual(calls, ["cancel"])
        self.assertGreaterEqual(time.monotonic() - started, 0.05)
