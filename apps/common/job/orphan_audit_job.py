# coding=utf-8
"""Daily orphan data audit job; only deletes automatically when explicitly enabled."""

import os

from common.job.scheduler import scheduler
from common.utils.lock import RedisLock
from common.utils.logger import maxkb_logger
from knowledge.services.orphan_data import cleanup_orphan_data, find_orphan_data


def audit_orphan_data_job():
    counts = find_orphan_data()
    total = sum(counts.values())
    if total:
        maxkb_logger.warning(f"Orphan knowledge data detected: {counts}")
        if os.getenv("MAXKB_ORPHAN_AUTO_CLEAN", "0").lower() in ("1", "true", "yes"):
            deleted = cleanup_orphan_data()
            maxkb_logger.warning(f"Orphan knowledge data cleaned: {deleted}")

    return counts


def run():
    rlock = RedisLock()
    if rlock.try_lock("audit_orphan_data", 600):
        try:
            job = scheduler.get_job(job_id="audit_orphan_data")
            if job is not None:
                job.remove()
            scheduler.add_job(
                audit_orphan_data_job,
                "cron",
                hour="3",
                minute="30",
                second="0",
                id="audit_orphan_data",
            )
        finally:
            rlock.un_lock("audit_orphan_data")
