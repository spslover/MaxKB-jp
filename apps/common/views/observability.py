# coding=utf-8
"""Health and metrics endpoints for operational monitoring."""

import hmac
import os
import time

from application.workflow.concurrency import get_workflow_runtime_metrics
from common.utils.logger import maxkb_logger
from django.core.cache import cache
from django.db import connection
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from knowledge.services.vector_consistency import (
    VECTOR_CONSISTENCY_CACHE_KEY,
    VECTOR_CONSISTENCY_TIMESTAMP_CACHE_KEY,
)


def _check_database() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True
    except Exception as exc:
        maxkb_logger.warning("Health check database failure: %s", exc)
        return False


def _check_cache() -> bool:
    try:
        cache.set("maxkb:healthz", "ok", timeout=5)
        return cache.get("maxkb:healthz") == "ok"
    except Exception as exc:
        maxkb_logger.warning("Health check cache failure: %s", exc)
        return False


def _get_vector_consistency_state():
    try:
        summary = cache.get(VECTOR_CONSISTENCY_CACHE_KEY)
        audited_at = cache.get(VECTOR_CONSISTENCY_TIMESTAMP_CACHE_KEY)
    except Exception as exc:
        maxkb_logger.warning("Failed to read vector consistency metrics: %s", exc)
        return None, None
    if not isinstance(summary, dict):
        return None, None
    try:
        audited_timestamp = float(audited_at) if audited_at is not None else 0.0
    except (TypeError, ValueError):
        audited_timestamp = 0.0
    return summary, audited_timestamp


def collect_health_status() -> dict:
    checks = {
        "database": "ok" if _check_database() else "error",
        "cache": "ok" if _check_cache() else "error",
    }
    consistency_summary, _ = _get_vector_consistency_state()
    if consistency_summary is not None:
        checks["vector_consistency"] = "ok" if consistency_summary.get("inconsistent", 0) == 0 else "error"
    healthy = all(value == "ok" for value in checks.values())
    return {"status": "ok" if healthy else "unhealthy", "checks": checks}


def health_view(request):
    status = collect_health_status()
    return JsonResponse(status, status=200 if status["status"] == "ok" else 503)


def _loopback(address: str | None) -> bool:
    return address in {"127.0.0.1", "::1", "localhost"}


def _is_direct_loopback(request) -> bool:
    if not _loopback(request.META.get("REMOTE_ADDR")):
        return False
    return not any(request.headers.get(header) for header in ("X-Forwarded-For", "X-Real-IP", "Forwarded"))


def _metrics_authorized(request) -> bool:
    expected_token = os.environ.get("MAXKB_METRICS_TOKEN", "").strip()
    if expected_token:
        supplied = request.headers.get("X-Metrics-Token", "").strip()
        authorization = request.headers.get("Authorization", "")
        if not supplied and authorization.lower().startswith("bearer "):
            supplied = authorization[7:].strip()
        return bool(supplied) and hmac.compare_digest(supplied, expected_token)
    return _is_direct_loopback(request)


def _metric_line(name: str, help_text: str, metric_type: str, value) -> list[str]:
    return [
        f"# HELP {name} {help_text}",
        f"# TYPE {name} {metric_type}",
        f"{name} {value}",
    ]


def metrics_view(request):
    if not _metrics_authorized(request):
        return HttpResponseForbidden("Forbidden")
    metrics = get_workflow_runtime_metrics()
    workspace_runs = sum((metrics.get("workspace_runs") or {}).values())
    lines = []
    lines += _metric_line(
        "maxkb_workflow_active_runs",
        "Currently active workflow runs in this process.",
        "gauge",
        metrics.get("active_runs", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_workspace_runs",
        "Currently active workflow runs assigned to workspaces in this process.",
        "gauge",
        workspace_runs,
    )
    lines += _metric_line(
        "maxkb_workflow_active_node_threads",
        "Currently active workflow node worker threads in this process.",
        "gauge",
        metrics.get("active_node_threads", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_total_node_threads",
        "Total workflow node worker threads started in this process.",
        "counter",
        metrics.get("total_node_threads", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_rejected_runs_total",
        "Workflow runs rejected by concurrency limits in this process.",
        "counter",
        metrics.get("rejected_runs", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_run_timeouts_total",
        "Workflow run timeouts in this process.",
        "counter",
        metrics.get("run_timeouts", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_node_timeouts_total",
        "Workflow node timeouts in this process.",
        "counter",
        metrics.get("node_timeouts", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_max_concurrent_runs",
        "Configured global workflow concurrency limit.",
        "gauge",
        metrics.get("max_concurrent_runs", 0),
    )
    lines += _metric_line(
        "maxkb_workflow_max_concurrent_runs_per_workspace",
        "Configured per-workspace workflow concurrency limit.",
        "gauge",
        metrics.get("max_concurrent_runs_per_workspace", 0),
    )
    consistency_summary, audited_at = _get_vector_consistency_state()
    consistency_summary = consistency_summary or {}
    lines += _metric_line(
        "maxkb_vector_consistency_audit_available",
        "Whether a persisted Milvus consistency audit result is available.",
        "gauge",
        1 if audited_at else 0,
    )
    lines += _metric_line(
        "maxkb_vector_consistency_inconsistent_rows",
        "Rows inconsistent between PostgreSQL embeddings and Milvus in the last audit.",
        "gauge",
        consistency_summary.get("inconsistent", 0),
    )
    lines += _metric_line(
        "maxkb_vector_consistency_missing_in_milvus",
        "Rows missing from Milvus in the last audit.",
        "gauge",
        consistency_summary.get("missing_in_milvus", 0),
    )
    lines += _metric_line(
        "maxkb_vector_consistency_metadata_mismatch",
        "Rows with metadata mismatch between PostgreSQL and Milvus in the last audit.",
        "gauge",
        consistency_summary.get("metadata_mismatch", 0),
    )
    lines += _metric_line(
        "maxkb_vector_consistency_orphan_in_milvus",
        "Milvus vectors without a PostgreSQL Embedding row in the last audit.",
        "gauge",
        consistency_summary.get("orphan_in_milvus", 0),
    )
    lines += _metric_line(
        "maxkb_vector_consistency_pg_rows",
        "PostgreSQL Embedding rows covered by the last Milvus consistency audit.",
        "gauge",
        consistency_summary.get("pg_rows", 0),
    )
    lines += _metric_line(
        "maxkb_vector_consistency_milvus_rows",
        "Milvus vectors covered by the last Milvus consistency audit.",
        "gauge",
        consistency_summary.get("milvus_rows", 0),
    )
    lines += _metric_line(
        "maxkb_vector_consistency_last_audit_timestamp_seconds",
        "Unix timestamp of the last Milvus consistency audit.",
        "gauge",
        audited_at or 0,
    )
    audit_age = max(0.0, time.time() - audited_at) if audited_at else 0.0
    lines += _metric_line(
        "maxkb_vector_consistency_audit_age_seconds",
        "Seconds since the last Milvus consistency audit.",
        "gauge",
        round(audit_age, 3),
    )
    return HttpResponse(
        "\n".join(lines) + "\n",
        content_type="text/plain; version=0.0.4; charset=utf-8",
    )
