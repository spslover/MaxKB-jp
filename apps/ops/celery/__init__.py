# -*- coding: utf-8 -*-

import os

from celery import Celery
from kombu import Exchange, Queue
from maxkb import settings
from common.utils.logger import maxkb_logger
from .heartbeat import *  # noqa: F403
from .hmac_signed_serializer import register_hmac_signed_serializer

# set the default Django settings module for the 'celery' program.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "maxkb.settings")

register_hmac_signed_serializer()

WORKER_CONCURRENCY_ENV = "MAXKB_CELERY_WORKER_CONCURRENCY"
DEFAULT_WORKER_CONCURRENCY = 5


def resolve_worker_concurrency(environ=None) -> int:
    env = environ if environ is not None else os.environ
    raw = env.get(WORKER_CONCURRENCY_ENV)
    if raw is None:
        return DEFAULT_WORKER_CONCURRENCY
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        maxkb_logger.warning(
            "Invalid %s=%r; using default worker concurrency %s",
            WORKER_CONCURRENCY_ENV,
            raw,
            DEFAULT_WORKER_CONCURRENCY,
        )
        return DEFAULT_WORKER_CONCURRENCY
    if value < 1 or value > 1024:
        maxkb_logger.warning(
            "Out-of-range %s=%r; using default worker concurrency %s",
            WORKER_CONCURRENCY_ENV,
            raw,
            DEFAULT_WORKER_CONCURRENCY,
        )
        return DEFAULT_WORKER_CONCURRENCY
    return value


app = Celery("MaxKB")

configs = {k: v for k, v in settings.__dict__.items() if k.startswith("CELERY")}
configs["worker_concurrency"] = resolve_worker_concurrency()
# Using a string here means the worker will not have to
# pickle the object when using Windows.
# app.config_from_object('django.conf:settings', namespace='CELERY')

configs["task_queues"] = [
    Queue("celery", Exchange("celery"), routing_key="celery"),
    Queue("model", Exchange("model"), routing_key="model"),
]
app.namespace = "CELERY"
app.conf.update(
    {
        key.replace("CELERY_", "")
        if key.replace("CELERY_", "").lower() == key.replace("CELERY_", "")
        else key: configs.get(key)
        for key in configs.keys()
    }
)
app.autodiscover_tasks(lambda: [app_config.split(".")[0] for app_config in settings.INSTALLED_APPS])
