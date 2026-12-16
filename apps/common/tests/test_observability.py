import json
import os
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from common.views.observability import collect_health_status, health_view, metrics_view


class ObservabilityViewsTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @patch("common.views.observability._get_vector_consistency_state", return_value=(None, None))
    @patch("common.views.observability._check_cache", return_value=True)
    @patch("common.views.observability._check_database", return_value=True)
    def test_health_view_returns_ok(self, _db, _cache, _consistency):
        response = health_view(self.factory.get("/healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(response.content),
            {"status": "ok", "checks": {"database": "ok", "cache": "ok"}},
        )

    @patch("common.views.observability._get_vector_consistency_state", return_value=(None, None))
    @patch("common.views.observability._check_cache", return_value=False)
    @patch("common.views.observability._check_database", return_value=True)
    def test_health_view_returns_503_when_dependency_fails(self, _db, _cache, _consistency):
        response = health_view(self.factory.get("/healthz"))
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload["status"], "unhealthy")
        self.assertEqual(payload["checks"]["cache"], "error")

    @patch(
        "common.views.observability._get_vector_consistency_state",
        return_value=({"inconsistent": 0}, 1000.0),
    )
    @patch("common.views.observability._check_cache", return_value=True)
    @patch("common.views.observability._check_database", return_value=True)
    def test_health_view_includes_vector_consistency_check(self, _db, _cache, _consistency):
        status = collect_health_status()
        self.assertEqual(status["status"], "ok")
        self.assertEqual(status["checks"]["vector_consistency"], "ok")

    @patch(
        "common.views.observability._get_vector_consistency_state",
        return_value=({"inconsistent": 2, "orphan_in_milvus": 1}, 1000.0),
    )
    @patch("common.views.observability._check_cache", return_value=True)
    @patch("common.views.observability._check_database", return_value=True)
    def test_health_view_reports_vector_consistency_failure(self, _db, _cache, _consistency):
        response = health_view(self.factory.get("/healthz"))
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload["status"], "unhealthy")
        self.assertEqual(payload["checks"]["vector_consistency"], "error")

    @patch(
        "common.views.observability._get_vector_consistency_state",
        return_value=(None, None),
    )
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
    def test_metrics_view_renders_prometheus_metrics_for_loopback(self, _metrics, _consistency):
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
        "common.views.observability._get_vector_consistency_state",
        return_value=(
            {
                "pg_rows": 10,
                "milvus_rows": 9,
                "inconsistent": 2,
                "missing_in_milvus": 1,
                "metadata_mismatch": 1,
                "orphan_in_milvus": 0,
            },
            1000.0,
        ),
    )
    @patch("common.views.observability.time.time", return_value=1040.0)
    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={"active_runs": 0, "workspace_runs": {}},
    )
    def test_metrics_view_renders_vector_consistency_metrics(self, _metrics, _time, _consistency):
        with patch.dict(os.environ, {"MAXKB_METRICS_TOKEN": ""}):
            response = metrics_view(self.factory.get("/metrics", REMOTE_ADDR="127.0.0.1"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("maxkb_vector_consistency_audit_available 1", body)
        self.assertIn("maxkb_vector_consistency_inconsistent_rows 2", body)
        self.assertIn("maxkb_vector_consistency_missing_in_milvus 1", body)
        self.assertIn("maxkb_vector_consistency_metadata_mismatch 1", body)
        self.assertIn("maxkb_vector_consistency_orphan_in_milvus 0", body)
        self.assertIn("maxkb_vector_consistency_pg_rows 10", body)
        self.assertIn("maxkb_vector_consistency_milvus_rows 9", body)
        self.assertIn("maxkb_vector_consistency_last_audit_timestamp_seconds 1000.0", body)
        self.assertIn("maxkb_vector_consistency_audit_age_seconds 40.0", body)

    @patch(
        "common.views.observability._get_vector_consistency_state",
        return_value=(None, None),
    )
    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={"active_runs": 0, "workspace_runs": {}},
    )
    def test_metrics_view_requires_token_for_forwarded_proxy_requests(self, _metrics, _consistency):
        with patch.dict(os.environ, {"MAXKB_METRICS_TOKEN": ""}):
            for headers in (
                {"HTTP_X_FORWARDED_FOR": "203.0.113.10"},
                {"HTTP_X_REAL_IP": "203.0.113.10"},
                {"HTTP_FORWARDED": "for=203.0.113.10"},
            ):
                with self.subTest(headers=headers):
                    response = metrics_view(self.factory.get("/metrics", REMOTE_ADDR="127.0.0.1", **headers))
                    self.assertEqual(response.status_code, 403)

    @patch("common.views.observability._get_vector_consistency_state", return_value=(None, None))
    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={"active_runs": 0, "workspace_runs": {}},
    )
    def test_metrics_view_blocks_non_loopback_without_token(self, _metrics, _consistency):
        with patch.dict(os.environ, {"MAXKB_METRICS_TOKEN": ""}):
            request = self.factory.get("/metrics", REMOTE_ADDR="10.0.0.8")
            response = metrics_view(request)
        self.assertEqual(response.status_code, 403)

    @patch("common.views.observability._get_vector_consistency_state", return_value=(None, None))
    @patch(
        "common.views.observability.get_workflow_runtime_metrics",
        return_value={"active_runs": 0, "workspace_runs": {}},
    )
    def test_metrics_view_accepts_bearer_token_for_remote_clients(self, _metrics, _consistency):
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
