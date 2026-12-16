from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from application.workflow import run_owner
from application.workflow import workflow_run_registry as registry_module
from application.workflow.workflow_run_registry import (
    CancelResult,
    WorkflowRunRegistry,
    _SharedRunIndex,
    _handle_cancel_chat,
    _handle_cancel_record,
)

LOCMEM_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCMEM_CACHE)
class WorkflowRunRegistryCrossInstanceTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        WorkflowRunRegistry._running.clear()
        WorkflowRunRegistry._chat_to_records.clear()
        self.redis_patch = patch.object(_SharedRunIndex, "_redis", return_value=None)
        self.redis_patch.start()
        self.addCleanup(self.redis_patch.stop)
        self.emit_patch = patch.object(registry_module, "emit", return_value=True)
        self.emit = self.emit_patch.start()
        self.addCleanup(self.emit_patch.stop)
        self.owner_patch = patch.object(run_owner, "owner_id", return_value="worker-a")
        self.owner_patch.start()
        self.addCleanup(self.owner_patch.stop)
        self.alive_patch = patch.object(run_owner, "owner_alive", return_value=True)
        self.alive_patch.start()
        self.addCleanup(self.alive_patch.stop)

    def test_register_and_unregister_update_local_and_shared_index(self):
        wm = MagicMock()
        WorkflowRunRegistry.register("r1", "c1", wm)

        self.assertTrue(WorkflowRunRegistry.is_running("r1"))
        self.assertTrue(WorkflowRunRegistry.is_chat_running("c1"))
        self.assertEqual(set(_SharedRunIndex.records_for_chat("c1")), {"r1"})
        self.assertTrue(_SharedRunIndex.has_record("r1"))

        WorkflowRunRegistry.unregister("r1", "c1")
        self.assertFalse(WorkflowRunRegistry.is_running("r1"))
        self.assertFalse(WorkflowRunRegistry.is_chat_running("c1"))
        self.assertEqual(_SharedRunIndex.records_for_chat("c1"), [])
        self.assertFalse(_SharedRunIndex.has_record("r1"))

    def test_cancel_by_chat_id_cancels_local_and_broadcasts_to_other_instances(self):
        wm = MagicMock()
        WorkflowRunRegistry.register("r1", "c1", wm)

        result = WorkflowRunRegistry.cancel_by_chat_id("c1")

        self.assertEqual(result, CancelResult.CANCELLED)
        wm.cancel.assert_called_once_with()
        self.emit.assert_called_once_with("cancel_chat", {"chat_id": "c1", "origin": "worker-a"})

    def test_cancel_by_chat_id_broadcasts_when_record_is_running_on_another_instance(self):
        _SharedRunIndex.add("r-remote", "c-remote")

        result = WorkflowRunRegistry.cancel_by_chat_id("c-remote")

        self.assertEqual(result, CancelResult.CANCELLED)
        self.emit.assert_called_once_with("cancel_chat", {"chat_id": "c-remote", "origin": "worker-a"})

    def test_cancel_by_chat_id_returns_not_found_without_broadcast_for_unknown_chat(self):
        result = WorkflowRunRegistry.cancel_by_chat_id("missing")

        self.assertEqual(result, CancelResult.NOT_FOUND)
        self.emit.assert_not_called()

    def test_cancel_by_chat_id_returns_failed_when_only_remote_and_broadcast_fails(self):
        _SharedRunIndex.add("r-remote", "c-remote")
        self.emit.return_value = False

        result = WorkflowRunRegistry.cancel_by_chat_id("c-remote")

        self.assertEqual(result, CancelResult.FAILED)

    def test_cancel_by_record_id_cancels_local_run(self):
        wm = MagicMock()
        WorkflowRunRegistry.register("r1", "c1", wm)

        result = WorkflowRunRegistry.cancel_by_record_id("r1")

        self.assertEqual(result, CancelResult.CANCELLED)
        wm.cancel.assert_called_once_with()
        self.emit.assert_not_called()

    def test_cancel_by_record_id_broadcasts_to_owner_instance_when_not_local(self):
        _SharedRunIndex.add("r-remote", "c-remote")

        result = WorkflowRunRegistry.cancel_by_record_id("r-remote")

        self.assertEqual(result, CancelResult.CANCELLED)
        self.emit.assert_called_once_with("cancel_record", {"chat_record_id": "r-remote", "origin": "worker-a"})

    def test_cancel_by_record_id_returns_not_found_for_unknown_record(self):
        result = WorkflowRunRegistry.cancel_by_record_id("missing")
        self.assertEqual(result, CancelResult.NOT_FOUND)
        self.emit.assert_not_called()

    def test_bus_handlers_cancel_local_runs_without_rebroadcasting(self):
        wm = MagicMock()
        WorkflowRunRegistry.register("r1", "c1", wm)

        _handle_cancel_chat({"chat_id": "c1"})
        _handle_cancel_record({"chat_record_id": "r1"})

        self.assertEqual(wm.cancel.call_count, 2)
        self.emit.assert_not_called()

    def test_bus_handler_skips_origin_worker_to_avoid_duplicate_cancel(self):
        wm = MagicMock()
        WorkflowRunRegistry.register("r1", "c1", wm)

        _handle_cancel_chat({"chat_id": "c1", "origin": "worker-a"})
        _handle_cancel_record({"chat_record_id": "r1", "origin": "worker-a"})

        wm.cancel.assert_not_called()

    def test_shared_index_supports_cross_instance_running_queries(self):
        _SharedRunIndex.add("r-remote", "c-remote")

        self.assertTrue(WorkflowRunRegistry.is_running("r-remote"))
        self.assertTrue(WorkflowRunRegistry.is_chat_running("c-remote"))
        self.assertEqual(WorkflowRunRegistry.running_ids(), ["r-remote"])
        self.assertEqual(WorkflowRunRegistry.running_count(), 1)

    def test_stale_shared_records_of_dead_owner_are_pruned(self):
        _SharedRunIndex.add("r-dead", "c-dead")
        with patch.object(run_owner, "owner_alive", return_value=False):
            self.assertFalse(WorkflowRunRegistry.is_running("r-dead"))
            self.assertFalse(WorkflowRunRegistry.is_chat_running("c-dead"))
            self.assertEqual(WorkflowRunRegistry.running_ids(), [])

    def test_shared_index_failure_does_not_break_local_registration(self):
        with patch.object(_SharedRunIndex, "add", side_effect=RuntimeError("cache down")):
            wm = MagicMock()
            WorkflowRunRegistry.register("r1", "c1", wm)
        self.assertTrue(WorkflowRunRegistry.is_running("r1"))

    def test_shared_index_read_failure_fails_closed_on_cancel_and_running_queries(self):
        with patch.object(_SharedRunIndex, "records_for_chat", side_effect=RuntimeError("cache down")):
            self.assertEqual(WorkflowRunRegistry.cancel_by_chat_id("c1"), CancelResult.FAILED)
            self.assertTrue(WorkflowRunRegistry.is_chat_running("c1"))
        with patch.object(_SharedRunIndex, "has_record", side_effect=RuntimeError("cache down")):
            self.assertEqual(WorkflowRunRegistry.cancel_by_record_id("r1"), CancelResult.FAILED)
            self.assertTrue(WorkflowRunRegistry.is_running("r1"))
        with patch.object(_SharedRunIndex, "all_records", side_effect=RuntimeError("cache down")):
            with self.assertRaises(RuntimeError):
                WorkflowRunRegistry.running_ids()

    def test_local_cancel_still_succeeds_when_shared_index_unavailable(self):
        wm = MagicMock()
        WorkflowRunRegistry.register("r1", "c1", wm)
        with patch.object(_SharedRunIndex, "records_for_chat", side_effect=RuntimeError("cache down")):
            result = WorkflowRunRegistry.cancel_by_chat_id("c1")
        self.assertEqual(result, CancelResult.CANCELLED)
        wm.cancel.assert_called_once_with()
