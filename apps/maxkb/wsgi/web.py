# coding=utf-8
"""
@project: MaxKB
@Author：虎虎
@file： web.py
@date：2025/11/5 15:14
@desc:
"""

import os

from django.core.wsgi import get_wsgi_application

from maxkb.startup import configure_runtime_environment, post_handler

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "maxkb.settings")
configure_runtime_environment()
application = get_wsgi_application()
post_handler()
