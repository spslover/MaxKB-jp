import json
import os
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from common.views.observability import health_view, metrics_view


class ObservabilityViewsTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @patch("common.views.observability._check_cache", return_value=True)
    @patch("common.views.observability._check_database", return_value=True)
    def test_health_view_returns_ok(self, _db, _cache):
        response = health_view(self.factory.get("/healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(response.content),
            {"status": "ok", "checks": {"database": "ok", "cache": "ok"}},
        )

    @patch("common.views.observability._check_cache", return_value=False)
    @patch("common.views.observability._check_database", return_value=True)
    def test_health_view_returns_503_when_dependency_fails(self, _db, _cache):
        response = health_view(self.factory.get("/healthz"))
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload["status"], "unhealthy")
        self.assertEqual(payload["checks"]["cache"], "error")

    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={
            "active_runs": 3,
            "workspace_runs": {"w1": 2, "w2": 1},
            "rejected_runs": 4,
            "run_timeouts": 5,
            "node_timeouts": 6,
            "active_node_threads": 7,
            "total_node_threads": 8,
            "max_concurrent_runs": 32,
            "max_concurrent_runs_per_workspace": 8,
        },
    )
    def test_metrics_view_renders_prometheus_metrics_for_loopback(self, _metrics):
        with patch.dict(os.environ, {"MAXKB_METRICS_TOKEN": ""}):
            request = self.factory.get("/metrics", REMOTE_ADDR="127.0.0.1")
            response = metrics_view(request)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("maxkb_workflow_active_runs 3", body)
        self.assertIn("maxkb_workflow_workspace_runs 3", body)
        self.assertIn("maxkb_workflow_rejected_runs_total 4", body)
        self.assertIn("maxkb_workflow_run_timeouts_total 5", body)
        self.assertIn("text/plain", response["Content-Type"])

    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={"active_runs": 0, "workspace_runs": {}},
    )
    def test_metrics_view_blocks_non_loopback_without_token(self, _metrics):
        with patch.dict(os.environ, {"MAXKB_METRICS_TOKEN": ""}):
            request = self.factory.get("/metrics", REMOTE_ADDR="10.0.0.8")
            response = metrics_view(request)
        self.assertEqual(response.status_code, 403)

    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={"active_runs": 0, "workspace_runs": {}},
    )
    def test_metrics_view_accepts_bearer_token_for_remote_clients(self, _metrics):
        with patch.dict(os.environ, {"MAXKB_METRICS_TOKEN": "ops-metrics-token"}):
            denied = metrics_view(self.factory.get("/metrics", REMOTE_ADDR="10.0.0.8"))
            allowed = metrics_view(
                self.factory.get(
                    "/metrics",
                    REMOTE_ADDR="10.0.0.8",
                    HTTP_AUTHORIZATION="Bearer ops-metrics-token",
                )
            )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(allowed.status_code, 200)
