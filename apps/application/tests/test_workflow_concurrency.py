import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from application.workflow import workflow_manage as workflow_manage_module
from application.workflow import concurrency as concurrency_module
from application.workflow.common import WorkflowType
from application.workflow.concurrency import WorkflowConcurrencyLimiter, _env_number, _env_seconds
from application.workflow.status import Status
from application.workflow.workflow_manage import CallBack, WorkflowManage
from common.exception.app_exception import AppApiException


class DummyNode:
    def __init__(self, node_id="start", sleep_time=0.0, finish=True):
        self.id = node_id
        self.status = Status.BEFORE_RUNNING
        self.node = SimpleNamespace(id=node_id, properties={"stepName": "Start"})
        self.sleep_time = sleep_time
        self.finish = finish
        self.workflow_manage = None
        self.cancelled = threading.Event()

    def run(self):
        if self.sleep_time:
            time.sleep(self.sleep_time)
        if self.finish and not self.cancelled.is_set():
            self.status = Status.SUCCESS
            self.workflow_manage.mark_node_finished(self.id, Status.SUCCESS)
            self.workflow_manage.assertion_end()

    def cancel(self):
        self.cancelled.set()
        self.status = Status.CANCELLED


class ConcurrencyEnvironmentConfigTests(SimpleTestCase):
    def test_invalid_environment_values_are_logged_and_fall_back_to_defaults(self):
        with patch.object(concurrency_module, "maxkb_logger") as logger:
            with patch.dict(os.environ, {"MAXKB_TEST_NUMBER": "abc", "MAXKB_TEST_SECONDS": "nan"}):
                self.assertEqual(_env_number("MAXKB_TEST_NUMBER", 7), 7)
                self.assertEqual(_env_seconds("MAXKB_TEST_SECONDS", 1.5), 1.5)
            with patch.dict(os.environ, {"MAXKB_TEST_NUMBER": "-1", "MAXKB_TEST_SECONDS": "-0.5"}):
                self.assertEqual(_env_number("MAXKB_TEST_NUMBER", 7), 7)
                self.assertEqual(_env_seconds("MAXKB_TEST_SECONDS", 1.5), 1.5)
            with patch.dict(os.environ, {"MAXKB_TEST_NUMBER": "4", "MAXKB_TEST_SECONDS": "2.5"}):
                self.assertEqual(_env_number("MAXKB_TEST_NUMBER", 7), 4)
                self.assertEqual(_env_seconds("MAXKB_TEST_SECONDS", 1.5), 2.5)
        self.assertEqual(logger.warning.call_count, 4)

    def test_unset_environment_values_use_defaults_without_warning(self):
        with patch.object(concurrency_module, "maxkb_logger") as logger:
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(_env_number("MAXKB_TEST_UNSET_NUMBER", 7), 7)
                self.assertEqual(_env_seconds("MAXKB_TEST_UNSET_SECONDS", 1.5), 1.5)
        logger.warning.assert_not_called()


class WorkflowConcurrencyLimiterTests(SimpleTestCase):
    def test_global_and_workspace_limits_release_on_lease_release(self):
        limiter = WorkflowConcurrencyLimiter(max_global=2, max_per_workspace=1)

        lease_w1 = limiter.acquire("w1")
        self.assertIsNotNone(lease_w1)
        self.assertIsNone(limiter.acquire("w1"))
        lease_w2 = limiter.acquire("w2")
        self.assertIsNotNone(lease_w2)
        self.assertIsNone(limiter.acquire("w3"))
        self.assertEqual(limiter.snapshot()["active_runs"], 2)
        self.assertEqual(limiter.snapshot()["rejected_runs"], 2)

        lease_w1.release()
        lease_w1.release()
        self.assertEqual(limiter.snapshot()["active_runs"], 1)
        self.assertIsNotNone(limiter.acquire("w1"))
        lease_w2.release()

    def test_node_thread_metrics(self):
        limiter = WorkflowConcurrencyLimiter()
        limiter.node_thread_started()
        limiter.node_thread_started()
        self.assertEqual(limiter.snapshot()["active_node_threads"], 2)
        limiter.node_thread_finished()
        self.assertEqual(limiter.snapshot()["active_node_threads"], 1)
        limiter.record_timeout()
        limiter.record_node_timeout()
        snapshot = limiter.snapshot()
        self.assertEqual(snapshot["run_timeouts"], 1)
        self.assertEqual(snapshot["node_timeouts"], 1)


