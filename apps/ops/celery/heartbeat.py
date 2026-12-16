import os
import re
from pathlib import Path

from celery.signals import heartbeat_sent, worker_ready, worker_shutdown

_UNSAFE_WORKER_NAME = re.compile(r"[^A-Za-z0-9_.-]+")


def get_worker_heartbeat_dir() -> Path:
    configured = os.environ.get("MAXKB_WORKER_HEARTBEAT_DIR")
    if configured:
        return Path(configured)
    try:
        from maxkb.const import PROJECT_DIR

        return Path(PROJECT_DIR) / "tmp"
    except Exception:
        return Path("/opt/maxkb-app/tmp")


def _worker_name(sender) -> str:
    eventer = getattr(sender, "eventer", None)
    hostname = getattr(eventer, "hostname", None) or getattr(sender, "hostname", None) or "worker"
    sanitized = _UNSAFE_WORKER_NAME.sub("_", str(hostname).split("@")[0])
    return sanitized[:128] or "worker"


def _touch_worker_file(prefix: str, worker_name: str):
    directory = get_worker_heartbeat_dir()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = directory / f"{prefix}_{worker_name}"
    path.touch()
    return path


@heartbeat_sent.connect
def heartbeat(sender, **kwargs):
    _touch_worker_file("worker_heartbeat", _worker_name(sender))


@worker_ready.connect
def worker_ready(sender, **kwargs):
    _touch_worker_file("worker_ready", _worker_name(sender))


@worker_shutdown.connect
def worker_shutdown(sender, **kwargs):
    worker_name = _worker_name(sender)
    directory = get_worker_heartbeat_dir()
    for signal in ["ready", "heartbeat"]:
        path = directory / f"worker_{signal}_{worker_name}"
        path.unlink(missing_ok=True)
