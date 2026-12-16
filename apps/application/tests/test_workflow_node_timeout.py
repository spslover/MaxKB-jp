import threading
from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from application.workflow.i_node import INode
from application.workflow.status import Status
from application.workflow.workflow_manage import WorkflowManage
from common.exception.app_exception import AppApiException


class WorkflowNodeTimeoutTests(SimpleTestCase):
    def test_timed_out_node_ignores_late_complete(self):
        workflow_manage = Mock()
        cancel_observed_completed = []
        node = SimpleNamespace(
            id="node-1",
            node=SimpleNamespace(id="node-1", properties={"stepName": "Step"}),
            status=Status.RUNNING,
            _completed=False,
            _complete_lock=threading.Lock(),
            workflow_manage=workflow_manage,
        )

        def cancel():
            # 取消回调执行期间迟到的 complete 也不得改写状态或派发下游
            INode.complete(node, Status.SUCCESS)
            cancel_observed_completed.append(node._completed)
            node.status = Status.CANCELLED

        node.cancel = cancel
        manager = SimpleNamespace(
            _lock=threading.RLock(),
            done=False,
            error=None,
            _limiter=None,
            assertion_end=Mock(),
        )

        WorkflowManage._on_node_timeout(manager, node)

        self.assertIsInstance(manager.error, AppApiException)
        self.assertEqual(cancel_observed_completed, [True])
        self.assertEqual(node.status, Status.CANCELLED)
        self.assertTrue(node._completed)
        self.assertEqual(manager.assertion_end.call_count, 1)

        # 模拟阻塞调用稍后返回并调用 complete：不应再派发下游节点
        INode.complete(node, Status.SUCCESS)

        self.assertEqual(node.status, Status.CANCELLED)
        workflow_manage.next_nodes.assert_not_called()
        self.assertEqual(manager.assertion_end.call_count, 1)