class RaisingNode(DummyNode):
    def run(self):
        raise RuntimeError("node boom")


class CancelFailingNode(DummyNode):
    def cancel(self):
        raise RuntimeError("cancel boom")


class WorkflowManageResourceLimitTests(SimpleTestCase):
    def make_manage(self, node, limiter, on_complete=None, workspace_id="workspace"):
        callback = CallBack(
            on_next=lambda *args: None,
            on_complete=on_complete or (lambda *args: None),
        )
        manage = WorkflowManage(
            workflow=None,
            parameters={"workspace_id": workspace_id},
            workflow_type=WorkflowType.APPLICATION,
            call_back=callback,
            get_start_node=lambda workflow, wm: node,
        )
        node.workflow_manage = manage
        return manage

    def test_run_is_rejected_when_global_concurrency_limit_is_full(self):
        limiter = WorkflowConcurrencyLimiter(max_global=1, max_per_workspace=0)
        held = limiter.acquire("held")
        completed = []
        node = DummyNode(finish=False)
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: completed.append(err))
        with patch.object(workflow_manage_module, "get_limiter", return_value=limiter):
            manage.run()

        self.assertEqual(len(completed), 1)
        self.assertIsInstance(completed[0], AppApiException)
        self.assertEqual(completed[0].code, 429)
        self.assertEqual(limiter.snapshot()["rejected_runs"], 1)
        self.assertEqual(limiter.snapshot()["active_runs"], 1)
        held.release()
        self.assertEqual(limiter.snapshot()["active_runs"], 0)

    def test_successful_run_releases_lease_and_records_node_thread_metric(self):
        limiter = WorkflowConcurrencyLimiter(max_global=4, max_per_workspace=4)
        done = threading.Event()
        completed = []
        node = DummyNode(sleep_time=0.02)
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: (completed.append(err), done.set()))
        with patch.object(workflow_manage_module, "get_limiter", return_value=limiter):
            manage.run()
            self.assertTrue(done.wait(2))

        self.assertEqual(completed, [None])
        self.assertEqual(limiter.snapshot()["active_runs"], 0)
        deadline = time.time() + 1
        while limiter.snapshot()["active_node_threads"] and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(limiter.snapshot()["active_node_threads"], 0)

    def test_run_timeout_marks_error_and_releases_lease(self):
        limiter = WorkflowConcurrencyLimiter(max_global=4, max_per_workspace=4)
        done = threading.Event()
        completed = []
        node = DummyNode(sleep_time=1.0, finish=False)
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: (completed.append(err), done.set()))
        with (
            patch.dict(
                os.environ, {"MAXKB_WORKFLOW_RUN_TIMEOUT_SECONDS": "0.05", "MAXKB_WORKFLOW_NODE_TIMEOUT_SECONDS": "0"}
            ),
            patch.object(workflow_manage_module, "get_limiter", return_value=limiter),
        ):
            manage.run()
            self.assertTrue(done.wait(2))

        self.assertTrue(node.cancelled.is_set())
        self.assertEqual(len(completed), 1)
        self.assertIsInstance(completed[0], AppApiException)
        self.assertEqual(completed[0].code, 504)
        self.assertIn("timed out", str(completed[0].message))
        self.assertEqual(limiter.snapshot()["active_runs"], 0)
        self.assertEqual(limiter.snapshot()["run_timeouts"], 1)

    def test_node_timeout_marks_error_and_releases_lease(self):
        limiter = WorkflowConcurrencyLimiter(max_global=4, max_per_workspace=4)
        done = threading.Event()
        completed = []
        node = DummyNode(sleep_time=1.0, finish=False)
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: (completed.append(err), done.set()))
        with (
            patch.dict(
                os.environ, {"MAXKB_WORKFLOW_RUN_TIMEOUT_SECONDS": "0", "MAXKB_WORKFLOW_NODE_TIMEOUT_SECONDS": "0.05"}
            ),
            patch.object(workflow_manage_module, "get_limiter", return_value=limiter),
        ):
            manage.run()
            self.assertTrue(done.wait(2))

        self.assertTrue(node.cancelled.is_set())
        self.assertEqual(len(completed), 1)
        self.assertIsInstance(completed[0], AppApiException)
        self.assertEqual(completed[0].code, 504)
        self.assertIn("node execution timed out", str(completed[0].message))
        self.assertEqual(limiter.snapshot()["active_runs"], 0)
        self.assertEqual(limiter.snapshot()["node_timeouts"], 1)

    def test_unhandled_node_exception_releases_lease_and_reports_error(self):
        limiter = WorkflowConcurrencyLimiter(max_global=4, max_per_workspace=4)
        done = threading.Event()
        completed = []
        node = RaisingNode()
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: (completed.append(err), done.set()))
        with (
            patch.dict(
                os.environ, {"MAXKB_WORKFLOW_RUN_TIMEOUT_SECONDS": "0", "MAXKB_WORKFLOW_NODE_TIMEOUT_SECONDS": "0"}
            ),
            patch.object(workflow_manage_module, "get_limiter", return_value=limiter),
            patch.object(workflow_manage_module, "maxkb_logger"),
        ):
            manage.run()
            self.assertTrue(done.wait(2))

        self.assertEqual(len(completed), 1)
        self.assertIsInstance(completed[0], RuntimeError)
        self.assertEqual(limiter.snapshot()["active_runs"], 0)
        deadline = time.time() + 1
        while limiter.snapshot()["active_node_threads"] and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(limiter.snapshot()["active_node_threads"], 0)

    def test_run_start_failure_releases_lease_and_reports_error(self):
        limiter = WorkflowConcurrencyLimiter(max_global=4, max_per_workspace=4)
        completed = []
        node = DummyNode(finish=False)
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: completed.append(err))
        with (
            patch.object(workflow_manage_module, "get_limiter", return_value=limiter),
            patch.object(manage, "_run_async", side_effect=RuntimeError("start failed")),
            patch.object(workflow_manage_module, "maxkb_logger"),
        ):
            manage.run()

        self.assertEqual(len(completed), 1)
        self.assertIsInstance(completed[0], RuntimeError)
        self.assertTrue(manage.done)
        self.assertEqual(limiter.snapshot()["active_runs"], 0)

    def test_node_timeout_cancel_failure_is_logged_and_lease_released(self):
        limiter = WorkflowConcurrencyLimiter(max_global=4, max_per_workspace=4)
        done = threading.Event()
        completed = []
        node = CancelFailingNode(sleep_time=1.0, finish=False)
        manage = self.make_manage(node, limiter, on_complete=lambda wm, err: (completed.append(err), done.set()))
        with (
            patch.dict(
                os.environ, {"MAXKB_WORKFLOW_RUN_TIMEOUT_SECONDS": "0", "MAXKB_WORKFLOW_NODE_TIMEOUT_SECONDS": "0.05"}
            ),
            patch.object(workflow_manage_module, "get_limiter", return_value=limiter),
            patch.object(workflow_manage_module, "maxkb_logger") as logger,
        ):
            manage.run()
            self.assertTrue(done.wait(2))

        self.assertEqual(len(completed), 1)
        self.assertEqual(limiter.snapshot()["active_runs"], 0)
        warning_texts = [" ".join(str(arg) for arg in call.args) for call in logger.warning.call_args_list]
        self.assertTrue(
            any("Failed to cancel timed out workflow node" in text for text in warning_texts), warning_texts
        )
