# coding=utf-8
"""工作流并发上限、超时配置与运行指标。"""

import math
import os
import threading

from common.utils.logger import maxkb_logger


def _env_number(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        maxkb_logger.warning("Invalid value for %s: %r; using default %s", name, raw, default)
        return default
    if value < 0:
        maxkb_logger.warning("Invalid negative value for %s: %r; using default %s", name, raw, default)
        return default
    return value


def _env_seconds(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return float(default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        maxkb_logger.warning("Invalid value for %s: %r; using default %s", name, raw, default)
        return float(default)
    if not math.isfinite(value) or value < 0:
        maxkb_logger.warning("Invalid value for %s: %r; using default %s", name, raw, default)
        return float(default)
    return value


def get_run_timeout_seconds() -> float:
    return _env_seconds("MAXKB_WORKFLOW_RUN_TIMEOUT_SECONDS", 1800)


def get_node_timeout_seconds() -> float:
    return _env_seconds("MAXKB_WORKFLOW_NODE_TIMEOUT_SECONDS", 600)


class RunLease:
    def __init__(self, limiter, workspace_id):
        self._limiter = limiter
        self._workspace_id = workspace_id
        self._lock = threading.Lock()
        self._released = False

    def release(self):
        with self._lock:
            if self._released:
                return
            self._released = True
        self._limiter._release(self._workspace_id)


class WorkflowConcurrencyLimiter:
    def __init__(self, max_global: int = 32, max_per_workspace: int = 8):
        self._max_global = max_global
        self._max_per_workspace = max_per_workspace
        self._lock = threading.Lock()
        self._global_count = 0
        self._workspace_counts = {}
        self._rejected_runs = 0
        self._run_timeouts = 0
        self._node_timeouts = 0
        self._active_node_threads = 0
        self._total_node_threads = 0

    def acquire(self, workspace_id=None) -> RunLease | None:
        workspace_id = str(workspace_id) if workspace_id else None
        with self._lock:
            if self._max_global > 0 and self._global_count >= self._max_global:
                self._rejected_runs += 1
                return None
            if (
                workspace_id
                and self._max_per_workspace > 0
                and self._workspace_counts.get(workspace_id, 0) >= self._max_per_workspace
            ):
                self._rejected_runs += 1
                return None
            self._global_count += 1
            if workspace_id:
                self._workspace_counts[workspace_id] = self._workspace_counts.get(workspace_id, 0) + 1
        return RunLease(self, workspace_id)

    def _release(self, workspace_id):
        with self._lock:
            self._global_count = max(0, self._global_count - 1)
            if workspace_id:
                count = self._workspace_counts.get(workspace_id, 0) - 1
                if count > 0:
                    self._workspace_counts[workspace_id] = count
                else:
                    self._workspace_counts.pop(workspace_id, None)

    def record_timeout(self):
        with self._lock:
            self._run_timeouts += 1

    def record_node_timeout(self):
        with self._lock:
            self._node_timeouts += 1

    def node_thread_started(self):
        with self._lock:
            self._active_node_threads += 1
            self._total_node_threads += 1

    def node_thread_finished(self):
        with self._lock:
            self._active_node_threads = max(0, self._active_node_threads - 1)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "active_runs": self._global_count,
                "workspace_runs": dict(self._workspace_counts),
                "rejected_runs": self._rejected_runs,
                "run_timeouts": self._run_timeouts,
                "node_timeouts": self._node_timeouts,
                "active_node_threads": self._active_node_threads,
                "total_node_threads": self._total_node_threads,
                "max_concurrent_runs": self._max_global,
                "max_concurrent_runs_per_workspace": self._max_per_workspace,
            }


_limiter = None
_limiter_lock = threading.Lock()


def get_limiter() -> WorkflowConcurrencyLimiter:
    global _limiter
    if _limiter is None:
        with _limiter_lock:
            if _limiter is None:
                _limiter = WorkflowConcurrencyLimiter(
                    max_global=_env_number("MAXKB_WORKFLOW_MAX_CONCURRENT_RUNS", 32),
                    max_per_workspace=_env_number("MAXKB_WORKFLOW_MAX_CONCURRENT_RUNS_PER_WORKSPACE", 8),
                )
    return _limiter


def get_workflow_runtime_metrics() -> dict:
    return get_limiter().snapshot()
